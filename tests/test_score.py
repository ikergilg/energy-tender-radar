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
    ({"budget_eur": 50_000.0}, 85, "fit", "value_out_of_range"),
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
