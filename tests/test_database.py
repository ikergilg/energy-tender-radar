"""
Tests del modulo de base de datos: guardado de licitaciones sin perder datos
y migracion de bases creadas por versiones anteriores.
"""
import json
import sqlite3

import pytest

import radar.processing.database as db
from radar.processing.database import init_database, insert_tenders, query_tenders

LEGACY_COLUMNS = (
    "ai_technology", "ai_strategic_score", "ai_strategic_reason", "ai_target_company",
    "ai_market_signal", "ai_analyzed", "ai_strategic_reason_en", "ai_strategic_reason_ca",
    "ai_market_signal_en", "ai_market_signal_ca", "ai_title_es", "ai_title_en", "ai_title_ca",
)


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """Usa una base de datos temporal para cada test."""
    test_db = tmp_path / "test_pipeline.db"
    monkeypatch.setattr(db, "DB_PATH", test_db)
    db.init_database()
    yield test_db


def _tender(tid, **extra):
    tender = {
        "id": tid, "title": f"Tender {tid}", "category": "Electricity",
        "cpv_codes": [], "country": "Spain", "country_code": "ESP",
        "authority": "Ayuntamiento", "publication_date": "2026-11-01",
        "is_energy_relevant": True, "source": "TED", "fetched_at": "", "processed_at": "",
    }
    tender.update(extra)
    return tender


def _columns():
    conn = db.get_connection()
    columns = {r["name"]: r["type"] for r in conn.execute("PRAGMA table_info(tenders)")}
    conn.close()
    return columns


def _raw_row(tender_id):
    conn = db.get_connection()
    row = conn.execute(
        "SELECT *, typeof(budget) AS budget_type FROM tenders WHERE id = ?", (tender_id,)
    ).fetchone()
    conn.close()
    return dict(row)


# --- Tablas y guardado ---

