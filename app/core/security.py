"""Who is calling? Two ways in:
- Web UI:  Authorization: Bearer <JWT>  (signed by our Next.js server after Google login)
- Scripts: X-API-Key: <key>             (eval, Locust, curl)
The user_id (RLS identity) always comes from the token/key, never from the request body."""
import hashlib
import re
import secrets
from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
bearer = HTTPBearer(auto_error=False)

JWT_ISSUER = "text2sql-ui"        # our Next.js server
JWT_AUDIENCE = "text2sql-api"     # this API
JWT_ALGORITHM = "HS256"
JWT_MAX_LIFETIME_S = 600          # tokens living longer than 10 min are refused
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True)
class Identity:
    user_id: str | None           # None → RLS shows 0 rows (fail closed)
    email: str | None = None      # only for JWT (web UI) users
    key_id: str | None = None     # only for API keys: a hash, never the key itself

    @property
    def person(self) -> str:
        """One code per Google email or API key: whose limits, chat memory and votes these are.
        NOT user_id: that is the access level, and all visitors share 'demo'.
        Hashed, so no email address ends up in Redis or in the logs."""
        who = f"email:{self.email}" if self.email else f"key:{self.key_id}"
        return hashlib.sha256(who.encode()).hexdigest()[:24]


def _unauthorized(detail: str = "Invalid or missing credentials") -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail,
                         headers={"WWW-Authenticate": "Bearer"})


def verify_jwt(token: str, settings: Settings) -> str:
    """Check signature, issuer, audience, expiry and lifetime. Returns the email (sub)."""
    try:
        claims = jwt.decode(
            token,
            settings.auth_jwt_secret.get_secret_value(),
            algorithms=[JWT_ALGORITHM],            # fixed list: no "none", no algorithm swap
            audience=JWT_AUDIENCE,
            issuer=JWT_ISSUER,
            options={"require": ["exp", "iat", "sub", "iss", "aud"]},
            leeway=30,                             # small clock difference Vercel ↔ VM
        )
    except jwt.PyJWTError:
        raise _unauthorized()
    if claims["exp"] - claims["iat"] > JWT_MAX_LIFETIME_S:
        raise _unauthorized()
    email = str(claims["sub"]).strip().lower()
    if not EMAIL_RE.match(email):
        raise _unauthorized()
    return email


def current_identity(
    cred: HTTPAuthorizationCredentials | None = Depends(bearer),
    key: str | None = Depends(api_key_header),
    settings: Settings = Depends(get_settings),
) -> Identity:
    if cred is not None:                           # a bad token never falls back to the API key
        email = verify_jwt(cred.credentials, settings)
        from app.db.users import resolve_user      # lazy: tests swap it, no DB needed
        return Identity(user_id=resolve_user(email), email=email)
    if key and any(secrets.compare_digest(key, valid) for valid in settings.api_key_list):
        return Identity(user_id=settings.api_key_users[key],
                        key_id=hashlib.sha256(key.encode()).hexdigest()[:16])
    raise _unauthorized()


def current_user(identity: Identity = Depends(current_identity)) -> str | None:
    """The app user behind the token or key (RLS uses it)."""
    return identity.user_id