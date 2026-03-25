from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    google_auth_method: Literal["service_account", "oauth"] = "service_account"
    google_service_account_key_path: Path = Path("./credentials/service-account.json")
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    google_oauth_token_path: Path = Path("./credentials/oauth-token.json")

    mcp_transport: Literal["stdio", "streamable-http"] = "stdio"
    mcp_host: str = "0.0.0.0"
    mcp_port: int = 8000
    mcp_http_auth_mode: Literal["none", "static-bearer", "oauth-introspection"] = "none"
    mcp_http_bearer_token: str = ""
    mcp_http_auth_issuer_url: str = ""
    mcp_http_auth_resource_server_url: str = ""
    mcp_http_auth_introspection_endpoint: str = ""
    mcp_http_auth_client_id: str = ""
    mcp_http_auth_client_secret: str = ""
    mcp_http_auth_required_scopes: str = "mcp:tools"
    mcp_http_auth_service_documentation_url: str = ""
    mcp_http_allowed_origins: str = ""

    workflow_output_dir: Path = Path(".workflow")
    workflow_audit_log_max_events: int = 1000
    provider_transport_log_max_events: int = 2000
    live_execution_policy_mode: Literal["permissive", "allowlist"] = "permissive"
    live_execution_allowed_github_repositories: str = ""
    live_execution_allowed_linear_teams: str = ""
    live_execution_allowed_jira_projects: str = ""
    live_execution_allowed_base_urls: str = ""

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
