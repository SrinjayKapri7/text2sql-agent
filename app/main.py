from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.feedback import router as feedback_router
from app.api.query import router as query_router
from app.api.routes import protected, public
from app.core.config import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.graph.output_guard import redact
    from app.graph.schema import allowed_tables
    allowed_tables()          # warm the schema cache (also fails fast if the DB is down)
    # Load the PII model once, before the first visitor. Without this, 10 people asking right after a
    # start loaded 10 copies at the same time: memory full, first answers 30 s instead of 6 s.
    redact("warm up 1234567890")
    yield
    from app.db.audit import close_audit_pool
    from app.db.pool import close_pool
    from app.db.users import close_auth_pool
    from app.core.tracing import flush
    flush()                   # send the last Langfuse traces before exit
    close_pool()              # close DB connections cleanly on shutdown
    close_audit_pool()
    close_auth_pool()


def create_app() -> FastAPI:
    get_settings()  # fail fast if .env is missing something
    app = FastAPI(title="text2sql-agent", version="0.1.0", lifespan=lifespan)
    app.include_router(public)
    app.include_router(protected)
    app.include_router(query_router)
    app.include_router(feedback_router)
    return app


app = create_app()