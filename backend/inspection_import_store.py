"""Staged and committed inspection snapshots in the connector and artifact stores."""

import json
from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from pydantic import ValidationError

from . import connector_store
from .connector_contracts import ConnectorError, PreviewIssue
from .connector_reads import persona_exists, receipt_is_current, scope_params, snapshot_scope_grants, within
from .demo import read_inspection_scope
from .inspection_import_contracts import (
    INSPECTION_SOURCE, FrameGeometry, ImportArtifact, ImportedCapture, ImportedFrame, InspectionImportConfig,
    InspectionImportConnector, InspectionImportPreview, WORKSPACE_MEDIA_BYTES,
)
from .seed import PLANT_SCOPE
from .inspection_import_decode import decode
from .storage import connect

ROLE = "field_ops_manager"
FRAME_TOOL = "get_selected_frames"
PREFIX = "media-"
SCHEMA = """
CREATE TABLE IF NOT EXISTS inspection_pixels (
    sha256 TEXT PRIMARY KEY,
    pixels BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS inspection_imports (
    source_id TEXT NOT NULL REFERENCES snapshot_connectors(id),
    configuration_revision INTEGER NOT NULL,
    asset_id TEXT NOT NULL,
    committed INTEGER NOT NULL DEFAULT 0,
    record TEXT NOT NULL,
    PRIMARY KEY (source_id, configuration_revision)
);
CREATE INDEX IF NOT EXISTS inspection_imports_by_asset ON inspection_imports(asset_id, committed);
CREATE TABLE IF NOT EXISTS inspection_import_artifacts (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    configuration_revision INTEGER NOT NULL,
    sha256 TEXT NOT NULL REFERENCES inspection_pixels(sha256),
    media_type TEXT NOT NULL,
    selected INTEGER NOT NULL,
    FOREIGN KEY (source_id, configuration_revision) REFERENCES inspection_imports(source_id, configuration_revision)
        ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS inspection_import_artifacts_by_capture
ON inspection_import_artifacts(source_id, configuration_revision);
"""
SELECT_ARTIFACT = """
    SELECT a.id, a.selected, a.media_type, a.sha256, a.source_id, a.configuration_revision,
        i.asset_id, i.committed, p.pixels FROM inspection_import_artifacts a
    JOIN inspection_imports i USING (source_id, configuration_revision)
    JOIN inspection_pixels p ON p.sha256 = a.sha256
    WHERE a.id = ?
"""
HUMAN_AUTHORITY = """
    EXISTS (
        SELECT 1 FROM snapshot_authorities a JOIN demo_personas p ON p.id = a.identity
        JOIN demo_grants g ON g.workspace_id = p.workspace_id AND g.role = p.role
        WHERE a.source_id = c.id AND a.asset_id = i.asset_id AND a.role = ?
          AND a.identity = ? AND p.workspace_id = c.workspace_id
          AND g.task_id = 'farm-inspection' AND g.source_id = 'inspection-media'
    )
"""


def initialize(path):
    with connect(path) as db:
        with db:
            db.executescript(SCHEMA)
        connector_store.drop_asset_reference(db, "inspection_imports")


def serialize(db, row):
    config = InspectionImportConfig.model_validate_json(row["config"])
    test = InspectionImportPreview.model_validate_json(row["test_result"]) if row["test_result"] else None
    return InspectionImportConnector(
        id=row["id"], name=config.name, revision=row["revision"], configuration_revision=row["configuration_revision"],
        config=config, enabled=bool(row["enabled"]), last_test=test,
        health="untested" if test is None else "healthy" if test.passed else "failed",
        **connector_store.source_fields(db, row),
    )


def assert_persona(scope):
    if not scope.allows(scope.workspace_id, INSPECTION_SOURCE):
        raise ConnectorError(403, "out_of_scope", "This persona has no inspection-media grant.")


