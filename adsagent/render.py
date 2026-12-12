"""Turns a verified answer into the text the account manager sees: answer, cause labels, and sources."""
from __future__ import annotations

import json

from adsagent.figures import FigureRegistry

LABEL_TEXT = {"supported": "SUPPORTED", "ruled_out": "RULED OUT", "cannot_be_determined": "CANNOT BE DETERMINED"}


def _params(p: dict) -> str:
    return ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in p.items())


def _rows(ids: list[str], full: bool) -> str:
    if not ids:
        return ""
    if full or len(ids) <= 6:
        return ", ".join(ids)
    return ", ".join(ids[:4]) + f", ... ({len(ids)} rows; full list via GET /sessions/<id>/figures/<F>)"


def render_sources(registry: FigureRegistry, fig_ids: list[str], results: dict, full_rows: bool = False) -> str:
    out = []
    seen_code: set[str] = set()
    for fid in fig_ids:
        f = registry.get(fid)
        if not f:
            continue
        s = f.source
        unit = f" {f.unit}" if f.unit else ""
        line = f"- **{f.id}** = {f.display}{unit} · {f.label}\n  - query: `{s.get('tool')}({_params(s.get('params', {}))})` → {s.get('result_id')}"
        if s.get("formula"):
            line += f"\n  - calculation: `{s['formula']}`"
        if s.get("period"):
            line += f" over {s['period']}"
        if s.get("row_ids"):
            line += f"\n  - rows ({len(s['row_ids'])}): {_rows(s['row_ids'], full_rows)}"
        if s.get("change_event_ids"):
            line += f"\n  - change events: {', '.join(s['change_event_ids'])}"
        if s.get("code") and s.get("code_sha") not in seen_code:
            seen_code.add(s.get("code_sha"))
            line += f"\n  - code (sha {s.get('code_sha')}):\n\n```python\n{s['code'].strip()}\n```\n"
        out.append(line)
    return "\n".join(out) if out else "_No figures cited._"


def render_answer(args: dict, report, registry: FigureRegistry, results: dict, client_id: str) -> str:
    parts = [str(args.get("answer_markdown", "")).strip()]
    causes = args.get("causes") or []
    if causes:
        parts.append("\n### Cause labels")
        for c in causes:
            lab = LABEL_TEXT.get(str(c.get("label", "")).lower(), str(c.get("label")))
            evs = c.get("change_event_ids") or []
            parts.append(f"- **{lab}**: {c.get('cause')}. {c.get('evidence', '')}" + (f" (change events: {', '.join(evs)})" if evs else ""))
    cc = args.get("contribution_check")
    if cc and report.sum_check:
        sc = report.sum_check
        parts.append(f"\n_Contribution check: parts + remainder = {sc['sum_of_parts_and_remainder']:.4f}, total change = {sc['total']:.4f} → {'adds up' if sc['ok'] else 'does NOT add up'}._")
    if args.get("gaps"):
        parts.append("\n### Gaps and assumptions")
        parts += [f"- {g}" for g in args["gaps"]]
    if args.get("public_context"):
        parts.append("\n### Public context (web search, not client data)")
        for p in args["public_context"]:
            parts.append(f"- {p.get('finding')} ({p.get('url', 'no url')})")
    parts.append(f"\n### Sources (client `{client_id}`)")
    parts.append(render_sources(registry, report.cited_figures + [v for v in report.auto_links.values() if v not in report.cited_figures], results))
    parts.append(f"\n_Verifier: {report.numbers_checked} numbers checked, {report.numbers_matched_by_citation} matched to their cited figure, "
                 f"{report.numbers_matched_uncited} matched without a citation, {len(report.violations)} problems._")
    return "\n".join(parts)
