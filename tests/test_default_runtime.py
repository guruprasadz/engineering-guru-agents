import pytest

from engineering_guru.workflow.default_runtime import DefaultRuntime, _required


def test_required_runtime_setting_uses_supplied_environment():
    assert _required("EGA_EXECUTION_IMAGE", {"EGA_EXECUTION_IMAGE": "image@sha256:" + "a" * 64})


def test_required_runtime_setting_fails_closed():
    with pytest.raises(ValueError, match="EGA_EXECUTION_IMAGE"):
        _required("EGA_EXECUTION_IMAGE", {})


def test_verification_commands_require_operator_allowlist():
    assert DefaultRuntime._commands({
        "EGA_VERIFICATION_COMMANDS": '[["python", "-m", "pytest"], ["ruff", "check", "."]]'
    }) == (("python", "-m", "pytest"), ("ruff", "check", "."))


@pytest.mark.parametrize("value", ["", "[]", '{"test": "pytest"}', '[["pytest"], [""]]', '[["pytest", 1]]'])
def test_verification_commands_reject_invalid_or_empty_configuration(value):
    with pytest.raises(ValueError):
        DefaultRuntime._commands({"EGA_VERIFICATION_COMMANDS": value})
