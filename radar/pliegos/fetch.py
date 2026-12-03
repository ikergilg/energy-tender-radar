"""
Descarga de un pliego desde la Plataforma de Contratacion del Sector Publico.

La direccion del documento viene dentro de un dato publicado por terceros.
Por eso la descarga es estrecha: solo https, solo los servidores de la
plataforma (tambien despues de una redireccion) y con un tope de tamano.
El documento se guarda en memoria y de el solo se saca texto.
"""
from urllib.parse import urljoin, urlsplit

import requests

ALLOWED_HOSTS = ("contrataciondelestado.es", "contrataciondelsectorpublico.gob.es")
# Los pliegos vistos pesan de 0,5 a 2 MB. Uno de mas de 15 MB lleva planos escaneados
MAX_BYTES = 15 * 1024 * 1024
MAX_REDIRECTS = 3
TIMEOUT_SECONDS = 60
CHUNK = 64 * 1024
USER_AGENT = "energy-tender-radar"


class DownloadError(Exception):
    """El pliego no se ha podido descargar. Se intenta otra vez en la ejecucion siguiente."""


def allowed(url) -> bool:
    """True si la direccion es https y de un servidor de la plataforma."""
    if not isinstance(url, str) or not url:
        return False
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    if parts.scheme != "https" or parts.username or parts.password:
        return False
    return any(host == name or host.endswith("." + name) for name in ALLOWED_HOSTS)


def download_pliego(url, session=None, max_bytes: int = MAX_BYTES) -> bytes:
    """
    Devuelve los bytes del documento. Lanza DownloadError si la direccion no
    es de la plataforma, si la descarga falla, si pesa mas de max_bytes o si
    la respuesta es una pagina web en vez del documento.
    """
    session = session or requests.Session()
    for _ in range(MAX_REDIRECTS + 1):
        if not allowed(url):
            raise DownloadError("la direccion del pliego no es de la plataforma de contratacion")
        try:
            # Las redirecciones se siguen aqui, una a una: cada salto pasa el mismo filtro
            response = session.get(url, stream=True, timeout=TIMEOUT_SECONDS, allow_redirects=False,
                                   headers={"User-Agent": USER_AGENT})
        except requests.RequestException as error:
            raise DownloadError(f"fallo de red: {error}") from error
        try:
            if response.status_code in (301, 302, 303, 307, 308):
                url = urljoin(url, response.headers.get("Location") or "")
                continue
            if response.status_code != 200:
                raise DownloadError(f"el servidor contesta {response.status_code}")
            body = bytearray()
            try:
                for chunk in response.iter_content(CHUNK):
                    body.extend(chunk)
                    if len(body) > max_bytes:
                        raise DownloadError(f"el documento pesa mas de {max_bytes // (1024 * 1024)} MB")
            except requests.RequestException as error:
                raise DownloadError(f"la descarga se ha cortado: {error}") from error
        finally:
            response.close()
        if not body:
            raise DownloadError("el servidor contesta sin contenido")
        if bytes(body[:200]).lstrip().startswith(b"<"):
            # 200 con una pagina de error o de inicio de sesion: no es el documento
            raise DownloadError("el servidor contesta con una pagina web, no con el documento")
        return bytes(body)
    raise DownloadError("demasiadas redirecciones")
