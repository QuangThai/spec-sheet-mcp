import csv
import io
import re

import httpx
from googleapiclient.discovery import build

from spec_sheet_mcp.auth.factory import get_credentials

from .models import SpreadsheetInfo


def extract_spreadsheet_id(url_or_id: str) -> str:
    patterns = [
        r"/spreadsheets/d/([a-zA-Z0-9-_]+)",
        r"^([a-zA-Z0-9-_]{20,})$",
    ]
    for pattern in patterns:
        match = re.search(pattern, url_or_id)
        if match:
            return match.group(1)
    raise ValueError(f"Cannot extract spreadsheet ID from: {url_or_id}")


def extract_gid(url: str) -> str | None:
    match = re.search(r"[#&?]gid=(\d+)", url)
    if match:
        return match.group(1)
    return None


def get_sheets_service():
    credentials = get_credentials()
    return build("sheets", "v4", credentials=credentials)


def get_spreadsheet_info(url_or_id: str) -> SpreadsheetInfo:
    service = get_sheets_service()
    spreadsheet_id = extract_spreadsheet_id(url_or_id)

    result = service.spreadsheets().get(spreadsheetId=spreadsheet_id).execute()
    sheet_names = [s["properties"]["title"] for s in result.get("sheets", [])]

    return SpreadsheetInfo(
        spreadsheet_id=spreadsheet_id,
        title=result.get("properties", {}).get("title", ""),
        sheets=sheet_names,
    )


def read_public_sheet_data(
    url_or_id: str, sheet_name: str | None = None, gid: str | None = None
) -> list[list[str]]:
    """Read a publicly accessible sheet via CSV export.

    This fallback is intended for public links when authenticated API access is
    unavailable. It supports either a `sheet_name` or a `gid`.
    """

    spreadsheet_id = extract_spreadsheet_id(url_or_id)
    if not sheet_name and not gid:
        gid = extract_gid(url_or_id)

    if not sheet_name and not gid:
        raise ValueError("Public sheet fallback requires a sheet_name or gid")

    params = {"format": "csv"}
    if sheet_name:
        url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/gviz/tq"
        params["tqx"] = "out:csv"
        params["sheet"] = sheet_name
    else:
        url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export"
        params["gid"] = gid or ""

    response = httpx.get(url, params=params, follow_redirects=True, timeout=20.0)
    response.raise_for_status()
    return list(csv.reader(io.StringIO(response.text)))


def read_sheet_data(url_or_id: str, sheet_name: str) -> list[list[str]]:
    service = get_sheets_service()
    spreadsheet_id = extract_spreadsheet_id(url_or_id)

    result = (
        service.spreadsheets()
        .values()
        .get(
            spreadsheetId=spreadsheet_id,
            range=sheet_name,
            valueRenderOption="FORMATTED_VALUE",
        )
        .execute()
    )
    return result.get("values", [])


def read_sheet_with_merges(url_or_id: str, sheet_name: str) -> list[list[str]]:
    """Read sheet data and fill in merged cell values."""
    service = get_sheets_service()
    spreadsheet_id = extract_spreadsheet_id(url_or_id)

    spreadsheet = (
        service.spreadsheets()
        .get(spreadsheetId=spreadsheet_id, includeGridData=False)
        .execute()
    )

    target_sheet = None
    for sheet in spreadsheet.get("sheets", []):
        if sheet["properties"]["title"] == sheet_name:
            target_sheet = sheet
            break

    raw_data = read_sheet_data(url_or_id, sheet_name)
    if not raw_data:
        return raw_data

    if target_sheet:
        merges = target_sheet.get("merges", [])
        max_cols = max(len(row) for row in raw_data) if raw_data else 0
        for row in raw_data:
            while len(row) < max_cols:
                row.append("")

        for merge in merges:
            start_row = merge.get("startRowIndex", 0)
            end_row = merge.get("endRowIndex", start_row + 1)
            start_col = merge.get("startColumnIndex", 0)
            end_col = merge.get("endColumnIndex", start_col + 1)

            if start_row < len(raw_data) and start_col < len(raw_data[start_row]):
                value = raw_data[start_row][start_col]
                for r in range(start_row, min(end_row, len(raw_data))):
                    for c in range(start_col, min(end_col, max_cols)):
                        if r < len(raw_data) and c < len(raw_data[r]):
                            raw_data[r][c] = value

    return raw_data


def read_sheet_with_fallback(
    url_or_id: str, sheet_name: str | None = None
) -> tuple[str, list[list[str]]]:
    """Read a sheet via authenticated API first, then fall back to public export.

    Returns the resolved sheet identifier and raw rows.
    """

    try:
        if sheet_name is None:
            info = get_spreadsheet_info(url_or_id)
            if not info.sheets:
                raise ValueError("No sheets found in spreadsheet")
            sheet_name = info.sheets[0]

        return sheet_name, read_sheet_with_merges(url_or_id, sheet_name)
    except Exception:
        resolved_gid = extract_gid(url_or_id)
        if sheet_name:
            return sheet_name, read_public_sheet_data(url_or_id, sheet_name=sheet_name)
        if resolved_gid:
            synthetic_name = f"gid_{resolved_gid}"
            return synthetic_name, read_public_sheet_data(url_or_id, gid=resolved_gid)
        raise
