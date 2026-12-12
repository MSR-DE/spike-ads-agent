"""Figure registry: every number a tool or sandbox run produces gets an ID and a source record.

Tool implementations return plain dicts. Keys starting with "_" carry provenance (row IDs, change-event IDs,
labels, formulas) and are stripped before the model sees the output. `annotate` walks the dict, registers every
numeric leaf as a Figure, and replaces it with "<display> [F<n>]" so the model can only quote values that exist.
"""
from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from typing import Any

FORMULAS = {
    "cost": "sum(cost)",
    "clicks": "sum(clicks)",
    "impressions": "sum(impressions)",
    "conversions": "sum(conversions)",
    "conversions_value": "sum(conversions_value)",
    "cost_per_conversion": "sum(cost) / sum(conversions)",
    "cpc": "sum(cost) / sum(clicks)",
    "ctr_pct": "100 * sum(clicks) / sum(impressions)",
    "conversion_rate_pct": "100 * sum(conversions) / sum(clicks)",
    "roas": "sum(conversions_value) / sum(cost)",
    "search_impression_share_pct": "100 * sum(impressions) / sum(impressions / search_impression_share)",
    "search_budget_lost_is_pct": "100 * sum(eligible * search_budget_lost_impression_share) / sum(eligible), eligible = impressions / search_impression_share",
    "search_rank_lost_is_pct": "100 * sum(eligible * search_rank_lost_impression_share) / sum(eligible), eligible = impressions / search_impression_share",
    "sessions": "sum(sessions)",
    "engaged_sessions": "sum(engaged_sessions)",
    "key_event_conversions": "sum(key_event_conversions)",
    "purchase_revenue": "sum(purchase_revenue)",
    "key_event_rate_pct": "100 * sum(key_event_conversions) / sum(sessions)",
    "engagement_rate_pct": "100 * sum(engaged_sessions) / sum(sessions)",
    "revenue_per_session": "sum(purchase_revenue) / sum(sessions)",
    "change": "current - baseline",
    "change_pct": "100 * (current - baseline) / baseline",
    "change_pp": "current - baseline (percentage points)",
}

MONEY_KEYS = re.compile(r"(cost|cpc|revenue|value|spend|contribution|effect|budget|bid|cpa|per_conversion|per_session|remainder|total_change|sum_of)", re.I)


def _decimals_for(key: str, value: float) -> int:
    k = key.lower()
    if isinstance(value, int) and not isinstance(value, bool):
        return 0
    if k.endswith("_pct") or k.endswith("_pp") or k in ("change_pct", "change_pp", "share_of_change_pct"):
        return 1
    if k in ("clicks", "impressions", "sessions", "engaged_sessions", "rows", "days", "row_count"):
        return 0
    if k == "roas":
        return 2
    return 2


def _fmt(value: float, decimals: int) -> str:
    if decimals == 0:
        return f"{round(value):d}"
    return f"{value:.{decimals}f}"


@dataclass
class Figure:
    id: str
    value: float
    display: str
    decimals: int
    unit: str
    label: str
    source: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Figure":
        return cls(**d)


class FigureRegistry:
    def __init__(self, currency: str = "USD", figures: dict[str, Figure] | None = None):
        self.currency = currency
        self.figures: dict[str, Figure] = dict(figures or {})
        self._next = 1 + max((int(f[1:]) for f in self.figures), default=0)
        self.new_ids: list[str] = []

    # ---------- registration ----------
    def register(self, value: float, *, key: str, label: str, source: dict, unit: str | None = None, decimals: int | None = None) -> Figure:
        if decimals is None:
            decimals = _decimals_for(key, value)
        if unit is None:
            unit = self._unit_for(key)
        fid = f"F{self._next}"
        self._next += 1
        fig = Figure(id=fid, value=float(value), display=_fmt(value, decimals), decimals=decimals, unit=unit, label=label, source=source)
        self.figures[fid] = fig
        self.new_ids.append(fid)
        return fig

    def _unit_for(self, key: str) -> str:
        k = key.lower()
        if k.endswith("_pct") or k == "change_pct":
            return "%"
        if k.endswith("_pp") or k == "change_pp":
            return "pp"
        if k in ("roas",):
            return "x"
        if MONEY_KEYS.search(k) and "conversions" not in k and "rate" not in k:
            return self.currency
        return ""

    def annotate(self, obj: Any, base_source: dict) -> Any:
        """Register all numbers in `obj`, return a model-facing copy with numbers replaced by 'value [Fn]'."""
        return self._walk(obj, base_source, ctx={"label": [], "rows": None, "events": None, "formula": None, "period": None, "code": None, "unit": None}, key="")

    def _walk(self, obj: Any, base: dict, ctx: dict, key: str) -> Any:
        if isinstance(obj, dict):
            ctx = dict(ctx)
            if "_label" in obj:
                ctx["label"] = ctx["label"] + [str(obj["_label"])]
            for hk in ("rows", "events", "formula", "period", "code", "unit"):
                if f"_{hk}" in obj:
                    ctx[hk] = obj[f"_{hk}"]
            out = {}
            for k, v in obj.items():
                if k.startswith("_"):
                    continue
                child = dict(ctx)
                if not isinstance(v, (dict, list)):
                    child["label"] = ctx["label"] + [k]
                elif not (isinstance(v, dict) and "_label" in v):
                    child["label"] = ctx["label"] + [k]
                out[k] = self._walk(v, base, child, k)
            return out
        if isinstance(obj, list):
            return [self._walk(v, base, ctx, key) for v in obj]
        if isinstance(obj, bool) or obj is None:
            return obj
        if isinstance(obj, (int, float)):
            if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
                return None
            formula = ctx["formula"]
            if isinstance(formula, dict):
                formula = formula.get(key)
            formula = formula or FORMULAS.get(key)
            source = dict(base)
            if formula:
                source["formula"] = formula
            if ctx["rows"] is not None:
                source["row_ids"] = list(ctx["rows"])
            if ctx["events"] is not None:
                source["change_event_ids"] = list(ctx["events"])
            if ctx["period"] is not None:
                source["period"] = ctx["period"]
            if ctx["code"] is not None:
                source["code"] = ctx["code"]
            unit = ctx["unit"]
            fig = self.register(obj, key=key, label=" · ".join(ctx["label"]) or key, source=source, unit=unit,
                                decimals=1 if unit in ("%", "pp") and not isinstance(obj, int) else None)
            return f"{fig.display} [{fig.id}]"
        return obj

    # ---------- lookup ----------
    def get(self, fid: str) -> Figure | None:
        return self.figures.get(fid)

    def all(self) -> list[Figure]:
        return list(self.figures.values())

    def pop_new(self) -> list[str]:
        ids, self.new_ids = self.new_ids, []
        return ids
