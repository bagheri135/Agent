"""Application entry point."""

import uvicorn
from fastapi import FastAPI

from agent import __version__
from agent.api.health import router as health_router
from agent.core.config import get_settings


def create_app() -> FastAPI:
    """Build the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        description="Local-first, extensible Agent Management Platform.",
        version=__version__,
    )
    app.include_router(health_router)
    return app


app = create_app()


def run() -> None:
    """Start the API server with the configured host and port."""
    settings = get_settings()
    uvicorn.run("agent.main:app", host=settings.api_host, port=settings.api_port)


if __name__ == "__main__":
    run()
