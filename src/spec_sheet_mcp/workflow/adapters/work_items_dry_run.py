import json
from pathlib import Path

from spec_sheet_mcp.workflow.contracts import ExecutionReport, ProviderConfig, WorkItemResult
from spec_sheet_mcp.workflow.models import WorkflowContext
from spec_sheet_mcp.workflow.work_items import build_work_item_plan

from .base import ExecutionAdapter


class DryRunWorkItemsExecutionAdapter(ExecutionAdapter):
    """Vendor-neutral dry-run adapter for future Jira/GitHub/Linear integrations."""

    name = "dry-run-work-items"
    description = "Generate vendor-neutral work item drafts as JSON artifacts."
    category = "work-item-draft"
    supported_profiles = ["default", "github", "linear", "jira"]
    output_formats = ["json"]
    supported_execution_modes = ["draft"]
    draft_behavior = (
        "Writes vendor-neutral work item JSON artifacts without contacting "
        "external providers."
    )
    live_behavior = "Not supported."

    def execute(
        self,
        ctx: WorkflowContext,
        report: ExecutionReport,
        workflow_dir: Path,
        profile: str | None = None,
        provider_config: ProviderConfig | None = None,
    ) -> ExecutionReport:
        work_items_dir = workflow_dir / "work-items"
        work_items_dir.mkdir(parents=True, exist_ok=True)

        plan = build_work_item_plan(report, profile=profile)
        plan_path = work_items_dir / "work_items.json"
        plan_path.write_text(plan.model_dump_json(indent=2))

        results = []
        updated_tasks = []
        for item, task in zip(plan.items, report.tasks, strict=False):
            artifact_path = work_items_dir / f"{item.item_id}.json"
            artifact_path.write_text(json.dumps(item.model_dump(), ensure_ascii=False, indent=2))

            results.append(
                WorkItemResult(
                    item_id=item.item_id,
                    title=item.title,
                    provider=self.name,
                    status="planned",
                    artifact_paths=[str(artifact_path)],
                    notes=["Dry-run only. No external provider was called."],
                )
            )
            updated_tasks.append(
                task.model_copy(
                    update={
                        "status": "planned",
                        "adapter": self.name,
                        "artifact_paths": [*task.artifact_paths, str(artifact_path)],
                        "notes": [
                            *task.notes,
                            "Work item draft generated",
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
                "work_items": results,
                "notes": [
                    *report.notes,
                    f"Dry-run work item plan written to {plan_path}",
                ],
            }
        )
