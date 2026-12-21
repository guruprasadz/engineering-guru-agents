"""Generate a structured implementation proposal without applying changes."""

from uuid import uuid4

from engineering_guru.agents.contracts import (
    ImplementationProposal,
    RepositoryAnalysis,
    RequirementsSpecification,
)
from engineering_guru.models.contracts import (
    DataClassification,
    ModelMessage,
    ModelRequest,
    ModelRequirements,
    MessageRole,
)


class ImplementationAgent:
    """Proposes complete file changes; it has no filesystem or execution capability."""

    def __init__(
        self, gateway: object, *, data_classification: DataClassification = DataClassification.INTERNAL
    ) -> None:
        self._gateway = gateway
        self._data_classification = data_classification

    def run(
        self,
        objective: str,
        requirements: RequirementsSpecification,
        repository_analysis: RepositoryAnalysis,
        repository_context: str,
        *,
        task_id: str,
    ) -> ImplementationProposal:
        if not objective.strip():
            raise ValueError("objective must not be empty")
        if not repository_context.strip():
            raise ValueError("repository_context must not be empty")
        system = (
            "You are a careful senior software engineer. Produce a minimal, coherent implementation "
            "proposal using only the supplied repository context and requirements. Return complete "
            "file contents for every create/update operation. Do not claim to have applied changes, "
            "run commands, or verified behavior. Do not invent unseen APIs or files. Preserve existing "
            "conventions. Include a practical test plan and risks. Never modify .git metadata, secrets, "
            "credentials, CI permissions, deployment configuration, or branch protection. Return only "
            "JSON matching the requested schema."
        )
        user = (
            f"Task ID: {task_id}\nObjective:\n{objective.strip()}\n\nRequirements:\n"
            f"{requirements.model_dump_json(indent=2)}\n\nRepository analysis:\n"
            f"{repository_analysis.model_dump_json(indent=2)}\n\nRelevant repository context:\n"
            f"{repository_context}"
        )
        request = ModelRequest(
            request_id=str(uuid4()), task_id=task_id, purpose="implementation_proposal",
            messages=(
                ModelMessage(role=MessageRole.SYSTEM, content=system),
                ModelMessage(role=MessageRole.USER, content=user),
            ),
            requirements=ModelRequirements(
                minimum_context_tokens=8192, structured_output=True,
                data_classification=self._data_classification,
            ),
            temperature=0.0, response_schema_name="ImplementationProposal",
        )
        response, _run_record = self._gateway.invoke(request)
        return self._gateway.validate_structured_response(response, ImplementationProposal)
