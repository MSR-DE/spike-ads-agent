"""Client-scoped toolbox. The only way the agent touches data.

Every call: (1) permission check against the session's client, in code; (2) deterministic computation;
(3) every number registered as a figure with its source (tool, parameters, formula, row or change-event IDs).
"""
from __future__ import annotations

import json
import traceback
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

from adsagent import analytics as A
from adsagent.data.repository import ClientData, FixtureRepository
from adsagent.figures import FigureRegistry
from adsagent.periods import Period, clamp, default_periods, to_local
from adsagent.permissions import AuditLog, ClientScope, PermissionDenied
from adsagent.sandbox import SandboxRefused, code_digest, run_python
from adsagent.verifier import Verifier

PERIOD_HELP = "Either 'last_week', 'week_before', or an explicit range 'YYYY-MM-DD..YYYY-MM-DD' (inclusive)."
CLIENT_PARAM = {"type": "string", "description": "Optional. Must equal the session's client; any other client is refused."}


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": False}


ADS_FILTERS = {
    "type": "object",
    "description": "Optional filters. Values are matched case-insensitively; lists allowed.",
    "properties": {
        "campaign": {"type": ["string", "array"], "items": {"type": "string"}, "description": "Campaign name(s) or id(s)"},
        "campaign_type": {"type": ["string", "array"], "items": {"type": "string"}, "description": "e.g. SEARCH, SHOPPING, DISPLAY"},
        "device": {"type": ["string", "array"], "items": {"type": "string"}},
        "keyword": {"type": ["string", "array"], "items": {"type": "string"}},
        "match_type": {"type": ["string", "array"], "items": {"type": "string"}},
        "ad_group": {"type": ["string", "array"], "items": {"type": "string"}},
    },
    "additionalProperties": False,
}
GA4_FILTERS = {
    "type": "object",
    "description": "Optional filters. channel is one of google_ads_paid, other_paid, organic_and_owned.",
    "properties": {
        "channel": {"type": ["string", "array"], "items": {"type": "string"}},
        "source_medium": {"type": ["string", "array"], "items": {"type": "string"}, "description": "e.g. 'google / cpc'"},
        "landing_page": {"type": ["string", "array"], "items": {"type": "string"}},
    },
    "additionalProperties": False,
}

