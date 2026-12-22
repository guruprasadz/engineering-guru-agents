"""Tests for verified GitHub OAuth operator identity."""
import pytest

from engineering_guru.security import github_oauth as oauth


def test_current_identity_verifies_github_user_and_allowlist(monkeypatch):
    monkeypatch.setattr(oauth, "_config", lambda: ("client-id", "secret", "callback"))
    monkeypatch.setattr(oauth, "_load_token", lambda _client: "opaque-token")
    monkeypatch.setattr(
        oauth, "_request",
        lambda _url, token=None: {"login": "ReleaseOperator", "id": 1234}
        if token == "opaque-token" else {},
    )
    monkeypatch.setenv("EGA_GITHUB_ALLOWED_OPERATORS", "another,releaseoperator")
    assert oauth.current_identity() == {
        "login": "ReleaseOperator", "github_user_id": "1234",
    }


def test_current_identity_rejects_unapproved_github_account(monkeypatch):
    monkeypatch.setattr(oauth, "_config", lambda: ("client-id", "secret", "callback"))
    monkeypatch.setattr(oauth, "_load_token", lambda _client: "opaque-token")
    monkeypatch.setattr(
        oauth, "_request", lambda _url, token=None: {"login": "stranger", "id": 999},
    )
    monkeypatch.setenv("EGA_GITHUB_ALLOWED_OPERATORS", "releaseoperator")
    with pytest.raises(oauth.GitHubOAuthError, match="not an authorized operator"):
        oauth.current_identity()


def test_current_identity_requires_allowlist(monkeypatch):
    monkeypatch.setattr(oauth, "_config", lambda: ("client-id", "secret", "callback"))
    monkeypatch.setattr(oauth, "_load_token", lambda _client: "opaque-token")
    monkeypatch.setattr(
        oauth, "_request", lambda _url, token=None: {"login": "operator", "id": 999},
    )
    monkeypatch.delenv("EGA_GITHUB_ALLOWED_OPERATORS", raising=False)
    with pytest.raises(oauth.GitHubOAuthError, match="must list permitted"):
        oauth.current_identity()


def test_current_identity_requires_existing_session(monkeypatch):
    monkeypatch.setattr(oauth, "_config", lambda: ("client-id", "secret", "callback"))
    monkeypatch.setattr(oauth, "_load_token", lambda _client: None)
    with pytest.raises(oauth.GitHubOAuthError, match="ega auth login"):
        oauth.current_identity()


def test_callback_configuration_is_loopback_only(monkeypatch):
    monkeypatch.setenv("EGA_GITHUB_OAUTH_CLIENT_ID", "client")
    monkeypatch.setenv("EGA_GITHUB_OAUTH_CLIENT_SECRET", "secret")
    monkeypatch.setenv(
        "EGA_GITHUB_OAUTH_CALLBACK_URL",
        "http://0.0.0.0:8765/oauth/github/callback",
    )
    with pytest.raises(oauth.GitHubOAuthError, match="loopback URL"):
        oauth._config()
