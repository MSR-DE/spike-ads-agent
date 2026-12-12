"""The verifier is deterministic code that checks every figure before an answer is shown."""
from adsagent.figures import FigureRegistry
from adsagent.verifier import Verifier


def setup():
    reg = FigureRegistry()
    f = {
        "base": reg.register(12.942961, key="cost_per_conversion", label="baseline CPA", source={}),
        "cur": reg.register(17.786382, key="cost_per_conversion", label="current CPA", source={}),
        "pct": reg.register(37.42, key="change_pct", label="CPA change", source={}, unit="%"),
        "gen": reg.register(2.6044, key="contribution", label="Generic", source={}),
        "brand": reg.register(2.1504, key="contribution", label="Brand", source={}),
        "other": reg.register(0.0886, key="contribution", label="Competitor", source={}),
        "total": reg.register(4.8434, key="change", label="total change", source={}),
        "rem": reg.register(0.0, key="remainder", label="remainder", source={}),
    }
    return reg, f, Verifier(reg, {"acme-chg-0010", "acme-chg-0011"}, ["Brand RSA #3", "Search - Generic"])


def test_cited_figures_pass():
    reg, f, v = setup()
    text = (f"Search CPA rose from $12.94 [{f['base'].id}] to $17.79 [{f['cur'].id}] (+37.4% [{f['pct'].id}]) "
            f"between 23-29 Nov and 30 Nov - 6 Dec 2026, after acme-chg-0010 at 14:05 UTC on 2026-12-01.")
    rep = v.verify_text_only(text)
    assert rep.ok, rep.to_dict()
    assert rep.numbers_matched_by_citation == 3


def test_catches_model_arithmetic():
    """The model subtracts two displayed values itself: 17.79 - 12.94 = 4.85, but the true change is 4.8434."""
    reg, f, v = setup()
    rep = v.verify_text_only(f"CPA rose by $4.85 from $12.94 [{f['base'].id}].")
    assert not rep.ok
    assert rep.violations[0].kind == "unverified_number"
    assert "4.85" in rep.violations[0].detail


def test_catches_invented_percentage_and_wrong_citation():
    reg, f, v = setup()
    rep = v.verify_text_only(f"CPA rose 38% [{f['pct'].id}], probably seasonality, and Brand lost 15% of clicks.")
    kinds = sorted(x.kind for x in rep.violations)
    assert kinds == ["citation_mismatch", "unverified_number"]


def test_catches_unit_mismatch():
    reg, f, v = setup()
    rep = v.verify_text_only(f"CPA changed by 2.60% [{f['gen'].id}].")
    assert not rep.ok and rep.violations[0].kind == "citation_mismatch"


def test_unknown_figure_and_change_event():
    reg, f, v = setup()
    rep = v.verify_answer({"answer_markdown": "See [F999].",
                           "causes": [{"cause": "x", "label": "supported", "evidence": "y", "change_event_ids": ["globex-chg-0001"]}]})
    kinds = {x.kind for x in rep.violations}
    assert {"unknown_figure", "unknown_change_event"} <= kinds


def test_cause_labels_and_evidence_required():
    reg, f, v = setup()
    rep = v.verify_answer({"answer_markdown": "ok", "causes": [{"cause": "seasonality", "label": "probably", "evidence": "it is December"}]})
    kinds = {x.kind for x in rep.violations}
    assert {"bad_label", "no_evidence"} <= kinds


def test_contribution_sum_check():
    reg, f, v = setup()
    good = {"total_change_figure": f["total"].id, "remainder_figure": f["rem"].id,
            "parts": [{"driver": "Generic", "figure": f["gen"].id}, {"driver": "Brand", "figure": f["brand"].id}, {"driver": "Competitor", "figure": f["other"].id}]}
    rep = v.verify_answer({"answer_markdown": "ok", "contribution_check": good})
    assert rep.ok and rep.sum_check["ok"]
    bad = dict(good, parts=good["parts"][:2])  # drops a part without stating a remainder for it
    rep = v.verify_answer({"answer_markdown": "ok", "contribution_check": bad})
    assert not rep.ok and any(x.kind == "sum_check" for x in rep.violations)


def test_names_dates_ids_and_small_counts_are_not_figures():
    reg, f, v = setup()
    text = "Brand RSA #3 changed on Dec 1 (Tuesday 1 December, 09:30 ET); see acme-chg-0011 and R4. Two of 3 campaigns moved in week 48 of 2026."
    rep = v.verify_text_only(text)
    assert rep.ok, rep.to_dict()


def test_adjacent_citations_form_one_group():
    """'from 12.94 to 17.79 [Fa][Fb]' is a common citation style; a wrong value in the same style is still caught."""
    reg, f, v = setup()
    ok = v.verify_text_only(f"Brand CPA moved from $12.94 to $17.79 [{f['base'].id}][{f['cur'].id}].")
    assert ok.ok, ok.to_dict()
    bad = v.verify_text_only(f"Brand CPA moved from $12.94 to $18.50 [{f['base'].id}][{f['cur'].id}].")
    assert [x.kind for x in bad.violations] == ["citation_mismatch"]
