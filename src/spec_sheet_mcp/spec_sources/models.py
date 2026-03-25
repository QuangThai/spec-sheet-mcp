from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from spec_sheet_mcp.sheets.models import SpecSheet


class SourceKind(str, Enum):
    GOOGLE_SHEET = "google_sheet"


class SourceMetadata(BaseModel):
    kind: SourceKind
    identifier: str
    title: str = ""
    location: str = ""
    access_mode: str = "unknown"
    extra: dict[str, str] = Field(default_factory=dict)


class LoadedSpec(BaseModel):
    source: SourceMetadata
    spec: SpecSheet
    metadata: dict[str, object] = Field(default_factory=dict)


class WorkbookScreen(BaseModel):
    sheet_name: str
    spec: SpecSheet
    assessment: "SpecCandidateAssessment | None" = None


class LoadedWorkbookSpec(BaseModel):
    source: SourceMetadata
    screens: list[WorkbookScreen] = Field(default_factory=list)
    metadata: dict[str, object] = Field(default_factory=dict)


class WorkbookScreenSummary(BaseModel):
    sheet_name: str
    item_count: int
    column_count: int
    header_count: int
    header_row_index: int
    detected_language: str
    score: float | None = None
    confidence: str | None = None
    matched_column_groups: list[str] = Field(default_factory=list)
    missing_required_groups: list[str] = Field(default_factory=list)
    sample_headers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class WorkbookSummary(BaseModel):
    spreadsheet_id: str
    spreadsheet_title: str = ""
    access_mode: str = "unknown"
    screen_count: int = 0
    validation_profile: str = "default"
    validation_profile_description: str = ""
    confidence_counts: dict[str, int] = Field(default_factory=dict)
    screens: list[WorkbookScreenSummary] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SpecSelectionPolicy(BaseModel):
    required_column_groups: list[str] = Field(default_factory=list)
    preferred_column_groups: list[str] = Field(default_factory=list)
    header_aliases: dict[str, list[str]] = Field(default_factory=dict)
    minimum_data_rows: int = 1
    minimum_score: float = 8.0
    ambiguity_score_delta: float = 2.0
    fail_on_ambiguity: bool = True


class SpecValidationProfile(BaseModel):
    name: str
    description: str = ""
    policy: SpecSelectionPolicy


class SpecCandidateAssessment(BaseModel):
    sheet_name: str
    score: float
    confidence: str
    matched_column_groups: list[str] = Field(default_factory=list)
    missing_required_groups: list[str] = Field(default_factory=list)
    header_count: int = 0
    item_count: int = 0
    header_row_index: int = -1
    detected_language: str = "unknown"
    reasons: list[str] = Field(default_factory=list)


class SpecSelectionReport(BaseModel):
    strategy: str
    selected_sheet_name: str | None = None
    confidence: str = "unknown"
    candidates: list[SpecCandidateAssessment] = Field(default_factory=list)
    ambiguity_detected: bool = False
    ambiguity_reason: str | None = None
