"""Application entry point."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from agent import __version__
from agent.api.agents import router as agents_router
from agent.api.auth import SCOPE_ADMIN, ApiToken, TokenRegistry, hash_token
from agent.api.dashboard import router as dashboard_router
from agent.api.errors import register_error_handlers
from agent.api.executions import router as executions_router
from agent.api.gateway import router as gateway_router
from agent.api.health import router as health_router
from agent.api.media import router as media_router
from agent.api.meta import router as meta_router
from agent.api.metrics import router as metrics_router
from agent.api.observability import router as observability_router
from agent.api.providers import OpenAICompatibleProviderManager
from agent.api.providers import router as providers_router
from agent.api.setup import router as setup_router
from agent.api.system_control import router as system_control_router
from agent.api.tasks import router as tasks_router
from agent.api.telegram import router as telegram_router
from agent.api.workspaces import router as workspaces_router
from agent.audit import AuditLog
from agent.core.config import get_settings
from agent.db.session import Database, get_database
from agent.logging_config import CorrelationIdMiddleware
from agent.metrics import MetricsRegistry
from agent.observability import AlertManager, ModelUsageTracker
from agent.providers import ProviderRegistry
from agent.secrets import SecretStore
from agent.task_worker import TaskWorkerLoop
from agent.worker import WorkerManager


def create_app(
    *,
    database: Database | None = None,
    token_registry: TokenRegistry | None = None,
    audit_log: AuditLog | None = None,
    metrics_registry: MetricsRegistry | None = None,
    worker_manager: WorkerManager | None = None,
    alert_manager: AlertManager | None = None,
    model_usage_tracker: ModelUsageTracker | None = None,
    secret_store: SecretStore | None = None,
    provider_registry: ProviderRegistry | None = None,
    provider_manager: OpenAICompatibleProviderManager | None = None,
    setup_env_path: Path | None = None,
    enable_background_worker: bool = False,
) -> FastAPI:
    """Build the FastAPI application."""
    settings = get_settings()
    resolved_registry = (
        provider_registry if provider_registry is not None else ProviderRegistry()
    )
    resolved_provider_manager = (
        provider_manager
        if provider_manager is not None
        else OpenAICompatibleProviderManager(
            provider_registry=resolved_registry,
            database=database,
        )
    )
    task_worker: TaskWorkerLoop | None = None
    if database is not None:
        task_worker = TaskWorkerLoop(
            database=database,
            provider_manager=resolved_provider_manager,
            secret_store=secret_store,
        )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if enable_background_worker and task_worker is not None:
            task_worker.start()
        try:
            yield
        finally:
            if task_worker is not None:
                task_worker.stop()

    app = FastAPI(
        title=settings.app_name,
        description="Local-first, extensible Agent Management Platform.",
        version=__version__,
        lifespan=lifespan,
    )
    app.state.database = database
    app.state.setup_env_path = setup_env_path
    if token_registry is not None:
        resolved_tokens = token_registry
    elif settings.admin_token and settings.admin_token.strip():
        resolved_tokens = TokenRegistry(
            [
                ApiToken(
                    actor_id="admin",
                    token_sha256=hash_token(settings.admin_token.strip()),
                    scopes=frozenset({SCOPE_ADMIN}),
                )
            ]
        )
    else:
        resolved_tokens = TokenRegistry()
    app.state.token_registry = resolved_tokens
    app.state.audit_log = audit_log if audit_log is not None else AuditLog()
    app.state.metrics_registry = (
        metrics_registry if metrics_registry is not None else MetricsRegistry()
    )
    app.state.worker_manager = worker_manager
    app.state.task_worker = task_worker
    app.state.alert_manager = alert_manager if alert_manager is not None else AlertManager()
    app.state.model_usage_tracker = (
        model_usage_tracker if model_usage_tracker is not None else ModelUsageTracker()
    )
    app.state.secret_store = secret_store
    app.state.provider_registry = resolved_registry
    app.state.provider_manager = resolved_provider_manager
    register_error_handlers(app)
    app.add_middleware(CorrelationIdMiddleware)
    app.include_router(health_router)
    app.include_router(meta_router)
    app.include_router(setup_router)
    app.include_router(dashboard_router)
    app.include_router(metrics_router)
    app.include_router(observability_router)
    app.include_router(providers_router)
    app.include_router(agents_router)
    app.include_router(tasks_router)
    app.include_router(executions_router)
    app.include_router(workspaces_router)
    app.include_router(system_control_router)
    app.include_router(media_router)
    app.include_router(telegram_router)
    app.include_router(gateway_router)
    return app


app = create_app(
    database=get_database(),
    setup_env_path=Path(".env"),
    enable_background_worker=True,
)


def run() -> None:
    """Start the API server with the configured host and port."""
    settings = get_settings()
    uvicorn.run("agent.main:app", host=settings.api_host, port=settings.api_port)


if __name__ == "__main__":
    run()
