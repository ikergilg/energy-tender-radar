"""
Tests de la orden `radar`: cada suborden llama a su funcion con las opciones dadas.
No ejecutan el pipeline real ni arrancan el servidor.
"""
import pytest

import radar.cli as cli


def fake_run(calls, status):
    def run_pipeline(max_pages, max_ai_items, placsp_days, max_pliegos):
        calls.update(pages=max_pages, ai=max_ai_items, placsp_days=placsp_days, pliegos=max_pliegos)
        return {"status": status}
    return run_pipeline


def test_run_passes_options(monkeypatch):
    calls = {}
    monkeypatch.setattr(cli, "run_pipeline", fake_run(calls, "success"))
    assert cli.main(["run", "--pages", "1", "--max-ai", "0", "--placsp-days", "0", "--max-pliegos", "2"]) == 0
    assert calls == {"pages": 1, "ai": 0, "placsp_days": 0, "pliegos": 2}


def test_run_defaults(monkeypatch):
    calls = {}
    monkeypatch.setattr(cli, "run_pipeline", fake_run(calls, "partial"))
    assert cli.main(["run"]) == 0
    assert calls == {"pages": 20, "ai": 100, "placsp_days": 30, "pliegos": 5}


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
    seen = []
    monkeypatch.setattr(cli, "build_snapshot",
                        lambda today, with_pending=False: seen.append(with_pending) or
                        {"demo_date": today, "tenders": [], "extractions": []})
    out = tmp_path / "demo.json"
    assert cli.main(["snapshot", "--out", str(out)]) == 0
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["tenders"] == [] and len(saved["demo_date"]) == 10
    # La foto de estado de la demo en linea lleva tambien lo pendiente de PLACSP
    assert cli.main(["snapshot", "--out", str(out), "--with-pending"]) == 0
    assert seen == [False, True]


# --- Evaluacion: label-sheet y evaluate ---

@pytest.fixture
def two_tenders(tmp_path, monkeypatch):
    """Base temporal con una obra fotovoltaica (S) y una compra de gasoleo (D) en Spain."""
    import radar.processing.database as db
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_database()
    db.set_meta("demo_date", "2026-11-30")
    base = {"country": "Spain", "form_type": "competition", "deadline": "2026-12-31",
            "publication_date": "2026-11-20", "authority": "Ayto", "budget": 500000.0,
            "currency": "EUR", "budget_eur": 500000.0, "description": "texto"}
    db.insert_tenders([
        {**base, "id": "S", "title": "obra solar", "contract_nature": "works", "cpv_codes": ["45261215"]},
        {**base, "id": "D", "title": "gasoleo", "contract_nature": "supplies", "cpv_codes": ["09134200"]},
        {**base, "id": "P", "title": "pendiente", "contract_nature": "supplies", "cpv_codes": ["09134200"]},
    ])
    extraction = {"prompt_version": cli.PROMPT_VERSION, "model": "m", "capacity_kw": None, "title_es": "t",
                  "title_en": "", "title_ca": "", "summary_es": "s", "summary_en": "", "summary_ca": "",
                  "extracted_at": "x"}
    db.save_extractions([
        {**extraction, "tender_id": "S", "technology": "solar_pv", "scope": "build"},
        {**extraction, "tender_id": "D", "technology": "fuels", "scope": "commodity"},
    ])
    return tmp_path / "evaluation"


def fill_sheet(directory, rows):
    """Rellena la hoja como lo haria una persona: {id: (tecnologia, alcance, encaja)}."""
    import csv
    path = directory / "etiquetas.csv"
    with open(path, encoding="utf-8-sig", newline="") as handle:
        table = list(csv.DictReader(handle, delimiter=";"))
    for row in table:
        row["tecnologia"], row["alcance"], row["encaja"] = rows.get(row["id"], ("", "", ""))
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(table[0]), delimiter=";")
        writer.writeheader()
        writer.writerows(table)


def test_label_sheet_writes_both_files(two_tenders, capsys):
    assert cli.main(["label-sheet", "--dir", str(two_tenders)]) == 0
    assert (two_tenders / "muestra.json").exists() and (two_tenders / "etiquetas.csv").exists()
    out = capsys.readouterr().out
    assert "2 licitaciones" in out and "1 candidata" in out
    assert "1 sin extraccion" in out


def test_label_sheet_options(two_tenders):
    import json
    assert cli.main(["label-sheet", "--dir", str(two_tenders), "--profile", "comercializadora",
                     "--n", "1", "--seed", "9"]) == 0
    sample = json.loads((two_tenders / "muestra.json").read_text(encoding="utf-8"))
    assert (sample["profile"], sample["seed"], sample["sample_date"]) == ("comercializadora", 9, "2026-11-30")
    assert len(sample["tenders"]) == 1


