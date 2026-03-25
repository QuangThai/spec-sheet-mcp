import pytest

from spec_sheet_mcp.auth.token_verifiers import OAuthIntrospectionTokenVerifier


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class _FakeAsyncClient:
    def __init__(self, response: _FakeResponse, calls: list[dict]):
        self._response = response
        self._calls = calls

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return None

    async def post(self, url, data, headers):
        self._calls.append({"url": url, "data": data, "headers": headers})
        return self._response


@pytest.mark.anyio
async def test_oauth_introspection_token_verifier_accepts_matching_audience(monkeypatch):
    calls = []
    response = _FakeResponse(
        200,
        {
            "active": True,
            "client_id": "spec-sheet-mcp",
            "scope": "mcp:tools sheets:read",
            "aud": ["https://mcp.example.com/mcp"],
            "exp": 1234567890,
        },
    )
    monkeypatch.setattr(
        "spec_sheet_mcp.auth.token_verifiers.httpx.AsyncClient",
        lambda timeout: _FakeAsyncClient(response, calls),
    )
    verifier = OAuthIntrospectionTokenVerifier(
        introspection_endpoint="https://auth.example.com/oauth/introspect",
        resource_server_url="https://mcp.example.com/mcp",
        client_id="spec-sheet-mcp",
        client_secret="secret",
    )

    token = await verifier.verify_token("token-123")

    assert token is not None
    assert token.client_id == "spec-sheet-mcp"
    assert token.scopes == ["mcp:tools", "sheets:read"]
    assert calls[0]["data"]["token"] == "token-123"


@pytest.mark.anyio
async def test_oauth_introspection_token_verifier_rejects_wrong_audience(monkeypatch):
    response = _FakeResponse(
        200,
        {
            "active": True,
            "client_id": "spec-sheet-mcp",
            "scope": "mcp:tools",
            "aud": ["https://other.example.com/mcp"],
        },
    )
    monkeypatch.setattr(
        "spec_sheet_mcp.auth.token_verifiers.httpx.AsyncClient",
        lambda timeout: _FakeAsyncClient(response, []),
    )
    verifier = OAuthIntrospectionTokenVerifier(
        introspection_endpoint="https://auth.example.com/oauth/introspect",
        resource_server_url="https://mcp.example.com/mcp",
        client_id="spec-sheet-mcp",
        client_secret="secret",
    )

    token = await verifier.verify_token("token-123")

    assert token is None


@pytest.mark.anyio
async def test_oauth_introspection_token_verifier_rejects_inactive_token(monkeypatch):
    response = _FakeResponse(
        200,
        {
            "active": False,
            "client_id": "spec-sheet-mcp",
            "scope": "mcp:tools",
            "aud": ["https://mcp.example.com/mcp"],
        },
    )
    monkeypatch.setattr(
        "spec_sheet_mcp.auth.token_verifiers.httpx.AsyncClient",
        lambda timeout: _FakeAsyncClient(response, []),
    )
    verifier = OAuthIntrospectionTokenVerifier(
        introspection_endpoint="https://auth.example.com/oauth/introspect",
        resource_server_url="https://mcp.example.com/mcp",
        client_id="spec-sheet-mcp",
        client_secret="secret",
    )

    token = await verifier.verify_token("token-123")

    assert token is None


@pytest.mark.anyio
async def test_oauth_introspection_token_verifier_rejects_non_200_introspection(monkeypatch):
    response = _FakeResponse(503, {"error": "temporarily_unavailable"})
    monkeypatch.setattr(
        "spec_sheet_mcp.auth.token_verifiers.httpx.AsyncClient",
        lambda timeout: _FakeAsyncClient(response, []),
    )
    verifier = OAuthIntrospectionTokenVerifier(
        introspection_endpoint="https://auth.example.com/oauth/introspect",
        resource_server_url="https://mcp.example.com/mcp",
        client_id="spec-sheet-mcp",
        client_secret="secret",
    )

    token = await verifier.verify_token("token-123")

    assert token is None
