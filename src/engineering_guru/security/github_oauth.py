"""GitHub OAuth identity verification for human policy operators.

Access tokens are kept in the operating-system credential store. The application
never accepts a username supplied on the command line as proof of identity.
"""
from __future__ import annotations

import json
import os
import secrets
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

CALLBACK_HOST = "127.0.0.1"
CALLBACK_PORT = 8765
CALLBACK_PATH = "/oauth/github/callback"
KEYRING_SERVICE = "engineering-guru-agents/github-oauth"


class GitHubOAuthError(RuntimeError):
    """OAuth login or authenticated identity verification failed."""


def _config() -> tuple[str, str, str]:
    client_id = os.environ.get("EGA_GITHUB_OAUTH_CLIENT_ID", "").strip()
    client_secret = os.environ.get("EGA_GITHUB_OAUTH_CLIENT_SECRET", "").strip()
    callback = os.environ.get(
        "EGA_GITHUB_OAUTH_CALLBACK_URL",
        f"http://{CALLBACK_HOST}:{CALLBACK_PORT}{CALLBACK_PATH}",
    ).strip()
    if not client_id or not client_secret:
        raise GitHubOAuthError(
            "Set EGA_GITHUB_OAUTH_CLIENT_ID and EGA_GITHUB_OAUTH_CLIENT_SECRET."
        )
    parsed = urllib.parse.urlsplit(callback)
    if parsed.scheme != "http" or parsed.hostname != CALLBACK_HOST or parsed.path != CALLBACK_PATH:
        raise GitHubOAuthError(
            "OAuth callback must be the loopback URL "
            f"http://{CALLBACK_HOST}:{CALLBACK_PORT}{CALLBACK_PATH}."
        )
    if parsed.port != CALLBACK_PORT:
        raise GitHubOAuthError(f"OAuth callback port must be {CALLBACK_PORT}.")
    return client_id, client_secret, callback


def _request(url: str, *, method: str = "GET", data: bytes | None = None,
             token: str | None = None) -> dict[str, Any]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "Engineering-Guru-Agents"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = response.read(1_000_001)
    except (urllib.error.URLError, TimeoutError) as exc:
        raise GitHubOAuthError("GitHub OAuth request failed.") from exc
    if len(payload) > 1_000_000:
        raise GitHubOAuthError("GitHub returned an oversized OAuth response.")
    try:
        result = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GitHubOAuthError("GitHub returned an invalid JSON response.") from exc
    if not isinstance(result, dict):
        raise GitHubOAuthError("GitHub returned an unexpected response.")
    return result


def _keyring():
    try:
        import keyring
    except ImportError as exc:
        raise GitHubOAuthError(
            "Secure credential storage is unavailable. Install the project with its keyring dependency."
        ) from exc
    backend = keyring.get_keyring()
    if getattr(backend, "priority", 0) <= 0:
        raise GitHubOAuthError("No secure operating-system credential store is available.")
    return keyring


def _store_token(client_id: str, token: str) -> None:
    _keyring().set_password(KEYRING_SERVICE, client_id, token)


def _load_token(client_id: str) -> str | None:
    return _keyring().get_password(KEYRING_SERVICE, client_id)


def login() -> dict[str, str]:
    """Run the GitHub OAuth authorization-code flow on a loopback callback."""
    client_id, client_secret, callback = _config()
    state = secrets.token_urlsafe(32)
    result: dict[str, str] = {}
    completed = threading.Event()

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlsplit(self.path)
            query = urllib.parse.parse_qs(parsed.query)
            if parsed.path != CALLBACK_PATH or query.get("state", [""])[0] != state:
                self.send_error(400, "Invalid OAuth callback or state.")
                return
            if query.get("error"):
                result["error"] = query["error"][0]
            else:
                result["code"] = query.get("code", [""])[0]
            body = b"GitHub authorization received. You can return to the terminal."
            self.send_response(200 if "code" in result else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            completed.set()

        def log_message(self, _format, *_args):
            return

    try:
        server = HTTPServer((CALLBACK_HOST, CALLBACK_PORT), CallbackHandler)
    except OSError as exc:
        raise GitHubOAuthError(f"Cannot bind OAuth callback on {CALLBACK_HOST}:{CALLBACK_PORT}.") from exc
    server.timeout = 1
    authorize = "https://github.com/login/oauth/authorize?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": callback, "scope": "read:user",
        "state": state, "allow_signup": "false",
    })
    try:
        webbrowser.open(authorize)
        for _ in range(300):
            server.handle_request()
            if completed.is_set():
                break
        if not completed.is_set():
            raise GitHubOAuthError("GitHub OAuth login timed out.")
    finally:
        server.server_close()
    if "error" in result:
        raise GitHubOAuthError(f"GitHub authorization was denied: {result['error']}.")
    code = result.get("code", "")
    if not code:
        raise GitHubOAuthError("GitHub did not return an authorization code.")
    token_payload = _request(
        "https://github.com/login/oauth/access_token", method="POST",
        data=json.dumps({
            "client_id": client_id, "client_secret": client_secret,
            "code": code, "redirect_uri": callback, "state": state,
        }).encode(),
    )
    token = token_payload.get("access_token")
    if not isinstance(token, str) or not token:
        raise GitHubOAuthError("GitHub did not issue an access token.")
    identity = _request("https://api.github.com/user", token=token)
    login_name = identity.get("login")
    user_id = identity.get("id")
    if not isinstance(login_name, str) or not isinstance(user_id, int):
        raise GitHubOAuthError("GitHub returned an invalid authenticated user identity.")
    _store_token(client_id, token)
    return {"login": login_name, "github_user_id": str(user_id)}


def current_identity() -> dict[str, str]:
    """Verify the stored OAuth token against GitHub on every privileged operation."""
    client_id, _secret, _callback = _config()
    token = _load_token(client_id)
    if not token:
        raise GitHubOAuthError("No GitHub session. Run 'ega auth login' first.")
    identity = _request("https://api.github.com/user", token=token)
    login_name = identity.get("login")
    user_id = identity.get("id")
    if not isinstance(login_name, str) or not isinstance(user_id, int):
        raise GitHubOAuthError("GitHub did not return a valid authenticated identity.")
    allowed = {
        item.strip().casefold()
        for item in os.environ.get("EGA_GITHUB_ALLOWED_OPERATORS", "").split(",")
        if item.strip()
    }
    if not allowed:
        raise GitHubOAuthError("EGA_GITHUB_ALLOWED_OPERATORS must list permitted GitHub logins.")
    if login_name.casefold() not in allowed:
        raise GitHubOAuthError(f"GitHub account '{login_name}' is not an authorized operator.")
    return {"login": login_name, "github_user_id": str(user_id)}


def logout() -> None:
    client_id, _secret, _callback = _config()
    _keyring().delete_password(KEYRING_SERVICE, client_id)
