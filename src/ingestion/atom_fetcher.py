"""
Conector especializado para leer feeds ATOM de licitaciones públicas.
Fuente: Plataforma de Contratación del Sector Público (España).
"""
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from loguru import logger
from src.ingestion.base_fetcher import BaseFetcher


# Espacios de nombres XML del feed ATOM de TED
ATOM_NS = "http://www.w3.org/2005/Atom"


class AtomFetcher(BaseFetcher):
    """
    Conector para el feed ATOM de TED (Tenders Electronic Daily).
    TED es el diario oficial de licitaciones de la Union Europea.
    Feed publico, sin autenticacion, actualizado diariamente.
    Filtramos por CPV 09 (energia) y 45 (construccion/instalacion).
    """

    FEED_URL = (
        "https://ted.europa.eu/api/v3.0/notices/search/rss?"
        "q=PC%3D09*+OR+PC%3D45315*+OR+PC%3D71314*"
        "&scope=3&fields=BS,ND,DT,OC,AU&pageSize=50&page=1"
    )

    def __init__(self):
        super().__init__(source_name="TED-Europa-Energia")

    def fetch(self) -> list[dict]:
        """
        Descarga el feed RSS/ATOM de TED y extrae licitaciones energeticas.
        """
        logger.info("Iniciando descarga del feed TED (licitaciones energeticas EU)...")
        response = self.fetch_with_retry(self.FEED_URL)

        if response is None:
            logger.error("No se pudo descargar el feed TED. Devolviendo lista vacia.")
            return []

        return self._parse_feed(response.text)

    def _parse_feed(self, xml_text: str) -> list[dict]:
        """
        Convierte el XML/RSS crudo en una lista de diccionarios Python.
        Compatible con formato RSS 2.0 y ATOM.
        """
        tenders = []

        try:
            root = ET.fromstring(xml_text)

            # TED usa RSS 2.0: los items estan en channel/item
            items = root.findall(".//item")

            # Si no hay items RSS, intentar formato ATOM
            if not items:
                items = root.findall(f"{{{ATOM_NS}}}entry")
                logger.debug("Formato ATOM detectado")
            else:
                logger.debug("Formato RSS 2.0 detectado")

            logger.info(f"Entradas encontradas en el feed: {len(items)}")

            for item in items:
                tender = self._extract_entry(item)
                if tender:
                    tenders.append(tender)

            logger.info(f"Licitaciones extraidas correctamente: {len(tenders)}")

        except ET.ParseError as e:
            logger.error(f"Error al parsear el XML: {e}")

        return tenders

    def _extract_entry(self, entry) -> dict | None:
        """
        Extrae los campos de una sola entrada del feed RSS/ATOM.
        """
        try:
            def get_text(tag):
                el = entry.find(tag)
                return el.text.strip() if el is not None and el.text else ""

            # Intentar link como elemento o como atributo
            link_el = entry.find("link")
            if link_el is not None:
                link = link_el.text or link_el.get("href", "")
            else:
                link = ""

            return {
                "id": get_text("guid") or get_text(f"{{{ATOM_NS}}}id"),
                "title": get_text("title") or get_text(f"{{{ATOM_NS}}}title"),
                "summary": get_text("description") or get_text(f"{{{ATOM_NS}}}summary"),
                "updated": get_text("pubDate") or get_text(f"{{{ATOM_NS}}}updated"),
                "link": link.strip() if link else "",
                "source": "TED-Europa",
                "fetched_at": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as e:
            logger.warning(f"Error extrayendo entrada: {e}")
            return None
