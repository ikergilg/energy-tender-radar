"""
Tests de la orden `radar`: cada suborden llama a su funcion con las opciones dadas.
No ejecutan el pipeline real ni arrancan el servidor.
"""
import pytest

import radar.cli as cli


def fake_run(calls, status):
    def run_pipeline(max_pages, max_ai_items):
        calls.update(pages=max_pages, ai=max_ai_items)
        return {"status": status}
    return run_pipeline


def test_run_passes_options(monkeypatch):
    calls = {}
    monkeypatch.setattr(cli, "run_pipeline", fake_run(calls, "success"))
    assert cli.main(["run", "--pages", "1", "--max-ai", "0"]) == 0
    assert calls == {"pages": 1, "ai": 0}


def test_run_defaults(monkeypatch):
    calls = {}
    monkeypatch.setattr(cli, "run_pipeline", fake_run(calls, "partial"))
    assert cli.main(["run"]) == 0
    assert calls == {"pages": 20, "ai": 100}


def test_failed_run_returns_1(monkeypatch):
    monkeypatch.setattr(cli, "run_pipeline", fake_run({}, "failed"))
    assert cli.main(["run"]) == 1


def test_serve_passes_host_and_port(monkeypatch):
    seen = {}
    monkeypatch.setattr(cli, "init_database", lambda: None)
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, host, port: seen.update(host=host, port=port))
    assert cli.main(["serve", "--port", "9000"]) == 0
    assert seen == {"host": "127.0.0.1", "port": 9000}


def test_export_writes_to_out(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(cli, "export_powerbi", lambda path: seen.append(path) or 3)
    assert cli.main(["export", "--out", str(tmp_path / "x.csv")]) == 0
    assert seen == [tmp_path / "x.csv"]


def test_no_command_exits_with_usage_error():
    with pytest.raises(SystemExit) as error:
        cli.main([])
    assert error.value.code == 2