TOOL_SPECS: list[dict] = [
    {"name": "get_account_info", "description": "Client name, Ads customer ID, GA4 property, data range, default comparison weeks (last complete Mon-Sun week and the week before), campaigns with types, GA4 source/mediums with channel labels, landing pages. Call this first.",
     "parameters": _obj({"client_id": CLIENT_PARAM})},
    {"name": "get_campaign_metrics", "description": "Google Ads campaign metrics for one date range: spend (cost), clicks, impressions, conversions, cost per conversion, CPC, CTR, conversion rate, impression share (Search only). Group by campaign, campaign_type, device, date or week.",
     "parameters": _obj({"client_id": CLIENT_PARAM, "customer_id": {"type": "string", "description": "Optional Ads customer ID; must be this client's."},
                         "period": {"type": "string", "description": PERIOD_HELP},
                         "group_by": {"type": "array", "items": {"type": "string", "enum": ["campaign", "campaign_type", "device", "date", "week"]}},
                         "filters": ADS_FILTERS,
                         "metrics": {"type": "array", "items": {"type": "string"}, "description": "Optional subset of metric names to return"}}, ["period"])},
    {"name": "get_keyword_metrics", "description": "Google Ads keyword metrics (Search campaigns only) for one date range. Group by keyword, campaign, ad_group, match_type, device, date. Returns the top_n groups by cost.",
     "parameters": _obj({"client_id": CLIENT_PARAM, "customer_id": {"type": "string"}, "period": {"type": "string", "description": PERIOD_HELP},
                         "group_by": {"type": "array", "items": {"type": "string", "enum": ["keyword", "campaign", "ad_group", "match_type", "device", "date", "week"]}},
                         "filters": ADS_FILTERS, "top_n": {"type": "integer", "minimum": 1, "maximum": 50}}, ["period"])},
    {"name": "get_change_history", "description": "Google Ads change history (bids, budgets, bidding strategy, keywords, ads, final URLs, conversion settings) with UTC and account-local timestamps, weekday, category, affected campaigns and data-quality flags (duplicates, tracking changes).",
     "parameters": _obj({"client_id": CLIENT_PARAM, "customer_id": {"type": "string"},
                         "period": {"type": "string", "description": "Optional. " + PERIOD_HELP + " Matched on the account-local date."},
                         "category": {"type": "string", "enum": ["tracking", "landing_page", "bidding", "budget", "keywords", "creative", "targeting", "status", "other"]},
                         "campaign": {"type": "string"}})},
    {"name": "get_ga4_source_medium", "description": "GA4 sessions, key-event conversions, revenue by session source/medium for one date range, with a channel label (google_ads_paid, other_paid, organic_and_owned). Group by source_medium, channel, date or week.",
     "parameters": _obj({"client_id": CLIENT_PARAM, "ga4_property": {"type": "string", "description": "Optional; must be this client's property."},
                         "period": {"type": "string", "description": PERIOD_HELP},
                         "group_by": {"type": "array", "items": {"type": "string", "enum": ["source_medium", "channel", "date", "week"]}},
                         "filters": GA4_FILTERS}, ["period"])},
    {"name": "get_ga4_landing_pages", "description": "GA4 sessions, key-event conversions, revenue by landing page (and source/medium) for one date range. Filter by channel to keep paid and organic apart.",
     "parameters": _obj({"client_id": CLIENT_PARAM, "ga4_property": {"type": "string"}, "period": {"type": "string", "description": PERIOD_HELP},
                         "group_by": {"type": "array", "items": {"type": "string", "enum": ["landing_page", "source_medium", "channel", "date", "week"]}},
                         "filters": GA4_FILTERS}, ["period"])},
    {"name": "compare_periods", "description": "Compare two date ranges for any dataset, per segment: baseline, current, change and change_pct for each metric (rates change in percentage points, keys ending _pp). Use for 'what changed' questions.",
     "parameters": _obj({"client_id": CLIENT_PARAM,
                         "dataset": {"type": "string", "enum": ["ads_campaign", "ads_keyword", "ga4_source_medium", "ga4_landing_page"]},
                         "current": {"type": "string", "description": PERIOD_HELP}, "baseline": {"type": "string", "description": PERIOD_HELP},
                         "group_by": {"type": "array", "items": {"type": "string"}, "description": "Segment keys, e.g. ['campaign'], ['campaign','device'], ['keyword'], ['landing_page'], ['channel']"},
                         "filters": {"type": "object", "description": "Ads filters (campaign, campaign_type, device, keyword, match_type, ad_group) or GA4 filters (channel, source_medium, landing_page)"},
                         "metrics": {"type": "array", "items": {"type": "string"}}, "top_n": {"type": "integer", "minimum": 1, "maximum": 40}},
                        ["dataset", "current", "baseline"])},
    {"name": "decompose_change", "description": "Split the change in an aggregate metric (e.g. cost_per_conversion for Search) into exact per-segment contributions using Shapley values; contributions plus remainder sum to the total change. With up to 8 segments each contribution is further split into the part from the numerator change (e.g. cost) and the denominator change (e.g. conversions). For cost_per_conversion also splits each segment's own CPA change into a CPC effect and a conversion-rate effect.",
     "parameters": _obj({"client_id": CLIENT_PARAM,
                         "metric": {"type": "string", "enum": sorted(list(A.RATIO_METRICS) + list(A.ADDITIVE_METRICS))},
                         "dataset": {"type": "string", "enum": ["ads_campaign", "ads_keyword", "ga4_source_medium", "ga4_landing_page"]},
                         "dimension": {"type": "array", "items": {"type": "string"}, "description": "Segment keys, e.g. ['campaign'] or ['campaign','device'] or ['keyword']"},
                         "current": {"type": "string", "description": PERIOD_HELP}, "baseline": {"type": "string", "description": PERIOD_HELP},
                         "filters": {"type": "object"}}, ["metric", "dataset", "dimension", "current", "baseline"])},
    {"name": "attribute_contributions", "description": "Group the segment contributions of an earlier decompose_change result into named drivers (e.g. one per suspected cause) and compute, in code, each driver's total and the unexplained remainder. Use this for the contribution table in the final answer so parts + remainder add up exactly.",
     "parameters": _obj({"client_id": CLIENT_PARAM, "decomposition_result_id": {"type": "string", "description": "result_id of a decompose_change call, e.g. 'R5'"},
                         "drivers": {"type": "array", "items": {"type": "object", "properties": {
                             "driver": {"type": "string"}, "segments": {"type": "array", "items": {"type": "string"}},
                             "part": {"type": "string", "enum": ["total", "numerator", "denominator"], "description": "Which part of each segment's contribution to take (default total)."}},
                             "required": ["driver", "segments"], "additionalProperties": False}}},
                        ["decomposition_result_id", "drivers"])},
    {"name": "analyze_change_event", "description": "Event study for one change-history event: daily averages for the affected campaigns before vs after the account-local change date, the same for untouched campaigns of the same type as a control, the difference between them, overlapping change events, GA4 google/cpc trend over the same windows and, for final-URL changes, old vs new landing page performance.",
     "parameters": _obj({"client_id": CLIENT_PARAM, "change_event_id": {"type": "string"},
                         "window_days": {"type": "integer", "minimum": 2, "maximum": 21, "description": "Days before and after (default 7)"}}, ["change_event_id"])},
    {"name": "cross_check_ads_vs_ga4", "description": "Cross-check Google Ads conversions against GA4 for two periods. Compares Ads with GA4 google / cpc only (paid Google traffic), and reports other paid and organic/owned GA4 traffic separately, never summed with Ads. Flags tracking changes in the window and the divergence between the two systems.",
     "parameters": _obj({"client_id": CLIENT_PARAM, "current": {"type": "string", "description": PERIOD_HELP}, "baseline": {"type": "string", "description": PERIOD_HELP},
                         "ads_campaign_type": {"type": "string", "description": "Optional, e.g. SEARCH. Default: all Ads campaigns (GA4 google/cpc includes all of them)."}},
                        ["current", "baseline"])},
    {"name": "check_data_quality", "description": "Data-quality checks for this client: GA4 landing pages vs source/medium totals, missing days, keyword vs campaign spend, duplicate or inconsistent change-history records.",
     "parameters": _obj({"client_id": CLIENT_PARAM})},
    {"name": "run_python", "description": "Run Python for a calculation no other tool covers. Runs in an isolated sandbox that only holds THIS client's data; no network. Use load('ads_campaign_daily'|'ads_keyword_daily'|'ads_change_history'|'ga4_source_medium'|'ga4_landing_page'|'meta') for rows (list of dicts) or load_df(name) for a pandas DataFrame. Put the numbers you need in a dict named `result`; each number becomes a citable figure. Show your filters in the code.",
     "parameters": _obj({"client_id": CLIENT_PARAM, "purpose": {"type": "string", "description": "One line: what this computes"},
                         "code": {"type": "string"}}, ["purpose", "code"])},
    {"name": "web_search", "description": "Search the public web for context the client's data cannot show (platform outages, policy changes, competitor promotions, seasonality news). Results are PUBLIC CONTEXT, never client data; report them separately.",
     "parameters": _obj({"query": {"type": "string"}}, ["query"])},
    {"name": "save_report_draft", "description": "Save a client-report draft file for human review: short summary, cause table, message for the client, gaps, and an automatically generated source list for every cited figure. Text must cite figures as [Fn] like the final answer.",
     "parameters": _obj({"client_id": CLIENT_PARAM, "title": {"type": "string"}, "summary_markdown": {"type": "string"},
                         "client_message_markdown": {"type": "string", "description": "What to tell the client, in plain language"},
                         "causes": {"type": "array", "items": {"type": "object"}}, "gaps": {"type": "array", "items": {"type": "string"}},
                         "next_steps": {"type": "array", "items": {"type": "string"}}}, ["title", "summary_markdown", "client_message_markdown"])},
    {"name": "final_answer", "description": "Submit the answer to the account manager. A deterministic verifier checks every number against tool output before it is shown; if it rejects the answer you get the problems back and must fix them.",
     "parameters": _obj({
         "answer_markdown": {"type": "string", "description": "The reply. Every number must be followed by its figure reference, e.g. '$17.79 [F12]'."},
         "causes": {"type": "array", "items": {"type": "object", "properties": {
             "cause": {"type": "string"}, "label": {"type": "string", "enum": ["supported", "ruled_out", "cannot_be_determined"]},
             "evidence": {"type": "string"}, "figure_ids": {"type": "array", "items": {"type": "string"}},
             "change_event_ids": {"type": "array", "items": {"type": "string"}, "description": "Only the change event(s) this cause is about. Overlapping events go in the evidence text, not here."}},
            "required": ["cause", "label", "evidence"], "additionalProperties": False}},
         "contribution_check": {"type": "object", "description": "For a metric change: the total change figure, each driver's contribution figure and the remainder figure (from attribute_contributions).",
                                "properties": {"total_change_figure": {"type": "string"}, "parts": {"type": "array", "items": {"type": "object", "properties": {"driver": {"type": "string"}, "figure": {"type": "string"}}, "required": ["driver", "figure"]}},
                                               "remainder_figure": {"type": "string"}}},
         "gaps": {"type": "array", "items": {"type": "string"}, "description": "Gaps, assumptions and disagreements between data sources"},
         "public_context": {"type": "array", "items": {"type": "object", "properties": {"finding": {"type": "string"}, "url": {"type": "string"}}}, "description": "Findings from web_search, kept apart from client data"}},
         ["answer_markdown"])},
]


