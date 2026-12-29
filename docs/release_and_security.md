# Release Notes, Versioning & Supply-Chain Security (v1.0.0)

## Semantic Versioning Policy
- **MAJOR (`X.0.0`)**: Breaking changes to the Management API, Plugin Manifest schema, or database contract.
- **MINOR (`0.X.0`)**: Backward-compatible features, endpoints, providers, or extension points.
- **PATCH (`0.0.X`)**: Backward-compatible bug fixes, security hardening, and performance improvements.

## v1.0.0 Release Notes
- Completed all **14 roadmap phases (131/131 tasks)**:
  - Durable Task Queue, Scheduling, Recovery, Execution History
  - Security: Secret Redaction, Permissions, Approvals, Sandbox, Hash-chained Audit Log
  - Management API v1 with scoped Bearer authentication
  - Observability: Correlation IDs, Structured Logs, Prometheus/JSON Metrics, Alerts, Resource Monitoring
  - Vendor-independent Model Providers, Local Ollama, Context Window, Fallback, and Budget Controls
  - Multi-Agent Messaging, Groups, Delegation Guardrails, DAG Planning & Coordination
  - Plugin Manifest, Extension API (5 types), Permission Broker, Isolated Subprocess Runner, SDK & Signed Marketplace
  - Responsive, Accessible, Bilingual (FA RTL / EN LTR) Management Dashboard UI (`/dashboard`)
  - Backup/Verify/Restore, Cross-platform Portability, Migrations, Safe Upgrade Rollback, Scale Benchmarks & DR Runbook

## Security & Supply-Chain Checklist
- Core Phase 8–14 modules rely on the **Python standard library** (`json`, `hashlib`, `hmac`, `sqlite3`, `zipfile`, `subprocess`, `urllib.request`) to minimize third-party supply-chain exposure.
- All plugin packages published to `PluginMarketplace` require valid HMAC-SHA256 signatures verified via constant-time `hmac.compare_digest`.
- Untrusted plugin code runs in isolated subprocesses (`python -I`, scrubbed environment, explicit timeout).
- All logs, error responses, alerts, and audit records pass through `agent.secrets.redact`.
- Before tagging a release, run:
  ```powershell
  uv run ruff check src tests
  uv run pytest
  ```
