"""
Red de seguridad de toda la bateria: ningun test sale a la red.

Los tests usan conectores falsos o ficheros de tests/fixtures. Si un test
olvida sustituir un conector, la peticion falla aqui con un mensaje claro
en vez de llamar a TED, a PLACSP o al BCE.
"""
import pytest
import requests


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(self, method, url, *args, **kwargs):
        raise AssertionError(f"Un test ha intentado salir a la red: {method} {url}")

    monkeypatch.setattr(requests.sessions.Session, "request", blocked)
