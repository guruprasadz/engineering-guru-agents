"""Structured, reviewable outputs produced by analysis agents."""

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RepositoryFinding(BaseModel):
    model_config = ConfigDict(frozen=True)

    category: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    detail: str = Field(min_length=1, max_length=3000)
    evidence_paths: tuple[str, ...] = ()


class RepositoryAnalysis(BaseModel):
    model_config = ConfigDict(frozen=True)

    summary: str = Field(min_length=1, max_length=5000)
    architecture_observations: tuple[str, ...] = ()
    findings: tuple[RepositoryFinding, ...] = ()
    risks: tuple[str, ...] = ()
    recommended_next_steps: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_unique_findings(self) -> "RepositoryAnalysis":
        keys = [(item.category, item.title) for item in self.findings]
        if len(keys) != len(set(keys)):
            raise ValueError("Repository findings must have unique category/title pairs.")
        return self


class AcceptanceCriterion(BaseModel):
    model_config = ConfigDict(frozen=True)

    criterion_id: str = Field(pattern=r"^AC-[0-9]{3}$")
    statement: str = Field(min_length=1, max_length=1000)
    verification_method: str = Field(min_length=1, max_length=1000)


class RequirementQuestion(BaseModel):
    model_config = ConfigDict(frozen=True)

    question: str = Field(min_length=1, max_length=1000)
    why_it_matters: str = Field(min_length=1, max_length=1000)
    blocking: bool = False


class RequirementsSpecification(BaseModel):
    model_config = ConfigDict(frozen=True)

    objective: str = Field(min_length=1, max_length=5000)
    goals: tuple[str, ...] = ()
    functional_requirements: tuple[str, ...] = ()
    non_functional_requirements: tuple[str, ...] = ()
    acceptance_criteria: tuple[AcceptanceCriterion, ...] = Field(min_length=1)
    assumptions: tuple[str, ...] = ()
    out_of_scope: tuple[str, ...] = ()
    constraints: tuple[str, ...] = ()
    open_questions: tuple[RequirementQuestion, ...] = ()
    risks: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_criterion_ids(self) -> "RequirementsSpecification":
        ids = [item.criterion_id for item in self.acceptance_criteria]
        if len(ids) != len(set(ids)):
            raise ValueError("Acceptance criterion IDs must be unique.")
        return self
