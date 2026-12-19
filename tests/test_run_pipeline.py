"""
Tests del orquestador: orden de las fases, estado final de la ejecucion
y que licitaciones se envian a la IA. No llaman a TED, al BCE ni a Groq.
"""
import json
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


def placsp_returning(rows=(), errors=(), closed=(), watermarks=None, calls=None, fails=False):
    """Clase de conector de PLACSP falso. calls anota con que se le llama."""
    class FakePlacsp:
        def __init__(self, **kwargs):
            self.errors = list(errors)
            self.closed_ids = list(closed)
            self.watermarks = dict(watermarks or {})
            self.stats = {"files": 1, "entries": 500, "energy": len(rows), "open": len(rows)}
            if calls is not None:
                calls.append(("init", kwargs))

        def fetch(self, since=None):
            if calls is not None:
                calls.append(("fetch", dict(since or {})))
            if fails:
                raise RuntimeError("PLACSP no responde")
            return [dict(t) for t in rows]
    return FakePlacsp


PLACSP_ROWS = [
    {"id": "PLACSP-1", "title": "Instalación fotovoltaica en el polideportivo", "cpv_codes": ["09331200"],
     "country": "ESP", "form_type": "competition", "source": "PLACSP", "deadline": "2999-01-01",
     "publication_date": "2026-11-30", "budget": 78512.39, "currency": "EUR",
     "link": "https://contrataciondelestado.es/x"},
]


@pytest.fixture(autouse=True)
def isolated_pipeline(tmp_path, monkeypatch):
    # Por defecto PLACSP no devuelve nada: cada test de PLACSP pone su conector falso
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning())
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test_pipeline.db")
    monkeypatch.setattr(rp, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(rp, "PROCESSED_DIR", tmp_path / "processed")
    monkeypatch.setattr(rp, "TedFetcher", fetcher_returning(RAW_TENDERS))
    monkeypatch.setattr(rp, "load_rates", lambda: {"EUR": 1.0})
    monkeypatch.setattr(lock_module, "LOCK_FILE", tmp_path / "pipeline.lock")
    # Por defecto no se lee ningun pliego: cada test de pliegos pone su lector falso
    monkeypatch.setattr(rp, "read_batch", fake_pliegos())
    # Ni se traduce ningun requisito: la traduccion llama a la IA
    monkeypatch.setattr(rp, "translate_others", lambda: 0)


def fake_pliegos(readings=(), errors=(), seen=None, order=None, crash=None):
    """read_batch simulado: anota las candidatas y el limite, y entrega esas lecturas."""
    def read_batch(candidates, max_items, on_reading=None, **kwargs):
        if order is not None:
            order.append("pliegos")
        if seen is not None:
            seen.append(([row["id"] for row in candidates], max_items))
        if crash:
            raise crash
        for row in readings:
            on_reading(row)
        return list(readings), list(errors)
    return read_batch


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


# --- Segunda fuente: PLACSP ---

def test_placsp_rows_are_saved_next_to_ted_rows_with_their_source(monkeypatch):
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(PLACSP_ROWS))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    stats = rp.run_pipeline()
    assert stats["status"] == "success"
    assert stats["raw_count"] == 3 and stats["clean_count"] == 3
    rows = {row["id"]: row for row in db.query_tenders()}
    assert set(rows) == {"T1", "T2", "PLACSP-1"}
    assert (rows["PLACSP-1"]["source"], rows["PLACSP-1"]["country"]) == ("PLACSP", "Spain")
    assert rows["PLACSP-1"]["budget_eur"] == 78512.39
    assert rows["PLACSP-1"]["tender_link"] == "https://contrataciondelestado.es/x"


