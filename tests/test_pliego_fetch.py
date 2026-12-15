"""
Tests de la descarga de un pliego. No salen a la red: la sesion es falsa.

La direccion del pliego viene de un dato publicado por terceros. Por eso la
descarga solo acepta los servidores de las plataformas oficiales que estan en
la lista, por https, y pone un tope al tamano.
"""
from datetime import datetime, timezone

import pytest
import requests

from radar.pliegos.fetch import TIMEOUT_SECONDS, DownloadError, allowed, download_pliego, open_now

URL = "https://contrataciondelestado.es/FileSystem/servlet/GetDocumentByIdServlet?DocumentIdParam=abc&cifrado=x"
PDF = b"%PDF-1.7\n" + b"x" * 2000


class FakeResponse:
    def __init__(self, status=200, body=b"", headers=None):
        self.status_code = status
        self.body = body
        self.headers = headers or {}
        self.closed = False

    def iter_content(self, chunk_size):
        for start in range(0, len(self.body), chunk_size):
            yield self.body[start:start + chunk_size]

    def close(self):
        self.closed = True


class FakeSession:
    """Contesta a cada direccion con la respuesta que se le ha dado."""
    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        answer = self.answers[url]
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_downloads_a_pdf_from_the_platform():
    session = FakeSession({URL: FakeResponse(body=PDF)})
    assert download_pliego(URL, session=session) == PDF


def test_the_request_has_a_timeout_and_does_not_follow_redirects_on_its_own():
    session = FakeSession({URL: FakeResponse(body=PDF)})
    download_pliego(URL, session=session)
    _, kwargs = session.calls[0]
    assert kwargs["timeout"] > 0 and kwargs["allow_redirects"] is False and kwargs["stream"] is True


@pytest.mark.parametrize("url", [
    "https://example.com/pliego.pdf",
    "https://contrataciondelestado.es.example.com/pliego.pdf",
    "https://falsocontrataciondelestado.es/pliego.pdf",
    "http://contrataciondelestado.es/pliego.pdf",
    "file:///C:/Users/secreto.pdf",
    "https://contrataciondelestado.es@example.com/pliego.pdf",
    "",
    None,
])
def test_other_servers_and_other_protocols_are_refused_without_a_request(url):
    session = FakeSession({})
    assert not allowed(url)
    with pytest.raises(DownloadError):
        download_pliego(url, session=session)
    assert session.calls == []


@pytest.mark.parametrize("url", [
    URL,
    "https://www.contrataciondelestado.es/a.pdf",
    "https://contrataciondelsectorpublico.gob.es/a.pdf",
])
def test_the_servers_of_the_platform_are_allowed(url):
    assert allowed(url)


def test_a_redirect_inside_the_platform_is_followed():
    target = "https://www.contrataciondelestado.es/docs/pliego.pdf"
    session = FakeSession({
        URL: FakeResponse(status=302, headers={"Location": "//www.contrataciondelestado.es/docs/pliego.pdf"}),
        target: FakeResponse(body=PDF),
    })
    assert download_pliego(URL, session=session) == PDF


def test_a_redirect_to_another_server_is_refused():
    session = FakeSession({URL: FakeResponse(status=302, headers={"Location": "https://example.com/x.pdf"})})
    with pytest.raises(DownloadError):
        download_pliego(URL, session=session)
    assert len(session.calls) == 1


def test_a_chain_of_redirects_has_an_end():
    session = FakeSession({URL: FakeResponse(status=302, headers={"Location": URL})})
    with pytest.raises(DownloadError):
        download_pliego(URL, session=session)
    assert len(session.calls) <= 5


@pytest.mark.parametrize("status", [404, 500, 403])
def test_an_error_status_is_a_failed_download(status):
    session = FakeSession({URL: FakeResponse(status=status, body=b"no")})
    with pytest.raises(DownloadError):
        download_pliego(URL, session=session)


