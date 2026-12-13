"""
Tests de la regla de palabras: tecnologia y alcance por las palabras del titulo
y de la descripcion, sin IA. Sin palabras de energia, la tecnologia es "other".
Sin palabras de alcance, el alcance lo pone la regla CPV.
"""
import pytest

from radar.ai_layer.extractor import SCOPES, TECHNOLOGIES
from radar.evaluation.words import word_facts


def tender(title, description="", cpv=("99999999",), nature="services", country="Spain"):
    return {"title": title, "description": description, "cpv_codes": list(cpv),
            "contract_nature": nature, "country": country}


@pytest.mark.parametrize("title, technology, scope", [
    ("Suministro de energía eléctrica en baja y alta tensión", "electricity_supply", "commodity"),
    ("Fourniture et acheminement d'électricité", "electricity_supply", "commodity"),
    ("Fornecimento de energia elétrica 100% Verde", "electricity_supply", "commodity"),
    ("Fornitura di energia elettrica per gli edifici comunali", "electricity_supply", "commodity"),
    ("Fourniture et acheminement de gaz naturel", "gas_supply", "commodity"),
    ("Suministro de biometano para el período 2027-2029", "gas_supply", "commodity"),
    ("Suministro de gasóleo C para calderas", "fuels", "commodity"),
    ("FOURNITURE DE CARBURANT", "fuels", "commodity"),
])
def test_energy_purchases_in_four_languages(title, technology, scope):
    assert word_facts(tender(title)) == {"technology": technology, "scope": scope}


@pytest.mark.parametrize("title, technology", [
    ("Instalación fotovoltaica de autoconsumo en el polideportivo", "solar_pv"),
    ("Installation de panneaux photovoltaïques sur la toiture", "solar_pv"),
    ("Parque eólico municipal", "wind"),
    ("Sistema de baterías para el edificio", "storage"),
    ("Puntos de recarga para vehículos eléctricos", "ev_charging"),
    ("Bornes de recharge pour véhicules électriques", "ev_charging"),
    ("Renovación del alumbrado público", "grid"),
    ("Nueva subestación de 66 kV", "grid"),
    ("Sustitución de calderas por bombas de calor", "heat"),
    ("Exploitation des installations de chauffage", "heat"),
    ("Auditoría energética de los edificios municipales", "efficiency"),
])
def test_technology_words(title, technology):
    assert word_facts(tender(title))["technology"] == technology


def test_a_specific_technology_wins_over_the_word_electricity():
    # "Energia electrica" va antes en la frase, pero lo que se compra es una planta solar
    facts = word_facts(tender("Ejecución de un sistema de generación de energía eléctrica "
                              "por medio de plantas solares fotovoltaicas"))
    assert facts["technology"] == "solar_pv"


def test_two_purchases_take_the_first_one_named():
    facts = word_facts(tender("Fourniture d'électricité et de gaz naturel"))
    assert facts["technology"] == "electricity_supply"


def test_the_title_decides_before_the_description():
    facts = word_facts(tender("Suministro de gasóleo C", "Para los circuitos de calefacción del museo"))
    assert facts["technology"] == "fuels"


def test_the_description_decides_when_the_title_says_nothing():
    facts = word_facts(tender("Lote 3", "Instalación fotovoltaica en la cubierta"))
    assert facts["technology"] == "solar_pv"


def test_only_the_text_the_ai_gets_is_read():
    # La IA recibe 500 caracteres de la descripcion; la regla lee los mismos
    facts = word_facts(tender("Lote 3", "x" * 500 + " instalación fotovoltaica"))
    assert facts["technology"] == "other"


@pytest.mark.parametrize("title", [
    "Suministro de grasas, aceites y lubricantes para la flota",
    "Fornitura di oli idraulici",
    "Fourniture de pneumatiques et de lubrifiants",
])
def test_lubricants_and_tyres_are_not_energy(title):
    assert word_facts(tender(title, cpv=("09211000",), nature="supplies")) == {
        "technology": "other", "scope": "equipment"}


