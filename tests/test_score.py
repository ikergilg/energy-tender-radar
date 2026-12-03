import pytest
from radar.scoring.profiles import parse_profile
from radar.scoring.score import score_tender, WEIGHTS

TODAY = "2026-11-30"
EPC = parse_profile("epc", {
    "name": "EPC", "technologies": ["solar_pv", "storage"], "scopes": ["build"],
    "exclude_scopes": ["commodity"], "min_days_to_deadline": 10,
    "countries": {"home": ["Spain", "Portugal"], "secondary": ["France", "Italy"]},
    "contract_value_eur": {"min": 300000, "max": 20000000},
})

def tender(**changes):
    base = {"country": "Spain", "deadline": "2026-12-31", "budget_eur": 1_000_000.0,
            "technology": "solar_pv", "scope": "build"}
    return {**base, **changes}

def codes(result):
    return [r["code"] for r in result["reasons"]]

def test_perfect_match_scores_100_with_one_reason_per_criterion():
    result = score_tender(tender(), EPC, TODAY)
    assert result["score"] == 100 and result["label"] == "fit"
    assert result["reasons"] == [
        {"code": "technology_match", "points": 35}, {"code": "scope_match", "points": 25},
        {"code": "country_home", "points": 20}, {"code": "value_in_range", "points": 15},
        {"code": "deadline_ok", "points": 5},
    ]

def test_weights_add_up_to_100():
    assert WEIGHTS["technology"] + WEIGHTS["scope"] + WEIGHTS["country_home"] \
        + WEIGHTS["value_in_range"] + WEIGHTS["deadline"] == 100

@pytest.mark.parametrize("changes, score, label, code", [
    ({"technology": "wind"}, 65, "review", "technology_no_match"),
    ({"scope": "consulting"}, 75, "fit", "scope_no_match"),
    ({"country": "France"}, 90, "fit", "country_secondary"),
    ({"budget_eur": None}, 92, "fit", "value_unknown"),
    ({"budget_eur": 200_000.0}, 85, "fit", "value_out_of_range"),
    ({"budget_eur": 30_000_000.0}, 85, "fit", "value_out_of_range"),
    ({"deadline": "2026-12-05"}, 95, "fit", "deadline_short"),
    ({"deadline": ""}, 95, "fit", "deadline_unknown"),
    ({"deadline": None}, 95, "fit", "deadline_unknown"),
    ({"technology": "wind", "scope": "maintenance"}, 40, "review", "scope_no_match"),
    ({"technology": "wind", "scope": "maintenance", "country": "Italy"}, 30, "no_fit", "country_secondary"),
])
def test_each_criterion_changes_the_score(changes, score, label, code):
    result = score_tender(tender(**changes), EPC, TODAY)
    assert (result["score"], result["label"]) == (score, label)
    assert code in codes(result) and len(result["reasons"]) == 5

def test_value_limits_are_inclusive():
    assert "value_in_range" in codes(score_tender(tender(budget_eur=300000.0), EPC, TODAY))
    assert "value_in_range" in codes(score_tender(tender(budget_eur=20000000.0), EPC, TODAY))

def test_deadline_exactly_at_the_minimum_margin_is_ok():
    assert "deadline_ok" in codes(score_tender(tender(deadline="2026-12-10"), EPC, TODAY))

def test_deadline_today_is_still_open():
    result = score_tender(tender(deadline="2026-11-30"), EPC, TODAY)
    assert result["label"] != "discarded" and "deadline_short" in codes(result)

def test_deadline_with_time_is_read_by_its_date():
    assert "deadline_ok" in codes(score_tender(tender(deadline="2026-12-31T12:00:00"), EPC, TODAY))

