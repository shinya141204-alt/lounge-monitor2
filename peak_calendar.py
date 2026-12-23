"""
peak_calendar.py - Deterministic nightlife peak & holiday-eve calendar for SNS orchestration.

Uses the 07:00 JST business-date boundary (`biz_dt = now_jst - 7h`) consistent across Aiseki Navi.
Explicit seasonal dates (2026-12-24 Christmas Eve through 2026-12-30 Year-End Bonenkai peak) are
marked clearly as manual calendar definitions and automatically revert to regular Fri/Sat/holiday-eve
operation from 2026-12-31 onward.
"""

import datetime
from typing import Tuple

JST = datetime.timezone(datetime.timedelta(hours=9))

# Manual seasonal peak business dates (Christmas Eve .. Year-End peak; Dec 31 - Jan 2 excluded)
EXPLICIT_PEAK_BIZ_DATES = frozenset({
    "2026-12-24",  # Thu: Christmas Eve
    "2026-12-25",  # Fri: Christmas
    "2026-12-26",  # Sat: Year-End Saturday
    "2026-12-27",  # Sun: Year-End Sunday
    "2026-12-28",  # Mon: Work-closing (仕事納め) Bonenkai peak
    "2026-12-29",  # Tue: Year-End Holiday peak
    "2026-12-30",  # Wed: Pre-New-Year peak
})

QUIET_NEW_YEAR_BIZ_MD = frozenset({
    (12, 31),
    (1, 1),
    (1, 2),
})


def coerce_biz_date(dt_or_date=None) -> datetime.date:
    """Convert a `datetime` (JST-naive or tz-aware), `date`, or `YYYY-MM-DD` string to business `date`."""
    if dt_or_date is None:
        now_jst = datetime.datetime.now(JST)
        return (now_jst - datetime.timedelta(hours=7)).date()
    if isinstance(dt_or_date, str):
        return datetime.date.fromisoformat(dt_or_date.strip()[:10])
    if isinstance(dt_or_date, datetime.datetime):
        if dt_or_date.tzinfo is not None:
            jst_dt = dt_or_date.astimezone(JST)
        else:
            jst_dt = dt_or_date
        return (jst_dt - datetime.timedelta(hours=7)).date()
    if isinstance(dt_or_date, datetime.date):
        return dt_or_date
    raise TypeError(f"Unsupported date input: {type(dt_or_date)!r}")


def _is_jp_holiday_eve(biz_date: datetime.date) -> bool:
    if (biz_date.month, biz_date.day) in QUIET_NEW_YEAR_BIZ_MD:
        return False
    next_day_iso = (biz_date + datetime.timedelta(days=1)).isoformat()
    try:
        import store_hours
        return next_day_iso in getattr(store_hours, "JP_HOLIDAYS", set())
    except Exception:
        return False


def night_tier(dt_or_date=None) -> str:
    """
    Classify a business date into:
      - `'special_peak'`: Explicit seasonal peak (`2026-12-24` .. `2026-12-30`)
      - `'weekend_peak'`: Regular Friday/Saturday or JP holiday eve (excluding Dec 31 - Jan 2)
      - `'regular'`: Ordinary Mon-Thu / Sun night
    """
    bdate = coerce_biz_date(dt_or_date)
    iso = bdate.isoformat()
    if iso in EXPLICIT_PEAK_BIZ_DATES:
        return "special_peak"
    if (bdate.month, bdate.day) in QUIET_NEW_YEAR_BIZ_MD:
        return "regular"
    if bdate.weekday() in (4, 5) or _is_jp_holiday_eve(bdate):
        return "weekend_peak"
    return "regular"


def is_live_search_night(dt_or_date=None) -> bool:
    """Return True if live X store-search catcher slots should run on this business date."""
    return night_tier(dt_or_date) in ("special_peak", "weekend_peak")


def resolve_x_search_slots(dt_or_date=None) -> Tuple[str, ...]:
    """Return active X store-search catcher slot labels (`('20:15','22:00','23:30')` or `('22:00','23:30')` or `()`)."""
    bdate = coerce_biz_date(dt_or_date)
    tier = night_tier(bdate)
    if tier not in ("special_peak", "weekend_peak"):
        return ()
    if bdate.weekday() == 5:
        return ("20:15", "22:00", "23:30")
    return ("22:00", "23:30")


def is_slot_enabled_for_x_search(slot_label: str, dt_or_date=None) -> bool:
    """Check whether `slot_label` (`'20:15'`, `'22:00'`, `'23:30'`) is scheduled on `dt_or_date`."""
    norm = (slot_label or "").strip()
    return norm in resolve_x_search_slots(dt_or_date)


def should_pause_x_data_law(dt_or_date=None) -> bool:
    """Pause 19:15 Data-Law post during `special_peak` nights (`12/24..12/30`) so live search posts keep full budget."""
    return night_tier(dt_or_date) == "special_peak"
