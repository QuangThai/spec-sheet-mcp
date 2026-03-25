from spec_sheet_mcp.sheets.models import SpecItem

PREFERRED_LABEL_KEYS = (
    "item name",
    "item_name",
    "name",
    "title",
    "項目名",
    "項目",
)


def get_item_label(item: SpecItem) -> str:
    """Pick a stable human-readable label from dynamic row fields."""
    lowered = {key.lower(): value for key, value in item.fields.items()}
    for candidate in PREFERRED_LABEL_KEYS:
        if candidate in lowered and lowered[candidate]:
            return lowered[candidate]

    return next(iter(item.fields.values()), f"Row {item.row_index}")
