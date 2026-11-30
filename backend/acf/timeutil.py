"""Pacific/Auckland schedule maths (see docs/SCHEDULER.md).

Rules (deterministic):
- A delivery time "HH:MM" is interpreted on each Auckland calendar date.
- Nonexistent local time (DST spring-forward gap, last Sunday of September 02:00-02:59):
  the instant is shifted forward by the gap (02:30 -> 03:30 NZDT).
- Repeated local time (DST end, first Sunday of April 02:00-02:59): the FIRST occurrence (NZDT) is used.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

AKL = ZoneInfo("Pacific/Auckland")
_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def parse_hhmm(value: str) -> tuple[int, int]:
    m = _HHMM.match(value or "")
    if not m:
        raise ValueError("time must be HH:MM in 24-hour format")
    return int(m.group(1)), int(m.group(2))


def local_date(now_utc: datetime) -> date:
    return now_utc.astimezone(AKL).date()


def delivery_instant(report_date: date, hhmm: str) -> datetime:
    """UTC instant of the delivery for an Auckland date (DST rules in module docstring)."""
    h, m = parse_hhmm(hhmm)
    local = datetime(report_date.year, report_date.month, report_date.day, h, m, tzinfo=AKL, fold=0)
    # fold=0 picks the first occurrence for repeated times; for nonexistent times zoneinfo applies the
    # pre-transition offset, which equals "shift forward by the gap" once converted to UTC.
    return local.astimezone(UTC)


def is_nonexistent(report_date: date, hhmm: str) -> bool:
    h, m = parse_hhmm(hhmm)
    local = datetime(report_date.year, report_date.month, report_date.day, h, m, tzinfo=AKL)
    back = local.astimezone(UTC).astimezone(AKL)
    return (back.hour, back.minute) != (h, m)


def is_ambiguous(report_date: date, hhmm: str) -> bool:
    h, m = parse_hhmm(hhmm)
    a = datetime(report_date.year, report_date.month, report_date.day, h, m, tzinfo=AKL, fold=0)
    b = a.replace(fold=1)
    return a.utcoffset() != b.utcoffset() and not is_nonexistent(report_date, hhmm)


def next_delivery(now_utc: datetime, hhmm: str, *, today_done: bool) -> datetime:
    """Next delivery instant strictly in the future, skipping today if today's report is done."""
    d = local_date(now_utc)
    for _ in range(3):
        inst = delivery_instant(d, hhmm)
        if inst > now_utc and not (today_done and d == local_date(now_utc)):
            return inst
        d = d + timedelta(days=1)
    raise RuntimeError("unreachable")


def lead_minutes(observed_durations_s: list[float], min_lead: int, max_lead: int) -> int:
    """Preparation lead before delivery: 1.5 x the slowest of the last runs + 5 min, clamped."""
    if not observed_durations_s:
        return max(min_lead, min(45, max_lead))
    worst = max(observed_durations_s[-7:])
    lead = int(worst * 1.5 / 60) + 5
    return max(min_lead, min(max_lead, lead))


def fmt_local(dt_utc: datetime | None) -> str | None:
    if dt_utc is None:
        return None
    return dt_utc.astimezone(AKL).strftime("%Y-%m-%d %H:%M %Z")
