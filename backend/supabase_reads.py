"""Scoped, read-only Supabase queries for agents, with pinned grants and provenance."""

import asyncio
import json
from datetime import UTC, datetime
from uuid import uuid4

from .connector_contracts import ConnectorError
from .connector_reads import receipt_is_current
from .operations_access import conversation_humans, origin_caller_sql, record_sources
from .operations_tasks import require_active
from .platform_config import DiagnosisHalt
from .storage import connect
from .supabase_contracts import EVIDENCE_PREFIX, SupabaseEvidence
from .supabase_protocol import exchange
from .supabase_store import bearer, save_runtime_issue


def audience_matches(db, workspace, conversation, receipt):
    return conversation_humans(db, workspace, conversation) == json.loads(receipt["authorities"]).keys()

# Upstream failures that describe the source rather than the agent's query.
SOURCE_FAILURES = {"source_auth", "source_unavailable", "source_timeout", "source_protocol", "source_limit",
                   "unsupported_capability", "endpoint_not_configured", "oauth_metadata"}


def run_receipts(db, root_id, role):
    return db.execute("""
        SELECT * FROM snapshot_run_receipts WHERE root_id = ? AND role = ? AND source_id GLOB 'supabase-*'
    """, (root_id, role)).fetchall()


def require_receipt(db, workspace, root_id, role, asset, source):
    receipts = db.execute("""
        SELECT * FROM snapshot_run_receipts
        WHERE root_id = ? AND role = ? AND asset_id = ? AND source_id GLOB 'supabase-*'
          AND (? IS NULL OR source_id = ?) ORDER BY source_id LIMIT 2
    """, (root_id, role, asset, source, source)).fetchall()
    if not receipts:
        raise DiagnosisHalt("out_of_scope", "The Supabase project or asset is outside this task's original grant.")
    if len(receipts) > 1:
        raise DiagnosisHalt("source_required", "Specify a Supabase source ID when multiple projects are granted.")
    receipt = receipts[0]
    if not receipt_is_current(db, workspace, receipt):
        raise DiagnosisHalt("source_revoked", "The original Supabase grant changed. Start a new authorized request.")
    return receipt


def scoped_receipt(db, scope, asset, source):
    receipt = require_receipt(db, scope.workspace_id, scope.root_id, scope.agent_id, asset, source)
    if not audience_matches(db, scope.workspace_id, scope.conversation_id, receipt):
        raise DiagnosisHalt("source_revoked", "The conversation audience changed after the Supabase grant was pinned.")
    return receipt


async def retrieve(path, scope, args, check_time):
    def current(db):
        check_time()
        require_active(db, scope)
        return scoped_receipt(db, scope, args.asset_id, source_id)

    source_id = args.source_id
    with connect(path) as db, db:
        db.execute("BEGIN")
        receipt = current(db)
        source_id = receipt["source_id"]

    async def read():
        config, token = await bearer(path, scope.workspace_id, source_id)
        operation = "execute_sql" if args.sql else "list_tables"
        if config.project_ref is None:
            raise ConnectorError(409, "project_required", "Choose a Supabase project for this connector.")
        _, _, _, text, truncated = await exchange(config.project_ref, token, operation, args.sql)
        return config.project_ref, operation, text, truncated

    async def watchdog():
        while True:
            await asyncio.sleep(0.1)
            with connect(path) as db, db:
                db.execute("BEGIN")
                current(db)

    exchange_task = asyncio.create_task(read())
    monitor = asyncio.create_task(watchdog())
    result = None
    try:
        done, _ = await asyncio.wait((monitor, exchange_task), return_when=asyncio.FIRST_COMPLETED)
        if monitor in done:
            monitor.result()
        issue = None
        try:
            result = exchange_task.result()
        except ConnectorError as exc:
            issue = exc
        with connect(path) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current(db)
            if issue is None or issue.code in SOURCE_FAILURES:
                save_runtime_issue(db, source_id, issue)
        if issue:
            raise issue
    except DiagnosisHalt as exc:
        if exc.code == "source_revoked":
            raise ConnectorError(403, "source_revoked", "The grant changed during the Supabase read. Its result is unconfirmed.") from None
        raise
    finally:
        monitor.cancel()
        if not exchange_task.done():
            exchange_task.cancel()
        await asyncio.gather(monitor, exchange_task, return_exceptions=True)

    if result is None:
        raise ConnectorError(502, "source_protocol", "The Supabase read ended without a result.")
    project_ref, operation, text, truncated = result
    return SupabaseEvidence(
        id=EVIDENCE_PREFIX + uuid4().hex, source_id=source_id, asset_id=args.asset_id, project_ref=project_ref,
        configuration_revision=receipt["configuration_revision"], operation=operation,
        sql=args.sql if operation == "execute_sql" else None, result=text, truncated=truncated,
        retrieved_at=datetime.now(UTC),
    ).model_dump(mode="json")


def commit_evidence(db, scope, data):
    receipt = scoped_receipt(db, scope, data["asset_id"], data["source_id"])
    source_key = receipt["source_key"]
    db.execute("INSERT INTO supabase_evidence VALUES (?, ?, ?, ?)",
               (data["id"], source_key, scope.message_id, SupabaseEvidence.model_validate(data).model_dump_json()))
    record_sources(db, scope.message_id, {source_key})


def exact(db, workspace, persona, evidence_id):
    row = db.execute("""
        SELECT receipt.*, e.message_id, e.record, origin.conversation_id
        FROM supabase_evidence e JOIN conversation_turns origin ON origin.id = e.message_id
        JOIN snapshot_run_receipts receipt ON receipt.root_id = origin.task_id
          AND receipt.source_key = e.source_key AND receipt.role = origin.recipient_id
        JOIN workspace_context clock ON clock.workspace_id = origin.workspace_id
          AND clock.run_id = origin.run_id AND clock.context_epoch = origin.context_epoch
        JOIN conversation_members member ON member.workspace_id = origin.workspace_id
          AND member.conversation_id = origin.conversation_id AND member.kind = 'human'
        WHERE e.id = ? AND origin.workspace_id = ? AND member.member_id = ? AND
    """ + origin_caller_sql("origin"), (evidence_id, workspace, persona)).fetchone()
    if row and audience_matches(db, workspace, row["conversation_id"], row) and receipt_is_current(db, workspace, row):
        return json.loads(row["record"])
    return None
