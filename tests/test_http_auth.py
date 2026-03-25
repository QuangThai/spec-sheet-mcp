from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from spec_sheet_mcp import server


async def _ok(_: object) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def test_streamable_http_health_is_public(monkeypatch):
    monkeypatch.setattr(server.settings, "mcp_http_auth_mode", "static-bearer")
    monkeypatch.setattr(server.settings, "mcp_http_bearer_token", "secret-token")

    app = server.build_streamable_http_app()
    client = TestClient(app)

    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_streamable_http_rejects_missing_bearer(monkeypatch):
    monkeypatch.setattr(server.settings, "mcp_http_auth_mode", "static-bearer")
    monkeypatch.setattr(server.settings, "mcp_http_bearer_token", "secret-token")
    monkeypatch.setattr(server.settings, "mcp_http_auth_required_scopes", "mcp:tools")

    app = server.build_streamable_http_app()
    client = TestClient(app)

    response = client.get("/mcp")
    assert response.status_code == 401
    assert response.json()["error_detail"]["code"] == "http_auth_required"
    assert response.headers["WWW-Authenticate"] == 'Bearer realm="spec-sheet-mcp", scope="mcp:tools"'


def test_streamable_http_bearer_challenge_uses_all_required_scopes(monkeypatch):
    monkeypatch.setattr(server.settings, "mcp_http_auth_mode", "static-bearer")
    monkeypatch.setattr(server.settings, "mcp_http_bearer_token", "secret-token")
    monkeypatch.setattr(
        server.settings,
        "mcp_http_auth_required_scopes",
        "mcp:tools-basic, sheets:read",
    )

    app = server.build_streamable_http_app()
    client = TestClient(app)

    response = client.get("/mcp")

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == (
        'Bearer realm="spec-sheet-mcp", scope="mcp:tools-basic sheets:read"'
    )


def test_streamable_http_accepts_valid_bearer(monkeypatch):
    monkeypatch.setattr(server.settings, "mcp_http_auth_mode", "static-bearer")
    monkeypatch.setattr(server.settings, "mcp_http_bearer_token", "secret-token")

    inner_app = Starlette(routes=[Route("/mcp", _ok, methods=["GET"])])
    app = server._wrap_streamable_http_app(inner_app, health_transport="test-http")
    client = TestClient(app)

    response = client.get("/mcp", headers={"Authorization": "Bearer secret-token"})
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_streamable_http_rejects_invalid_origin(monkeypatch):
    monkeypatch.setattr(server.settings, "mcp_http_auth_mode", "static-bearer")
    monkeypatch.setattr(server.settings, "mcp_http_bearer_token", "secret-token")
    monkeypatch.setattr(server.settings, "mcp_http_auth_resource_server_url", "https://mcp.example.com/mcp")
    monkeypatch.setattr(server.settings, "mcp_http_allowed_origins", "")

    inner_app = Starlette(routes=[Route("/mcp", _ok, methods=["GET"])])
    app = server._wrap_streamable_http_app(inner_app, health_transport="test-http")
    client = TestClient(app)

    response = client.get(
        "/mcp",
        headers={
            "Authorization": "Bearer secret-token",
            "Origin": "https://evil.example.com",
        },
    )

    assert response.status_code == 403
    assert response.json()["error_detail"]["code"] == "http_origin_forbidden"