def test_placsp_download_starts_at_the_saved_dates_and_saves_the_new_ones(monkeypatch):
    db.init_database()
    db.set_meta("placsp_since3:perfiles", "2026-11-29T20:00:00+01:00")
    calls = []
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(
        PLACSP_ROWS, calls=calls, watermarks={"perfiles": "2026-11-30T20:07:41+01:00",
                                              "agregadas": "2026-12-01T03:00:49+01:00"}))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    rp.run_pipeline(placsp_days=12)
    assert calls == [("init", {"window_days": 12}),
                     ("fetch", {"perfiles": "2026-11-29T20:00:00+01:00"})]
    assert db.get_meta("placsp_since3:perfiles") == "2026-11-30T20:07:41+01:00"
    assert db.get_meta("placsp_since3:agregadas") == "2026-12-01T03:00:49+01:00"


def test_placsp_dates_are_not_saved_if_the_rows_are_not_saved(monkeypatch):
    """Si la fecha avanzara sin guardar las filas, esas licitaciones no volverian a bajarse."""
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(
        PLACSP_ROWS, watermarks={"perfiles": "2026-11-30T20:07:41+01:00"}))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())

    def broken_insert(tenders):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(rp, "insert_tenders", broken_insert)
    assert rp.run_pipeline()["status"] == "failed"
    assert db.get_meta("placsp_since3:perfiles") is None


def test_a_placsp_error_leaves_the_run_partial_and_keeps_ted(monkeypatch):
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(
        PLACSP_ROWS, errors=["PLACSP perfiles: sin respuesta de x.atom"]))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    stats = rp.run_pipeline()
    assert stats["status"] == "partial"
    assert "PLACSP perfiles: sin respuesta de x.atom" in stats["errors"]
    # Lo que si llego de PLACSP se guarda: es lo mas reciente
    assert db.count_tenders() == 3


def test_a_placsp_crash_does_not_stop_the_run(monkeypatch):
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(fails=True))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    stats = rp.run_pipeline()
    assert stats["status"] == "partial" and db.count_tenders() == 2
    assert any("PLACSP" in error for error in stats["errors"])


def test_garbage_from_placsp_is_dropped_and_ted_is_saved(monkeypatch):
    """Si PLACSP cambia su formato, sus filas no entran y su fecha no avanza."""
    garbage = [{"id": f"PLACSP-{i}", "title": "", "cpv_codes": [], "source": "PLACSP"} for i in range(4)]
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(
        garbage, closed=["T1"], watermarks={"perfiles": "2026-11-30T20:07:41+01:00"}))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    stats = rp.run_pipeline()
    assert stats["status"] == "partial"
    assert {row["id"] for row in db.query_tenders()} == {"T1", "T2"}
    assert db.get_meta("placsp_since3:perfiles") is None


def test_placsp_closes_the_tenders_that_are_no_longer_open(monkeypatch):
    db.init_database()
    db.insert_tenders([{"id": "PLACSP-9", "title": "Alumbrado", "form_type": "competition",
                        "source": "PLACSP", "country": "Spain", "deadline": "2999-01-01"}])
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(PLACSP_ROWS, closed=["PLACSP-9"]))
    seen = []
    monkeypatch.setattr(rp, "extract_batch", fake_extraction(seen=seen))
    rp.run_pipeline()
    assert {row["id"]: row["form_type"] for row in db.query_tenders()}["PLACSP-9"] == "closed"
    # Una licitacion cerrada no gasta cuota de IA
    assert "PLACSP-9" not in seen and "PLACSP-1" in seen


def test_placsp_is_skipped_with_zero_days(monkeypatch):
    calls = []
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(PLACSP_ROWS, calls=calls))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    stats = rp.run_pipeline(placsp_days=0)
    assert calls == [] and stats["status"] == "success" and db.count_tenders() == 2


def test_placsp_is_not_downloaded_if_ted_fails(monkeypatch):
    calls = []
    monkeypatch.setattr(rp, "TedFetcher", fetcher_returning([]))
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(PLACSP_ROWS, calls=calls))
    assert rp.run_pipeline()["status"] == "failed"
    assert calls == []


