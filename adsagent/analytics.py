"""Deterministic analysis over fixture rows. No model involvement: every number here is computed in code.

Row-level provenance is carried in "_rows" / "_events" keys so the figure registry can attach the exact
source rows to every figure.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from datetime import date, timedelta
from itertools import combinations
from typing import Any, Callable, Iterable

from adsagent.periods import Period, to_local

ADS_SUM = ("impressions", "clicks", "cost", "conversions", "conversions_value")
GA4_SUM = ("sessions", "engaged_sessions", "key_event_conversions", "purchase_revenue")

ADS_DEFAULT_METRICS = (
    "cost", "clicks", "impressions", "conversions", "cost_per_conversion", "cpc", "ctr_pct",
    "conversion_rate_pct", "search_impression_share_pct", "search_budget_lost_is_pct", "search_rank_lost_is_pct",
)
GA4_DEFAULT_METRICS = ("sessions", "key_event_conversions", "purchase_revenue", "key_event_rate_pct", "engagement_rate_pct")

PAID_MEDIUMS = {"cpc", "ppc", "paid", "paidsearch", "paid_search", "paid_social", "paidsocial", "cpm", "cpv", "display", "paid-social", "paid search"}


def _div(a: float, b: float, scale: float = 1.0) -> float | None:
    return (a / b) * scale if b else None


# ---------------------------------------------------------------- channels
def channel_of(source: str, medium: str) -> str:
    """Classify a GA4 session source/medium. Only google / cpc is Google Ads traffic."""
    s, m = (source or "").strip().lower(), (medium or "").strip().lower()
    if s == "google" and m in {"cpc", "ppc", "paid", "paidsearch"}:
        return "google_ads_paid"
    if m in PAID_MEDIUMS or m.startswith("paid") or "cpc" in m:
        return "other_paid"
    return "organic_and_owned"


CHANNEL_NOTE = (
    "Channels: google_ads_paid = source 'google' with a paid medium (cpc); other_paid = any other paid medium "
    "(e.g. bing/cpc, paid_social); organic_and_owned = everything else (organic, direct, email, referral)."
)


# ---------------------------------------------------------------- metrics
def ads_metrics(rows: list[dict]) -> dict[str, float | None]:
    s = {f: 0.0 for f in ADS_SUM}
    elig = lost_b = lost_r = impr_with_is = 0.0
    for r in rows:
        for f in ADS_SUM:
            s[f] += float(r.get(f) or 0)
        share = r.get("search_impression_share")
        if share:
            e = float(r.get("impressions") or 0) / float(share)
            elig += e
            impr_with_is += float(r.get("impressions") or 0)
            lost_b += e * float(r.get("search_budget_lost_impression_share") or 0)
            lost_r += e * float(r.get("search_rank_lost_impression_share") or 0)
    out: dict[str, float | None] = {
        "cost": round(s["cost"], 2),
        "clicks": int(round(s["clicks"])),
        "impressions": int(round(s["impressions"])),
        "conversions": round(s["conversions"], 2),
        "conversions_value": round(s["conversions_value"], 2),
        "cost_per_conversion": _div(s["cost"], s["conversions"]),
        "cpc": _div(s["cost"], s["clicks"]),
        "ctr_pct": _div(s["clicks"], s["impressions"], 100),
        "conversion_rate_pct": _div(s["conversions"], s["clicks"], 100),
        "roas": _div(s["conversions_value"], s["cost"]),
        "search_impression_share_pct": _div(impr_with_is, elig, 100),
        "search_budget_lost_is_pct": _div(lost_b, elig, 100),
        "search_rank_lost_is_pct": _div(lost_r, elig, 100),
    }
    return out


def ga4_metrics(rows: list[dict]) -> dict[str, float | None]:
    s = {f: 0.0 for f in GA4_SUM}
    for r in rows:
        for f in GA4_SUM:
            s[f] += float(r.get(f) or 0)
    return {
        "sessions": int(round(s["sessions"])),
        "engaged_sessions": int(round(s["engaged_sessions"])),
        "key_event_conversions": round(s["key_event_conversions"], 2),
        "purchase_revenue": round(s["purchase_revenue"], 2),
        "key_event_rate_pct": _div(s["key_event_conversions"], s["sessions"], 100),
        "engagement_rate_pct": _div(s["engaged_sessions"], s["sessions"], 100),
        "revenue_per_session": _div(s["purchase_revenue"], s["sessions"]),
    }


# ---------------------------------------------------------------- filtering and grouping
def _match_any(value: Any, wanted: Iterable[str] | None) -> bool:
    if not wanted:
        return True
    v = str(value).strip().lower()
    return any(v == str(w).strip().lower() for w in wanted)


def _as_list(x: Any) -> list[str] | None:
    if x in (None, "", []):
        return None
    return [str(v) for v in x] if isinstance(x, (list, tuple)) else [str(x)]


def filter_ads(rows: list[dict], period: Period | None, f: dict | None) -> list[dict]:
    f = f or {}
    camp = _as_list(f.get("campaign"))
    ctype = _as_list(f.get("campaign_type"))
    dev = _as_list(f.get("device"))
    kw = _as_list(f.get("keyword"))
    mt = _as_list(f.get("match_type"))
    ag = _as_list(f.get("ad_group"))
    out = []
    for r in rows:
        if period and not period.contains(r["date"]):
            continue
        if camp and not (_match_any(r.get("campaign_name"), camp) or _match_any(r.get("campaign_id"), camp)):
            continue
        if ctype and not _match_any(r.get("campaign_type", "SEARCH"), ctype):
            continue
        if dev and not _match_any(r.get("device"), dev):
            continue
        if kw and not _match_any(r.get("keyword"), kw):
            continue
        if mt and not _match_any(r.get("match_type"), mt):
            continue
        if ag and not _match_any(r.get("ad_group"), ag):
            continue
        out.append(r)
    return out


def filter_ga4(rows: list[dict], period: Period | None, f: dict | None) -> list[dict]:
    f = f or {}
    sm = _as_list(f.get("source_medium"))
    ch = _as_list(f.get("channel"))
    lp = _as_list(f.get("landing_page"))
    out = []
    for r in rows:
        if period and not period.contains(r["date"]):
            continue
        smv = f"{r.get('session_source')} / {r.get('session_medium')}"
        if sm and not (_match_any(smv, sm) or _match_any(f"{r.get('session_source')}/{r.get('session_medium')}", sm)):
            continue
        if ch and not _match_any(channel_of(r.get("session_source"), r.get("session_medium")), ch):
            continue
        if lp and not _match_any(r.get("landing_page"), lp):
            continue
        out.append(r)
    return out


def iso_week(d: str) -> str:
    dd = date.fromisoformat(d)
    monday = dd - timedelta(days=dd.weekday())
    return f"{monday.isoformat()}..{(monday + timedelta(days=6)).isoformat()}"


GROUP_KEYS_ADS: dict[str, Callable[[dict], str]] = {
    "campaign": lambda r: str(r.get("campaign_name")),
    "campaign_type": lambda r: str(r.get("campaign_type", "SEARCH")),
    "device": lambda r: str(r.get("device")),
    "date": lambda r: str(r.get("date")),
    "week": lambda r: iso_week(r["date"]),
    "keyword": lambda r: f"{r.get('keyword')} ({r.get('match_type')})",
    "ad_group": lambda r: str(r.get("ad_group")),
    "match_type": lambda r: str(r.get("match_type")),
}
GROUP_KEYS_GA4: dict[str, Callable[[dict], str]] = {
    "source_medium": lambda r: f"{r.get('session_source')} / {r.get('session_medium')}",
    "channel": lambda r: channel_of(r.get("session_source"), r.get("session_medium")),
    "landing_page": lambda r: str(r.get("landing_page")),
    "date": lambda r: str(r.get("date")),
    "week": lambda r: iso_week(r["date"]),
}


def group_rows(rows: list[dict], group_by: list[str], keys: dict[str, Callable[[dict], str]]) -> dict[str, list[dict]]:
    if not group_by:
        return {"All matching rows": list(rows)}
    for g in group_by:
        if g not in keys:
            raise ValueError(f"Unknown group_by '{g}'. Options: {sorted(keys)}")
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[" | ".join(keys[g](r) for g in group_by)].append(r)
    return dict(groups)


def row_ids(rows: list[dict]) -> list[str]:
    return [r.get("row_id") for r in rows if r.get("row_id")]


# ---------------------------------------------------------------- comparison
def _pick(m: dict, metrics: Iterable[str]) -> dict:
    return {k: m.get(k) for k in metrics if k in m}


def compare_groups(
    rows: list[dict], current: Period, baseline: Period, group_by: list[str], filt: Callable, f: dict | None,
    metric_fn: Callable, keys: dict, metrics: Iterable[str], top_n: int | None = None, sort_metric: str = "cost",
) -> dict:
    cur_rows = filt(rows, current, f)
    base_rows = filt(rows, baseline, f)
    cur_g = group_rows(cur_rows, group_by, keys)
    base_g = group_rows(base_rows, group_by, keys)
    names = sorted(set(cur_g) | set(base_g))
    metrics = list(metrics)

    def block(name: str, b: list[dict], c: list[dict]) -> dict:
        mb, mc = metric_fn(b), metric_fn(c)
        change, change_pct = {}, {}
        for k in metrics:
            vb, vc = mb.get(k), mc.get(k)
            if vb is None or vc is None:
                continue
            ck = k[:-4] + "_pp" if k.endswith("_pct") else k
            change[ck] = vc - vb
            if vb:
                change_pct[k] = 100.0 * (vc - vb) / abs(vb)
        return {
            "_label": name,
            "segment": name,
            "baseline": {"_rows": row_ids(b), "_period": baseline.label(), **_pick(mb, metrics)},
            "current": {"_rows": row_ids(c), "_period": current.label(), **_pick(mc, metrics)},
            "change": {"_rows": row_ids(b) + row_ids(c), "_formula": "current - baseline (percentage points for _pp)", **change},
            "change_pct": {"_rows": row_ids(b) + row_ids(c), "_formula": "100 * (current - baseline) / baseline", "_unit": "%", **change_pct},
        }

    groups = [block(n, base_g.get(n, []), cur_g.get(n, [])) for n in names]
    omitted = 0
    if top_n and len(groups) > top_n:
        def mag(g: dict) -> float:
            v = g["change"].get(sort_metric)
            return abs(v) if isinstance(v, (int, float)) else 0.0
        groups.sort(key=mag, reverse=True)
        omitted = len(groups) - top_n
        groups = groups[:top_n]
    out = {
        "current_period": current.as_dict(),
        "baseline_period": baseline.as_dict(),
        "group_by": group_by,
        "filters": f or {},
        "total": block("Total (all matching rows)", base_rows, cur_rows),
        "groups": groups if group_by else [],
    }
    if omitted:
        out["note"] = f"{omitted} smaller segments omitted (sorted by absolute change in {sort_metric}); totals include them."
    return out


# ---------------------------------------------------------------- decomposition (Shapley)
RATIO_METRICS = {
    # metric: (numerator field, denominator field, scale)
    "cost_per_conversion": ("cost", "conversions", 1.0),
    "cpc": ("cost", "clicks", 1.0),
    "conversion_rate_pct": ("conversions", "clicks", 100.0),
    "ctr_pct": ("clicks", "impressions", 100.0),
    "roas": ("conversions_value", "cost", 1.0),
    "key_event_rate_pct": ("key_event_conversions", "sessions", 100.0),
    "revenue_per_session": ("purchase_revenue", "sessions", 1.0),
}
ADDITIVE_METRICS = {"cost", "clicks", "impressions", "conversions", "conversions_value", "sessions", "key_event_conversions", "purchase_revenue"}


def _shapley(values_fn: Callable[[int], float], m: int) -> list[float]:
    """Exact Shapley values for an m-player game given v(mask). Enumerates all 2^m coalitions."""
    n_masks = 1 << m
    v = [values_fn(mask) for mask in range(n_masks)]
    fact = [math.factorial(k) for k in range(m + 1)]
    weight = [fact[s] * fact[m - s - 1] / fact[m] for s in range(m)]
    popcount = [bin(mask).count("1") for mask in range(n_masks)]
    phi = [0.0] * m
    for p in range(m):
        bit = 1 << p
        acc = 0.0
        for mask in range(n_masks):
            if mask & bit:
                continue
            acc += weight[popcount[mask]] * (v[mask | bit] - v[mask])
        phi[p] = acc
    return phi


def decompose(
    seg_base: dict[str, dict], seg_cur: dict[str, dict], metric: str, max_split_segments: int = 8, max_segments: int = 13,
) -> dict:
    """Split the change in an aggregate metric into per-segment contributions that sum exactly to the total.

    seg_* map segment name -> summed fields. For ratio metrics the game is v(S) = aggregate ratio when the
    players in S take their current values and all others keep baseline values. With <= max_split_segments
    segments, each segment contributes two players (its numerator change and its denominator change), so the
    output also says how much came from e.g. spend versus conversions.
    """
    names = sorted(set(seg_base) | set(seg_cur))
    zero = defaultdict(float)
    if metric in ADDITIVE_METRICS:
        contribs = []
        tb = sum(seg_base.get(n, zero)[metric] for n in names)
        tc = sum(seg_cur.get(n, zero)[metric] for n in names)
        for n in names:
            d = seg_cur.get(n, zero)[metric] - seg_base.get(n, zero)[metric]
            contribs.append({"segment": n, "contribution": d})
        return {"kind": "additive", "baseline": tb, "current": tc, "contribs": contribs, "split": None}
    if metric not in RATIO_METRICS:
        raise ValueError(f"Unsupported metric '{metric}'. Options: {sorted(RATIO_METRICS) + sorted(ADDITIVE_METRICS)}")
    num, den, scale = RATIO_METRICS[metric]

    # Merge the smallest segments into one bucket when there are too many for exact enumeration.
    merged_note = None
    if len(names) > max_segments:
        def solo(n: str) -> float:
            b, c = seg_base.get(n, zero), seg_cur.get(n, zero)
            return abs((c[num] - b[num])) + abs((c[den] - b[den]))
        ranked = sorted(names, key=solo, reverse=True)
        keep, rest = ranked[: max_segments - 1], ranked[max_segments - 1:]
        other = f"All other segments ({len(rest)})"
        for store in (seg_base, seg_cur):
            agg = defaultdict(float)
            for n in rest:
                for k, v in store.get(n, {}).items():
                    agg[k] += v
            store[other] = agg
        names = keep + [other]
        merged_note = f"{len(rest)} smaller segments merged into '{other}' to keep the calculation exact."

    N0 = sum(seg_base.get(n, zero)[num] for n in names)
    D0 = sum(seg_base.get(n, zero)[den] for n in names)
    dN = [seg_cur.get(n, zero)[num] - seg_base.get(n, zero)[num] for n in names]
    dD = [seg_cur.get(n, zero)[den] - seg_base.get(n, zero)[den] for n in names]
    split = len(names) <= max_split_segments

    if split:
        m = 2 * len(names)  # player 2i = numerator change of segment i, 2i+1 = denominator change

        def v(mask: int) -> float:
            n_ = N0 + sum(dN[i] for i in range(len(names)) if mask >> (2 * i) & 1)
            d_ = D0 + sum(dD[i] for i in range(len(names)) if mask >> (2 * i + 1) & 1)
            if d_ <= 0:
                raise ZeroDivisionError
            return scale * n_ / d_
    else:
        m = len(names)

        def v(mask: int) -> float:
            n_ = N0 + sum(dN[i] for i in range(m) if mask >> i & 1)
            d_ = D0 + sum(dD[i] for i in range(m) if mask >> i & 1)
            if d_ <= 0:
                raise ZeroDivisionError
            return scale * n_ / d_

    phi = _shapley(v, m)
    full = (1 << m) - 1
    base_val, cur_val = v(0), v(full)
    contribs = []
    for i, n in enumerate(names):
        b, c = seg_base.get(n, zero), seg_cur.get(n, zero)
        if split:
            p_num, p_den = phi[2 * i], phi[2 * i + 1]
            solo_mask = (1 << (2 * i)) | (1 << (2 * i + 1))
        else:
            p_num = p_den = None
            solo_mask = 1 << i
        total_i = (p_num + p_den) if split else phi[i]
        entry = {
            "segment": n,
            "contribution": total_i,
            f"from_{num}_change": p_num,
            f"from_{den}_change": p_den,
            f"{num}_change": dN[i],
            f"{den}_change": dD[i],
            f"baseline_{metric}": _div(b[num], b[den], scale),
            f"current_{metric}": _div(c[num], c[den], scale),
            f"baseline_share_of_{den}_pct": _div(b[den], D0, 100),
            f"current_share_of_{den}_pct": _div(c[den], D0 + sum(dD), 100),
            "if_only_this_segment_changed": v(solo_mask) - base_val,
        }
        contribs.append(entry)
    return {
        "kind": "ratio", "baseline": base_val, "current": cur_val, "contribs": contribs, "split": split,
        "numerator": num, "denominator": den, "merged_note": merged_note,
    }


def factor_split_cpa(b: dict, c: dict) -> dict | None:
    """Split one segment's own CPA change into a CPC effect and a conversion-rate effect.

    CPA = CPC / CVR. Two-player Shapley: each factor's effect averaged over both orders. Sums exactly.
    """
    try:
        cpc0, cpc1 = b["cost"] / b["clicks"], c["cost"] / c["clicks"]
        cvr0, cvr1 = b["conversions"] / b["clicks"], c["conversions"] / c["clicks"]
        f = lambda cpc, cvr: cpc / cvr
        cpc_eff = 0.5 * ((f(cpc1, cvr0) - f(cpc0, cvr0)) + (f(cpc1, cvr1) - f(cpc0, cvr1)))
        cvr_eff = 0.5 * ((f(cpc0, cvr1) - f(cpc0, cvr0)) + (f(cpc1, cvr1) - f(cpc1, cvr0)))
        return {"cpc_effect": cpc_eff, "conversion_rate_effect": cvr_eff, "own_cpa_change": f(cpc1, cvr1) - f(cpc0, cvr0)}
    except (ZeroDivisionError, KeyError):
        return None


def sum_fields(rows: list[dict], fields: Iterable[str]) -> dict:
    out = defaultdict(float)
    for r in rows:
        for f in fields:
            out[f] += float(r.get(f) or 0)
    return out


# ---------------------------------------------------------------- change history
CATEGORY_RULES = [
    ("tracking", re.compile(r"CONVERSION|COUNTING|ATTRIBUTION|TAG|TRACKING|GOAL", re.I)),
    ("landing_page", re.compile(r"FINAL_URL|URL|LANDING", re.I)),
    ("bidding", re.compile(r"BID|TARGET_CPA|TARGET_ROAS|STRATEGY", re.I)),
    ("budget", re.compile(r"BUDGET", re.I)),
    ("keywords", re.compile(r"KEYWORD|NEGATIVE", re.I)),
    ("creative", re.compile(r"AD_COPY|HEADLINE|DESCRIPTION|\bAD\b|ASSET|CREATIVE", re.I)),
    ("targeting", re.compile(r"LOCATION|AUDIENCE|SCHEDULE|DEVICE|GEO", re.I)),
    ("status", re.compile(r"STATUS|PAUSE|ENABLE|REMOVE", re.I)),
]
GENERIC_TOKENS = {"search", "shopping", "display", "video", "pmax", "performance", "max", "all", "products", "-", "campaign", "rsa", "ad", "ads", "the", "and", "final", "url"}
NUM_IN_TEXT = re.compile(r"(?<![\w#])-?\d+(?:\.\d+)?")


def categorize(event: dict) -> str:
    text = f"{event.get('resource_type', '')} {event.get('change_type', '')}"
    for cat, rx in CATEGORY_RULES:
        if rx.search(text):
            return cat
    return "other"


def _tokens(s: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", (s or "").lower()) if t and not t.isdigit()}


def resolve_scope(event: dict, campaigns: list[str]) -> dict:
    """Which campaigns a change event touches, and how sure we are."""
    cat = categorize(event)
    name = str(event.get("resource_name") or "")
    if cat == "tracking" or str(event.get("resource_type", "")).upper() in {"CONVERSION_ACTION", "ACCOUNT", "CUSTOMER"}:
        return {"campaigns": list(campaigns), "method": "account-wide (conversion tracking / account setting applies to every campaign)", "confidence": "high"}
    exact = [c for c in campaigns if c.strip().lower() == name.strip().lower()]
    if exact:
        return {"campaigns": exact, "method": "resource_name equals campaign name", "confidence": "high"}
    contained = [c for c in campaigns if c.strip().lower() in name.lower()]
    if len(contained) == 1:
        return {"campaigns": contained, "method": "campaign name contained in resource_name", "confidence": "high"}
    ev_tokens = _tokens(name) - GENERIC_TOKENS
    hits = []
    for c in campaigns:
        distinct = _tokens(c) - GENERIC_TOKENS
        if distinct and distinct & ev_tokens:
            hits.append(c)
    if len(hits) == 1:
        return {"campaigns": hits, "method": f"inferred from name tokens {sorted(ev_tokens & (_tokens(hits[0]) - GENERIC_TOKENS))}", "confidence": "medium"}
    return {"campaigns": [], "method": "could not map resource_name to a campaign" + (f" (ambiguous: {hits})" if hits else ""), "confidence": "none"}


def enrich_events(events: list[dict], tz: str | None, campaigns: list[str]) -> list[dict]:
    out = []
    seen: dict[tuple, str] = {}
    last_new: dict[tuple, tuple[str, str]] = {}
    for ev in sorted(events, key=lambda e: e.get("timestamp_utc", "")):
        local = to_local(ev["timestamp_utc"], tz)
        scope = resolve_scope(ev, campaigns)
        flags = []
        key = (ev.get("resource_name"), ev.get("change_type"), ev.get("old_value"), ev.get("new_value"))
        if key in seen:
            flags.append(f"same resource, change type, old and new value as {seen[key]}: possible duplicate or re-applied change")
        else:
            seen[key] = ev["change_event_id"]
        chain_key = (ev.get("resource_name"), ev.get("change_type"))
        if chain_key in last_new and ev.get("old_value") not in ("", None) and last_new[chain_key][1] != ev.get("old_value"):
            flags.append(f"old_value '{ev.get('old_value')}' does not match the new_value '{last_new[chain_key][1]}' recorded by {last_new[chain_key][0]}")
        last_new[chain_key] = (ev["change_event_id"], ev.get("new_value"))
        cat = categorize(ev)
        if cat == "tracking":
            flags.append("measurement change: conversion counts before and after this point may not be like-for-like")
        nums_old = [float(x) for x in NUM_IN_TEXT.findall(str(ev.get("old_value") or ""))]
        nums_new = [float(x) for x in NUM_IN_TEXT.findall(str(ev.get("new_value") or ""))]
        out.append({
            "_events": [ev["change_event_id"]],
            "_label": ev["change_event_id"],
            "change_event_id": ev["change_event_id"],
            "timestamp_utc": ev["timestamp_utc"],
            "local_time": local.strftime("%Y-%m-%d %H:%M %Z"),
            "local_date": local.date().isoformat(),
            "local_weekday": local.strftime("%A"),
            "user_email": ev.get("user_email"),
            "resource_type": ev.get("resource_type"),
            "resource_name": ev.get("resource_name"),
            "change_type": ev.get("change_type"),
            "old_value": ev.get("old_value"),
            "new_value": ev.get("new_value"),
            "old_value_numbers": nums_old,
            "new_value_numbers": nums_new,
            "category": cat,
            "affected_campaigns": scope["campaigns"],
            "scope_method": scope["method"],
            "scope_confidence": scope["confidence"],
            "flags": flags,
        })
    return out


# ---------------------------------------------------------------- data quality
def data_quality(ads: list[dict], kw: list[dict], sm: list[dict], lp: list[dict], events: list[dict], data_start: str, data_end: str) -> list[dict]:
    issues: list[dict] = []
    # GA4 landing pages should sum to source/medium per day and source/medium.
    sm_tot = defaultdict(lambda: defaultdict(float))
    lp_tot = defaultdict(lambda: defaultdict(float))
    for r in sm:
        k = (r["date"], r.get("session_source"), r.get("session_medium"))
        for f in GA4_SUM:
            sm_tot[k][f] += float(r.get(f) or 0)
    for r in lp:
        k = (r["date"], r.get("session_source"), r.get("session_medium"))
        for f in GA4_SUM:
            lp_tot[k][f] += float(r.get(f) or 0)
    mism = []
    for k in set(sm_tot) | set(lp_tot):
        for f in ("sessions", "key_event_conversions"):
            a, b = sm_tot[k][f], lp_tot[k][f]
            if abs(a - b) > max(0.02, 0.005 * max(a, b)):
                mism.append({"date": k[0], "source_medium": f"{k[1]} / {k[2]}", "field": f, "source_medium_file": a, "landing_page_file": b})
    if mism:
        issues.append({"check": "GA4 landing-page file sums to source/medium file", "status": "mismatch", "count": len(mism), "examples": mism[:5]})
    else:
        issues.append({"check": "GA4 landing-page file sums to source/medium file", "status": "ok"})
    # Missing days per campaign.
    days = (date.fromisoformat(data_end) - date.fromisoformat(data_start)).days + 1
    by_c = defaultdict(set)
    for r in ads:
        by_c[r.get("campaign_name")].add(r["date"])
    gaps = {c: days - len(d) for c, d in by_c.items() if len(d) < days}
    issues.append({"check": "Every campaign has a row for every day", "status": "gaps" if gaps else "ok", "missing_days_by_campaign": gaps})
    # Keyword file vs campaign file for Search.
    kw_c = defaultdict(float)
    ads_c = defaultdict(float)
    for r in kw:
        kw_c[(r["date"], r.get("campaign_name"))] += float(r.get("cost") or 0)
    for r in ads:
        if (r.get("campaign_type") or "SEARCH").upper() == "SEARCH":
            ads_c[(r["date"], r.get("campaign_name"))] += float(r.get("cost") or 0)
    kw_gap = [k for k in ads_c if abs(ads_c[k] - kw_c.get(k, 0)) > max(0.05, 0.01 * ads_c[k])]
    issues.append({
        "check": "Keyword cost sums to Search campaign cost per day",
        "status": "differs" if kw_gap else "ok",
        "days_campaigns_differing": len(kw_gap),
        "note": "Keyword rows can legitimately miss some spend (e.g. search terms outside listed keywords)." if kw_gap else None,
    })
    dup = [e for e in events if any("duplicate" in f or "does not match" in f for f in e.get("flags", []))]
    issues.append({"check": "Change history consistency", "status": "flagged" if dup else "ok", "flagged_events": [e["change_event_id"] for e in dup]})
    return issues
