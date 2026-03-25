from spec_sheet_mcp.sheets.models import SpecItem, SpecSheet
from spec_sheet_mcp.sheets.parser import classify_item_fields
from spec_sheet_mcp.spec_sources.models import (
    LoadedWorkbookSpec,
    SourceKind,
    SourceMetadata,
    WorkbookScreen,
)
from spec_sheet_mcp.workflow.executor import build_execution_report
from spec_sheet_mcp.workflow.planner import build_plan_report
from spec_sheet_mcp.workflow.research import (
    build_research_report,
    build_workbook_research_report,
)
from spec_sheet_mcp.workflow.verifier import build_verification_report


def _sample_spec() -> SpecSheet:
    return SpecSheet(
        sheet_name="Spec_A001",
        headers=["No", "Item Name", "Notes"],
        header_row_index=0,
        column_count=3,
        detected_language="en",
        items=[
            SpecItem(row_index=1, fields={"No": "1", "Item Name": "Search", "Notes": "Required"}),
            SpecItem(row_index=2, fields={"No": "2", "Item Name": "Filter", "Notes": "Optional"}),
        ],
    )


def test_build_research_report():
    report = build_research_report(_sample_spec(), focus_area="search")
    assert report.sheet_name == "Spec_A001"
    assert report.focus_area == "search"
    assert any(item.matched_focus_area for item in report.items)


def test_classify_item_fields_marks_repeated_instruction_row_as_note():
    fields = {
        "No": "その他",
        "項目名": "この画面にはタグのカルーセルは不要。検索枠は残して、検索結果はホーム画面で確認する。",
        "項目タイプ": "この画面にはタグのカルーセルは不要。検索枠は残して、検索結果はホーム画面で確認する。",
        "必須/任意": "この画面にはタグのカルーセルは不要。検索枠は残して、検索結果はホーム画面で確認する。",
        "入力制限": "この画面にはタグのカルーセルは不要。検索枠は残して、検索結果はホーム画面で確認する。",
        "備考": "この画面にはタグのカルーセルは不要。検索枠は残して、検索結果はホーム画面で確認する。",
    }

    kind, reasons = classify_item_fields(fields)

    assert kind == "note"
    assert "repeated_long_instruction_across_columns" in reasons


def test_build_workbook_research_report():
    workbook = LoadedWorkbookSpec(
        source=SourceMetadata(
            kind=SourceKind.GOOGLE_SHEET,
            identifier="sheet-123",
            title="Spec Book",
            access_mode="authenticated",
        ),
        screens=[
            WorkbookScreen(sheet_name="Spec_A001", spec=_sample_spec()),
            WorkbookScreen(
                sheet_name="Spec_A002",
                spec=SpecSheet(
                    sheet_name="Spec_A002",
                    headers=["No", "Item Name", "Notes"],
                    header_row_index=0,
                    column_count=3,
                    detected_language="ja+en",
                    items=[
                        SpecItem(
                            row_index=1,
                            fields={"No": "1", "Item Name": "History", "Notes": "Shown"},
                        )
                    ],
                ),
            ),
        ],
    )

    report = build_workbook_research_report(
        workbook,
        focus_area="search",
        validation_profile="default",
    )
    assert report.spreadsheet_id == "sheet-123"
    assert report.screen_count == 2
    assert report.validation_profile == "default"
    assert report.screens[0].sheet_name == "Spec_A001"
    assert any("screen specs" in finding for finding in report.findings)


def test_build_workbook_research_report_detects_navigation_links():
    workbook = LoadedWorkbookSpec(
        source=SourceMetadata(
            kind=SourceKind.GOOGLE_SHEET,
            identifier="sheet-123",
            title="Spec Book",
            access_mode="authenticated",
        ),
        screens=[
            WorkbookScreen(
                sheet_name="Screen A",
                spec=SpecSheet(
                    sheet_name="Screen A",
                    headers=["No", "項目名", "遷移先"],
                    header_row_index=0,
                    column_count=3,
                    detected_language="ja+en",
                    items=[
                        SpecItem(
                            row_index=1,
                            fields={"No": "1", "項目名": "CTA", "遷移先": "Screen B"},
                        )
                    ],
                ),
            ),
            WorkbookScreen(
                sheet_name="Screen B",
                spec=SpecSheet(
                    sheet_name="Screen B",
                    headers=["No", "Item Name"],
                    header_row_index=0,
                    column_count=2,
                    detected_language="en",
                    items=[SpecItem(row_index=1, fields={"No": "1", "Item Name": "History"})],
                ),
            ),
        ],
    )

    report = build_workbook_research_report(workbook)

    assert len(report.navigation_links) == 1
    assert report.navigation_links[0].source_sheet_name == "Screen A"
    assert report.navigation_links[0].destination_sheet_name == "Screen B"
    assert report.screens[0].outgoing_links_count == 1
    assert report.screens[1].incoming_links_count == 1
    assert report.root_screen_candidates == ["Screen A"]
    assert report.hub_screen_candidates == ["Screen A", "Screen B"]


def test_build_plan_report():
    report = build_plan_report(_sample_spec(), "research")
    assert len(report.tasks) == 2
    assert report.tasks[0].task_id == "task-1"


def test_build_plan_report_skips_note_items():
    spec = SpecSheet(
        sheet_name="Spec_A001",
        headers=["No", "Item Name", "Notes"],
        header_row_index=0,
        column_count=3,
        detected_language="en",
        items=[
            SpecItem(row_index=1, fields={"No": "1", "Item Name": "Search"}, kind="element"),
            SpecItem(
                row_index=2,
                fields={"No": "other", "Item Name": "Do not build tag carousel here."},
                kind="note",
                classification_reasons=["repeated_long_instruction_across_columns"],
            ),
        ],
    )

    report = build_plan_report(spec, "research")
    assert len(report.tasks) == 1
    assert report.tasks[0].label == "Search"
    assert len(report.skipped_notes) == 1


def test_build_execution_report():
    report = build_execution_report(_sample_spec(), "plan")
    assert report.mode == "full"
    assert report.tasks[0].status == "pending"


def test_build_verification_report():
    report = build_verification_report(_sample_spec(), "Search")
    assert report.summary.total_items == 2
    assert report.summary.referenced_items == 1