def test_ai_quota_is_shared_in_turns_between_the_sources(monkeypatch):
    ted = [{"id": f"T{i}", "title": "x", "form_type": "competition", "country": "ESP",
            "source": "TED-Europa", "publication_date": "2026-11-01"} for i in range(1, 4)]
    placsp = [{**PLACSP_ROWS[0], "id": f"PLACSP-{i}"} for i in range(1, 4)]
    monkeypatch.setattr(rp, "TedFetcher", fetcher_returning(ted))
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(placsp))
    seen = []
    monkeypatch.setattr(rp, "extract_batch", fake_extraction(seen=seen))
    rp.run_pipeline()
    # Las de PLACSP son mas recientes: sin turnos irian las tres primero
    assert seen == ["PLACSP-3", "T3", "PLACSP-2", "T2", "PLACSP-1", "T1"]


def test_run_counts_each_source(monkeypatch):
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(PLACSP_ROWS))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    stats = rp.run_pipeline()
    assert stats["sources"] == {"TED": 2, "PLACSP": 1}


def test_a_placsp_tender_that_ted_also_gave_us_is_hidden_as_a_duplicate(monkeypatch):
    ted = [{"id": "776749-2026", "title": "Spain – Natural gas – Suministro de Biometano", "country": "ESP",
            "form_type": "competition", "source": "TED-Europa", "procedure_id": "uuid-1",
            "deadline": "2999-01-01"}]
    terms = {"documents": [{"kind": "pcap", "name": "PCAP.pdf", "url": PCAP_URL}]}
    placsp = [{**PLACSP_ROWS[0], "id": "PLACSP-1", "procedure_id": "uuid-1", "terms": terms},
              {**PLACSP_ROWS[0], "id": "PLACSP-2", "procedure_id": "uuid-que-ted-no-nos-ha-dado"}]
    monkeypatch.setattr(rp, "TedFetcher", fetcher_returning(ted))
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(placsp))
    seen = []
    monkeypatch.setattr(rp, "extract_batch", fake_extraction(seen=seen))
    rp.run_pipeline()
    forms = {row["id"]: row["form_type"] for row in db.query_tenders()}
    assert forms == {"776749-2026": "competition", "PLACSP-1": "duplicate", "PLACSP-2": "competition"}
    # TED no publica el pliego: la fila de TED se queda con el de su gemela de PLACSP
    assert json.loads({row["id"]: row["terms"] for row in db.query_tenders()}["776749-2026"]) == terms
    # El duplicado no gasta cuota de IA
    assert sorted(seen) == ["776749-2026", "PLACSP-2"]


def test_duplicates_are_also_found_when_ted_arrives_days_later(monkeypatch):
    """PLACSP publica antes que TED: la fila de PLACSP ya estaba guardada."""
    db.init_database()
    db.insert_tenders([{"id": "PLACSP-7", "title": "Alumbrado", "form_type": "competition",
                        "source": "PLACSP", "country": "Spain", "procedure_id": "uuid-7",
                        "deadline": "2999-01-01"}])
    ted = [{"id": "900000-2026", "title": "Spain – Lighting – Alumbrado", "country": "ESP",
            "form_type": "competition", "source": "TED-Europa", "procedure_id": "uuid-7"}]
    monkeypatch.setattr(rp, "TedFetcher", fetcher_returning(ted))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    # Hoy PLACSP no se descarga: la comprobacion se hace igual
    rp.run_pipeline(placsp_days=0)
    assert {row["id"]: row["form_type"] for row in db.query_tenders()}["PLACSP-7"] == "duplicate"


# --- Lectura de pliegos ---

PCAP_URL = "https://contrataciondelestado.es/FileSystem/servlet/GetDocumentByIdServlet?DocumentIdParam=p1"
PLACSP_WITH_PLIEGO = [{**PLACSP_ROWS[0], "terms": {"documents": [
    {"kind": "pcap", "name": "PCAP.pdf", "url": PCAP_URL}]}}]
