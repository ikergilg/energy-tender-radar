"""
Conector para los datos abiertos de PLACSP (Plataforma de Contratacion del
Sector Publico de Espana).

TED solo publica las licitaciones por encima de los umbrales europeos. La
mayoria de las licitaciones espanolas de energia son mas pequenas y solo
salen aqui.

La fuente son ficheros ATOM con el formato CODICE. Pagina oficial:
https://www.hacienda.gob.es/es-ES/GobiernoAbierto/Datos%20Abiertos/Paginas/licitaciones_plataforma_contratacion.aspx
Lo medido sobre la fuente real esta en docs/fuente-placsp.md.

Como funciona:
  - Cada fichero tiene hasta 500 entradas, de la mas reciente a la mas antigua,
    y un enlace "next" al fichero anterior. Se recorre la cadena hacia atras
    hasta llegar a la ultima fecha ya descargada.
  - El servidor envia cada fichero despacio (unos 200 kB/s por conexion, sin
    comprimir). Por eso se descargan varios ficheros a la vez, y la descarga
    tiene un tope de tiempo: un dia lento se queda con lo mas reciente.
  - Una entrada es una licitacion en su estado de ese momento. La misma
    licitacion sale una vez por cada cambio: manda la version mas reciente.
  - Solo salen como filas las licitaciones en plazo (estado PUB), de energia
    y abiertas a cualquier empresa.
  - Una licitacion por encima del umbral europeo sale tambien en TED. Este
    conector no la quita: da el identificador de TED que trae la entrada, y
    radar/processing/dedupe.py oculta la fila si TED nos ha dado la misma.
"""
import html
import io
import re
import time
import xml.etree.ElementTree as ET
from collections import deque
from collections.abc import Callable, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from loguru import logger

from radar.ingestion.base_fetcher import BaseFetcher
from radar.ingestion.placsp_terms import read_terms

SOURCE = "PLACSP"

# Clave, en la tabla meta, de la fecha hasta la que se descargo cada fichero
# oficial: "placsp_since3:perfiles", "placsp_since3:agregadas"
#
# La clave se llamaba "placsp_since:". Cambio de nombre cuando el conector
# empezo a leer las condiciones del pliego: las filas ya guardadas no las
# tenian, y PLACSP solo da lo nuevo desde la ultima fecha. Con el nombre
# nuevo, la fecha antigua no se usa y la primera ejecucion baja otra vez la
# ventana entera, una sola vez.
# "placsp_since2:" se retiro el 17/12/2026 por lo mismo: hasta entonces se perdia
# el pliego de las licitaciones que tambien estan en TED.
WATERMARK_PREFIX = "placsp_since3:"

ATOM = "{http://www.w3.org/2005/Atom}"
TOMBSTONE = "{http://purl.org/atompub/tombstones/1.0}"
NS = {
    "cbc": "urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2",
    "cacx": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2",
    "cbcx": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonBasicComponents-2",
}

# Los mismos prefijos CPV que la consulta de TED (radar/ingestion/ted_fetcher.py)
ENERGY_CPV_PREFIXES = ("09", "45315", "71314")

# Tipo de contrato de PLACSP (lista ContractCode-2.08) con los nombres de TED
CONTRACT_NATURE = {
    "1": "supplies", "2": "services", "3": "works",
    "21": "services", "22": "services", "31": "works", "32": "works",
}

# Procedimientos a los que una empresa nueva no puede presentarse (lista
# SyndicationTenderingProcessCode-2.07): negociado sin publicidad, derivado de
# acuerdo marco, derivado de asociacion para la innovacion y basado en un
# sistema dinamico de adquisicion.
RESTRICTED_PROCEDURES = {"3", "7", "11", "12"}

# Bytes del principio de un fichero que se leen para saber cual viene despues.
# En los ficheros reales el enlace "next" esta entre el byte 1.100 y el 1.400
HEAD_BYTES = 8192


@dataclass(frozen=True)
class Feed:
    """Uno de los ficheros oficiales. id_prefix evita que dos ficheros compartan ids."""
    key: str
    url: str
    id_prefix: str


