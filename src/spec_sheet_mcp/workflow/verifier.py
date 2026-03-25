from spec_sheet_mcp.sheets.models import SpecSheet
from spec_sheet_mcp.workflow.contracts import (
    VerificationItemResult,
    VerificationReport,
    VerificationSummary,
)
from spec_sheet_mcp.workflow.labels import get_item_label


def build_verification_report(
    spec: SpecSheet,
    execution_content: str,
) -> VerificationReport:
    implementable_items = [item for item in spec.items if item.kind == "element"]
    skipped_notes = [
        {
            "row_index": item.row_index,
            "label": get_item_label(item),
            "kind": item.kind,
            "classification_reasons": item.classification_reasons,
        }
        for item in spec.items
        if item.kind != "element"
    ]
    total = len(implementable_items)
    referenced = 0
    results = []

    for item in implementable_items:
        label = get_item_label(item)
        mentioned = label.lower() in execution_content.lower()
        if mentioned:
            referenced += 1
        results.append(
            VerificationItemResult(
                row_index=item.row_index,
                label=label,
                referenced=mentioned,
                status="PASS" if mentioned else "FAIL",
                fields_count=len(item.fields),
            )
        )

    recommendations = []
    missing_items = total - referenced
    if missing_items:
        recommendations.append(f"Address {missing_items} missing items")
    if skipped_notes:
        recommendations.append(
            "Review "
            f"{len(skipped_notes)} note/instruction rows separately from implementable coverage"
        )
    recommendations.append("Cross-reference with original sheet for accuracy")
    recommendations.append("Verify all column data was correctly implemented")

    coverage = round((referenced / total * 100), 1) if total > 0 else 0.0
    return VerificationReport(
        sheet_name=spec.sheet_name,
        summary=VerificationSummary(
            total_items=total,
            referenced_items=referenced,
            missing_items=missing_items,
            coverage_percent=coverage,
        ),
        results=results,
        skipped_notes=skipped_notes,
        recommendations=recommendations,
    )


def generate_verification_output(
    spec: SpecSheet,
    execution_content: str,
) -> str:
    report = build_verification_report(spec, execution_content)
    sections = []
    sections.append(f"# Verification Report: {report.sheet_name}")
    sections.append("")

    sections.append("## Summary")
    sections.append(f"- **Total implementable spec items**: {report.summary.total_items}")
    sections.append(f"- **Referenced in execution**: {report.summary.referenced_items}")
    sections.append(f"- **Not referenced**: {report.summary.missing_items}")
    sections.append(f"- **Coverage**: {report.summary.coverage_percent:.1f}%")
    sections.append("")

    not_referenced = [r for r in report.results if not r.referenced]
    if not_referenced:
        sections.append("## Missing Items (not found in execution)")
        for r in not_referenced:
            sections.append(f"- Row {r.row_index}: **{r.label}** ({r.fields_count} fields)")
        sections.append("")

    if report.skipped_notes:
        sections.append("## Skipped Notes / Instructions")
        for item in report.skipped_notes:
            reasons = ", ".join(item.get("classification_reasons", [])) or "n/a"
            sections.append(
                f"- Row {item['row_index']}: {item['label']} ({item['kind']}; reasons: {reasons})"
            )
        sections.append("")

    sections.append("## All Items")
    for r in report.results:
        sections.append(f"- [{r.status}] Row {r.row_index}: {r.label}")
    sections.append("")

    sections.append("## Recommendations")
    for recommendation in report.recommendations:
        sections.append(f"- {recommendation}")

    return "\n".join(sections)
