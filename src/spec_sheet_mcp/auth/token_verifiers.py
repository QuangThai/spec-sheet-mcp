import httpx
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.shared.auth_utils import check_resource_allowed, resource_url_from_server_url


class OAuthIntrospectionTokenVerifier(TokenVerifier):
    """Verify bearer tokens through an OAuth introspection endpoint."""

    def __init__(
        self,
        *,
        introspection_endpoint: str,
        resource_server_url: str,
        client_id: str,
        client_secret: str,
    ) -> None:
        self._introspection_endpoint = introspection_endpoint
        self._resource_server_url = resource_server_url
        self._resource_url = resource_url_from_server_url(resource_server_url)
        self._client_id = client_id
        self._client_secret = client_secret

    async def verify_token(self, token: str) -> AccessToken | None:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                self._introspection_endpoint,
                data={
                    "token": token,
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )

        if response.status_code != 200:
            return None

        payload = response.json()
        if not payload.get("active", False):
            return None

        aud = payload.get("aud")
        if not self._audience_matches(aud):
            return None

        scopes = payload.get("scope", "")
        scope_list = scopes.split() if isinstance(scopes, str) and scopes else []

        return AccessToken(
            token=token,
            client_id=payload.get("client_id", self._client_id),
            scopes=scope_list,
            expires_at=payload.get("exp"),
            resource=self._resource_url,
        )

    def _audience_matches(self, aud: str | list[str] | None) -> bool:
        if isinstance(aud, list):
            return any(self._is_allowed_resource(item) for item in aud)
        if isinstance(aud, str):
            return self._is_allowed_resource(aud)
        return False

    def _is_allowed_resource(self, resource: str) -> bool:
        return check_resource_allowed(
            requested_resource=resource_url_from_server_url(resource),
            configured_resource=self._resource_url,
        )
