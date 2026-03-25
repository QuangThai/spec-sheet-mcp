# Remote Auth Deployment

This document describes the intended hosted auth posture for `streamable-http`.

It does not turn this repository into a full OAuth authorization server.

For a deployment-oriented sequence, see [hosted-deployment-checklist.md](/Users/mac/Desktop/Workspace/personal/spec-sheet-mcp/docs/hosted-deployment-checklist.md).

## Current Supported Modes

### 1. `none`

Use only for:

- local development
- trusted local networks
- temporary debugging

Not appropriate for:

- public or semi-public hosted deployments

### 2. `static-bearer`

Use for:

- pragmatic service-to-service deployments
- controlled internal environments

Characteristics:

- simple shared bearer token
- not MCP OAuth authorization compliant
- useful when you need basic access restriction quickly

Required config:

- `MCP_HTTP_AUTH_MODE=static-bearer`
- `MCP_HTTP_BEARER_TOKEN`

### 3. `oauth-introspection`

Use for:

- hosted deployments where an external OAuth authorization server already exists
- environments that need protected resource metadata and token audience validation

Characteristics:

- this server behaves as an OAuth-protected resource server
- token validation happens via RFC 7662 introspection
- protected resource metadata is exposed for clients
- this repo still assumes the authorization server is external

Required config:

- `MCP_HTTP_AUTH_MODE=oauth-introspection`
- `MCP_HTTP_AUTH_ISSUER_URL`
- `MCP_HTTP_AUTH_RESOURCE_SERVER_URL`
- `MCP_HTTP_AUTH_INTROSPECTION_ENDPOINT`
- `MCP_HTTP_AUTH_CLIENT_ID`
- `MCP_HTTP_AUTH_CLIENT_SECRET`
- optional: `MCP_HTTP_AUTH_REQUIRED_SCOPES`
- optional: `MCP_HTTP_AUTH_SERVICE_DOCUMENTATION_URL`

## Scope Model

Current scope behavior in this repository is intentionally conservative.

What exists today:

- `MCP_HTTP_AUTH_REQUIRED_SCOPES` defines the baseline scopes advertised in transport auth metadata
- the same scopes are included in bearer challenges where relevant
- introspected tokens carry scopes into the auth layer for validation and future policy use

What does not exist yet:

- no per-tool step-up scope model
- no component-specific scope elevation such as one scope for low-risk read tools and another for privileged write tools
- no incremental `insufficient_scope` flow beyond the current baseline challenge posture

Why this is intentional:

- MCP and FastMCP support component-level scope checks, but they should only be introduced when the repo has a clear least-privilege model for tools and resources
- adding scope names without real enforcement would create a misleading security story

Current recommendation:

- keep `MCP_HTTP_AUTH_REQUIRED_SCOPES` minimal
- use it as the baseline remote-access scope contract
- only introduce finer-grained scope checks when they are enforced server-side and covered by tests

## Hosted Deployment Assumptions

For hosted `streamable-http`, assume:

- the server is reachable over HTTPS
- auth-sensitive URLs are not rewritten inconsistently by proxies
- the resource server URL reflects the externally visible MCP endpoint
- the authorization server is stable and trusted

Recommended shape:

1. TLS terminates at a reverse proxy or load balancer
2. proxy forwards requests to the MCP app unchanged at the MCP path
3. `MCP_HTTP_AUTH_RESOURCE_SERVER_URL` matches the external MCP URL clients use
4. clients discover protected resource metadata from the server response or well-known path

Origin validation:

- if an `Origin` header is present, the server should only accept configured or derived allowed origins
- invalid origins should fail with `403 Forbidden`
- for hosted deployment, set `MCP_HTTP_AUTH_RESOURCE_SERVER_URL` correctly so the server can derive the public origin
- if you need additional browser-facing origins, configure `MCP_HTTP_ALLOWED_ORIGINS`

## Reverse Proxy Notes

If you place a proxy in front of the server:

- keep the MCP path stable
- do not strip required auth headers
- make sure the externally visible URL matches the configured resource server URL
- treat auth metadata as part of the public contract
- make sure any browser-facing origin policy still matches the final public origin

If these assumptions drift, audience validation and metadata discovery become confusing or incorrect.

## Negative Paths That Must Stay Covered

Hosted auth behavior should fail clearly when:

- required auth env vars are missing
- no bearer token is provided
- introspection returns non-200
- introspection marks the token inactive
- token audience does not match the configured resource server

## Recommended Current Position

For this repository today:

- `static-bearer` is acceptable for controlled internal use
- `oauth-introspection` is the correct hosted path when you already have an external auth server
- full end-to-end OAuth authorization server behavior is still out of scope
