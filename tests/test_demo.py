"""
Tests de los datos de demostracion: el proyecto arranca con datos reales
ya extraidos, sin clave de IA ni descarga.
"""
import json

import pytest

import radar.processing.database as db
from radar import demo
from radar.scoring.profiles import load_profiles, parse_profile
from radar.scoring.radar import build_radar, current_day

TODAY = "2026-11-30"
PROFILE = parse_profile("p", {"name": "P", "technologies": ["solar_pv"], "scopes": ["build"],
                              "countries": {"home": ["Spain"]}})


def tender(tender_id, deadline="2026-12-31"):
    return {"id": tender_id, "title": f"Planta {tender_id}", "country": "Spain",
            "form_type": "competition", "deadline": deadline, "cpv_codes": ["09330000"],
            "link": f"https://ted.europa.eu/{tender_id}", "description": "texto largo " * 50,
            "budget": 1000.0, "currency": "EUR", "budget_eur": 1000.0}


def extraction(tender_id):
    return {"tender_id": tender_id, "prompt_version": "v1", "model": "m", "technology": "solar_pv",
            "scope": "build", "capacity_kw": None, "title_es": "t", "title_en": "", "title_ca": "",
            "summary_es": "s", "summary_en": "", "summary_ca": "", "extracted_at": "x"}


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_database()


def test_snapshot_keeps_only_open_tenders_with_extraction():
    db.insert_tenders([tender("A"), tender("B"), tender("C", deadline="2026-11-01")])
    db.save_extractions([extraction("A"), extraction("C")])
    snapshot = demo.build_snapshot(TODAY)
    assert snapshot["demo_date"] == TODAY
    assert [t["id"] for t in snapshot["tenders"]] == ["A"]
    assert [e["tender_id"] for e in snapshot["extractions"]] == ["A"]


def test_snapshot_keeps_one_extraction_per_tender_even_of_an_older_prompt():
    # El estado de la demo viaja en esta foto: una extraccion antigua no se puede perder
    from radar.ai_layer.extractor import PROMPT_VERSION
    db.insert_tenders([tender("OLD"), tender("BOTH")])
    old, new = {**extraction("BOTH"), "prompt_version": "v0"}, {**extraction("BOTH"), "prompt_version": PROMPT_VERSION}
    db.save_extractions([{**extraction("OLD"), "prompt_version": "v0"}, old, new])
    saved = demo.build_snapshot(TODAY)["extractions"]
    assert [(e["tender_id"], e["prompt_version"]) for e in saved] == [("BOTH", PROMPT_VERSION), ("OLD", "v0")]


def test_snapshot_has_no_description_and_keeps_cpv_codes_as_a_list():
    db.insert_tenders([tender("A")])
    db.save_extractions([extraction("A")])
    saved = demo.build_snapshot(TODAY)["tenders"][0]
    assert "description" not in saved
    assert saved["cpv_codes"] == ["09330000"] and saved["link"] == "https://ted.europa.eu/A"


def test_load_demo_fills_an_empty_database_and_sets_the_demo_date(tmp_path, monkeypatch):
    db.insert_tenders([tender("A")])
    db.save_extractions([extraction("A")])
    path = tmp_path / "demo.json"
    path.write_text(json.dumps(demo.build_snapshot(TODAY)), encoding="utf-8")

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "vacia.db")
    assert demo.load_demo(path) is True
    assert db.count_tenders() == 1 and db.get_meta("demo_date") == TODAY
    row = build_radar(PROFILE)[0]
    assert (row["id"], row["label"], row["link"]) == ("A", "fit", "https://ted.europa.eu/A")


def test_load_demo_does_not_touch_a_database_with_tenders(tmp_path):
    db.insert_tenders([tender("MIA")])
    path = tmp_path / "demo.json"
    path.write_text(json.dumps({"demo_date": TODAY, "tenders": [tender("A")], "extractions": []}),
                    encoding="utf-8")
    assert demo.load_demo(path) is False
    assert db.count_tenders() == 1 and db.get_meta("demo_date") is None


