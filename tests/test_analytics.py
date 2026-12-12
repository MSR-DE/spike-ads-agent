"""The maths behind every figure: exact decomposition, period logic, channel split, event scoping."""
import random
from datetime import date

import pytest

from adsagent import analytics as A
from adsagent.periods import Period, default_periods, last_complete_week, to_local


def test_last_week_matches_assignment_convention():
    p = default_periods(date(2026, 10, 12), date(2026, 12, 6))
    assert (p["last_week"].start.isoformat(), p["last_week"].end.isoformat()) == ("2026-11-30", "2026-12-06")
    assert (p["week_before"].start.isoformat(), p["week_before"].end.isoformat()) == ("2026-11-23", "2026-11-29")


def test_last_week_when_data_ends_midweek():
    lw = last_complete_week(date(2026, 12, 9))  # a Wednesday
    assert (lw.start.isoformat(), lw.end.isoformat()) == ("2026-11-30", "2026-12-06")


def test_utc_change_maps_to_local_day():
    assert to_local("2026-12-02T03:00:00Z", "America/New_York").date().isoformat() == "2026-12-01"


@pytest.mark.parametrize("seed", range(25))
def test_shapley_contributions_sum_exactly(seed):
    rnd = random.Random(seed)
    n = rnd.randint(1, 10)
    base = {f"s{i}": {"cost": rnd.uniform(10, 1000), "conversions": rnd.uniform(1, 50), "clicks": rnd.uniform(50, 900)} for i in range(n)}
    cur = {f"s{i}": {"cost": rnd.uniform(10, 1000), "conversions": rnd.uniform(1, 50), "clicks": rnd.uniform(50, 900)} for i in range(n)}
    for metric in ("cost_per_conversion", "cpc", "conversion_rate_pct", "conversions"):
        d = A.decompose(dict(base), dict(cur), metric)
        total = d["current"] - d["baseline"]
        assert abs(sum(c["contribution"] for c in d["contribs"]) - total) < 1e-9


def test_decomposition_is_symmetric():
    base = {"a": {"cost": 100.0, "conversions": 10.0}, "b": {"cost": 100.0, "conversions": 10.0}}
    cur = {"a": {"cost": 150.0, "conversions": 10.0}, "b": {"cost": 150.0, "conversions": 10.0}}
    d = A.decompose(base, cur, "cost_per_conversion")
    a, b = (c["contribution"] for c in d["contribs"])
    assert abs(a - b) < 1e-12 and abs(a + b - 5.0) < 1e-12


def test_many_segments_are_merged_and_still_exact():
    rnd = random.Random(7)
    base = {f"k{i}": {"cost": rnd.uniform(1, 50), "conversions": rnd.uniform(0.5, 5)} for i in range(30)}
    cur = {f"k{i}": {"cost": rnd.uniform(1, 50), "conversions": rnd.uniform(0.5, 5)} for i in range(30)}
    d = A.decompose(base, cur, "cost_per_conversion")
    assert len(d["contribs"]) <= 13 and d["merged_note"]
    assert abs(sum(c["contribution"] for c in d["contribs"]) - (d["current"] - d["baseline"])) < 1e-9


def test_cpa_factor_split_sums_to_own_change():
    fs = A.factor_split_cpa({"cost": 3333.62, "clicks": 2765, "conversions": 92.02}, {"cost": 4065.83, "clicks": 2859, "conversions": 74.68})
    assert abs(fs["cpc_effect"] + fs["conversion_rate_effect"] - fs["own_cpa_change"]) < 1e-9


def test_acme_search_cpa_matches_hand_calculation(make_toolbox):
    tb = make_toolbox("acme")
    res = tb.call("decompose_change", {"metric": "cost_per_conversion", "dataset": "ads_campaign", "dimension": ["campaign"],
                                       "current": "last_week", "baseline": "week_before", "filters": {"campaign_type": "SEARCH"}})
    raw = res.raw
    assert round(raw["total"]["baseline"], 2) == 12.94 and round(raw["total"]["current"], 2) == 17.79
    assert abs(raw["check"]["remainder"]) < 1e-9
    assert {c["segment"] for c in raw["contributions"]} == {"Search - Brand", "Search - Generic", "Search - Competitor"}


def test_channels_keep_paid_and_organic_apart():
    assert A.channel_of("google", "cpc") == "google_ads_paid"
    assert A.channel_of("bing", "cpc") == "other_paid"
    assert A.channel_of("facebook", "paid_social") == "other_paid"
    for s, m in [("google", "organic"), ("(direct)", "none"), ("newsletter", "email"), ("g2.com", "referral")]:
        assert A.channel_of(s, m) == "organic_and_owned"


def test_change_scope_resolution():
    camps = ["Search - Brand", "Search - Generic", "Shopping - All Products"]
    assert A.resolve_scope({"resource_type": "CAMPAIGN", "resource_name": "Search - Generic", "change_type": "BIDDING_STRATEGY"}, camps)["campaigns"] == ["Search - Generic"]
    assert A.resolve_scope({"resource_type": "AD", "resource_name": "Brand RSA #3", "change_type": "AD_COPY"}, camps)["campaigns"] == ["Search - Brand"]
    tracking = A.resolve_scope({"resource_type": "CONVERSION_ACTION", "resource_name": "Purchase", "change_type": "COUNTING_TYPE"}, camps)
    assert tracking["campaigns"] == camps


def test_duplicate_change_records_are_flagged(make_toolbox):
    tb = make_toolbox("acme")
    flagged = {e["change_event_id"] for e in tb._events if e["flags"] and any("duplicate" in f for f in e["flags"])}
    assert "acme-chg-0006" in flagged


def test_landing_pages_sum_to_source_medium(make_toolbox):
    tb = make_toolbox("acme")
    res = tb.call("check_data_quality", {})
    checks = {c["check"]: c["status"] for c in res.raw["checks"]}
    assert checks["GA4 landing-page file sums to source/medium file"] == "ok"


def test_figures_carry_rows_and_formula(make_toolbox):
    tb = make_toolbox("acme")
    res = tb.call("get_campaign_metrics", {"period": "last_week", "filters": {"campaign_type": "SEARCH"}, "group_by": ["campaign"]})
    figs = [tb.registry.get(f) for f in res.figure_ids]
    cpa = next(f for f in figs if f.label.endswith("Search - Generic · cost_per_conversion"))
    assert cpa.display == "54.44"
    assert cpa.source["formula"] == "sum(cost) / sum(conversions)"
    assert len(cpa.source["row_ids"]) == 14 and all(r.startswith("acme-adscamp-") for r in cpa.source["row_ids"])
    assert cpa.source["params"]["period"] == "last_week"
