# Decision Log

This file records the main architectural decisions already taken in this repository.

The goal is to reduce drift during future refactors and feature additions.

## D-001: Keep the server as a bounded-context MCP

Status:

- accepted

Decision:

- this repository remains focused on spec-driven ingestion, workflow orchestration, execution adapters, and MCP exposure
- it is not a general-purpose mega-server for unrelated internal tools

Why:

- bounded scope keeps the contracts understandable
- it reduces tool surface sprawl
- it keeps testing and compatibility manageable

Revisit when:

- there is a strong reason to split the repo or introduce a second MCP server instead of expanding this one

## D-002: Treat tools as the primary compatibility contract

Status:

- accepted

Decision:

- core operational behavior must be reachable through tools
- resources and prompts are enhancement layers, not the only path to important functionality

Why:

- client support for prompts/resources varies more than support for tools
- remote MCP connector paths currently emphasize tool calling
- tool-first design improves compatibility across Claude Code, Codex, Cursor, opencode, AMP, and similar clients

Revisit when:

- client support becomes uniformly strong enough across the ecosystem to justify a different primary contract

## D-003: Keep business logic below the MCP layer

Status:

- accepted

Decision:

- parsing, workflow progression, execution logic, auth helpers, and provider behavior should live in reusable modules
- `server.py` should stay focused on MCP exposure and transport/runtime concerns

Why:

- thin handlers are easier to test
- business logic should not be tied to one transport
- reusable modules make it easier to support stdio and HTTP consistently

Revisit when:

- a transport-specific optimization truly cannot be expressed cleanly below the MCP layer

## D-004: Structured-first, markdown-second

Status:

- accepted

Decision:

- structured Pydantic reports are the system of record
- markdown artifacts are derived views for humans

Why:

- typed outputs are better for multi-client MCP usage
- machine-readable contracts scale better than prose-heavy outputs
- this keeps verification and testing more stable

Revisit when:

- a workflow phase proves to need a different canonical representation

## D-005: Use vendor-neutral execution contracts

Status:

- accepted

Decision:

- workflow execution should target neutral work-item and execution contracts first
- provider adapters map those contracts to GitHub, Linear, Jira, or other systems

Why:

- prevents provider-specific logic from leaking into the core workflow
- keeps adapter expansion manageable
- reduces the risk of designing the system around the quirks of one provider

Revisit when:

- a provider needs capabilities that cannot be modeled cleanly within the shared contract layer

## D-006: Keep live execution safety server-side

Status:

- accepted

Decision:

- auth, allowlists, policy checks, and provider safety decisions must be enforced in server-side code
- annotations, metadata, prompts, and client UX hints are not safety boundaries

Why:

- client behavior varies
- metadata and prompts are advisory, not authoritative
- live provider writes are the highest-risk part of the server

Revisit when:

- there is a stronger, formally enforced platform boundary above this server that changes responsibility

## D-007: Prefer discovery over tool proliferation

Status:

- accepted

Decision:

- add machine-readable discovery for adapters, presets, provider config, auth, policy, and ops state
- do not add many provider-specific tools when one generic execution surface is sufficient

Why:

- smaller tool surfaces work better with tool search
- discovery scales better than duplicating tool families per provider
- this follows the direction suggested by MCP practice and Cloudflare-style tool minimization

Revisit when:

- discovery becomes more complex for clients than a carefully chosen explicit tool split

## D-008: Optimize first for local stdio, then hosted HTTP

Status:

- accepted

Decision:

- local `stdio` remains the primary correctness path
- `streamable-http` is supported, but hosted posture must be hardened deliberately

Why:

- local stdio is easier to validate
- it gives fast feedback during development
- remote deployment has more auth, policy, and observability requirements

Revisit when:

- hosted deployment becomes the dominant usage mode and deserves primary optimization

## D-009: Metadata must reflect real runtime support

Status:

- accepted

Decision:

- only expose metadata features that the actual bundled runtime version supports
- do not document or depend on prompt custom `meta` until the runtime version supports it in practice

Why:

- protocol or upstream docs can be ahead of the bundled runtime
- compatibility depends on real behavior, not aspirational support

Revisit when:

- the FastMCP version in this repo is upgraded and runtime support changes

## D-010: Preserve note rows, but exclude them from implementable coverage

Status:

- accepted

Decision:

- workbook and screen ingestion must preserve note/instruction rows as first-class parsed data
- note rows must not become implementation tasks automatically
- verification coverage must count only implementable spec elements, while surfacing preserved note rows separately

Why:

- client workbooks can mix implementable rows with bilingual notes or cross-column instructions
- dropping note rows entirely would lose traceability and review context
- treating note rows as implementable tasks inflates plans, execution artifacts, and verification coverage incorrectly

Revisit when:

- a new client workbook reveals a note pattern that the current heuristic cannot classify reliably