def test_radar_uses_the_demo_date_as_today():
    db.insert_tenders([tender("A", deadline="2020-06-01")])
    db.save_extractions([extraction("A")])
    assert build_radar(PROFILE) == []

    db.set_meta("demo_date", "2020-01-01")
    assert current_day() == "2020-01-01"
    assert [r["id"] for r in build_radar(PROFILE)] == ["A"]

    db.delete_meta("demo_date")
    assert build_radar(PROFILE) == []


def test_bundled_demo_file_loads_and_gives_a_radar_for_every_profile():
    assert demo.load_demo() is True
    assert db.count_tenders() > 0
    for profile in load_profiles().values():
        assert len(build_radar(profile)) > 0


# --- Estado de la demo en linea: licitaciones de PLACSP pendientes y fechas de descarga ---

def placsp(tender_id, **extra):
    return {**tender(tender_id), "source": "PLACSP", "link": f"https://contrataciondelestado.es/{tender_id}",
            "description": "Lotes: Lote 1; Lote 2", **extra}


def test_plain_snapshot_has_no_pending_tenders_and_no_download_dates():
    """El archivo de demostracion del paquete solo lleva licitaciones ya extraidas."""
    db.insert_tenders([tender("A"), placsp("PLACSP-1")])
    db.save_extractions([extraction("A")])
    db.set_meta("placsp_since3:perfiles", "2026-11-30T20:00:00+01:00")
    snapshot = demo.build_snapshot(TODAY)
    assert [t["id"] for t in snapshot["tenders"]] == ["A"]
    assert "meta" not in snapshot


def test_state_snapshot_keeps_pending_placsp_tenders_with_their_description():
    """PLACSP se descarga por fechas: lo que no viaje en la foto no vuelve a bajarse."""
    db.insert_tenders([tender("A"), tender("TED-PENDING"), placsp("PLACSP-1"),
                       placsp("PLACSP-OLD", deadline="2026-11-01")])
    db.save_extractions([extraction("A")])
    snapshot = demo.build_snapshot(TODAY, with_pending=True)
    by_id = {t["id"]: t for t in snapshot["tenders"]}
    # La pendiente de TED no viaja: TED se descarga entero cada dia
    assert set(by_id) == {"A", "PLACSP-1"}
    assert by_id["PLACSP-1"]["description"] == "Lotes: Lote 1; Lote 2"
    assert "description" not in by_id["A"]


def test_state_snapshot_carries_the_download_dates_and_load_restores_them(tmp_path, monkeypatch):
    db.insert_tenders([placsp("PLACSP-1")])
    db.set_meta("placsp_since3:perfiles", "2026-11-30T20:00:00+01:00")
    snapshot = demo.build_snapshot(TODAY, with_pending=True)
    assert snapshot["meta"] == {"placsp_since3:perfiles": "2026-11-30T20:00:00+01:00"}

    path = tmp_path / "estado.json"
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "vacia.db")
    assert demo.load_demo(path) is True
    assert db.get_meta("placsp_since3:perfiles") == "2026-11-30T20:00:00+01:00"
    restored = db.tenders_without_extraction("v1")
    assert [(t["id"], t["source"], t["description"]) for t in restored] == [
        ("PLACSP-1", "PLACSP", "Lotes: Lote 1; Lote 2")]


def test_load_ignores_meta_keys_that_are_not_download_dates(tmp_path, monkeypatch):
    """El archivo de estado sale de una rama publica: solo se aceptan las claves esperadas."""
    path = tmp_path / "estado.json"
    path.write_text(json.dumps({"demo_date": TODAY, "tenders": [tender("A")], "extractions": [],
                                "meta": {"placsp_since3:perfiles": "2026-11-30T20:00:00+01:00",
                                         "otra_clave": "x"}}), encoding="utf-8")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "vacia.db")
    demo.load_demo(path)
    assert db.get_meta("otra_clave") is None
    assert db.get_meta("placsp_since3:perfiles") == "2026-11-30T20:00:00+01:00"


# --- Condiciones del pliego y lecturas de la IA ---

TERMS = {"award": [{"kind": "price", "text": "Precio", "weight": 60.0}],
         "documents": [{"kind": "pcap", "name": "PCAP.pdf", "url": "https://contrataciondelestado.es/doc"}]}


