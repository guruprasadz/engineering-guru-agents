# Phase 19: production pipeline composition

## Scope

Phase 18 introduced a durable pipeline but left its service callbacks to callers.
This phase adds a supported composition root that adapts the pipeline to the
lease-aware worker and a CLI entry point for operator-owned service factories.

## Runtime composition

- `PipelineTaskHandler` adapts a worker task and its `LeaseGuard` to
  `AutonomousEngineeringPipeline.run`.
- `build_pipeline_worker` composes the SQLAlchemy session factory,
  `PipelineServices`, pipeline, and `WorkerRuntime`.
- `load_pipeline_services` loads a trusted operator-owned
  `package.module:factory` and validates its return type.
- `ega worker --pipeline-services-factory package.module:factory` runs this
  composition. The existing `--handler` extension point remains available.
  The two modes are mutually exclusive.

## Service factory contract

The factory takes no arguments and returns a `PipelineServices` instance.
It configures model, workspace, execution, review, policy, and delivery adapters.
Each callback receives the task, lease guard, and `StageContext`; it must
propagate the guard to every side-effecting adapter and use the supplied
idempotency key for external operations.

Delivery authorization remains a separate callback. The composition root does
not grant approval, merge pull requests, or manufacture credentials. Provider
credentials must be loaded by the operator's secret-management mechanism and
must never be embedded in source code or task payloads.

## Operational limitation

This is a production composition seam, not a turnkey provider bundle. The
repository does not yet ship a concrete hosted-model adapter or a universal
GitHub/workspace policy configuration. An operator must supply and test those
integrations before enabling autonomous execution against a real repository.
Use a non-production repository and least-privilege credentials for initial
deployment.

## Validation

Unit tests cover handler delegation, composition, invalid service factories,
and CLI mode selection. Full CI remains the acceptance gate.