# Se leen en este orden. El fichero pequeno va primero: si el tiempo se agota en
# el grande, el pequeno ya esta entero y con su fecha guardada.
FEEDS = (
    # Plataformas autonomicas que envian sus licitaciones a PLACSP (Cataluna, Pais Vasco...).
    # Ficheros de 4 a 5 MB
    Feed(
        "agregadas",
        "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_1044/"
        "PlataformasAgregadasSinMenores.atom",
        "PLACSP-AG-",
    ),
    # Organismos con el perfil del contratante alojado en la plataforma.
    # Ficheros de 14 a 17 MB: casi todo el tiempo de la descarga
    Feed(
        "perfiles",
        "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/"
        "licitacionesPerfilesContratanteCompleto3.atom",
        "PLACSP-",
    ),
)


@dataclass
class ParsedFeed:
    """Lo que interesa de un fichero. items solo tiene entradas de energia y entradas borradas."""
    next_url: str | None = None
    newest: datetime | None = None
    oldest: datetime | None = None
    total: int = 0
    items: list[dict] = field(default_factory=list)


def _clean(text: str | None) -> str:
    """
    Texto en una linea. Algunos organismos pegan texto de una web y llega con
    entidades HTML escritas tal cual ("&nbsp;", "&amp;"): se convierten.
    """
    return " ".join(html.unescape(text or "").split())


def _text(element, path: str) -> str:
    found = element.find(path, NS) if element is not None else None
    return _clean(found.text) if found is not None else ""


def _number(element, path: str) -> tuple[float | None, str]:
    """Importe y moneda de un elemento de importe, o (None, "") si falta o no es un numero."""
    found = element.find(path, NS) if element is not None else None
    if found is None:
        return None, ""
    try:
        return float(found.text), found.get("currencyID", "")
    except (TypeError, ValueError):
        return None, ""


def _entry_id(url: str, id_prefix: str) -> str:
    """El id de la entrada es una URL que acaba en el numero interno de la licitacion."""
    return id_prefix + url.strip().rsplit("/", 1)[-1]


def _track(feed: ParsedFeed, moment: datetime) -> None:
    if feed.newest is None or moment > feed.newest:
        feed.newest = moment
    if feed.oldest is None or moment < feed.oldest:
        feed.oldest = moment


def _publication_date(folder, updated: str) -> str:
    """Primera fecha del anuncio de licitacion; si no hay, la fecha de la entrada."""
    dates = [
        (date.text or "").strip()[:10]
        for notice in folder.iterfind("cacx:ValidNoticeInfo", NS)
        if _text(notice, "cbcx:NoticeTypeCode") == "DOC_CN"
        for date in notice.iterfind(".//cbc:IssueDate", NS)
    ]
    dates = [date for date in dates if date]
    return min(dates) if dates else updated[:10]


def _to_tender(entry, folder, tender_id: str, updated: str, cpv_codes: list[str]) -> dict:
    """Una entrada en plazo, con las mismas claves que devuelve el conector de TED."""
    project = folder.find("cac:ProcurementProject", NS)
    process = folder.find("cac:TenderingProcess", NS)

    # TED da el valor estimado del procedimiento; aqui es EstimatedOverallContractAmount.
    # Si falta, el presupuesto base sin impuestos.
    budget, currency = _number(project, "cac:BudgetAmount/cbc:EstimatedOverallContractAmount")
    if budget is None:
        budget, currency = _number(project, "cac:BudgetAmount/cbc:TaxExclusiveAmount")

    deadline = (_text(process, "cac:TenderSubmissionDeadlinePeriod/cbc:EndDate")
                or _text(process, "cac:ParticipationRequestReceptionPeriod/cbc:EndDate"))

    # CODICE no tiene un campo de descripcion: el unico texto de mas son los nombres de los lotes
    lots = [_text(lot, "cac:ProcurementProject/cbc:Name")
            for lot in folder.iterfind("cac:ProcurementProjectLot", NS)]
    lots = [name for name in lots if name][:10]

    link = entry.find(ATOM + "link")
    return {
        "id": tender_id,
        "title": _text(project, "cbc:Name") or _clean(entry.findtext(ATOM + "title"))
                 or "Sin titulo",
        "cpv_codes": cpv_codes,
        "publication_date": _publication_date(folder, updated),
        "authority": _text(folder, "cacx:LocatedContractingParty/cac:Party/cac:PartyName/cbc:Name"),
        "country": "ESP",
        "source": SOURCE,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "link": link.get("href", "") if link is not None else "",
        "deadline": deadline,
        "form_type": "competition",
        "notice_type": "cn-placsp",
        "contract_nature": CONTRACT_NATURE.get(_text(project, "cbc:TypeCode"), ""),
        # Identificador del procedimiento en TED, si la licitacion se envio alli.
        # Con el se sabe si TED ya nos ha dado esta misma licitacion (dedupe.py)
        "procedure_id": _text(folder, "cbc:UUID[@schemeName='TED']"),
        "budget": budget,
        "currency": currency,
        "description": ("Lotes: " + "; ".join(lots)) if lots else "",
        # Condiciones del pliego publicadas como datos: criterios, solvencia,
        # garantias y enlaces a los PDF (placsp_terms.py)
        "terms": read_terms(folder),
    }


