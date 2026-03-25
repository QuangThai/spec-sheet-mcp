from pydantic import BaseModel, Field


class ResearchItem(BaseModel):
    row_index: int
    label: str
    fields: dict[str, str] = Field(default_factory=dict)
    kind: str = "element"
    classification_reasons: list[str] = Field(default_factory=list)
    matched_focus_area: bool = False


class ResearchReport(BaseModel):
    sheet_name: str
    detected_language: str
    column_count: int
    header_row_index: int
    headers: list[str] = Field(default_factory=list)
    metadata_preview: list[list[str]] = Field(default_factory=list)
    items: list[ResearchItem] = Field(default_factory=list)
    focus_area: str | None = None
    findings: list[str] = Field(default_factory=list)
    technical_considerations: list[str] = Field(default_factory=list)


class WorkbookResearchScreen(BaseModel):
    sheet_name: str
    detected_language: str
    item_count: int
    column_count: int
    header_count: int
    score: float | None = None
    confidence: str | None = None
    sample_headers: list[str] = Field(default_factory=list)
    sample_labels: list[str] = Field(default_factory=list)
    matched_focus_count: int = 0
    incoming_links_count: int = 0
    outgoing_links_count: int = 0
    warnings: list[str] = Field(default_factory=list)


class WorkbookNavigationLink(BaseModel):
    source_sheet_name: str
    source_row_index: int
    source_label: str
    destination_sheet_name: str
    via_header: str
    raw_value: str


class WorkbookDiscussionReport(BaseModel):
    spreadsheet_id: str
    spreadsheet_title: str = ""
    validation_profile: str = "default"
    selected_screens: list[str] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    recommended_next_step: str = ""


class WorkbookResearchReport(BaseModel):
    spreadsheet_id: str
    spreadsheet_title: str = ""
    access_mode: str = "unknown"
    screen_count: int = 0
    validation_profile: str = "default"
    focus_area: str | None = None
    screens: list[WorkbookResearchScreen] = Field(default_factory=list)
    navigation_links: list[WorkbookNavigationLink] = Field(default_factory=list)
    root_screen_candidates: list[str] = Field(default_factory=list)
    hub_screen_candidates: list[str] = Field(default_factory=list)
    findings: list[str] = Field(default_factory=list)
    technical_considerations: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class PlanTask(BaseModel):
    task_id: str
    row_index: int
    label: str
    fields: dict[str, str] = Field(default_factory=dict)
    steps: list[str] = Field(default_factory=list)


class PlanReport(BaseModel):
    sheet_name: str
    summary: str
    headers: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    tasks: list[PlanTask] = Field(default_factory=list)
    skipped_notes: list[dict[str, object]] = Field(default_factory=list)
    testing_strategy: list[str] = Field(default_factory=list)


class ExecutionTaskResult(BaseModel):
    row_index: int
    label: str
    status: str
    fields: dict[str, str] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)
    adapter: str | None = None
    artifact_paths: list[str] = Field(default_factory=list)
    external_refs: list[str] = Field(default_factory=list)


class ProviderConfig(BaseModel):
    provider: str
    mode: str = "draft"
    target: str | None = None
    project: str | None = None
    repository: str | None = None
    team: str | None = None
    base_url: str | None = None
    token_env_var: str | None = None
    additional: dict[str, str] = Field(default_factory=dict)

    def summary(self) -> dict[str, str]:
        summary = {
            "provider": self.provider,
            "mode": self.mode,
        }
        optional_fields = {
            "target": self.target,
            "project": self.project,
            "repository": self.repository,
            "team": self.team,
            "base_url": self.base_url,
            "token_env_var": self.token_env_var,
        }
        for key, value in optional_fields.items():
            if value:
                summary[key] = value
        if self.additional:
            summary["additional_keys"] = ",".join(sorted(self.additional))
        return summary


class ExecutionReport(BaseModel):
    sheet_name: str
    mode: str
    requested_step: int | None = None
    adapter: str | None = None
    profile: str | None = None
    execution_mode: str = "draft"
    provider_config: dict[str, str] = Field(default_factory=dict)
    tasks: list[ExecutionTaskResult] = Field(default_factory=list)
    skipped_notes: list[dict[str, object]] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    work_items: list["WorkItemResult"] = Field(default_factory=list)


class WorkItem(BaseModel):
    item_id: str
    source_row_index: int
    title: str
    description: str
    acceptance_criteria: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    priority: str = "medium"
    assignee_hint: str | None = None
    dependencies: list[str] = Field(default_factory=list)
    source_fields: dict[str, str] = Field(default_factory=dict)
    provider_metadata: dict[str, str] = Field(default_factory=dict)


class WorkItemPlan(BaseModel):
    sheet_name: str
    profile: str | None = None
    items: list[WorkItem] = Field(default_factory=list)


class WorkItemResult(BaseModel):
    item_id: str
    title: str
    provider: str
    status: str
    provider_request_id: str | None = None
    external_id: str | None = None
    url: str | None = None
    artifact_paths: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class VerificationItemResult(BaseModel):
    row_index: int
    label: str
    referenced: bool
    status: str
    fields_count: int


class VerificationSummary(BaseModel):
    total_items: int
    referenced_items: int
    missing_items: int
    coverage_percent: float


class VerificationReport(BaseModel):
    sheet_name: str
    summary: VerificationSummary
    results: list[VerificationItemResult] = Field(default_factory=list)
    skipped_notes: list[dict[str, object]] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
