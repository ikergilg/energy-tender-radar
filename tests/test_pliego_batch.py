"""
Tests de la tanda diaria de lectura de pliegos: que licitaciones se eligen,
en que orden, y que se guarda en cada caso. No hay red ni IA: la descarga y
el lector son falsos.
"""
from datetime import datetime, timezone

import pytest

import radar.processing.database as db
from pdf_helper import make_pdf
from radar.ai_layer.extractor import PROMPT_VERSION, DailyQuotaExceeded
from radar.pliegos.batch import annex_document, pcap_document, pliego_candidates, read_batch
from radar.pliegos.fetch import DownloadError
from radar.pliegos.reader import PLIEGO_PROMPT_VERSION, STILL_VALID_VERSIONS
from radar.scoring.profiles import load_profiles

TODAY = "2026-12-03"
PCAP = "https://contrataciondelestado.es/FileSystem/servlet/GetDocumentByIdServlet?DocumentIdParam={}"
TEXT_PAGE = "Solvencia economica: volumen anual de negocios igual o superior a 150.000 euros. " * 12


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "pliegos.db")
    db.init_database()


def terms_with(tender_id, kind="pcap", name="PCAP.pdf"):
    return {"documents": [
        {"kind": "ppt", "name": "PPT.pdf", "url": PCAP.format(tender_id + "-ppt")},
        {"kind": kind, "name": name, "url": PCAP.format(tender_id)},
    ]}


def add_tender(tender_id, source="PLACSP", deadline="2027-01-20", technology="solar_pv", scope="build",
               terms="pcap", budget=300_000.0, form_type="competition"):
    db.insert_tenders([{
        "id": tender_id, "title": f"Instalacion fotovoltaica {tender_id}", "cpv_codes": ["09331200"],
        "country": "Spain", "form_type": form_type, "source": source, "deadline": deadline,
        "publication_date": "2026-12-01", "budget": budget, "currency": "EUR", "budget_eur": budget,
        "link": "https://contrataciondelestado.es/x",
        "terms": terms_with(tender_id) if terms == "pcap" else (terms or {}),
    }])
    if technology:
        db.save_extractions([{
            "tender_id": tender_id, "prompt_version": PROMPT_VERSION, "model": "m",
            "technology": technology, "scope": scope, "capacity_kw": None,
            "title_es": "t", "title_en": "", "title_ca": "", "summary_es": "s", "summary_en": "",
            "summary_ca": "", "extracted_at": "x",
        }])


def candidates():
    return pliego_candidates(TODAY, load_profiles().values())


def ids(rows):
    return [row["id"] for row in rows]


# --- El documento que se lee ---

def test_the_document_to_read_is_the_administrative_one():
    document = pcap_document(terms_with("A"))
    assert document == {"kind": "pcap", "name": "PCAP.pdf", "url": PCAP.format("A")}


@pytest.mark.parametrize("terms", [
    None, {}, {"documents": []}, {"documents": "x"},
    {"documents": [{"kind": "ppt", "name": "PPT.pdf", "url": PCAP.format("A")}]},
    {"documents": [{"kind": "pcap", "name": "PCAP.pdf", "url": "https://example.com/pcap.pdf"}]},
    {"documents": [{"kind": "pcap", "name": "PCAP.pdf"}]},
])
def test_without_an_administrative_document_on_the_platform_there_is_nothing_to_read(terms):
    assert pcap_document(terms) is None


# --- Que licitaciones se leen ---

def test_candidates_are_open_tenders_with_their_document():
    add_tender("PLACSP-1")
    # Una fila de TED tiene pliego si lo heredo de su gemela de PLACSP
    add_tender("TED-1", source="TED-Europa")
    add_tender("TED-sin-doc", source="TED-Europa", terms=None)
    add_tender("PLACSP-sin-doc", terms=None)
    add_tender("PLACSP-vencida", deadline="2026-12-01")
    add_tender("PLACSP-cerrada", form_type="closed")
    add_tender("PLACSP-duplicada", form_type="duplicate")
    rows = candidates()
    assert ids(rows) == ["PLACSP-1", "TED-1"]
    assert rows[0]["pcap"]["url"] == PCAP.format("PLACSP-1")
    assert rows[0]["title"] and rows[0]["budget_eur"] == 300_000.0


