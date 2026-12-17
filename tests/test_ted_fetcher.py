"""
Tests para el conector TED API.
"""
import pytest
import requests
from radar.ingestion.ted_fetcher import TedFetcher


def test_ted_fetcher_instantiation():
    """Verifica que TedFetcher se instancia correctamente."""
    fetcher = TedFetcher()
    assert fetcher.source_name == "TED-Europa-API"
    assert fetcher.max_pages == 20
    assert fetcher.timeout == 30


def test_ted_fetcher_custom_pages():
    """Verifica que max_pages se puede personalizar."""
    fetcher = TedFetcher(max_pages=1)
    assert fetcher.max_pages == 1


def test_extract_notice_standard():
    """Verifica extraccion de un notice con formato estandar."""
    fetcher = TedFetcher()
    mock_notice = {
        "ND": "123456-2025",
        "TI": {"ENG": "Solar Energy Installation Project"},
        "PC": ["09331200", "45315100"],
        "PD": "2025-01-15",
        "AU": "Ministry of Energy Spain",
        "CY": "ES",
    }
    result = fetcher._extract_notice(mock_notice)
    assert result is not None
    assert result["id"] == "123456-2025"
    assert result["title"] == "Solar Energy Installation Project"
    assert result["country"] == "ES"
    assert result["source"] == "TED-Europa"
    assert "fetched_at" in result


def test_extract_notice_missing_fields():
    """Verifica que un notice con campos vacios no rompe el programa."""
    fetcher = TedFetcher()
    result = fetcher._extract_notice({})
    assert result is not None
    assert result["id"] == ""
    assert result["title"] == "Sin titulo"


def test_search_body_sorts_newest_first():
    """Mas recientes primero. El numero de publicacion es unico: el orden no cambia."""
    body = TedFetcher._build_search_body()
    assert body["query"].endswith("SORT BY publication-number DESC")


def test_search_body_requests_100_per_page():
    """Sin limit la API devuelve solo 10 avisos por pagina."""
    body = TedFetcher._build_search_body()
    assert body["limit"] == 100


def test_search_body_page_size_is_configurable():
    body = TedFetcher._build_search_body(page_size=25)
    assert body["limit"] == 25


def test_fetch_sends_page_size_in_every_request(monkeypatch):
    fetcher = TedFetcher(max_pages=2, page_size=50)
    bodies = []

    def fake_post(body):
        bodies.append(body)
        # Paginas completas: una pagina incompleta seria la ultima
        notices = [{"ND": f"{len(bodies)}{i:02d}-2026"} for i in range(50)]
        return {"notices": notices, "iterationNextToken": "next"}

    monkeypatch.setattr(fetcher, "_post_request", fake_post)

    tenders = fetcher.fetch()

    assert [b["limit"] for b in bodies] == [50, 50]
    assert len(tenders) == 100


def test_search_body_requests_deadline_budget_description():
    body = TedFetcher._build_search_body()
    for field in ("deadline-receipt-tender-date-lot", "estimated-value-proc",
                  "estimated-value-cur-proc", "description-proc"):
        assert field in body["fields"]


def test_extract_notice_deadline_takes_earliest_lot():
    fetcher = TedFetcher()
    notice = {"ND": "1-2026", "deadline-receipt-tender-date-lot": [
        "2026-11-19+01:00", "2026-11-16+02:00"]}
    assert fetcher._extract_notice(notice)["deadline"] == "2026-11-16+02:00"


def test_extract_notice_budget_is_a_number_and_currency_goes_apart():
    fetcher = TedFetcher()
    notice = {"ND": "1-2026", "estimated-value-proc": "12900000",
              "estimated-value-cur-proc": "CZK"}
    result = fetcher._extract_notice(notice)
    assert result["budget"] == 12900000.0
    assert isinstance(result["budget"], float)
    assert result["currency"] == "CZK"


def test_extract_notice_budget_that_is_not_a_number_is_none():
    fetcher = TedFetcher()
    notice = {"ND": "1-2026", "estimated-value-proc": "n/a"}
    assert fetcher._extract_notice(notice)["budget"] is None


def test_extract_notice_description_prefers_spanish():
    fetcher = TedFetcher()
    notice = {"ND": "1-2026", "description-proc": {
        "eng": "Supply of electricity", "spa": "Suministro de electricidad"}}
    assert fetcher._extract_notice(notice)["description"] == "Suministro de electricidad"


