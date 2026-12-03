"""
Tests de la descarga de un pliego. No salen a la red: la sesion es falsa.

La direccion del pliego viene de un dato publicado por terceros. Por eso la
descarga solo acepta los servidores de la Plataforma de Contratacion, por
https, y pone un tope al tamano.
"""
import pytest
import requests

from radar.pliegos.fetch import DownloadError, allowed, download_pliego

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
