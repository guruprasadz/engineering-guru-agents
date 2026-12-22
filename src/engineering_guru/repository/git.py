"""Read-only Git snapshot acquisition without checking out repository files."""

import base64
import os
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from engineering_guru.repository.analyzer import is_sensitive_path, build_profile
from engineering_guru.repository.models import RepositoryProfile


class RepositoryInspectionError(RuntimeError):
    """Raised when a repository cannot be safely inspected."""


class GitRepositoryReader:
    ALLOWED_HOSTS = {"github.com", "gitlab.com", "bitbucket.org"}

    def __init__(
        self,
        timeout_seconds: int = 90,
        max_files: int = 5000,
        max_manifest_bytes: int = 256_000,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_files = max_files
        self.max_manifest_bytes = max_manifest_bytes

    @classmethod
    def _validate_url(cls, repository_url: str) -> str:
        if any(character in repository_url for character in ("\n", "\r", "\0")):
            raise RepositoryInspectionError("Repository URL contains invalid control characters.")
        clean_url = repository_url.strip()
        try:
            parsed = urlsplit(clean_url)
            port = parsed.port
        except ValueError as exc:
            raise RepositoryInspectionError("Repository URL is malformed.") from exc
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.hostname.lower() not in cls.ALLOWED_HOSTS
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or port not in (None, 443)
        ):
            raise RepositoryInspectionError(
                "Only public HTTPS repositories on GitHub, GitLab, or Bitbucket "
                "without embedded credentials are supported."
            )
        return clean_url

    def _run_git(self, args: list[str], cwd: Path | None, env: dict[str, str]) -> bytes:
        try:
            result = subprocess.run(
                ["git", *args],
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=self.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RepositoryInspectionError("Git operation exceeded the inspection time limit.") from exc
        except OSError as exc:
            raise RepositoryInspectionError("Git is unavailable or could not be started.") from exc
        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", errors="replace")[-2000:]
            raise RepositoryInspectionError(f"Git operation failed: {detail.strip()}")
        return result.stdout

    @staticmethod
    def _authenticated_environment(root: Path, repository_url: str, access_token: str | None) -> dict[str, str]:
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(root),
            "XDG_CONFIG_HOME": str(root / "config"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ALLOW_PROTOCOL": "https",
            "GIT_LFS_SKIP_SMUDGE": "1",
            "GIT_OPTIONAL_LOCKS": "0",
            "LANG": "C.UTF-8",
        }
        host = urlsplit(repository_url).hostname
        if access_token:
            if host != "github.com":
                raise RepositoryInspectionError(
                    "A GitHub read token can only be used with github.com repositories."
                )
            if any(ord(character) < 32 or ord(character) == 127 for character in access_token):
                raise RepositoryInspectionError("Repository access token contains invalid characters.")
            credentials = base64.b64encode(
                f"x-access-token:{access_token}".encode("utf-8")
            ).decode("ascii")
            env.update({
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
                "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {credentials}",
            })
        return env

    def inspect(
        self, repository_url: str, *, access_token: str | None = None
    ) -> RepositoryProfile:
        safe_url = self._validate_url(repository_url)
        warnings: list[str] = []
        with tempfile.TemporaryDirectory(prefix="ega-repository-") as temporary:
            root = Path(temporary)
            checkout = root / "repository"
            env = self._authenticated_environment(root, safe_url, access_token)
            self._run_git([
                "-c", "credential.helper=", "-c", "core.hooksPath=/dev/null",
                "-c", "protocol.file.allow=never", "clone", "--no-checkout",
                "--depth", "1", "--single-branch", "--no-tags", "--",
                safe_url, str(checkout),
            ], None, env)
            commit_sha = self._run_git(
                ["rev-parse", "--verify", "HEAD^{commit}"], checkout, env
            ).decode("ascii").strip()
            if not re.fullmatch(r"[0-9a-f]{40}", commit_sha):
                raise RepositoryInspectionError("Git returned an invalid commit identifier.")

            raw_tree = self._run_git(
                ["ls-tree", "-r", "-l", "-z", "--full-tree", commit_sha], checkout, env
            )
            entries: list[tuple[str, int, str, str]] = []
            contents: dict[str, bytes] = {}
            records = [record for record in raw_tree.split(b"\0") if record]
            if len(records) > self.max_files:
                warnings.append(
                    f"Repository tree contains more than {self.max_files} entries; "
                    "the profile is truncated."
                )
                records = records[:self.max_files]

            for record in records:
                try:
                    metadata, raw_path = record.split(b"\t", 1)
                    mode, kind, object_sha, raw_size = metadata.decode("ascii").split(" ", 3)
                    path = raw_path.decode("utf-8", errors="replace")
                    size = int(raw_size)
                except (ValueError, UnicodeDecodeError):
                    warnings.append("Some Git tree entries could not be parsed.")
                    continue
                if kind != "blob" or mode == "120000" or is_sensitive_path(path):
                    continue
                entries.append((path, size, mode, kind))
                if size > self.max_manifest_bytes or size < 0:
                    continue
                name = Path(path).name.lower()
                if name not in {
                    "pyproject.toml", "package.json", "pom.xml", "build.gradle",
                    "build.gradle.kts", "go.mod", "cargo.toml", "gemfile",
                    "composer.json",
                }:
                    continue
                blob = self._run_git(["cat-file", "blob", object_sha], checkout, env)
                if len(blob) <= self.max_manifest_bytes:
                    contents[path] = blob
                else:
                    warnings.append(f"Manifest {path} exceeded the analysis size limit.")

            return build_profile(safe_url, commit_sha, entries, contents, warnings)
