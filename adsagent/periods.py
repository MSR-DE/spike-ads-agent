"""Date handling. "Last week" is the last complete Monday-Sunday week in the data, not the wall clock."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Period:
    start: date
    end: date

    @classmethod
    def parse(cls, start: str, end: str) -> "Period":
        s, e = date.fromisoformat(str(start)), date.fromisoformat(str(end))
        if e < s:
            raise ValueError(f"end_date {e} is before start_date {s}")
        return cls(s, e)

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def contains(self, iso_day: str) -> bool:
        return self.start.isoformat() <= iso_day <= self.end.isoformat()

    def label(self) -> str:
        return f"{self.start.isoformat()} to {self.end.isoformat()}"

    def as_dict(self) -> dict:
        return {"start_date": self.start.isoformat(), "end_date": self.end.isoformat(), "days": str(self.days)}


def last_complete_week(data_end: date) -> Period:
    # Sunday is weekday() == 6. Walk back to the latest Sunday on or before data_end.
    end = data_end - timedelta(days=(data_end.weekday() + 1) % 7)
    return Period(end - timedelta(days=6), end)


def default_periods(data_start: date, data_end: date) -> dict[str, Period]:
    last = last_complete_week(data_end)
    prior = Period(last.start - timedelta(days=7), last.end - timedelta(days=7))
    out = {"last_week": last, "week_before": prior}
    if prior.start < data_start:
        out.pop("week_before")
    return out


def to_local(ts_utc: str, tz_name: str | None) -> datetime:
    dt = datetime.fromisoformat(ts_utc.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        return dt.astimezone(ZoneInfo(tz_name)) if tz_name else dt
    except Exception:  # unknown timezone name: keep UTC and say so upstream
        return dt


def clamp(period: Period, lo: date, hi: date) -> Period | None:
    s, e = max(period.start, lo), min(period.end, hi)
    return Period(s, e) if s <= e else None
