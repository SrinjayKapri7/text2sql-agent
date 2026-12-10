from fastapi import FastAPI

from app.api.routes import protected, public
from app.core.config import get_settings


def create_app() -> FastAPI:
    get_settings()  # fail fast if .env is missing something
    app = FastAPI(title="text2sql-agent", version="0.1.0")
    app.include_router(public)
    app.include_router(protected)
    return app


app = create_app()