def footprint(config):
    """Check the operator's mapping against platform device IDs: modules sit below the string (INV-09.PV07.M03).

    The platform owns the topology, so the string itself is operator-declared and unverified here.
    """
    if config.asset_id == PLANT_SCOPE or "." not in config.asset_id:
        raise ConnectorError(422, "invalid_asset", "Use a platform string ID such as INV-09.PV07 for the inspection footprint.")
    for frame in config.frames:
        if any(not module.startswith(config.asset_id + ".") for module in frame.target_module_ids):
            raise ConnectorError(422, "invalid_geometry", "Map each view to module IDs within the string, such as INV-09.PV07.M03.")
    return None


def describe(data, media_type):
    return ImportArtifact(id=f"img_{uuid4().hex}", media_type=media_type, sha256=sha256(data).hexdigest(), byte_count=len(data))


def prepare(row, config, bounds, payload):
    files, selected, duration = decode(payload, config)
    originals = [describe(data, "image/jpeg" if duration is None else "application/octet-stream") for data in files]
    artifacts = [(item, data, duration is None) for item, data in zip(originals, files, strict=True)]
    frames = []
    for index, (mapping, (data, (width, height))) in enumerate(zip(config.frames, selected, strict=True), 1):
        try:
            geometry = FrameGeometry(
                modality="RGB" if mapping.view.startswith("rgb") else "IR", width_px=width, height_px=height,
                target_roi=mapping.target_roi, reference_roi=None, target_module_ids=mapping.target_module_ids,
            )
        except ValidationError:
            raise ConnectorError(422, "invalid_geometry", f"Frame {index} needs a non-empty ROI inside the decoded image and distinct module IDs.") from None
        original = originals[index - 1 if duration is None else 0]
        artifact = original if duration is None else describe(data, "image/jpeg")
        if duration is not None:
            artifacts.append((artifact, data, True))
        frames.append(ImportedFrame(**artifact.model_dump(), original_id=original.id, view=mapping.view,
                                    geometry=geometry, offset_ms=mapping.offset_ms))
    caveats = ["Operator-declared capture time, conditions and footprint. Physical mapping is unverified.",
               "Snapshot images have no cross-view alignment, healthy reference or numeric radiometry.",
               "Visual observations cannot establish fault cause, recent service or recovery."]
    capture = ImportedCapture(
        id=f"import_{uuid4().hex}", source_id=row["id"], configuration_revision=row["configuration_revision"],
        target_footprint=bounds, tested_at=datetime.now(UTC), video_duration_ms=duration, originals=originals, frames=frames,
        quality_caveats=caveats, **config.model_dump(exclude={"name", "kind", "format", "frames"}),
    )
    return capture, artifacts


def stage(db, row, prepared, failure):
    current = serialize(db, row)
    committed = current.ingestion and current.ingestion.configuration_revision == current.configuration_revision
    if committed:
        if prepared or failure:
            raise ConnectorError(409, "snapshot_committed", "Use Edit to start a new inspection snapshot revision.")
        if current.last_test is None:
            raise ConnectorError(409, "test_required", "Use Edit to prepare a new inspection upload.")
        result = current.last_test.model_copy(update={"revision": current.revision + 1, "tested_at": datetime.now(UTC)})
    else:
        if prepared is None and failure is None:
            failure = PreviewIssue(code="truncated_upload", detail="Choose a file for every mapped upload.")
        discard_staged(db, current.id)
        capture, artifacts = prepared if prepared else (None, [])
        if capture:
            saved_size = db.execute("""
                SELECT coalesce(sum(length(p.pixels)), 0)
                FROM inspection_import_artifacts a JOIN inspection_pixels p ON p.sha256 = a.sha256
                JOIN snapshot_connectors c ON c.id = a.source_id WHERE c.workspace_id = ?
            """, (row["workspace_id"],)).fetchone()[0]
            if saved_size + sum(item.byte_count for item, _, _ in artifacts) > WORKSPACE_MEDIA_BYTES:
                capture = None
                failure = PreviewIssue(code="storage_limit", detail="This workspace reached its 64 MiB inspection snapshot limit.")
        if capture:
            db.execute("INSERT INTO inspection_imports VALUES (?, ?, ?, 0, ?)",
                       (current.id, current.configuration_revision, capture.asset_id, capture.model_dump_json()))
            for artifact, data, selected in artifacts:
                db.execute("INSERT OR IGNORE INTO inspection_pixels VALUES (?, ?)", (artifact.sha256, data))
                db.execute("INSERT INTO inspection_import_artifacts VALUES (?, ?, ?, ?, ?, ?)",
                           (artifact.id, current.id, current.configuration_revision, artifact.sha256, artifact.media_type, selected))
        result = InspectionImportPreview(
            revision=current.revision + 1, configuration_revision=current.configuration_revision, tested_at=datetime.now(UTC),
            passed=capture is not None, capture=capture, issues=[failure] if failure else [],
            discovered_assets=[capture.asset_id] if capture else [],
        )
    db.execute("UPDATE snapshot_connectors SET revision = ?, test_result = ? WHERE id = ?",
               (result.revision, result.model_dump_json(), current.id))
    return result