def test_a_document_over_the_size_limit_is_not_kept():
    response = FakeResponse(body=b"%PDF" + b"x" * 5000)
    with pytest.raises(DownloadError):
        download_pliego(URL, session=FakeSession({URL: response}), max_bytes=1000)
    assert response.closed


def test_a_web_page_instead_of_the_document_is_a_failed_download():
    """La plataforma a veces contesta 200 con una pagina de error: se reintenta otro dia."""
    session = FakeSession({URL: FakeResponse(body=b"  \n<!DOCTYPE html><html><body>Error</body></html>")})
    with pytest.raises(DownloadError):
        download_pliego(URL, session=session)


def test_a_document_that_is_not_a_pdf_is_returned_as_it_is():
    """Un Word o un ZIP no es un fallo de red. Quien lo recibe decide que no se puede leer."""
    body = b"PK\x03\x04" + b"x" * 100
    assert download_pliego(URL, session=FakeSession({URL: FakeResponse(body=body)})) == body


def test_an_empty_answer_is_a_failed_download():
    with pytest.raises(DownloadError):
        download_pliego(URL, session=FakeSession({URL: FakeResponse(body=b"")}))


def test_a_network_error_is_a_failed_download():
    session = FakeSession({URL: requests.ConnectionError("sin red")})
    with pytest.raises(DownloadError):
        download_pliego(URL, session=session)


# --- Plataformas autonomicas ---

CATALONIA = "https://contractaciopublica.cat/portal-api/descarrega-document/302859878/1F9E110E0A8C6C1A16AE0C6FEF14E3C4"
EUSKADI = ("https://www.contratacion.euskadi.eus/ac70cPublicidadWar/downloadDokusiREST/"
           "descargaFicheroPublicadoPorIdFichero?idFichero=14074524&R01HNoPortal=true")
MADRID = "https://contratos-publicos.comunidad.madrid/sites/default/files/PCON/2026-12/2025_018_3_pcap_fdo_cs.pdf"


@pytest.mark.parametrize("url", [CATALONIA, EUSKADI])
def test_the_regional_platforms_that_let_robots_in_are_allowed(url):
    assert allowed(url)
    assert download_pliego(url, session=FakeSession({url: FakeResponse(body=PDF)})) == PDF


def test_the_platform_of_madrid_is_left_out_because_its_robots_file_says_no():
    """robots.txt del 15/12/2026: "Disallow: /sites/default/files/PCON/*", la carpeta de los pliegos."""
    assert not allowed(MADRID)


@pytest.mark.parametrize("url", [
    "https://contractaciopublica.cat.example.com/x.pdf",
    "https://falsacontractaciopublica.cat/x.pdf",
    "http://contractaciopublica.cat/x.pdf",
    "https://www.euskadi.eus/x.pdf",
])
def test_a_lookalike_of_a_regional_platform_is_refused(url):
    assert not allowed(url)


def test_a_redirect_from_a_regional_platform_to_another_site_is_refused():
    session = FakeSession({CATALONIA: FakeResponse(status=302, headers={"Location": "https://example.com/x.pdf"})})
    with pytest.raises(DownloadError):
        download_pliego(CATALONIA, session=session)
    assert len(session.calls) == 1


@pytest.mark.parametrize("hour, is_open", [(18, True), (23, True), (0, True), (6, True), (7, False), (12, False), (17, False)])
def test_the_visiting_hours_of_the_catalan_platform_are_respected(hour, is_open):
    """Su robots.txt pide las visitas automaticas de 18:00 a 07:00 (UTC)."""
    now = datetime(2026, 12, 15, hour, 30, tzinfo=timezone.utc)
    assert open_now(CATALONIA, now) is is_open
    assert open_now(EUSKADI, now) and open_now(URL, now)


def test_the_timeout_leaves_room_for_a_slow_platform():
    # Medido el 15/12/2026: la de Euskadi tarda 53 segundos en empezar a contestar
    assert TIMEOUT_SECONDS >= 100
