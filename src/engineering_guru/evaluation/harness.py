"""Provider-neutral benchmark execution records and quality metrics."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Callable
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from engineering_guru.artifacts.store import ArtifactRef, FileSystemArtifactStore


class BenchmarkCase(BaseModel):
    model_config = ConfigDict(frozen=True)

    case_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    category: str = Field(min_length=1, max_length=80)
    objective: str = Field(min_length=1, max_length=20_000)
    acceptance_criterion_ids: tuple[str, ...] = Field(min_length=1)
    tags: tuple[str, ...] = ()


class BenchmarkRun(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: str
    case_id: str
    completed: bool
    acceptance_criteria_total: int = Field(gt=0)
    acceptance_criteria_passed: int = Field(ge=0)
    escaped_defects: int = Field(ge=0)
    human_interventions: int = Field(ge=0)
    duration_seconds: float = Field(ge=0)
    estimated_cost_usd: float = Field(ge=0)
    model_provider: str = Field(min_length=1, max_length=120)
    model_name: str = Field(min_length=1, max_length=120)
    repository_commit: str | None = None
    failure_reason: str | None = None
    created_at: datetime

    @classmethod
    def create(
        cls,
        case: BenchmarkCase,
        *,
        completed: bool,
        acceptance_criteria_passed: int,
        escaped_defects: int = 0,
        human_interventions: int = 0,
        duration_seconds: float,
        estimated_cost_usd: float,
        model_provider: str,
        model_name: str,
        repository_commit: str | None = None,
        failure_reason: str | None = None,
    ) -> "BenchmarkRun":
        return cls(
            run_id=str(uuid4()), case_id=case.case_id, completed=completed,
            acceptance_criteria_total=len(case.acceptance_criterion_ids),
            acceptance_criteria_passed=acceptance_criteria_passed,
            escaped_defects=escaped_defects, human_interventions=human_interventions,
            duration_seconds=duration_seconds, estimated_cost_usd=estimated_cost_usd,
            model_provider=model_provider, model_name=model_name,
            repository_commit=repository_commit, failure_reason=failure_reason,
            created_at=datetime.now(timezone.utc),
        )


class EvaluationSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    total_runs: int
    completion_rate: float
    acceptance_criteria_pass_rate: float
    escaped_defects_per_completed_task: float
    human_intervention_rate: float
    mean_duration_seconds: float
    mean_cost_usd: float


def summarize_runs(runs: list[BenchmarkRun] | tuple[BenchmarkRun, ...]) -> EvaluationSummary:
    """Aggregate rates with explicit denominators and safe empty-suite behavior."""
    total = len(runs)
    completed = [run for run in runs if run.completed]
    criteria_total = sum(run.acceptance_criteria_total for run in runs)
    criteria_passed = sum(run.acceptance_criteria_passed for run in runs)
    return EvaluationSummary(
        total_runs=total,
        completion_rate=len(completed) / total if total else 0.0,
        acceptance_criteria_pass_rate=criteria_passed / criteria_total if criteria_total else 0.0,
        escaped_defects_per_completed_task=(
            sum(run.escaped_defects for run in completed) / len(completed) if completed else 0.0
        ),
        human_intervention_rate=(
            sum(1 for run in runs if run.human_interventions > 0) / total if total else 0.0
        ),
        mean_duration_seconds=(
            sum(run.duration_seconds for run in runs) / total if total else 0.0
        ),
        mean_cost_usd=sum(run.estimated_cost_usd for run in runs) / total if total else 0.0,
    )


class EvaluationHarness:
    """Runs one injected benchmark operation and stores its immutable result artifact."""

    def __init__(self, artifact_store: FileSystemArtifactStore) -> None:
        self.artifact_store = artifact_store

    def run_case(
        self,
        case: BenchmarkCase,
        runner: Callable[[BenchmarkCase], dict],
    ) -> tuple[BenchmarkRun, ArtifactRef]:
        raw = runner(case)
        run = BenchmarkRun.create(case, **raw)
        reference = self.artifact_store.put(
            run.model_dump_json(indent=2).encode("utf-8"),
            media_type="application/vnd.engineering-guru.benchmark-run+json",
        )
        return run, reference
