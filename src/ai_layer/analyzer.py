"""
Modulo de analisis con IA: envia licitaciones a un modelo de Groq (GROQ_MODEL en .env) y extrae inteligencia.
Groq es gratuito para desarrollo y usa modelos open source de alta calidad.
"""
import json
import time
from loguru import logger
from groq import Groq

from config.settings import GROQ_API_KEY, GROQ_MODEL, GROQ_MAX_TOKENS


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
    return f"""Analiza esta licitacion energetica europea:

ID: {tender.get('id', 'N/A')}
Titulo: {tender.get('title', 'N/A')}
Categoria CPV: {tender.get('category', 'N/A')}
Codigos CPV: {tender.get('cpv_codes', [])}
Pais: {tender.get('country', 'N/A')}
Autoridad contratante: {tender.get('authority', 'N/A')}
Fecha publicacion: {tender.get('publication_date', 'N/A')}

Fecha limite presentacion: {tender.get('deadline', 'No disponible')}
Presupuesto estimado: {tender.get('budget', 'No disponible')}
Descripcion: {tender.get('description', 'No disponible')[:300]}

Responde unicamente con el JSON estructurado."""


def analyze_tender(tender: dict, client: Groq) -> dict | None:
    """
    Envia una licitacion a Groq/Llama y devuelve el analisis como diccionario.
    """
    try:
        logger.debug(f"Analizando: {tender.get('id')} — {tender.get('title','')[:50]}")

        response = client.chat.completions.create(
            model=GROQ_MODEL,
            max_tokens=GROQ_MAX_TOKENS,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_message(tender)}
            ]
        )

        raw_response = response.choices[0].message.content.strip()
        analysis = json.loads(raw_response)

        logger.debug(f"Analisis OK — score: {analysis.get('strategic_score')}/5")
        return analysis

    except json.JSONDecodeError as e:
        logger.error(f"La IA no devolvio JSON valido: {e}")
        return None
    except Exception as e:
        logger.error(f"Error inesperado al analizar licitacion: {e}")
        return None


def analyze_batch(
    tenders: list[dict],
    max_items: int = 5,
    delay_seconds: float = 0.5
) -> list[dict]:
    """
    Analiza un lote de licitaciones con Groq.
    max_items: cuantas licitaciones analizar (las demas se devuelven sin analisis)
    delay_seconds: pausa entre llamadas (Groq es muy rapido)
    Devuelve siempre todas las licitaciones, para que se guarden en la base de datos.
    """
    if not GROQ_API_KEY:
        logger.error("GROQ_API_KEY no configurada en .env — se guardan sin analisis IA")
        return [_without_analysis(t) for t in tenders]

    client = Groq(api_key=GROQ_API_KEY)
    subset = tenders[:max_items]
    results = []

    logger.info(f"Iniciando analisis IA ({GROQ_MODEL}) de {len(subset)} licitaciones...")

    for i, tender in enumerate(subset, 1):
        logger.info(f"Analizando [{i}/{len(subset)}]: {tender.get('title','')[:60]}")
        analysis = analyze_tender(tender, client)

        if analysis:
            results.append({**tender, "ai_analysis": analysis, "ai_analyzed": True})
        else:
            results.append(_without_analysis(tender))

        if i < len(subset):
            time.sleep(delay_seconds)

    success = sum(1 for r in results if r["ai_analyzed"])
    logger.info(f"Analisis completado: {success}/{len(subset)} exitosos")

    results += [_without_analysis(t) for t in tenders[max_items:]]
    return results


def _without_analysis(tender: dict) -> dict:
    return {**tender, "ai_analysis": None, "ai_analyzed": False}