def test_a_tender_already_read_with_this_prompt_is_not_a_candidate():
    add_tender("PLACSP-1")
    add_tender("PLACSP-2")
    db.save_pliego_readings([{"tender_id": "PLACSP-1", "prompt_version": PLIEGO_PROMPT_VERSION,
                              "status": "ok", "facts": {}, "read_at": "2026-12-02T08:00:00+00:00"}])
    assert ids(candidates()) == ["PLACSP-2"]


def test_a_reading_from_an_older_version_that_is_still_valid_is_not_repeated():
    """p3 solo anade las frases en catalan: lo leido con p2 vale, y repetirlo gastaria una semana de cuota."""
    assert PLIEGO_PROMPT_VERSION == "p3" and STILL_VALID_VERSIONS == ("p2",)
    add_tender("PLACSP-1")
    db.save_pliego_readings([{"tender_id": "PLACSP-1", "prompt_version": "p2",
                              "status": "ok", "facts": {}, "read_at": "2026-12-02T08:00:00+00:00"}])
    assert candidates() == []


def test_a_reading_from_an_older_prompt_does_not_count():
    add_tender("PLACSP-1")
    db.save_pliego_readings([{"tender_id": "PLACSP-1", "prompt_version": "p0",
                              "status": "ok", "facts": {}, "read_at": "2026-12-02T08:00:00+00:00"}])
    assert ids(candidates()) == ["PLACSP-1"]


def test_among_the_tenders_that_fit_a_profile_the_one_that_closes_first_is_read_first():
    # Un pliego leido sirve mientras la licitacion esta abierta. Con pocas lecturas al dia,
    # la que cierra antes no puede esperar; la que cierra en dos meses, si.
    add_tender("PLACSP-solar-tarde", deadline="2027-02-20")                              # nota 100
    add_tender("PLACSP-otra-obra-pronto", technology="other", deadline="2026-12-10")      # nota 60: a revisar
    add_tender("PLACSP-solar-medio", deadline="2027-01-25")                              # nota 100
    assert ids(candidates()) == ["PLACSP-otra-obra-pronto", "PLACSP-solar-medio", "PLACSP-solar-tarde"]


def test_with_the_same_deadline_the_best_fit_goes_first():
    add_tender("PLACSP-otra-obra", technology="other", deadline="2026-12-10")
    add_tender("PLACSP-solar", deadline="2026-12-10")
    assert ids(candidates()) == ["PLACSP-solar", "PLACSP-otra-obra"]


def test_a_tender_that_fits_no_profile_waits_even_if_it_closes_first():
    add_tender("PLACSP-lubricantes-ya", technology="other", scope="equipment", deadline="2026-12-05")  # nota 35
    add_tender("PLACSP-sin-ia", technology=None, deadline="2026-12-05")
    add_tender("PLACSP-solar-tarde", deadline="2027-02-20")
    assert ids(candidates()) == ["PLACSP-solar-tarde", "PLACSP-lubricantes-ya", "PLACSP-sin-ia"]


def test_a_tender_that_closes_tomorrow_goes_after_the_ones_that_leave_time_to_bid():
    # Con menos de dos dias no da tiempo a preparar una oferta: esa lectura vale menos
    add_tender("PLACSP-solar-manana", deadline="2026-12-04")
    add_tender("PLACSP-otra-obra-con-tiempo", technology="other", deadline="2026-12-05")
    add_tender("PLACSP-lubricantes", technology="other", scope="equipment", deadline="2026-12-05")
    assert ids(candidates()) == ["PLACSP-otra-obra-con-tiempo", "PLACSP-solar-manana", "PLACSP-lubricantes"]


# --- La tanda ---

def downloader(by_url=None, default=None, seen=None):
    def download(url):
        if seen is not None:
            seen.append(url)
        answer = (by_url or {}).get(url, default if default is not None else make_pdf([TEXT_PAGE, "Pagina 2"]))
        if isinstance(answer, Exception):
            raise answer
        return answer
    return download


