# Client Compatibility

This document explains how this MCP server is intended to be consumed by different classes of MCP-aware clients.

It is based on current runtime behavior in this repository plus public MCP, FastMCP, and Anthropic guidance.

## Core Rule

Treat `tools` as the primary compatibility contract.

That rule keeps the server usable across clients that differ in how well they expose:

- prompts
- resources
- icons
- annotations
- custom `meta`

In this repository:

- tools carry operational behavior
- resources expose artifacts, discovery state, and observability data
- prompts provide guided workflows for clients that support them well
- auth, policy, and safety enforcement stay server-side

## Local IDE Agents

Examples:

- `Claude Code`
- `Codex`
- `Cursor`
- `opencode`
- `AMP`
- other local MCP-aware coding agents

Recommended transport:

- `stdio` for local developer workflows

Expected behavior:

- best experience comes from tools with concise descriptions and stable JSON outputs
- resources are useful for artifact inspection and attaching context
- prompts are useful for guided workflows, but should not be the only path to core functionality

Repository design implications:

- keep workflow actions reachable through typed tools
- keep tool names and descriptions stable
- keep machine-readable discovery available through tools and resources

## Remote MCP Connectors

Example:

- Anthropic MCP connector over remote HTTP

Recommended transport:

- `streamable-http`

Expected behavior:

- remote connectors may prioritize tool calling over the full MCP feature set
- public HTTP availability, auth metadata, and stable tool behavior matter more than prompt richness
- remote clients should be able to discover auth, policy, and execution capability without reading prose docs

Repository design implications:

- critical behavior must be exposed through tools
- transport auth metadata must stay machine-readable
- live execution policy must stay discoverable before side effects

## Gateways And Proxies

Examples:

- hosted MCP gateways
- reverse proxies in front of the server
- internal platform wrappers

Expected behavior:

- some proxies or gateways may not preserve every MCP feature equally well
- tool search behavior may depend on whether the gateway forwards tool-reference blocks correctly
- auth and policy hints are not security boundaries and must never replace server-side checks

Repository design implications:

- keep side effects behind explicit tool calls
- keep outputs structured and predictable
- keep auth, allowlists, and provider execution policy enforced on the server

## Metadata Expectations

Current runtime behavior in this repository:

- tools and resources expose namespaced custom `meta` fields such as `io.specsheetmcp/category`
- prompts expose `title`, `description`, and `icons`
- prompts do not currently expose custom `meta` because the bundled FastMCP runtime version does not support that decorator argument

Do not build critical client logic that assumes prompt custom metadata exists.

## Practical Compatibility Checklist

When adding or changing MCP surface area in this repository:

1. Make sure the feature is reachable through a tool.
2. Keep the tool description short and action-oriented.
3. Return machine-readable JSON for operational behavior.
4. Expose optional artifacts and discovery state through resources.
5. Keep prompts as helpers, not hard dependencies.
6. Keep auth, policy, and provider safety checks enforced server-side.

## References

- FastMCP docs via Context7: `/prefecthq/fastmcp`
- Claude Code MCP docs: `https://docs.anthropic.com/en/docs/claude-code/mcp`
- Claude Code SDK MCP docs: `https://docs.anthropic.com/en/docs/claude-code/sdk/sdk-mcp`
- Anthropic remote MCP best practices: `https://support.anthropic.com/en/articles/11596040-best-practices-for-building-remote-mcp-servers`
- Anthropic MCP connector docs: `https://docs.anthropic.com/en/docs/agents-and-tools/mcp-connector`