def reading(tender_id, read_at="2026-11-30T08:00:00+00:00", version="p1", **extra):
    return {"tender_id": tender_id, "prompt_version": version, "model": "m", "status": "ok",
            "doc_name": "PCAP.pdf", "doc_url": "https://contrataciondelestado.es/doc", "pages": 40,
            "facts": {"site_visit": {"status": "optional", "quote": "La visita es voluntaria.", "page": 7}},
            "read_at": read_at, **extra}


def test_snapshot_carries_the_terms_and_the_reading_and_load_restores_them(tmp_path, monkeypatch):
    """La demo en linea reconstruye su base cada dia desde esta foto: lo que no viaje, se pierde."""
    db.insert_tenders([placsp("PLACSP-1", terms=TERMS), tender("A")])
    db.save_extractions([extraction("PLACSP-1"), extraction("A")])
    db.save_pliego_readings([reading("PLACSP-1")])
    snapshot = demo.build_snapshot(TODAY)
    by_id = {t["id"]: t for t in snapshot["tenders"]}
    assert by_id["PLACSP-1"]["terms"] == TERMS and "terms" not in by_id["A"]
    assert [r["tender_id"] for r in snapshot["pliegos"]] == ["PLACSP-1"]

    path = tmp_path / "estado.json"
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "vacia.db")
    assert demo.load_demo(path) is True
    row = {r["id"]: r for r in build_radar(PROFILE)}["PLACSP-1"]
    assert row["terms"] == TERMS
    assert row["pliego"]["status"] == "ok" and row["pliego"]["pages"] == 40
    assert row["pliego"]["facts"]["site_visit"]["quote"] == "La visita es voluntaria."
    # La licitacion no vuelve a ser candidata: su lectura ha viajado con su version de prompt
    assert db.tenders_with_pliego_reading("p1") == {"PLACSP-1"}


def test_an_old_reading_with_the_yearly_average_is_corrected_when_it_is_published():
    """Las lecturas guardadas antes de la correccion llevan la cuenta mal hecha. No hace falta leerlas otra vez."""
    quote = "Volumen anual de negocios de una vez y media el valor anual medio del contrato"
    db.insert_tenders([placsp("PLACSP-1", terms=TERMS)])
    db.save_extractions([extraction("PLACSP-1")])
    db.save_pliego_readings([reading("PLACSP-1", version="p2", facts={
        "annual_turnover": {"eur": None, "times": 1.5, "computed_eur": 291275.37, "quote": quote, "page": 7}})])
    fact = {r["id"]: r for r in build_radar(PROFILE, TODAY)}["PLACSP-1"]["pliego"]["facts"]["annual_turnover"]
    assert fact == {"eur": None, "times": 1.5, "base": "annual", "quote": quote, "page": 7}


def test_an_old_reading_with_an_impossible_classification_is_corrected_when_it_is_published():
    """Visto en la demo (PLACSP-20867183): obra de 159.007 euros con la clasificacion como obligatoria."""
    db.insert_tenders([{**placsp("PLACSP-1", terms=TERMS), "budget": 159006.74, "budget_eur": 159006.74, "contract_nature": "works"}])
    db.save_extractions([extraction("PLACSP-1")])
    db.save_pliego_readings([reading("PLACSP-1", version="p2", facts={
        "classification": {"required": True, "codes": [], "quote": "Clasificación Grupo: I", "page": 7}})])
    assert build_radar(PROFILE, TODAY)[0]["pliego"]["facts"]["classification"]["required"] is False


@pytest.mark.parametrize("url, readable", [
    ("https://contrataciondelestado.es/doc", True),
    ("https://contractaciopublica.cat/portal-api/descarrega-document/1/A", True),
    ("https://contratos-publicos.comunidad.madrid/sites/default/files/PCON/x.pdf", False),
])
def test_the_radar_says_whether_it_can_read_the_pliego_of_each_tender(url, readable):
    db.insert_tenders([placsp("PLACSP-1", terms={"documents": [{"kind": "pcap", "name": "PCAP.pdf", "url": url}]})])
    db.save_extractions([extraction("PLACSP-1")])
    assert build_radar(PROFILE, TODAY)[0]["pliego_readable"] is readable