def _parse_entry(entry, id_prefix: str, feed: ParsedFeed) -> None:
    updated_text = (entry.findtext(ATOM + "updated") or "").strip()
    updated = datetime.fromisoformat(updated_text)
    feed.total += 1
    _track(feed, updated)

    folder = entry.find("cacx:ContractFolderStatus", NS)
    if folder is None:
        return
    # CPV del contrato y de sus lotes, sin repetir. dict.fromkeys conserva el orden
    cpv_codes = list(dict.fromkeys(
        (code.text or "").strip() for code in folder.iterfind(".//cbc:ItemClassificationCode", NS)
    ))
    if not any(code.startswith(ENERGY_CPV_PREFIXES) for code in cpv_codes):
        return

    tender_id = _entry_id(entry.findtext(ATOM + "id") or "", id_prefix)
    if _text(folder, "cbcx:ContractFolderStatusCode") != "PUB":
        state = "closed"
    elif _text(folder, "cac:TenderingProcess/cbc:ProcedureCode") in RESTRICTED_PROCEDURES:
        state = "restricted"
    else:
        state = "open"

    tender = (_to_tender(entry, folder, tender_id, updated_text, cpv_codes)
              if state == "open" else None)
    feed.items.append({"id": tender_id, "updated": updated, "state": state, "tender": tender})


def parse_feed(data: bytes, id_prefix: str) -> ParsedFeed:
    """
    Lee un fichero ATOM de PLACSP. Lanza ValueError si no es XML valido.

    Lee entrada a entrada y suelta cada una al terminar: un fichero real pesa
    unos 15 MB y solo interesan unas pocas entradas de cada cien.
    El XML viene de fuera. ElementTree no resuelve entidades externas, y el
    limite de tamano de la descarga acota lo que se le da a leer.
    """
    feed = ParsedFeed()
    try:
        for _, element in ET.iterparse(io.BytesIO(data), events=("end",)):
            if element.tag == ATOM + "entry":
                _parse_entry(element, id_prefix, feed)
                element.clear()
            elif element.tag == TOMBSTONE + "deleted-entry":
                when = datetime.fromisoformat(element.get("when", ""))
                _track(feed, when)
                feed.items.append({
                    "id": _entry_id(element.get("ref", ""), id_prefix),
                    "updated": when, "state": "deleted", "tender": None,
                })
            elif element.tag == ATOM + "link" and element.get("rel") == "next":
                feed.next_url = element.get("href") or None
    except (ET.ParseError, ValueError) as error:
        raise ValueError(f"El fichero no es un ATOM de PLACSP valido: {error}") from error
    return feed


_NEXT_LINK = re.compile(rb'<link\b[^>]*\brel="next"[^>]*>')
_HREF = re.compile(rb'\bhref="([^"]+)"')


def next_in_head(head: bytes) -> str | None:
    """
    El enlace "next" leido en los primeros bytes de un fichero, o None.

    El enlace va en la cabecera del fichero, antes de la primera licitacion. Con
    el se sabe que fichero viene despues sin esperar a descargar este entero.
    Solo se mira antes de la primera entrada: un texto dentro de una licitacion
    no cuenta. Es una pista: lo que manda es el fichero entero (parse_feed).
    """
    link = _NEXT_LINK.search(head.split(b"<entry", 1)[0])
    href = _HREF.search(link.group(0)) if link else None
    return html.unescape(href.group(1).decode("utf-8", "replace")) if href else None


