"""
Extraccion de hechos con IA.

La IA lee una licitacion, en cualquier idioma, y devuelve hechos de listas
cerradas: que tecnologia es y que se compra. No opina ni puntua. El score lo
calcula despues el codigo, con reglas visibles.

Motivo: un hecho es correcto o no lo es, y por eso se puede medir. Un score
opinado por un modelo no se puede comprobar.
"""
import json
import time
from collections.abc import Callable
from datetime import datetime, timezone

from groq import Groq, RateLimitError
from loguru import logger

from radar.settings import GROQ_API_KEY, GROQ_MAX_RETRIES, GROQ_MAX_TOKENS, GROQ_MODEL

# Cambia cada vez que cambia el prompt o las listas. Se guarda con cada
# extraccion: asi se sabe que prompt produjo cada dato y se pueden comparar versiones.
#
# v1: primeras listas y definiciones.
# v2: el examen de v1 encontro tres fallos. Las definiciones dicen ahora que un
#     suministro con instalacion es una obra, que un lubricante no es un
#     combustible y que el biometano es gas. Nuevo valor de alcance, support:
#     una subasta de ayudas a productores no compra nada.
PROMPT_VERSION = "v2"

TECHNOLOGIES = (
    "solar_pv", "wind", "storage", "grid", "ev_charging", "efficiency",
    "heat", "electricity_supply", "gas_supply", "fuels", "other",
)
SCOPES = ("build", "equipment", "commodity", "maintenance", "consulting", "support")

# Textos que la validacion exige y textos que pueden faltar
REQUIRED_TEXTS = ("title_es", "summary_es")
OPTIONAL_TEXTS = ("title_en", "title_ca", "summary_en", "summary_ca")

# Caracteres de la descripcion que se envian (mas texto = mas tokens de cuota)
DESCRIPTION_MAX_CHARS = 500

SYSTEM_PROMPT = """Eres un extractor de datos de licitaciones publicas de energia. No opinas ni puntuas: solo extraes hechos del texto.

Responde con un unico objeto JSON con exactamente estos campos:
- technology: uno de [solar_pv, wind, storage, grid, ev_charging, efficiency, heat, electricity_supply, gas_supply, fuels, other]
- scope: uno de [build, equipment, commodity, maintenance, consulting, support]
- capacity_kw: potencia en kW como numero si el texto la da, o null
- title_es, title_en, title_ca: el titulo traducido al espanol, al ingles y al catalan
- summary_es, summary_en, summary_ca: una frase, en cada idioma, que dice que se compra

Significado de technology:
- solar_pv: fotovoltaica. wind: eolica. storage: baterias o almacenamiento.
- grid: redes, lineas, subestaciones, alumbrado publico e instalaciones electricas, como la conexion electrica de buques en puerto.
- ev_charging: recarga de vehiculos.
- efficiency: rehabilitacion energetica, auditorias, gestion energetica.
- heat: calefaccion urbana, calderas, bombas de calor, biomasa para calor.
- electricity_supply: compra de electricidad. Construir una instalacion electrica no es electricity_supply.
- gas_supply: compra de gas natural, biogas o biometano.
- fuels: combustibles que se queman para dar energia: gasoleo, gasolina, carbon, pellets.
- other: no es de energia o no encaja en lo anterior. Los aceites, las grasas y los lubricantes van aqui: no son combustibles. Tambien los neumaticos, los repuestos y los materiales de construccion.

Significado de scope:
- build: disenar, construir o instalar. Si el contrato incluye la instalacion, el montaje o la puesta en marcha, es build, aunque el titulo diga suministro.
- equipment: suministrar bienes sin instalarlos: equipos, materiales, repuestos, lubricantes. La energia y el combustible nunca son equipment.
- commodity: comprar energia que se consume: electricidad, gas o combustible, se entregue como se entregue.
- maintenance: operar o mantener algo que ya existe.
- consulting: estudios, auditorias o ingenieria sin obra.
- support: el organismo no compra nada ni encarga una obra. Convoca una subasta o un regimen de ayudas: los productores de energia elegidos reciben una prima, una tarifa o un contrato de remuneracion por la energia que producen. Es support aunque el texto hable de construir y explotar instalaciones: el productor las construye para si mismo.

Antes de elegir scope, mira si es un regimen de ayudas. Si los candidatos elegidos reciben una prima, una tarifa de compra o un contrato de remuneracion por la energia que producen (en Francia, "complement de remuneration"), scope es support y no build.

Decide por lo que dicen el titulo y la descripcion. Un codigo CPV suelto no basta.
Si dudas entre dos valores, elige el que describe la mayor parte del contrato."""


