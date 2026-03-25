# spec-sheet-mcp

All-in-one MCP server for reading specification data from Google Sheets and running a structured workflow:

`research -> plan -> execute -> verify`

The server is designed for teams that keep product or feature specs in spreadsheets and want a reusable MCP surface for spec ingestion, analysis, planning, execution scaffolding, and verification.

## Current Status

What works today:

- Google Sheets ingestion with service account or OAuth-backed access
- dynamic sheet parsing with merged-cell handling
- bilingual-friendly parsing for mixed Japanese and English content
- MCP tools, resources, and prompts
- deterministic workflow state machine
- structured workflow contracts behind the existing markdown outputs
- local `stdio` and remote `streamable-http` startup paths

What is not complete yet:

- full end-to-end OAuth authorization server flow for `streamable-http`
- live public-sheet fallback ingestion without configured credentials
- execution adapters that mutate real company systems
- production observability and rate limiting

## Why This Exists

Many company projects already store requirements in spreadsheets. The goal of this MCP is to turn those specs into a stable, reusable interface for AI agents and developer workflows, instead of rebuilding ad hoc parsing and planning logic for every project.

The repository intentionally keeps the server as a bounded context:

- source ingestion
- spec normalization
- workflow orchestration
- MCP exposure

It does not try to be a giant internal platform in one step.

## Architecture

The current V1 direction is documented in [docs/v1-architecture.md](/docs/v1-architecture.md).

Main layers:

1. `spec_sources/`: load specs from external systems
2. `sheets/`: parse and normalize sheet data
3. `workflow/`: structured reports and state transitions
4. `server.py`: MCP tool/resource/prompt surface

## Project Structure

```text
spec-sheet-mcp/
├── src/spec_sheet_mcp/
│   ├── auth/
│   ├── sheets/
│   ├── spec_sources/
│   ├── workflow/
│   ├── config.py
│   ├── server.py
│   └── __main__.py
├── tests/
├── docs/
├── AGENTS.md
├── CLAUDE.md
├── README.md
└── pyproject.toml
```

## Setup

### Prerequisites

- Python 3.11+
- Google Cloud credentials for private sheets

### Install

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

### Configure

Copy the example environment file and set the values you need:

```bash
cp .env.example .env
```

Available configuration includes:

- `GOOGLE_AUTH_METHOD=service_account|oauth`
- `GOOGLE_SERVICE_ACCOUNT_KEY_PATH`
- `GOOGLE_OAUTH_CLIENT_ID`
- `GOOGLE_OAUTH_CLIENT_SECRET`
- `GOOGLE_OAUTH_TOKEN_PATH`
- `MCP_TRANSPORT=stdio|streamable-http`
- `MCP_HOST`
- `MCP_PORT`
- `MCP_HTTP_AUTH_MODE=none|static-bearer|oauth-introspection`
- `MCP_HTTP_BEARER_TOKEN`
- `MCP_HTTP_AUTH_ISSUER_URL`
- `MCP_HTTP_AUTH_RESOURCE_SERVER_URL`
- `MCP_HTTP_AUTH_INTROSPECTION_ENDPOINT`
- `MCP_HTTP_AUTH_CLIENT_ID`
- `MCP_HTTP_AUTH_CLIENT_SECRET`
- `MCP_HTTP_AUTH_REQUIRED_SCOPES`
- `MCP_HTTP_AUTH_SERVICE_DOCUMENTATION_URL`
- `WORKFLOW_OUTPUT_DIR`
- `WORKFLOW_AUDIT_LOG_MAX_EVENTS`
- `PROVIDER_TRANSPORT_LOG_MAX_EVENTS`
- `LIVE_EXECUTION_POLICY_MODE=permissive|allowlist`
- `LIVE_EXECUTION_ALLOWED_GITHUB_REPOSITORIES`
- `LIVE_EXECUTION_ALLOWED_LINEAR_TEAMS`
- `LIVE_EXECUTION_ALLOWED_JIRA_PROJECTS`
- `LIVE_EXECUTION_ALLOWED_BASE_URLS`

