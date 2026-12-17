"""
Conector para la API JSON de TED (Tenders Electronic Daily).
TED es el diario oficial de licitaciones de la Union Europea.
Documentacion: https://api.ted.europa.eu/swagger-ui/index.html
Migracion: TED abandono RSS/ATOM en 2024 y usa ahora API REST JSON via POST.
"""
import time
from collections.abc import Callable
from datetime import date, datetime, timezone
from loguru import logger
from radar.ingestion.base_fetcher import BaseFetcher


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
    def _build_search_body(page_size: int = 100, today: date | None = None) -> dict:
        today = today or datetime.now(timezone.utc).date()
        date_str = today.strftime("%Y%m%d")
        # Solo anuncios de licitacion (form-type=competition) con el plazo abierto.
        # TED mezcla licitaciones con contratos ya adjudicados y modificaciones:
        # un contrato adjudicado no es una oportunidad y no debe gastar cuota de IA.
        # Sin SORT la API devuelve primero las mas antiguas.
        # Se ordena por numero de publicacion porque es unico: por fecha empatan
        # todos los avisos del mismo dia y el orden entre ellos no esta definido
        query = (
            "(PC=09* OR PC=45315* OR PC=71314*) AND form-type=competition "
            f"AND deadline-receipt-tender-date-lot>={date_str} "
            "SORT BY publication-number DESC"
        )
        return {
            "query": query,
            "fields": [
                "ND", "TI", "PD", "AU", "PC", "CY",
                "deadline-receipt-tender-date-lot",
                "estimated-value-proc", "estimated-value-cur-proc",
                "description-proc",
                "form-type", "notice-type", "contract-nature",
                # Identificador del procedimiento: PLACSP da el mismo en las
                # licitaciones que envia a TED (ver radar/processing/dedupe.py)
                "procedure-identifier",
                # Si el anuncio corrige a otro, la referencia del corregido. A veces TED
                # da los dos como abiertos, tambien con onlyLatestVersions
                "change-notice-version-identifier",
            ],
            "limit": page_size,  # por defecto la API devuelve solo 10 por pagina
            "page": 1,
            "paginationMode": "ITERATION",
            "onlyLatestVersions": True
        }

    def __init__(self, max_pages: int = 20, page_size: int = 100,
                 sleep: Callable[[float], None] = time.sleep):
        super().__init__(source_name="TED-Europa-API", sleep=sleep)
        self.max_pages = max_pages
        self.page_size = page_size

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
            body = self._build_search_body(self.page_size)

            if next_token:
                body["iterationNextToken"] = next_token
                body.pop("page", None)

            result = self._post_request(body)

            if result is None:
                # Se conserva lo ya descargado, pero la ejecucion debe saber que falta algo
                self.errors.append(f"Pagina {page}: sin respuesta de TED")
                logger.error(f"Error en pagina {page}. Deteniendo paginacion.")
                break

            notices = result.get("notices", [])
            logger.info(f"Pagina {page}: {len(notices)} licitaciones recibidas")

            for notice in notices:
                tender = self._extract_notice(notice)
                if tender:
                    all_tenders.append(tender)

            # Una pagina incompleta es la ultima. No basta con mirar el token:
            # TED sigue enviando uno tras la ultima pagina y vuelve a empezar
            # desde el principio (comprobado: 1.046 avisos llegaban como 1.846).
            next_token = result.get("iterationNextToken")
            if len(notices) < self.page_size or not next_token:
                logger.info("No hay mas paginas disponibles.")
                break

            page += 1

        # Ordenar por fecha de publicacion descendente (mas recientes primero)
        all_tenders.sort(key=lambda x: x.get("publication_date", ""), reverse=True)
        logger.info(f"Total licitaciones obtenidas: {len(all_tenders)} (ordenadas por fecha DESC)")
        return all_tenders

    def _post_request(self, body: dict) -> dict | None:
        """
        Realiza la peticion a la API de TED, con reintentos, y devuelve el JSON.
        """
        return self.post_json(self.API_URL, body)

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

            # El valor estimado viene en la moneda local (EUR, PLN, CZK...).
            # Importe y moneda van en campos separados para poder hacer calculos
            budget = self._to_float(safe_get("estimated-value-proc", None))
            currency = safe_get("estimated-value-cur-proc")

            # TED repite el mismo CPV una vez por lote: se quitan los repetidos.
            # dict.fromkeys conserva el orden (un set lo perderia)
            cpv_codes = notice.get("PC") or []
            if isinstance(cpv_codes, str):
                cpv_codes = [cpv_codes]

            contract_nature = notice.get("contract-nature") or []
            if isinstance(contract_nature, str):
                contract_nature = [contract_nature]

            return {
                "id": safe_get("ND"),
                "title": title.strip() if title else "Sin titulo",
                "cpv_codes": list(dict.fromkeys(cpv_codes)),
                "publication_date": safe_get("PD"),
                "authority": safe_get("AU"),
                "country": safe_get("CY"),
                "source": "TED-Europa",
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "link": f"https://ted.europa.eu/en/notice/-/detail/{safe_get('ND')}",
                "deadline": deadline,
                "form_type": safe_get("form-type"),
                "notice_type": safe_get("notice-type"),
                # TED repite la naturaleza una vez por lote: valores unicos, en orden fijo
                "contract_nature": ",".join(sorted(set(contract_nature))),
                "procedure_id": safe_get("procedure-identifier"),
                "corrects": safe_get("change-notice-version-identifier"),
                "budget": budget,
                "currency": currency,
                # La descripcion va al analisis IA, que responde en espanol
                "description": self._pick_language(
                    notice.get("description-proc", {}), priority=("spa", "eng")
                ),
            }
        except Exception as e:
            logger.warning(f"Error extrayendo notice: {e}")
            return None

    @staticmethod
    def _to_float(value) -> float | None:
        """
        Convierte un importe de TED a numero. None si falta o no es un numero.
        """
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _pick_language(texts, priority=("eng", "spa")) -> str:
        """
        Elige un texto de un campo multilingue de TED ({"eng": ..., "ces": ...}).
        Prueba los idiomas de priority en orden; si no hay ninguno, el primero disponible.
        """
        if isinstance(texts, str):
            return texts
        if not isinstance(texts, dict) or not texts:
            return ""
        for lang in priority:
            # TED usa codigos en minuscula; se admite tambien mayuscula
            value = texts.get(lang) or texts.get(lang.upper())
            if value:
                break
        else:
            value = next(iter(texts.values()), "")
        if isinstance(value, list):
            value = value[0] if value else ""
        return value or ""
