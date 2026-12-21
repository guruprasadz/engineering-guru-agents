"""Deterministic repository profiling based on tracked file metadata and manifests."""

import json
import tomllib
from pathlib import PurePosixPath
from typing import Any

from engineering_guru.repository.models import RecommendedCommand, RepositoryProfile

EXTENSIONS = {
    ".py": "Python", ".pyi": "Python", ".java": "Java", ".kt": "Kotlin",
    ".kts": "Kotlin", ".js": "JavaScript", ".jsx": "JavaScript",
    ".mjs": "JavaScript", ".cjs": "JavaScript", ".ts": "TypeScript",
    ".tsx": "TypeScript", ".go": "Go", ".rs": "Rust", ".rb": "Ruby",
    ".php": "PHP", ".cs": "C#", ".cpp": "C++", ".cc": "C++",
    ".c": "C", ".h": "C/C++", ".hpp": "C++", ".swift": "Swift",
    ".scala": "Scala", ".sh": "Shell", ".sql": "SQL",
}

SKIP_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "__pycache__", "node_modules",
    "vendor", "dist", "build", "target", ".next", ".nuxt", ".terraform",
    ".idea", ".vscode", "coverage", ".pytest_cache", ".mypy_cache",
    "secrets", "credentials", "private",
}
SECRET_NAMES = {
    ".env", ".npmrc", ".pypirc", ".netrc", "netrc", "id_rsa", "id_ed25519",
    "credentials", "secrets", "service-account.json", "service_account.json",
}
SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore"}


def is_sensitive_path(path: str) -> bool:
    parts = [part.lower() for part in PurePosixPath(path).parts]
    name = parts[-1] if parts else ""
    if any(part in SKIP_DIRS for part in parts):
        return True
    if name in SECRET_NAMES or name.startswith(".env."):
        return True
    if PurePosixPath(name).suffix.lower() in SECRET_SUFFIXES:
        return True
    if "secret" in name or "credential" in name:
        return True
    return False


