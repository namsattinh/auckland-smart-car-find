from datetime import UTC, date, datetime

import pytest

from acf import timeutil as t


def test_parse_hhmm_valid_and_invalid():
    assert t.parse_hhmm("08:00") == (8, 0)
    assert t.parse_hhmm("23:59") == (23, 59)
    for bad in ("8:00", "24:00", "12:60", "", "ab:cd", "08:00:00"):
        with pytest.raises(ValueError):
            t.parse_hhmm(bad)


def test_default_0800_in_summer_and_winter():
    # NZDT (UTC+13) in December, NZST (UTC+12) in July
    assert t.delivery_instant(date(2026, 12, 2), "08:00") == datetime(2026, 12, 1, 19, 0, tzinfo=UTC)
    assert t.delivery_instant(date(2026, 7, 2), "08:00") == datetime(2026, 7, 1, 20, 0, tzinfo=UTC)


def test_dst_start_nonexistent_time_shifts_forward():
    d = date(2026, 9, 27)  # last Sunday of September 2026: 02:00 -> 03:00
    assert t.is_nonexistent(d, "02:30")
    inst = t.delivery_instant(d, "02:30")
    assert inst.astimezone(t.AKL).strftime("%H:%M") == "03:30"


def test_dst_end_repeated_time_uses_first_occurrence():
    d = date(2026, 4, 5)  # first Sunday of April 2026: 03:00 -> 02:00
    assert t.is_ambiguous(d, "02:30")
    inst = t.delivery_instant(d, "02:30")
    assert inst.astimezone(t.AKL).utcoffset().total_seconds() == 13 * 3600  # NZDT = first occurrence


def test_dst_days_normal_morning_time():
    for d in (date(2026, 9, 27), date(2026, 4, 5)):
        assert t.delivery_instant(d, "08:00").astimezone(t.AKL).strftime("%H:%M") == "08:00"


def test_next_delivery_today_tomorrow_and_done():
    now = datetime(2026, 12, 1, 17, 0, tzinfo=UTC)  # 06:00 NZDT 2 Dec
    assert t.next_delivery(now, "08:00", today_done=False).astimezone(t.AKL).day == 2
    assert t.next_delivery(now, "08:00", today_done=True).astimezone(t.AKL).day == 3
    assert t.next_delivery(now, "05:00", today_done=False).astimezone(t.AKL).day == 3


def test_lead_minutes():
    assert t.lead_minutes([], 20, 120) == 45
    assert t.lead_minutes([600], 20, 120) == 20  # 10 min run -> 20 (min clamp)
    assert t.lead_minutes([3600], 20, 120) == 95
    assert t.lead_minutes([99999], 20, 120) == 120