def reader(answers=None, seen=None):
    """Lector falso: contesta por id de licitacion; por defecto, una lectura correcta."""
    def read(tender, pages, client):
        if seen is not None:
            seen.append((tender["id"], len(pages)))
        answer = (answers or {}).get(tender["id"], {"status": "ok", "facts": {"site_visit": {"status": "optional"}}})
        if isinstance(answer, Exception):
            raise answer
        return answer
    return read


NIGHT = datetime(2026, 12, 3, 20, 0, tzinfo=timezone.utc)
MIDDAY = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def run(max_items=5, download=None, read=None, saved=None, now=NIGHT):
    return read_batch(candidates(), max_items=max_items, client=object(), delay_seconds=0, now=lambda: now,
                      download=download or downloader(), read=read or reader(),
                      on_reading=saved.append if saved is not None else None)


def test_a_reading_is_saved_with_its_document_and_its_origin():
    add_tender("PLACSP-1")
    saved = []
    rows, errors = run(saved=saved)
    assert errors == [] and rows == saved and len(rows) == 1
    row = rows[0]
    assert row["tender_id"] == "PLACSP-1" and row["status"] == "ok"
    assert row["prompt_version"] == PLIEGO_PROMPT_VERSION and row["model"]
    assert row["doc_name"] == "PCAP.pdf" and row["doc_url"] == PCAP.format("PLACSP-1")
    assert row["pages"] == 2 and row["facts"] == {"site_visit": {"status": "optional"}}
    assert row["read_at"].startswith("20")
    # La fila se puede guardar tal cual
    db.save_pliego_readings(rows)
    assert db.latest_pliego_readings()["PLACSP-1"]["facts"] == row["facts"]


def test_the_reader_gets_the_text_of_every_page():
    add_tender("PLACSP-1")
    seen = []
    run(read=reader(seen=seen))
    assert seen == [("PLACSP-1", 2)]


def test_a_scanned_pliego_is_noted_and_the_ai_is_not_called():
    add_tender("PLACSP-1")
    seen = []
    rows, errors = run(download=downloader(default=make_pdf(["", ""])), read=reader(seen=seen))
    assert seen == [] and errors == []
    assert rows[0]["status"] == "no_text" and rows[0]["facts"] == {} and rows[0]["pages"] == 2


def test_a_document_that_is_not_a_pdf_is_noted_and_the_ai_is_not_called():
    add_tender("PLACSP-1")
    seen = []
    rows, errors = run(download=downloader(default=b"PK\x03\x04 un zip"), read=reader(seen=seen))
    assert seen == [] and errors == []
    assert rows[0]["status"] == "unreadable" and rows[0]["pages"] is None


def test_a_pliego_without_the_sections_wanted_is_noted():
    add_tender("PLACSP-1")
    rows, _ = run(read=reader({"PLACSP-1": {"status": "no_passages", "facts": {}}}))
    assert rows[0]["status"] == "no_passages"


def test_a_failed_download_saves_nothing_and_the_next_tender_is_read():
    add_tender("PLACSP-1", deadline="2027-01-10")
    add_tender("PLACSP-2", deadline="2027-01-20")
    rows, errors = run(download=downloader({PCAP.format("PLACSP-1"): DownloadError("404")}))
    assert [row["tender_id"] for row in rows] == ["PLACSP-2"]
    assert len(errors) == 1 and "1" in errors[0] and "descarg" in errors[0]


def test_a_failed_reading_saves_nothing_so_it_is_tried_again_another_day():
    add_tender("PLACSP-1", deadline="2027-01-10")
    add_tender("PLACSP-2", deadline="2027-01-20")
    rows, errors = run(read=reader({"PLACSP-1": None}))
    assert [row["tender_id"] for row in rows] == ["PLACSP-2"]
    assert len(errors) == 1 and "fallid" in errors[0]


def test_the_daily_quota_stops_the_batch_and_keeps_what_was_read():
    add_tender("PLACSP-1", deadline="2027-01-10")
    add_tender("PLACSP-2", deadline="2027-01-20")
    add_tender("PLACSP-3", deadline="2027-01-30")
    seen, saved = [], []
    rows, errors = run(read=reader({"PLACSP-2": DailyQuotaExceeded("per day")}, seen=seen), saved=saved)
    assert [tender for tender, _ in seen] == ["PLACSP-1", "PLACSP-2"]
    assert [row["tender_id"] for row in saved] == ["PLACSP-1"]
    assert len(errors) == 1 and "Cuota diaria" in errors[0]


