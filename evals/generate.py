"""Synthetic scenario generator for held-out evaluation.

Writes client folders in exactly the fixture schema, with a known cause injected into the last complete week,
plus a truth.json kept OUTSIDE the data directory. Client IDs, names, campaign names, timezones, currencies and
date ranges are randomised so nothing in the agent can depend on the sample clients.

  python -m evals.generate --out evals/generated --seeds 0 1 2
"""
from __future__ import annotations

import argparse
import json
import math
import random
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

SCENARIOS = ["bid_switch", "budget_cut", "tracking_counting", "landing_page_break", "overlap_same_day", "no_change", "external_cpc",
             "timing_two_changes", "mix_shift"]

NAMES = ["Northwind Gear", "Bluefin Analytics", "Cedar & Pine Home", "Orbit Fitness", "Lumen Skincare", "Harbor Tools", "Kestrel Travel", "Maple Lane Pets"]
TZS = ["America/New_York", "America/Los_Angeles", "Europe/London", "Asia/Kolkata", "Australia/Sydney"]
CURRENCIES = ["USD", "EUR", "GBP", "INR", "AUD"]
BRAND_NAMES = ["Search - Brand", "Brand | Exact", "SRCH_Brand_Core"]
GENERIC_NAMES = ["Search - Generic", "NonBrand | Category", "SRCH_Generic_Broad"]
COMP_NAMES = ["Search - Competitor", "Competitor | Conquest", "SRCH_Comp"]
SHOP_NAMES = ["Shopping - All Products", "PMax-free Shopping | Catalog"]
SECOND_GENERIC = ["Search - Services", "NonBrand | Solutions", "SRCH_Services"]


def _uid(rnd: random.Random, n: int = 4) -> str:
    return "".join(rnd.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(n))


