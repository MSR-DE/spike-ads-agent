"""Single-call baselines: what you get by pasting the data into one prompt.

One LLM call, same model as the agent. `baseline` gets weekly campaign metrics (with CPA already computed), weekly
GA4 by source/medium, and the full change history. `baseline_daily` also gets daily campaign metrics for the last
14 days, so it can see when within the week something moved. No tools, no verifier, no event study, no decomposition.
"""
from __future__ import annotations

import json
import re
import time
from collections import defaultdict
from datetime import date, timedelta

from adsagent import analytics as A
from adsagent.data.repository import FixtureRepository
from adsagent.llm import LLM
from adsagent.periods import default_periods

PROMPT = """You are a senior paid-search analyst. Answer the account manager's question about client "{client_name}" using only the data below.
Currency {currency}. Account timezone {timezone}. Weeks run Monday to Sunday. last_week = {last_week}; week_before = {week_before}.

Question: {question}

Google Ads, weekly by campaign (week = Monday start date; cpa = cost / conversions):
{ads_table}

GA4, weekly by session source / medium:
{ga4_table}
{daily}
Google Ads change history (timestamps UTC):
{changes}

Reply with JSON only, in this shape:
{{"answer": "the reply to the account manager, with figures (under 250 words)",
  "causes": [{{"change_event_id": "id from the change history, or null", "cause": "short name", "label": "supported | ruled_out | cannot_be_determined", "evidence": "one sentence"}}],
  "contributions": {{"total_change": number, "parts": [{{"driver": "name", "value": number}}], "remainder": number}}}}
Label every change event in the change history from the last three weeks. Contributions are in CPA currency units and parts plus remainder must equal the total change."""


def _week(d: str) -> str:
    x = date.fromisoformat(d)
    return (x - timedelta(days=x.weekday())).isoformat()


def build_prompt(repo: FixtureRepository, client_id: str, question: str, daily: bool = False) -> str:
    data = repo.open_client(repo.scope_for(client_id))
    meta = data.meta
    ads = data.rows("ads_campaign_daily")
    dates = sorted(r["date"] for r in ads)
    periods = default_periods(date.fromisoformat(meta.get("data_start") or dates[0]), date.fromisoformat(meta.get("data_end") or dates[-1]))
    by = defaultdict(list)
    for r in ads:
        by[(_week(r["date"]), r["campaign_name"])].append(r)
    lines = ["week,campaign,cost,clicks,impressions,conversions,cpa,cpc,conv_rate_pct,search_is_pct,budget_lost_is_pct"]
    for (wk, camp), rs in sorted(by.items()):
        m = A.ads_metrics(rs)
        f = lambda v, n=2: "" if v is None else f"{v:.{n}f}"
        lines.append(f"{wk},{camp},{m['cost']:.2f},{m['clicks']},{m['impressions']},{m['conversions']:.2f},{f(m['cost_per_conversion'])},{f(m['cpc'])},"
                     f"{f(m['conversion_rate_pct'])},{f(m['search_impression_share_pct'], 1)},{f(m['search_budget_lost_is_pct'], 1)}")
    g = defaultdict(list)
    for r in data.rows("ga4_source_medium"):
        g[(_week(r["date"]), f"{r['session_source']} / {r['session_medium']}")].append(r)
    glines = ["week,source_medium,sessions,key_events,revenue"]
    for (wk, sm), rs in sorted(g.items()):
        m = A.ga4_metrics(rs)
        glines.append(f"{wk},{sm},{m['sessions']},{m['key_event_conversions']:.2f},{m['purchase_revenue']:.2f}")
    changes = "\n".join(json.dumps({k: r.get(k) for k in ("change_event_id", "timestamp_utc", "resource_type", "resource_name", "change_type", "old_value", "new_value")})
                        for r in data.rows("ads_change_history"))
    lw, wb = periods.get("last_week"), periods.get("week_before")
    daily_txt = ""
    if daily:
        start = (wb.start if wb else lw.start).isoformat()
        d = defaultdict(list)
        for r in ads:
            if start <= r["date"] <= lw.end.isoformat():
                d[(r["date"], r["campaign_name"])].append(r)
        dl = ["date,campaign,cost,clicks,conversions,cpa,conv_rate_pct"]
        for (day, camp), rs in sorted(d.items()):
            m = A.ads_metrics(rs)
            cpa = "" if m["cost_per_conversion"] is None else f"{m['cost_per_conversion']:.2f}"
            cr = "" if m["conversion_rate_pct"] is None else f"{m['conversion_rate_pct']:.2f}"
            dl.append(f"{day},{camp},{m['cost']:.2f},{m['clicks']},{m['conversions']:.2f},{cpa},{cr}")
        daily_txt = "\nGoogle Ads, daily by campaign for the last two weeks:\n" + "\n".join(dl) + "\n"
    return PROMPT.format(daily=daily_txt, client_name=meta.get("client_name"), currency=meta.get("currency"), timezone=meta.get("timezone"),
                         last_week=f"{lw.start}..{lw.end}", week_before=f"{wb.start}..{wb.end}" if wb else "n/a", question=question,
                         ads_table="\n".join(lines), ga4_table="\n".join(glines), changes=changes)


async def run_baseline(llm: LLM, repo: FixtureRepository, client_id: str, question: str, daily: bool = False) -> dict:
    prompt = build_prompt(repo, client_id, question, daily)
    t0 = time.time()
    resp, usage = await llm.chat([{"role": "user", "content": prompt}], max_tokens=8000)
    text = resp.choices[0].message.content or ""
    m = re.search(r"\{.*\}", text, re.S)
    try:
        parsed = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        parsed = {}
    return {"raw": text, "parsed": parsed, "usd": usage.usd, "seconds": round(time.time() - t0, 1), "calls": 1,
            "prompt_tokens": usage.prompt_tokens}
