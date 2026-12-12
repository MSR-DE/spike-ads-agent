"""Writes a client-report draft a reviewer can approve without redoing the investigation."""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import TYPE_CHECKING

from adsagent.render import render_sources

if TYPE_CHECKING:  # pragma: no cover
    from adsagent.tools import Toolbox
    from adsagent.verifier import VerifyReport

LABEL_TEXT = {"supported": "Supported", "ruled_out": "Ruled out", "cannot_be_determined": "Cannot be determined"}


def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", s).strip("-")[:60] or "draft"


def write_report(tb: "Toolbox", args: dict, rep: "VerifyReport") -> Path:
    meta = tb.data.meta
    out_dir = tb.reports_dir / tb.scope.client_id
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = out_dir / f"{stamp}-{_safe(tb.session_id)}-{_safe(args.get('title', 'report'))}.md"
    lw = tb.periods.get("last_week")
    wb = tb.periods.get("week_before")
    lines = [
        f"# {args.get('title', 'Client report draft')}",
        "",
        "> **Status: DRAFT for human review.** Not sent to the client. Every number carries a figure ID [Fn] that maps to the source list below.",
        "",
        f"- Client: {meta.get('client_name')} (`{tb.scope.client_id}`), Google Ads {meta.get('google_ads_customer_id')}, GA4 {meta.get('ga4_property')}",
        f"- Periods: last week {lw.start}..{lw.end}" + (f", compared with {wb.start}..{wb.end}" if wb else ""),
        f"- Session: `{tb.session_id}` · generated {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}",
        f"- Verifier: {rep.numbers_checked} numbers checked, {len(rep.violations)} problems",
        "",
        "## Summary",
        "",
        str(args.get("summary_markdown", "")).strip(),
        "",
    ]
    causes = args.get("causes") or []
    if causes:
        lines += ["## Causes", "", "| Cause | Label | Evidence |", "| --- | --- | --- |"]
        for c in causes:
            label = LABEL_TEXT.get(str(c.get("label", "")).lower(), c.get("label"))
            ev = str(c.get("evidence", "")).replace("\n", " ").replace("|", "/")
            ids = ", ".join(list(c.get("change_event_ids") or []))
            lines.append(f"| {str(c.get('cause', '')).replace('|', '/')} | {label} | {ev}{(' (change events: ' + ids + ')') if ids else ''} |")
        lines.append("")
    lines += ["## Proposed message to the client", "", str(args.get("client_message_markdown", "")).strip(), ""]
    if args.get("gaps"):
        lines += ["## Gaps and assumptions", ""] + [f"- {g}" for g in args["gaps"]] + [""]
    if args.get("next_steps"):
        lines += ["## Next steps", ""] + [f"- {s}" for s in args["next_steps"]] + [""]
    lines += ["## Reviewer checklist", "",
              "- [ ] Each figure below matches the tool output it cites (the verifier already checked values; spot-check two).",
              "- [ ] Cause labels match the evidence (supported / ruled out / cannot be determined).",
              "- [ ] Nothing in the client message goes beyond what the data supports.",
              "- [ ] Public web context (if any) is not presented as client data.", ""]
    lines += ["## Sources", "", render_sources(tb.registry, rep.cited_figures, tb.results, full_rows=True)]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