class DailyQuotaExceeded(Exception):
    """La cuota diaria de Groq esta agotada: reintentar no sirve hasta el dia siguiente."""


def build_user_message(tender: dict) -> str:
    """
    Datos de la licitacion que necesita la IA para extraer los hechos.
    No incluye fechas ni importe: no ayudan a decidir tecnologia ni alcance
    y gastan tokens.
    """
    description = (tender.get("description") or "No disponible")[:DESCRIPTION_MAX_CHARS]
    return f"""Licitacion:

Titulo: {tender.get('title') or 'N/A'}
Codigos CPV: {tender.get('cpv_codes') or 'N/A'}
Tipo de contrato: {tender.get('contract_nature') or 'N/A'}
Pais: {tender.get('country') or 'N/A'}
Organismo: {tender.get('authority') or 'N/A'}
Descripcion: {description}"""


def _to_capacity(value) -> float | None:
    """
    Potencia en kW, o None si no es un numero positivo.
    "500" es un numero mal escrito y se acepta. "2 MW" no: adivinar la unidad
    seria inventar un dato. True es un entero para Python, pero no una potencia.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            return None
    if isinstance(value, (int, float)) and value > 0:
        return float(value)
    return None


def validate_extraction(data) -> dict:
    """
    Comprueba la respuesta de la IA contra las listas cerradas.
    Devuelve solo los nueve campos de hechos. Lanza ValueError si la
    tecnologia o el alcance no estan en su lista, o si falta el titulo
    o el resumen en espanol. La potencia nunca hace fallar la validacion.
    """
    if not isinstance(data, dict):
        raise ValueError("la respuesta no es un objeto JSON")
    if data.get("technology") not in TECHNOLOGIES:
        raise ValueError(f"technology fuera de la lista: {data.get('technology')!r}")
    if data.get("scope") not in SCOPES:
        raise ValueError(f"scope fuera de la lista: {data.get('scope')!r}")

    missing = [f for f in REQUIRED_TEXTS if not str(data.get(f) or "").strip()]
    if missing:
        raise ValueError(f"faltan campos obligatorios: {', '.join(missing)}")

    facts = {
        "technology": data["technology"],
        "scope": data["scope"],
        "capacity_kw": _to_capacity(data.get("capacity_kw")),
    }
    for field in REQUIRED_TEXTS + OPTIONAL_TEXTS:
        facts[field] = str(data.get(field) or "").strip()
    return facts


def extract_tender(tender: dict, client) -> dict | None:
    """
    Una llamada a Groq para una licitacion. Devuelve los hechos validados,
    o None si la respuesta no sirve o la llamada falla.
    Lanza DailyQuotaExceeded si la cuota diaria esta agotada.
    """
    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            max_tokens=GROQ_MAX_TOKENS,
            # Temperatura 0: la respuesta mas probable, sin azar. Con el valor por
            # defecto, dos licitaciones con el mismo texto daban hechos distintos.
            temperature=0,
            # Modo JSON: la API garantiza un objeto JSON valido, sin texto alrededor
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_message(tender)},
            ],
        )
        return validate_extraction(json.loads(response.choices[0].message.content))

    except json.JSONDecodeError as e:
        logger.error(f"La IA no devolvio JSON valido ({tender.get('id')}): {e}")
    except ValueError as e:
        # JSON valido pero fuera de las listas: se descarta y se reintenta otro dia
        logger.error(f"Extraccion descartada ({tender.get('id')}): {e}")
    except RateLimitError as e:
        # El SDK ya ha reintentado. Si el limite es diario, no se recupera hoy
        if "per day" in str(e):
            raise DailyQuotaExceeded(str(e)) from e
        logger.error(f"Limite por minuto de Groq tras {GROQ_MAX_RETRIES} reintentos: {e}")
    except Exception as e:
        logger.error(f"Error inesperado al extraer ({tender.get('id')}): {e}")
    return None


def make_extractor(delay_seconds: float = 0.5) -> Callable[[dict], dict | None]:
    """
    Devuelve una funcion que pide a la IA los hechos de una licitacion, con una
    pausa despues de cada llamada. La usa `radar retake`, que trabaja sobre un
    examen y no sobre la base de datos. Lanza RuntimeError si no hay clave.
    """
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY no configurada en .env")
    client = Groq(api_key=GROQ_API_KEY, max_retries=GROQ_MAX_RETRIES)

    def extract(tender: dict) -> dict | None:
        facts = extract_tender(tender, client)
        time.sleep(delay_seconds)
        return facts

    return extract


def extract_batch(
    tenders: list[dict],
    max_items: int,
    delay_seconds: float = 0.5,
    on_extraction: Callable[[dict], None] | None = None,
) -> tuple[list[dict], list[str]]:
    """
    Extrae los hechos de las primeras max_items licitaciones, en el orden recibido
    (el orden lo decide antes prioritize()).

    Devuelve (extracciones, avisos). Cada extraccion lleva la licitacion, la
    version del prompt, el modelo y la hora. Los avisos son textos para el
    registro de la ejecucion: si hay alguno, la ejecucion termina como partial.

    on_extraction se llama con cada extraccion en cuanto esta lista. El pipeline
    la usa para guardarla al momento: un lote tarda minutos, y si el proceso se
    corta a mitad no se debe perder lo ya hecho (ni la cuota gastada).
    """
    batch = tenders[:max_items]
    if not batch:
        return [], []
    if not GROQ_API_KEY:
        logger.error("GROQ_API_KEY no configurada en .env: no se extrae nada")
        return [], [f"GROQ_API_KEY no configurada: {len(batch)} licitaciones sin extraer"]

    client = Groq(api_key=GROQ_API_KEY, max_retries=GROQ_MAX_RETRIES)
    logger.info(f"Extraccion con IA ({GROQ_MODEL}, prompt {PROMPT_VERSION}): {len(batch)} licitaciones")

    rows, errors, failed = [], [], 0
    for i, tender in enumerate(batch):
        logger.info(f"Extrayendo [{i + 1}/{len(batch)}]: {(tender.get('title') or '')[:60]}")
        try:
            facts = extract_tender(tender, client)
        except DailyQuotaExceeded as e:
            remaining = len(batch) - i
            logger.error(f"Cuota diaria de Groq agotada, quedan {remaining} sin extraer: {e}")
            errors.append(f"Cuota diaria de Groq agotada: quedan {remaining} sin extraer")
            break

        if facts is None:
            failed += 1
        else:
            row = {
                **facts,
                "tender_id": tender.get("id"),
                "prompt_version": PROMPT_VERSION,
                "model": GROQ_MODEL,
                "extracted_at": datetime.now(timezone.utc).isoformat(),
            }
            rows.append(row)
            if on_extraction:
                on_extraction(row)

        if i < len(batch) - 1:
            time.sleep(delay_seconds)

    if failed:
        errors.append(f"{failed} extracciones fallidas (ver log)")
    logger.info(f"Extraccion terminada: {len(rows)}/{len(batch)} correctas")
    return rows, errors
