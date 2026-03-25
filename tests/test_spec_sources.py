from spec_sheet_mcp.sheets.models import SpecItem, SpecSheet
from spec_sheet_mcp.spec_sources.models import LoadedSpec, SourceKind, SourceMetadata


def test_loaded_spec_model():
    loaded = LoadedSpec(
        source=SourceMetadata(
            kind=SourceKind.GOOGLE_SHEET,
            identifier="sheet-123",
            title="Sample Spec",
            location="https://docs.google.com/spreadsheets/d/sheet-123/edit",
            access_mode="authenticated",
        ),
        spec=SpecSheet(
            sheet_name="Sheet1",
            headers=["No", "Item Name"],
            items=[SpecItem(row_index=1, fields={"No": "1", "Item Name": "Search"})],
            column_count=2,
            detected_language="en",
        ),
    )

    assert loaded.source.kind == SourceKind.GOOGLE_SHEET
    assert loaded.spec.sheet_name == "Sheet1"
    assert loaded.metadata == {}
