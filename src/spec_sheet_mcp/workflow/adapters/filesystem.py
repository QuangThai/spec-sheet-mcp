from pathlib import Path

from spec_sheet_mcp.workflow.contracts import ExecutionReport, ExecutionTaskResult, ProviderConfig
from spec_sheet_mcp.workflow.models import WorkflowContext

from .base import ExecutionAdapter


class FilesystemWorklogExecutionAdapter(ExecutionAdapter):
    """Safe execution adapter that materializes task worklogs on disk."""

    name = "filesystem-worklog"
    description = "Create per-row execution worklogs on the local filesystem."
    category = "local-worklog"
    supported_profiles = ["default"]
    output_formats = ["markdown"]
    supported_execution_modes = ["draft"]
    draft_behavior = "Writes per-task markdown worklogs to the local workflow directory."
    live_behavior = "Not supported."

    def execute(
        self,
        ctx: WorkflowContext,
        report: ExecutionReport,
        workflow_dir: Path,
        profile: str | None = None,
        provider_config: ProviderConfig | None = None,
    ) -> ExecutionReport:
        worklog_dir = workflow_dir / "execution-worklog"
        worklog_dir.mkdir(parents=True, exist_ok=True)

        updated_tasks: list[ExecutionTaskResult] = []
        for task in report.tasks:
            safe_label = (
                task.label.lower().replace("/", "_").replace(" ", "_").replace("__", "_")
            )
            worklog_path = worklog_dir / f"row-{task.row_index}_{safe_label}.md"
            worklog_path.write_text(self._render_task_worklog(ctx, task, profile))

            updated_tasks.append(
                task.model_copy(
                    update={
                        "status": "prepared",
                        "adapter": self.name,
                        "artifact_paths": [str(worklog_path)],
                        "notes": [
                            *task.notes,
                            "Execution worklog created",
                            f"Profile: {profile or 'default'}",
                        ],
                    }
                )
            )

        return report.model_copy(
            update={
                "adapter": self.name,
                "profile": profile or "default",
                "tasks": updated_tasks,
                "notes": [
                    *report.notes,
                    f"Execution adapter '{self.name}' created task worklogs in {worklog_dir}",
                ],
            }
        )

    def _render_task_worklog(
        self, ctx: WorkflowContext, task: ExecutionTaskResult, profile: str | None
    ) -> str:
        lines = [
            f"# Execution Worklog: {task.label}",
            "",
            f"- Spreadsheet: {ctx.spreadsheet_url}",
            f"- Sheet: {ctx.sheet_name}",
            f"- Row: {task.row_index}",
            f"- Adapter: {self.name}",
            f"- Profile: {profile or 'default'}",
            "",
            "## Fields",
        ]
        for key, value in task.fields.items():
            lines.append(f"- **{key}**: {value}")

        lines.extend(
            [
                "",
                "## Planned Status",
                "- [x] Worklog generated",
                "- [ ] Implementation started",
                "- [ ] Verification completed",
            ]
        )
        return "\n".join(lines)