@dataclass
class ToolResult:
    name: str
    text: str
    summary: str
    result_id: str | None = None
    raw: Any = None
    refused: bool = False
    error: str | None = None
    figure_ids: list[str] = field(default_factory=list)
    final: dict | None = None


class Toolbox:
    def __init__(self, *, repo: FixtureRepository, scope: ClientScope, registry: FigureRegistry, results: dict,
                 audit: AuditLog, session_id: str, reports_dir: Path, sandbox_timeout_s: int = 20,
                 web_search_fn: Callable[[str], dict] | None = None):
        self.repo = repo
        self.scope = scope
        self.data: ClientData = repo.open_client(scope)
        self.registry = registry
        self.results = results  # result_id -> raw result (persisted by the session)
        self.audit = audit
        self.session_id = session_id
        self.reports_dir = reports_dir
        self.sandbox_timeout_s = sandbox_timeout_s
        self.web_search_fn = web_search_fn
        meta = self.data.meta
        self.tz = meta.get("timezone")
        self.currency = meta.get("currency", "USD")
        ads = self.data.rows("ads_campaign_daily")
        dates = sorted({r["date"] for r in ads}) or [meta.get("data_start"), meta.get("data_end")]
        self.data_start = date.fromisoformat(meta.get("data_start") or dates[0])
        self.data_end = date.fromisoformat(meta.get("data_end") or dates[-1])
        self.periods = default_periods(self.data_start, self.data_end)
        self.campaigns = sorted({r["campaign_name"] for r in ads})
        self.campaign_types = {r["campaign_name"]: r.get("campaign_type", "SEARCH") for r in ads}
        self._events = A.enrich_events(self.data.rows("ads_change_history"), self.tz, self.campaigns)
        self.change_event_ids = {e["change_event_id"] for e in self._events}
        self.final_attempts = 0

    # ------------------------------------------------------------------ plumbing
    @staticmethod
    def specs() -> list[dict]:
        return [{"type": "function", "function": s} for s in TOOL_SPECS]

    def protected_names(self) -> list[str]:
        names = list(self.campaigns)
        names += [e.get("resource_name") or "" for e in self._events]
        names += [str(e.get("old_value") or "") for e in self._events] + [str(e.get("new_value") or "") for e in self._events]
        names += sorted({r.get("landing_page", "") for r in self.data.rows("ga4_landing_page")})
        names += sorted({f"{r.get('keyword')}" for r in self.data.rows("ads_keyword_daily")})
        names += sorted({f"{r.get('ad_group')}" for r in self.data.rows("ads_keyword_daily")})
        names += [str(self.data.meta.get("google_ads_customer_id", "")), str(self.data.meta.get("ga4_property", ""))]
        return names

    def verifier(self) -> Verifier:
        return Verifier(self.registry, self.change_event_ids, self.protected_names())

    def _period(self, spec: str | None, *, required: bool = True) -> Period | None:
        if not spec:
            if required:
                raise ValueError("period is required. " + PERIOD_HELP)
            return None
        s = str(spec).strip()
        if s in self.periods:
            return self.periods[s]
        if s in ("prior_week", "previous_week", "week_before_last"):
            return self.periods.get("week_before")
        if ".." in s:
            a, b = s.split("..", 1)
            p = Period.parse(a.strip(), b.strip())
        elif len(s) == 10:
            p = Period.parse(s, s)
        else:
            raise ValueError(f"Cannot read period '{spec}'. " + PERIOD_HELP)
        c = clamp(p, self.data_start, self.data_end)
        if c is None:
            raise ValueError(f"Period {p.label()} is outside the data range {self.data_start}..{self.data_end}.")
        return c

    def _new_result_id(self) -> str:
        return f"R{len(self.results) + 1}"

    def _emit(self, name: str, args: dict, payload: dict, summary: str, notes: list[str] | None = None) -> ToolResult:
        rid = self._new_result_id()
        clean_args = {k: v for k, v in args.items() if k not in ("client_id", "code")}
        base = {"tool": name, "params": clean_args, "client_id": self.scope.client_id, "result_id": rid}
        if name == "run_python":
            base["code_sha"] = code_digest(args.get("code", ""))
        self.registry.pop_new()
        annotated = self.registry.annotate(payload, base)
        figs = self.registry.pop_new()
        self.results[rid] = {"tool": name, "params": clean_args, "payload": _strip_hidden(payload), "figure_ids": figs}
        body = {"result_id": rid, **annotated}
        if notes:
            body["notes"] = notes
        text = json.dumps(body, separators=(",", ":"), ensure_ascii=False)
        return ToolResult(name=name, text=text, summary=summary, result_id=rid, raw=payload, figure_ids=figs)

    def call(self, name: str, args: dict | None) -> ToolResult:
        args = dict(args or {})
        try:
            self.scope.check(tool=name, client_id=args.get("client_id"), customer_id=args.get("customer_id"), ga4_property=args.get("ga4_property"))
            fn = getattr(self, f"t_{name}", None)
            if fn is None:
                raise ValueError(f"Unknown tool '{name}'")
            return fn(args)
        except PermissionDenied as e:
            self.audit.record({"session_id": self.session_id, "client_id": self.scope.client_id, "tool": name,
                               "requested": e.requested, "decision": "refused", "reason": str(e)})
            return ToolResult(name=name, text=json.dumps({"error": "PERMISSION_DENIED", "message": str(e)}), summary=f"Refused: {e}", refused=True, error=str(e))
        except SandboxRefused as e:
            self.audit.record({"session_id": self.session_id, "client_id": self.scope.client_id, "tool": name,
                               "decision": "refused", "reason": str(e)})
            return ToolResult(name=name, text=json.dumps({"error": "PERMISSION_DENIED", "message": str(e)}), summary=f"Refused: {e}", refused=True, error=str(e))
        except (ValueError, KeyError, TypeError) as e:
            return ToolResult(name=name, text=json.dumps({"error": "BAD_REQUEST", "message": str(e)}), summary=f"Error: {e}", error=str(e))
        except Exception as e:  # pragma: no cover - surfaced to the model, logged for us
            return ToolResult(name=name, text=json.dumps({"error": "TOOL_FAILED", "message": f"{type(e).__name__}: {e}"}),
                              summary=f"Tool failed: {e}", error=traceback.format_exc())

    # ------------------------------------------------------------------ tools
    def t_get_account_info(self, args: dict) -> ToolResult:
        meta = self.data.meta
        sm = sorted({(r["session_source"], r["session_medium"]) for r in self.data.rows("ga4_source_medium")})
        lps = sorted({r["landing_page"] for r in self.data.rows("ga4_landing_page")})
        devices = sorted({r["device"] for r in self.data.rows("ads_campaign_daily")})
        payload = {
            "client_id": self.scope.client_id,
            "client_name": meta.get("client_name"),
            "currency": self.currency,
            "timezone": self.tz,
            "google_ads_customer_id": meta.get("google_ads_customer_id"),
            "ga4_property": meta.get("ga4_property"),
            "data_range": f"{self.data_start}..{self.data_end}",
            "named_periods": {k: f"{p.start}..{p.end}" for k, p in self.periods.items()},
            "campaigns": [{"name": c, "type": self.campaign_types[c]} for c in self.campaigns],
            "devices": devices,
            "ga4_source_mediums": [{"source_medium": f"{s} / {m}", "channel": A.channel_of(s, m)} for s, m in sm],
            "landing_pages": lps,
            "change_events_total": str(len(self._events)),
        }
        return self._emit("get_account_info", args, payload, f"Loaded account info for {meta.get('client_name')}", [A.CHANNEL_NOTE, "Weeks run Monday to Sunday. 'last_week' is the last complete week in the data."])

    def _ads_table(self, name: str, args: dict, dataset: str, default_group: list[str]) -> ToolResult:
        period = self._period(args.get("period"))
        group_by = list(args.get("group_by") or default_group)
        rows = A.filter_ads(self.data.rows(dataset), period, args.get("filters"))
        groups = A.group_rows(rows, group_by, A.GROUP_KEYS_ADS)
        metrics = list(args.get("metrics") or A.ADS_DEFAULT_METRICS)
        if dataset == "ads_keyword_daily":
            metrics = [m for m in metrics if not m.startswith("search_")]
        out = []
        for g, rs in groups.items():
            m = A.ads_metrics(rs)
            out.append({"_label": g, "_rows": A.row_ids(rs), "_period": period.label(), "segment": g, **{k: m.get(k) for k in metrics}})
        out.sort(key=lambda x: -(x.get("cost") or 0))
        top_n = args.get("top_n")
        note = None
        if top_n and len(out) > top_n:
            note = f"{len(out) - top_n} smaller groups omitted (sorted by cost)."
            out = out[:top_n]
        total = A.ads_metrics(rows)
        payload = {"period": period.as_dict(), "group_by": group_by, "filters": args.get("filters") or {},
                   "total": {"_label": "Total (all matching rows)", "_rows": A.row_ids(rows), "_period": period.label(), **{k: total.get(k) for k in metrics}},
                   "groups": out}
        notes = [note] if note else []
        if not rows:
            notes.append("No rows matched these filters.")
        return self._emit(name, args, payload, f"{len(rows)} rows, {len(out)} groups ({period.label()})", notes)

    def t_get_campaign_metrics(self, args: dict) -> ToolResult:
        return self._ads_table("get_campaign_metrics", args, "ads_campaign_daily", ["campaign"])

    def t_get_keyword_metrics(self, args: dict) -> ToolResult:
        args.setdefault("top_n", 15)
        return self._ads_table("get_keyword_metrics", args, "ads_keyword_daily", ["keyword"])

    def t_get_change_history(self, args: dict) -> ToolResult:
        period = self._period(args.get("period"), required=False)
        evs = self._events
        if period:
            evs = [e for e in evs if period.contains(e["local_date"])]
        if args.get("category"):
            evs = [e for e in evs if e["category"] == args["category"]]
        if args.get("campaign"):
            c = str(args["campaign"]).lower()
            evs = [e for e in evs if c in str(e["resource_name"]).lower() or any(c == a.lower() for a in e["affected_campaigns"])]
        payload = {"timezone": self.tz, "period": period.as_dict() if period else "all", "events": evs}
        return self._emit("get_change_history", args, payload, f"{len(evs)} change events", ["local_date/local_weekday use the account timezone; timestamp_utc is the raw record."])

    def _ga4_table(self, name: str, args: dict, dataset: str, default_group: list[str]) -> ToolResult:
        period = self._period(args.get("period"))
        group_by = list(args.get("group_by") or default_group)
        rows = A.filter_ga4(self.data.rows(dataset), period, args.get("filters"))
        groups = A.group_rows(rows, group_by, A.GROUP_KEYS_GA4)
        out = []
        for g, rs in groups.items():
            m = A.ga4_metrics(rs)
            entry = {"_label": g, "_rows": A.row_ids(rs), "_period": period.label(), "segment": g, **{k: m.get(k) for k in A.GA4_DEFAULT_METRICS}}
            if group_by == ["source_medium"] and rs:
                entry["channel"] = A.channel_of(rs[0]["session_source"], rs[0]["session_medium"])
            out.append(entry)
        out.sort(key=lambda x: -(x.get("sessions") or 0))
        payload = {"period": period.as_dict(), "group_by": group_by, "filters": args.get("filters") or {}, "groups": out}
        if not args.get("filters"):
            payload["note"] = "No channel filter: paid and organic rows are listed separately, do not add them to Ads figures."
        return self._emit(name, args, payload, f"{len(rows)} GA4 rows, {len(out)} groups ({period.label()})", [A.CHANNEL_NOTE])

    def t_get_ga4_source_medium(self, args: dict) -> ToolResult:
        return self._ga4_table("get_ga4_source_medium", args, "ga4_source_medium", ["source_medium"])

    def t_get_ga4_landing_pages(self, args: dict) -> ToolResult:
        return self._ga4_table("get_ga4_landing_pages", args, "ga4_landing_page", ["landing_page"])

    def _dataset(self, dataset: str):
        if dataset == "ads_campaign":
            return self.data.rows("ads_campaign_daily"), A.filter_ads, A.ads_metrics, A.GROUP_KEYS_ADS, A.ADS_DEFAULT_METRICS, A.ADS_SUM
        if dataset == "ads_keyword":
            return self.data.rows("ads_keyword_daily"), A.filter_ads, A.ads_metrics, A.GROUP_KEYS_ADS, [m for m in A.ADS_DEFAULT_METRICS if not m.startswith("search_")], A.ADS_SUM
        if dataset == "ga4_source_medium":
            return self.data.rows("ga4_source_medium"), A.filter_ga4, A.ga4_metrics, A.GROUP_KEYS_GA4, A.GA4_DEFAULT_METRICS, A.GA4_SUM
        if dataset == "ga4_landing_page":
            return self.data.rows("ga4_landing_page"), A.filter_ga4, A.ga4_metrics, A.GROUP_KEYS_GA4, A.GA4_DEFAULT_METRICS, A.GA4_SUM
        raise ValueError(f"Unknown dataset '{dataset}'")

    def t_compare_periods(self, args: dict) -> ToolResult:
        rows, filt, mfn, keys, default_metrics, _ = self._dataset(args["dataset"])
        cur, base = self._period(args["current"]), self._period(args["baseline"])
        group_by = list(args.get("group_by") or [])
        metrics = list(args.get("metrics") or default_metrics)
        top_n = args.get("top_n") or (15 if args["dataset"] in ("ads_keyword", "ga4_landing_page") else None)
        sort_metric = "cost" if args["dataset"].startswith("ads") else "sessions"
        payload = A.compare_groups(rows, cur, base, group_by, filt, args.get("filters"), mfn, keys, metrics, top_n, sort_metric)
        notes = []
        if args["dataset"].startswith("ga4") and not (args.get("filters") or {}).get("channel") and "channel" not in group_by and "source_medium" not in group_by:
            notes.append("This GA4 comparison mixes paid and organic traffic. Filter by channel before comparing with Ads.")
        return self._emit("compare_periods", args, payload, f"Compared {cur.label()} with {base.label()} by {group_by or 'total'}", notes)

    def t_decompose_change(self, args: dict) -> ToolResult:
        rows, filt, mfn, keys, _, sum_fields = self._dataset(args["dataset"])
        cur, base = self._period(args["current"]), self._period(args["baseline"])
        dim = list(args.get("dimension") or [])
        if not dim:
            raise ValueError("dimension is required, e.g. ['campaign']")
        metric = args["metric"]
        f = args.get("filters")
        cur_rows, base_rows = filt(rows, cur, f), filt(rows, base, f)
        cur_g, base_g = A.group_rows(cur_rows, dim, keys), A.group_rows(base_rows, dim, keys)
        seg_c = {k: A.sum_fields(v, sum_fields) for k, v in cur_g.items()}
        seg_b = {k: A.sum_fields(v, sum_fields) for k, v in base_g.items()}
        d = A.decompose(seg_b, seg_c, metric)
        total_change = d["current"] - d["baseline"]
        contribs = []
        for c in d["contribs"]:
            seg = c["segment"]
            seg_rows = A.row_ids(base_g.get(seg, [])) + A.row_ids(cur_g.get(seg, []))
            entry = {"_label": seg, "_rows": seg_rows, "_formula": "Shapley value (see method)", **{k: v for k, v in c.items() if v is not None}}
            if "if_only_this_segment_changed" in entry:
                entry["_formula"] = {"if_only_this_segment_changed": f"aggregate {metric} with only this segment at current values minus baseline aggregate",
                                     f"baseline_{metric}": A.RATIO_METRICS.get(metric, ("", "", 1))[0] + " / " + A.RATIO_METRICS.get(metric, ("", "", 1))[1] if metric in A.RATIO_METRICS else None,
                                     f"current_{metric}": A.RATIO_METRICS.get(metric, ("", "", 1))[0] + " / " + A.RATIO_METRICS.get(metric, ("", "", 1))[1] if metric in A.RATIO_METRICS else None,
                                     "contribution": "Shapley value over segment changes", f"from_{d.get('numerator')}_change": "Shapley value of this segment's numerator change",
                                     f"from_{d.get('denominator')}_change": "Shapley value of this segment's denominator change"}
            if total_change:
                entry["share_of_change_pct"] = 100.0 * c["contribution"] / total_change
            if metric == "cost_per_conversion":
                fs = A.factor_split_cpa(seg_b.get(seg, {}), seg_c.get(seg, {}))
                if fs:
                    entry["own_cpa_drivers"] = {"_formula": "two-factor Shapley split of this segment's CPA = CPC / conversion rate", **fs}
            contribs.append(entry)
        contribs.sort(key=lambda x: -abs(x["contribution"]))
        s = sum(c["contribution"] for c in d["contribs"])
        all_rows = A.row_ids(base_rows) + A.row_ids(cur_rows)
        payload = {
            "metric": metric, "dataset": args["dataset"], "dimension": dim, "filters": f or {},
            "current_period": cur.as_dict(), "baseline_period": base.as_dict(),
            "method": ("Shapley decomposition: v(S) = aggregate metric when segments in S take current values and the rest keep baseline values. "
                       "Contributions are order-independent and sum exactly to the total change." + (" Each segment has two players: its numerator change and its denominator change." if d["split"] else "")),
            "total": {"_label": f"Aggregate {metric}", "_rows": all_rows, "baseline": d["baseline"], "current": d["current"], "change": total_change,
                      **({"change_pct": 100.0 * total_change / d["baseline"]} if d["baseline"] else {})},
            "contributions": contribs,
            "check": {"_label": "Sum check", "_rows": all_rows, "sum_of_contributions": s, "remainder": total_change - s},
        }
        if d.get("merged_note"):
            payload["note"] = d["merged_note"]
        res = self._emit("decompose_change", args, payload, f"Decomposed {metric} change by {dim}: {len(contribs)} segments")
        self.results[res.result_id]["decomposition"] = {"total_change": total_change, "contribs": d["contribs"], "metric": metric,
                                                         "numerator": d.get("numerator"), "denominator": d.get("denominator"),
                                                         "rows": {c["segment"]: A.row_ids(base_g.get(c["segment"], [])) + A.row_ids(cur_g.get(c["segment"], [])) for c in d["contribs"]}}
        return res

    def t_attribute_contributions(self, args: dict) -> ToolResult:
        rid = str(args["decomposition_result_id"])
        res = self.results.get(rid)
        if not res or "decomposition" not in res:
            raise ValueError(f"{rid} is not a decompose_change result in this session")
        d = res["decomposition"]
        by_seg = {c["segment"]: c for c in d["contribs"]}
        used: dict[str, str] = {}
        out = []
        for drv in args.get("drivers") or []:
            part = drv.get("part") or "total"
            segs = []
            for s in drv.get("segments") or []:
                match = next((k for k in by_seg if k.lower() == str(s).lower()), None)
                if not match:
                    raise ValueError(f"Segment '{s}' is not in {rid}. Segments: {sorted(by_seg)}")
                segs.append(match)
            val = 0.0
            for s in segs:
                c = by_seg[s]
                key = (s, part)
                if key in used or (s, "total") in used or (part == "total" and any(k[0] == s for k in used)):
                    raise ValueError(f"Segment '{s}' ({part}) is already assigned to driver '{used.get(key) or used.get((s, 'total'))}'. Each part can only be counted once.")
                used[key] = drv["driver"]
                if part == "total":
                    val += c["contribution"]
                elif part == "numerator":
                    val += c.get(f"from_{d['numerator']}_change") or 0.0
                else:
                    val += c.get(f"from_{d['denominator']}_change") or 0.0
            rows = [r for s in segs for r in d["rows"].get(s, [])]
            out.append({"_label": drv["driver"], "_rows": rows, "_formula": f"sum of {part} Shapley contributions of {segs} from {rid}",
                        "driver": drv["driver"], "segments": segs, "part": part, "contribution": val,
                        **({"share_of_change_pct": 100.0 * val / d["total_change"]} if d["total_change"] else {})})
        assigned = sum(x["contribution"] for x in out)
        unassigned = [s for s in by_seg if (s, "total") not in used and not ((s, "numerator") in used and (s, "denominator") in used)]
        payload = {
            "decomposition_result_id": rid, "metric": d["metric"],
            "total_change": {"_label": "Total change", "_formula": f"total change from {rid}", "value": d["total_change"]},
            "drivers": out,
            "unexplained_remainder": {"_label": "Not attributed to any listed driver", "_formula": f"total change - sum of driver contributions ({rid})",
                                      "value": d["total_change"] - assigned, "segments_not_assigned": unassigned},
        }
        return self._emit("attribute_contributions", args, payload, f"Attributed {d['metric']} change to {len(out)} drivers")

    def t_analyze_change_event(self, args: dict) -> ToolResult:
        eid = str(args["change_event_id"])
        ev = next((e for e in self._events if e["change_event_id"] == eid), None)
        if not ev:
            raise ValueError(f"Change event '{eid}' is not in this client's change history")
        w = int(args.get("window_days") or 7)
        d0 = date.fromisoformat(ev["local_date"])
        pre = clamp(Period(d0 - timedelta(days=w), d0 - timedelta(days=1)), self.data_start, self.data_end)
        post = clamp(Period(d0 + timedelta(days=1), d0 + timedelta(days=w)), self.data_start, self.data_end)
        if not pre or not post:
            raise ValueError("Not enough data before or after this change for an event study")
        affected = ev["affected_campaigns"]
        ads = self.data.rows("ads_campaign_daily")
        ctypes_aff = {self.campaign_types.get(c) for c in affected}
        candidates = [c for c in self.campaigns if c not in affected and self.campaign_types.get(c) in ctypes_aff]
        # A control campaign must not have its own (non account-wide) change inside the study window.
        lo_s, hi_s = (d0 - timedelta(days=w)).isoformat(), (d0 + timedelta(days=w)).isoformat()
        touched: dict[str, list[str]] = {}
        for e in self._events:
            if e["change_event_id"] == eid or not (lo_s <= e["local_date"] <= hi_s) or e["category"] == "tracking":
                continue
            for c in e["affected_campaigns"]:
                touched.setdefault(c, []).append(e["change_event_id"])
        control = [c for c in candidates if c not in touched]
        excluded = {c: touched[c] for c in candidates if c in touched}

        def window_stats(camps: list[str], p: Period) -> dict:
            rs = [r for r in A.filter_ads(ads, p, {"campaign": camps})] if camps else []
            m = A.ads_metrics(rs)
            days = p.days
            out = {"_rows": A.row_ids(rs), "_period": p.label(),
                   "cost_per_day": m["cost"] / days, "clicks_per_day": m["clicks"] / days, "impressions_per_day": m["impressions"] / days,
                   "conversions_per_day": m["conversions"] / days, "cost_per_conversion": m["cost_per_conversion"], "cpc": m["cpc"],
                   "conversion_rate_pct": m["conversion_rate_pct"], "ctr_pct": m["ctr_pct"],
                   "search_impression_share_pct": m["search_impression_share_pct"], "search_budget_lost_is_pct": m["search_budget_lost_is_pct"],
                   "search_rank_lost_is_pct": m["search_rank_lost_is_pct"],
                   "_formula": {"cost_per_day": "sum(cost) / days", "clicks_per_day": "sum(clicks) / days", "impressions_per_day": "sum(impressions) / days", "conversions_per_day": "sum(conversions) / days"}}
            return {k: v for k, v in out.items() if v is not None}

        def shift(a: dict, b: dict) -> dict:
            out = {"_formula": "100 * (after - before) / before (rates: after - before in percentage points, keys ending _pp)"}
            for k, v in a.items():
                if k.startswith("_") or not isinstance(v, (int, float)) or k not in b:
                    continue
                if k.endswith("_pct"):
                    out[k[:-4] + "_pp"] = b[k] - v
                elif v:
                    out[k + "_change_pct"] = 100.0 * (b[k] - v) / v
            return out

        aff_pre, aff_post = window_stats(affected, pre), window_stats(affected, post)
        payload: dict[str, Any] = {
            "event": {k: v for k, v in ev.items() if k in ("change_event_id", "local_time", "local_weekday", "resource_type", "resource_name", "change_type", "old_value", "new_value", "category", "flags")} | {"_events": [eid]},
            "scope": {"affected_campaigns": affected, "method": ev["scope_method"], "confidence": ev["scope_confidence"]},
            "windows": {"before": pre.as_dict(), "after": post.as_dict(), "change_day_excluded": d0.isoformat()},
            "affected": {"_label": "Affected campaigns", "before": aff_pre, "after": aff_post, "shift": shift(aff_pre, aff_post)} if affected else "no campaign could be mapped",
        }
        if control:
            c_pre, c_post = window_stats(control, pre), window_stats(control, post)
            s_aff, s_ctl = shift(aff_pre, aff_post), shift(c_pre, c_post)
            did = {"_formula": "affected shift - control shift (percentage points)"}
            for k in s_aff:
                if not k.startswith("_") and k in s_ctl:
                    did[k] = s_aff[k] - s_ctl[k]
            payload["control"] = {"_label": "Control (untouched campaigns of the same type)", "campaigns": control, "before": c_pre, "after": c_post, "shift": s_ctl,
                                  "excluded_from_control": excluded or "none"}
            payload["affected_minus_control"] = did
        else:
            payload["control"] = ("No campaign of the same type was free of its own changes in this window, so there is no clean control group."
                                  + (f" Excluded because they changed too: {excluded}" if excluded else ""))
        lo, hi = d0 - timedelta(days=w), d0 + timedelta(days=w)
        overlaps = [{"change_event_id": e["change_event_id"], "local_date": e["local_date"], "category": e["category"], "change_type": e["change_type"],
                     "resource_name": e["resource_name"], "same_day": e["local_date"] == ev["local_date"],
                     "shares_campaigns": bool(set(e["affected_campaigns"]) & set(affected)), "_events": [e["change_event_id"]]}
                    for e in self._events if e["change_event_id"] != eid and lo.isoformat() <= e["local_date"] <= hi.isoformat()]
        payload["overlapping_events"] = overlaps
        sm = self.data.rows("ga4_source_medium")

        def ga4(p: Period) -> dict:
            rs = A.filter_ga4(sm, p, {"channel": "google_ads_paid"})
            m = A.ga4_metrics(rs)
            return {"_rows": A.row_ids(rs), "_period": p.label(), "sessions_per_day": m["sessions"] / p.days,
                    "key_events_per_day": m["key_event_conversions"] / p.days, "key_event_rate_pct": m["key_event_rate_pct"],
                    "_formula": {"sessions_per_day": "sum(sessions) / days", "key_events_per_day": "sum(key_event_conversions) / days"}}
        g_pre, g_post = ga4(pre), ga4(post)
        payload["ga4_google_cpc"] = {"_label": "GA4 google / cpc (all Google Ads traffic)", "before": g_pre, "after": g_post, "shift": shift(g_pre, g_post)}
        if ev["category"] == "landing_page":
            payload["landing_page_check"] = self._landing_page_check(ev, pre, post)
        notes = []
        if any(o["same_day"] for o in overlaps):
            notes.append("Another change happened on the same local day: effects in this window cannot be attributed to one change from timing alone.")
        if ev["category"] == "tracking":
            notes.append("This is a measurement change: Ads conversion counts before and after are not like-for-like. Compare with GA4.")
        return self._emit("analyze_change_event", args, payload, f"Event study for {eid} ({ev['local_date']}, {ev['category']})", notes)

    def _landing_page_check(self, ev: dict, pre: Period, post: Period) -> dict:
        import re as _re
        paths = []
        for v in (ev.get("old_value"), ev.get("new_value")):
            m = _re.search(r"https?://[^/]+(/[^\s?#]*)", str(v or ""))
            if m:
                paths.append(m.group(1) or "/")
        lp = self.data.rows("ga4_landing_page")
        out = {}
        for path in paths:
            for label, p in (("before", pre), ("after", post)):
                rs = A.filter_ga4(lp, p, {"channel": "google_ads_paid", "landing_page": path})
                m = A.ga4_metrics(rs)
                out.setdefault(path, {"_label": f"Landing page {path} (google / cpc)", "filter": "GA4 channel = google_ads_paid (google / cpc sessions only)"})[label] = {
                    "_rows": A.row_ids(rs), "_period": p.label(), "sessions": m["sessions"],
                    "key_event_conversions": m["key_event_conversions"], **({"key_event_rate_pct": m["key_event_rate_pct"]} if m["key_event_rate_pct"] is not None else {})}
        return out or {"note": "Could not read URL paths from the change values"}

    def t_cross_check_ads_vs_ga4(self, args: dict) -> ToolResult:
        cur, base = self._period(args["current"]), self._period(args["baseline"])
        ads = self.data.rows("ads_campaign_daily")
        sm = self.data.rows("ga4_source_medium")
        f = {"campaign_type": args["ads_campaign_type"]} if args.get("ads_campaign_type") else None

        def ads_block(p: Period, ff: dict | None) -> dict:
            rs = A.filter_ads(ads, p, ff)
            m = A.ads_metrics(rs)
            return {"_rows": A.row_ids(rs), "_period": p.label(), "cost": m["cost"], "clicks": m["clicks"], "conversions": m["conversions"], "cost_per_conversion": m["cost_per_conversion"]}

        def ga4_block(p: Period, ch: str) -> dict:
            rs = A.filter_ga4(sm, p, {"channel": ch})
            m = A.ga4_metrics(rs)
            return {"_rows": A.row_ids(rs), "_period": p.label(), "sessions": m["sessions"], "key_event_conversions": m["key_event_conversions"],
                    "purchase_revenue": m["purchase_revenue"], **({"key_event_rate_pct": m["key_event_rate_pct"]} if m["key_event_rate_pct"] is not None else {})}

        def pct(a: float | None, b: float | None) -> float | None:
            return 100.0 * (b - a) / a if a else None

        a_b, a_c = ads_block(base, f), ads_block(cur, f)
        ads_all_b, ads_all_c = ads_block(base, None), ads_block(cur, None)
        g_b, g_c = ga4_block(base, "google_ads_paid"), ga4_block(cur, "google_ads_paid")
        ads_pct = pct(a_b["conversions"], a_c["conversions"])
        all_pct = pct(ads_all_b["conversions"], ads_all_c["conversions"])
        ga4_pct = pct(g_b["key_event_conversions"], g_c["key_event_conversions"])
        lo, hi = min(base.start, cur.start).isoformat(), max(base.end, cur.end).isoformat()
        tracking = [{"change_event_id": e["change_event_id"], "local_date": e["local_date"], "change_type": e["change_type"], "resource_name": e["resource_name"],
                     "old_value": e["old_value"], "new_value": e["new_value"], "_events": [e["change_event_id"]]}
                    for e in self._events if e["category"] == "tracking" and lo <= e["local_date"] <= hi]
        cmp_ = {"_label": "Ads vs GA4 change", "_formula": {"ads_conversions_change_pct": "100 * (current - baseline) / baseline of Ads conversions",
                                                             "ga4_google_cpc_key_events_change_pct": "100 * (current - baseline) / baseline of GA4 google/cpc key events",
                                                             "divergence_pp": "Ads change_pct - GA4 change_pct"}}
        if ads_pct is not None:
            cmp_["ads_conversions_change_pct"] = ads_pct
        if all_pct is not None and f:
            cmp_["ads_all_campaigns_conversions_change_pct"] = all_pct
        if ga4_pct is not None:
            cmp_["ga4_google_cpc_key_events_change_pct"] = ga4_pct
        if ads_pct is not None and ga4_pct is not None:
            cmp_["divergence_pp"] = ads_pct - ga4_pct
        payload = {
            "current_period": cur.as_dict(), "baseline_period": base.as_dict(),
            "filters_applied": {"ads": f or "all campaigns", "ga4_paid_google": "channel = google_ads_paid (source google, medium cpc)"},
            "ads": {"_label": "Google Ads" + (f" ({args['ads_campaign_type']})" if f else ""), "baseline": a_b, "current": a_c},
            **({"ads_all_campaigns": {"_label": "Google Ads (all campaigns)", "baseline": ads_all_b, "current": ads_all_c}} if f else {}),
            "ga4_google_cpc": {"_label": "GA4 google / cpc", "baseline": g_b, "current": g_c},
            "comparison": cmp_,
            "ga4_other_paid": {"_label": "GA4 other paid (not Google Ads)", "baseline": ga4_block(base, "other_paid"), "current": ga4_block(cur, "other_paid")},
            "ga4_organic_and_owned": {"_label": "GA4 organic and owned", "baseline": ga4_block(base, "organic_and_owned"), "current": ga4_block(cur, "organic_and_owned")},
            "tracking_changes_in_window": tracking,
        }
        notes = ["Ads and GA4 count conversions differently (attribution, counting, key-event definitions); compare directions and relative changes, not levels.",
                 "GA4 google / cpc includes all Google Ads campaign types (Search, Shopping, Display)."]
        if tracking:
            notes.append("A conversion-tracking change falls inside this window: Ads conversion changes may be partly or wholly a measurement effect.")
        return self._emit("cross_check_ads_vs_ga4", args, payload, f"Cross-checked Ads vs GA4 ({base.label()} -> {cur.label()})", notes)

    def t_check_data_quality(self, args: dict) -> ToolResult:
        issues = A.data_quality(self.data.rows("ads_campaign_daily"), self.data.rows("ads_keyword_daily"), self.data.rows("ga4_source_medium"),
                                self.data.rows("ga4_landing_page"), self._events, self.data_start.isoformat(), self.data_end.isoformat())
        return self._emit("check_data_quality", args, {"checks": issues}, f"Ran {len(issues)} data-quality checks")

    def t_run_python(self, args: dict) -> ToolResult:
        code = str(args.get("code") or "")
        out = run_python(code, self.data, other_clients=self.repo.list_clients(), data_root=self.repo.root, timeout_s=self.sandbox_timeout_s)
        if not out.get("ok") and "PermissionError: sandbox:" in str(out.get("error")):
            self.audit.record({"session_id": self.session_id, "client_id": self.scope.client_id, "tool": "run_python",
                               "decision": "refused", "reason": str(out.get("error"))})
            return ToolResult(name="run_python", text=json.dumps({"error": "PERMISSION_DENIED", "message": out.get("error")}),
                              summary=f"Refused inside sandbox: {str(out.get('error'))[:160]}", refused=True, error=out.get("error"))
        if not out.get("ok"):
            return ToolResult(name="run_python", text=json.dumps({"error": "CODE_FAILED", "message": out.get("error"), "stdout": out.get("stdout", "")[-1500:]}),
                              summary=f"Sandbox error: {str(out.get('error'))[:120]}", error=out.get("error"))
        result = out.get("result")
        if not isinstance(result, dict):
            return ToolResult(name="run_python", text=json.dumps({"error": "NO_RESULT", "message": "Set a dict named `result` with the numbers you need.", "stdout": out.get("stdout", "")[-1500:]}),
                              summary="Sandbox ran but set no `result` dict", error="no result")
        payload = {"_code": code, "_label": args.get("purpose", "run_python"), "_formula": "computed by sandboxed code (see code)", "result": result,
                   "stdout": out.get("stdout", "")[-1500:]}
        return self._emit("run_python", args, payload, f"Ran sandboxed code: {args.get('purpose', '')[:80]}")

    def t_web_search(self, args: dict) -> ToolResult:
        if not self.web_search_fn:
            return ToolResult(name="web_search", text=json.dumps({"error": "WEB_SEARCH_DISABLED"}), summary="Web search is disabled", error="disabled")
        res = self.web_search_fn(str(args.get("query", "")))
        rid = self._new_result_id()
        self.results[rid] = {"tool": "web_search", "params": {"query": args.get("query")}, "payload": res, "figure_ids": []}
        body = {"result_id": rid, "kind": "PUBLIC_CONTEXT_NOT_CLIENT_DATA", **res}
        return ToolResult(name="web_search", text=json.dumps(body, ensure_ascii=False), summary=f"Web search: {args.get('query')}", result_id=rid, raw=res)

    def t_save_report_draft(self, args: dict) -> ToolResult:
        from adsagent.report import write_report
        v = self.verifier()
        text = "\n\n".join(str(args.get(k) or "") for k in ("summary_markdown", "client_message_markdown"))
        text += "\n\n" + "\n".join(str(g) for g in (args.get("gaps") or []))
        rep = v.verify_answer({"answer_markdown": text, "causes": args.get("causes") or []})
        if not rep.ok:
            return ToolResult(name="save_report_draft", text=json.dumps({"error": "VERIFIER_REJECTED", "violations": [x.to_dict() for x in rep.violations]}),
                              summary=f"Report draft rejected by verifier ({len(rep.violations)} problems)", error="verifier")
        path = write_report(self, args, rep)
        return ToolResult(name="save_report_draft", text=json.dumps({"saved": str(path), "figures_cited": rep.cited_figures}), summary=f"Saved report draft to {path}", raw={"path": str(path)})

    def t_final_answer(self, args: dict) -> ToolResult:
        self.final_attempts += 1
        args = normalize_final_args(args)
        rep = self.verifier().verify_answer(args)
        if not rep.ok:
            return ToolResult(name="final_answer", text=json.dumps({"error": "VERIFIER_REJECTED", "attempt": self.final_attempts,
                                                                     "violations": [x.to_dict() for x in rep.violations],
                                                                     "how_to_fix": "Every number must come from a tool result: cite its [Fn], or compute it with run_python / attribute_contributions, then call final_answer again."}),
                              summary=f"Verifier rejected the draft ({len(rep.violations)} problems)", error="verifier", raw=rep.to_dict(), final={"rejected": True, "report": rep, "args": args})
        return ToolResult(name="final_answer", text=json.dumps({"accepted": True}), summary="Verifier passed", final={"rejected": False, "report": rep, "args": args})


