"""
Clase base para todos los conectores de datos del pipeline.
Define el comportamiento comun: sesion HTTP, reintentos y registro de errores.
"""
import time
from abc import ABC, abstractmethod
from collections.abc import Callable

import requests
from loguru import logger


class BaseFetcher(ABC):
    """
    Plantilla de un conector. No se usa directamente: cada fuente
    (TED hoy, otras despues) la hereda e implementa fetch().
    """

    def __init__(
        self,
        source_name: str,
        timeout: int = 30,
        max_retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.source_name = source_name
        self.timeout = timeout
        self.max_retries = max_retries
        # sleep se recibe como parametro para que los tests no esperen de verdad
        self._sleep = sleep
        # Fallos que no impiden terminar pero dejan la descarga incompleta
        self.errors: list[str] = []
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "energy-tender-radar/0.2"})
        logger.debug(f"Fetcher iniciado para fuente: {self.source_name}")

    def post_json(self, url: str, body: dict) -> dict | None:
        """
        Envia body como JSON y devuelve la respuesta ya convertida.
        Devuelve None si no hay respuesta util. Nunca lanza excepcion.

        Reintenta lo que puede arreglarse solo: timeout, corte de red, 429,
        errores 5xx y un cuerpo que no es JSON (pagina de mantenimiento).
        No reintenta el resto de errores 4xx: la peticion esta mal y
        repetirla daria el mismo error.
        Espera 1, 2, 4... segundos entre intentos para no insistir sobre
        un servidor que ya esta saturado.
        """
        for attempt in range(1, self.max_retries + 1):
            reason = self._try_post(url, body)
            if isinstance(reason, dict):
                return reason
            if reason is None:
                return None

            logger.warning(
                f"[{self.source_name}] Intento {attempt}/{self.max_retries} fallido: {reason}"
            )
            if attempt < self.max_retries:
                self._sleep(2 ** (attempt - 1))

        logger.error(f"[{self.source_name}] Sin respuesta tras {self.max_retries} intentos: {url}")
        return None

    def _try_post(self, url: str, body: dict) -> dict | str | None:
        """
        Un intento. Devuelve el JSON si va bien, un texto con el motivo si
        merece reintento, o None si el error es definitivo.
        """
        try:
            response = self.session.post(
                url, json=body, timeout=self.timeout,
                headers={"Content-Type": "application/json"},
            )
        except requests.exceptions.Timeout:
            return "timeout"
        except requests.exceptions.ConnectionError:
            return "sin conexion"

        status = response.status_code
        if status == 429 or status >= 500:
            return f"HTTP {status}"
        if status >= 400:
            logger.error(f"[{self.source_name}] HTTP {status}, no se reintenta: {response.text[:300]}")
            return None

        try:
            data = response.json()
        except ValueError:
            return "la respuesta no es JSON"
        return data if isinstance(data, dict) else "la respuesta no es un objeto JSON"

    def get_bytes(self, url: str, max_bytes: int) -> bytes | None:
        """
        Descarga un fichero y devuelve su contenido. Devuelve None si no hay
        respuesta util. Nunca lanza excepcion.

        Reintenta lo mismo que post_json, y tambien una descarga cortada a medias.
        Un fichero mayor que max_bytes no se reintenta: la descarga se corta en
        cuanto pasa del limite, para no llenar la memoria con algo que no es
        lo esperado.
        """
        for attempt in range(1, self.max_retries + 1):
            reason = self._try_get(url, max_bytes)
            if isinstance(reason, bytes):
                return reason
            if reason is None:
                return None

            logger.warning(
                f"[{self.source_name}] Intento {attempt}/{self.max_retries} fallido: {reason}"
            )
            if attempt < self.max_retries:
                self._sleep(2 ** (attempt - 1))

        logger.error(f"[{self.source_name}] Sin respuesta tras {self.max_retries} intentos: {url}")
        return None

    def _try_get(self, url: str, max_bytes: int) -> bytes | str | None:
        """
        Un intento. Devuelve el contenido si va bien, un texto con el motivo si
        merece reintento, o None si el error es definitivo.
        """
        try:
            response = self.session.get(url, timeout=self.timeout, stream=True)
        except requests.exceptions.Timeout:
            return "timeout"
        except requests.exceptions.ConnectionError:
            return "sin conexion"

        try:
            status = response.status_code
            if status == 429 or status >= 500:
                return f"HTTP {status}"
            if status >= 400:
                logger.error(f"[{self.source_name}] HTTP {status}, no se reintenta: {url}")
                return None

            chunks, size = [], 0
            try:
                for chunk in response.iter_content(chunk_size=1 << 16):
                    size += len(chunk)
                    if size > max_bytes:
                        logger.error(
                            f"[{self.source_name}] El fichero pasa de {max_bytes} bytes, "
                            f"no se descarga: {url}"
                        )
                        return None
                    chunks.append(chunk)
            except requests.exceptions.RequestException:
                return "descarga cortada"
            return b"".join(chunks)
        finally:
            response.close()

    def get_head(self, url: str, size: int) -> bytes | None:
        """
        Los primeros size bytes de un fichero, sin descargar el resto. Devuelve
        None si no hay respuesta util. Nunca lanza excepcion.

        Es un atajo y no se reintenta: quien lo usa tiene que poder seguir sin el.
        La conexion se cierra al terminar, con el resto del fichero sin leer.
        """
        try:
            response = self.session.get(url, timeout=self.timeout, stream=True)
        except requests.exceptions.RequestException:
            return None

        try:
            if response.status_code != 200:
                return None
            data = b""
            # Un trozo puede llegar mas corto que lo pedido: se juntan hasta tener bastante
            for chunk in response.iter_content(chunk_size=size):
                data += chunk
                if len(data) >= size:
                    break
            return data[:size]
        except requests.exceptions.RequestException:
            return None
        finally:
            response.close()

    @abstractmethod
    def fetch(self) -> list[dict]:
        """
        Metodo que cada conector DEBE implementar.
        Devuelve una lista de licitaciones en formato diccionario.
        """
