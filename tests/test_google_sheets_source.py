from spec_sheet_mcp.sheets.models import SpecItem, SpecSheet
from spec_sheet_mcp.spec_sources.google_sheets import GoogleSheetsSpecSource
from spec_sheet_mcp.spec_sources.selection import SpecSelectionError


def test_google_sheets_source_public_fallback(monkeypatch):
    def fail_info(url_or_id):
        raise RuntimeError("no credentials")

    def fake_read(url_or_id, sheet_name=None):
        assert sheet_name == "Spec"
        return "Spec", [["No", "Item Name"], ["1", "Search"]]

    def fake_parse(sheet_name, data):
        assert sheet_name == "Spec"
        assert data[1][1] == "Search"
        return SpecSheet(
            sheet_name=sheet_name,
            headers=["No", "Item Name"],
            items=[SpecItem(row_index=1, fields={"No": "1", "Item Name": "Search"})],
            column_count=2,
            detected_language="en",
        )

    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.get_spreadsheet_info", fail_info)
    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.read_sheet_with_fallback", fake_read)
    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.parse_sheet", fake_parse)

    source = GoogleSheetsSpecSource(
        "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit",
        sheet_name="Spec",
    )
    loaded = source.load()

    assert loaded.source.access_mode == "public_fallback"
    assert loaded.metadata["sheet_name"] == "Spec"


def test_google_sheets_source_authenticated_access_mode(monkeypatch):
    class FakeInfo:
        title = "Spec Book"
        sheets = ["Spec"]

    def fake_info(url_or_id):
        return FakeInfo()

    def fake_read(url_or_id, sheet_name=None):
        assert sheet_name == "Spec"
        return "Spec", [["No", "Item Name"], ["1", "Search"]]

    def fake_parse(sheet_name, data):
        return SpecSheet(
            sheet_name=sheet_name,
            headers=["No", "Item Name"],
            items=[SpecItem(row_index=1, fields={"No": "1", "Item Name": "Search"})],
            column_count=2,
            detected_language="en",
        )

    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.get_spreadsheet_info", fake_info)
    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.read_sheet_with_fallback", fake_read)
    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.parse_sheet", fake_parse)

    loaded = GoogleSheetsSpecSource(
        "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit"
    ).load()

    assert loaded.source.access_mode == "authenticated"
    assert loaded.source.title == "Spec Book"
    assert loaded.metadata["sheet_name"] == "Spec"


def test_google_sheets_source_auto_selects_best_authenticated_sheet(monkeypatch):
    class FakeInfo:
        title = "Spec Book"
        sheets = ["Overview", "Spec JA", "Notes"]

    def fake_info(url_or_id):
        return FakeInfo()

    def fake_read(url_or_id, sheet_name=None):
        rows = {
            "Overview": [["Summary", "Value"], ["Owner", "Client"]],
            "Spec JA": [
                ["No", "項目名", "項目タイプ", "必須/任意", "入力制限", "備考"],
                ["1", "動画タイトル", "text", "必須", "100文字以内", "表示する"],
            ],
            "Notes": [["メモ"], ["確認中"]],
        }
        return sheet_name, rows[sheet_name]

    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.get_spreadsheet_info", fake_info)
    monkeypatch.setattr(
        "spec_sheet_mcp.spec_sources.google_sheets.read_sheet_with_fallback", fake_read
    )

    loaded = GoogleSheetsSpecSource(
        "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit"
    ).load()

    assert loaded.spec.sheet_name == "Spec JA"
    assert loaded.metadata["selection_mode"] == "policy_auto"
    assert loaded.metadata["selection_report"]["selected_sheet_name"] == "Spec JA"


def test_google_sheets_source_raises_on_ambiguous_authenticated_candidates(monkeypatch):
    class FakeInfo:
        title = "Spec Book"
        sheets = ["Spec EN", "Spec JA"]

    def fake_info(url_or_id):
        return FakeInfo()

    def fake_read(url_or_id, sheet_name=None):
        rows = {
            "Spec EN": [
                ["No", "Item Name", "Type", "Required", "Notes"],
                ["1", "Title", "text", "Yes", "Shown"],
            ],
            "Spec JA": [
                ["No", "項目名", "項目タイプ", "必須/任意", "備考"],
                ["1", "タイトル", "text", "必須", "表示する"],
            ],
        }
        return sheet_name, rows[sheet_name]

    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.get_spreadsheet_info", fake_info)
    monkeypatch.setattr(
        "spec_sheet_mcp.spec_sources.google_sheets.read_sheet_with_fallback", fake_read
    )

    try:
        GoogleSheetsSpecSource(
            "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit"
        ).load()
        assert False, "Expected ambiguous spec selection to raise"
    except SpecSelectionError as exc:
        assert exc.code == "spec_selection_ambiguous"
        assert exc.report.ambiguity_detected is True
        assert len(exc.report.candidates) == 2


def test_google_sheets_source_strict_en_profile_prefers_english_candidate(monkeypatch):
    class FakeInfo:
        title = "Spec Book"
        sheets = ["Spec EN", "Spec JA"]

    def fake_info(url_or_id):
        return FakeInfo()

    def fake_read(url_or_id, sheet_name=None):
        rows = {
            "Spec EN": [
                ["No", "Item Name", "Type", "Required", "Notes"],
                ["1", "Title", "text", "Yes", "Shown"],
            ],
            "Spec JA": [
                ["No", "項目名", "項目タイプ", "必須/任意", "備考"],
                ["1", "タイトル", "text", "必須", "表示する"],
            ],
        }
        return sheet_name, rows[sheet_name]

    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.get_spreadsheet_info", fake_info)
    monkeypatch.setattr(
        "spec_sheet_mcp.spec_sources.google_sheets.read_sheet_with_fallback", fake_read
    )

    loaded = GoogleSheetsSpecSource(
        "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit",
        validation_profile="strict_en",
    ).load()

    assert loaded.spec.sheet_name == "Spec EN"
    assert loaded.metadata["validation_profile"] == "strict_en"


