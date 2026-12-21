# Phase 15: Operational Hardening and Runbooks

## Observability

The observability package provides:
- JSON structured logs with UTC timestamps.
- Task and correlation context propagation through context variables.
- Redaction for common bearer credentials, GitHub tokens, AWS access-key IDs, key/value secret fields, and PEM private-key blocks.
- An allowlist of structured log fields.
- Thread-safe counters and observations with bounded-cardinality label keys.

Metrics are process-local in this phase. Export to Prometheus/OpenTelemetry can be added behind the same interface when a hosted worker deployment exists.

## Readiness diagnostics

Run `ega diagnostics` to check database connectivity, artifact write/read integrity, and Docker CLI availability. Docker is optional unless `--require-docker` is supplied. Diagnostics do not execute repository code.

## Production deployment checklist

1. Run the control plane as a dedicated non-root OS user.
2. Keep the database, artifact root, workspace root, and checkpoint root outside the repository checkout.
3. Restrict data directories to the service account; encrypt disks and backups at rest.
4. Use PostgreSQL for multi-worker deployments. SQLite is intended for a single-host local installation.
5. Store GitHub/model credentials in a secret manager. Inject short-lived, repository-scoped credentials only after policy authorization.
6. Keep the Docker daemon on trusted infrastructure. Never mount its socket into task containers.
7. Use digest-pinned execution images and scan/sign them in the image build pipeline.
8. Restrict egress at the host/network layer; container `--network none` is the current default.
9. Set CPU, memory, PID, disk, output, and wall-clock limits. Enforce log/output quotas before multi-tenant deployment.
10. Configure retention and deletion policies for workspaces, logs, diffs, prompts, and model-provider metadata.
11. Enable centralized log shipping with access controls and retention. Never log credentials or raw environment maps.
12. Monitor database capacity, artifact bytes, task queue age, execution timeouts, recovery failures, CI failures, and authorization denials.

## Backup and restore

### SQLite local deployment

- Stop task workers before a filesystem-level backup.
- Prefer SQLite's online backup API or the `sqlite3 .backup` command; do not copy only the main database file while WAL mode is active.
- Back up the artifact store and workspace/checkpoint roots in the same recovery point.
- Preserve repository Git metadata and the exact commit IDs referenced by checkpoints.
- Encrypt backups and test restores on an isolated host.

### PostgreSQL/object storage deployment

- Use managed PostgreSQL point-in-time recovery and versioned object storage.
- Keep database and artifact retention aligned. Database references must not outlive artifacts required for recovery.
- Restore a database snapshot and matching artifact version together.

### Recovery drill

1. Restore database and artifact storage to an isolated environment.
2. Verify Alembic revision and run `ega diagnostics`.
3. Recover a task through the orchestrator.
4. Validate artifact digests and workspace branch/HEAD identities.
5. Reconcile any uncertain GitHub branch or PR side effects before retrying.
6. Record RPO, RTO, missing artifacts, and corrective actions.

## Incident runbooks

### Suspected credential exposure
- Revoke the affected token at its issuer.
- Stop affected workers and prevent new privileged actions.
- Review authorization decisions, delivery logs, GitHub audit events, and provider usage.
- Rotate dependent credentials and re-run tasks only with newly scoped credentials.
- Preserve relevant audit artifacts while restricting access.

### Worker or container termination
- Do not infer task failure from a missing process.
- Read the durable task journal and latest checkpoint.
- Verify workspace root, branch, HEAD, dirty diff digest, and artifact references.
- Recreate only the execution container; do not reconstruct missing workspace data from untrusted model summaries.
- Resume from the last verified checkpoint or fail closed if evidence is inconsistent.

### GitHub API timeout
- Query branch and pull-request state before retrying.
- Compare remote head SHA, base SHA, and PR identity to the durable delivery record.
- Never blindly repeat merge or branch mutation operations.

## Security limitations

Docker is not a complete hostile multi-tenant boundary. A compromised Docker daemon or host can compromise the control plane. Before accepting hostile public repositories in a multi-tenant hosted service, use hardened worker isolation (for example, microVMs), network egress controls, output quotas, credential brokering, and independent security review.

This release is operationally documented but is not yet a managed production service. It lacks distributed metrics export, alert routing, worker leases/heartbeats, automated backup scheduling, multi-tenant identity/SSO, and a hardened cloud execution runtime.


CI runs repository-wide Ruff Pyflakes checks (`ruff check . --select F`) on Python 3.11, 3.12, and 3.13. Broader style/import modernization is intentionally not enforced until the existing codebase is consistently formatted.