def test_extract_notice_description_falls_back_to_english():
    fetcher = TedFetcher()
    notice = {"ND": "1-2026", "description-proc": {
        "ces": "Predmetem zakazky...", "eng": "Supply of electricity"}}
    assert fetcher._extract_notice(notice)["description"] == "Supply of electricity"


def test_extract_notice_description_falls_back_to_first_language():
    fetcher = TedFetcher()
    notice = {"ND": "1-2026", "description-proc": {
        "ces": "Predmetem zakazky...", "pol": "Dostawa energii"}}
    assert fetcher._extract_notice(notice)["description"] == "Predmetem zakazky..."


def test_extract_notice_title_still_prefers_english():
    fetcher = TedFetcher()
    notice = {"ND": "1-2026", "TI": {"spa": "Suministro", "eng": "Supply"}}
    assert fetcher._extract_notice(notice)["title"] == "Supply"


def test_extract_notice_removes_repeated_cpv_keeping_order():
    """TED repite el CPV una vez por lote."""
    fetcher = TedFetcher()
    notice = {"ND": "1-2026", "PC": ["09310000", "45315100", "09310000", "09310000"]}
    assert fetcher._extract_notice(notice)["cpv_codes"] == ["09310000", "45315100"]


def test_extract_notice_without_new_fields_leaves_them_empty():
    fetcher = TedFetcher()
    result = fetcher._extract_notice({"ND": "1-2026"})
    assert result["deadline"] == ""
    assert result["budget"] is None
    assert result["currency"] == ""
    assert result["description"] == ""


# --- Reintentos de la peticion a TED ---

class FakeResponse:
    def __init__(self, status=200, payload=None, bad_json=False):
        self.status_code, self._payload, self._bad_json = status, payload, bad_json
        self.text = "<html>mantenimiento</html>" if bad_json else ""

    def json(self):
        if self._bad_json:
            raise ValueError("no es JSON")
        return self._payload


class FakeSession:
    """Devuelve o lanza, en orden, cada elemento de outcomes."""
    def __init__(self, outcomes):
        self.outcomes, self.calls, self.headers = list(outcomes), 0, {}

    def post(self, url, **kwargs):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def fetcher_with(outcomes):
    sleeps = []
    fetcher = TedFetcher(max_pages=1, sleep=sleeps.append)
    fetcher.session = FakeSession(outcomes)
    return fetcher, sleeps


def test_post_retries_then_succeeds():
    fetcher, sleeps = fetcher_with(
        [requests.Timeout(), FakeResponse(503), FakeResponse(200, {"notices": []})])
    assert fetcher.post_json(fetcher.API_URL, {}) == {"notices": []}
    assert sleeps == [1, 2]


def test_post_retries_rate_limit():
    fetcher, sleeps = fetcher_with([FakeResponse(429), FakeResponse(200, {"notices": []})])
    assert fetcher.post_json(fetcher.API_URL, {}) == {"notices": []}
    assert sleeps == [1]


def test_post_does_not_retry_a_client_error():
    fetcher, sleeps = fetcher_with([FakeResponse(400)])
    assert fetcher.post_json(fetcher.API_URL, {}) is None
    assert fetcher.session.calls == 1 and sleeps == []


def test_post_gives_up_after_max_retries():
    fetcher, sleeps = fetcher_with([requests.ConnectionError()] * 3)
    assert fetcher.post_json(fetcher.API_URL, {}) is None
    assert fetcher.session.calls == 3 and sleeps == [1, 2]


def test_post_html_body_is_a_controlled_failure():
    fetcher, _ = fetcher_with([FakeResponse(200, bad_json=True)] * 3)
    assert fetcher.post_json(fetcher.API_URL, {}) is None


def test_failed_page_is_reported_and_earlier_pages_are_kept(monkeypatch):
    fetcher = TedFetcher(max_pages=3, page_size=1)
    pages = [{"notices": [{"ND": "1-2026", "TI": {"eng": "A"}}], "iterationNextToken": "t"}, None]
    monkeypatch.setattr(fetcher, "_post_request", lambda body: pages.pop(0))
    tenders = fetcher.fetch()
    assert [t["id"] for t in tenders] == ["1-2026"]
    assert len(fetcher.errors) == 1 and "2" in fetcher.errors[0]


