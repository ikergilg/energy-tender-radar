"""
Las condiciones del pliego que PLACSP publica como datos.

Cada licitacion de PLACSP trae, ademas del titulo y el importe, lo que el
organismo escribio en el formulario del anuncio: como se adjudica (criterios
y pesos), que solvencia pide, que garantias, cuanto dura y donde estan los
pliegos en PDF. Aqui se leen esos datos tal cual. No hay IA: es una
traduccion de campos.

Dos limites que conviene saber:
  - Son lo que el organismo escribio en el formulario. El documento que
    obliga es el pliego. A veces el formulario solo dice "ver clausula 21".
  - En una licitacion por lotes, los criterios van en cada lote. Se toman
    los del primer lote y se avisa (per_lot).

Listas oficiales de codigos (CODICE):
  - GuaranteeTypeCode-1.04: 1 provisional, 2 definitiva, 3 especial.
  - AwardingCriteriaCode-2.0: OBJ evaluable con formulas, SUBJ juicio de valor.
  - AwardingCriteriaAutomaticallyEvaluatedSubTypeCode-2.09: 1 precio.
  - FinancialCapabilityTypeCode-2.0 y TechnicalCapabilityTypeCode-2.0: el
    codigo de cada criterio de solvencia se guarda sin traducir.
"""
import html

NS = {
    "cbc": "urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2",
}

GUARANTEE_KINDS = {"1": "provisional", "2": "final", "3": "special"}
# Elemento del XML de cada tipo de documento. El orden es el de la lista final
DOCUMENT_KINDS = (
    ("cac:LegalDocumentReference", "pcap"),
    ("cac:TechnicalDocumentReference", "ppt"),
    ("cac:AdditionalDocumentReference", "other"),
)

# Limites: el texto viene de fuera y acaba en la pagina y en el estado publicado
MAX_ITEMS = 20
MAX_DOCUMENTS = 12
MAX_CRITERION_CHARS = 200
MAX_SOLVENCY_CHARS = 400
MAX_NAME_CHARS = 120
MAX_URL_CHARS = 600


def _text(element, path: str, limit: int | None = None) -> str:
    found = element.find(path, NS) if element is not None else None
    text = " ".join(html.unescape(found.text or "").split()) if found is not None else ""
    if limit is not None and len(text) > limit:
        return text[:limit - 1].rstrip() + "…"
    return text


def _number(element, path: str) -> float | None:
    try:
        return float(_text(element, path))
    except ValueError:
        return None


def _award(terms) -> list[dict]:
    criteria = []
    for item in terms.iterfind("cac:AwardingTerms/cac:AwardingCriteria", NS):
        if _text(item, "cbc:AwardingCriteriaTypeCode") == "SUBJ":
            kind = "judgement"
        elif _text(item, "cbc:AwardingCriteriaSubTypeCode") == "1":
            kind = "price"
        else:
            kind = "auto"
        criteria.append({
            "kind": kind,
            "text": _text(item, "cbc:Description", MAX_CRITERION_CHARS),
            "weight": _number(item, "cbc:WeightNumeric"),
        })
    return criteria[:MAX_ITEMS]


def _solvency(terms) -> list[dict]:
    request = terms.find("cac:TendererQualificationRequest", NS)
    if request is None:
        return []
    criteria = []
    for path, kind in (("cac:FinancialEvaluationCriteria", "economic"),
                       ("cac:TechnicalEvaluationCriteria", "technical")):
        for item in request.iterfind(path, NS):
            criteria.append({
                "kind": kind,
                "code": _text(item, "cbc:EvaluationCriteriaTypeCode", 30),
                "text": _text(item, "cbc:Description", MAX_SOLVENCY_CHARS),
                "threshold": _number(item, "cbc:ThresholdQuantity"),
            })
    return criteria[:MAX_ITEMS]


def _classification(terms) -> list[str]:
    path = ("cac:TendererQualificationRequest/cac:RequiredBusinessClassificationScheme/"
            "cac:ClassificationCategory/cbc:CodeValue")
    codes = [" ".join((code.text or "").split())[:20] for code in terms.iterfind(path, NS)]
    return [code for code in dict.fromkeys(codes) if code][:MAX_ITEMS]


def _guarantees(terms) -> list[dict]:
    guarantees = []
    for item in terms.iterfind("cac:RequiredFinancialGuarantee", NS):
        kind = GUARANTEE_KINDS.get(_text(item, "cbc:GuaranteeTypeCode"))
        if kind:
            guarantees.append({
                "kind": kind,
                "rate": _number(item, "cbc:AmountRate"),
                "amount": _number(item, "cbc:LiabilityAmount"),
            })
    return guarantees[:MAX_ITEMS]


def _documents(folder) -> list[dict]:
    documents = []
    for path, kind in DOCUMENT_KINDS:
        for item in folder.iterfind(path, NS):
            url = _text(item, "cac:Attachment/cac:ExternalReference/cbc:URI")
            # La direccion acaba en un enlace de la pagina: solo vale una direccion web
            if not url.startswith(("https://", "http://")) or len(url) > MAX_URL_CHARS:
                continue
            documents.append({"kind": kind, "name": _text(item, "cbc:ID", MAX_NAME_CHARS), "url": url})
    return documents[:MAX_DOCUMENTS]


def read_terms(folder) -> dict:
    """
    Condiciones de una licitacion (elemento ContractFolderStatus). Solo lleva
    las claves que tienen datos: una licitacion sin condiciones da {}.
    """
    terms: dict = {}
    own = folder.find("cac:TenderingTerms", NS)
    lots = folder.findall("cac:ProcurementProjectLot", NS)
    first_lot = lots[0].find("cac:TenderingTerms", NS) if lots else None

    award = _award(own) if own is not None else []
    solvency = _solvency(own) if own is not None else []
    if first_lot is not None and not award:
        award = _award(first_lot)
        if award:
            terms["per_lot"] = True
            solvency = solvency or _solvency(first_lot)
    if award:
        terms["award"] = award
    if solvency:
        terms["solvency"] = solvency

    if own is not None:
        classification = _classification(own)
        if classification:
            terms["classification"] = classification
        guarantees = _guarantees(own)
        if guarantees:
            terms["guarantees"] = guarantees

    duration = folder.find("cac:ProcurementProject/cac:PlannedPeriod/cbc:DurationMeasure", NS)
    if duration is not None:
        try:
            terms["duration"] = {"value": float(duration.text), "unit": (duration.get("unitCode") or "")[:5]}
        except (TypeError, ValueError):
            pass

    if lots:
        terms["lots"] = len(lots)
    documents = _documents(folder)
    if documents:
        terms["documents"] = documents
    return terms