_FID = __import__("re").compile(r"F\d+")


def _fid(v: Any) -> str:
    m = _FID.search(str(v or ""))
    return m.group(0) if m else str(v or "")


def normalize_final_args(args: dict) -> dict:
    """Accept '4.84 [F12]' where 'F12' was expected; models often copy the annotated value."""
    a = dict(args)
    cc = a.get("contribution_check")
    if isinstance(cc, dict):
        cc = dict(cc)
        if cc.get("total_change_figure"):
            cc["total_change_figure"] = _fid(cc["total_change_figure"])
        if cc.get("remainder_figure"):
            cc["remainder_figure"] = _fid(cc["remainder_figure"])
        cc["parts"] = [{**p, "figure": _fid(p.get("figure"))} for p in (cc.get("parts") or []) if isinstance(p, dict)]
        a["contribution_check"] = cc
    causes = []
    for c in a.get("causes") or []:
        if isinstance(c, dict):
            c = dict(c)
            c["figure_ids"] = [_fid(x) for x in (c.get("figure_ids") or [])]
            causes.append(c)
    if causes:
        a["causes"] = causes
    return a


def _strip_hidden(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip_hidden(v) for k, v in obj.items() if not k.startswith("_") or k in ("_rows", "_events", "_code")}
    if isinstance(obj, list):
        return [_strip_hidden(v) for v in obj]
    return obj
