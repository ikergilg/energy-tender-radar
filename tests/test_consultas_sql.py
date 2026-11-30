"""
Tests de sql/consultas.sql: todas las consultas se ejecutan contra el esquema real
y las principales devuelven lo esperado con datos minimos.
"""
from pathlib import Path

import pytest

import radar.processing.database as db

SQL_FILE = Path(__file__).resolve().parent.parent / "sql" / "consultas.sql"


def load_queries() -> list[str]:
    """Separa el archivo en consultas, sin las lineas de comentario."""
    lines = SQL_FILE.read_text(encoding="utf-8").splitlines()
    sql = "\n".join(line for line in lines if not line.strip().startswith("--"))
    return [query.strip() for query in sql.split(";") if query.strip()]


def _tender(tid, **extra):
    tender = {
        "id": tid, "title": f"Tender {tid}", "country": "Spain", "authority": "Ayuntamiento",
        "publication_date": "2026-11-01", "form_type": "competition", "deadline": "2099-01-01",
    }
    tender.update(extra)
    return tender


def _extraction(tender_id, technology, scope="build"):
    return {"tender_id": tender_id, "prompt_version": "v1", "model": "modelo-a",
            "technology": technology, "scope": scope, "capacity_kw": None,
            "title_es": f"Licitacion {tender_id}", "title_en": "", "title_ca": "",
            "summary_es": "s", "summary_en": "", "summary_ca": "",
            "extracted_at": "2026-11-30T10:00:00+00:00"}


@pytest.fixture
def conn(tmp_path, monkeypatch):
    """
    A  abierta, Spain, fotovoltaica obra, 1.000 EUR
    B  abierta, Spain, eolica obra, 3.000 EUR
    C  abierta, Poland, sin extraccion, 500 PLN (120 EUR)
    D  abierta, Poland, sin plazo, sin importe, combustibles
    E  vencida, Spain, fotovoltaica obra, 9.000 EUR
    F  contrato adjudicado, Spain, fotovoltaica obra
    """
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test_pipeline.db")
    db.init_database()
    db.insert_tenders([
        _tender("A", budget=1000.0, currency="EUR", budget_eur=1000.0),
        _tender("B", budget=3000.0, currency="EUR", budget_eur=3000.0),
        _tender("C", country="Poland", budget=500.0, currency="PLN", budget_eur=120.0),
        _tender("D", country="Poland", deadline=""),
        _tender("E", deadline="2020-01-01", budget=9000.0, currency="EUR", budget_eur=9000.0),
        _tender("F", form_type="result", deadline=""),
    ])
    db.save_extractions([
        _extraction("A", "solar_pv"), _extraction("B", "wind"),
        _extraction("D", "fuels", scope="commodity"),
        _extraction("E", "solar_pv"), _extraction("F", "solar_pv"),
    ])
    db.log_pipeline_run({"started_at": "2026-11-10T08:00:00", "status": "success",
                         "raw_count": 6, "clean_count": 6, "ai_analyzed_count": 5,
                         "elapsed_seconds": 60})
    connection = db.get_connection()
    yield connection
    connection.close()


def _run(conn, fragment):
    """Ejecuta la consulta del archivo que contiene ese texto."""
    matches = [q for q in load_queries() if fragment in q]
    assert len(matches) == 1, f"{len(matches)} consultas contienen {fragment!r}"
    return [dict(row) for row in conn.execute(matches[0])]


# --- Todas las consultas ---

def test_file_has_fourteen_queries():
    assert len(load_queries()) == 14


def test_queries_only_read():
    for query in load_queries():
        assert query.upper().startswith(("SELECT", "WITH")), query[:60]


def test_no_query_uses_the_old_analysis_columns():
    assert "ai_" not in SQL_FILE.read_text(encoding="utf-8").replace("ai_count", "")


def test_every_query_runs_on_the_real_schema(conn):
    for query in load_queries():
        conn.execute(query).fetchall()


def test_every_query_runs_on_an_empty_database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "empty.db")
    db.init_database()
    connection = db.get_connection()
    for query in load_queries():
        connection.execute(query).fetchall()
    connection.close()


# --- Consultas principales ---

def test_data_quality_summary(conn):
    assert _run(conn, "pct_con_euros") == [{
        "licitaciones": 6, "paises": 2,
        "pct_con_plazo": 66.7, "pct_con_presupuesto": 66.7, "pct_con_euros": 66.7,
    }]


def test_open_tenders_by_country_with_extraction_count(conn):
    assert _run(conn, "abiertas_del_pais") == [
        {"pais": "Poland", "abiertas_del_pais": 2, "con_extraccion": 1},
        {"pais": "Spain", "abiertas_del_pais": 2, "con_extraccion": 2},
    ]


def test_open_tenders_by_technology_and_scope(conn):
    rows = _run(conn, "licitaciones_abiertas")
    assert [(r["tecnologia"], r["alcance"], r["licitaciones_abiertas"]) for r in rows] == [
        ("fuels", "commodity", 1), ("solar_pv", "build", 1), ("wind", "build", 1),
    ]


def test_extraction_coverage_counts_only_open_tenders(conn):
    assert _run(conn, "pct_cobertura") == [
        {"abiertas": 4, "con_extraccion": 3, "pct_cobertura": 75.0},
    ]


def test_open_solar_works_exclude_expired_awarded_and_other_technologies(conn):
    rows = _run(conn, "dias_restantes")
    assert [(r["id"], r["titulo"], r["importe_eur"]) for r in rows] == [("A", "Licitacion A", 1000)]
    assert rows[0]["dias_restantes"] > 0


def test_budget_is_never_added_across_currencies(conn):
    rows = _run(conn, "GROUP BY currency")
    assert [(r["moneda"], r["licitaciones"], r["total"]) for r in rows] == [
        ("EUR", 3, 13000.0), ("PLN", 1, 500.0),
    ]


def test_largest_open_tenders_in_euros(conn):
    rows = _run(conn, "mayor_importe_eur")
    assert [(r["id"], r["mayor_importe_eur"], r["tecnologia"]) for r in rows] == [
        ("B", 3000, "wind"), ("A", 1000, "solar_pv"), ("C", 120, None),
    ]


def test_largest_open_tender_per_technology_uses_a_window(conn):
    rows = _run(conn, "ROW_NUMBER()")
    assert [(r["tecnologia"], r["importe_eur"]) for r in rows] == [("wind", 3000), ("solar_pv", 1000)]


def test_euros_by_technology(conn):
    rows = _run(conn, "AS total_eur")
    assert [(r["tecnologia"], r["licitaciones"], r["con_importe"], r["total_eur"]) for r in rows] == [
        ("wind", 1, 1, 3000), ("solar_pv", 1, 1, 1000), ("fuels", 1, 0, None),
    ]


def test_extractions_by_model_and_prompt_version(conn):
    assert _run(conn, "version_prompt") == [{
        "modelo": "modelo-a", "version_prompt": "v1", "extracciones": 5,
        "primera": "2026-11-30", "ultima": "2026-11-30",
    }]


def test_run_history(conn):
    assert _run(conn, "FROM pipeline_runs") == [{
        "id": 1, "inicio_utc": "2026-11-10T08:00", "estado": "success",
        "descargadas": 6, "extraidas": 5, "minutos": 1.0,
    }]
