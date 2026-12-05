import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictInt, StringConstraints, field_validator, model_validator

from .connector_contracts import AssetID, ConnectorInput, Label, PreviewIssue, SnapshotGrant, SnapshotIngestion

INSPECTION_SOURCE = "inspection-media"
ImageID = Annotated[str, StringConstraints(pattern=r"^img_[a-f0-9]{32}$")]
Identity = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Pixel = Annotated[int, Field(ge=0)]
Box = tuple[Pixel, Pixel, Pixel, Pixel]
Temperature = Annotated[float, Field(ge=-273.15)]
POAIrradiance = Annotated[float, Field(ge=0, strict=True)]
WindSpeed = Annotated[float, Field(ge=0, strict=True)]
ViewingAngle = Annotated[float, Field(ge=0, le=90, strict=True)]
RADIOMETRY_FIELDS = ("t_min_c", "t_max_c", "t_ref_median_c", "delta_t_c", "emissivity",
                     "radiometry_scope", "radiometry_roi", "radiometry_asset_ids")
OFFSET_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)")


def require_null_radiometry(metadata):
    if any(getattr(metadata, name, None) is not None for name in RADIOMETRY_FIELDS):
        raise ValueError("Unsupported radiometry fields must be null")


class FrameGeometry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    modality: Literal["RGB", "IR"]
    media_type: Literal["image/jpeg"] = "image/jpeg"
    width_px: int = Field(gt=0, le=2048)
    height_px: int = Field(gt=0, le=2048)
    target_roi: Box
    reference_roi: Box | None
    target_module_ids: tuple[Identity, ...] = Field(min_length=1, max_length=26)

    @model_validator(mode="after")
    def check_rois(self):
        for roi in (self.target_roi, self.reference_roi):
            if roi is not None:
                left, top, right, bottom = roi
                if not (left < right <= self.width_px and top < bottom <= self.height_px):
                    raise ValueError("Frame ROI must be inside the image and have positive area")
        if self.reference_roi is not None:
            l1, t1, r1, b1 = self.target_roi
            l2, t2, r2, b2 = self.reference_roi
            if max(l1, l2) < min(r1, r2) and max(t1, t2) < min(b1, b2):
                raise ValueError("The target and reference ROIs must be distinct")
        if len(set(self.target_module_ids)) != len(self.target_module_ids):
            raise ValueError("A visible module may only be mapped once")
        return self


class FootprintBounds(BaseModel):
    """The string's drawn footprint, recorded on imports made against the removed simulator's farm map."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False)

    x: float
    y: float
    width: Annotated[float, Field(gt=0)]
    height: Annotated[float, Field(gt=0)]

MAX_FRAME_BYTES = 512 * 1024
MAX_FRAME_PIXELS = 960 * 544
MAX_FRAMES = 4
MAX_VIDEO_BYTES = 6 * 1024 * 1024
MAX_UPLOAD_BYTES = MAX_VIDEO_BYTES + 4
UPLOAD_SECONDS = 10
WORKSPACE_MEDIA_BYTES = 64 * 1024 * 1024
MediaView = Literal["rgb_wide", "rgb_detail", "ir_wide", "ir_detail"]
Offset = Annotated[StrictInt, Field(ge=0, lt=4000, multiple_of=250)]


class FrameMapping(ConnectorInput):
    view: MediaView
    target_roi: tuple[Annotated[StrictInt, Field(ge=0)], Annotated[StrictInt, Field(ge=0)],
                      Annotated[StrictInt, Field(ge=0)], Annotated[StrictInt, Field(ge=0)]]
    target_module_ids: tuple[AssetID, ...] = Field(min_length=1, max_length=26)
    offset_ms: Offset | None = None


class ImportConditions(ConnectorInput):
    model_config = {"extra": "forbid", "allow_inf_nan": False}

    captured_at: AwareDatetime | None
    media_provenance: Literal["generated", "prerecorded"]
    radiometry_provenance: Literal["unavailable"]
    t_min_c: Temperature | None = None
    t_max_c: Temperature | None = None
    t_ref_median_c: Temperature | None = None
    delta_t_c: float | None = None
    emissivity: Annotated[float, Field(gt=0, le=1)] | None = None
    poa_w_m2: POAIrradiance | None = None
    wind_m_s: WindSpeed | None = None
    viewing_angle_deg: ViewingAngle | None = None

    @model_validator(mode="after")
    def validate_radiometry(self):
        require_null_radiometry(self)
        return self



    @field_validator("captured_at", mode="before")
    @classmethod
    def validate_civil_time(cls, value):
        if value is not None and not isinstance(value, datetime):
            try:
                if not isinstance(value, str) or not OFFSET_TIME.fullmatch(value) or value.endswith("-00:00"):
                    raise ValueError
                datetime.fromisoformat(value)
            except (ValueError, OverflowError):
                raise ValueError("Use an ISO 8601 capture time with an explicit UTC offset or leave it unknown.") from None
        return value


class InspectionImportConfig(ImportConditions):
    kind: Literal["inspection_media"]
    name: Label
    format: Literal["jpeg", "y4m"]
    asset_id: AssetID
    frames: list[FrameMapping] = Field(min_length=1, max_length=MAX_FRAMES)

    @model_validator(mode="after")
    def check_selection(self):
        keys = [(frame.view, frame.offset_ms) for frame in self.frames]
        if self.format == "jpeg":
            if len(set(keys)) != len(keys) or any(offset is not None for _, offset in keys):
                raise ValueError("Choose a distinct view for each JPEG, without video offsets.")
        elif (len({offset for _, offset in keys}) != len(keys)
              or any(offset is None or not view.startswith("rgb_") for view, offset in keys)):
            raise ValueError("Choose distinct RGB video offsets on the 250 ms frame grid.")
        return self


class ImportArtifact(ConnectorInput):
    id: ImageID
    media_type: Literal["image/jpeg", "application/octet-stream"]
    sha256: str
    byte_count: int


class ImportedFrame(ImportArtifact):
    original_id: ImageID
    view: MediaView
    geometry: FrameGeometry
    offset_ms: Offset | None


class ImportedCapture(ImportConditions):
    id: str
    source_id: str
    configuration_revision: int
    asset_id: AssetID
    target_footprint: FootprintBounds | None = None
    reference_asset_id: None = None
    aligned: Literal[False] = False
    source_kind: Literal["inspection_snapshot"] = "inspection_snapshot"
    metadata_attribution: Literal["operator_declared"] = "operator_declared"
    tested_at: AwareDatetime
    video_duration_ms: int | None = None
    originals: list[ImportArtifact]
    frames: list[ImportedFrame]
    quality_caveats: list[str]


class InspectionImportPreview(ConnectorInput):
    revision: int
    configuration_revision: int
    tested_at: AwareDatetime
    passed: bool
    issues: list[PreviewIssue]
    discovered_assets: list[AssetID]
    capture: ImportedCapture | None


class InspectionImportConnector(ConnectorInput):
    id: str
    name: str
    kind: Literal["inspection_media"] = "inspection_media"
    revision: int
    configuration_revision: int
    config: InspectionImportConfig
    enabled: bool
    health: Literal["untested", "healthy", "failed"]
    capabilities: list[Literal["get_selected_frames"]] = ["get_selected_frames"]
    resources: list[AssetID]
    grants: list[SnapshotGrant]
    last_test: InspectionImportPreview | None
    ingestion: SnapshotIngestion | None