READING = {"tender_id": "PLACSP-1", "prompt_version": "p1", "model": "m", "status": "ok",
           "doc_name": "PCAP.pdf", "doc_url": PCAP_URL, "pages": 40,
           "facts": {"site_visit": {"status": "optional", "quote": "La visita es voluntaria.", "page": 7}},
           "read_at": "2026-12-03T08:00:00+00:00"}


def test_pliegos_are_read_before_the_labels_and_with_their_own_limit(monkeypatch):
    """Si las etiquetas fueran antes, gastarian la cuota del dia y no se leeria ningun pliego."""
    order, seen = [], []
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(PLACSP_WITH_PLIEGO))
    monkeypatch.setattr(rp, "read_batch", fake_pliegos(seen=seen, order=order))

    def extract_batch(tenders, max_items, delay_seconds=0.5, on_extraction=None):
        order.append("labels")
        return [], []

    monkeypatch.setattr(rp, "extract_batch", extract_batch)
    rp.run_pipeline(max_pliegos=3)
    assert order == ["pliegos", "labels"]
    assert seen == [(["PLACSP-1"], 3)]


def test_pliego_readings_are_saved_and_counted(monkeypatch):
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(PLACSP_WITH_PLIEGO))
    monkeypatch.setattr(rp, "read_batch", fake_pliegos(readings=[READING]))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    stats = rp.run_pipeline()
    assert stats["status"] == "success" and stats["pliegos_read"] == 1
    saved = db.latest_pliego_readings()["PLACSP-1"]
    assert saved["status"] == "ok" and saved["facts"] == READING["facts"]


def test_the_other_requirements_are_translated_after_the_readings(monkeypatch):
    calls = []
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(PLACSP_WITH_PLIEGO))
    monkeypatch.setattr(rp, "read_batch", fake_pliegos(readings=[READING]))
    monkeypatch.setattr(rp, "translate_others", lambda: calls.append(list(db.latest_pliego_readings())) or 1)
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    assert rp.run_pipeline()["status"] == "success"
    assert calls == [["PLACSP-1"]]  # la lectura de hoy ya esta guardada cuando se traduce


def test_without_ai_quota_the_translation_waits(monkeypatch):
    calls = []
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(PLACSP_WITH_PLIEGO))
    monkeypatch.setattr(rp, "read_batch", fake_pliegos(errors=["Cuota diaria de Groq agotada: quedan pliegos sin leer"]))
    monkeypatch.setattr(rp, "translate_others", lambda: calls.append(1) or 0)
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    rp.run_pipeline()
    assert calls == []


def test_status_partial_when_pliegos_report_errors(monkeypatch):
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(PLACSP_WITH_PLIEGO))
    monkeypatch.setattr(rp, "read_batch", fake_pliegos(errors=["1 pliegos sin descargar (ver log)"]))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    stats = rp.run_pipeline()
    assert stats["status"] == "partial" and "1 pliegos sin descargar (ver log)" in stats["errors"]


def test_a_crash_while_reading_pliegos_does_not_stop_the_labels(monkeypatch):
    seen = []
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(PLACSP_WITH_PLIEGO))
    monkeypatch.setattr(rp, "read_batch", fake_pliegos(crash=RuntimeError("pdf raro")))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction(seen=seen))
    stats = rp.run_pipeline()
    assert stats["status"] == "partial" and any("pliegos" in error for error in stats["errors"])
    assert "PLACSP-1" in seen


def test_zero_pliegos_skips_the_phase(monkeypatch):
    seen = []
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(PLACSP_WITH_PLIEGO))
    monkeypatch.setattr(rp, "read_batch", fake_pliegos(seen=seen))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    monkeypatch.setattr(rp, "translate_others", lambda: seen.append("traduccion") or 0)
    assert rp.run_pipeline(max_pliegos=0)["status"] == "success"
    assert seen == []


