from spec_sheet_mcp.config import settings

from .oauth import get_oauth_credentials
from .service_account import get_service_account_credentials


def get_credentials():
    if settings.google_auth_method == "service_account":
        return get_service_account_credentials(settings.google_service_account_key_path)
    else:
        return get_oauth_credentials(
            client_id=settings.google_oauth_client_id,
            client_secret=settings.google_oauth_client_secret,
            token_path=settings.google_oauth_token_path,
        )