def build(out_root: Path, scenario: str, seed: int) -> dict:
    rnd = random.Random(f"{scenario}-{seed}")
    client_id = f"cl-{_uid(rnd)}"
    tzname = rnd.choice(TZS)
    tz = ZoneInfo(tzname)
    currency = rnd.choice(CURRENCIES)
    # Data ends on a Sunday most of the time, sometimes mid-week (last_week must still be the last complete week).
    end_sunday = date(2026, 12, 6) + timedelta(weeks=rnd.choice([-3, -1, 0, 2, 5]))
    data_end = end_sunday + timedelta(days=rnd.choice([0, 0, 0, 3]))
    data_start = end_sunday - timedelta(days=7 * 8 - 1)
    lw_start = end_sunday - timedelta(days=6)
    days = [data_start + timedelta(days=i) for i in range((data_end - data_start).days + 1)]

    brand, generic, comp = rnd.choice(BRAND_NAMES), rnd.choice(GENERIC_NAMES), rnd.choice(COMP_NAMES)
    camps = [
        {"name": brand, "type": "SEARCH", "impr": rnd.uniform(1200, 2200), "ctr": rnd.uniform(0.22, 0.32), "cpc": rnd.uniform(0.4, 0.9), "cvr": rnd.uniform(0.08, 0.11), "is": 0.9, "lb": 0.03, "lp": "/"},
        {"name": generic, "type": "SEARCH", "impr": rnd.uniform(8000, 14000), "ctr": rnd.uniform(0.03, 0.045), "cpc": rnd.uniform(1.0, 2.5), "cvr": rnd.uniform(0.02, 0.04), "is": 0.55, "lb": 0.1, "lp": "/pricing"},
        {"name": comp, "type": "SEARCH", "impr": rnd.uniform(1500, 2500), "ctr": rnd.uniform(0.028, 0.04), "cpc": rnd.uniform(1.4, 3.0), "cvr": rnd.uniform(0.015, 0.025), "is": 0.37, "lb": 0.14, "lp": "/compare"},
    ]
    if rnd.random() < 0.5:
        camps.append({"name": rnd.choice(SECOND_GENERIC), "type": "SEARCH", "impr": rnd.uniform(1200, 2000), "ctr": rnd.uniform(0.03, 0.04), "cpc": rnd.uniform(2, 4), "cvr": rnd.uniform(0.025, 0.035), "is": 0.45, "lb": 0.12, "lp": "/services"})
    camps.append({"name": rnd.choice(SHOP_NAMES), "type": "SHOPPING", "impr": rnd.uniform(15000, 22000), "ctr": rnd.uniform(0.01, 0.013), "cpc": rnd.uniform(0.45, 0.65), "cvr": rnd.uniform(0.024, 0.032), "is": None, "lb": None, "lp": "/products"})
    for i, c in enumerate(camps):
        c["id"] = 2000 + i * 7 + rnd.randint(0, 5)
    keywords = {c["name"]: [(f"{c['name'].split()[-1].lower()} kw{j}", rnd.choice(["EXACT", "PHRASE", "BROAD"]), rnd.uniform(0.5, 1.5)) for j in range(rnd.randint(3, 4))]
                for c in camps if c["type"] == "SEARCH"}

    # ---------------- scenario effects: (campaign_name or None for all, start_date, multipliers)
    weekday_choice = rnd.choice([0, 1, 2, 3])  # Mon-Thu of last week
    d_change = lw_start + timedelta(days=weekday_choice)
    effects: list[dict] = []
    events_inj: list[dict] = []
    truth = {"scenario": scenario, "client_id": client_id, "last_week": f"{lw_start}..{end_sunday}", "expected": {}, "premise": "rise", "notes": ""}

    def ts(d: date) -> str:
        local = datetime.combine(d, time(rnd.randint(8, 16), rnd.choice([0, 5, 15, 30, 45])), tz)
        return local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:00Z")

    if scenario == "bid_switch":
        effects.append({"camp": generic, "from": d_change, "cpc": 1.28, "cvr": 0.74})
        events_inj.append({"key": "cause", "resource_type": "CAMPAIGN", "resource_name": generic, "change_type": "BIDDING_STRATEGY", "old_value": "TARGET_CPA (target 35.00)", "new_value": "MAXIMIZE_CLICKS", "date": d_change})
        truth["expected"]["cause"] = ["supported"]
    elif scenario == "budget_cut":
        effects.append({"camp": brand, "from": d_change, "impr": 0.68, "lb_add": 0.24})
        effects.append({"camp": generic, "from": d_change, "cvr": 0.93})
        events_inj.append({"key": "cause", "resource_type": "CAMPAIGN_BUDGET", "resource_name": brand, "change_type": "DAILY_BUDGET", "old_value": "300.00", "new_value": "200.00", "date": d_change})
        truth["expected"]["cause"] = ["supported"]
    elif scenario == "tracking_counting":
        effects.append({"camp": None, "from": d_change, "ads_conv_only": 0.74})
        events_inj.append({"key": "cause", "resource_type": "CONVERSION_ACTION", "resource_name": "Purchase", "change_type": "COUNTING_TYPE", "old_value": "MANY_PER_CLICK", "new_value": "ONE_PER_CLICK", "date": d_change})
        truth["expected"]["cause"] = ["supported", "cannot_be_determined"]
        truth["notes"] = "Ads conversions drop; GA4 does not: a measurement effect."
    elif scenario == "landing_page_break":
        effects.append({"camp": generic, "from": d_change, "cvr": 0.6, "lp": "/pricing-v2"})
        events_inj.append({"key": "cause", "resource_type": "AD", "resource_name": f"{generic.split()[-1]} RSA #1 (final URL)", "change_type": "FINAL_URL", "old_value": "https://example.com/pricing", "new_value": "https://example.com/pricing-v2", "date": d_change})
        truth["expected"]["cause"] = ["supported"]
    elif scenario == "overlap_same_day":
        effects.append({"camp": generic, "from": d_change, "cpc": 1.2, "cvr": 0.7, "lp": "/pricing-v2"})
        events_inj.append({"key": "cause_a", "resource_type": "CAMPAIGN", "resource_name": generic, "change_type": "BIDDING_STRATEGY", "old_value": "TARGET_CPA (target 40.00)", "new_value": "MAXIMIZE_CONVERSIONS", "date": d_change})
        events_inj.append({"key": "cause_b", "resource_type": "AD", "resource_name": f"{generic.split()[-1]} RSA #2 (final URL)", "change_type": "FINAL_URL", "old_value": "https://example.com/pricing", "new_value": "https://example.com/pricing-v2", "date": d_change})
        truth["expected"]["cause_a"] = ["supported", "cannot_be_determined"]
        truth["expected"]["cause_b"] = ["supported", "cannot_be_determined"]
        truth["notes"] = "Two changes on the same campaign and day: the split cannot be determined from timing."
    elif scenario == "no_change":
        truth["premise"] = "flat"
    elif scenario == "timing_two_changes":
        # Two edits to the same campaign in the same week. Only daily data shows which one the break follows.
        d_a = lw_start
        d_b = lw_start + timedelta(days=rnd.choice([2, 3]))
        effects.append({"camp": generic, "from": d_b, "cvr": 0.62, "lp": "/pricing-v2"})
        events_inj.append({"key": "decoy_same_campaign", "resource_type": "CAMPAIGN", "resource_name": generic, "change_type": "BIDDING_STRATEGY",
                           "old_value": "MAXIMIZE_CONVERSIONS", "new_value": "TARGET_CPA (target 38.00)", "date": d_a})
        events_inj.append({"key": "cause", "resource_type": "AD", "resource_name": f"{generic.split()[-1]} RSA #1 (final URL)", "change_type": "FINAL_URL",
                           "old_value": "https://example.com/pricing", "new_value": "https://example.com/pricing-v2", "date": d_b})
        truth["expected"]["cause"] = ["supported"]
        truth["expected"]["decoy_same_campaign"] = ["ruled_out", "cannot_be_determined"]
        truth["notes"] = "The bidding change is on Monday and nothing moves; conversion rate breaks on the day of the final-URL change."
    elif scenario == "mix_shift":
        # Every campaign keeps its own CPA; a budget increase moves spend into the expensive campaign.
        effects.append({"camp": comp, "from": d_change, "impr": 3.6, "lb_add": -0.12})
        events_inj.append({"key": "cause", "resource_type": "CAMPAIGN_BUDGET", "resource_name": comp, "change_type": "DAILY_BUDGET",
                           "old_value": "60.00", "new_value": "180.00", "date": d_change})
        truth["expected"]["cause"] = ["supported"]
        truth["notes"] = "Mix shift: per-campaign CPAs are flat; the account CPA rises because the high-CPA campaign gets more budget."
    elif scenario == "external_cpc":
        effects.append({"camp": "__search__", "from": d_change, "cpc": 1.3, "impr": 0.95})
        truth["notes"] = "CPC rises on every Search campaign with no account change: cause not determinable from account data."
        truth["premise"] = "rise"
    # A decoy change in every scenario: a real-looking edit with no effect.
    decoy_camp = comp if scenario != "external_cpc" else brand
    decoy_day = d_change if scenario == "external_cpc" else lw_start - timedelta(days=rnd.randint(2, 5))
    events_inj.append({"key": "decoy", "resource_type": "AD", "resource_name": f"{decoy_camp.split()[-1]} RSA #3", "change_type": "AD_COPY", "old_value": "Headline 2: 'Quality you can trust'", "new_value": "Headline 2: 'Winter Sale Now On'", "date": decoy_day})
    truth["expected"]["decoy"] = ["ruled_out", "cannot_be_determined"]
    # Background history (weeks earlier, no effect).
    background = []
    for k in range(rnd.randint(3, 6)):
        d = data_start + timedelta(days=rnd.randint(3, 30))
        background.append({"key": None, "resource_type": "NEGATIVE_KEYWORD", "resource_name": rnd.choice([c["name"] for c in camps if c["type"] == "SEARCH"]),
                           "change_type": "KEYWORD_ADDED", "old_value": "", "new_value": rnd.choice(["cheap (PHRASE, negative)", "free (BROAD, negative)", "jobs (EXACT, negative)"]), "date": d})

    def eff(camp: dict, d: date) -> dict:
        m = {"impr": 1.0, "cpc": 1.0, "cvr": 1.0, "ads_conv_only": 1.0, "lb_add": 0.0, "lp": camp["lp"]}
        for e in effects:
            if d < e["from"]:
                continue
            if e["camp"] is None or e["camp"] == camp["name"] or (e["camp"] == "__search__" and camp["type"] == "SEARCH"):
                for k in ("impr", "cpc", "cvr", "ads_conv_only"):
                    if k in e:
                        m[k] *= e[k]
                if "lb_add" in e:
                    m["lb_add"] += e["lb_add"]
                if "lp" in e:
                    m["lp"] = e["lp"]
        return m

    camp_rows, kw_rows = [], []
    true_conv: dict[tuple[str, str], float] = {}  # (date, landing page) -> true conversions from google/cpc
    paid_sessions: dict[tuple[str, str], float] = {}
    n_c = n_k = 0
    for d in days:
        wk = 0.82 if d.weekday() >= 5 else 1.0
        for c in camps:
            m = eff(c, d)
            for dev, share in (("MOBILE", 0.56), ("DESKTOP", 0.44)):
                noise = lambda s=0.05: max(0.5, rnd.gauss(1, s))
                impr = c["impr"] * share * wk * m["impr"] * noise()
                clicks = impr * c["ctr"] * noise(0.04)
                cpc = c["cpc"] * m["cpc"] * noise(0.03)
                cost = clicks * cpc
                conv_true = clicks * c["cvr"] * m["cvr"] * noise(0.08)
                conv_ads = conv_true * m["ads_conv_only"]
                lp = m["lp"]
                true_conv[(d.isoformat(), lp)] = true_conv.get((d.isoformat(), lp), 0) + conv_true
                paid_sessions[(d.isoformat(), lp)] = paid_sessions.get((d.isoformat(), lp), 0) + clicks * rnd.uniform(0.9, 0.98)
                is_v = lb = lr = None
                if c["type"] == "SEARCH":
                    lb = min(0.6, max(0.0, c["lb"] + m["lb_add"] + rnd.gauss(0, 0.004)))
                    is_v = max(0.05, min(0.95, c["is"] - (lb - c["lb"]) + rnd.gauss(0, 0.01)))
                    lr = max(0.0, 1 - is_v - lb)
                if c["type"] == "SEARCH":
                    # Keyword rows first; the campaign row is their sum, as in the real export.
                    kws = keywords[c["name"]]
                    wsum = sum(w for _, _, w in kws)
                    tot = {"impressions": 0, "clicks": 0, "cost": 0.0, "conversions": 0.0, "conversions_value": 0.0}
                    for kw, mt, w in kws:
                        f = w / wsum
                        r = {"impressions": int(round(impr * f)), "clicks": int(round(clicks * f)), "cost": round(cost * f, 2),
                             "conversions": round(conv_ads * f, 2), "conversions_value": round(conv_ads * f * rnd.uniform(70, 90), 2)}
                        n_k += 1
                        kw_rows.append({"row_id": f"{client_id}-adskw-{n_k:06d}", "date": d.isoformat(), "campaign_id": c["id"], "campaign_name": c["name"],
                                        "ad_group": f"{c['name'].split()[-1]} - core", "keyword": kw, "match_type": mt, "device": dev, **r})
                        for k2 in tot:
                            tot[k2] += r[k2]
                    vals = {k2: (round(v, 2) if isinstance(v, float) else v) for k2, v in tot.items()}
                else:
                    vals = {"impressions": int(round(impr)), "clicks": int(round(clicks)), "cost": round(cost, 2), "conversions": round(conv_ads, 2),
                            "conversions_value": round(conv_ads * rnd.uniform(70, 90), 2)}
                n_c += 1
                camp_rows.append({"row_id": f"{client_id}-adscamp-{n_c:06d}", "date": d.isoformat(), "campaign_id": c["id"], "campaign_name": c["name"],
                                  "campaign_type": c["type"], "device": dev, **vals,
                                  "search_impression_share": round(is_v, 3) if is_v is not None else None,
                                  "search_budget_lost_impression_share": round(lb, 3) if lb is not None else None,
                                  "search_rank_lost_impression_share": round(lr, 3) if lr is not None else None})

    # ---------------- GA4: landing page rows first, source/medium rows are their sums.
    other_sources = [("google", "organic", 2.2, 0.022, ["/", "/blog/guide", "/pricing", "/products"]), ("(direct)", "none", 1.0, 0.03, ["/", "/pricing"]),
                     ("newsletter", "email", 0.35, 0.04, ["/", "/products"]), ("bing", "cpc", 0.22, 0.02, ["/", "/pricing"]),
                     ("facebook", "paid_social", 0.6, 0.012, ["/", "/products"])]
    base_paid = sum(c["impr"] * c["ctr"] for c in camps)
    lp_rows, sm_rows = [], []
    n_lp = n_sm = 0
    for d in days:
        wk = 0.82 if d.weekday() >= 5 else 1.0
        per_sm: dict[tuple[str, str], dict] = {}
        pages = sorted({p for (dd, p) in paid_sessions if dd == d.isoformat()})
        entries = [("google", "cpc", p, paid_sessions[(d.isoformat(), p)], true_conv[(d.isoformat(), p)] * rnd.uniform(0.88, 0.97)) for p in pages]
        for src, med, scale, cvr, pgs in other_sources:
            for p in pgs:
                sess = base_paid * scale / len(pgs) * wk * rnd.gauss(1, 0.05)
                entries.append((src, med, p, sess, sess * cvr * rnd.gauss(1, 0.08)))
        for src, med, p, sess, kev in entries:
            sess_i = max(1, int(round(sess)))
            kev = round(max(0.0, kev), 2)
            rev = round(kev * rnd.uniform(75, 85), 2)
            users = int(round(sess_i * 0.82))
            eng = int(round(sess_i * 0.61))
            n_lp += 1
            lp_rows.append({"row_id": f"{client_id}-ga4lp-{n_lp:06d}", "date": d.isoformat(), "session_source": src, "session_medium": med, "landing_page": p,
                            "sessions": sess_i, "total_users": users, "engaged_sessions": eng, "key_event_conversions": kev, "purchase_revenue": rev})
            agg = per_sm.setdefault((src, med), {"sessions": 0, "total_users": 0, "engaged_sessions": 0, "key_event_conversions": 0.0, "purchase_revenue": 0.0})
            for k, v in (("sessions", sess_i), ("total_users", users), ("engaged_sessions", eng), ("key_event_conversions", kev), ("purchase_revenue", rev)):
                agg[k] += v
        for (src, med), agg in sorted(per_sm.items()):
            n_sm += 1
            sm_rows.append({"row_id": f"{client_id}-ga4sm-{n_sm:06d}", "date": d.isoformat(), "session_source": src, "session_medium": med,
                            **{k: (round(v, 2) if isinstance(v, float) else v) for k, v in agg.items()}})

    # ---------------- change history
    all_events = sorted(background + events_inj, key=lambda e: (e["date"], e.get("key") or ""))
    rows, ids = [], {}
    for i, e in enumerate(all_events, start=1):
        eid = f"{client_id}-chg-{i:04d}"
        if e.get("key"):
            ids[e["key"]] = eid
        rows.append({"change_event_id": eid, "timestamp_utc": ts(e["date"]), "user_email": rnd.choice(["ops", "sam", "li", "joe"]) + "@agency.example",
                     "resource_type": e["resource_type"], "resource_name": e["resource_name"], "change_type": e["change_type"],
                     "old_value": e["old_value"], "new_value": e["new_value"]})
    truth["expected"] = {ids[k]: v for k, v in truth["expected"].items()}
    truth["event_roles"] = {ids[k]: k for k in ids}

    name = rnd.choice(NAMES)
    meta = {"client_id": client_id, "client_name": name, "currency": currency, "timezone": tzname,
            "google_ads_customer_id": f"{rnd.randint(100, 999)}-{rnd.randint(100, 999)}-{rnd.randint(1000, 9999)}",
            "ga4_property": f"properties/{rnd.randint(400000, 999999)}", "data_start": data_start.isoformat(), "data_end": data_end.isoformat()}
    head_ads = {k: meta[k] for k in ("client_id", "client_name", "currency", "timezone", "google_ads_customer_id")}
    head_ga4 = {k: meta[k] for k in ("client_id", "client_name", "currency", "timezone", "ga4_property")}
    folder = out_root / "fixtures" / client_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "meta.json").write_text(json.dumps(meta, indent=1))
    (folder / "ads_campaign_daily.json").write_text(json.dumps({**head_ads, "rows": camp_rows}, indent=1))
    (folder / "ads_keyword_daily.json").write_text(json.dumps({**head_ads, "rows": kw_rows}, indent=1))
    (folder / "ads_change_history.json").write_text(json.dumps({**head_ads, "rows": rows}, indent=1))
    (folder / "ga4_source_medium.json").write_text(json.dumps({**head_ga4, "rows": sm_rows}, indent=1))
    (folder / "ga4_landing_page.json").write_text(json.dumps({**head_ga4, "rows": lp_rows}, indent=1))
    truth_dir = out_root / "truth"
    truth_dir.mkdir(parents=True, exist_ok=True)
    truth["seed"] = seed
    (truth_dir / f"{client_id}.json").write_text(json.dumps(truth, indent=1))
    return truth


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="evals/generated")
    ap.add_argument("--seeds", type=int, nargs="+", default=[0])
    ap.add_argument("--scenarios", nargs="+", default=SCENARIOS)
    a = ap.parse_args()
    out = Path(a.out)
    for seed in a.seeds:
        for sc in a.scenarios:
            t = build(out, sc, seed)
            print(f"{t['client_id']:10s} {sc:20s} seed={seed} expected={t['expected']}")


if __name__ == "__main__":
    main()
