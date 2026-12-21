"""Tests for proposal-only implementation and independent verification agents."""

import pytest

from engineering_guru.agents.contracts import (
    AcceptanceCriterion,
    FileChangeKind,
    ImplementationProposal,
    ProposedFileChange,
    RepositoryAnalysis,
    RequirementsSpecification,
    VerificationCommandResult,
)
from engineering_guru.agents.implementation import ImplementationAgent
from engineering_guru.agents.verifier import VerificationAgent
from engineering_guru.models.contracts import ModelResponse


class FakeGateway:
    def __init__(self, content: str) -> None:
        self.content = content
        self.requests = []

    def invoke(self, request):
        self.requests.append(request)
        return ModelResponse(content=self.content), object()

    @staticmethod
    def validate_structured_response(response, schema):
        return schema.model_validate_json(response.content)


def requirements():
    return RequirementsSpecification(
        objective="Add a health endpoint",
        acceptance_criteria=[
            AcceptanceCriterion(
                criterion_id="AC-001",
                statement="Healthy service returns HTTP 200",
                verification_method="HTTP integration test",
            ),
            AcceptanceCriterion(
                criterion_id="AC-002",
                statement="Unhealthy service returns HTTP 503",
                verification_method="HTTP integration test",
            ),
        ],
    )


def test_proposal_contract_rejects_path_traversal_and_git_metadata():
    with pytest.raises(ValueError, match="Unsafe"):
        ImplementationProposal(
            summary="Bad path",
            changes=[ProposedFileChange(
                path="../secrets", kind=FileChangeKind.UPDATE,
                content="leak", rationale="No",
            )],
            test_plan=["pytest"],
        )
    with pytest.raises(ValueError, match="Git metadata"):
        ImplementationProposal(
            summary="Bad path",
            changes=[ProposedFileChange(
                path=".git/config", kind=FileChangeKind.DELETE, rationale="No",
            )],
            test_plan=["pytest"],
        )


def test_implementation_agent_returns_proposal_and_does_not_claim_execution():
    gateway = FakeGateway(
        '{"summary":"Add health route","changes":[{"path":"src/app.py","kind":"update",'
        '"content":"def health(): return {\\"status\\": \\"ok\\"}","rationale":"Expose health."}],'
        '"test_plan":["pytest tests/test_health.py"],"risks":[]}'
    )
    proposal = ImplementationAgent(gateway).run(
        "Add a health endpoint", requirements(), RepositoryAnalysis(summary="FastAPI app"),
        "src/app.py contains the FastAPI application.", task_id="task-10",
    )
    assert isinstance(proposal, ImplementationProposal)
    assert proposal.changes[0].path == "src/app.py"
    assert gateway.requests[0].purpose == "implementation_proposal"
    assert "no filesystem" in ImplementationAgent.__doc__.lower()


def test_verifier_rejects_missing_acceptance_criterion():
    gateway = FakeGateway(
        '{"passed":true,"criterion_results":[{"criterion_id":"AC-001","passed":true,'
        '"evidence":"Integration test returned 200."}],"findings":[]}'
    )
    proposal = ImplementationProposal(
        summary="Add route",
        changes=[ProposedFileChange(
            path="src/app.py", kind=FileChangeKind.UPDATE,
            content="route", rationale="Add endpoint",
        )],
        test_plan=["pytest"],
    )
    with pytest.raises(ValueError, match="every acceptance criterion"):
        VerificationAgent(gateway).run(
            requirements(), proposal,
            [VerificationCommandResult(command="pytest", exit_code=0)], task_id="task-11",
        )


def test_verifier_cannot_pass_when_a_command_failed():
    gateway = FakeGateway(
        '{"passed":true,"criterion_results":['
        '{"criterion_id":"AC-001","passed":true,"evidence":"Test evidence."},'
        '{"criterion_id":"AC-002","passed":true,"evidence":"Test evidence."}],'
        '"findings":[]}'
    )
    proposal = ImplementationProposal(
        summary="Add route",
        changes=[ProposedFileChange(
            path="src/app.py", kind=FileChangeKind.UPDATE,
            content="route", rationale="Add endpoint",
        )],
        test_plan=["pytest"],
    )
    with pytest.raises(ValueError, match="cannot pass"):
        VerificationAgent(gateway).run(
            requirements(), proposal,
            [VerificationCommandResult(command="pytest", exit_code=1, stderr="failed")],
            task_id="task-12",
        )


def test_verifier_accepts_complete_passing_evidence():
    gateway = FakeGateway(
        '{"passed":true,"criterion_results":['
        '{"criterion_id":"AC-001","passed":true,"evidence":"HTTP test observed 200."},'
        '{"criterion_id":"AC-002","passed":true,"evidence":"HTTP test observed 503."}],'
        '"findings":[],"residual_risks":[]}'
    )
    proposal = ImplementationProposal(
        summary="Add route",
        changes=[ProposedFileChange(
            path="src/app.py", kind=FileChangeKind.UPDATE,
            content="route", rationale="Add endpoint",
        )],
        test_plan=["pytest"],
    )
    report = VerificationAgent(gateway).run(
        requirements(), proposal,
        [VerificationCommandResult(command="pytest", exit_code=0, stdout="2 passed")],
        task_id="task-13",
    )
    assert report.passed is True
    assert gateway.requests[0].purpose == "independent_verification"
