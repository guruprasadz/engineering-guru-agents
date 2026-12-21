"""Repository analyst: interpret deterministic repository evidence without tools."""

from uuid import uuid4

from engineering_guru.agents.contracts import RepositoryAnalysis
from engineering_guru.models.contracts import (
    DataClassification,
    ModelMessage,
    ModelRequest,
    ModelRequirements,
    MessageRole,
)
from engineering_guru.repository.models import RepositoryProfile


class RepositoryAnalystAgent:
    """Turns a pinned RepositoryProfile into a structured analysis artifact.

    The agent has no repository, shell, network, or filesystem access. Its only
    capability is one constrained model invocation through ModelGateway.
    """

    def __init__(self, gateway: object, *, data_classification: DataClassification = DataClassification.INTERNAL) -> None:
        self._gateway = gateway
        self._data_classification = data_classification

    def run(self, profile: RepositoryProfile, *, task_id: str) -> RepositoryAnalysis:
        system = (
            "You are a senior repository analyst. Analyze only the supplied repository "
            "profile. Do not claim that you inspected source contents: the profile contains "
            "tracked paths and selected manifest-derived metadata, not arbitrary source code. "
            "Separate observed facts from hypotheses. Cite only paths present in file_paths "
            "or root_files. If evidence is insufficient, state that limitation. Do not propose "
            "executing commands or modifying the repository. Return only JSON matching the "
            "provided schema."
        )
        user = (
            "Produce a concise but useful repository analysis for the following pinned profile.\n"
            f"Task ID: {task_id}\n"
            f"Repository profile:\n{profile.model_dump_json(indent=2)}"
        )
        request = ModelRequest(
            request_id=str(uuid4()),
            task_id=task_id,
            purpose="repository_analysis",
            messages=(
                ModelMessage(role=MessageRole.SYSTEM, content=system),
                ModelMessage(role=MessageRole.USER, content=user),
            ),
            requirements=ModelRequirements(
                minimum_context_tokens=8192,
                structured_output=True,
                data_classification=self._data_classification,
            ),
            temperature=0.0,
            response_schema_name="RepositoryAnalysis",
        )
        response, _run_record = self._gateway.invoke(request)
        analysis = self._gateway.validate_structured_response(response, RepositoryAnalysis)
        allowed_paths = set(profile.file_paths) | set(profile.root_files)
        unknown_paths = {
            path
            for finding in analysis.findings
            for path in finding.evidence_paths
            if path not in allowed_paths
        }
        if unknown_paths:
            raise ValueError(
                "Repository analysis cited paths absent from the supplied profile: "
                + ", ".join(sorted(unknown_paths))
            )
        return analysis