def _same_folder(feed_url: str, href: str) -> str:
    """
    Direccion del fichero siguiente. El enlace viene dentro del fichero, asi
    que solo se usa su nombre de archivo, en la carpeta del fichero oficial:
    el recorrido no puede salir de ahi. Ademas, los enlaces reales apuntan al
    dominio antiguo (contrataciondelestado.es) y la pagina oficial da el nuevo.
    """
    return feed_url.rsplit("/", 1)[0] + "/" + href.rsplit("/", 1)[-1]


class PlacspFetcher(BaseFetcher):
    """
    Descarga las licitaciones espanolas de energia que estan en plazo.

    Despues de fetch():
      - closed_ids: licitaciones que ya no deben verse (fuera de plazo,
        anuladas o borradas);
      - watermarks: por cada fichero recorrido entero, la fecha de su entrada
        mas reciente. Es el punto de partida de la descarga siguiente;
      - stats: cuanto se ha leido.
    """

    def __init__(
        self,
        feeds: tuple[Feed, ...] = FEEDS,
        window_days: int = 30,
        max_files: int = 250,
        max_file_bytes: int = 64 * 1024 * 1024,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        sleep: Callable[[float], None] = time.sleep,
        parallel: int = 4,
        budget_seconds: float = 90 * 60,
        clock: Callable[[], float] = time.monotonic,
    ):
        # Un fichero real pesa entre 5 y 17 MB: 60 segundos por lectura da margen
        super().__init__(source_name=SOURCE, timeout=60, sleep=sleep)
        self.feeds = feeds
        # Dias hacia atras que se recorren como maximo. 0 = no descargar nada
        self.window_days = window_days
        # Limite de ficheros por cada fichero oficial. Un dia laborable son unos 7
        self.max_files = max_files
        self.max_file_bytes = max_file_bytes
        self._now = now
        # Ficheros que se descargan a la vez. El limite de velocidad del servidor
        # es por conexion: con 4, la descarga medida fue 3,5 veces mas rapida
        self.parallel = max(1, parallel)
        # Segundos que puede durar la descarga entera. La primera lectura de 30
        # dias se estima en unos 55 minutos desde GitHub (04/12/2026): con 45 no acababa
        # nunca y la fecha no se guardaba. La tarea diaria tiene 150 minutos
        self.budget_seconds = budget_seconds
        self._clock = clock
        self.closed_ids: list[str] = []
        self.watermarks: dict[str, str] = {}
        self.stats = {"files": 0, "entries": 0, "energy": 0, "open": 0}

    def fetch(self, since: Mapping[str, str] | None = None) -> list[dict]:
        """
        since: por cada fichero oficial (clave de Feed), la fecha hasta la que
        ya se descargo. Sin ella, o si es mas antigua que la ventana, se
        recorre la ventana entera.
        """
        self.closed_ids, self.watermarks = [], {}
        self.stats = dict.fromkeys(self.stats, 0)
        if self.window_days <= 0:
            return []

        window_start = self._now() - timedelta(days=self.window_days)
        started = self._clock()
        deadline = started + self.budget_seconds
        # La version mas reciente de cada licitacion, entre todos los ficheros
        latest: dict[str, dict] = {}
        for feed in self.feeds:
            start = window_start
            saved = (since or {}).get(feed.key)
            if saved:
                try:
                    # Sin zona horaria no se puede comparar: TypeError
                    start = max(window_start, datetime.fromisoformat(saved))
                except (ValueError, TypeError):
                    logger.warning(f"[{SOURCE}] Fecha guardada no valida para {feed.key}: {saved}")
            self._walk(feed, start, latest, deadline)

        rows = []
        for item in latest.values():
            # Una entrada borrada no dice de que era: no cuenta como licitacion de energia
            self.stats["energy"] += item["state"] != "deleted"
            if item["state"] == "open":
                rows.append(item["tender"])
            else:
                self.closed_ids.append(item["id"])
        self.stats["open"] = len(rows)
        self.closed_ids.sort()
        rows.sort(key=lambda row: (row["publication_date"], row["id"]), reverse=True)
        logger.info(
            f"[{SOURCE}] {self.stats['files']} ficheros, {self.stats['entries']} entradas, "
            f"{self.stats['energy']} licitaciones de energia, {len(rows)} en plazo, "
            f"{(self._clock() - started) / 60:.0f} min"
        )
        return rows

    def _walk(self, feed: Feed, start: datetime, latest: dict[str, dict], deadline: float) -> None:
        """Recorre un fichero oficial hacia atras hasta start. Anota los fallos en errors."""
        logger.info(f"[{SOURCE}] Fichero '{feed.key}': se descarga desde {start.isoformat()}")
        pool = ThreadPoolExecutor(max_workers=self.parallel, thread_name_prefix="placsp")
        try:
            self._walk_ahead(pool, feed, start, latest, deadline)
        finally:
            # Lo pedido por adelantado y no usado se abandona: no se espera a que acabe
            pool.shutdown(wait=False, cancel_futures=True)

    def _walk_ahead(self, pool: ThreadPoolExecutor, feed: Feed, start: datetime,
                    latest: dict[str, dict], deadline: float) -> None:
        """
        El recorrido. Los ficheros se leen en el orden de la cadena, pero se
        piden por adelantado: el principio de un fichero dice cual viene despues
        (next_in_head), y ese se pide sin esperar a que acabe el anterior.
        Si el principio no se puede leer, el recorrido va fichero a fichero.
        """
        queue: deque[tuple[str, Future]] = deque()   # pedidos y sin leer, en el orden de la cadena
        next_url: str | None = feed.url              # el siguiente por pedir, cuando ya se sabe
        asked = done = 0
        newest = None
        while True:
            # Arranque gradual: 1 fichero a la vez, luego 2, 3... El dia normal
            # acaba en el primer o el segundo fichero, y asi no se pide nada de mas
            while asked < self.max_files and len(queue) < min(self.parallel, done + 1):
                if next_url is None and queue:
                    name = next_in_head(self.get_head(queue[-1][0], HEAD_BYTES) or b"")
                    next_url = _same_folder(feed.url, name) if name else None
                if next_url is None:
                    break
                queue.append((next_url, pool.submit(self.get_bytes, next_url, self.max_file_bytes)))
                asked += 1
                next_url = None
            if not queue:
                break

            url, future = queue.popleft()
            data = future.result()
            done += 1
            if data is None:
                self.errors.append(f"PLACSP {feed.key}: sin respuesta de {url.rsplit('/', 1)[-1]}")
                return
            try:
                parsed = parse_feed(data, feed.id_prefix)
            except ValueError as error:
                self.errors.append(f"PLACSP {feed.key}: {url.rsplit('/', 1)[-1]}: {error}")
                return

            self.stats["files"] += 1
            self.stats["entries"] += parsed.total
            for item in parsed.items:
                known = latest.get(item["id"])
                if known is None or item["updated"] > known["updated"]:
                    latest[item["id"]] = item
            if newest is None:
                newest = parsed.newest
            if self.stats["files"] % 10 == 0 and parsed.oldest is not None:
                logger.info(f"[{SOURCE}] {self.stats['files']} ficheros leidos, "
                            f"voy por el {parsed.oldest.date().isoformat()}")

            # Las entradas van de la mas reciente a la mas antigua: si este fichero
            # ya llega antes de start, los siguientes son todos anteriores
            reached_start = parsed.oldest is not None and parsed.oldest < start
            if reached_start or not parsed.next_url:
                if newest is not None:
                    self.watermarks[feed.key] = newest.isoformat()
                return

            # Lo ya leido vale (es lo mas reciente), pero falta una parte: no se
            # guarda la fecha, y la descarga siguiente lo intenta otra vez.
            # Se mira despues de leer: de cada fichero oficial entra al menos lo ultimo
            if self._clock() >= deadline:
                self.errors.append(
                    f"PLACSP {feed.key}: tiempo de descarga agotado "
                    f"({self.budget_seconds / 60:.0f} min) sin llegar a {start.date().isoformat()}"
                )
                return

            following = _same_folder(feed.url, parsed.next_url)
            if queue and queue[0][0] != following:
                # El principio del fichero dijo otra cosa: manda el fichero entero
                for _, pending in queue:
                    pending.cancel()
                queue.clear()
            if not queue:
                next_url = following

        # Igual que con el tiempo: lo leido vale y la fecha no se guarda
        self.errors.append(
            f"PLACSP {feed.key}: limite de {self.max_files} ficheros alcanzado sin llegar a "
            f"{start.date().isoformat()}"
        )