def test_a_download_date_from_before_the_terms_is_not_used(monkeypatch):
    """Sin esto, las licitaciones ya guardadas nunca tendrian las condiciones de su pliego."""
    db.init_database()
    db.set_meta("placsp_since:perfiles", "2026-11-29T20:00:00+01:00")
    calls = []
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning(PLACSP_ROWS, calls=calls))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    rp.run_pipeline()
    assert calls[1] == ("fetch", {})


def test_a_corrected_ted_notice_hides_the_old_one_and_keeps_its_pliego(monkeypatch):
    def notice(tender_id, deadline, corrects=""):
        return {"id": tender_id, "title": "Spain – Natural gas – Suministro", "country": "ESP",
                "form_type": "competition", "source": "TED-Europa", "procedure_id": "uuid-9",
                "deadline": deadline, "corrects": corrects}
    terms = {"documents": [{"kind": "pcap", "name": "PCAP.pdf", "url": PCAP_URL}]}
    db.init_database()
    # Ayer: el anuncio antiguo ya tenia el pliego de PLACSP
    db.insert_tenders([{**notice("100-2026", "2999-01-01"), "country": "Spain", "terms": terms}])
    monkeypatch.setattr(rp, "TedFetcher", fetcher_returning(
        [notice("200-2026", "2999-02-01", corrects="100-2026"), notice("100-2026", "2999-01-01")]))
    seen = []
    monkeypatch.setattr(rp, "extract_batch", fake_extraction(seen=seen))
    stats = rp.run_pipeline(placsp_days=0)
    rows = {row["id"]: row for row in db.query_tenders()}
    assert rows["100-2026"]["form_type"] == "superseded" and rows["200-2026"]["form_type"] == "competition"
    assert json.loads(rows["200-2026"]["terms"]) == terms
    assert seen == ["200-2026"] and stats["superseded"] == 1


def test_a_deadline_extended_in_placsp_survives_the_runs_without_news(monkeypatch):
    ted = {"id": "9-2026", "title": "Spain – Street-lighting – Alumbrado", "country": "ESP", "form_type": "competition",
           "source": "TED-Europa", "procedure_id": "uuid-avila", "deadline": "2999-12-17"}
    placsp = {**PLACSP_WITH_PLIEGO[0], "procedure_id": "uuid-avila", "deadline": "2999-12-21"}
    monkeypatch.setattr(rp, "TedFetcher", fetcher_returning([ted]))
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning([placsp]))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    rp.run_pipeline(max_pliegos=0)
    monkeypatch.setattr(rp, "PlacspFetcher", placsp_returning([]))
    rp.run_pipeline(max_pliegos=0)
    row = {r["id"]: r for r in db.query_tenders()}["9-2026"]
    assert row["deadline"] == "2999-12-21" and row["form_type"] == "competition"


def test_a_stored_notice_that_ted_no_longer_returns_is_hidden_by_its_correction(monkeypatch):
    # 17/12/2026: TED ya no devolvia 75 anuncios corregidos, y la foto diaria los conservaba abiertos
    def notice(tender_id, title, deadline, corrects="", procedure="uuid-9"):
        return {"id": tender_id, "title": title, "country": "ESP", "form_type": "competition",
                "source": "TED-Europa", "procedure_id": procedure, "deadline": deadline, "corrects": corrects}
    title = "Spain – Natural gas – Suministro"
    db.init_database()
    db.insert_tenders([notice("100-2026", title, "2999-01-01"),
                       notice("101-2026", title, "2999-01-01", procedure="uuid-otro")])
    monkeypatch.setattr(rp, "TedFetcher", fetcher_returning(
        [notice("200-2026", title, "2999-02-01", corrects="100-2026")]))
    monkeypatch.setattr(rp, "extract_batch", fake_extraction())
    stats = rp.run_pipeline(placsp_days=0)
    types = {row["id"]: row["form_type"] for row in db.query_tenders()}
    assert types == {"100-2026": "superseded", "200-2026": "competition", "101-2026": "competition"}
    assert stats["superseded"] == 1
