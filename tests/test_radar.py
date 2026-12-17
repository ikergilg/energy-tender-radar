import pytest
import radar.processing.database as db
from radar.scoring.profiles import parse_profile
from radar.scoring.radar import build_radar

TODAY = "2026-11-30"
EPC = parse_profile("epc", {
    "name": "EPC", "technologies": ["solar_pv"], "scopes": ["build"], "exclude_scopes": ["commodity"],
    "countries": {"home": ["Spain"], "secondary": ["France"]},
})

def extraction(tender_id, technology="solar_pv", scope="build", version="v1"):
    return {"tender_id": tender_id, "prompt_version": version, "model": "m", "technology": technology,
            "scope": scope, "capacity_kw": 500.0, "title_es": f"es {tender_id}", "title_en": "en",
            "title_ca": "ca", "summary_es": "resumen", "summary_en": "", "summary_ca": "",
            "extracted_at": "x"}

def tender(tender_id, **changes):
    base = {"id": tender_id, "title": f"orig {tender_id}", "country": "Spain", "form_type": "competition",
            "deadline": "2026-12-31", "publication_date": "2026-11-20", "link": f"https://ted/{tender_id}",
            "budget": 1000.0, "currency": "EUR", "budget_eur": 1000.0, "authority": "Ayto",
            "contract_nature": "works", "description": "texto largo"}
    return {**base, **changes}

@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_database()

def ids(rows):
    return [r["id"] for r in rows]

def test_only_open_competitions_are_in_the_radar():
    db.insert_tenders([tender("OPEN"), tender("EXPIRED", deadline="2026-11-29"),
                       tender("AWARDED", form_type="result"), tender("OLD", form_type=None),
                       tender("NODATE", deadline="")])
    assert sorted(ids(build_radar(EPC, TODAY))) == ["NODATE", "OPEN"]

def test_rows_carry_facts_score_and_reasons():
    db.insert_tenders([tender("A")])
    db.save_extractions([extraction("A")])
    row = build_radar(EPC, TODAY)[0]
    assert set(row) == {"id", "title", "title_es", "title_en", "title_ca", "summary_es", "summary_en",
                        "summary_ca", "country", "authority", "publication_date", "deadline", "budget",
                        "currency", "budget_eur", "contract_nature", "link", "technology", "scope",
                        "capacity_kw", "source", "terms", "pliego", "pliego_readable", "score", "label", "reasons"}
    assert row["link"] == "https://ted/A" and row["title_es"] == "es A" and row["capacity_kw"] == 500.0
    assert row["label"] == "fit" and row["reasons"][0] == {"code": "technology_match", "points": 35}

def test_tender_without_extraction_is_pending():
    db.insert_tenders([tender("A")])
    row = build_radar(EPC, TODAY)[0]
    assert (row["score"], row["label"], row["technology"], row["title_es"]) == (None, "pending", None, None)

def test_an_older_extraction_counts_while_the_current_one_is_missing():
    # Cambiar el prompt no vacia el radar: la extraccion antigua vale hasta que llega la nueva
    db.insert_tenders([tender("A")])
    db.save_extractions([extraction("A", version="v0")])
    assert build_radar(EPC, TODAY)[0]["label"] == "fit"

def test_the_current_extraction_replaces_the_older_one():
    from radar.ai_layer.extractor import PROMPT_VERSION
    db.insert_tenders([tender("A")])
    db.save_extractions([extraction("A", version="v0"),
                         extraction("A", technology="wind", version=PROMPT_VERSION)])
    assert build_radar(EPC, TODAY)[0]["technology"] == "wind"

def test_order_is_score_then_deadline_then_pending_last():
    db.insert_tenders([tender("PENDING"), tender("LOW"), tender("HIGH-LATE", deadline="2027-01-31"),
                       tender("HIGH-SOON", deadline="2026-12-15"), tender("OUT", country="Poland")])
    db.save_extractions([extraction("LOW", technology="wind"), extraction("HIGH-LATE"),
                         extraction("HIGH-SOON"), extraction("OUT")])
    assert ids(build_radar(EPC, TODAY)) == ["HIGH-SOON", "HIGH-LATE", "LOW", "OUT", "PENDING"]

def test_the_same_tender_scores_differently_for_another_profile():
    db.insert_tenders([tender("A")])
    db.save_extractions([extraction("A", technology="electricity_supply", scope="commodity")])
    supplier = parse_profile("s", {"name": "S", "technologies": ["electricity_supply"],
                                   "scopes": ["commodity"], "countries": {"home": ["Spain"]}})
    assert build_radar(EPC, TODAY)[0]["label"] == "discarded"
    assert build_radar(supplier, TODAY)[0]["label"] == "fit"


def test_rows_say_which_source_they_come_from():
    db.insert_tenders([tender("123-2026", source="TED-Europa"), tender("PLACSP-1", source="PLACSP"),
                       tender("OLD-ROW")])
    by_id = {row["id"]: row["source"] for row in build_radar(EPC, TODAY)}
    assert by_id == {"123-2026": "TED-Europa", "PLACSP-1": "PLACSP", "OLD-ROW": None}

def test_an_old_row_with_a_country_code_reads_as_the_country():
    # Filas guardadas antes de que el limpiador conociera Noruega o Suiza llevan el codigo.
    # Sin esto la pagina ensena "NOR" y "Norway" como dos paises y el perfil no las reconoce.
    profile = parse_profile("nordico", {
        "name": "Nordico", "technologies": ["solar_pv"], "scopes": ["build"],
        "countries": {"home": ["Norway"], "secondary": []},
    })
    db.insert_tenders([tender("OLD", country="NOR"), tender("NEW", country="Norway"),
                       tender("NONE", country=None)])
    db.save_extractions([extraction("OLD"), extraction("NEW"), extraction("NONE")])
    rows = {row["id"]: row for row in build_radar(profile, TODAY)}
    assert rows["OLD"]["country"] == "Norway" and rows["NEW"]["country"] == "Norway"
    assert rows["OLD"]["label"] == rows["NEW"]["label"] == "fit"
    assert rows["NONE"]["country"] is None


def test_a_ted_row_with_the_pliego_of_its_twin_shows_it():
    terms = {"documents": [{"kind": "pcap", "name": "PCAP.pdf",
                            "url": "https://contrataciondelestado.es/FileSystem/servlet/GetDocumentByIdServlet?x=1"}]}
    db.insert_tenders([tender("123-2026", source="TED-Europa", terms=terms)])
    db.save_extractions([extraction("123-2026")])
    db.save_pliego_readings([{"tender_id": "123-2026", "prompt_version": "p3", "model": "m", "status": "ok",
                              "doc_name": "PCAP.pdf", "doc_url": terms["documents"][0]["url"], "pages": 20,
                              "facts": {"no_solvency": True}, "read_at": "x"}])
    row = build_radar(EPC, TODAY)[0]
    assert row["terms"] == terms and row["pliego_readable"] is True
    assert row["pliego"]["status"] == "ok" and row["pliego"]["facts"]["no_solvency"] is True