def test_google_sheets_source_rejects_unknown_validation_profile():
    try:
        GoogleSheetsSpecSource(
            "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit",
            validation_profile="does_not_exist",
        ).load()
        assert False, "Expected unknown validation profile to fail"
    except ValueError as exc:
        assert "Unknown validation profile" in str(exc)


def test_google_sheets_source_preview_selection_reports_ambiguity(monkeypatch):
    class FakeInfo:
        title = "Spec Book"
        sheets = ["Spec EN", "Spec JA"]

    def fake_info(url_or_id):
        return FakeInfo()

    def fake_read(url_or_id, sheet_name=None):
        rows = {
            "Spec EN": [
                ["No", "Item Name", "Type", "Required", "Notes"],
                ["1", "Title", "text", "Yes", "Shown"],
            ],
            "Spec JA": [
                ["No", "項目名", "項目タイプ", "必須/任意", "備考"],
                ["1", "タイトル", "text", "必須", "表示する"],
            ],
        }
        return sheet_name, rows[sheet_name]

    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.get_spreadsheet_info", fake_info)
    monkeypatch.setattr(
        "spec_sheet_mcp.spec_sources.google_sheets.read_sheet_with_fallback", fake_read
    )

    preview = GoogleSheetsSpecSource(
        "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit"
    ).preview_selection()

    assert preview["selection"]["ambiguity_detected"] is True
    assert len(preview["selection"]["candidates"]) == 2


def test_google_sheets_source_load_workbook_reads_all_authenticated_sheets(monkeypatch):
    class FakeInfo:
        title = "Spec Book"
        sheets = ["Screen A", "Screen B"]

    def fake_info(url_or_id):
        return FakeInfo()

    def fake_read(url_or_id, sheet_name=None):
        rows = {
            "Screen A": [["No", "Item Name"], ["1", "Search"]],
            "Screen B": [["No", "Item Name"], ["1", "History"]],
        }
        return sheet_name, rows[sheet_name]

    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.get_spreadsheet_info", fake_info)
    monkeypatch.setattr(
        "spec_sheet_mcp.spec_sources.google_sheets.read_sheet_with_fallback", fake_read
    )

    workbook = GoogleSheetsSpecSource(
        "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit"
    ).load_workbook()

    assert workbook.source.title == "Spec Book"
    assert workbook.metadata["screen_count"] == 2
    assert [screen.sheet_name for screen in workbook.screens] == ["Screen A", "Screen B"]
    assert workbook.screens[0].assessment is not None


def test_google_sheets_source_summarize_workbook_reports_screen_warnings(monkeypatch):
    class FakeInfo:
        title = "Spec Book"
        sheets = ["Screen A", "Screen B"]

    def fake_info(url_or_id):
        return FakeInfo()

    def fake_read(url_or_id, sheet_name=None):
        rows = {
            "Screen A": [["No", "Item Name", "Type"], ["1", "Search", "text"]],
            "Screen B": [["Notes"], ["draft only"]],
        }
        return sheet_name, rows[sheet_name]

    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.get_spreadsheet_info", fake_info)
    monkeypatch.setattr(
        "spec_sheet_mcp.spec_sources.google_sheets.read_sheet_with_fallback", fake_read
    )

    summary = GoogleSheetsSpecSource(
        "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit"
    ).summarize_workbook()

    assert summary.spreadsheet_title == "Spec Book"
    assert summary.screen_count == 2
    assert summary.confidence_counts["high"] >= 1
    assert summary.screens[1].sheet_name == "Screen B"
    assert "missing_required_groups" in summary.screens[1].warnings


def test_google_sheets_source_public_fallback_with_gid(monkeypatch):
    def fail_info(url_or_id):
        raise RuntimeError("no credentials")

    def fake_read(url_or_id, sheet_name=None):
        assert sheet_name == "gid_12345"
        return "gid_12345", [["No", "Item Name"], ["1", "Search"]]

    def fake_parse(sheet_name, data):
        return SpecSheet(
            sheet_name=sheet_name,
            headers=["No", "Item Name"],
            items=[SpecItem(row_index=1, fields={"No": "1", "Item Name": "Search"})],
            column_count=2,
            detected_language="en",
        )

    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.get_spreadsheet_info", fail_info)
    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.read_sheet_with_fallback", fake_read)
    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.parse_sheet", fake_parse)

    source = GoogleSheetsSpecSource(
        "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit#gid=12345"
    )
    loaded = source.load()

    assert loaded.source.access_mode == "public_fallback"
    assert loaded.metadata["sheet_name"] == "gid_12345"


def test_google_sheets_source_public_fallback_requires_sheet_name_or_gid(monkeypatch):
    def fail_info(url_or_id):
        raise RuntimeError("no credentials")

    monkeypatch.setattr("spec_sheet_mcp.spec_sources.google_sheets.get_spreadsheet_info", fail_info)

    try:
        GoogleSheetsSpecSource(
            "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit"
        ).load()
        assert False, "Should raise when public fallback has no sheet_name or gid"
    except ValueError as exc:
        assert "sheet_name or gid" in str(exc)
