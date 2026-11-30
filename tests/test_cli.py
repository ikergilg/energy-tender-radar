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


def test_export_uses_the_first_profile_by_default(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(cli, "export_powerbi", lambda path, profile: seen.append((path, profile.slug)) or 3)
    assert cli.main(["export", "--out", str(tmp_path / "x.csv")]) == 0
    assert seen == [(tmp_path / "x.csv", "comercializadora")]


def test_export_for_a_chosen_profile(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(cli, "export_powerbi", lambda path, profile: seen.append(profile.slug) or 3)
    assert cli.main(["export", "--out", str(tmp_path / "x.csv"), "--profile", "epc_fotovoltaico"]) == 0
    assert seen == ["epc_fotovoltaico"]


def test_export_unknown_profile_exits_with_usage_error(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cli, "export_powerbi", lambda path, profile: pytest.fail("no debe exportar"))
    with pytest.raises(SystemExit) as error:
        cli.main(["export", "--out", str(tmp_path / "x.csv"), "--profile", "no_existe"])
    assert error.value.code == 2
    assert "no_existe" in capsys.readouterr().err


def test_no_command_exits_with_usage_error():
    with pytest.raises(SystemExit) as error:
        cli.main([])
    assert error.value.code == 2


def test_demo_loads_data_and_serves(monkeypatch):
    seen = {}
    monkeypatch.setattr(cli, "load_demo", lambda: seen.update(loaded=True) or True)
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, host, port: seen.update(host=host, port=port))
    assert cli.main(["demo", "--host", "0.0.0.0"]) == 0
    assert seen == {"loaded": True, "host": "0.0.0.0", "port": 8501}


def test_snapshot_writes_the_file(monkeypatch, tmp_path):
    import json
    monkeypatch.setattr(cli, "build_snapshot",
                        lambda today: {"demo_date": today, "tenders": [], "extractions": []})
    out = tmp_path / "demo.json"
    assert cli.main(["snapshot", "--out", str(out)]) == 0
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["tenders"] == [] and len(saved["demo_date"]) == 10
