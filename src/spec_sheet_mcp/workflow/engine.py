import json
from datetime import datetime, timezone
from pathlib import Path

from spec_sheet_mcp.config import settings

from .models import WorkflowContext, WorkflowState


class WorkflowEngine:
    def __init__(self, output_dir: Path | None = None):
        self.output_dir = output_dir or settings.workflow_output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def _context_path(self, spreadsheet_id: str, sheet_name: str) -> Path:
        safe_name = f"{spreadsheet_id}_{sheet_name}".replace("/", "_").replace(" ", "_")
        return self.output_dir / safe_name

    def _ensure_workflow_dir(self, ctx: WorkflowContext) -> Path:
        from spec_sheet_mcp.sheets.reader import extract_spreadsheet_id

        try:
            sid = extract_spreadsheet_id(ctx.spreadsheet_url)
        except ValueError:
            sid = ctx.spreadsheet_url.replace("/", "_").replace(" ", "_")
        wdir = self._context_path(sid, ctx.sheet_name)
        wdir.mkdir(parents=True, exist_ok=True)
        return wdir

    def get_workflow_dir(self, ctx: WorkflowContext) -> Path:
        return self._ensure_workflow_dir(ctx)

    def save_context(self, ctx: WorkflowContext) -> Path:
        wdir = self._ensure_workflow_dir(ctx)
        ctx_file = wdir / "context.json"
        ctx.updated_at = self._timestamp()
        ctx_file.write_text(ctx.model_dump_json(indent=2))
        return ctx_file

    def load_context(self, spreadsheet_url: str, sheet_name: str) -> WorkflowContext | None:
        sid = self._workflow_key(spreadsheet_url)
        ctx_file = self._context_path(sid, sheet_name) / "context.json"
        if ctx_file.exists():
            return WorkflowContext.model_validate_json(ctx_file.read_text())
        return None

    def list_workflows(self) -> list[dict[str, object]]:
        workflows = []
        for workflow_dir in sorted(self.output_dir.iterdir()):
            if not workflow_dir.is_dir():
                continue
            ctx_file = workflow_dir / "context.json"
            if not ctx_file.exists():
                continue
            ctx = WorkflowContext.model_validate_json(ctx_file.read_text())
            workflows.append(
                {
                    "run_id": ctx.run_id,
                    "sheet_name": ctx.sheet_name,
                    "spreadsheet_url": ctx.spreadsheet_url,
                    "state": ctx.state.value,
                    "updated_at": ctx.updated_at,
                    "last_request_id": ctx.last_request_id,
                    "workflow_dir": str(workflow_dir),
                    "audit_log_path": str(workflow_dir / "audit.jsonl"),
                }
            )
        return workflows

    def get_audit_log_path(self, spreadsheet_url: str, sheet_name: str) -> Path:
        workflow_dir = self._context_path(self._workflow_key(spreadsheet_url), sheet_name)
        return workflow_dir / "audit.jsonl"

    def save_phase_output(self, ctx: WorkflowContext, phase: str, content: str) -> Path:
        wdir = self._ensure_workflow_dir(ctx)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        output_file = wdir / f"{phase}_{timestamp}.md"
        output_file.write_text(content)

        latest = wdir / f"{phase}.md"
        latest.write_text(content)

        return output_file

    def save_phase_artifacts(
        self, ctx: WorkflowContext, phase: str, markdown: str, report: dict
    ) -> dict[str, Path]:
        wdir = self._ensure_workflow_dir(ctx)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

        markdown_timestamped = wdir / f"{phase}_{timestamp}.md"
        markdown_timestamped.write_text(markdown)
        markdown_latest = wdir / f"{phase}.md"
        markdown_latest.write_text(markdown)

        json_timestamped = wdir / f"{phase}_{timestamp}.json"
        json_timestamped.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        json_latest = wdir / f"{phase}.json"
        json_latest.write_text(json.dumps(report, ensure_ascii=False, indent=2))

        return {
            "markdown": markdown_timestamped,
            "markdown_latest": markdown_latest,
            "json": json_timestamped,
            "json_latest": json_latest,
        }

    def append_audit_event(
        self,
        ctx: WorkflowContext,
        *,
        event_type: str,
        request_id: str | None = None,
        phase: str | None = None,
        details: dict[str, object] | None = None,
    ) -> Path:
        wdir = self._ensure_workflow_dir(ctx)
        audit_file = wdir / "audit.jsonl"
        entry = {
            "timestamp": self._timestamp(),
            "run_id": ctx.run_id,
            "request_id": request_id,
            "event_type": event_type,
            "phase": phase,
            "state": ctx.state.value,
            "sheet_name": ctx.sheet_name,
            "spreadsheet_url": ctx.spreadsheet_url,
            "details": details or {},
        }
        with audit_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self._trim_jsonl_file(
            audit_file,
            max_events=settings.workflow_audit_log_max_events,
        )
        return audit_file

    def transition(self, ctx: WorkflowContext, new_state: WorkflowState) -> WorkflowContext:
        valid_transitions = {
            WorkflowState.IDLE: [WorkflowState.RESEARCHING],
            WorkflowState.RESEARCHING: [WorkflowState.PLANNING, WorkflowState.FAILED],
            WorkflowState.PLANNING: [WorkflowState.EXECUTING, WorkflowState.FAILED],
            WorkflowState.EXECUTING: [WorkflowState.VERIFYING, WorkflowState.FAILED],
            WorkflowState.VERIFYING: [WorkflowState.COMPLETED, WorkflowState.FAILED],
            WorkflowState.FAILED: [WorkflowState.IDLE],
            WorkflowState.COMPLETED: [WorkflowState.IDLE],
        }

        allowed = valid_transitions.get(ctx.state, [])
        if new_state not in allowed:
            raise ValueError(
                f"Invalid transition: {ctx.state} -> {new_state}. "
                f"Allowed: {[s.value for s in allowed]}"
            )

        ctx.state = new_state
        self.save_context(ctx)
        return ctx

    def _timestamp(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def _workflow_key(self, spreadsheet_url: str) -> str:
        from spec_sheet_mcp.sheets.reader import extract_spreadsheet_id

        try:
            return extract_spreadsheet_id(spreadsheet_url)
        except ValueError:
            return spreadsheet_url.replace("/", "_").replace(" ", "_")

    @staticmethod
    def _trim_jsonl_file(path: Path, *, max_events: int) -> None:
        if max_events <= 0 or not path.exists():
            return
        lines = path.read_text(encoding="utf-8").splitlines()
        if len(lines) <= max_events:
            return
        trimmed = "\n".join(lines[-max_events:]) + "\n"
        path.write_text(trimmed, encoding="utf-8")
