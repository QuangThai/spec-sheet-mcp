from spec_sheet_mcp.sheets.models import SpecSheet
from spec_sheet_mcp.sheets.parser import normalize_text
from spec_sheet_mcp.spec_sources.models import LoadedWorkbookSpec
from spec_sheet_mcp.workflow.contracts import (
    ResearchItem,
    ResearchReport,
    WorkbookNavigationLink,
    WorkbookResearchReport,
    WorkbookResearchScreen,
)
from spec_sheet_mcp.workflow.labels import get_item_label


def build_research_report(spec: SpecSheet, focus_area: str | None = None) -> ResearchReport:
    items = []
    for item in spec.items:
        label = get_item_label(item)
        matched_focus = False
        if focus_area:
            matched_focus = any(focus_area.lower() in v.lower() for v in item.fields.values())

        items.append(
            ResearchItem(
                row_index=item.row_index,
                label=label,
                fields=item.fields,
                kind=item.kind,
                classification_reasons=item.classification_reasons,
                matched_focus_area=matched_focus,
            )
        )

    metadata_preview = []
    for row in spec.metadata_rows:
        non_empty = [c for c in row if c.strip()]
        if non_empty:
            metadata_preview.append(non_empty)

    findings = [
        f"Detected {len(spec.items)} data rows across {spec.column_count} columns.",
        f"Header row index: {spec.header_row_index}.",
    ]
    note_items = [item for item in items if item.kind != "element"]
    if note_items:
        findings.append(
            f"Classified {len(note_items)} rows as notes/instructions "
            "instead of implementable elements."
        )
    if focus_area:
        focus_matches = sum(1 for item in items if item.matched_focus_area)
        findings.append(f"Found {focus_matches} rows matching focus area '{focus_area}'.")

    technical_considerations = [
        "Review all column semantics with stakeholders",
        "Identify required API endpoints",
        "Determine data models needed",
        "Check for cross-item dependencies",
    ]
    if spec.detected_language == "ja":
        technical_considerations.append("Plan bilingual (JP/EN) content handling")

    return ResearchReport(
        sheet_name=spec.sheet_name,
        detected_language=spec.detected_language,
        column_count=spec.column_count,
        header_row_index=spec.header_row_index,
        headers=spec.headers,
        metadata_preview=metadata_preview,
        items=items,
        focus_area=focus_area,
        findings=findings,
        technical_considerations=technical_considerations,
    )


def generate_research_output(spec: SpecSheet, focus_area: str | None = None) -> str:
    report = build_research_report(spec, focus_area)
    sections = []

    sections.append(f"# Research: {report.sheet_name}")
    sections.append(f"**Language**: {report.detected_language}")
    sections.append(f"**Columns**: {report.column_count}")
    sections.append("")

    sections.append("## Sheet Structure")
    if report.headers:
        sections.append(f"**Header row**: {report.header_row_index}")
        sections.append(f"**Headers**: {', '.join(report.headers)}")
    sections.append(f"**Data rows**: {len(report.items)}")
    sections.append("")

    if report.metadata_preview:
        sections.append("## Metadata (rows above header)")
        for i, row in enumerate(report.metadata_preview):
            sections.append(f"- Row {i}: {' | '.join(row)}")
        sections.append("")

    sections.append("## Spec Items")
    for item in report.items:
        sections.append(f"### Row {item.row_index}: {item.label}")
        if item.kind != "element":
            sections.append(f"- **Kind**: {item.kind}")
            if item.classification_reasons:
                sections.append(
                    f"- **Classification Reasons**: {', '.join(item.classification_reasons)}"
                )
        for key, value in item.fields.items():
            display_val = value if len(value) <= 200 else value[:200] + "..."
            sections.append(f"- **{key}**: {display_val}")
        sections.append("")

    if report.focus_area:
        sections.append(f"## Focus Area: {report.focus_area}")
        relevant = [item for item in report.items if item.matched_focus_area]
        if relevant:
            sections.append(f"Found {len(relevant)} items related to '{report.focus_area}':")
            for item in relevant:
                sections.append(f"- {item.label}")
        else:
            sections.append(f"No items directly matching '{report.focus_area}'.")
        sections.append("")

    sections.append("## Findings")
    for finding in report.findings:
        sections.append(f"- {finding}")
    sections.append("")

    sections.append("## Technical Considerations")
    for consideration in report.technical_considerations:
        sections.append(f"- [ ] {consideration}")

    return "\n".join(sections)


