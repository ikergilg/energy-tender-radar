"""
Tests de la regla sin IA: tecnologia y alcance deducidos del codigo CPV y del
tipo de contrato, sin leer el texto de la licitacion.
"""
import pytest

from radar.ai_layer.extractor import SCOPES, TECHNOLOGIES
from radar.evaluation.baseline import TECHNOLOGY_RULES, baseline_facts


@pytest.mark.parametrize("name, codes, nature, technology, scope", [
    ("electricity_supply", ["09310000"], "supplies", "electricity_supply", "commodity"),
    ("natural_gas", ["09123000"], "supplies", "gas_supply", "commodity"),
    ("longest_prefix_wins", ["09122000"], "supplies", "fuels", "commodity"),
    ("diesel", ["09134200"], "supplies", "fuels", "commodity"),
    ("solar_panels_are_equipment_not_commodity", ["09331200"], "supplies", "solar_pv", "equipment"),
    ("solar_roof_work", ["45261215"], "works", "solar_pv", "build"),
    ("batteries", ["31440000"], "supplies", "storage", "equipment"),
    ("energy_services", ["71314300"], "services", "efficiency", "consulting"),
    ("heating_maintenance", ["50720000"], "services", "heat", "maintenance"),
    ("unknown_code", ["34300000"], "supplies", "other", "equipment"),
    ("no_codes", [], "services", "other", "maintenance"),
    ("first_code_with_a_rule_decides", ["24951200", "09134200"], "supplies", "fuels", "commodity"),
    ("mixed_nature_with_works_is_build", ["31321000"], "services,supplies,works", "grid", "build"),
    ("missing_nature", ["45315300"], None, "grid", "build"),
])
def test_baseline(name, codes, nature, technology, scope):
    assert baseline_facts(codes, nature) == {"technology": technology, "scope": scope}


def test_every_rule_uses_the_closed_list():
    for prefix, technology in TECHNOLOGY_RULES:
        assert prefix.isdigit(), prefix
        assert technology in TECHNOLOGIES, technology


def test_scope_is_always_in_the_closed_list():
    for nature in (None, "", "works", "supplies", "services", "otra cosa"):
        for codes in ([], ["09310000"], ["45000000"], ["50000000"], ["71000000"], ["30000000"]):
            assert baseline_facts(codes, nature)["scope"] in SCOPES
