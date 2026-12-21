"""Contract and boundary tests for analysis agents."""

import pytest

from engineering_guru.agents.contracts import RepositoryAnalysis, RequirementsSpecification
from engineering_guru.agents.repository_analyst import RepositoryAnalystAgent
from engineering_guru.agents.requirements_analyst import RequirementsAnalystAgent
from engineering_guru.models.contracts import ModelResponse
from engineering_guru.repository.models import RepositoryProfile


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


def profile() -> RepositoryProfile:
    return RepositoryProfile(
        repository_url="https://github.com/example/service",
        commit_sha="a" * 40,
        languages=["Python"],
        frameworks=["FastAPI"],
        package_managers=["pip"],
        root_files=["pyproject.toml", "README.md"],
        file_paths=["pyproject.toml", "README.md", "src/app.py"],
        inspected_file_count=3,
        analyzed_file_count=1,
        recommended_commands=[],
        warnings=[],
    )


def test_repository_analyst_returns_validated_artifact_and_constrains_request():
    gateway = FakeGateway(
        '{"summary":"Python service","architecture_observations":["FastAPI dependency detected"],'
        '"findings":[{"category":"framework","title":"FastAPI","detail":"Manifest metadata '
        'indicates FastAPI.","evidence_paths":["pyproject.toml"]}],"risks":[],'
        '"recommended_next_steps":["Inspect application entry points"]}'
    )
    result = RepositoryAnalystAgent(gateway).run(profile(), task_id="task-1")

    assert isinstance(result, RepositoryAnalysis)
    assert result.findings[0].evidence_paths == ("pyproject.toml",)
    request = gateway.requests[0]
    assert request.purpose == "repository_analysis"
    assert request.requirements.structured_output is True
    assert "Do not claim that you inspected source contents" in request.messages[0].content


def test_repository_analyst_rejects_unobserved_paths():
    gateway = FakeGateway(
        '{"summary":"Analysis","findings":[{"category":"code","title":"Issue",'
        '"detail":"Unsupported claim","evidence_paths":["src/secret.py"]}]}'
    )
    with pytest.raises(ValueError, match="paths absent"):
        RepositoryAnalystAgent(gateway).run(profile(), task_id="task-2")


def test_requirements_analyst_generates_testable_acceptance_criteria():
    gateway = FakeGateway(
        '{"objective":"Add health endpoint","goals":["Expose service health"],'
        '"functional_requirements":["Provide a health response"],'
        '"acceptance_criteria":[{"criterion_id":"AC-001",'
        '"statement":"The health endpoint returns HTTP 200 when healthy.",'
        '"verification_method":"Send an HTTP request and assert status 200."}],'
        '"open_questions":[{"question":"Should readiness include dependencies?",'
        '"why_it_matters":"This changes health semantics.","blocking":true}]}'
    )
    analysis = RepositoryAnalysis(summary="Python API")
    result = RequirementsAnalystAgent(gateway).run(
        "Add a health endpoint", analysis, task_id="task-3"
    )

    assert isinstance(result, RequirementsSpecification)
    assert result.acceptance_criteria[0].criterion_id == "AC-001"
    assert result.open_questions[0].blocking is True
    assert gateway.requests[0].purpose == "requirements_analysis"


def test_requirements_analyst_rejects_blank_objective():
    gateway = FakeGateway("{}")
    with pytest.raises(ValueError, match="objective"):
        RequirementsAnalystAgent(gateway).run(
            "  ", RepositoryAnalysis(summary="Python API"), task_id="task-4"
        )


def test_requirements_contract_rejects_duplicate_acceptance_ids():
    with pytest.raises(ValueError, match="unique"):
        RequirementsSpecification.model_validate({
            "objective": "Build feature",
            "acceptance_criteria": [
                {"criterion_id": "AC-001", "statement": "A", "verification_method": "Test A"},
                {"criterion_id": "AC-001", "statement": "B", "verification_method": "Test B"},
            ],
        })
