# Google Sheets Support Matrix

This document defines the intended support posture for Google Sheets ingestion in this repository.

## Goal

The MCP should read Google Sheets specs reliably in both:

- private/authenticated mode
- public fallback mode

That support should be explicit, testable, and reflected in error messages.

## Supported Matrix

| Mode | Input shape | Expected behavior | Current status |
|---|---|---|---|
| Private sheet | service account or OAuth credentials available | use Sheets API metadata and values APIs | supported |
| Public sheet | explicit `sheet_name` provided | fall back to public CSV export | supported |
| Public sheet | no `sheet_name`, URL includes `gid` | fall back to public CSV export and synthesize `gid_<gid>` as sheet identifier | supported |
| Public sheet | no `sheet_name`, no `gid`, no metadata access | fail clearly and tell caller to pass `sheet_name` or use a URL with `gid` | supported |

## Important Notes

- Authenticated mode gives the best fidelity because merged-cell metadata comes from the Sheets API.
- Public fallback mode reads exported CSV and does not have merge metadata.
- Public fallback should be treated as a compatibility path, not the highest-fidelity path.
- MCP tools should surface clear warnings when public fallback cannot infer a target sheet.

## Current Contract

Expected `access_mode` values:

- `authenticated`
- `public_fallback`

Expected behavior by layer:

- `reader.py`
  - tries authenticated API path first
  - falls back to public export when metadata or value reads fail
- `GoogleSheetsSpecSource`
  - reports `authenticated` when metadata access succeeds
  - reports `public_fallback` when it must infer target sheet from explicit `sheet_name` or `gid`
- `server.py`
  - should return a warning or a clear structured error when public fallback cannot infer a target sheet

## Row Classification Baseline

The ingestion and workflow pipeline now distinguishes between:

- `element`
  - an implementable spec row that should flow into `plan -> execute -> verify`
- `note`
  - a note or instruction row that should be preserved for traceability, but should not be counted as an implementable item

Current supported note-row heuristics:

- a long instruction-like value is repeated across many columns
- the identifier field looks like a non-element marker such as `その他` or `other`

Expected workflow behavior:

- `research`
  - preserves note rows and exposes their `classification_reasons`
- `plan`
  - excludes note rows from tasks and reports them in `skipped_notes`
- `execute`
  - excludes note rows from execution tasks and reports them in `skipped_notes`
- `verify`
  - excludes note rows from coverage counts and reports them in `skipped_notes`

This baseline is intentionally conservative. If a future client workbook contains different note patterns, add a new heuristic only after validating it against a real workbook and documenting the failure mode.

## Known Limitations

- Public fallback cannot enumerate tabs reliably without authenticated metadata access.
- Public fallback cannot preserve merged-cell semantics the same way authenticated API reads can.
- A public URL without `sheet_name` and without `gid` cannot reliably infer the intended tab.

## Testing Expectations

The test suite should cover at least:

1. authenticated read with inferred first sheet
2. public fallback with explicit `sheet_name`
3. public fallback with `gid`
4. public fallback failure when neither `sheet_name` nor `gid` is available

Live integration coverage should also include:

- a real public URL that resolves through explicit `sheet_name`
- a real public URL that resolves through `gid` without passing `sheet_name`
- a real authenticated workbook where at least one screen contains a repeated cross-column note/instruction row
