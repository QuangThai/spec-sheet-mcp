# Hosted Deployment Checklist

This checklist is the shortest path to deploying `spec-sheet-mcp` over `streamable-http` without guessing hidden assumptions.

Use this together with [remote-auth-deployment.md](/Users/mac/Desktop/Workspace/personal/spec-sheet-mcp/docs/remote-auth-deployment.md).

## 1. Choose The Auth Posture

Pick one mode before deploying:

- `none`
  only for local or temporary trusted use
- `static-bearer`
  for pragmatic internal service-to-service access
- `oauth-introspection`
  for hosted deployments with an external OAuth authorization server

Do not expose a public hosted deployment with `none`.

## 2. Set The Public MCP URL First

Decide the final externally visible MCP endpoint, for example:

- `https://mcp.example.com/mcp`

Then make sure:

- reverse proxy preserves that path
- `MCP_HTTP_AUTH_RESOURCE_SERVER_URL` matches that exact public MCP URL

This matters because:

- audience validation depends on it
- protected resource metadata depends on it
- origin derivation depends on it

## 3. Configure Minimal Required Env Vars

### Static bearer

- `MCP_TRANSPORT=streamable-http`
- `MCP_HTTP_AUTH_MODE=static-bearer`
- `MCP_HTTP_BEARER_TOKEN`

### OAuth introspection

- `MCP_TRANSPORT=streamable-http`
- `MCP_HTTP_AUTH_MODE=oauth-introspection`
- `MCP_HTTP_AUTH_ISSUER_URL`
- `MCP_HTTP_AUTH_RESOURCE_SERVER_URL`
- `MCP_HTTP_AUTH_INTROSPECTION_ENDPOINT`
- `MCP_HTTP_AUTH_CLIENT_ID`
- `MCP_HTTP_AUTH_CLIENT_SECRET`

Optional but recommended:

- `MCP_HTTP_AUTH_REQUIRED_SCOPES`
- `MCP_HTTP_AUTH_SERVICE_DOCUMENTATION_URL`
- `MCP_HTTP_ALLOWED_ORIGINS`

## 4. Keep Scope Configuration Conservative

Current repository guidance:

- use `MCP_HTTP_AUTH_REQUIRED_SCOPES` as the baseline remote-access scope contract
- keep it minimal
- do not invent fine-grained scopes unless they are enforced server-side

Good example:

- `mcp:tools-basic`
- `mcp:tools`
- `sheets:read`

Bad example:

- publishing a broad catalog of future scopes that the server does not actually enforce

## 5. Configure Reverse Proxy Assumptions

Before going live, confirm the proxy:

- preserves the MCP path
- forwards `Authorization`
- does not rewrite the public origin unexpectedly
- terminates TLS cleanly
- does not break the well-known protected resource metadata path

If these assumptions are wrong, auth discovery and audience validation will drift.

## 6. Configure Origin Policy

This server now validates `Origin` when that header is present.

Recommended approach:

- rely on `MCP_HTTP_AUTH_RESOURCE_SERVER_URL` so the public origin can be derived automatically
- add `MCP_HTTP_ALLOWED_ORIGINS` only when extra browser-facing origins are truly needed

If browser clients are not part of the deployment, keep the origin surface as small as possible.

## 7. Verify Auth Discovery

For hosted deployment, verify these work:

1. `GET /health`
2. `GET /.well-known/oauth-protected-resource/...` for OAuth mode
3. unauthenticated `GET /mcp`

Expected behavior:

- `health` stays readable
- protected resource metadata resolves correctly in OAuth mode
- unauthenticated MCP access returns the right challenge

Check specifically:

- `WWW-Authenticate` contains `resource_metadata` for OAuth mode
- `scope` reflects the configured baseline scopes

## 8. Verify MCP Discovery Surface

After auth is correct, verify these MCP surfaces:

- tool: `get_transport_auth_configuration()`
- resource: `transport://auth`
- tool: `get_live_execution_policy()`
- resource: `execution://policy`
- tool: `get_ops_summary()`
- resource: `ops://summary`

The point is to confirm that clients can discover auth and safety behavior without reading prose docs.

## 9. Verify Google Sheets Access Separately

Hosted transport success does not prove Sheets access is correct.

Check both paths independently:

- private/authenticated Google Sheets access
- public fallback Google Sheets access

Use:

- `list_sheets`
- `read_spec`
- `get_spec_summary`

## 10. Negative Paths To Test Before Calling It Ready

At minimum, verify:

- missing bearer token -> `401`
- missing OAuth config -> startup failure
- invalid origin -> `403`
- introspection non-200 -> token rejected
- inactive token -> token rejected
- wrong audience -> token rejected

## 11. What This Deployment Is And Is Not

Reasonable claim today:

- hosted MCP server with Google Sheets ingestion, structured workflow orchestration, and guarded provider execution

Not a reasonable claim yet:

- full OAuth authorization server
- fully hardened multi-tenant MCP platform
- production-observability-complete service
