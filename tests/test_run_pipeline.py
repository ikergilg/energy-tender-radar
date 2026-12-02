"""
Tests del orquestador: orden de las fases, estado final de la ejecucion
y que licitaciones se envian a la IA. No llaman a TED, al BCE ni a Groq.
"""
import pytest

import radar.pipeline as rp
import radar.pipeline_lock as lock_module
import radar.processing.database as db


RAW_TENDERS = [
    {"id": "T1", "title": "Electricity supply", "cpv_codes": ["09310000"], "country": "ESP",
     "form_type": "competition"},
    {"id": "T2", "title": "Solar plant", "cpv_codes": ["09330000"], "country": "DEU",
     "form_type": "competition"},
]


def fetcher_returning(rows, errors=()):
    """Clase de fetcher falso que devuelve esas filas."""
    class FakeFetcher:
        def __init__(self, **kwargs):
            self.errors = list(errors)

        def fetch(self):
            return [dict(t) for t in rows]
    return FakeFetcher


@pytest.fixture(autouse=True)
def isolated_pipeline(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test_pipeline.db")
    monkeypatch.setattr(rp, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(rp, "PROCESSED_DIR", tmp_path / "processed")
    monkeypatch.setattr(rp, "TedFetcher", fetcher_returning(RAW_TENDERS))
    monkeypatch.setattr(rp, "load_rates", lambda: {"EUR": 1.0})
    monkeypatch.setattr(lock_module, "LOCK_FILE", tmp_path / "pipeline.lock")


def fake_extraction(failed_ids=(), errors=(), seen=None):
    """extract_batch simulado: no extrae failed_ids y anota las licitaciones recibidas."""
    def extract_batch(tenders, max_items, delay_seconds=0.5, on_extraction=None):
        if seen is not None:
            seen.extend(t["id"] for t in tenders)
        rows = [{"tender_id": t["id"], "prompt_version": rp.PROMPT_VERSION, "model": "m",
                 "technology": "solar_pv", "scope": "build", "capacity_kw": None,
                 "title_es": "t", "title_en": "", "title_ca": "",
                 "summary_es": "s", "summary_en": "", "summary_ca": "", "extracted_at": "x"}
                for t in tenders[:max_items] if t["id"] not in failed_ids]
        # Como el extractor real: avisa de cada extraccion para que se guarde
        if on_extraction:
            for row in rows:
                on_extraction(row)
        return rows, list(errors)
    return extract_batch


# --- Estado final ---

def test_status_success_and_extractions_saved(monkeypatch):
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    stats = rp.run_pipeline()
    assert stats["status"] == "success" and stats["errors"] == []
    assert stats["ai_analyzed_count"] == 2
    assert db.tenders_without_extraction(rp.PROMPT_VERSION) == []


def test_status_partial_when_extraction_reports_errors(monkeypatch):
    monkeypatch.setattr(rp, "extract_batch",
                        fake_extraction(failed_ids={"T2"}, errors=["1 extracciones fallidas (ver log)"]))
    stats = rp.run_pipeline()
    assert stats["status"] == "partial"
    assert "1 extracciones fallidas (ver log)" in stats["errors"]
    assert [t["id"] for t in db.tenders_without_extraction(rp.PROMPT_VERSION)] == ["T2"]


def test_tenders_are_saved_even_if_nothing_is_extracted(monkeypatch):
    monkeypatch.setattr(rp, "extract_batch",
                        lambda tenders, max_items, delay_seconds=0.5, on_extraction=None:
                        ([], ["GROQ_API_KEY no configurada: 2 licitaciones sin extraer"]))
    stats = rp.run_pipeline()
    assert stats["status"] == "partial" and db.count_tenders() == 2


def test_status_failed_when_database_write_fails(monkeypatch):
    seen = []
    monkeypatch.setattr(rp, "extract_batch", fake_extraction(seen=seen))

    def broken_insert(tenders):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(rp, "insert_tenders", broken_insert)
    assert rp.run_pipeline()["status"] == "failed"
    # Sin licitaciones guardadas no se gasta cuota de IA
    assert seen == []


def test_run_is_logged_with_status_and_errors(monkeypatch):
    monkeypatch.setattr(rp, "extract_batch",
                        fake_extraction(failed_ids={"T2"}, errors=["1 extracciones fallidas (ver log)"]))
    rp.run_pipeline()
    conn = db.get_connection()
    row = conn.execute("SELECT status, ai_count, notes FROM pipeline_runs").fetchone()
    conn.close()
    assert row["status"] == "partial" and row["ai_count"] == 1
    assert "extracciones fallidas" in row["notes"]


def test_status_partial_when_a_ted_page_fails(monkeypatch):
    monkeypatch.setattr(rp, "TedFetcher",
                        fetcher_returning(RAW_TENDERS, errors=["Pagina 2: sin respuesta de TED"]))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    stats = rp.run_pipeline()
    assert stats["status"] == "partial"
    assert "Pagina 2: sin respuesta de TED" in stats["errors"]


def test_status_failed_and_nothing_saved_when_download_is_garbage(monkeypatch):
    garbage = [{"id": f"T{i}", "title": "", "cpv_codes": []} for i in range(4)]
    monkeypatch.setattr(rp, "TedFetcher", fetcher_returning(garbage))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    stats = rp.run_pipeline()
    assert stats["status"] == "failed"
    assert db.count_tenders() == 0


# --- Que se envia a la IA ---

def test_second_run_only_sends_what_is_still_pending(monkeypatch):
    monkeypatch.setattr(rp, "extract_batch", fake_extraction(failed_ids={"T2"}))
    rp.run_pipeline()
    seen = []
    monkeypatch.setattr(rp, "extract_batch", fake_extraction(seen=seen))
    rp.run_pipeline()
    assert seen == ["T2"]


def test_backlog_from_earlier_runs_is_sent_even_if_not_downloaded_today(monkeypatch):
    db.init_database()
    db.insert_tenders([{"id": "OLD", "title": "Wind farm", "form_type": "competition",
                        "publication_date": "2026-11-01"}])
    seen = []
    monkeypatch.setattr(rp, "extract_batch", fake_extraction(seen=seen))
    rp.run_pipeline()
    assert "OLD" in seen


def test_awarded_contracts_and_expired_tenders_never_reach_the_ai(monkeypatch):
    rows = [
        {"id": "OPEN", "title": "Solar plant", "form_type": "competition", "deadline": "2999-01-01"},
        {"id": "EXPIRED", "title": "Solar plant", "form_type": "competition", "deadline": "2020-01-01"},
        {"id": "AWARDED", "title": "Solar plant", "form_type": "result"},
    ]
    monkeypatch.setattr(rp, "TedFetcher", fetcher_returning(rows))
    seen = []
    monkeypatch.setattr(rp, "extract_batch", fake_extraction(seen=seen))
    rp.run_pipeline()
    assert seen == ["OPEN"]


def test_max_ai_items_reaches_the_extractor(monkeypatch):
    limits = []

    def extract_batch(tenders, max_items, delay_seconds=0.5, on_extraction=None):
        limits.append(max_items)
        return [], []

    monkeypatch.setattr(rp, "extract_batch", extract_batch)
    rp.run_pipeline(max_ai_items=7)
    assert limits == [7]


# --- Euros ---

def test_budget_in_euros_is_filled(monkeypatch):
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    monkeypatch.setattr(rp, "load_rates", lambda: {"EUR": 1.0, "CZK": 25.0})
    monkeypatch.setattr(rp, "TedFetcher", fetcher_returning(
        [{"id": "T9", "title": "x", "form_type": "competition", "budget": 250.0, "currency": "CZK"}]))
    rp.run_pipeline()
    assert db.query_tenders()[0]["budget_eur"] == 10.0


def test_rows_saved_before_the_euro_column_are_backfilled(monkeypatch):
    db.init_database()
    db.insert_tenders([{"id": "OLD", "title": "x", "budget": 500.0, "currency": "CZK"}])
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    monkeypatch.setattr(rp, "load_rates", lambda: {"EUR": 1.0, "CZK": 25.0})
    rp.run_pipeline()
    by_id = {r["id"]: r["budget_eur"] for r in db.query_tenders()}
    assert by_id["OLD"] == 20.0


# --- Bloqueo ---

def test_run_is_skipped_while_another_run_holds_the_lock(monkeypatch):
    """Una segunda ejecucion no descarga ni gasta cuota de Groq: se cancela al momento."""
    fetch_calls = []

    class CountingFetcher(fetcher_returning(RAW_TENDERS)):
        def fetch(self):
            fetch_calls.append(1)
            return super().fetch()

    monkeypatch.setattr(rp, "TedFetcher", CountingFetcher)
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())

    with lock_module.pipeline_lock():
        stats = rp.run_pipeline()

    assert stats["status"] == "skipped"
    assert fetch_calls == []


def test_priority_countries_come_from_the_profiles(monkeypatch):
    rows = [
        {"id": "PL", "title": "x", "form_type": "competition", "country": "POL", "publication_date": "2026-11-30"},
        {"id": "ES", "title": "x", "form_type": "competition", "country": "ESP", "publication_date": "2026-11-01"},
    ]
    monkeypatch.setattr(rp, "TedFetcher", fetcher_returning(rows))
    seen = []
    monkeypatch.setattr(rp, "extract_batch", fake_extraction(seen=seen))
    rp.run_pipeline()
    assert seen == ["ES", "PL"]


def test_extractions_done_before_a_crash_are_saved(monkeypatch):
    """Si el proceso falla a mitad del lote, lo ya extraido no se pierde."""
    def crashing_batch(tenders, max_items, delay_seconds=0.5, on_extraction=None):
        row = fake_extraction()(tenders[:1], 1)[0][0]
        on_extraction(row)
        raise RuntimeError("se fue la luz")

    monkeypatch.setattr(rp, "extract_batch", crashing_batch)
    stats = rp.run_pipeline()
    assert stats["status"] == "partial"
    assert len(db.tenders_without_extraction(rp.PROMPT_VERSION)) == 1


def test_real_run_clears_the_demo_date(monkeypatch):
    """Tras una ejecucion real, el radar deja de usar la fecha de la demostracion."""
    db.init_database()
    db.set_meta("demo_date", "2020-01-01")
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    rp.run_pipeline()
    assert db.get_meta("demo_date") is None
