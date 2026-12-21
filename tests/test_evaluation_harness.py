"""Evaluation harness metrics and immutable result artifact tests."""

from engineering_guru.artifacts.store import FileSystemArtifactStore
from engineering_guru.evaluation.harness import (
    BenchmarkCase, BenchmarkRun, EvaluationHarness, summarize_runs,
)


def case():
    return BenchmarkCase(
        case_id="python-bug-001", category="bug-fix",
        objective="Fix the documented parsing defect",
        acceptance_criterion_ids=("AC-001", "AC-002"),
        tags=("python", "regression"),
    )


def test_evaluation_harness_persists_run_as_content_addressed_artifact(tmp_path):
    harness = EvaluationHarness(FileSystemArtifactStore(tmp_path / "artifacts"))
    run, reference = harness.run_case(
        case(),
        lambda benchmark: {
            "completed": True,
            "acceptance_criteria_passed": 2,
            "escaped_defects": 0,
            "human_interventions": 1,
            "duration_seconds": 120.0,
            "estimated_cost_usd": 0.42,
            "model_provider": "fake",
            "model_name": "test-model",
            "repository_commit": "a" * 40,
        },
    )
    restored = harness.artifact_store.get(reference)
    assert run.case_id == "python-bug-001"
    assert b'"completed": true' in restored
    assert reference.digest


def test_metrics_use_explicit_denominators():
    first = BenchmarkRun.create(
        case(), completed=True, acceptance_criteria_passed=2,
        escaped_defects=1, human_interventions=1, duration_seconds=100,
        estimated_cost_usd=0.5, model_provider="fake", model_name="m1",
    )
    second = BenchmarkRun.create(
        case(), completed=False, acceptance_criteria_passed=1,
        escaped_defects=0, human_interventions=0, duration_seconds=200,
        estimated_cost_usd=1.5, model_provider="fake", model_name="m1",
        failure_reason="Verification failed",
    )
    summary = summarize_runs([first, second])
    assert summary.total_runs == 2
    assert summary.completion_rate == 0.5
    assert summary.acceptance_criteria_pass_rate == 0.75
    assert summary.escaped_defects_per_completed_task == 1.0
    assert summary.human_intervention_rate == 0.5
    assert summary.mean_duration_seconds == 150
    assert summary.mean_cost_usd == 1.0


def test_empty_evaluation_suite_has_safe_zero_metrics():
    summary = summarize_runs([])
    assert summary.total_runs == 0
    assert summary.completion_rate == 0
    assert summary.acceptance_criteria_pass_rate == 0
