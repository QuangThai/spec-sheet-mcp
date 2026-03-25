import httpx

from spec_sheet_mcp.sheets.reader import (
    extract_gid,
    extract_spreadsheet_id,
    read_public_sheet_data,
    read_sheet_with_fallback,
)


def test_extract_from_url():
    url = "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit"
    assert extract_spreadsheet_id(url) == "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms"


def test_extract_from_url_with_gid():
    url = "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit#gid=0"
    assert extract_spreadsheet_id(url) == "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms"


def test_extract_gid():
    url = "https://docs.google.com/spreadsheets/d/abc1234567890123456789/edit#gid=12345"
    assert extract_gid(url) == "12345"


def test_extract_from_id():
    sid = "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms"
    assert extract_spreadsheet_id(sid) == sid


def test_extract_invalid():
    try:
        extract_spreadsheet_id("not-valid")
        assert False, "Should raise ValueError"
    except ValueError:
        pass


def test_read_public_sheet_data_by_sheet_name(monkeypatch):
    captured = {}

    def fake_get(url, params, follow_redirects, timeout):
        captured["url"] = url
        captured["params"] = params
        request = httpx.Request("GET", url)
        return httpx.Response(200, text="No,Item Name\n1,Search\n", request=request)

    monkeypatch.setattr("spec_sheet_mcp.sheets.reader.httpx.get", fake_get)

    rows = read_public_sheet_data(
        "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit",
        sheet_name="Spec",
    )
    assert rows == [["No", "Item Name"], ["1", "Search"]]
    assert captured["params"]["sheet"] == "Spec"


def test_read_sheet_with_fallback_uses_public_export(monkeypatch):
    def fail_info(url_or_id):
        raise RuntimeError("auth unavailable")

    def fake_public(url_or_id, sheet_name=None, gid=None):
        assert sheet_name == "Spec"
        return [["No", "Item Name"], ["1", "Search"]]

    monkeypatch.setattr("spec_sheet_mcp.sheets.reader.get_spreadsheet_info", fail_info)
    monkeypatch.setattr("spec_sheet_mcp.sheets.reader.read_public_sheet_data", fake_public)

    sheet_name, rows = read_sheet_with_fallback("https://docs.google.com/spreadsheets/d/test/edit", "Spec")
    assert sheet_name == "Spec"
    assert rows[1][1] == "Search"


def test_read_sheet_with_fallback_uses_gid_when_sheet_name_missing(monkeypatch):
    def fail_info(url_or_id):
        raise RuntimeError("auth unavailable")

    def fake_public(url_or_id, sheet_name=None, gid=None):
        assert sheet_name is None
        assert gid == "12345"
        return [["No", "Item Name"], ["1", "Search"]]

    monkeypatch.setattr("spec_sheet_mcp.sheets.reader.get_spreadsheet_info", fail_info)
    monkeypatch.setattr("spec_sheet_mcp.sheets.reader.read_public_sheet_data", fake_public)

    sheet_name, rows = read_sheet_with_fallback(
        "https://docs.google.com/spreadsheets/d/test/edit#gid=12345"
    )
    assert sheet_name == "gid_12345"
    assert rows[1][1] == "Search"


def test_read_sheet_with_fallback_raises_without_sheet_name_or_gid(monkeypatch):
    def fail_info(url_or_id):
        raise RuntimeError("auth unavailable")

    monkeypatch.setattr("spec_sheet_mcp.sheets.reader.get_spreadsheet_info", fail_info)

    try:
        read_sheet_with_fallback("https://docs.google.com/spreadsheets/d/test/edit")
        assert False, "Should raise when public fallback has no sheet_name or gid"
    except RuntimeError:
        pass
