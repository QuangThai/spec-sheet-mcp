from spec_sheet_mcp.sheets.parser import (
    detect_language,
    find_header_row,
    normalize_text,
    parse_sheet,
)


def test_normalize_text():
    assert normalize_text("  hello  ") == "hello"
    assert normalize_text("ABC") == "ABC"


def test_detect_language():
    assert detect_language("人気動画ランキング") == "ja"
    assert detect_language("Popular Video Ranking") == "en"
    assert detect_language("") == "unknown"
    assert detect_language("テスト test") == "ja"


def test_find_header_row_english():
    data = [
        ["Screen Name", "Value"],
        ["画面/モジュール名", ""],
        ["No", "Item Name", "Item Type", "Required/Optional", "Display Conditions"],
        ["1", "Popular Video Ranking", "text", "-", "Display the text..."],
    ]
    row_idx = find_header_row(data)
    assert row_idx == 2


def test_find_header_row_japanese():
    data = [
        ["画面名", ""],
        ["No", "項目名", "項目タイプ", "必須/任意", "入力制限", "表示条件", "アクション"],
        ["1", "人気動画ランキング（直近30日）", "text", "-", "-", "テスト条件", "-"],
    ]
    row_idx = find_header_row(data)
    assert row_idx == 1


def test_parse_sheet_preserves_all_columns():
    """Core test: ALL columns are preserved, nothing hardcoded."""
    data = [
        ["Screen: Popular Videos"],
        ["No", "Item Name", "Item Type", "Required/Optional", "Display Conditions", "Actions", "遷移先", "Custom Col"],
        ["1", "Popular Video Ranking", "text", "-", "Display ranking text", "-", "画面A", "val1"],
        ["3", "Video Sort Order", "card", "-", "Sort by clicks", "-", "画面B", "val2"],
        ["3", "Side Menu", "button", "-", "-", "Navigate", "画面C", "val3"],
    ]
    spec = parse_sheet("Test_A001", data)
    assert spec.sheet_name == "Test_A001"
    assert len(spec.items) == 3
    assert len(spec.headers) == 8
    assert "遷移先" in spec.headers
    assert "Custom Col" in spec.headers

    item = spec.items[0]
    assert item.fields["No"] == "1"
    assert item.fields["Item Name"] == "Popular Video Ranking"
    assert item.fields["Item Type"] == "text"
    assert item.fields["遷移先"] == "画面A"
    assert item.fields["Custom Col"] == "val1"


def test_parse_sheet_japanese_all_columns():
    """Japanese spec - every column preserved."""
    data = [
        ["画面/モジュール名"],
        ["No", "項目名", "項目タイプ", "必須/任意", "入力制限", "表示条件", "アクション", "遷移先", "備考"],
        ["1", "人気動画ランキング（直近30日）", "text", "-", "-", "テキスト表示", "-", "-", ""],
    ]
    spec = parse_sheet("人気動画一覧_A001", data)
    assert spec.sheet_name == "人気動画一覧_A001"
    assert len(spec.items) == 1
    assert len(spec.headers) == 9
    assert "項目名" in spec.headers
    assert "表示条件" in spec.headers
    assert "遷移先" in spec.headers
    assert "備考" in spec.headers

    item = spec.items[0]
    assert "項目名" in item.fields
    assert "表示条件" in item.fields


def test_parse_sheet_custom_format():
    """Completely custom column names - should still work."""
    data = [
        ["Feature ID", "Description", "Priority", "Assignee", "Sprint", "Story Points"],
        ["F-001", "User login", "High", "Alice", "Sprint 1", "5"],
        ["F-002", "Dashboard", "Medium", "Bob", "Sprint 2", "8"],
    ]
    spec = parse_sheet("Features", data)
    assert len(spec.items) == 2
    assert spec.headers == ["Feature ID", "Description", "Priority", "Assignee", "Sprint", "Story Points"]
    assert spec.items[0].fields["Feature ID"] == "F-001"
    assert spec.items[0].fields["Assignee"] == "Alice"
    assert spec.items[1].fields["Story Points"] == "8"


def test_parse_empty_sheet():
    spec = parse_sheet("Empty", [])
    assert spec.sheet_name == "Empty"
    assert len(spec.items) == 0
    assert len(spec.headers) == 0


def test_parse_sheet_metadata_rows():
    """Rows above header should be captured as metadata."""
    data = [
        ["Project: MyApp v2.0"],
        ["Updated: 2024-03-15"],
        ["No", "Feature", "Status"],
        ["1", "Login", "Done"],
    ]
    spec = parse_sheet("Test", data)
    assert len(spec.metadata_rows) == 2
    assert spec.metadata_rows[0] == ["Project: MyApp v2.0", "", ""]
    assert spec.header_row_index == 2


def test_parse_sheet_empty_cells_skipped_in_fields():
    """Empty cells should not appear in fields dict."""
    data = [
        ["A", "B", "C"],
        ["val1", "", "val3"],
    ]
    spec = parse_sheet("Test", data)
    assert len(spec.items) == 1
    assert "A" in spec.items[0].fields
    assert "B" not in spec.items[0].fields
    assert "C" in spec.items[0].fields


def test_parse_sheet_duplicate_headers():
    """Duplicate header names should be deduplicated."""
    data = [
        ["Name", "Name", "Value"],
        ["Alice Johnson biography text here", "alice@example.com long address", "100"],
        ["Bob Smith biography text content", "bob@example.com another address", "200"],
        ["Charlie Brown bio text is longer", "charlie@example.com yet another", "300"],
    ]
    spec = parse_sheet("Test", data)
    assert spec.headers[0] == "Name"
    assert spec.headers[1] == "Name_1"
    assert spec.headers[2] == "Value"