def test_the_limit_counts_calls_to_the_ai():
    for number in range(1, 5):
        add_tender(f"PLACSP-{number}", deadline=f"2027-01-1{number}")
    seen = []
    rows, _ = run(max_items=2, read=reader(seen=seen))
    assert [tender for tender, _ in seen] == ["PLACSP-1", "PLACSP-2"] and len(rows) == 2


def test_a_scanned_pliego_does_not_use_up_the_limit():
    add_tender("PLACSP-1", deadline="2027-01-10")
    add_tender("PLACSP-2", deadline="2027-01-20")
    rows, _ = run(max_items=1, download=downloader({PCAP.format("PLACSP-1"): make_pdf([""])}))
    assert [(row["tender_id"], row["status"]) for row in rows] == [("PLACSP-1", "no_text"), ("PLACSP-2", "ok")]


def test_downloads_that_keep_failing_do_not_go_on_for_ever():
    for number in range(10, 60):
        add_tender(f"PLACSP-{number}")
    seen = []
    rows, errors = run(max_items=2, download=downloader(default=DownloadError("caido"), seen=seen))
    assert rows == [] and len(seen) <= 10 and errors


def test_zero_reads_nothing():
    add_tender("PLACSP-1")
    seen = []
    assert run(max_items=0, download=downloader(seen=seen)) == ([], [])
    assert seen == []


def test_without_a_key_nothing_is_downloaded(monkeypatch):
    import radar.pliegos.batch as batch
    monkeypatch.setattr(batch, "GROQ_API_KEY", "")
    add_tender("PLACSP-1")
    seen = []
    rows, errors = read_batch(candidates(), max_items=5, download=downloader(seen=seen), read=reader())
    assert rows == [] and seen == [] and errors == []


# --- El anexo del pliego: muchos pliegos dejan alli las cifras ---

def annex_url(tender_id):
    return PCAP.format(tender_id + "-anexo")


def terms_with_annex(tender_id, name="ANEXO I PCAP firmado.pdf", url=None):
    terms = terms_with(tender_id)
    terms["documents"].append({"kind": "other", "name": "Anexo II_Modelo oferta economica.pdf",
                               "url": PCAP.format(tender_id + "-modelo")})
    terms["documents"].append({"kind": "other", "name": name, "url": url or annex_url(tender_id)})
    return terms


@pytest.mark.parametrize("name", [
    "ANEXO I PCAP firmado.pdf", "ANEXOS_PCAP_AS_OBRAS SEVILLA ESTE_f.pdf", "Anexo 1.pdf",
    "Cuadro de caracteristicas.pdf", "CUADRO-RESUMEN del contrato.PDF",
])
def test_the_annex_of_the_pliego_is_found_by_its_name(name):
    document = annex_document(terms_with_annex("A", name=name))
    assert document["name"] == name and document["url"] == annex_url("A")


@pytest.mark.parametrize("name", [
    "Anexo II_Modelo oferta economica.pdf", "Anexo V Subcontratacion.pdf", "Anexo IV compromiso de UTE.pdf",
    "E_20261758_ANEXO 2_E_2026143_Documento_3.pdf", "Anexo I.docx", "Declaracion responsable.pdf", None,
])
def test_other_documents_are_not_the_annex(name):
    assert annex_document(terms_with_annex("A", name=name)) is None


def test_an_annex_on_another_server_is_not_read():
    assert annex_document(terms_with_annex("A", url="https://example.com/anexo.pdf")) is None


def test_a_candidate_carries_its_annex():
    add_tender("PLACSP-1", terms=terms_with_annex("PLACSP-1"))
    add_tender("PLACSP-2")
    rows = {row["id"]: row for row in candidates()}
    assert rows["PLACSP-1"]["annex"]["url"] == annex_url("PLACSP-1")
    assert rows["PLACSP-2"]["annex"] is None