def discard_staged(db, source_id):
    hashes = db.execute("""
        SELECT a.sha256 FROM inspection_import_artifacts a JOIN inspection_imports i USING (source_id, configuration_revision)
        WHERE i.source_id = ? AND i.committed = 0
    """, (source_id,)).fetchall()
    db.execute("DELETE FROM inspection_imports WHERE source_id = ? AND committed = 0", (source_id,))
    # An older workspace's simulator captures share this pixel store; keep the pixels they still name.
    legacy_frames = " AND NOT EXISTS (SELECT 1 FROM inspection_frames WHERE sha256 = ?)" if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'inspection_frames'").fetchone() else ""
    for (digest,) in hashes:
        db.execute("""
            DELETE FROM inspection_pixels WHERE sha256 = ?
            AND NOT EXISTS (SELECT 1 FROM inspection_import_artifacts WHERE sha256 = ?)
        """ + legacy_frames, (digest, digest, *([digest] if legacy_frames else [])))


def commit(db, current, test):
    updated = db.execute("""
        UPDATE inspection_imports SET committed = 1 WHERE source_id = ? AND configuration_revision = ?
    """, (current.id, current.configuration_revision))
    if updated.rowcount != 1 or not test.capture:
        raise ConnectorError(409, "test_required", "Preview the upload again. The staged pixels are unavailable.")
    connector_store.save_ingestion(db, current, len(test.capture.frames))


def setup_artifact(db, row, revision, artifact_id):
    artifact = db.execute(SELECT_ARTIFACT, (artifact_id,)).fetchone()
    if (row["enabled"] or row["revision"] != revision or artifact is None or artifact["committed"]
            or not artifact["selected"] or (artifact["source_id"], artifact["configuration_revision"])
            != (row["id"], row["configuration_revision"])):
        return None
    return artifact


def exact(db, scope, artifact_id):
    if not scope.allows(scope.workspace_id, INSPECTION_SOURCE):
        return None
    artifact = db.execute(SELECT_ARTIFACT, (artifact_id,)).fetchone()
    if artifact is None or not artifact["committed"]:
        return None
    allowed = db.execute("""
        SELECT 1 FROM inspection_imports i JOIN snapshot_connectors c ON c.id = i.source_id
            AND c.configuration_revision = i.configuration_revision
        WHERE c.id = ? AND c.workspace_id = ? AND c.enabled = 1 AND c.removed = 0
          AND i.configuration_revision = ? AND """ + HUMAN_AUTHORITY,
        (artifact["source_id"], scope.workspace_id, artifact["configuration_revision"], ROLE, scope.persona.id),
    ).fetchone()
    return artifact if allowed else None


