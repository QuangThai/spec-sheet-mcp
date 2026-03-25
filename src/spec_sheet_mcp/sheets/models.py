from pydantic import BaseModel, Field


class SpecItem(BaseModel):
    """A single spec row. All columns are stored dynamically in `fields`.
    No hardcoded column assumptions - preserves every column from the source sheet."""

    row_index: int
    fields: dict[str, str]
    kind: str = "element"
    classification_reasons: list[str] = Field(default_factory=list)

    def get(self, key: str, default: str = "") -> str:
        return self.fields.get(key, default)


class SpecSheet(BaseModel):
    """Parsed spec sheet with dynamic column support."""

    sheet_name: str
    headers: list[str] = Field(default_factory=list)
    header_row_index: int = -1
    items: list[SpecItem] = Field(default_factory=list)
    metadata_rows: list[list[str]] = Field(default_factory=list)
    raw_data: list[list[str]] = Field(default_factory=list)
    column_count: int = 0
    detected_language: str = "unknown"


class SpreadsheetInfo(BaseModel):
    spreadsheet_id: str
    title: str
    sheets: list[str] = Field(default_factory=list)