def test_streamable_http_accepts_allowed_origin(monkeypatch):
    monkeypatch.setattr(server.settings, "mcp_http_auth_mode", "static-bearer")
    monkeypatch.setattr(server.settings, "mcp_http_bearer_token", "secret-token")
    monkeypatch.setattr(server.settings, "mcp_http_auth_resource_server_url", "https://mcp.example.com/mcp")
    monkeypatch.setattr(server.settings, "mcp_http_allowed_origins", "")

    inner_app = Starlette(routes=[Route("/mcp", _ok, methods=["GET"])])
    app = server._wrap_streamable_http_app(inner_app, health_transport="test-http")
    client = TestClient(app)

    response = client.get(
        "/mcp",
        headers={
            "Authorization": "Bearer secret-token",
            "Origin": "https://mcp.example.com",
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_streamable_http_static_bearer_requires_token(monkeypatch):
    monkeypatch.setattr(server.settings, "mcp_http_auth_mode", "static-bearer")
    monkeypatch.setattr(server.settings, "mcp_http_bearer_token", "")

    try:
        server.build_streamable_http_app()
        assert False, "Should raise ValueError"
    except ValueError as exc:
        assert "MCP_HTTP_BEARER_TOKEN" in str(exc)


def test_streamable_http_oauth_metadata_endpoint(monkeypatch):
    monkeypatch.setattr(server.settings, "mcp_http_auth_mode", "oauth-introspection")
    monkeypatch.setattr(server.settings, "mcp_http_auth_issuer_url", "https://auth.example.com")
    monkeypatch.setattr(
        server.settings,
        "mcp_http_auth_resource_server_url",
        "https://mcp.example.com/mcp",
    )
    monkeypatch.setattr(
        server.settings,
        "mcp_http_auth_introspection_endpoint",
        "https://auth.example.com/oauth/introspect",
    )
    monkeypatch.setattr(server.settings, "mcp_http_auth_client_id", "spec-sheet-mcp")
    monkeypatch.setattr(server.settings, "mcp_http_auth_client_secret", "secret")
    monkeypatch.setattr(
        server.settings,
        "mcp_http_auth_required_scopes",
        "mcp:tools-basic, sheets:read",
    )

    app = server.build_streamable_http_app()
    with TestClient(app) as client:
        response = client.get("/.well-known/oauth-protected-resource/mcp")

    assert response.status_code == 200
    payload = response.json()
    assert payload["resource"] == "https://mcp.example.com/mcp"
    assert payload["authorization_servers"] == ["https://auth.example.com/"]
    assert payload["scopes_supported"] == ["mcp:tools-basic", "sheets:read"]


def test_streamable_http_oauth_unauthorized_challenge_includes_resource_metadata(monkeypatch):
    monkeypatch.setattr(server.settings, "mcp_http_auth_mode", "oauth-introspection")
    monkeypatch.setattr(server.settings, "mcp_http_auth_issuer_url", "https://auth.example.com")
    monkeypatch.setattr(
        server.settings,
        "mcp_http_auth_resource_server_url",
        "https://mcp.example.com/mcp",
    )
    monkeypatch.setattr(
        server.settings,
        "mcp_http_auth_introspection_endpoint",
        "https://auth.example.com/oauth/introspect",
    )
    monkeypatch.setattr(server.settings, "mcp_http_auth_client_id", "spec-sheet-mcp")
    monkeypatch.setattr(server.settings, "mcp_http_auth_client_secret", "secret")

    app = server.build_streamable_http_app()
    with TestClient(app) as client:
        response = client.get("/mcp")

    assert response.status_code == 401
    assert "resource_metadata=" in response.headers["WWW-Authenticate"]


def test_streamable_http_oauth_introspection_requires_full_config(monkeypatch):
    monkeypatch.setattr(server.settings, "mcp_http_auth_mode", "oauth-introspection")
    monkeypatch.setattr(server.settings, "mcp_http_auth_issuer_url", "https://auth.example.com")
    monkeypatch.setattr(server.settings, "mcp_http_auth_resource_server_url", "")
    monkeypatch.setattr(
        server.settings,
        "mcp_http_auth_introspection_endpoint",
        "https://auth.example.com/oauth/introspect",
    )
    monkeypatch.setattr(server.settings, "mcp_http_auth_client_id", "spec-sheet-mcp")
    monkeypatch.setattr(server.settings, "mcp_http_auth_client_secret", "secret")

    try:
        server.build_streamable_http_app()
        assert False, "Should raise ValueError"
    except ValueError as exc:
        assert "MCP_HTTP_AUTH_RESOURCE_SERVER_URL" in str(exc)
