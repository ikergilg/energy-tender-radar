"""
Tests de las condiciones del pliego que PLACSP publica como datos.

El fichero tests/fixtures/placsp/condiciones.atom son tres entradas reales del
2026-11-30 al 2026-12-03, recortadas: se han quitado los datos de contacto y
los lotes a partir del tercero. No llaman a la red.
"""
from pathlib import Path

from radar.ingestion.placsp_fetcher import parse_feed

FIXTURES = Path(__file__).parent / "fixtures" / "placsp"

HEAD = """<?xml version='1.0' encoding='utf-8'?>
<feed xmlns="http://www.w3.org/2005/Atom"
 xmlns:cac="urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2"
 xmlns:cac-place-ext="urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2"
 xmlns:cbc-place-ext="urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonBasicComponents-2">
 <entry>
  <id>https://contrataciondelestado.es/sindicacion/licitacionesPerfilContratante/1</id>
  <title>Obra de prueba</title>
  <updated>2026-12-03T10:00:00.000+01:00</updated>
  <cac-place-ext:ContractFolderStatus>
   <cbc-place-ext:ContractFolderStatusCode>PUB</cbc-place-ext:ContractFolderStatusCode>
   <cac:ProcurementProject>
    <cbc:Name>Obra de prueba</cbc:Name>
    <cac:RequiredCommodityClassification>
     <cbc:ItemClassificationCode>09331200</cbc:ItemClassificationCode>
    </cac:RequiredCommodityClassification>
   </cac:ProcurementProject>
   %s
  </cac-place-ext:ContractFolderStatus>
 </entry>
</feed>"""


def terms_of(tender_id: str) -> dict:
    feed = parse_feed((FIXTURES / "condiciones.atom").read_bytes(), "PLACSP-")
    return next(item["tender"]["terms"] for item in feed.items if item["id"] == tender_id)


def terms_from(inner: str) -> dict:
    feed = parse_feed((HEAD % inner).encode("utf-8"), "PLACSP-")
    return feed.items[0]["tender"]["terms"]


# --- Entradas reales ---

def test_award_criteria_keep_their_weight_and_say_what_kind_they_are():
    award = terms_of("PLACSP-21026955")["award"]
    assert len(award) == 5
    assert {"kind": "price", "text": "MEJOR PROPUESTA ECONÓMICA", "weight": 49.0} in award
    assert sorted(item["weight"] for item in award if item["kind"] == "auto") == [5.0, 10.0, 11.0, 25.0]
    assert sum(item["weight"] for item in award) == 100


def test_a_criterion_that_needs_a_judgement_is_marked():
    award = terms_of("PLACSP-20914000")["award"]
    assert {"kind": "judgement", "text": "Memoria técnica", "weight": 20.0} in award
    assert [item["weight"] for item in award if item["kind"] == "price"] == [35.0]


def test_guarantees_say_their_kind_and_their_rate():
    assert terms_of("PLACSP-21026955")["guarantees"] == [
        {"kind": "special", "rate": 10.0, "amount": None},
        {"kind": "final", "rate": 5.0, "amount": None},
    ]


def test_solvency_keeps_the_kind_the_official_code_and_the_text():
    solvency = terms_of("PLACSP-20914000")["solvency"]
    kinds = {(item["kind"], item["code"]) for item in solvency}
    assert kinds == {("technical", "OSR-COMPTASK"), ("economic", "5")}
    economic = next(item for item in solvency if item["kind"] == "economic")
    assert economic["text"].startswith("Los licitadores deberán acreditar un volumen anual de negocios")
    assert len(economic["text"]) <= 400
    assert economic["threshold"] is None


def test_duration_keeps_the_number_and_the_unit():
    assert terms_of("PLACSP-21026955")["duration"] == {"value": 3.0, "unit": "ANN"}


def test_documents_are_the_two_pliegos_first_and_then_the_rest():
    documents = terms_of("PLACSP-21026955")["documents"]
    assert [(doc["kind"], doc["name"]) for doc in documents[:2]] == [("pcap", "PCAP.pdf"), ("ppt", "PPT.pdf")]
    assert all(doc["kind"] == "other" for doc in documents[2:])
    assert len(documents) == 8
    assert all(doc["url"].startswith("https://contrataciondelestado.es/") for doc in documents)


def test_a_tender_in_lots_takes_the_criteria_of_its_first_lot_and_says_so():
    terms = terms_of("PLACSP-20863999")
    assert terms["lots"] == 2
    assert terms["per_lot"] is True
    assert terms["award"]
    assert terms["guarantees"] == [{"kind": "final", "rate": 5.0, "amount": None}]


def test_a_tender_without_lots_does_not_carry_the_lot_keys():
    terms = terms_of("PLACSP-21026955")
    assert "lots" not in terms and "per_lot" not in terms


