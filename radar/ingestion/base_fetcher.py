"""
Clase base para todos los conectores de datos del pipeline.
Define el comportamiento común: reintentos, timeouts y logging.
"""
import time
import requests
from abc import ABC, abstractmethod
from loguru import logger


class BaseFetcher(ABC):
    """
    Clase base abstracta para todos los conectores.
    ABC = Abstract Base Class: una plantilla que no se usa directamente,
    sino que otros conectores la heredan y completan.
    """

    def __init__(self, source_name: str, timeout: int = 30, max_retries: int = 3):
        self.source_name = source_name
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "AIEnergyPipeline/0.1 (educational project)"
        })
        logger.debug(f"Fetcher iniciado para fuente: {self.source_name}")

    def fetch_with_retry(self, url: str) -> requests.Response | None:
        """
        Descarga una URL con reintentos automáticos si falla.
        Espera 2 segundos entre cada intento para no saturar el servidor.
        """
        for attempt in range(1, self.max_retries + 1):
            try:
                logger.info(f"[{self.source_name}] Intento {attempt}/{self.max_retries} -> {url}")
                response = self.session.get(url, timeout=self.timeout)
                response.raise_for_status()
                logger.info(f"[{self.source_name}] Descarga exitosa — {len(response.content)} bytes")
                return response

            except requests.exceptions.Timeout:
                logger.warning(f"[{self.source_name}] Timeout en intento {attempt}")
            except requests.exceptions.HTTPError as e:
                logger.error(f"[{self.source_name}] Error HTTP: {e}")
                break
            except requests.exceptions.ConnectionError:
                logger.warning(f"[{self.source_name}] Sin conexión en intento {attempt}")

            if attempt < self.max_retries:
                logger.debug(f"Esperando 2 segundos antes del siguiente intento...")
                time.sleep(2)

        logger.error(f"[{self.source_name}] Fallaron todos los intentos para: {url}")
        return None

    @abstractmethod
    def fetch(self) -> list[dict]:
        """
        Método que cada conector específico DEBE implementar.
        Debe devolver una lista de licitaciones en formato diccionario.
        """
        pass
