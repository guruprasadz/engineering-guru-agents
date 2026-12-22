from types import ModuleType

import pytest

from engineering_guru.cli import _load_worker_handler, _parser


def test_worker_cli_accepts_runtime_configuration():
    args = _parser().parse_args([
        "worker", "--handler", "example.handlers:run",
        "--once", "--max-concurrency", "3", "--lease-ttl", "120",
    ])
    assert args.command == "worker"
    assert args.once
    assert args.max_concurrency == 3
    assert args.lease_ttl == 120


def test_worker_handler_loader_resolves_callable(monkeypatch):
    module = ModuleType("example.handlers")
    handler = lambda task, lease: None
    module.run = handler
    monkeypatch.setattr("engineering_guru.cli.importlib.import_module", lambda name: module)
    assert _load_worker_handler("example.handlers:run") is handler


@pytest.mark.parametrize("specification", ["", "missing", ":run", "example.handlers:"])
def test_worker_handler_loader_rejects_invalid_import_path(specification):
    with pytest.raises(ValueError):
        _load_worker_handler(specification)


def test_worker_cli_defaults_to_builtin_runtime(monkeypatch):
    monkeypatch.delenv("EGA_WORKER_HANDLER", raising=False)
    monkeypatch.delenv("EGA_PIPELINE_SERVICES_FACTORY", raising=False)
    args = _parser().parse_args(["worker", "--once"])
    assert args.handler is None
    assert args.pipeline_services_factory is None
