# V1 Architecture

## Goal

Build an all-in-one MCP that can:

1. Ingest specs from Google Sheets.
2. Preserve bilingual content and arbitrary column layouts.
3. Run a deterministic workflow: research -> plan -> execute -> verify.
4. Stay usable as a local `stdio` server first, while remaining extensible for remote `streamable-http`.

## Scope Boundary

V1 is a bounded-context MCP for spec-driven delivery.

It is not yet:

- a generic company mega-server with dozens of unrelated tools
- a fully autonomous execution engine against arbitrary systems
- a complete remote multi-tenant deployment with auth, quotas, and observability

V1 should instead establish stable contracts so those capabilities can be added without rewriting the core.

## Design Principles

1. Separate source ingestion from workflow orchestration.
2. Preserve original spec fidelity, especially mixed Japanese and English headers and values.
3. Represent workflow state in structured models first, render markdown second.
4. Keep MCP handlers thin and move business logic into reusable modules.
5. Prefer additive evolution of tools and schemas.

## Target Layers

### 1. Source Layer

Responsible for loading a raw spec from a source system.

Initial source types:

- `google_sheet`

Planned source modes:

- public link
- service account
- OAuth

Key contract:

- `SpecSource.load()` returns a `LoadedSpec`

### 2. Parse Layer

Responsible for turning source payloads into normalized spec models.

Current parser strengths:

- dynamic header detection
- merged cell handling
- bilingual preservation

Future additions:

- per-cell language hints
- richer metadata extraction
- public-sheet fallback readers

### 3. Workflow Layer

Responsible for deterministic workflow progression and artifacts.

Core stages:

1. research
2. plan
3. execute
4. verify

Each stage should produce:

- a structured Pydantic report
- a markdown rendering for human review

### 4. MCP Layer

Responsible for:

- exposing tools
- exposing resources
- exposing prompts
- mapping transport/runtime concerns to business logic

The MCP layer should not own parsing heuristics or workflow logic directly.

## Core Models

### LoadedSpec

Represents a spec loaded from any source.

Fields:

- `source`
- `spec`
- `metadata`

### Workflow Reports

Each phase has a structured report model:

- `ResearchReport`
- `PlanReport`
- `ExecutionReport`
- `VerificationReport`

These models are the system of record. Markdown is a derived view.

## Execution Strategy

V1 execution remains conservative.

`execute` should currently describe or orchestrate implementation steps, not mutate arbitrary project systems by default.

Planned execution adapters:

- file/code adapter
- task tracker adapter
- CI/test adapter
- browser/app verification adapter

This keeps the workflow realistic without overloading the MCP server with unsafe default behavior.

## Transport Strategy

### Local

Primary mode for V1:

- `stdio`

This is the safest path for internal use and easiest to validate.

### Remote

Supported transport:

- `streamable-http`

Required before production rollout:

- MCP client authentication
- scope separation between read-only and execute tools
- audit logging
- rate limiting
- health checks

## Why This Shape

This architecture aligns with MCP guidance that servers expose tools, resources, and prompts over a stable data layer, while keeping transport and authorization concerns separate.

It also follows the practical lesson from Cloudflare Code Mode and Dynamic Workers:

- keep the tool surface small and composable
- keep high-context reasoning in typed interfaces/contracts
- avoid exposing large, noisy tool surfaces too early

## V1 Deliverables

1. `SpecSource` abstraction with a Google Sheets implementation
2. structured workflow contracts for all four phases
3. backward-compatible markdown generators
4. MCP handlers wired to reusable business logic
5. docs updated to reflect current runtime behavior

## Next After V1

1. Add public-sheet ingestion fallback path.
2. Add integration tests against sample spreadsheets.
3. Return structured workflow models directly from MCP tools where appropriate.
4. Add execution adapters for company systems.
5. Add remote auth and observability for HTTP deployment.
