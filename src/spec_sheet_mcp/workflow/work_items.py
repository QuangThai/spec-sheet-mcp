from spec_sheet_mcp.workflow.contracts import ExecutionReport, WorkItem, WorkItemPlan


def build_work_item_plan(
    report: ExecutionReport,
    profile: str | None = None,
) -> WorkItemPlan:
    items = []
    for task in report.tasks:
        labels = ["spec-driven"]
        if task.fields.get("Type"):
            labels.append(task.fields["Type"])

        items.append(
            WorkItem(
                item_id=f"row-{task.row_index}",
                source_row_index=task.row_index,
                title=task.label,
                description=_build_description(task),
                acceptance_criteria=[
                    "Implementation matches the originating spec row",
                    "Tests or validation artifacts are produced",
                    "Verification can trace coverage back to the source row",
                ],
                labels=labels,
                priority=_infer_priority(task.fields),
                source_fields=task.fields,
            )
        )

    return WorkItemPlan(
        sheet_name=report.sheet_name,
        profile=profile,
        items=items,
    )


def _build_description(task) -> str:
    lines = [f"Create work item for spec row {task.row_index}: {task.label}", "", "Source fields:"]
    for key, value in task.fields.items():
        lines.append(f"- {key}: {value}")
    return "\n".join(lines)


def _infer_priority(fields: dict[str, str]) -> str:
    joined = " ".join(fields.values()).lower()
    if "required" in joined or "必須" in joined:
        return "high"
    if "optional" in joined or "任意" in joined:
        return "low"
    return "medium"
