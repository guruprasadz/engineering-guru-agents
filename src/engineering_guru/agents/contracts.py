"""Structured, reviewable outputs produced by analysis agents."""

from enum import StrEnum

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


class FileChangeKind(StrEnum):
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"


class ProposedFileChange(BaseModel):
    model_config = ConfigDict(frozen=True)

    path: str = Field(min_length=1, max_length=500)
    kind: FileChangeKind
    content: str | None = None
    rationale: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def validate_content(self) -> "ProposedFileChange":
        if self.kind in {FileChangeKind.CREATE, FileChangeKind.UPDATE} and self.content is None:
            raise ValueError("Create and update changes require complete file content.")
        if self.kind == FileChangeKind.DELETE and self.content is not None:
            raise ValueError("Delete changes must not contain file content.")
        return self


class ImplementationProposal(BaseModel):
    """A proposed change set. It is data only and is never applied by this agent."""

    model_config = ConfigDict(frozen=True)

    summary: str = Field(min_length=1, max_length=5000)
    changes: tuple[ProposedFileChange, ...] = Field(min_length=1, max_length=50)
    test_plan: tuple[str, ...] = Field(min_length=1, max_length=30)
    risks: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_unique_safe_paths(self) -> "ImplementationProposal":
        paths = [change.path for change in self.changes]
        if len(paths) != len(set(paths)):
            raise ValueError("A proposal may change each path only once.")
        for path in paths:
            normalized = path.replace(chr(92), "/")
            parts = normalized.split("/")
            if normalized.startswith("/") or any(part in {"", ".", ".."} for part in parts):
                raise ValueError(f"Unsafe repository-relative path: {path!r}")
            if parts[0] == ".git":
                raise ValueError("Proposals must not modify Git metadata.")
        return self


class VerificationCommandResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    command: str = Field(min_length=1, max_length=2000)
    exit_code: int
    stdout: str = Field(default="", max_length=12000)
    stderr: str = Field(default="", max_length=12000)


class CriterionVerification(BaseModel):
    model_config = ConfigDict(frozen=True)

    criterion_id: str = Field(pattern=r"^AC-[0-9]{3}$")
    passed: bool
    evidence: str = Field(min_length=1, max_length=3000)


class VerificationReport(BaseModel):
    """Independent assessment of supplied evidence, not a substitute for running tests."""

    model_config = ConfigDict(frozen=True)

    passed: bool
    criterion_results: tuple[CriterionVerification, ...]
    findings: tuple[str, ...] = ()
    residual_risks: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_unique_criteria(self) -> "VerificationReport":
        ids = [item.criterion_id for item in self.criterion_results]
        if len(ids) != len(set(ids)):
            raise ValueError("Verification criterion IDs must be unique.")
        return self
