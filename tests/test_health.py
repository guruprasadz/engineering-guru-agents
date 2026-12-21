"""Runtime readiness diagnostics tests."""

from engineering_guru.health import run_diagnostics
from engineering_guru.persistence.database import create_database_engine


def test_diagnostics_check_database_and_artifact_round_trip(tmp_path, monkeypatch):
    engine = create_database_engine("sqlite://")
    monkeypatch.setattr("engineering_guru.health.shutil.which", lambda _: None)
    try:
        report = run_diagnostics(
            engine, artifact_root=tmp_path / "artifacts", require_docker=False,
        )
        assert report.status == "healthy"
        assert {item.name: item.status for item in report.components} == {
            "database": "healthy",
            "artifact_store": "healthy",
            "docker_cli": "not_configured",
        }
    finally:
        engine.dispose()


def test_required_docker_is_reported_unhealthy_when_missing(monkeypatch):
    engine = create_database_engine("sqlite://")
    monkeypatch.setattr("engineering_guru.health.shutil.which", lambda _: None)
    try:
        report = run_diagnostics(engine, require_docker=True)
        assert report.status == "unhealthy"
        docker = next(item for item in report.components if item.name == "docker_cli")
        assert docker.status == "unhealthy"
    finally:
        engine.dispose()
