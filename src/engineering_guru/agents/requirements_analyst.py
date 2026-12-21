"""Requirements analyst: convert an objective and repository analysis into a spec."""

from uuid import uuid4

from engineering_guru.agents.contracts import RepositoryAnalysis, RequirementsSpecification
from engineering_guru.models.contracts import (
    DataClassification,
    ModelMessage,
    ModelRequest,
    ModelRequirements,
    MessageRole,
)


class RequirementsAnalystAgent:
    """Produces testable requirements; it cannot plan or implement the work."""

    def __init__(self, gateway: object, *, data_classification: DataClassification = DataClassification.INTERNAL) -> None:
        self._gateway = gateway
        self._data_classification = data_classification

    def run(
        self,
        objective: str,
        repository_analysis: RepositoryAnalysis,
        *,
        task_id: str,
    ) -> RequirementsSpecification:
        if not objective.strip():
            raise ValueError("objective must not be empty")
        system = (
            "You are a senior product-minded requirements analyst. Convert the supplied "
            "engineering objective into a precise, testable specification. Use repository "
            "analysis as context, not as proof of details it does not contain. Do not invent "
            "business rules, APIs, performance targets, or user preferences. Put uncertain "
            "decisions in open_questions and label assumptions explicitly. Acceptance criteria "
            "must be observable and independently verifiable. Do not produce implementation "
            "steps, code, or tool calls. Return only JSON matching the provided schema."
        )
        user = (
            f"Task ID: {task_id}\nObjective:\n{objective.strip()}\n\n"
            "Repository analysis:\n"
            f"{repository_analysis.model_dump_json(indent=2)}"
        )
        request = ModelRequest(
            request_id=str(uuid4()),
            task_id=task_id,
            purpose="requirements_analysis",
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
            response_schema_name="RequirementsSpecification",
        )
        response, _run_record = self._gateway.invoke(request)
        return self._gateway.validate_structured_response(response, RequirementsSpecification)
