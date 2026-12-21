"""Independently assess implementation evidence against acceptance criteria."""

from uuid import uuid4

from engineering_guru.agents.contracts import (
    ImplementationProposal,
    RequirementsSpecification,
    VerificationCommandResult,
    VerificationReport,
)
from engineering_guru.models.contracts import (
    DataClassification,
    ModelMessage,
    ModelRequest,
    ModelRequirements,
    MessageRole,
)


class VerificationAgent:
    """Reviews supplied diffs and execution evidence; it cannot execute or alter code."""

    def __init__(
        self, gateway: object, *, data_classification: DataClassification = DataClassification.INTERNAL
    ) -> None:
        self._gateway = gateway
        self._data_classification = data_classification

    def run(
        self,
        requirements: RequirementsSpecification,
        proposal: ImplementationProposal,
        command_results: tuple[VerificationCommandResult, ...] | list[VerificationCommandResult],
        *,
        task_id: str,
    ) -> VerificationReport:
        if not command_results:
            raise ValueError("At least one independently collected command result is required")
        system = (
            "You are an independent verification engineer. Assess only the supplied proposal, "
            "acceptance criteria, and command results. Do not assume a command passed unless its "
            "exit code is zero. Distinguish missing evidence from a failure. Every acceptance "
            "criterion must have an explicit result and concrete evidence. Review whether the test "
            "plan is adequate, identify regressions and residual risks, and do not trust claims made "
            "by the implementation author without corroborating evidence. You did not execute these "
            "commands. Return only JSON matching VerificationReport."
        )
        user = (
            f"Task ID: {task_id}\nRequirements:\n{requirements.model_dump_json(indent=2)}"
            f"\n\nImplementation proposal:\n{proposal.model_dump_json(indent=2)}"
            f"\n\nIndependently collected command results:\n"
            + "\n".join(result.model_dump_json() for result in command_results)
        )
        request = ModelRequest(
            request_id=str(uuid4()), task_id=task_id, purpose="independent_verification",
            messages=(
                ModelMessage(role=MessageRole.SYSTEM, content=system),
                ModelMessage(role=MessageRole.USER, content=user),
            ),
            requirements=ModelRequirements(
                minimum_context_tokens=8192, structured_output=True,
                data_classification=self._data_classification,
            ),
            temperature=0.0, response_schema_name="VerificationReport",
        )
        response, _run_record = self._gateway.invoke(request)
        report = self._gateway.validate_structured_response(response, VerificationReport)
        expected = {criterion.criterion_id for criterion in requirements.acceptance_criteria}
        actual = {result.criterion_id for result in report.criterion_results}
        if actual != expected:
            raise ValueError("Verification report must cover every acceptance criterion exactly once.")
        commands_succeeded = all(result.exit_code == 0 for result in command_results)
        criteria_succeeded = all(result.passed for result in report.criterion_results)
        if report.passed and not (commands_succeeded and criteria_succeeded):
            raise ValueError("Verifier cannot pass when a command or acceptance criterion failed.")
        if report.passed and report.findings:
            raise ValueError("Verifier cannot pass while reporting unresolved findings.")
        return report
