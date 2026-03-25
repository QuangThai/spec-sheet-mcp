from spec_sheet_mcp.sheets.models import SpecSheet
from spec_sheet_mcp.workflow.contracts import PlanReport, PlanTask
from spec_sheet_mcp.workflow.labels import get_item_label


def build_plan_report(spec: SpecSheet, research_content: str) -> PlanReport:
    tasks = []
    skipped_notes: list[dict[str, object]] = []
    task_index = 1
    for item in spec.items:
        label = get_item_label(item)
        if item.kind != "element":
            skipped_notes.append(
                {
                    "row_index": item.row_index,
                    "label": label,
                    "kind": item.kind,
                    "classification_reasons": item.classification_reasons,
                }
            )
            continue
        tasks.append(
            PlanTask(
                task_id=f"task-{task_index}",
                row_index=item.row_index,
                label=label,
                fields=item.fields,
                steps=[
                    "Create component/module",
                    "Implement logic per spec",
                    "Write tests",
                ],
            )
        )
        task_index += 1

    return PlanReport(
        sheet_name=spec.sheet_name,
        summary=(
            f"Plan for {spec.sheet_name} with {len(tasks)} implementable items across "
            f"{spec.column_count} columns."
        ),
        headers=spec.headers,
        prerequisites=[
            "Development environment setup",
            "Required dependencies installed",
            "Column semantics confirmed with stakeholders",
        ],
        tasks=tasks,
        skipped_notes=skipped_notes,
        testing_strategy=[
            "Unit tests for each component",
            "Integration tests for interactions",
            "Spec compliance verification",
        ],
    )


def generate_plan_output(spec: SpecSheet, research_content: str) -> str:
    report = build_plan_report(spec, research_content)
    sections = []

    sections.append(f"# Implementation Plan: {report.sheet_name}")
    sections.append("")
    sections.append("## Summary")
    sections.append(f"Plan for **{report.sheet_name}** with {len(report.tasks)} items.")
    sections.append("")

    sections.append("## Column Mapping")
    sections.append("| # | Column Header | Sample Values |")
    sections.append("|---|--------------|---------------|")
    for i, header in enumerate(report.headers):
        samples = []
        for item in spec.items[:3]:
            val = item.fields.get(header, "")
            if val:
                samples.append(val[:30])
        sample_str = ", ".join(samples) if samples else "-"
        sections.append(f"| {i} | {header} | {sample_str} |")
    sections.append("")

    sections.append("## Prerequisites")
    for prerequisite in report.prerequisites:
        sections.append(f"- [ ] {prerequisite}")
    sections.append("")

    sections.append("## Implementation Tasks")
    for idx, task in enumerate(report.tasks, 1):
        sections.append(f"### Task {idx}: {task.label}")
        for key, value in task.fields.items():
            display_val = value if len(value) <= 100 else value[:100] + "..."
            sections.append(f"- **{key}**: {display_val}")
        sections.append("- **Steps**:")
        for step_idx, step in enumerate(task.steps, 1):
            sections.append(f"  {step_idx}. {step}")
        sections.append("")

    if report.skipped_notes:
        sections.append("## Skipped Notes / Instructions")
        for item in report.skipped_notes:
            reasons = ", ".join(item.get("classification_reasons", [])) or "n/a"
            sections.append(
                f"- Row {item['row_index']}: {item['label']} ({item['kind']}; reasons: {reasons})"
            )
        sections.append("")

    sections.append("## Testing Strategy")
    for item in report.testing_strategy:
        sections.append(f"- {item}")

    return "\n".join(sections)
