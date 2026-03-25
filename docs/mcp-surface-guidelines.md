# MCP Surface Guidelines

This document defines the style used for tool, resource, prompt, and server metadata in this repository.

It is based on current MCP and Anthropic guidance:

- MCP tool names should stay stable, predictable, and automation-friendly.
- Claude Code tool search benefits from clear server instructions and concise tool descriptions.
- Remote MCP clients may only consume tools, so tool metadata must carry the core intent.

## Rules

1. Tool descriptions start with one clear action sentence.
2. Tool descriptions say when to use the tool, not how the whole system works.
3. Server instructions explain:
   - what category of tasks the server handles
   - when clients should search for its tools
   - which discovery tools to inspect before side effects
4. Resource descriptions emphasize what context the resource exposes.
5. Prompt descriptions stay short and task-oriented.
6. Avoid marketing language, vague adjectives, and repeated protocol terms.
7. Prefer machine-readable discovery tools/resources over prose instructions whenever possible.
8. Add `title` metadata for UI-facing tools, resources, and prompts when it improves scanability.
9. Add icons only when they are stable, low-risk, and generic enough to survive client variation.
10. Do not set `website_url` unless there is a stable public documentation URL worth exposing to users.
11. Use namespaced `meta` keys only for stable grouping and filtering, never for auth, policy, or other security decisions.
12. Prompt metadata support depends on the FastMCP version in use. Do not assume prompts support custom `meta` unless the runtime version proves it.

## Current Golden Metadata

The test suite pins a subset of runtime metadata:

- server instructions
- key tool descriptions
- key prompt descriptions
- key tool and resource `meta` categories

If you change these descriptions intentionally, update the golden tests in
`tests/test_mcp_surface_metadata.py`.

## Contributor Checklist

When adding a new MCP surface entry:

1. Expose core operational behavior through a tool first.
2. Add a resource only when it helps inspection, artifacts, or discovery.
3. Add a prompt only when it improves guided usage for clients that support prompts well.
4. Keep descriptions short, action-oriented, and stable enough for tool search.
5. Add `title`, `icons`, `annotations`, and namespaced `meta` only where the runtime actually supports them.
6. Keep auth, allowlists, and execution safety enforced in server-side code, never in metadata hints.
7. Update runtime metadata tests when changing intentionally user-visible tool, prompt, or resource metadata.