ANNEX_FACTS = {"status": "ok", "facts": {
    "annual_turnover": {"eur": 150000.0, "times": None, "quote": "en el anexo", "page": 3},
    "site_visit": {"status": "optional", "quote": "en el pliego", "page": 2},
    "other": [{"text": "Seguro", "quote": "en el anexo", "page": 4}],
    "dropped": 0,
}}


def test_the_annex_is_read_after_the_pliego_and_its_facts_say_where_they_come_from():
    add_tender("PLACSP-1", terms=terms_with_annex("PLACSP-1"))
    seen = []
    annex = make_pdf([TEXT_PAGE, "Pagina 2 del anexo"])
    rows, errors = run(download=downloader({annex_url("PLACSP-1"): annex}),
                       read=reader({"PLACSP-1": ANNEX_FACTS}, seen=seen))
    assert errors == [] and seen == [("PLACSP-1", 4)]
    row = rows[0]
    assert row["pages"] == 2 and row["doc_url"] == PCAP.format("PLACSP-1")
    facts = row["facts"]
    assert facts["annual_turnover"]["page"] == 1 and facts["annual_turnover"]["doc"] == "annex"
    assert facts["other"][0]["page"] == 2 and facts["other"][0]["doc"] == "annex"
    assert facts["site_visit"]["page"] == 2 and "doc" not in facts["site_visit"]
    assert facts["annex"] == {"name": "ANEXO I PCAP firmado.pdf", "url": annex_url("PLACSP-1")}
    assert facts["dropped"] == 0


def test_without_facts_from_the_annex_the_reading_does_not_name_it():
    add_tender("PLACSP-1", terms=terms_with_annex("PLACSP-1"))
    only_pliego = {"status": "ok", "facts": {"site_visit": {"status": "optional", "quote": "x", "page": 1}}}
    rows, _ = run(read=reader({"PLACSP-1": only_pliego}))
    assert "annex" not in rows[0]["facts"] and "doc" not in rows[0]["facts"]["site_visit"]


@pytest.mark.parametrize("answer", [DownloadError("404"), b"PK un zip", make_pdf(["", ""])])
def test_an_annex_that_cannot_be_read_does_not_stop_the_reading_of_the_pliego(answer):
    add_tender("PLACSP-1", terms=terms_with_annex("PLACSP-1"))
    seen = []
    rows, errors = run(download=downloader({annex_url("PLACSP-1"): answer}), read=reader(seen=seen))
    assert errors == [] and seen == [("PLACSP-1", 2)]
    assert rows[0]["status"] == "ok"


def test_the_annex_of_a_scanned_pliego_is_not_downloaded():
    add_tender("PLACSP-1", terms=terms_with_annex("PLACSP-1"))
    urls = []
    rows, _ = run(download=downloader({PCAP.format("PLACSP-1"): make_pdf([""])}, seen=urls))
    assert rows[0]["status"] == "no_text" and urls == [PCAP.format("PLACSP-1")]


# --- Plataformas autonomicas ---

def catalan_terms(tender_id):
    return {"documents": [{"kind": "pcap", "name": "PCAP.pdf",
                           "url": f"https://contractaciopublica.cat/portal-api/descarrega-document/{tender_id}/A1"}]}


def test_a_pliego_in_the_catalan_platform_is_a_candidate_and_is_read():
    add_tender("PLACSP-AG-1", terms=catalan_terms("1"))
    rows, errors = run()
    assert [row["tender_id"] for row in rows] == ["PLACSP-AG-1"] and errors == []


def test_outside_the_visiting_hours_the_pliego_waits_and_the_next_one_is_read():
    """No es un fallo: no se pide nada a la plataforma, no hay aviso, y otro dia se lee."""
    add_tender("PLACSP-AG-1", terms=catalan_terms("1"), deadline="2027-01-10")
    add_tender("PLACSP-2", deadline="2027-01-20")
    seen = []
    rows, errors = run(now=MIDDAY, download=downloader(seen=seen))
    assert [row["tender_id"] for row in rows] == ["PLACSP-2"] and errors == []
    assert seen == [PCAP.format("PLACSP-2")]
    assert ids(candidates())[0] == "PLACSP-AG-1"