def listing(db, scope, asset_id):
    if not scope.allows(scope.workspace_id, INSPECTION_SOURCE):
        return []
    return [ImportedCapture.model_validate_json(row["record"]) for row in db.execute("""
        SELECT i.record FROM inspection_imports i JOIN snapshot_connectors c ON c.id = i.source_id
            AND c.configuration_revision = i.configuration_revision
        WHERE c.workspace_id = ? AND c.enabled = 1 AND c.removed = 0
          AND i.committed = 1 AND """ + within("i.asset_id") + " AND " + HUMAN_AUTHORITY + " ORDER BY i.rowid DESC LIMIT 8",
        (scope.workspace_id, *scope_params(asset_id), ROLE, scope.persona.id),
    )]


def people_can_read(db, workspace, identities):
    return bool(identities) and all(
        (scope := read_inspection_scope(db, identity))
        and scope.allows(workspace, INSPECTION_SOURCE)
        and persona_exists(db, workspace, identity)
        for identity in identities
    )


def pin_selection(db, workspace, task_id, identities, assigned_asset, frame_ids):
    if not people_can_read(db, workspace, identities):
        raise ConnectorError(403, "out_of_scope", "The conversation audience needs the inspection media persona grant.")
    grants = {
        (source, asset, revision): (connector_revision, generations)
        for (source, asset, role, revision, connector_revision), generations
        in snapshot_scope_grants(db, workspace, ROLE, identities, assigned_asset)
        if role == ROLE and source.startswith(PREFIX)
    }
    sources = set()
    for frame_id in frame_ids:
        artifact = db.execute("""
            SELECT a.source_id, i.asset_id, a.configuration_revision FROM inspection_import_artifacts a
            JOIN inspection_imports i USING (source_id, configuration_revision)
            WHERE a.id = ? AND a.selected = 1 AND i.committed = 1
        """, (frame_id,)).fetchone()
        if artifact is None or tuple(artifact) not in grants:
            raise ConnectorError(403, "out_of_scope", "Select current frames enabled for Field Ops within this task and audience.")
        source, asset, revision = artifact
        key = f"{source}:{asset}:{ROLE}"
        if key not in sources:
            current_revision, generations = grants[(source, asset, revision)]
            db.execute("INSERT INTO snapshot_run_receipts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (task_id, key, source, asset, ROLE, revision, current_revision, json.dumps(generations)))
            sources.add(key)
    return sources


def selection_current(db, workspace, root_id, role, audience):
    receipts = db.execute("""
        SELECT receipt.*, connector.revision AS current_revision FROM snapshot_run_receipts receipt
        JOIN snapshot_connectors connector ON connector.id = receipt.source_id
        WHERE receipt.root_id = ? AND receipt.role = ? AND receipt.source_id GLOB 'media-*'
    """, (root_id, role)).fetchall()
    return bool(receipts) and people_can_read(db, workspace, audience) and all(
        receipt["connector_revision"] == receipt["current_revision"]
        and set(audience) == json.loads(receipt["authorities"]).keys()
        and receipt_is_current(db, workspace, receipt) for receipt in receipts
    )


def read_selection(db, frame_ids):
    frames = []
    captures = {}
    for frame_id in frame_ids:
        row = db.execute(SELECT_ARTIFACT, (frame_id,)).fetchone()
        if row is None or not row["selected"] or not row["committed"]:
            raise ConnectorError(404, "evidence_unavailable", "The selected inspection frame is unavailable.")
        key = (row["source_id"], row["configuration_revision"])
        if key not in captures:
            record = db.execute("SELECT record FROM inspection_imports WHERE source_id = ? AND configuration_revision = ?", key).fetchone()
            captures[key] = ImportedCapture.model_validate_json(record["record"])
        capture = captures[key]
        metadata = next(frame for frame in capture.frames if frame.id == frame_id)
        item = {"snapshot": capture.model_dump(mode="json", exclude={"frames", "originals"}),
                "frame": metadata.model_dump(mode="json"),
                "original": next(original.model_dump(mode="json") for original in capture.originals
                                 if original.id == metadata.original_id)}
        frames.append((item, row["pixels"]))
    return frames