## Running The Server

### Local stdio

```bash
.venv/bin/python -m spec_sheet_mcp
```

### Remote streamable HTTP

```bash
MCP_TRANSPORT=streamable-http MCP_PORT=8000 .venv/bin/python -m spec_sheet_mcp streamable-http
```

### Remote streamable HTTP with bearer auth

```bash
MCP_TRANSPORT=streamable-http \
MCP_HTTP_AUTH_MODE=static-bearer \
MCP_HTTP_BEARER_TOKEN=change-me \
.venv/bin/python -m spec_sheet_mcp streamable-http
```

Current HTTP auth is a pragmatic bearer-token scaffold for service-to-service usage.
It is not a full MCP OAuth 2.1 authorization server.

### Remote streamable HTTP with OAuth introspection

```bash
MCP_TRANSPORT=streamable-http \
MCP_HTTP_AUTH_MODE=oauth-introspection \
MCP_HTTP_AUTH_ISSUER_URL=https://auth.example.com \
MCP_HTTP_AUTH_RESOURCE_SERVER_URL=https://mcp.example.com/mcp \
MCP_HTTP_AUTH_INTROSPECTION_ENDPOINT=https://auth.example.com/oauth/introspect \
MCP_HTTP_AUTH_CLIENT_ID=spec-sheet-mcp \
MCP_HTTP_AUTH_CLIENT_SECRET=change-me \
MCP_HTTP_AUTH_REQUIRED_SCOPES=mcp:tools \
.venv/bin/python -m spec_sheet_mcp streamable-http
```

This mode uses FastMCP auth settings plus a token introspection verifier.
It is closer to MCP authorization guidance because it exposes protected resource metadata
and validates token audience, but it still assumes you already have an OAuth authorization server.

## Adapter Discovery

Execution adapters publish machine-readable capability metadata so agent clients can
discover supported modes, adapter category, and provider config requirements before
calling `workflow_execute(...)`.

Metadata compatibility note:

- tools and resources expose namespaced `meta` fields such as `io.specsheetmcp/category`
- prompts currently expose `title`, `description`, and `icons`, but not custom `meta`
- this reflects the FastMCP runtime version bundled in this repository, not a protocol limit

Recommended flow:

1. read `execution://capabilities` or call `list_execution_adapter_capabilities()`
2. inspect one adapter via `execution://capabilities/{adapter}`
3. read `execution://provider-config/{adapter}` before building live provider input
4. read `execution://provider-presets/{adapter}` to pick a known profile/preset quickly
5. read `execution://policy` or call `get_live_execution_policy()` before any live side effects

Live-capable adapters also publish shared runtime options inside capability metadata and
provider-config schema:

- `additional.timeout_seconds`: HTTP timeout per provider request
- `additional.max_attempts`: retry attempts for retryable transport failures
- `additional.backoff_seconds`: delay between retry attempts

## Transport Auth Discovery

The server also exposes machine-readable transport auth metadata:

- tool: `get_transport_auth_configuration()`
- resource: `transport://auth`

For `oauth-introspection`, this includes:

- `authorization_servers`
- `resource_server_url`
- `protected_resource_metadata_url`
- `required_scopes`

For `static-bearer`, the metadata explicitly marks the mode as non-OAuth.

## Live Execution Policy

Live provider execution is guarded by server-side policy before any provider API call runs.

- tool: `get_live_execution_policy()`
- resource: `execution://policy`

Policy modes:

- `permissive`: live execution is allowed if adapter config is otherwise valid
- `allowlist`: live execution only works for explicitly allowed repositories, teams, projects, and optional base URLs

This is intended to reduce accidental writes when agents are connected to real provider credentials.

## Observability

Workflow responses now include:

