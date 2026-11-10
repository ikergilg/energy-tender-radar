"""
Modulo de analisis con IA: envia licitaciones a un modelo de Groq (GROQ_MODEL en .env) y extrae inteligencia.
Groq es gratuito para desarrollo y usa modelos open source de alta calidad.
"""
import json
import time
from loguru import logger
from groq import Groq, RateLimitError

from config.settings import GROQ_API_KEY, GROQ_MODEL, GROQ_MAX_TOKENS, GROQ_MAX_RETRIES


class DailyQuotaExceeded(Exception):
    """La cuota diaria de Groq esta agotada: reintentar no sirve hasta el dia siguiente."""


# Campos sin los que un analisis no sirve: el dashboard filtra y ordena por ellos
REQUIRED_FIELDS = ("technology", "strategic_score", "target_company",
                   "market_signal", "title_es")

# Caracteres de la descripcion que se envian a la IA (mas texto = mas tokens de cuota)
DESCRIPTION_MAX_CHARS = 500


SYSTEM_PROMPT = """Eres un analista experto en el mercado energetico europeo.
Tu tarea es analizar licitaciones publicas del sector energia y extraer inteligencia estructurada.

Cuando recibas los datos de una licitacion, responde UNICAMENTE con un objeto JSON valido.
No incluyas texto antes ni despues del JSON. No uses bloques de codigo markdown.

El JSON debe tener exactamente estos campos:
{
  "technology": "string — tecnologia energetica principal (ej: Solar PV, Wind Onshore, Electricity Grid, Diesel, Natural Gas, Energy Efficiency, Other)",
  "strategic_score": integer — relevancia estrategica del 1 (baja) al 5 (alta),
  "strategic_reason": "string — una frase explicando el score EN ESPAÑOL",
  "strategic_reason_en": "string — misma frase EN INGLES",
  "strategic_reason_ca": "string — misma frase EN CATALAN",
  "target_company": "string — tipo de empresa que deberia presentarse (ej: EPC Contractor, Energy Supplier, Engineering Consultant, O&M Provider)",
  "market_signal": "string — señal de mercado EN ESPAÑOL (max 2 frases)",
  "market_signal_en": "string — misma señal EN INGLES",
  "market_signal_ca": "string — misma señal EN CATALAN",
  "title_es": "string — titulo de la licitacion traducido al ESPAÑOL",
  "title_en": "string — titulo de la licitacion traducido al INGLES",
  "title_ca": "string — titulo de la licitacion traducido al CATALAN",
  "language_detected": "string — idioma original del titulo"
}"""


def build_user_message(tender: dict) -> str:
    """
    Construye el mensaje de usuario con los datos de la licitacion.
    """
    budget = tender.get("budget")
    if isinstance(budget, (int, float)):
        budget_text = f"{budget:,.0f} {tender.get('currency') or ''}".strip()
    else:
        budget_text = "No disponible"
    description = (tender.get("description") or "No disponible")[:DESCRIPTION_MAX_CHARS]

    return f"""Analiza esta licitacion energetica europea:

ID: {tender.get('id', 'N/A')}
Titulo: {tender.get('title', 'N/A')}
Categoria CPV: {tender.get('category', 'N/A')}
Codigos CPV: {tender.get('cpv_codes', [])}
Pais: {tender.get('country', 'N/A')}
Autoridad contratante: {tender.get('authority', 'N/A')}
Fecha publicacion: {tender.get('publication_date', 'N/A')}

Fecha limite presentacion: {tender.get('deadline') or 'No disponible'}
Presupuesto estimado: {budget_text}
Descripcion: {description}

Responde unicamente con el JSON estructurado."""


def validate_analysis(analysis) -> dict:
    """
    Comprueba que la respuesta de la IA sirve para guardarla en la base de datos.
    Devuelve el analisis con el score como entero. Lanza ValueError si no es valido.
    Un modelo puede devolver JSON bien formado y aun asi incompleto o con valores absurdos.
    """
    if not isinstance(analysis, dict):
        raise ValueError("la respuesta no es un objeto JSON")

    missing = [
        field for field in REQUIRED_FIELDS
        if analysis.get(field) is None or str(analysis[field]).strip() == ""
    ]
    if missing:
        raise ValueError(f"faltan campos obligatorios: {', '.join(missing)}")

    score = analysis["strategic_score"]
    # "4" y 4.0 son un 4 valido mal escrito; 4.5, True o "alto" no son un score
    if isinstance(score, str) and score.strip().isdigit():
        score = int(score)
    elif isinstance(score, float) and score.is_integer():
        score = int(score)
    if type(score) is not int or not 1 <= score <= 5:
        raise ValueError(
            f"strategic_score debe ser un entero de 1 a 5, no {analysis['strategic_score']!r}"
        )

    return {**analysis, "strategic_score": score}