def test_label_sheet_refuses_to_overwrite(two_tenders, capsys):
    cli.main(["label-sheet", "--dir", str(two_tenders)])
    fill_sheet(two_tenders, {"S": ("solar_pv", "build", "si")})
    before = (two_tenders / "etiquetas.csv").read_bytes()
    with pytest.raises(SystemExit) as error:
        cli.main(["label-sheet", "--dir", str(two_tenders)])
    assert error.value.code == 2
    assert "--force" in capsys.readouterr().err
    assert (two_tenders / "etiquetas.csv").read_bytes() == before
    assert cli.main(["label-sheet", "--dir", str(two_tenders), "--force"]) == 0
    assert (two_tenders / "etiquetas.csv").read_bytes() != before


def test_label_sheet_unknown_profile(two_tenders):
    with pytest.raises(SystemExit) as error:
        cli.main(["label-sheet", "--dir", str(two_tenders), "--profile", "no_existe"])
    assert error.value.code == 2


def test_evaluate_writes_the_report(two_tenders, capsys):
    cli.main(["label-sheet", "--dir", str(two_tenders)])
    fill_sheet(two_tenders, {"S": ("solar_pv", "build", "si"), "D": ("fuels", "commodity", "no")})
    capsys.readouterr()
    assert cli.main(["evaluate", "--dir", str(two_tenders)]) == 0
    report = (two_tenders / "resultados.md").read_text(encoding="utf-8")
    assert "| Tecnología | 100 % (2 de 2) | 100 % (2 de 2) |" in report
    assert "| IA | encaja | 100 % | 100 % | 1 | 0 | 0 |" in report
    assert "Acierto por campo" in capsys.readouterr().out


def test_evaluate_reports_bad_labels(two_tenders, capsys):
    cli.main(["label-sheet", "--dir", str(two_tenders)])
    fill_sheet(two_tenders, {"S": ("fotovoltaica", "build", "si")})
    with pytest.raises(SystemExit) as error:
        cli.main(["evaluate", "--dir", str(two_tenders)])
    assert error.value.code == 2
    assert "fotovoltaica" in capsys.readouterr().err
    assert not (two_tenders / "resultados.md").exists()


def test_evaluate_with_an_empty_sheet(two_tenders, capsys):
    cli.main(["label-sheet", "--dir", str(two_tenders)])
    with pytest.raises(SystemExit) as error:
        cli.main(["evaluate", "--dir", str(two_tenders)])
    assert error.value.code == 2
    assert "sin rellenar" in capsys.readouterr().err


def test_evaluate_without_a_sample(tmp_path, capsys):
    with pytest.raises(SystemExit) as error:
        cli.main(["evaluate", "--dir", str(tmp_path / "nada")])
    assert error.value.code == 2
    assert "label-sheet" in capsys.readouterr().err


# --- Web estatica: site y restore ---

def test_site_command(monkeypatch, tmp_path, capsys):
    seen = []
    monkeypatch.setattr(cli, "export_site", lambda out: seen.append(out) or 3)
    assert cli.main(["site", "--out", str(tmp_path / "web")]) == 0
    assert seen == [tmp_path / "web"]
    assert "3 perfiles" in capsys.readouterr().out


def test_restore_loads_a_snapshot(monkeypatch, tmp_path, capsys):
    seen = []
    monkeypatch.setattr(cli, "load_demo", lambda path: seen.append(path) or True)
    assert cli.main(["restore", "--from", str(tmp_path / "estado.json")]) == 0
    assert seen == [tmp_path / "estado.json"]
    assert "cargado" in capsys.readouterr().out


def test_restore_does_not_touch_a_database_with_data(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cli, "load_demo", lambda path: False)
    assert cli.main(["restore", "--from", str(tmp_path / "estado.json")]) == 0
    assert "no se ha cargado" in capsys.readouterr().out


def test_label_sheet_leaves_out_the_tenders_of_an_earlier_exam(two_tenders, tmp_path, capsys):
    import json
    earlier = tmp_path / "anterior"
    earlier.mkdir()
    (earlier / "muestra.json").write_text(json.dumps({"tenders": [{"id": "D"}]}), encoding="utf-8")
    assert cli.main(["label-sheet", "--dir", str(two_tenders), "--exclude-from", str(earlier)]) == 0
    sample = json.loads((two_tenders / "muestra.json").read_text(encoding="utf-8"))
    assert [tender["id"] for tender in sample["tenders"]] == ["S"]
    assert "1 de un examen anterior" in capsys.readouterr().out


def test_label_sheet_needs_the_earlier_exam_to_exist(two_tenders, tmp_path, capsys):
    with pytest.raises(SystemExit):
        cli.main(["label-sheet", "--dir", str(two_tenders), "--exclude-from", str(tmp_path / "no-existe")])
    assert "no-existe" in capsys.readouterr().err