- `run_id`: stable across a workflow lifecycle
- `request_id`: unique per tool invocation
- `audit_log_path`: per-workflow JSONL audit trail
- `provider_request_ids`: live provider correlation IDs captured during execution

`workflow_status()` also exposes `updated_at` and the current audit log path.

Each workflow directory stores an `audit.jsonl` file with phase completion and reset events.
Live provider HTTP attempts are also appended to `provider_transport.jsonl` in `WORKFLOW_OUTPUT_DIR`.
Those transport events include a per-call provider `request_id` for correlation, plus `retry_after_seconds`
when a provider returns a machine-readable rate-limit hint.
Both JSONL logs use pragmatic line retention so they do not grow without bound:
`WORKFLOW_AUDIT_LOG_MAX_EVENTS` keeps the newest workflow audit events per run, and
`PROVIDER_TRANSPORT_LOG_MAX_EVENTS` keeps the newest shared provider transport events.

Operational MCP surface:

- tool: `list_workflow_runs()`
- tool: `get_ops_summary()`
- tool: `get_live_execution_policy()`
- tool: `get_execution_transport_events(run_id, request_id?)`
- resource: `workflow://runs`
- resource: `ops://summary`
- resource: `ops://provider-transport-log`
- resource: `execution://policy`
- resource: `ops://workflow-execution/{run_id}`
- resource: `ops://workflow-execution/{run_id}/{request_id}`
- resource: `workflow://{spreadsheet_id}/{sheet_name}/audit`

Provider UX additions:

- tool: `list_provider_presets()`
- tool: `get_provider_preset(adapter)`
- resource: `execution://provider-presets`
- resource: `execution://provider-presets/{adapter}`

Live provider failures are normalized to `error_detail.code = "provider_execution_failed"`
with machine-readable provider-specific details in `error_detail.details.provider_error`.

## MCP Surface

### Sheet tools

- `list_sheets(spreadsheet_url)`
- `read_spec(spreadsheet_url, sheet_name?)`
- `discover_structure(spreadsheet_url, sheet_name)`
- `get_spec_summary(spreadsheet_url)`
- `read_raw_sheet(spreadsheet_url, sheet_name, range_notation?)`
- `refresh_spec(spreadsheet_url, sheet_name)`

### Workflow tools

- `workflow_research(spreadsheet_url, sheet_name, focus_area?)`
- `workflow_plan(spreadsheet_url, sheet_name)`
- `workflow_execute(spreadsheet_url, sheet_name, step?, adapter?, profile?, execution_mode?, provider_config?)`
- `workflow_verify(spreadsheet_url, sheet_name)`
- `workflow_status(spreadsheet_url, sheet_name)`
- `workflow_reset(spreadsheet_url, sheet_name)`
- `list_workflow_runs()`
- `get_ops_summary()`
- `get_live_execution_policy()`
- `get_execution_transport_events(run_id, request_id?)`
- `list_provider_presets()`
- `list_execution_adapter_capabilities()`
- `get_execution_adapter_capability(adapter)`
- `get_provider_preset(adapter)`
- `get_transport_auth_configuration()`

### Resources

- `spec://{spreadsheet_id}/{sheet_name}`
- `workflow://{spreadsheet_id}/{sheet_name}/{phase}`
- `workflow://{spreadsheet_id}/{sheet_name}/audit`
- `workflow://runs`
- `ops://summary`
- `ops://provider-transport-log`
- `execution://policy`
- `ops://workflow-execution/{run_id}`
- `ops://workflow-execution/{run_id}/{request_id}`
- `execution://capabilities`
- `execution://capabilities/{adapter}`
- `execution://provider-presets`
- `execution://provider-presets/{adapter}`
- `execution://provider-config/schema`
- `execution://provider-config/{adapter}`
- `transport://auth`

### Prompts

- `spec_workflow`
- `spec_review`
- `spec_compare`

## Client Compatibility Expectations

This server is designed to work cleanly with MCP-aware coding agents, but clients do not all consume the full MCP surface in the same way.