# --- Solo licitaciones abiertas, con su tipo de aviso ---

from datetime import date


def test_search_body_asks_only_for_open_competitions():
    query = TedFetcher._build_search_body(today=date(2026, 11, 30))["query"]
    assert "form-type=competition" in query
    assert "deadline-receipt-tender-date-lot>=20261130" in query
    assert query.endswith("SORT BY publication-number DESC")


def test_search_body_requests_notice_type_fields():
    fields = TedFetcher._build_search_body()["fields"]
    assert {"form-type", "notice-type", "contract-nature"} <= set(fields)


def test_extract_notice_keeps_notice_type():
    notice = {"ND": "1-2026", "form-type": "competition", "notice-type": "cn-standard",
              "contract-nature": ["works", "supplies", "works"]}
    tender = TedFetcher()._extract_notice(notice)
    assert tender["form_type"] == "competition"
    assert tender["notice_type"] == "cn-standard"
    assert tender["contract_nature"] == "supplies,works"


def test_extract_notice_without_notice_type_leaves_it_empty():
    tender = TedFetcher()._extract_notice({"ND": "1-2026"})
    assert (tender["form_type"], tender["notice_type"], tender["contract_nature"]) == ("", "", "")


def test_default_download_covers_twenty_pages():
    assert TedFetcher().max_pages == 20


# --- Fin de la paginacion ---

def test_fetch_stops_at_a_short_page_even_if_ted_sends_a_token(monkeypatch):
    # TED sigue enviando token tras la ultima pagina y vuelve a empezar desde el principio
    fetcher = TedFetcher(max_pages=5, page_size=2)
    pages = [
        {"notices": [{"ND": "1-2026"}, {"ND": "2-2026"}], "iterationNextToken": "t"},
        {"notices": [{"ND": "3-2026"}], "iterationNextToken": "t"},
        {"notices": [{"ND": "1-2026"}, {"ND": "2-2026"}], "iterationNextToken": "t"},
    ]
    calls = []

    def fake_post(body):
        calls.append(body)
        return pages[len(calls) - 1]

    monkeypatch.setattr(fetcher, "_post_request", fake_post)
    tenders = fetcher.fetch()
    assert sorted(t["id"] for t in tenders) == ["1-2026", "2-2026", "3-2026"]
    assert len(calls) == 2


def test_fetch_stops_at_an_empty_page(monkeypatch):
    fetcher = TedFetcher(max_pages=5, page_size=2)
    pages = [
        {"notices": [{"ND": "1-2026"}, {"ND": "2-2026"}], "iterationNextToken": "t"},
        {"notices": [], "iterationNextToken": "t"},
        {"notices": [{"ND": "1-2026"}, {"ND": "2-2026"}], "iterationNextToken": "t"},
    ]
    calls = []

    def fake_post(body):
        calls.append(body)
        return pages[len(calls) - 1]

    monkeypatch.setattr(fetcher, "_post_request", fake_post)
    assert len(fetcher.fetch()) == 2 and len(calls) == 2


def test_procedure_identifier_is_requested_and_kept():
    """Es la clave para saber si una licitacion de PLACSP es la misma que una de TED."""
    assert "procedure-identifier" in TedFetcher._build_search_body()["fields"]
    notice = {"ND": "776749-2026", "procedure-identifier": "3087d549-becd-4d8d-8282-ab0c6b2e8a0a"}
    assert TedFetcher()._extract_notice(notice)["procedure_id"] == "3087d549-becd-4d8d-8282-ab0c6b2e8a0a"
    assert TedFetcher()._extract_notice({"ND": "1-2026"})["procedure_id"] == ""


def test_the_mark_of_a_corrected_notice_is_requested_and_kept():
    # TED publica la correccion como un anuncio nuevo, con la referencia del que corrige
    assert "change-notice-version-identifier" in TedFetcher._build_search_body()["fields"]
    notice = {"ND": "873544-2026", "change-notice-version-identifier": "802279-2026"}
    assert TedFetcher()._extract_notice(notice)["corrects"] == "802279-2026"
    assert TedFetcher()._extract_notice({"ND": "802279-2026"})["corrects"] == ""
