"""Deterministic verifier. Runs before any answer or report reaches a person.

Checks:
1. Every figure reference [Fn] exists in this session's registry.
2. Every number in the text matches a registered figure at the precision written (cited figure first,
   otherwise any figure with a compatible unit). Unmatched numbers are violations.
3. Cause labels are one of supported / ruled_out / cannot_be_determined and each cites evidence.
4. Cited change-event IDs exist in this client's change history.
5. If a contribution breakdown is given, parts + remainder equal the total change (from registry values).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from adsagent.figures import Figure, FigureRegistry

LABELS = {"supported", "ruled_out", "cannot_be_determined"}
FIG_REF = re.compile(r"\[(F\d+)\]")
FIG_REF_ANY = re.compile(r"\[F\d+(?:\s*,\s*F\d+)*\]")

MONTHS = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
WEEKDAYS = r"(?:mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)(?:day)?"
STRIP_PATTERNS = [
    re.compile(r"```.*?```", re.S),                                  # code blocks
    re.compile(r"https?://\S+"),                                     # URLs
    re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?Z?)?\b"),  # ISO dates / timestamps
    re.compile(r"\b\d{1,2}:\d{2}(?:\s?(?:am|pm|utc|et|est|edt|ist))?\b", re.I),  # times
    re.compile(rf"\b{MONTHS}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:\s*[-–]\s*\d{{1,2}}(?:st|nd|rd|th)?)?(?:,?\s+\d{{4}})?\b", re.I),
    re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?(?:\s*[-–]\s*\d{{1,2}}(?:st|nd|rd|th)?)?\s+(?:of\s+)?{MONTHS}\b\.?(?:\s+\d{{4}})?", re.I),
    re.compile(rf"\b{WEEKDAYS}\s+\d{{1,2}}(?:st|nd|rd|th)?\b", re.I),
    re.compile(r"\b(?:19|20)\d{2}\b"),                               # years
    re.compile(r"\b[A-Za-z][\w]*-[\w-]*\d[\w-]*\b"),                 # ids like acme-chg-0010, gpt-5
    re.compile(r"#\d+"),                                             # '#3'
    re.compile(r"\b[A-Za-z]+\d+[A-Za-z\d]*\b"),                      # tokens like F12, R3, Q4, H2
    re.compile(r"\bweek\s+\d{1,2}\b", re.I),
]
NUM = re.compile(r"(?P<sign>[-+−])?(?P<cur>\$|USD\s?|US\$)?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?P<unit>\s?%|\s?pp\b|\s?percentage points|x\b)?", re.I)


@dataclass
class Violation:
    kind: str
    detail: str
    snippet: str = ""

    def to_dict(self) -> dict:
        return {"kind": self.kind, "detail": self.detail, "snippet": self.snippet}


@dataclass
class VerifyReport:
    ok: bool
    numbers_checked: int = 0
    numbers_matched_by_citation: int = 0
    numbers_matched_uncited: int = 0
    violations: list[Violation] = field(default_factory=list)
    auto_links: dict[str, str] = field(default_factory=dict)
    cited_figures: list[str] = field(default_factory=list)
    sum_check: dict | None = None

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "numbers_checked": self.numbers_checked,
            "numbers_matched_by_citation": self.numbers_matched_by_citation,
            "numbers_matched_uncited": self.numbers_matched_uncited,
            "violations": [v.to_dict() for v in self.violations],
            "cited_figures": self.cited_figures,
            "sum_check": self.sum_check,
        }


def _num_value(m: re.Match) -> tuple[float, int]:
    raw = m.group("num").replace(",", "")
    decimals = len(raw.split(".")[1]) if "." in raw else 0
    return float(raw), decimals


def _close(fig: Figure, value: float, decimals: int) -> bool:
    tol = 0.5 * 10 ** (-decimals) + 1e-9
    return abs(abs(fig.value) - value) <= tol


def _unit_ok(fig: Figure, unit: str, cur: str) -> bool:
    unit = (unit or "").strip().lower()
    if unit in ("%",):
        return fig.unit in ("%", "pp")
    if unit in ("pp", "percentage points"):
        return fig.unit in ("pp", "%")
    if cur:
        return fig.unit not in ("%", "pp")
    return True


def _mask(text: str, patterns: list[re.Pattern]) -> str:
    for p in patterns:
        text = p.sub(lambda m: " " * len(m.group(0)), text)
    return text


def _sentence_around(text: str, start: int, end: int) -> str:
    s = max(text.rfind(".", 0, start), text.rfind("\n", 0, start)) + 1
    e_candidates = [i for i in (text.find(". ", end), text.find("\n", end)) if i != -1]
    e = min(e_candidates) if e_candidates else len(text)
    return text[s:e].strip()[:240]


class Verifier:
    def __init__(self, registry: FigureRegistry, change_event_ids: set[str], protected_names: list[str]):
        self.registry = registry
        self.change_event_ids = change_event_ids
        # Names that contain digits (campaign names, ad names, landing pages) are masked before scanning.
        self.name_patterns = [re.compile(re.escape(n), re.I) for n in sorted({n for n in protected_names if n and re.search(r"\d", n)}, key=len, reverse=True)]

    def check_text(self, text: str, report: VerifyReport) -> None:
        masked = _mask(text, self.name_patterns + STRIP_PATTERNS[:1])
        # Remember figure references before masking them away.
        refs: list[tuple[int, int, list[str]]] = []
        for m in FIG_REF_ANY.finditer(masked):
            ids = FIG_REF.findall(m.group(0))
            if refs and not masked[refs[-1][1]:m.start()].strip():
                # Adjacent references ("5.66 to 5.78 [F1][F2]") form one citation group.
                refs[-1] = (refs[-1][0], m.end(), refs[-1][2] + ids)
            else:
                refs.append((m.start(), m.end(), ids))
        for _, _, ids in refs:
            for fid in ids:
                if fid not in report.cited_figures:
                    report.cited_figures.append(fid)
                if not self.registry.get(fid):
                    report.violations.append(Violation("unknown_figure", f"[{fid}] is not a figure produced by any tool in this session."))
        masked = FIG_REF_ANY.sub(lambda m: " " * len(m.group(0)), masked)
        masked = _mask(masked, STRIP_PATTERNS[1:])
        for m in NUM.finditer(masked):
            value, decimals = _num_value(m)
            unit, cur = (m.group("unit") or ""), (m.group("cur") or "")
            is_plain_small_int = decimals == 0 and not unit.strip() and not cur and value <= 12
            if is_plain_small_int:
                continue  # counts and ordinals ("two campaigns", "3 of 4") are not figures
            report.numbers_checked += 1
            # Citation that follows this number before the next number or sentence end.
            cited = None
            for (rs, _re_, ids) in refs:
                if rs < m.end():
                    continue
                between = masked[m.end():rs]
                if rs - m.end() <= 40 and not NUM.search(between) and not re.search(r"[.;!?]\s", between):
                    cited = ids
                break
            snippet = _sentence_around(text, m.start(), m.end())
            if cited:
                figs = [self.registry.get(f) for f in cited if self.registry.get(f)]
                if any(_close(f, value, decimals) and _unit_ok(f, unit, cur) for f in figs):
                    report.numbers_matched_by_citation += 1
                    continue
                report.violations.append(Violation(
                    "citation_mismatch",
                    f"'{m.group(0).strip()}' is cited as {', '.join(cited)} but the figure value is "
                    + ", ".join(f"{f.display} {f.unit}".strip() for f in figs),
                    snippet,
                ))
                continue
            matches = [f for f in self.registry.all() if _close(f, value, decimals) and _unit_ok(f, unit, cur)]
            if matches:
                report.numbers_matched_uncited += 1
                report.auto_links[m.group(0).strip()] = matches[-1].id
                continue
            report.violations.append(Violation(
                "unverified_number",
                f"'{m.group(0).strip()}' does not match any figure produced by a tool or sandbox run. "
                "Cite a figure, or compute it with a tool (run_python or decompose_change / attribute_contributions).",
                snippet,
            ))

    def verify_answer(self, args: dict) -> VerifyReport:
        report = VerifyReport(ok=True)
        text = str(args.get("answer_markdown") or "")
        if not text.strip():
            report.violations.append(Violation("empty", "answer_markdown is empty"))
        self.check_text(text, report)
        for i, cause in enumerate(args.get("causes") or []):
            label = str(cause.get("label", "")).strip().lower().replace(" ", "_")
            if label not in LABELS:
                report.violations.append(Violation("bad_label", f"cause {i + 1} has label '{cause.get('label')}'; use supported, ruled_out or cannot_be_determined"))
            ev_text = str(cause.get("evidence") or "")
            figs = list(cause.get("figure_ids") or [])
            events = list(cause.get("change_event_ids") or [])
            if not figs and not events and not FIG_REF.search(ev_text):
                report.violations.append(Violation("no_evidence", f"cause {i + 1} ('{cause.get('cause')}') cites no figure or change event"))
            for fid in figs:
                if not self.registry.get(fid):
                    report.violations.append(Violation("unknown_figure", f"cause {i + 1} cites unknown figure {fid}"))
            for ev in events:
                if ev not in self.change_event_ids:
                    report.violations.append(Violation("unknown_change_event", f"cause {i + 1} cites change event '{ev}', which is not in this client's change history"))
            self.check_text(f"{cause.get('cause', '')}. {ev_text}", report)
        for g in args.get("gaps") or []:
            self.check_text(str(g), report)
        cc = args.get("contribution_check")
        if cc:
            report.sum_check = self._sum_check(cc, report)
        report.ok = not report.violations
        return report

    def _sum_check(self, cc: dict, report: VerifyReport) -> dict:
        total = self.registry.get(str(cc.get("total_change_figure", "")))
        parts = [(p.get("driver"), self.registry.get(str(p.get("figure", "")))) for p in cc.get("parts") or []]
        rem = self.registry.get(str(cc.get("remainder_figure", ""))) if cc.get("remainder_figure") else None
        if not total or any(f is None for _, f in parts) or (cc.get("remainder_figure") and rem is None):
            report.violations.append(Violation("sum_check", "contribution_check cites figures that do not exist"))
            return {"ok": False}
        s = sum(f.value for _, f in parts) + (rem.value if rem else 0.0)
        tol = 0.006 * (len(parts) + 2) + 1e-6
        ok = abs(s - total.value) <= tol
        if not ok:
            report.violations.append(Violation(
                "sum_check",
                f"contributions + remainder = {s:.4f} but total change {total.id} = {total.value:.4f}. "
                "Use attribute_contributions to get parts and an explicit remainder that add up.",
            ))
        return {"ok": ok, "total": total.value, "sum_of_parts_and_remainder": s, "parts": len(parts), "remainder": rem.value if rem else None}

    def verify_text_only(self, text: str) -> VerifyReport:
        report = VerifyReport(ok=True)
        self.check_text(text, report)
        report.ok = not report.violations
        return report


def redact_unverified(text: str, report: VerifyReport) -> str:
    """Last resort after repair attempts: replace numbers the verifier could not match."""
    for v in report.violations:
        if v.kind in ("unverified_number", "citation_mismatch"):
            token = v.detail.split("'")[1] if "'" in v.detail else ""
            if token:
                text = text.replace(token, "[unverified figure removed]")
    return text
