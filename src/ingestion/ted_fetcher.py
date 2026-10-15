"""
Conector para la API JSON de TED (Tenders Electronic Daily).
TED es el diario oficial de licitaciones de la Union Europea.
Documentacion: https://api.ted.europa.eu/swagger-ui/index.html
Migracion: TED abandono RSS/ATOM en 2024 y usa ahora API REST JSON via POST.
"""
import json
import requests
from datetime import datetime, timezone, timedelta
from loguru import logger
from src.ingestion.base_fetcher import BaseFetcher


class TedFetcher(BaseFetcher):
    """
    Conector para la API REST de TED Europa.
    Busca licitaciones del sector energetico usando codigos CPV:
      - 09* : Productos derivados del petroleo, combustibles, energia
      - 45315* : Instalaciones electromecanicas y electricas
      - 71314* : Servicios de energia e ingenieria
    """

    API_URL = "https://api.ted.europa.eu/v3/notices/search"

    @staticmethod
    def _build_search_body(days_back: int = 90) -> dict:
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=days_back)
        date_str = cutoff_date.strftime("%Y%m%d")
        # Sin SORT la API devuelve primero las mas antiguas (las del dia -days_back)
        query = (
            f"(PC=09* OR PC=45315* OR PC=71314*) AND PD>={date_str} "
            "SORT BY publication-date DESC"
        )
        return {
            "query": query,
            "fields": [
                "ND", "TI", "PD", "AU", "PC", "CY",
                "deadline-receipt-tender-date-lot",
                "estimated-value-proc", "estimated-value-cur-proc",
                "description-proc",
            ],
            "limit": 100,  # por defecto la API devuelve solo 10 por pagina
            "page": 1,
            "paginationMode": "ITERATION",
            "onlyLatestVersions": True
        }

    def __init__(self, max_pages: int = 3, days_back: int = 90):
        super().__init__(source_name="TED-Europa-API")
        self.max_pages = max_pages
        self.days_back = days_back

    def fetch(self) -> list[dict]:
        """
        Descarga licitaciones energeticas de TED paginando hasta max_pages.
        """
        logger.info(f"Iniciando fetch TED API (max {self.max_pages} paginas)...")
        all_tenders = []
        next_token = None
        page = 1

        while page <= self.max_pages:
            logger.info(f"Descargando pagina {page}/{self.max_pages}...")
            body = self._build_search_body(self.days_back)

            if next_token:
                body["iterationNextToken"] = next_token
                body.pop("page", None)

            result = self._post_request(body)

            if result is None:
                logger.error(f"Error en pagina {page}. Deteniendo paginacion.")
                break

            notices = result.get("notices", [])
            logger.info(f"Pagina {page}: {len(notices)} licitaciones recibidas")

            for notice in notices:
                tender = self._extract_notice(notice)
                if tender:
                    all_tenders.append(tender)

            next_token = result.get("iterationNextToken")
            if not next_token:
                logger.info("No hay mas paginas disponibles.")
                break

            page += 1

        # Ordenar por fecha de publicacion descendente (mas recientes primero)
        all_tenders.sort(key=lambda x: x.get("publication_date", ""), reverse=True)
        logger.info(f"Total licitaciones obtenidas: {len(all_tenders)} (ordenadas por fecha DESC)")
        return all_tenders

    def _post_request(self, body: dict) -> dict | None:
        """
        Realiza una peticion POST a la API de TED y devuelve el JSON.
        """
        try:
            logger.debug(f"POST {self.API_URL}")
            response = self.session.post(
                self.API_URL,
                json=body,
                timeout=self.timeout,
                headers={"Content-Type": "application/json"}
            )
            response.raise_for_status()
            return response.json()

        except requests.exceptions.Timeout:
            logger.error("Timeout en la peticion a TED API")
        except requests.exceptions.HTTPError as e:
            logger.error(f"Error HTTP en TED API: {e}")
            try:
                logger.debug(f"Respuesta del servidor: {response.text[:300]}")
            except Exception:
                pass
        except Exception as e:
            logger.error(f"Error inesperado: {e}")

        return None

    def _extract_notice(self, notice: dict) -> dict | None:
        """
        Transforma un aviso de TED en el formato estandar del pipeline.
        """
        try:
            def safe_get(key, default=""):
                val = notice.get(key, default)
                if isinstance(val, list):
                    return val[0] if val else default
                return val if val is not None else default

            title = self._pick_language(notice.get("TI", {}))

            # Una licitacion puede tener varios lotes: el plazo que manda es el primero
            deadlines = notice.get("deadline-receipt-tender-date-lot") or []
            if isinstance(deadlines, str):
                deadlines = [deadlines]
            deadline = min(deadlines, key=lambda d: d[:10]) if deadlines else ""

            # El valor estimado viene en la moneda local (EUR, PLN, CZK...)
            amount = safe_get("estimated-value-proc")
            currency = safe_get("estimated-value-cur-proc")
            budget = f"{amount} {currency}".strip() if amount else ""

            return {
                "id": safe_get("ND"),
                "title": title.strip() if title else "Sin titulo",
                "cpv_codes": notice.get("PC", []),
                "publication_date": safe_get("PD"),
                "authority": safe_get("AU"),
                "country": safe_get("CY"),
                "source": "TED-Europa",
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "link": f"https://ted.europa.eu/en/notice/-/detail/{safe_get('ND')}",
                "deadline": deadline,
                "budget": budget,
                "description": self._pick_language(notice.get("description-proc", {})),
            }
        except Exception as e:
            logger.warning(f"Error extrayendo notice: {e}")
            return None

    @staticmethod
    def _pick_language(texts) -> str:
        """
        Elige un texto de un campo multilingue de TED ({"eng": ..., "ces": ...}).
        Prioridad: ingles, espanol, cualquier otro idioma disponible.
        """
        if isinstance(texts, str):
            return texts
        if not isinstance(texts, dict) or not texts:
            return ""
        for lang in ("ENG", "eng", "SPA", "spa"):
            if texts.get(lang):
                value = texts[lang]
                break
        else:
            value = next(iter(texts.values()), "")
        if isinstance(value, list):
            value = value[0] if value else ""
        return value or ""
