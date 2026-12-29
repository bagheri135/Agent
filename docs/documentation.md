# Agent Platform Documentation (v1.0)

## Architecture Overview
- **Core Runtime & Task Queue:** Durable SQLite/SQLAlchemy models (`src/agent/db/models.py`), workers (`src/agent/worker.py`), and Alembic migrations.
- **Security & Governance:** Secret redaction (`agent.secrets`), hash-chained audit log (`agent.audit`), Bearer token auth (`agent.api.auth`), permission broker (`agent.plugins.PermissionBroker`).
- **Observability (Phase 8):** Structured logging with correlation IDs (`agent.logging_config`), Prometheus/JSON metrics (`agent.metrics`), real-time agent status, failure reporting, alert events, and resource usage (`agent.observability`).
- **Model Providers (Phase 9):** Vendor-independent `ModelProvider` interface, local `OllamaProvider`, per-agent `AgentModelRouter`, `ContextWindowManager`, `BudgetTracker`, and `ModelGateway` fallback (`agent.providers`).
- **Multi-Agent Collaboration (Phase 10):** `AgentMessageBus`, `GroupRegistry`, `MissionPlanner`, `ExecutionCoordinator`, `DelegationManager`, guardrails, and `DecisionAuditTrail` (`agent.collaboration`).
- **Plugins & Marketplace (Phases 11 & 14):** `ExtensionAPI`, `PluginManifest`, `PluginManager`, `PluginHost`, `IsolatedPluginRunner` (`agent.plugins`), SDK (`agent.plugin_sdk`), and HMAC-signed `PluginMarketplace` (`agent.marketplace`).
- **Operations (Phase 13):** Backup/verify/restore, portable path normalization, `ConfigMigrator`, `SafeUpgradeManager`, and capacity benchmarking (`agent.operations`).

## Management API Endpoints
| Endpoint | Auth | Purpose |
|---|---|---|
| `GET /health` | Public | Liveness & readiness probe |
| `GET /dashboard` | Public UI | Self-contained bilingual Management Dashboard |
| `GET /api/v1/metrics` | Bearer | JSON snapshot of health, queue, executions, workers |
| `GET /api/v1/metrics/prometheus` | Bearer | Prometheus exposition format |
| `GET /api/v1/observability/agents` | Bearer | Real-time agent status and running executions |
| `GET /api/v1/observability/failures` | Bearer | Failed executions, retried tasks, long-running jobs |
| `GET /api/v1/observability/alerts` | Bearer | Recorded notification events |
| `POST /api/v1/observability/alerts/{id}/acknowledge` | Bearer | Acknowledge an alert event |
| `GET /api/v1/observability/resources` | Bearer | CPU, RAM, disk, and model token usage |

## Plugin SDK Quick Reference
Use `agent.plugin_sdk.create_manifest(...)` to define a validated `PluginManifest`, implement `register(api: ExtensionAPI)` for any of the 5 extension types (`ai_provider`, `tool`, `connector`, `trigger`, `ui_extension`), and validate manifests with `validate_plugin_manifest_file(path)`.