def analyze_tender(tender: dict, client: Groq) -> dict | None:
    """
    Envia una licitacion a Groq/Llama y devuelve el analisis como diccionario.
    """
    try:
        logger.debug(f"Analizando: {tender.get('id')} — {tender.get('title','')[:50]}")

        response = client.chat.completions.create(
            model=GROQ_MODEL,
            max_tokens=GROQ_MAX_TOKENS,
            # Modo JSON: la API garantiza un objeto JSON valido, sin texto alrededor
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_message(tender)}
            ]
        )

        raw_response = response.choices[0].message.content.strip()
        analysis = validate_analysis(json.loads(raw_response))

        logger.debug(f"Analisis OK — score: {analysis.get('strategic_score')}/5")
        return analysis

    except json.JSONDecodeError as e:
        logger.error(f"La IA no devolvio JSON valido: {e}")
        return None
    except ValueError as e:
        # JSON valido pero inservible: se descarta y se reintentara en otra ejecucion
        logger.error(f"Analisis IA descartado ({tender.get('id')}): {e}")
        return None
    except RateLimitError as e:
        # El SDK ya ha reintentado; si el limite es diario no se recupera en esta ejecucion
        if "per day" in str(e):
            raise DailyQuotaExceeded(str(e)) from e
        logger.error(f"Limite por minuto de Groq tras {GROQ_MAX_RETRIES} reintentos: {e}")
        return None
    except Exception as e:
        logger.error(f"Error inesperado al analizar licitacion: {e}")
        return None


def analyze_batch(
    tenders: list[dict],
    max_items: int = 5,
    delay_seconds: float = 0.5,
    skip_ids: set[str] = frozenset(),
) -> list[dict]:
    """
    Analiza con Groq las primeras max_items licitaciones que no esten en skip_ids
    (las ya analizadas en ejecuciones anteriores).
    delay_seconds: pausa entre llamadas (Groq es muy rapido)
    Devuelve siempre todas las licitaciones, en el mismo orden, para guardarlas.
    Las que tocaba analizar y no se pudo llevan ai_failed=True.
    """
    pending = [t for t in tenders if t.get("id") not in skip_ids][:max_items]
    skipped = sum(1 for t in tenders if t.get("id") in skip_ids)
    if skipped:
        logger.info(f"{skipped} licitaciones ya analizadas en ejecuciones previas: se omiten")

    if not GROQ_API_KEY:
        logger.error("GROQ_API_KEY no configurada en .env — se guardan sin analisis IA")
        analyses = {}
    else:
        analyses = _analyze_pending(pending, delay_seconds)

    pending_ids = {t.get("id") for t in pending}
    results = []
    for tender in tenders:
        tid = tender.get("id")
        if tid in analyses:
            results.append({**tender, "ai_analysis": analyses[tid], "ai_analyzed": True})
        elif tid in pending_ids:
            results.append({**_without_analysis(tender), "ai_failed": True})
        else:
            results.append(_without_analysis(tender))
    return results


def _analyze_pending(pending: list[dict], delay_seconds: float) -> dict:
    """
    Llama a Groq para cada licitacion pendiente. Devuelve {id: analisis} de las que salieron bien.
    """
    client = Groq(api_key=GROQ_API_KEY, max_retries=GROQ_MAX_RETRIES)
    analyses = {}

    logger.info(f"Iniciando analisis IA ({GROQ_MODEL}) de {len(pending)} licitaciones...")

    for i, tender in enumerate(pending, 1):
        logger.info(f"Analizando [{i}/{len(pending)}]: {tender.get('title','')[:60]}")
        try:
            analysis = analyze_tender(tender, client)
        except DailyQuotaExceeded as e:
            logger.error(f"Cuota diaria de Groq agotada, quedan {len(pending) - i + 1} "
                         f"sin analizar: {e}")
            break

        if analysis:
            analyses[tender.get("id")] = analysis

        if i < len(pending):
            time.sleep(delay_seconds)

    logger.info(f"Analisis completado: {len(analyses)}/{len(pending)} exitosos")
    return analyses


def _without_analysis(tender: dict) -> dict:
    return {**tender, "ai_analysis": None, "ai_analyzed": False}