def test_an_entry_from_the_old_fixtures_has_empty_terms():
    feed = parse_feed((FIXTURES / "perfiles_head.atom").read_bytes(), "PLACSP-")
    tender = next(item["tender"] for item in feed.items if item["id"] == "PLACSP-21017774")
    assert tender["terms"] == {}


# --- Casos que las entradas reales del recorte no traen ---

def test_required_classification_is_a_list_of_codes():
    terms = terms_from("""
   <cac:TenderingTerms>
    <cac:TendererQualificationRequest>
     <cac:RequiredBusinessClassificationScheme>
      <cbc:ID>RequiredBusinessProfileCode</cbc:ID>
      <cac:ClassificationCategory><cbc:CodeValue>C9-1</cbc:CodeValue></cac:ClassificationCategory>
      <cac:ClassificationCategory><cbc:CodeValue>I9-3</cbc:CodeValue></cac:ClassificationCategory>
     </cac:RequiredBusinessClassificationScheme>
    </cac:TendererQualificationRequest>
   </cac:TenderingTerms>""")
    assert terms["classification"] == ["C9-1", "I9-3"]


def test_a_threshold_and_a_guarantee_amount_are_numbers():
    terms = terms_from("""
   <cac:TenderingTerms>
    <cac:RequiredFinancialGuarantee>
     <cbc:GuaranteeTypeCode>1</cbc:GuaranteeTypeCode>
     <cbc:LiabilityAmount currencyID="EUR">1500.5</cbc:LiabilityAmount>
    </cac:RequiredFinancialGuarantee>
    <cac:TendererQualificationRequest>
     <cac:FinancialEvaluationCriteria>
      <cbc:EvaluationCriteriaTypeCode>5</cbc:EvaluationCriteriaTypeCode>
      <cbc:Description>Volumen anual de negocios</cbc:Description>
      <cbc:ThresholdQuantity>134009</cbc:ThresholdQuantity>
     </cac:FinancialEvaluationCriteria>
    </cac:TendererQualificationRequest>
   </cac:TenderingTerms>""")
    assert terms["guarantees"] == [{"kind": "provisional", "rate": None, "amount": 1500.5}]
    assert terms["solvency"] == [
        {"kind": "economic", "code": "5", "text": "Volumen anual de negocios", "threshold": 134009.0}]


def test_a_document_link_that_is_not_a_web_address_is_dropped():
    terms = terms_from("""
   <cac:LegalDocumentReference>
    <cbc:ID>PCAP.pdf</cbc:ID>
    <cac:Attachment><cac:ExternalReference><cbc:URI>javascript:alert(1)</cbc:URI></cac:ExternalReference></cac:Attachment>
   </cac:LegalDocumentReference>
   <cac:TechnicalDocumentReference>
    <cbc:ID>PPT.pdf</cbc:ID>
    <cac:Attachment><cac:ExternalReference><cbc:URI>https://contrataciondelestado.es/doc?x=1</cbc:URI></cac:ExternalReference></cac:Attachment>
   </cac:TechnicalDocumentReference>""")
    assert terms["documents"] == [
        {"kind": "ppt", "name": "PPT.pdf", "url": "https://contrataciondelestado.es/doc?x=1"}]


def test_long_texts_are_cut_and_lists_have_a_limit():
    criteria = "".join(f"""
     <cac:AwardingCriteria>
      <cbc:AwardingCriteriaTypeCode>OBJ</cbc:AwardingCriteriaTypeCode>
      <cbc:Description>{'criterio ' * 80}{i}</cbc:Description>
      <cbc:AwardingCriteriaSubTypeCode>2</cbc:AwardingCriteriaSubTypeCode>
      <cbc:WeightNumeric>1</cbc:WeightNumeric>
     </cac:AwardingCriteria>""" for i in range(30))
    terms = terms_from(f"<cac:TenderingTerms><cac:AwardingTerms>{criteria}</cac:AwardingTerms></cac:TenderingTerms>")
    assert len(terms["award"]) == 20
    assert all(len(item["text"]) <= 200 for item in terms["award"])


def test_a_weight_that_is_not_a_number_is_empty():
    terms = terms_from("""
   <cac:TenderingTerms><cac:AwardingTerms>
     <cac:AwardingCriteria>
      <cbc:AwardingCriteriaTypeCode>SUBJ</cbc:AwardingCriteriaTypeCode>
      <cbc:Description>Memoria</cbc:Description>
      <cbc:WeightNumeric>mucho</cbc:WeightNumeric>
     </cac:AwardingCriteria>
   </cac:AwardingTerms></cac:TenderingTerms>""")
    assert terms["award"] == [{"kind": "judgement", "text": "Memoria", "weight": None}]
