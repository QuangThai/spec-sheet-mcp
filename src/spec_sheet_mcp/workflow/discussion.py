from spec_sheet_mcp.spec_sources.models import WorkbookSummary
from spec_sheet_mcp.workflow.contracts import WorkbookDiscussionReport


def build_workbook_discussion_report(
    summary: WorkbookSummary,
    *,
    selected_screens: list[str] | None = None,
    decisions: list[str] | None = None,
    assumptions: list[str] | None = None,
    open_questions: list[str] | None = None,
    ambiguities: list[str] | None = None,
    validation_profile: str = "default",
) -> WorkbookDiscussionReport:
    available_screens = {screen.sheet_name for screen in summary.screens}
    chosen_screens = selected_screens or []

    unknown_screens = [
        screen_name for screen_name in chosen_screens if screen_name not in available_screens
    ]
    if unknown_screens:
        raise ValueError(
            "Unknown screens in selected_screens: " + ", ".join(sorted(unknown_screens))
        )

    normalized_ambiguities = list(ambiguities or [])
    if summary.warnings and "multiple_plausible_screen_specs" in summary.warnings:
        normalized_ambiguities.append(
            "Workbook contains multiple plausible screens; choose explicit targets "
            "before per-screen planning."
        )
    if not chosen_screens:
        normalized_ambiguities.append(
            "No target screens selected yet; downstream planning should stay at workbook scope."
        )

    recommended_next_step = (
        "Call workflow_research(spreadsheet_url, sheet_name) for the selected screen."
        if chosen_screens
        else "Select one or more target screens, then call workflow_research() per screen."
    )

    return WorkbookDiscussionReport(
        spreadsheet_id=summary.spreadsheet_id,
        spreadsheet_title=summary.spreadsheet_title,
        validation_profile=validation_profile,
        selected_screens=chosen_screens,
        decisions=list(decisions or []),
        assumptions=list(assumptions or []),
        open_questions=list(open_questions or []),
        ambiguities=normalized_ambiguities,
        recommended_next_step=recommended_next_step,
    )


def generate_workbook_discussion_output(report: WorkbookDiscussionReport) -> str:
    sections = [
        f"# Workbook Discussion: {report.spreadsheet_title or report.spreadsheet_id}",
        f"**Validation profile**: {report.validation_profile}",
        "",
        "## Selected Screens",
    ]

    if report.selected_screens:
        for screen_name in report.selected_screens:
            sections.append(f"- {screen_name}")
    else:
        sections.append("- No explicit screen selected yet")

    sections.extend(["", "## Decisions"])
    if report.decisions:
        for decision in report.decisions:
            sections.append(f"- {decision}")
    else:
        sections.append("- No decisions recorded")

    sections.extend(["", "## Assumptions"])
    if report.assumptions:
        for assumption in report.assumptions:
            sections.append(f"- {assumption}")
    else:
        sections.append("- No assumptions recorded")

    sections.extend(["", "## Open Questions"])
    if report.open_questions:
        for question in report.open_questions:
            sections.append(f"- {question}")
    else:
        sections.append("- No open questions recorded")

    sections.extend(["", "## Ambiguities"])
    if report.ambiguities:
        for ambiguity in report.ambiguities:
            sections.append(f"- {ambiguity}")
    else:
        sections.append("- No unresolved ambiguities recorded")

    sections.extend(["", "## Recommended Next Step", report.recommended_next_step])

    return "\n".join(sections)
