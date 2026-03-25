# CLAUDE.md

Read [AGENTS.md](/Users/mac/Desktop/Workspace/personal/spec-sheet-mcp/AGENTS.md) first for shared repo rules.

## Project Focus

This repo is building a bounded-context MCP server for spec-driven delivery, not a general-purpose company mega-server.

## What Matters Most

- Keep context small and changes incremental.
- Prefer architecture and contracts that let new sources and execution adapters be added later.
- Preserve current MCP tool compatibility unless the task explicitly allows breaking changes.

## Commands

```bash
.venv/bin/python -m pytest tests -q
.venv/bin/python -m ruff check src tests
.venv/bin/python -m spec_sheet_mcp
```

## Claude-Specific Guidance

- Before substantial edits, inspect the relevant module boundaries first.
- When changing workflow behavior, update both structured contracts and markdown renderers together.
- When changing server wiring, verify importability and tests after the edit.
- Do not ship core functionality that only exists as a prompt or resource. If it matters operationally, expose it through a tool.
- If adding detailed implementation notes, prefer `docs/*.md` over bloating this file.
