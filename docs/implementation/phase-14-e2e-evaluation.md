# Phase 14: End-to-End Integration and Evaluation

## Integration coverage

The integration suite exercises the durable control-plane path across:
- task/project persistence and append-only workflow journal,
- task-scoped Git worktree creation,
- dirty diff capture in the content-addressed artifact store,
- durable workspace checkpoint manifests,
- recovery from newly constructed orchestration/workspace manager instances,
- policy decision persistence and approval-gated GitHub delivery.

The suite uses temporary local Git repositories and fake remote/API boundaries. It does not require Docker, live GitHub credentials, or a model provider in CI.

## Evaluation harness

Benchmark cases define an objective, category, acceptance-criterion IDs, and tags. Each run captures completion, criterion outcomes, escaped defects, human interventions, duration, estimated cost, model/provider identity, and repository commit. Run records are stored as immutable JSON artifacts.

The aggregate metrics are:
- completion rate,
- acceptance-criterion pass rate,
- escaped defects per completed task,
- human-intervention rate,
- mean duration,
- mean estimated cost.

Metrics use explicit denominators and return zero for an empty suite. The harness does not infer success from model claims; the injected benchmark runner must supply independently collected results.

## Benchmark discipline

Keep benchmark cases version-controlled and stable. Compare model/provider changes against the same cases and pinned repository commits. Report both aggregate and per-category metrics. Do not optimize cost or latency at the expense of acceptance pass rate or escaped-defect rate.

## Limitations

This phase provides integration coverage and a reusable evaluation harness. It does not yet provide a production scheduler, parallel benchmark workers, statistical significance analysis, mutation-testing engine, automatic regression thresholds, or a hosted dashboard.