def build_workbook_research_report(
    workbook: LoadedWorkbookSpec,
    focus_area: str | None = None,
    validation_profile: str = "default",
) -> WorkbookResearchReport:
    screens: list[WorkbookResearchScreen] = []
    focus_hits = 0
    multilingual_screens = 0
    high_confidence_screens = 0
    navigation_links: list[WorkbookNavigationLink] = []
    outgoing_counts: dict[str, int] = {screen.sheet_name: 0 for screen in workbook.screens}
    incoming_counts: dict[str, int] = {screen.sheet_name: 0 for screen in workbook.screens}
    normalized_screen_names = {
        screen.sheet_name: normalize_text(screen.sheet_name).lower()
        for screen in workbook.screens
    }
    destination_header_aliases = {
        "destination",
        "navigation destination",
        "link target",
        "target",
        "遷移先",
        "遷移",
    }

    for screen in workbook.screens:
        assessment = screen.assessment
        confidence = assessment.confidence if assessment else None
        if confidence == "high":
            high_confidence_screens += 1

        matched_focus_count = 0
        if focus_area:
            focus_lower = focus_area.lower()
            matched_focus_count = sum(
                1
                for item in screen.spec.items
                if any(focus_lower in value.lower() for value in item.fields.values())
            )
            focus_hits += matched_focus_count

        sample_labels = [get_item_label(item) for item in screen.spec.items[:3]]
        warnings: list[str] = []
        if not screen.spec.items:
            warnings.append("no_items_detected")
        if screen.spec.header_row_index < 0:
            warnings.append("header_row_not_detected")
        if assessment and assessment.missing_required_groups:
            warnings.append("missing_required_groups")
        if confidence == "low":
            warnings.append("low_selection_confidence")

        if "+" in screen.spec.detected_language or screen.spec.detected_language == "mixed":
            multilingual_screens += 1

        for item in screen.spec.items:
            label = get_item_label(item)
            for header, value in item.fields.items():
                normalized_header = normalize_text(header).lower()
                normalized_value = normalize_text(value).lower()
                if not normalized_value or normalized_header not in destination_header_aliases:
                    continue

                for candidate_name, normalized_candidate in normalized_screen_names.items():
                    if candidate_name == screen.sheet_name:
                        continue
                    if not normalized_candidate:
                        continue
                    if (
                        normalized_candidate in normalized_value
                        or normalized_value in normalized_candidate
                    ):
                        navigation_links.append(
                            WorkbookNavigationLink(
                                source_sheet_name=screen.sheet_name,
                                source_row_index=item.row_index,
                                source_label=label,
                                destination_sheet_name=candidate_name,
                                via_header=header,
                                raw_value=value,
                            )
                        )
                        outgoing_counts[screen.sheet_name] = (
                            outgoing_counts.get(screen.sheet_name, 0) + 1
                        )
                        incoming_counts[candidate_name] = incoming_counts.get(candidate_name, 0) + 1
                        break

        screens.append(
            WorkbookResearchScreen(
                sheet_name=screen.sheet_name,
                detected_language=screen.spec.detected_language,
                item_count=len(screen.spec.items),
                column_count=screen.spec.column_count,
                header_count=len(screen.spec.headers),
                score=assessment.score if assessment else None,
                confidence=confidence,
                sample_headers=screen.spec.headers[:8],
                sample_labels=sample_labels,
                matched_focus_count=matched_focus_count,
                incoming_links_count=0,
                outgoing_links_count=0,
                warnings=warnings,
            )
        )

    for screen in screens:
        screen.outgoing_links_count = outgoing_counts.get(screen.sheet_name, 0)
        screen.incoming_links_count = incoming_counts.get(screen.sheet_name, 0)

    root_screen_candidates = [
        screen.sheet_name
        for screen in screens
        if screen.incoming_links_count == 0 and screen.outgoing_links_count > 0
    ]
    max_degree = max(
        (
            screen.incoming_links_count + screen.outgoing_links_count
            for screen in screens
        ),
        default=0,
    )
    hub_screen_candidates = [
        screen.sheet_name
        for screen in screens
        if (screen.incoming_links_count + screen.outgoing_links_count) == max_degree
        and max_degree > 0
    ]

    findings = [
        f"Detected {len(workbook.screens)} screen specs across the workbook.",
        f"{high_confidence_screens} screens met high-confidence structural checks.",
    ]
    if multilingual_screens:
        findings.append(
            f"{multilingual_screens} screens appear to contain bilingual or mixed-language content."
        )
    if focus_area:
        findings.append(
            f"Found {focus_hits} rows across the workbook matching focus area '{focus_area}'."
        )
    if navigation_links:
        findings.append(
            f"Detected {len(navigation_links)} probable cross-screen navigation links."
        )
    if root_screen_candidates:
        findings.append(
            f"Identified {len(root_screen_candidates)} root-screen candidates "
            "from outgoing-only links."
        )
    if hub_screen_candidates:
        findings.append(
            f"Identified {len(hub_screen_candidates)} candidate hub screens by link degree."
        )

    technical_considerations = [
        "Review shared field semantics across screens before planning implementation.",
        "Confirm navigation and dependency relationships between screens.",
        "Preserve bilingual columns when deriving downstream engineering tasks.",
        "Run per-screen workflow steps only after choosing the target screen explicitly.",
    ]

    return WorkbookResearchReport(
        spreadsheet_id=workbook.source.identifier,
        spreadsheet_title=workbook.source.title,
        access_mode=workbook.source.access_mode,
        screen_count=len(workbook.screens),
        validation_profile=validation_profile,
        focus_area=focus_area,
        screens=screens,
        navigation_links=navigation_links,
        root_screen_candidates=root_screen_candidates,
        hub_screen_candidates=hub_screen_candidates,
        findings=findings,
        technical_considerations=technical_considerations,
        warnings=(
            ["multiple_plausible_screen_specs"]
            if sum(1 for screen in screens if screen.confidence in {"high", "medium"}) > 1
            else []
        ),
    )


