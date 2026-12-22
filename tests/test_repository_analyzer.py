import base64
import json

import pytest

from engineering_guru.repository.analyzer import build_profile, is_sensitive_path
from engineering_guru.repository.git import GitRepositoryReader, RepositoryInspectionError


def test_detects_python_and_fastapi_from_manifest():
    entries = [
        ("pyproject.toml", 100, "100644", "blob"),
        ("src/api.py", 20, "100644", "blob"),
        ("tests/test_api.py", 20, "100644", "blob"),
        (".env", 20, "100644", "blob"),
        ("id_rsa", 20, "100600", "blob"),
        ("src/link.py", 20, "120000", "blob"),
    ]
    contents = {
        "pyproject.toml": b'[project]\ndependencies = ["fastapi>=0.1"]\n',
    }
    profile = build_profile(
        "https://github.com/example/project", "a" * 40, entries, contents,
    )
    assert profile.languages == ["Python"]
    assert profile.frameworks == ["FastAPI"]
    assert profile.recommended_commands[0].kind == "install"
    assert any(command.command == "python -m pytest" for command in profile.recommended_commands)
    assert ".env" not in profile.file_paths
    assert "id_rsa" not in profile.file_paths
    assert "src/link.py" not in profile.file_paths


def test_detects_node_scripts_without_executing_them():
    entries = [
        ("package.json", 100, "100644", "blob"),
        ("package-lock.json", 10, "100644", "blob"),
        ("src/index.ts", 20, "100644", "blob"),
    ]
    contents = {
        "package.json": json.dumps({
            "dependencies": {"react": "^19.0.0"},
            "scripts": {"test": "echo do-not-run", "build": "webpack"},
        }).encode(),
    }
    profile = build_profile(
        "https://github.com/example/project", "b" * 40, entries, contents,
    )
    assert profile.languages == ["TypeScript"]
    assert profile.frameworks == ["React"]
    assert "npm" in profile.package_managers
    assert [item.command for item in profile.recommended_commands] == [
        "npm test", "npm run build",
    ]


@pytest.mark.parametrize("path", [
    ".env", ".env.production", ".npmrc", "secrets/token.txt",
    "config/service-account.json", "certs/server.pem",
    "node_modules/pkg/index.js", "src/id_ed25519",
])
def test_sensitive_paths_are_excluded(path):
    assert is_sensitive_path(path)


@pytest.mark.parametrize("url", [
    "git@github.com:owner/repo.git",
    "file:///tmp/repo",
    "https://user:password@github.com/owner/repo.git",
    "http://github.com/owner/repo.git",
    "https://example.com/owner/repo.git",
    "https://github.com:bad/owner/repo.git",
    "https://github.com/owner/repo.git?token=secret",
    "https://github.com/owner/repo.git#branch",
])
def test_git_reader_rejects_unsafe_or_unsupported_urls(url):
    with pytest.raises(RepositoryInspectionError):
        GitRepositoryReader().inspect(url)


def test_git_reader_rejects_control_characters():
    with pytest.raises(RepositoryInspectionError):
        GitRepositoryReader._validate_url("https://github.com/owner/repo.git\n")


def test_github_read_token_is_passed_only_through_child_environment(tmp_path):
    env = GitRepositoryReader._authenticated_environment(
        tmp_path, "https://github.com/acme/private-repo.git", "ghp-example-token"
    )
    assert env["GIT_CONFIG_KEY_0"] == "http.https://github.com/.extraheader"
    header = env["GIT_CONFIG_VALUE_0"]
    encoded = header.removeprefix("AUTHORIZATION: basic ")
    assert base64.b64decode(encoded).decode() == "x-access-token:ghp-example-token"


def test_github_read_token_is_rejected_for_other_hosts(tmp_path):
    with pytest.raises(RepositoryInspectionError):
        GitRepositoryReader._authenticated_environment(
            tmp_path, "https://gitlab.com/acme/private-repo.git", "token"
        )


def test_github_read_token_rejects_control_characters(tmp_path):
    with pytest.raises(RepositoryInspectionError):
        GitRepositoryReader._authenticated_environment(
            tmp_path, "https://github.com/acme/private-repo.git", "token\\nvalue"
        )