def test_init_creates_tables():
    conn = db.get_connection()
    names = {t["name"] for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    assert {"tenders", "extractions", "pipeline_runs", "meta"} <= names


def test_new_database_has_no_legacy_analysis_columns():
    assert not set(LEGACY_COLUMNS) & set(_columns())


def test_insert_and_query():
    new, updated = insert_tenders([_tender("TEST-001", title="Solar Plant", country="Germany")])
    assert (new, updated) == (1, 0)
    row = query_tenders()[0]
    assert (row["id"], row["title"], row["country"]) == ("TEST-001", "Solar Plant", "Germany")


def test_update_existing():
    insert_tenders([_tender("TEST-002")])
    new, updated = insert_tenders([_tender("TEST-002")])
    assert (new, updated) == (0, 1)
    assert db.count_tenders() == 1


def test_query_tenders_returns_newest_first_and_respects_limit():
    insert_tenders([_tender("A", publication_date="2026-11-01"),
                    _tender("B", publication_date="2026-11-20"),
                    _tender("C", publication_date="2026-11-10")])
    assert [r["id"] for r in query_tenders()] == ["B", "C", "A"]
    assert [r["id"] for r in query_tenders(limit=2)] == ["B", "C"]


def test_reinsert_backfills_empty_fields():
    """Filas antiguas sin plazo/presupuesto se completan al volver a descargarlas."""
    insert_tenders([_tender("B1", deadline="", budget=None, currency="", description="")])
    insert_tenders([_tender("B1", deadline="2026-11-19", budget=500.0, currency="EUR",
                            description="Supply of electricity")])
    row = query_tenders()[0]
    assert row["deadline"] == "2026-11-19"
    assert row["budget"] == 500.0
    assert row["currency"] == "EUR"
    assert row["description"] == "Supply of electricity"


def test_reinsert_with_empty_fields_keeps_existing_values():
    insert_tenders([_tender("B2", deadline="2026-11-19", budget=500.0, currency="EUR")])
    insert_tenders([_tender("B2", deadline="", budget=None, currency="")])
    row = query_tenders()[0]
    assert row["deadline"] == "2026-11-19"
    assert row["budget"] == 500.0
    assert row["currency"] == "EUR"


def test_reinsert_updates_budget_and_currency_together():
    """Importe y moneda son una pareja: no puede quedar el importe nuevo con la moneda vieja."""
    insert_tenders([_tender("B3", budget=500.0, currency="EUR")])
    insert_tenders([_tender("B3", budget=900.0, currency="PLN")])
    row = query_tenders()[0]
    assert (row["budget"], row["currency"]) == (900.0, "PLN")


def test_new_database_has_numeric_budget_and_currency_column():
    columns = _columns()
    assert columns["budget"] == "REAL"
    assert columns["currency"] == "TEXT"


def test_budget_is_stored_as_a_number():
    """Con budget numerico SQL puede sumar, promediar y ordenar sin convertir texto."""
    insert_tenders([_tender("N1", budget=518905.97, currency="EUR")])
    row = _raw_row("N1")
    assert (row["budget_type"], row["budget"], row["currency"]) == ("real", 518905.97, "EUR")


def test_missing_budget_is_stored_as_null():
    insert_tenders([_tender("N2", budget=None, currency="")])
    row = _raw_row("N2")
    assert row["budget"] is None
    assert row["currency"] is None


# --- Tipo de aviso ---

def test_notice_type_is_stored():
    insert_tenders([{"id": "T1", "title": "x", "form_type": "competition",
                     "notice_type": "cn-standard", "contract_nature": "works"}])
    row = query_tenders()[0]
    assert (row["form_type"], row["notice_type"], row["contract_nature"]) == \
        ("competition", "cn-standard", "works")


def test_reinsert_backfills_notice_type():
    insert_tenders([{"id": "T1", "title": "x"}])
    insert_tenders([{"id": "T1", "title": "x", "form_type": "competition"}])
    assert query_tenders()[0]["form_type"] == "competition"


# --- Importe en euros ---

def test_budget_eur_is_stored():
    insert_tenders([{"id": "T1", "title": "x", "budget": 10.0, "currency": "CZK", "budget_eur": 0.41}])
    assert query_tenders()[0]["budget_eur"] == 0.41


def test_backfill_budget_eur_fills_only_missing_rows():
    insert_tenders([
        {"id": "T1", "title": "x", "budget": 24435.0, "currency": "CZK"},
        {"id": "T2", "title": "x", "budget": 10.0, "currency": "MDL"},
        {"id": "T3", "title": "x", "budget": 5.0, "currency": "EUR", "budget_eur": 5.0},
        {"id": "T4", "title": "x"},
    ])
    assert db.backfill_budget_eur({"CZK": 24435.0 / 1000.0, "EUR": 1.0}) == 1
    by_id = {r["id"]: r["budget_eur"] for r in query_tenders()}
    assert by_id == {"T1": 1000.0, "T2": None, "T3": 5.0, "T4": None}


# --- Migracion de una base creada por la primera version ---
# Entonces budget era texto ("12900000 CZK"), no habia currency, y el analisis
# de la IA vivia en columnas ai_* dentro de tenders.

OLD_SCHEMA = """
    CREATE TABLE tenders (
        id TEXT PRIMARY KEY, title TEXT, category TEXT, cpv_codes TEXT, country TEXT,
        country_code TEXT, authority TEXT, publication_date TEXT,
        is_energy_relevant INTEGER, source TEXT, fetched_at TEXT, processed_at TEXT,
        ai_technology TEXT, ai_strategic_score INTEGER, ai_strategic_reason TEXT,
        ai_target_company TEXT, ai_market_signal TEXT, ai_analyzed INTEGER DEFAULT 0,
        inserted_at TEXT, ai_strategic_reason_en TEXT, ai_strategic_reason_ca TEXT,
        ai_market_signal_en TEXT, ai_market_signal_ca TEXT, ai_title_es TEXT,
        ai_title_en TEXT, ai_title_ca TEXT, tender_link TEXT, deadline TEXT,
        budget TEXT, description TEXT
    )
"""


@pytest.fixture
def old_database(tmp_path, monkeypatch):
    """Base de datos creada por la version anterior, con filas reales de ejemplo."""
    old_db = tmp_path / "old_pipeline.db"
    conn = sqlite3.connect(old_db)
    conn.execute(OLD_SCHEMA)
    conn.executemany(
        "INSERT INTO tenders (id, title, ai_strategic_score, ai_analyzed, deadline, "
        "budget, description) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("OLD-1", "Dodavka elektriny", 4, 1, "2026-11-19", "12900000 CZK", "Texto"),
            ("OLD-2", "Solar plant", None, 0, "", "134056.00 EUR", ""),
            ("OLD-3", "Sin presupuesto", None, 0, "", "", ""),
            ("OLD-4", "Presupuesto cero", None, 0, "", "0 CZK", ""),
            ("OLD-5", "Solo numero", None, 0, "", "700000", ""),
        ],
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(db, "DB_PATH", old_db)
    return old_db


def test_old_database_gets_currency_column_and_numeric_budget(old_database):
    init_database()
    columns = _columns()
    assert columns["budget"] == "REAL"
    assert "currency" in columns


def test_old_database_budgets_are_split_into_amount_and_currency(old_database):
    init_database()
    assert [(_raw_row(i)["budget"], _raw_row(i)["currency"], _raw_row(i)["budget_type"])
            for i in ("OLD-1", "OLD-2", "OLD-3", "OLD-4", "OLD-5")] == [
        (12900000.0, "CZK", "real"),
        (134056.0, "EUR", "real"),
        (None, None, "null"),
        (None, None, "null"),
        (700000.0, None, "real"),
    ]


def test_old_database_keeps_the_rest_of_the_data(old_database):
    init_database()
    row = _raw_row("OLD-1")
    assert row["title"] == "Dodavka elektriny"
    assert row["deadline"] == "2026-11-19"
    assert row["description"] == "Texto"


def test_legacy_ai_columns_are_dropped_and_rows_are_kept(old_database):
    init_database()
    assert not set(LEGACY_COLUMNS) & set(_columns())
    assert db.count_tenders() == 5


def test_old_database_gets_notice_type_columns(old_database):
    init_database()
    assert query_tenders()[0]["form_type"] is None


def test_migration_is_safe_to_repeat(old_database):
    init_database()
    init_database()
    assert _raw_row("OLD-1")["budget"] == 12900000.0
    assert _raw_row("OLD-1")["currency"] == "CZK"
    assert db.count_tenders() == 5


def test_migrated_database_accepts_new_tenders(old_database):
    init_database()
    new, updated = insert_tenders([_tender("NEW-1", budget=1000.0, currency="EUR"),
                                   _tender("OLD-2", budget=200000.0, currency="EUR")])
    assert (new, updated) == (1, 1)
    assert _raw_row("NEW-1")["budget"] == 1000.0
    assert _raw_row("OLD-2")["budget"] == 200000.0


def test_extractions_survive_the_migration(old_database):
    init_database()
    db.save_extractions([{"tender_id": "OLD-1", "prompt_version": "v1", "model": "m",
                          "technology": "solar_pv", "scope": "build", "capacity_kw": None,
                          "title_es": "t", "title_en": "", "title_ca": "", "summary_es": "s",
                          "summary_en": "", "summary_ca": "", "extracted_at": "x"}])
    init_database()
    assert len(db.extractions_for("v1")) == 1


# --- Cierre de licitaciones de PLACSP ---

def test_close_tenders_hides_open_placsp_rows_from_the_radar():
    insert_tenders([
        _tender("PLACSP-1", source="PLACSP", form_type="competition"),
        _tender("PLACSP-2", source="PLACSP", form_type="competition"),
    ])
    assert db.close_tenders(["PLACSP-1", "PLACSP-404"]) == 1
    by_id = {row["id"]: row["form_type"] for row in query_tenders()}
    assert by_id == {"PLACSP-1": "closed", "PLACSP-2": "competition"}
    assert [row["id"] for row in db.open_tenders_with_extraction("v1", "2026-11-01")] == ["PLACSP-2"]


def test_close_tenders_never_touches_another_source():
    """Los ids los da el conector de PLACSP: no puede cerrar una fila de TED."""
    insert_tenders([_tender("123-2026", source="TED-Europa", form_type="competition")])
    assert db.close_tenders(["123-2026"]) == 0
    assert query_tenders()[0]["form_type"] == "competition"


def test_close_tenders_handles_long_lists_and_empty_lists():
    insert_tenders([_tender(f"PLACSP-{i}", source="PLACSP", form_type="competition")
                    for i in range(1200)])
    assert db.close_tenders([]) == 0
    assert db.close_tenders([f"PLACSP-{i}" for i in range(1200)]) == 1200


def test_a_closed_tender_that_comes_back_in_time_is_open_again():
    insert_tenders([_tender("PLACSP-1", source="PLACSP", form_type="competition")])
    db.close_tenders(["PLACSP-1"])
    insert_tenders([_tender("PLACSP-1", source="PLACSP", form_type="competition")])
    assert query_tenders()[0]["form_type"] == "competition"


def test_meta_with_prefix_returns_only_those_keys():
    db.set_meta("placsp_since:perfiles", "2026-12-01T10:00:00+01:00")
    db.set_meta("placsp_since:agregadas", "2026-12-01T03:00:00+01:00")
    db.set_meta("demo_date", "2026-11-30")
    assert db.meta_with_prefix("placsp_since:") == {
        "placsp_since:perfiles": "2026-12-01T10:00:00+01:00",
        "placsp_since:agregadas": "2026-12-01T03:00:00+01:00",
    }


# --- Identificador del procedimiento en TED y duplicados ---

def test_procedure_id_is_saved_and_filled_later_without_being_erased():
    insert_tenders([_tender("A"), _tender("B", procedure_id="uuid-b")])
    insert_tenders([_tender("A", procedure_id="uuid-a"), _tender("B", procedure_id="")])
    assert {row["id"]: row["procedure_id"] for row in query_tenders()} == {"A": "uuid-a", "B": "uuid-b"}


def test_old_database_gets_the_procedure_id_column(temp_db):
    conn = sqlite3.connect(temp_db)
    conn.execute("ALTER TABLE tenders DROP COLUMN procedure_id")
    conn.commit()
    conn.close()
    init_database()
    assert "procedure_id" in _columns()


def test_close_tenders_can_mark_duplicates():
    insert_tenders([_tender("PLACSP-1", source="PLACSP", form_type="competition")])
    assert db.close_tenders(["PLACSP-1"], form_type="duplicate") == 1
    assert query_tenders()[0]["form_type"] == "duplicate"


def test_tenders_by_source_returns_only_that_source():
    insert_tenders([_tender("PLACSP-1", source="PLACSP"), _tender("1-2026", source="TED-Europa")])
    assert [row["id"] for row in db.tenders_by_source("PLACSP")] == ["PLACSP-1"]


TWIN_TERMS = {"documents": [{"kind": "pcap", "name": "PCAP.pdf",
                             "url": "https://contrataciondelestado.es/FileSystem/servlet/GetDocumentByIdServlet?x=1"}]}


def test_a_ted_row_takes_the_terms_of_its_placsp_twin():
    insert_tenders([
        _tender("PLACSP-1", source="PLACSP", form_type="duplicate", terms=TWIN_TERMS),
        _tender("PLACSP-2", source="PLACSP", form_type="duplicate"),
        _tender("TED-1", source="TED-Europa"), _tender("TED-2", source="TED-Europa"),
    ])
    # Una gemela sin condiciones no borra nada; un id que no existe no cuenta
    assert db.adopt_twin_terms({"PLACSP-1": "TED-1", "PLACSP-2": "TED-2", "PLACSP-9": "TED-1"}) == 1
    terms = {row["id"]: row["terms"] for row in query_tenders()}
    assert json.loads(terms["TED-1"]) == TWIN_TERMS
    assert terms["TED-2"] is None


def test_terms_only_go_from_a_placsp_row_to_a_ted_row():
    insert_tenders([_tender("PLACSP-1", source="PLACSP", terms=TWIN_TERMS),
                    _tender("PLACSP-2", source="PLACSP")])
    assert db.adopt_twin_terms({"PLACSP-1": "PLACSP-2"}) == 0
    assert {row["id"]: row["terms"] for row in query_tenders()}["PLACSP-2"] is None


def test_a_new_ted_download_keeps_the_terms_of_the_twin():
    insert_tenders([_tender("PLACSP-1", source="PLACSP", terms=TWIN_TERMS), _tender("TED-1", source="TED-Europa")])
    db.adopt_twin_terms({"PLACSP-1": "TED-1"})
    # TED se descarga entero cada dia, sin condiciones: no deben perderse
    insert_tenders([_tender("TED-1", source="TED-Europa", title="Titulo nuevo")])
    assert json.loads({row["id"]: row["terms"] for row in query_tenders()}["TED-1"]) == TWIN_TERMS


def _reading(tender_id, read_at="2026-12-15T10:00:00+00:00"):
    return {"tender_id": tender_id, "prompt_version": "p3", "model": "m", "status": "ok",
            "doc_name": "PCAP.pdf", "doc_url": TWIN_TERMS["documents"][0]["url"], "pages": 20,
            "facts": {"annual_turnover": {"eur": 100000}}, "read_at": read_at}


def test_a_ted_row_takes_the_pliego_reading_of_its_placsp_twin():
    # PLACSP publica antes que TED: el pliego pudo leerse con el id de PLACSP.
    # Al ocultar esa fila, la lectura pasa a la de TED y no se gasta cuota otra vez.
    insert_tenders([_tender("PLACSP-1", source="PLACSP", terms=TWIN_TERMS), _tender("TED-1", source="TED-Europa")])
    db.save_pliego_readings([_reading("PLACSP-1")])
    db.adopt_twin_terms({"PLACSP-1": "TED-1"})
    reading = db.latest_pliego_readings()["TED-1"]
    assert reading["facts"] == {"annual_turnover": {"eur": 100000}} and reading["prompt_version"] == "p3"


def test_a_reading_of_the_ted_row_is_never_replaced_by_the_one_of_its_twin():
    insert_tenders([_tender("PLACSP-1", source="PLACSP", terms=TWIN_TERMS), _tender("TED-1", source="TED-Europa")])
    db.save_pliego_readings([_reading("PLACSP-1"), {**_reading("TED-1", "2026-12-16T10:00:00+00:00"), "facts": {}}])
    db.adopt_twin_terms({"PLACSP-1": "TED-1"})
    assert db.latest_pliego_readings()["TED-1"]["facts"] == {}


def test_a_corrected_notice_inherits_terms_and_reading_only_if_it_has_none():
    other = {"documents": [{"kind": "pcap", "name": "nuevo.pdf", "url": "https://contrataciondelestado.es/n"}]}
    insert_tenders([
        _tender("1-2026", source="TED-Europa", terms=TWIN_TERMS), _tender("2-2026", source="TED-Europa"),
        _tender("3-2026", source="TED-Europa", terms=TWIN_TERMS), _tender("4-2026", source="TED-Europa", terms=other),
    ])
    db.save_pliego_readings([_reading("1-2026")])
    db.inherit_terms({"1-2026": "2-2026", "3-2026": "4-2026"})
    terms = {row["id"]: json.loads(row["terms"]) for row in query_tenders()}
    assert terms["2-2026"] == TWIN_TERMS and terms["4-2026"] == other
    assert db.latest_pliego_readings()["2-2026"]["status"] == "ok"


# --- Plazos que no coinciden entre PLACSP y TED ---

def _twins(placsp_deadline, ted_deadline, **extra):
    insert_tenders([_tender("PLACSP-1", source="PLACSP", terms=TWIN_TERMS, deadline=placsp_deadline),
                    _tender("1-2026", source="TED-Europa", deadline=ted_deadline, **extra)])
    db.adopt_twin_terms({"PLACSP-1": "1-2026"})
    db.apply_twin_deadlines()
    return {row["id"]: row for row in query_tenders()}["1-2026"]


def test_a_deadline_extended_only_in_placsp_moves_the_ted_row():
    # Avila, 17/12/2026: PLACSP amplio el plazo al dia 21 y TED seguia con el 17
    row = _twins("2026-12-21", "2026-12-17")
    assert row["deadline"] == "2026-12-21"
    assert json.loads(row["terms"])["deadlines"] == {"placsp": "2026-12-21", "ted": "2026-12-17"}


def test_the_extended_deadline_survives_the_next_ted_download():
    _twins("2026-12-21", "2026-12-17")
    insert_tenders([_tender("1-2026", source="TED-Europa", deadline="2026-12-17")])
    db.apply_twin_deadlines()
    assert {row["id"]: row["deadline"] for row in query_tenders()}["1-2026"] == "2026-12-21"


def test_a_second_extension_keeps_the_date_that_ted_gave():
    _twins("2026-12-21", "2026-12-17")
    insert_tenders([_tender("PLACSP-1", source="PLACSP", terms=TWIN_TERMS, deadline="2026-12-28")])
    db.adopt_twin_terms({"PLACSP-1": "1-2026"})
    db.apply_twin_deadlines()
    row = {row["id"]: row for row in query_tenders()}["1-2026"]
    assert row["deadline"] == "2026-12-28"
    assert json.loads(row["terms"])["deadlines"] == {"placsp": "2026-12-28", "ted": "2026-12-17"}


def test_an_earlier_placsp_deadline_is_shown_but_does_not_close_the_tender_early():
    row = _twins("2026-12-17", "2026-12-21")
    assert row["deadline"] == "2026-12-21"
    assert json.loads(row["terms"])["deadlines"] == {"placsp": "2026-12-17", "ted": "2026-12-21"}


def test_equal_or_missing_deadlines_leave_no_note():
    assert "deadlines" not in json.loads(_twins("2026-12-17", "2026-12-17")["terms"])
    assert "deadlines" not in json.loads(_twins("", "2026-12-17")["terms"])


def test_the_correction_of_ted_compares_its_own_deadline():
    _twins("2026-12-21", "2026-12-17")
    insert_tenders([_tender("2-2026", source="TED-Europa", deadline="2026-12-21"),
                    _tender("3-2026", source="TED-Europa", deadline="2026-12-19")])
    db.inherit_terms({"1-2026": "2-2026"})
    assert json.loads({r["id"]: r for r in query_tenders()}["2-2026"]["terms"]) == TWIN_TERMS
    db.inherit_terms({"1-2026": "3-2026"})
    assert json.loads({r["id"]: r for r in query_tenders()}["3-2026"]["terms"])["deadlines"] == {
        "placsp": "2026-12-21", "ted": "2026-12-19"}


def test_a_corrected_notice_inherits_the_labels_of_the_old_one_only_if_it_has_none():
    # Sin esto, la licitacion se queda sin nota hasta que la IA lee el anuncio nuevo
    insert_tenders([_tender(f"{n}-2026", source="TED-Europa") for n in (1, 2, 3, 4)])
    db.save_extractions([{"tender_id": "1-2026", "prompt_version": "v2", "technology": "grid"},
                         {"tender_id": "3-2026", "prompt_version": "v2", "technology": "grid"},
                         {"tender_id": "4-2026", "prompt_version": "v2", "technology": "gas_supply"}])
    db.inherit_terms({"1-2026": "2-2026", "3-2026": "4-2026"})
    labels = {row["tender_id"]: row["technology"] for row in db.best_extractions("v2")}
    assert labels["2-2026"] == "grid" and labels["4-2026"] == "gas_supply"