def test_snapshot_keeps_the_latest_reading_of_each_tender_in_it():
    db.insert_tenders([placsp("PLACSP-1", terms=TERMS), placsp("PLACSP-OLD", deadline="2026-11-01")])
    db.save_extractions([extraction("PLACSP-1"), extraction("PLACSP-OLD")])
    db.save_pliego_readings([
        reading("PLACSP-1", read_at="2026-11-20T08:00:00+00:00", version="p0"),
        reading("PLACSP-1", read_at="2026-11-30T08:00:00+00:00", version="p1"),
        reading("PLACSP-OLD"),
    ])
    saved = demo.build_snapshot(TODAY)["pliegos"]
    assert [(r["tender_id"], r["prompt_version"]) for r in saved] == [("PLACSP-1", "p1")]


def test_load_ignores_readings_that_are_not_of_its_tenders_or_are_broken(tmp_path, monkeypatch):
    path = tmp_path / "estado.json"
    path.write_text(json.dumps({
        "demo_date": TODAY, "tenders": [placsp("PLACSP-1")], "extractions": [],
        "pliegos": [reading("PLACSP-1"), reading("OTRA"), "texto", {"tender_id": "PLACSP-1"},
                    reading("PLACSP-1", version="p9", facts="no es un objeto", status="inventado")],
    }), encoding="utf-8")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "vacia.db")
    demo.load_demo(path)
    assert [(r["tender_id"], r["prompt_version"]) for r in db.pliego_readings()] == [("PLACSP-1", "p1")]


def test_a_file_without_readings_still_loads(tmp_path, monkeypatch):
    path = tmp_path / "estado.json"
    path.write_text(json.dumps({"demo_date": TODAY, "tenders": [tender("A")], "extractions": []}),
                    encoding="utf-8")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "vacia.db")
    assert demo.load_demo(path) is True and db.pliego_readings() == []


def test_a_download_date_from_before_the_terms_is_not_restored(tmp_path, monkeypatch):
    """
    Las filas guardadas antes de leer las condiciones no las tienen, y PLACSP
    solo da lo nuevo desde la ultima fecha. La clave cambio de nombre: con la
    fecha antigua sin usar, la primera ejecucion baja otra vez el mes entero.
    """
    path = tmp_path / "estado.json"
    path.write_text(json.dumps({"demo_date": TODAY, "tenders": [tender("A")], "extractions": [],
                                "meta": {"placsp_since:perfiles": "2026-11-30T20:00:00+01:00"}}),
                    encoding="utf-8")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "vacia.db")
    demo.load_demo(path)
    assert db.get_meta("placsp_since:perfiles") is None
    assert db.meta_with_prefix(demo.WATERMARK_PREFIX) == {}


def test_state_snapshot_keeps_a_pending_ted_tender_that_took_a_pliego():
    """El pliego vino de PLACSP, que no lo vuelve a dar: si la fila no viaja, se pierde."""
    db.insert_tenders([tender("TED-PENDING"), {**tender("TED-PLIEGO"), "terms": TERMS}])
    snapshot = demo.build_snapshot(TODAY, with_pending=True)
    assert [t["id"] for t in snapshot["tenders"]] == ["TED-PLIEGO"]
    assert snapshot["tenders"][0]["terms"] == TERMS
    assert demo.build_snapshot(TODAY)["tenders"] == []


def test_a_download_date_from_before_the_twins_is_not_restored(tmp_path, monkeypatch):
    """
    Hasta el 17/12/2026 el pliego de las licitaciones que tambien estan en TED se
    perdia. Con otra clave, la primera ejecucion baja el mes entero y lo recupera.
    """
    path = tmp_path / "estado.json"
    path.write_text(json.dumps({"demo_date": TODAY, "tenders": [tender("A")], "extractions": [],
                                "meta": {"placsp_since2:perfiles": "2026-11-30T20:00:00+01:00"}}),
                    encoding="utf-8")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "vacia.db")
    demo.load_demo(path)
    assert db.meta_with_prefix(demo.WATERMARK_PREFIX) == {}