@pytest.mark.parametrize("changes, code", [
    ({"deadline": "2026-11-29"}, "deadline_passed"),
    ({"country": "Poland"}, "country_outside"),
    ({"scope": "commodity"}, "scope_excluded"),
])
def test_discards_score_zero_with_a_single_reason(changes, code):
    assert score_tender(tender(**changes), EPC, TODAY) == \
        {"score": 0, "label": "discarded", "reasons": [{"code": code, "points": 0}]}

@pytest.mark.parametrize("technology", [None, ""])
def test_without_extraction_there_is_no_score(technology):
    assert score_tender(tender(technology=technology, scope=None), EPC, TODAY) == \
        {"score": None, "label": "pending", "reasons": []}

def test_without_extraction_a_tender_can_still_be_discarded_by_ted_data():
    result = score_tender(tender(technology=None, scope=None, country="Poland"), EPC, TODAY)
    assert result["label"] == "discarded" and codes(result) == ["country_outside"]

def test_profile_without_value_limits_accepts_any_amount():
    open_profile = parse_profile("p", {"name": "P", "countries": {"home": ["Spain"]}})
    assert "value_in_range" in codes(score_tender(tender(budget_eur=5.0), open_profile, TODAY))

def test_profile_without_technologies_gives_no_technology_points():
    open_profile = parse_profile("p", {"name": "P", "countries": {"home": ["Spain"]}})
    assert "technology_no_match" in codes(score_tender(tender(), open_profile, TODAY))


# --- Importe muy fuera del rango: resta puntos ---
# El examen 2 lo encontro: una instalacion de 37.000 EUR sumaba 85 puntos, "encaja",
# para un perfil que busca 300.000 EUR o mas.

@pytest.mark.parametrize("value, score, label, code, points", [
    (37_000.0, 65, "review", "value_far_out", -20),           # el caso del examen 2
    (149_999.0, 65, "review", "value_far_out", -20),          # menos de la mitad del minimo
    (150_000.0, 85, "fit", "value_out_of_range", 0),          # la mitad justa todavia no es "muy fuera"
    (40_000_000.0, 85, "fit", "value_out_of_range", 0),       # el doble justo del maximo, tampoco
    (40_000_001.0, 65, "review", "value_far_out", -20),       # mas del doble del maximo
])
def test_a_value_far_outside_the_range_takes_points_away(value, score, label, code, points):
    result = score_tender(tender(budget_eur=value), EPC, TODAY)
    assert (result["score"], result["label"]) == (score, label)
    assert result["reasons"][3] == {"code": code, "points": points} and len(result["reasons"]) == 5


def test_far_outside_can_never_be_a_fit():
    # Sin el importe, lo maximo es 35 + 25 + 20 + 5 = 85. Con la resta queda por debajo de 70.
    from radar.scoring.score import FIT_THRESHOLD
    best_without_value = WEIGHTS["technology"] + WEIGHTS["scope"] + WEIGHTS["country_home"] + WEIGHTS["deadline"]
    assert best_without_value + WEIGHTS["value_far_out"] < FIT_THRESHOLD


def test_the_score_never_goes_below_zero_and_reasons_still_add_up():
    # Solo suma 10 puntos (pais secundario): la resta se queda en 10, no en 20
    result = score_tender(tender(technology="wind", scope="maintenance", country="Italy",
                                 deadline="2026-12-05", budget_eur=1_000.0), EPC, TODAY)
    assert result["score"] == 0 and result["label"] == "no_fit"
    assert result["reasons"][3] == {"code": "value_far_out", "points": -10}
    assert sum(reason["points"] for reason in result["reasons"]) == 0


def test_a_profile_without_a_limit_has_no_far_side():
    no_max = parse_profile("sin-max", {
        "name": "Sin maximo", "technologies": ["solar_pv"], "scopes": ["build"],
        "countries": {"home": ["Spain"]}, "contract_value_eur": {"min": 300000},
    })
    assert "value_in_range" in codes(score_tender(tender(budget_eur=9e9), no_max, TODAY))
    assert "value_far_out" in codes(score_tender(tender(budget_eur=1.0), no_max, TODAY))
