"""Dynamic spec sheet parser.

Core principle: NEVER assume column names or structure.
Read what the sheet actually contains, preserve everything faithfully.
The LLM agent will interpret the meaning - our job is accurate data extraction.
"""

import unicodedata

from .models import SpecItem, SpecSheet


def normalize_text(text: str) -> str:
    """Normalize Unicode (fullwidth -> halfwidth) and strip whitespace."""
    text = unicodedata.normalize("NFKC", text)
    return text.strip()


def detect_language(text: str) -> str:
    """Detect if text is primarily Japanese or English."""
    jp_count = sum(
        1 for c in text if "\u3000" <= c <= "\u9fff" or "\uff00" <= c <= "\uffef"
    )
    total = len(text.strip())
    if total == 0:
        return "unknown"
    return "ja" if jp_count / total > 0.3 else "en"


def _row_uniqueness_score(row: list[str]) -> float:
    """Score a row on how likely it is to be a header row.

    Headers tend to have:
    - Many non-empty cells
    - Mostly unique values
    - Short text per cell (labels, not content)
    - No purely numeric cells
    """
    cells = [normalize_text(str(c)) for c in row]
    non_empty = [c for c in cells if c]
    if len(non_empty) < 2:
        return 0.0

    unique_count = len(set(c.lower() for c in non_empty))
    uniqueness = unique_count / len(non_empty) if non_empty else 0

    avg_len = sum(len(c) for c in non_empty) / len(non_empty)
    length_score = 1.0 if avg_len < 30 else 0.5 if avg_len < 60 else 0.2

    numeric_count = sum(1 for c in non_empty if c.replace(".", "").isdigit())
    numeric_penalty = 1.0 - (numeric_count / len(non_empty)) if non_empty else 1.0

    coverage = len(non_empty) / len(cells) if cells else 0

    return uniqueness * length_score * numeric_penalty * coverage * len(non_empty)


def find_header_row(data: list[list[str]]) -> int:
    """Find the most likely header row by scoring each row.

    Returns the row index, or -1 if no good header found.
    """
    if not data:
        return -1

    best_row = -1
    best_score = 0.0

    for row_idx, row in enumerate(data):
        score = _row_uniqueness_score(row)
        if score > best_score:
            best_score = score
            best_row = row_idx

    min_threshold = 2.0
    if best_score < min_threshold:
        return -1

    return best_row


def parse_sheet(sheet_name: str, data: list[list[str]]) -> SpecSheet:
    """Parse a sheet into a SpecSheet with fully dynamic columns.

    No column name assumptions. Every column the sheet contains
    is preserved as-is in the output.
    """
    if not data:
        return SpecSheet(sheet_name=sheet_name)

    max_cols = max(len(row) for row in data) if data else 0
    for row in data:
        while len(row) < max_cols:
            row.append("")

    header_idx = find_header_row(data)

    if header_idx < 0:
        return SpecSheet(
            sheet_name=sheet_name,
            raw_data=data,
            column_count=max_cols,
            detected_language=_detect_sheet_language(data),
        )

    headers = [normalize_text(str(c)) for c in data[header_idx]]

    deduped_headers: list[str] = []
    seen: dict[str, int] = {}
    for h in headers:
        key = h if h else "column"
        if key in seen:
            seen[key] += 1
            deduped_headers.append(f"{key}_{seen[key]}")
        else:
            seen[key] = 0
            deduped_headers.append(key)

    metadata_rows = data[:header_idx] if header_idx > 0 else []

    items: list[SpecItem] = []
    for row_idx in range(header_idx + 1, len(data)):
        row = data[row_idx]
        non_empty = [c for c in row if normalize_text(str(c))]
        if not non_empty:
            continue

        fields: dict[str, str] = {}
        for col_idx, header in enumerate(deduped_headers):
            if col_idx < len(row):
                value = normalize_text(str(row[col_idx]))
                if value:
                    fields[header] = value

        if fields:
            item_kind, reasons = classify_item_fields(fields)
            items.append(
                SpecItem(
                    row_index=row_idx,
                    fields=fields,
                    kind=item_kind,
                    classification_reasons=reasons,
                )
            )

    return SpecSheet(
        sheet_name=sheet_name,
        headers=deduped_headers,
        header_row_index=header_idx,
        items=items,
        metadata_rows=metadata_rows,
        raw_data=data,
        column_count=max_cols,
        detected_language=_detect_sheet_language(data),
    )


def _detect_sheet_language(data: list[list[str]]) -> str:
    """Detect the dominant language of the sheet."""
    sample = ""
    for row in data[:10]:
        for cell in row:
            sample += str(cell) + " "
            if len(sample) > 500:
                break
    return detect_language(sample)


def classify_item_fields(fields: dict[str, str]) -> tuple[str, list[str]]:
    """Classify a parsed row as an implementable element or a note/instruction.

    The parser remains permissive and preserves all fields. This classification is
    only a quality gate for downstream planning so repeated instruction rows don't
    become implementation tasks.
    """
    values = [normalize_text(value) for value in fields.values() if normalize_text(value)]
    if not values:
        return "element", []

    normalized_values = [value.lower() for value in values]
    unique_values = {value for value in normalized_values if value}
    reasons: list[str] = []

    repeated_long_value = False
    if unique_values:
        longest_value = max(unique_values, key=len)
        repeated_count = sum(1 for value in normalized_values if value == longest_value)
        if len(longest_value) >= 40 and repeated_count >= 4:
            repeated_long_value = True
            reasons.append("repeated_long_instruction_across_columns")

    identifier_candidates = {
        normalize_text(fields.get(key, "")).lower()
        for key in ("No", "No_1", "no", "no_1")
        if fields.get(key)
    }
    if identifier_candidates & {"その他", "other"}:
        reasons.append("non_element_identifier")

    if repeated_long_value and reasons:
        return "note", reasons

    return "element", reasons
