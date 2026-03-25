from enum import Enum
from uuid import uuid4

from pydantic import BaseModel, Field


class WorkflowState(str, Enum):
    IDLE = "idle"
    RESEARCHING = "researching"
    PLANNING = "planning"
    EXECUTING = "executing"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    FAILED = "failed"


class WorkflowContext(BaseModel):
    spreadsheet_url: str
    sheet_name: str
    validation_profile_name: str | None = None
    validation_profile_config: dict[str, object] | None = None
    run_id: str = Field(default_factory=lambda: str(uuid4()))
    state: WorkflowState = WorkflowState.IDLE
    discussion_output: str | None = None
    research_output: str | None = None
    plan_output: str | None = None
    execution_output: str | None = None
    verification_output: str | None = None
    last_request_id: str | None = None
    updated_at: str | None = None
    errors: list[str] = Field(default_factory=list)
