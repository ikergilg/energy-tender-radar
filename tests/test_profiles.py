import pytest
from radar.scoring.profiles import Profile, load_profiles, parse_profile, priority_countries

BASE = {"name": "Prueba", "countries": {"home": ["Spain"]}}

def test_bundled_profiles_load_in_alphabetical_order():
    assert list(load_profiles(extra_dir=None)) == ["comercializadora", "epc_fotovoltaico", "ingenieria"]

def test_epc_profile_has_the_designed_values():
    p = load_profiles()["epc_fotovoltaico"]
    assert p.name == "EPC fotovoltaico y almacenamiento"
    assert p.home_countries == ("Spain", "Portugal") and p.secondary_countries == ("France", "Italy")
    assert p.technologies == ("solar_pv", "storage") and p.scopes == ("build",)
    assert p.exclude_scopes == ("commodity", "support")
    assert (p.min_value_eur, p.max_value_eur, p.min_days_to_deadline) == (300000, 20000000, 10)

def test_defaults_for_optional_fields():
    p = parse_profile("x", BASE)
    assert p == Profile("x", "Prueba", ("Spain",), (), (), (), (), None, None, 0)

@pytest.mark.parametrize("change, fragment", [
    ({"technologies": ["solar_pb"]}, "solar_pb"),
    ({"scopes": ["obra"]}, "obra"),
    ({"exclude_scopes": ["nada"]}, "nada"),
    ({"name": ""}, "name"),
    ({"countries": {"home": []}}, "home"),
    ({"countries": {}}, "home"),
])
def test_a_typo_in_a_profile_is_an_error_that_names_file_and_value(change, fragment):
    with pytest.raises(ValueError, match=fragment) as error:
        parse_profile("mi_perfil", {**BASE, **change})
    assert "mi_perfil" in str(error.value)

def test_profiles_in_the_home_folder_are_added_and_can_replace(tmp_path):
    (tmp_path / "propio.toml").write_text('name = "Propio"\n[countries]\nhome = ["Germany"]\n', encoding="utf-8")
    (tmp_path / "ingenieria.toml").write_text('name = "Otra"\n[countries]\nhome = ["Spain"]\n', encoding="utf-8")
    profiles = load_profiles(extra_dir=tmp_path)
    assert profiles["propio"].home_countries == ("Germany",)
    assert profiles["ingenieria"].name == "Otra" and len(profiles) == 4

def test_priority_countries_is_the_union_sorted():
    assert priority_countries(load_profiles().values()) == ("France", "Italy", "Portugal", "Spain")


def test_every_bundled_profile_discards_support_schemes():
    # En una subasta de ayudas a productores el organismo no compra nada: ninguna empresa oferta ahi
    from radar.scoring.score import score_tender
    for profile in load_profiles().values():
        tender = {"country": profile.home_countries[0], "deadline": "2027-06-30",
                  "technology": profile.technologies[0], "scope": "support", "budget_eur": None}
        result = score_tender(tender, profile, "2026-12-01")
        assert (result["label"], result["reasons"][0]["code"]) == ("discarded", "scope_excluded"), profile.slug
