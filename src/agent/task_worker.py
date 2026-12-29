"""Background LLM task worker that executes queued tasks using configured providers."""

from __future__ import annotations

import logging
import threading
import time
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import select

from agent.api.providers import OpenAICompatibleProviderManager
from agent.db.models import Agent, AgentConfig, Execution, Task
from agent.db.session import Database
from agent.providers import ModelProviderError
from agent.secrets import SecretError, SecretStore, create_secret_store, redact

logger = logging.getLogger(__name__)


class TaskWorkerLoop:
    """Polls durable queued tasks and executes LLM prompt tasks via configured providers."""

    def __init__(
        self,
        *,
        database: Database,
        provider_manager: OpenAICompatibleProviderManager,
        secret_store: SecretStore | None = None,
        poll_interval_seconds: float = 0.75,
        worker_id: str | None = None,
    ) -> None:
        self._database = database
        self._provider_manager = provider_manager
        self._secret_store = secret_store
        self._poll_interval = poll_interval_seconds
        self._worker_id = worker_id or str(uuid4())
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def worker_id(self) -> str:
        return self._worker_id

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """Start the background polling thread if not already running."""
        if self.is_running:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            name="agent-task-worker",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        """Signal the polling thread to stop and wait briefly for exit."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                worked = self.process_one()
            except Exception:
                logger.exception("TaskWorkerLoop iteration failed")
                worked = False
            if not worked:
                self._stop_event.wait(self._poll_interval)

    def _resolve_secret_store(self) -> SecretStore:
        if self._secret_store is not None:
            return self._secret_store
        self._secret_store = create_secret_store()
        return self._secret_store

    def _claim_next_task(self) -> tuple[str, str, str, Any, str, int] | None:
        now = datetime.now(UTC)
        with self._database.session_scope() as session:
            row = session.scalars(
                select(Task)
                .where(Task.status == "queued")
                .order_by(Task.priority.asc(), Task.queue_seq.asc(), Task.created_at.asc())
                .limit(1)
            ).first()
            if row is None:
                return None

            row.status = "running"
            row.queue_seq = None
            row.next_attempt_at = None
            row.attempts_used = (row.attempts_used or 0) + 1
            row.updated_at = now

            execution_id = str(uuid4())
            execution = Execution(
                execution_id=execution_id,
                task_id=row.task_id,
                attempt_number=row.attempts_used,
                state="running",
                worker_id=self._worker_id,
                created_at=now,
                started_at=now,
            )
            session.add(execution)
            session.flush()
            return (
                row.task_id,
                row.agent_id,
                row.task_type,
                row.input_document,
                execution_id,
                row.attempts_used,
            )

    def _load_agent_defaults(self, agent_id: str) -> dict[str, Any]:
        with self._database.session_scope() as session:
            agent = session.get(Agent, agent_id)
            config = session.get(AgentConfig, agent_id)
            doc = (
                config.config_document
                if config and isinstance(config.config_document, dict)
                else {}
            )
            mp = doc.get("model_provider") if isinstance(doc.get("model_provider"), dict) else {}
            return {
                "agent_name": agent.name if agent else agent_id,
                "provider": mp.get("provider") or doc.get("provider"),
                "model": mp.get("model") or doc.get("model"),
                "system_prompt": doc.get("system_prompt"),
            }

    def _finish_success(
        self,
        *,
        task_id: str,
        execution_id: str,
        started_monotonic: float,
        output_document: dict[str, Any],
    ) -> None:
        now = datetime.now(UTC)
        duration_ms = max(0, int((time.perf_counter() - started_monotonic) * 1000))
        with self._database.session_scope() as session:
            task = session.get(Task, task_id)
            execution = session.get(Execution, execution_id)
            if task is not None:
                task.status = "succeeded"
                task.output_document = output_document
                task.updated_at = now
            if execution is not None and execution.state == "running":
                execution.state = "succeeded"
                execution.finished_at = now
                execution.duration_ms = duration_ms
                execution.result_document = output_document

    def _finish_failure(
        self,
        *,
        task_id: str,
        execution_id: str,
        started_monotonic: float,
        code: str,
        message: str,
    ) -> None:
        now = datetime.now(UTC)
        duration_ms = max(0, int((time.perf_counter() - started_monotonic) * 1000))
        safe_message = str(redact(message))[:1000]
        error_doc = {"code": code, "message": safe_message}
        with self._database.session_scope() as session:
            task = session.get(Task, task_id)
            execution = session.get(Execution, execution_id)
            if task is not None:
                task.status = "failed"
                task.output_document = None
                task.updated_at = now
            if execution is not None and execution.state == "running":
                execution.state = "failed"
                execution.finished_at = now
                execution.duration_ms = duration_ms
                execution.error_document = error_doc

    def process_one(self) -> bool:
        """Claim and execute a single queued task; return True if a task was processed."""
        claimed = self._claim_next_task()
        if claimed is None:
            return False

        task_id, agent_id, _task_type, input_doc, execution_id, _attempt = claimed
        started = time.perf_counter()

        try:
            defaults = self._load_agent_defaults(agent_id)
            payload = input_doc if isinstance(input_doc, dict) else {}
            prompt = str(payload.get("prompt") or payload.get("message") or "").strip()
            if not prompt:
                self._finish_failure(
                    task_id=task_id,
                    execution_id=execution_id,
                    started_monotonic=started,
                    code="validation_error",
                    message="Task input_document must include a non-empty 'prompt'.",
                )
                return True

            provider_name = str(payload.get("provider") or defaults.get("provider") or "").strip()
            if not provider_name:
                records = self._provider_manager.list_records()
                if not records:
                    self._finish_failure(
                        task_id=task_id,
                        execution_id=execution_id,
                        started_monotonic=started,
                        code="provider_missing",
                        message="No model provider is configured. Add one in Model Providers.",
                    )
                    return True
                provider_name = records[0].name

            model = str(payload.get("model") or defaults.get("model") or "").strip() or None
            system_prompt = (
                str(payload.get("system_prompt") or defaults.get("system_prompt") or "").strip()
                or None
            )

            secret_store = self._resolve_secret_store()
            response = self._provider_manager.generate_chat(
                name=provider_name,
                secret_store=secret_store,
                prompt=prompt,
                system_prompt=system_prompt,
                model=model,
            )
            output_document: dict[str, Any] = {
                "text": response.text,
                "provider": response.provider,
                "model": response.model,
                "usage": {
                    "prompt": response.usage.prompt_tokens,
                    "completion": response.usage.completion_tokens,
                    "total": response.usage.total_tokens,
                },
                "latency_ms": response.latency_ms,
                "finish_reason": response.finish_reason,
                "agent_name": defaults.get("agent_name"),
            }
            self._finish_success(
                task_id=task_id,
                execution_id=execution_id,
                started_monotonic=started,
                output_document=output_document,
            )
            return True
        except KeyError:
            self._finish_failure(
                task_id=task_id,
                execution_id=execution_id,
                started_monotonic=started,
                code="provider_not_found",
                message="Configured model provider was not found.",
            )
            return True
        except SecretError as exc:
            self._finish_failure(
                task_id=task_id,
                execution_id=execution_id,
                started_monotonic=started,
                code="secret_store_error",
                message=str(exc),
            )
            return True
        except ModelProviderError as exc:
            self._finish_failure(
                task_id=task_id,
                execution_id=execution_id,
                started_monotonic=started,
                code="provider_error",
                message=str(exc),
            )
            return True
        except Exception as exc:
            logger.exception("Unexpected error executing task %s", task_id)
            self._finish_failure(
                task_id=task_id,
                execution_id=execution_id,
                started_monotonic=started,
                code="execution_error",
                message=str(exc),
            )
            return True
