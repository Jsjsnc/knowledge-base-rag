from fastapi import FastAPI

from app.api.router import api_router
from app.core.config import get_settings
from app.core.resources import lifespan


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""

    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        debug=settings.debug,
        description="Enterprise document knowledge base and RAG question answering system.",
        lifespan=lifespan,
    )
    application.include_router(api_router, prefix=settings.api_v1_prefix)
    return application


app = create_app()