def _manifest_data(contents: dict[str, bytes]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if "pyproject.toml" in contents:
        try:
            result["pyproject"] = tomllib.loads(contents["pyproject.toml"].decode("utf-8"))
        except (UnicodeDecodeError, tomllib.TOMLDecodeError):
            result["pyproject"] = {}
    if "package.json" in contents:
        try:
            result["package"] = json.loads(contents["package.json"].decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            result["package"] = {}
    return result


def build_profile(
    repository_url: str,
    commit_sha: str,
    entries: list[tuple[str, int, str, str]],
    contents: dict[str, bytes],
    warnings: list[str] | None = None,
) -> RepositoryProfile:
    eligible = [
        (path, size, mode, kind)
        for path, size, mode, kind in entries
        if kind == "blob" and mode != "120000" and not is_sensitive_path(path)
    ]
    languages = sorted({
        language
        for path, _, _, _ in eligible
        if (language := EXTENSIONS.get(PurePosixPath(path).suffix.lower()))
    })
    root_files = sorted(
        path for path, _, _, _ in eligible
        if len(PurePosixPath(path).parts) == 1
    )
    file_paths = sorted(path for path, _, _, _ in eligible)[:300]
    manifests = _manifest_data(contents)
    frameworks: set[str] = set()
    managers: set[str] = set()
    commands: list[RecommendedCommand] = []

    pyproject = manifests.get("pyproject", {})
    dependencies: set[str] = set()
    project = pyproject.get("project", {}) if isinstance(pyproject, dict) else {}
    if not isinstance(project, dict):
        project = {}
    for item in project.get("dependencies", []) or []:
        dependencies.add(str(item).lower().split("[")[0].split(">")[0].split("=")[0])
    optional = project.get("optional-dependencies", {})
    if isinstance(optional, dict):
        for group in optional.values():
            for item in group or []:
                dependencies.add(str(item).lower().split("[")[0].split(">")[0].split("=")[0])
    tool_config = pyproject.get("tool", {}) if isinstance(pyproject, dict) else {}
    poetry = tool_config.get("poetry", {}) if isinstance(tool_config, dict) else {}
    if isinstance(poetry, dict):
        dependencies.update(str(key).lower() for key in poetry.get("dependencies", {}))
    if "pyproject.toml" in contents or "requirements.txt" in root_files:
        managers.add("pip")
        if "poetry.lock" in root_files:
            managers.add("Poetry")
        if "uv.lock" in root_files:
            managers.add("uv")
    for package_name, framework in {
        "fastapi": "FastAPI", "django": "Django", "flask": "Flask",
        "torch": "PyTorch", "tensorflow": "TensorFlow",
    }.items():
        if package_name in dependencies:
            frameworks.add(framework)
    if "pyproject.toml" in contents:
        commands.append(RecommendedCommand(
            kind="install", command="python -m pip install -e .",
            rationale="A pyproject.toml is present; inspect optional development extras separately.",
        ))
        if any(path.startswith("tests/") for path, *_ in eligible):
            commands.append(RecommendedCommand(
                kind="test", command="python -m pytest",
                rationale="A tests directory is present.",
            ))

    package = manifests.get("package", {})
    if not isinstance(package, dict):
        package = {}
    if "package.json" in contents:
        if "package-lock.json" in root_files:
            managers.add("npm")
        if "pnpm-lock.yaml" in root_files:
            managers.add("pnpm")
        if "yarn.lock" in root_files:
            managers.add("Yarn")
        dependencies_node = package.get("dependencies", {})
        dev_dependencies = package.get("devDependencies", {})
        if not isinstance(dependencies_node, dict):
            dependencies_node = {}
        if not isinstance(dev_dependencies, dict):
            dev_dependencies = {}
        for name in ("react", "next", "vue", "express", "@nestjs/core"):
            if name in dependencies_node or name in dev_dependencies:
                frameworks.add({
                    "react": "React", "next": "Next.js", "vue": "Vue",
                    "express": "Express", "@nestjs/core": "NestJS",
                }[name])
        scripts = package.get("scripts", {})
        if not isinstance(scripts, dict):
            scripts = {}
        if "test" in scripts:
            commands.append(RecommendedCommand(
                kind="test", command="npm test",
                rationale="package.json defines a test script; inspect it before execution.",
            ))
        if "build" in scripts:
            commands.append(RecommendedCommand(
                kind="build", command="npm run build",
                rationale="package.json defines a build script; inspect it before execution.",
            ))

    if "pom.xml" in contents:
        managers.add("Maven")
        pom = contents["pom.xml"].decode("utf-8", errors="replace").lower()
        if "spring-boot" in pom:
            frameworks.add("Spring Boot")
        commands.append(RecommendedCommand(
            kind="test", command="./mvnw test" if "mvnw" in root_files else "mvn test",
            rationale="A Maven project descriptor is present; inspect plugins and wrapper first.",
        ))
    if "build.gradle" in root_files or "build.gradle.kts" in root_files:
        managers.add("Gradle")
        commands.append(RecommendedCommand(
            kind="test",
            command="./gradlew test" if "gradlew" in root_files else "gradle test",
            rationale="A Gradle build descriptor is present; inspect tasks and wrapper first.",
        ))
    if "go.mod" in root_files:
        managers.add("Go modules")
        commands.append(RecommendedCommand(
            kind="test", command="go test ./...",
            rationale="A Go module is present; review module and workspace configuration first.",
        ))
    if "Cargo.toml" in root_files:
        managers.add("Cargo")
        commands.append(RecommendedCommand(
            kind="test", command="cargo test",
            rationale="A Cargo manifest is present; review build scripts before execution.",
        ))
    if "Gemfile" in root_files:
        managers.add("Bundler")
    if "composer.json" in root_files:
        managers.add("Composer")

    return RepositoryProfile(
        repository_url=repository_url,
        commit_sha=commit_sha,
        languages=languages,
        frameworks=sorted(frameworks),
        package_managers=sorted(managers),
        root_files=root_files,
        file_paths=file_paths,
        inspected_file_count=len(eligible),
        analyzed_file_count=len(contents),
        recommended_commands=commands,
        warnings=warnings or [],
    )
