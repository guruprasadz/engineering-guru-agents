"""Runtime readiness diagnostics tests."""

import subprocess

from engineering_guru.health import run_diagnostics
from engineering_guru.persistence.database import create_database_engine


def test_diagnostics_check_database_and_artifact_round_trip(tmp_path, monkeypatch):
    engine = create_database_engine("sqlite://")
    monkeypatch.setattr("engineering_guru.health.shutil.which", lambda _: None)
    try:
        report = run_diagnostics(engine, artifact_root=tmp_path / "artifacts")
        assert report.status == "healthy"
        assert {item.name: item.status for item in report.components} == {
            "database": "healthy", "artifact_store": "healthy",
            "docker_daemon": "not_configured",
        }
    finally:
        engine.dispose()


def test_required_docker_is_unhealthy_when_cli_missing(monkeypatch):
    engine = create_database_engine("sqlite://")
    monkeypatch.setattr("engineering_guru.health.shutil.which", lambda _: None)
    try:
        report = run_diagnostics(engine, require_docker=True)
        assert report.status == "unhealthy"
        assert next(c for c in report.components if c.name == "docker_daemon").status == "unhealthy"
    finally:
        engine.dispose()


def test_docker_cli_without_daemon_is_unhealthy(monkeypatch):
    engine = create_database_engine("sqlite://")
    monkeypatch.setattr("engineering_guru.health.shutil.which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr("engineering_guru.health.subprocess.run", lambda *a, **k:
        subprocess.CompletedProcess(a[0], 1, "", "daemon unavailable"))
    try:
        report = run_diagnostics(engine, require_docker=True)
        assert report.status == "unhealthy"
    finally:
        engine.dispose()


def test_docker_readiness_checks_configured_execution_image(monkeypatch):
    engine = create_database_engine("sqlite://")
    monkeypatch.setattr("engineering_guru.health.shutil.which", lambda _: "/usr/bin/docker")
    calls = []

    def runner(argv, **kwargs):
        calls.append(argv)
        output = "27.0.1\n" if argv[1] == "info" else "sha256:" + "a" * 64 + "\n"
        return subprocess.CompletedProcess(argv, 0, output, "")

    monkeypatch.setattr("engineering_guru.health.subprocess.run", runner)
    image = "registry.example/ega@sha256:" + "b" * 64
    try:
        report = run_diagnostics(engine, require_docker=True, execution_image=image)
        assert report.status == "healthy"
        assert [call[1] for call in calls] == ["info", "image"]
        assert next(c for c in report.components if c.name == "execution_image").status == "healthy"
    finally:
        engine.dispose()


def test_docker_probe_timeout_is_unhealthy(monkeypatch):
    engine = create_database_engine("sqlite://")
    monkeypatch.setattr("engineering_guru.health.shutil.which", lambda _: "/usr/bin/docker")

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr("engineering_guru.health.subprocess.run", timeout)
    try:
        assert run_diagnostics(engine, require_docker=True).status == "unhealthy"
    finally:
        engine.dispose()
