from fastapi import APIRouter, Depends, HTTPException
from redis import RedisError

from app.core.config import Settings, get_settings
from app.core.limits import credit, limit_requests
from app.core.security import Identity, current_identity, current_user
from app.db.pool import run_query

public = APIRouter()
protected = APIRouter(prefix="/v1", dependencies=[Depends(current_user), Depends(limit_requests)])


@public.get("/health")
def health() -> dict:
    return {"status": "ok"}


@protected.get("/ping")
def ping() -> dict:
    return {"message": "pong"}


@protected.get("/me")
def me(identity: Identity = Depends(current_identity)) -> dict:
    """Who am I + which states can I see. The UI shows this in the demo banner."""
    if identity.email:                               # web UI: page load = login
        from app.db.users import resolve_user
        resolve_user(identity.email, touch=True)
    states: list[str] = []
    if identity.user_id is not None:
        _, rows = run_query("SELECT auth.my_states()", user_id=identity.user_id)
        states = sorted(rows[0][0])
    return {"user_id": identity.user_id, "email": identity.email, "states": states}


@protected.get("/usage")
def usage(identity: Identity = Depends(current_identity),
          s: Settings = Depends(get_settings)) -> dict:
    """Today's credit in dollars, yours and the whole app's. The UI shows it under the user's name."""
    try:
        return credit(identity, s)
    except RedisError:
        raise HTTPException(status_code=503, detail="Usage is unavailable")
