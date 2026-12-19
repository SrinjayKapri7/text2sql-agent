import secrets

from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader

from app.core.config import Settings, get_settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(
    key: str | None = Depends(api_key_header),
    settings: Settings = Depends(get_settings),
) -> str:
    if key and any(secrets.compare_digest(key, valid) for valid in settings.api_key_list):
        return key
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing API key",
    )


def current_user(
    key: str = Depends(require_api_key),
    settings: Settings = Depends(get_settings),
) -> str | None:
    """The app user behind the API key (RLS uses it). The user never chooses it."""
    return settings.api_key_users[key]