"""
Tests para el módulo de ingesta.
"""
import pytest
from radar.ingestion.base_fetcher import BaseFetcher


def test_base_fetcher_is_abstract():
    """Verifica que BaseFetcher no se puede instanciar directamente."""
    with pytest.raises(TypeError):
        BaseFetcher("test")


# --- Descarga de ficheros (get_bytes) ---

import requests


class DummyFetcher(BaseFetcher):
    def fetch(self):
        return []


class FakeResponse:
    def __init__(self, status=200, chunks=(b"abc", b"def"), fail_mid_stream=False):
        self.status_code = status
        self._chunks = chunks
        self._fail = fail_mid_stream
        self.closed = False

    def iter_content(self, chunk_size=None):
        for chunk in self._chunks:
            yield chunk
        if self._fail:
            raise requests.exceptions.ChunkedEncodingError("corte")

    def close(self):
        self.closed = True


def fetcher_with(responses):
    """Conector cuya sesion devuelve, en orden, esas respuestas (o lanza esas excepciones)."""
    fetcher = DummyFetcher("test", max_retries=3, sleep=lambda seconds: None)
    queue = list(responses)
    calls = []

    def fake_get(url, timeout=None, stream=None):
        calls.append(url)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    fetcher.session.get = fake_get
    return fetcher, calls


def test_get_bytes_returns_the_whole_body():
    fetcher, calls = fetcher_with([FakeResponse()])
    assert fetcher.get_bytes("https://example.test/f.atom", max_bytes=100) == b"abcdef"
    assert len(calls) == 1


def test_get_bytes_retries_what_can_fix_itself():
    fetcher, calls = fetcher_with([
        FakeResponse(status=503), requests.exceptions.ConnectionError(), FakeResponse(),
    ])
    assert fetcher.get_bytes("https://example.test/f.atom", max_bytes=100) == b"abcdef"
    assert len(calls) == 3


def test_get_bytes_retries_a_download_cut_in_the_middle():
    fetcher, calls = fetcher_with([FakeResponse(fail_mid_stream=True), FakeResponse()])
    assert fetcher.get_bytes("https://example.test/f.atom", max_bytes=100) == b"abcdef"
    assert len(calls) == 2


def test_get_bytes_does_not_retry_a_client_error():
    fetcher, calls = fetcher_with([FakeResponse(status=404), FakeResponse()])
    assert fetcher.get_bytes("https://example.test/f.atom", max_bytes=100) is None
    assert len(calls) == 1


def test_get_bytes_gives_up_after_max_retries():
    fetcher, calls = fetcher_with([FakeResponse(status=500)] * 3)
    assert fetcher.get_bytes("https://example.test/f.atom", max_bytes=100) is None
    assert len(calls) == 3


def test_get_bytes_stops_at_the_size_limit_and_does_not_retry():
    """Un fichero mayor que el limite no se guarda en memoria ni se vuelve a pedir."""
    response = FakeResponse(chunks=(b"x" * 60, b"x" * 60, b"x" * 60))
    fetcher, calls = fetcher_with([response, FakeResponse()])
    assert fetcher.get_bytes("https://example.test/f.atom", max_bytes=100) is None
    assert len(calls) == 1 and response.closed


# --- Principio de un fichero (get_head) ---

def test_get_head_returns_only_the_first_bytes_and_closes_the_connection():
    """El principio basta para saber que fichero viene despues: no se baja el resto."""
    response = FakeResponse(chunks=(b"abc", b"def", b"ghi"))
    fetcher, calls = fetcher_with([response])
    assert fetcher.get_head("https://example.test/f.atom", size=4) == b"abcd"
    assert len(calls) == 1 and response.closed


def test_get_head_of_a_short_file_is_the_whole_file():
    fetcher, _ = fetcher_with([FakeResponse()])
    assert fetcher.get_head("https://example.test/f.atom", size=100) == b"abcdef"


@pytest.mark.parametrize("answer", [
    FakeResponse(status=503),
    FakeResponse(status=404),
    FakeResponse(fail_mid_stream=True, chunks=(b"abc",)),
    requests.exceptions.ConnectionError(),
    requests.exceptions.Timeout(),
])
def test_get_head_gives_nothing_when_it_fails_and_does_not_retry(answer):
    """Es un atajo: si falla, el fichero entero se baja igual y dice lo mismo."""
    fetcher, calls = fetcher_with([answer, FakeResponse()])
    assert fetcher.get_head("https://example.test/f.atom", size=100) is None
    assert len(calls) == 1