For a more explicit breakdown by client class, see [docs/client-compatibility.md](/Users/mac/Desktop/Workspace/personal/spec-sheet-mcp/docs/client-compatibility.md).

- Treat tools as the primary compatibility contract.
- Use `stdio` for local developer workflows and `streamable-http` for remote or hosted access.
- Treat resources and prompts as optional enhancement layers, not the only way to access core behavior.

Practical guidance:

- `Claude Code` can use tools, resources, and prompts, and benefits from concise server instructions plus stable tool metadata.
- Anthropic's remote MCP connector currently supports tool calls over remote HTTP MCP servers, so tool coverage matters more than prompt or resource coverage for that path.
- Other MCP clients may vary in how completely they expose prompts, resources, icons, annotations, or custom metadata. Do not assume those features are the only entry point for critical functionality.
- For broad compatibility across clients such as `Codex`, `Cursor`, `opencode`, `AMP`, or similar MCP-aware agents, keep side-effecting workflows reachable through typed tools with machine-readable JSON outputs.

Design rule for this repository:

- tools carry the operational contract
- resources expose inspectable artifacts and discovery state
- prompts provide guided workflows for clients that support them well
- auth, policy, and safety enforcement always stay server-side

## Development

### Test

```bash
.venv/bin/python -m pytest tests -q
```

### Optional Live Integration Tests

These tests are opt-in and only run when you provide real external configuration.

Supported today:

- live public Google Sheets ingestion
- live private Google Sheets ingestion
- live workflow research against a real public sheet
- optional live GitHub issue creation against a sandbox repository
- optional live Linear issue creation against a sandbox team
- optional live Jira issue creation against a sandbox project

Environment variables:

- `SPEC_SHEET_MCP_PUBLIC_SHEET_URL`
- `SPEC_SHEET_MCP_PUBLIC_SHEET_NAME`
- `SPEC_SHEET_MCP_PRIVATE_SHEET_URL`
- `SPEC_SHEET_MCP_PRIVATE_SHEET_NAME`
- `SPEC_SHEET_MCP_GITHUB_TEST_REPOSITORY`
- `GITHUB_TOKEN`
- `SPEC_SHEET_MCP_ENABLE_GITHUB_LIVE_TEST=1`
- `SPEC_SHEET_MCP_LINEAR_TEST_TEAM`
- `LINEAR_API_KEY`
- `SPEC_SHEET_MCP_ENABLE_LINEAR_LIVE_TEST=1`
- `SPEC_SHEET_MCP_JIRA_BASE_URL`
- `SPEC_SHEET_MCP_JIRA_TEST_PROJECT`
- `JIRA_API_TOKEN`
- `SPEC_SHEET_MCP_ENABLE_JIRA_LIVE_TEST=1`

Example:

```bash
.venv/bin/python -m pytest tests/test_live_integration.py -q -m live_integration
```

GitHub live mutation test is disabled by default and only runs when
`SPEC_SHEET_MCP_ENABLE_GITHUB_LIVE_TEST=1` is set.

Linear live mutation test is disabled by default and only runs when
`SPEC_SHEET_MCP_ENABLE_LINEAR_LIVE_TEST=1` is set.

Jira live mutation test is disabled by default and only runs when
`SPEC_SHEET_MCP_ENABLE_JIRA_LIVE_TEST=1` is set.

### Lint

```bash
.venv/bin/python -m ruff check src tests
```

## Roadmap

Near-term next steps:

1. Wire the server through `SpecSource` consistently
2. Add public Google Sheet fallback ingestion
3. Return structured workflow models directly where useful
4. Add authenticated remote transport and observability
5. Introduce explicit execution adapters for company systems

## Notes

- The parser is designed to preserve original columns rather than force a rigid schema too early.
- Workflow outputs are currently conservative and mostly report-oriented; execution side effects are intentionally not enabled by default.
