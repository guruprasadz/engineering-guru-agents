import json

import pytest

from engineering_guru.application.services import (
    create_project, get_repository_profile, list_repository_profiles, save_repository_profile,
)
from engineering_guru.domain.errors import NotFoundError
from engineering_guru.persistence.database import Base, create_database_engine, create_session_factory
from engineering_guru.repository.models import RepositoryProfile


@pytest.fixture
def session():
    engine = create_database_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    with factory() as db:
        yield db
    engine.dispose()


def profile(commit: str, language: str = "Python"):
    return RepositoryProfile(
        repository_url="https://github.com/acme/service",
        commit_sha=commit * 40,
        languages=[language], frameworks=[], package_managers=["pip"],
        root_files=["pyproject.toml"], file_paths=["src/app.py"],
        inspected_file_count=1, analyzed_file_count=1,
        recommended_commands=[], warnings=[],
    )


def test_profiles_are_versioned_by_commit_and_retrievable(session):
    project = create_project(session, "service", "https://github.com/acme/service")
    first = save_repository_profile(session, project.id, profile("a"))
    same = save_repository_profile(session, project.id, profile("a"))
    second = save_repository_profile(session, project.id, profile("b", "Java"))
    assert first.id == same.id
    assert second.id != first.id
    assert get_repository_profile(session, project.id, "a" * 40).commit_sha == "a" * 40
    assert get_repository_profile(session, project.id).commit_sha == "b" * 40
    assert len(list_repository_profiles(session, project.id)) == 2
    assert json.loads(first.profile_json)["languages"] == ["Python"]


def test_profile_operations_reject_unknown_project(session):
    with pytest.raises(NotFoundError):
        list_repository_profiles(session, "missing")
    with pytest.raises(NotFoundError):
        get_repository_profile(session, "missing")