def generate_workbook_research_output(
    workbook: LoadedWorkbookSpec,
    focus_area: str | None = None,
    validation_profile: str = "default",
) -> str:
    report = build_workbook_research_report(
        workbook,
        focus_area=focus_area,
        validation_profile=validation_profile,
    )
    sections = [
        f"# Workbook Research: {report.spreadsheet_title or report.spreadsheet_id}",
        f"**Access mode**: {report.access_mode}",
        f"**Screens**: {report.screen_count}",
        f"**Validation profile**: {report.validation_profile}",
        "",
        "## Findings",
    ]

    for finding in report.findings:
        sections.append(f"- {finding}")

    sections.extend(["", "## Screen Overview"])
    for screen in report.screens:
        sections.append(f"### {screen.sheet_name}")
        confidence = screen.confidence or "unknown"
        sections.append(
            f"- Items: {screen.item_count} | Columns: {screen.column_count} | "
            f"Confidence: {confidence}"
        )
        if screen.sample_labels:
            sections.append(f"- Sample labels: {', '.join(screen.sample_labels)}")
        if screen.warnings:
            sections.append(f"- Warnings: {', '.join(screen.warnings)}")

    if report.navigation_links:
        sections.extend(["", "## Navigation Links"])
        for link in report.navigation_links:
            sections.append(
                f"- {link.source_sheet_name} row {link.source_row_index} "
                f"({link.source_label}) -> {link.destination_sheet_name} via {link.via_header}"
            )

    if report.root_screen_candidates:
        sections.extend(["", "## Root Screen Candidates"])
        for screen_name in report.root_screen_candidates:
            sections.append(f"- {screen_name}")

    if report.hub_screen_candidates:
        sections.extend(["", "## Hub Screen Candidates"])
        for screen_name in report.hub_screen_candidates:
            sections.append(f"- {screen_name}")

    sections.extend(["", "## Technical Considerations"])
    for consideration in report.technical_considerations:
        sections.append(f"- [ ] {consideration}")

    return "\n".join(sections)
