# AGENTS.md

Spec-driven MCP server in Python for reading Google Sheets specs and running a deterministic `research -> plan -> execute -> verify` workflow.

## Stack

- Python 3.11+
- `mcp` / FastMCP
- Pydantic v2
- Google Sheets API
- pytest + ruff

## Commands

```bash
.venv/bin/python -m pytest tests -q
.venv/bin/python -m ruff check src tests
.venv/bin/python -m spec_sheet_mcp
MCP_TRANSPORT=streamable-http MCP_PORT=8000 .venv/bin/python -m spec_sheet_mcp streamable-http
```

## Boundaries

- Keep MCP handlers thin; business logic belongs in `src/spec_sheet_mcp/*`.
- Preserve dynamic sheet columns and bilingual content. Do not hardcode product-specific headers unless adding parser heuristics in a backward-compatible way.
- Prefer structured Pydantic models first, markdown rendering second.
- Keep local `stdio` flow working while improving remote `streamable-http`.
- Do not add company-specific execution side effects by default. Execution adapters should be explicit and testable.
- Do not add core behavior that is only reachable through prompts or resources. New operational features need a tool path first, then optional prompt/resource support.

## Conventions

- Source adapters live under `src/spec_sheet_mcp/spec_sources/`.
- Workflow contracts live under `src/spec_sheet_mcp/workflow/contracts.py`.
- Backward compatibility matters: existing MCP tool names should not change without a migration note.
- Add tests for new code paths. Prefer focused unit tests over broad integration assumptions.

## When Editing Docs

- `README.md` is for humans.
- `AGENTS.md` is for cross-agent repo guidance.
- `CLAUDE.md` should stay concise and point back to `AGENTS.md` for shared rules.
