import pytest
from pydantic import ValidationError

from engineering_guru.execution.profiles import (
    ProjectExecutionProfile, load_project_execution_profiles,
)


def profile(image=None):
    return {
        "image": image or "registry.example/ega@sha256:" + "a" * 64,
        "verification_commands": [["python", "-m", "pytest"]],
        "resources": {"cpu_cores": 1.5, "memory_mb": 1024, "pids_limit": 128},
        "command_timeout_seconds": 300,
    }


def test_loads_project_scoped_execution_profiles():
    profiles = load_project_execution_profiles(
        '{"project-1": ' + __import__("json").dumps(profile()) + "}"
    )
    assert profiles["project-1"].verification_commands == (("python", "-m", "pytest"),)
    assert profiles["project-1"].resources.memory_mb == 1024


@pytest.mark.parametrize("mutate", [
    lambda value: value.update(image="latest"),
    lambda value: value.update(verification_commands=[[""]]),
    lambda value: value.update(command_timeout_seconds=3601),
    lambda value: value.update(resources={"memory_mb": 64}),
    lambda value: value.update(network_enabled=True),
])
def test_rejects_unsafe_or_unknown_profile_fields(mutate):
    value = profile()
    mutate(value)
    with pytest.raises((ValidationError, ValueError)):
        ProjectExecutionProfile.model_validate(value)


def test_profile_map_rejects_invalid_project_identifiers():
    with pytest.raises(ValueError, match="project identifiers"):
        load_project_execution_profiles('{"../outside": ' + __import__("json").dumps(profile()) + "}")


def test_empty_profile_configuration_uses_no_overrides():
    assert load_project_execution_profiles(None) == {}