@pytest.mark.parametrize("title, scope", [
    ("Suministro e instalación de placas fotovoltaicas", "build"),
    ("Obras de la planta fotovoltaica", "build"),
    ("Travaux d'installation de panneaux photovoltaïques", "build"),
    ("Suministro de módulos fotovoltaicos", "equipment"),
    ("Mantenimiento de las instalaciones fotovoltaicas", "maintenance"),
    ("Exploitation et maintenance des installations de chauffage", "maintenance"),
    ("Asistencia técnica para el proyecto de planta fotovoltaica", "consulting"),
    ("Assistance à maîtrise d'ouvrage pour un projet photovoltaïque", "consulting"),
])
def test_scope_words(title, scope):
    assert word_facts(tender(title))["scope"] == scope


def test_a_supply_with_installation_is_a_build():
    # "Suministro" va primero, pero la palabra de obra manda sobre la de compra
    assert word_facts(tender("Suministro, montaje y puesta en marcha de baterías"))["scope"] == "build"


def test_the_first_scope_word_of_the_title_wins():
    facts = word_facts(tender("Asistencia técnica para la obra y el mantenimiento del alumbrado"))
    assert facts["scope"] == "consulting"


def test_the_english_category_that_ted_puts_before_the_title_is_not_read():
    # TED escribe "Pais - nombre del codigo CPV - titulo". Ese nombre es el CPV, no el texto
    title = "Spain – Electricity, heating, solar and nuclear energy – Suministro de gas natural"
    assert word_facts(tender(title))["technology"] == "gas_supply"


def test_a_dash_inside_a_title_without_country_is_kept():
    facts = word_facts(tender("Lote 1 – Suministro de gas natural – Lote 2", country="Spain"))
    assert facts["technology"] == "gas_supply"


def test_without_energy_words_the_technology_is_other():
    # En el examen 1, fiarse del codigo CPV cuando el texto no nombra la energia falla mas que acierta:
    # una obra de un colegio lleva un codigo secundario de electricidad y no es de energia
    facts = word_facts(tender("Travaux de réhabilitation du groupe scolaire", cpv=("45214200", "09310000"),
                              nature="works"))
    assert facts == {"technology": "other", "scope": "build"}


def test_without_scope_words_the_cpv_rule_gives_the_scope():
    facts = word_facts(tender("Expediente 2026/14", cpv=("50721000",), nature="services"))
    assert facts == {"technology": "other", "scope": "maintenance"}


def test_words_give_the_technology_and_the_cpv_rule_gives_the_scope():
    facts = word_facts(tender("Planta fotovoltaica", cpv=("45261215",), nature="works"))
    assert facts == {"technology": "solar_pv", "scope": "build"}


def test_a_word_inside_a_longer_word_does_not_count():
    # "gas" dentro de "gastos" no es gas
    facts = word_facts(tender("Gastos de representación", cpv=("79000000",)))
    assert facts["technology"] == "other"


def test_missing_texts_do_not_break_the_rule():
    facts = word_facts({"title": None, "description": None, "cpv_codes": [], "contract_nature": None})
    assert facts["technology"] in TECHNOLOGIES and facts["scope"] in SCOPES


def test_every_answer_is_in_the_closed_lists():
    from radar.evaluation.words import SCOPE_WORDS, TECHNOLOGY_WORDS
    assert {technology for _, technology, _ in TECHNOLOGY_WORDS} <= set(TECHNOLOGIES)
    assert set(SCOPE_WORDS) <= set(SCOPES)


def test_a_supply_in_the_title_is_a_build_when_the_description_says_installation():
    # La regla del prompt: si el contrato incluye la instalacion, es una obra aunque el titulo diga suministro
    facts = word_facts(tender("Suministro de equipos fotovoltaicos",
                              "Incluye la instalación y la puesta en marcha de los equipos"))
    assert facts["scope"] == "build"
