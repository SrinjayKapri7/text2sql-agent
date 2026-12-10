from fastapi import APIRouter, Depends

from app.core.security import require_api_key

public = APIRouter()
protected = APIRouter(prefix="/v1", dependencies=[Depends(require_api_key)])


@public.get("/health")
def health() -> dict:
    return {"status": "ok"}


@protected.get("/ping")
def ping() -> dict:
    return {"message": "pong"}