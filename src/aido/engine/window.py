"""Night-mode time windows: local wall-clock times, evaluated in UTC."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo


def _parse(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


def within_window(now: datetime, start: str | None, end: str | None, tz: str) -> bool:
    """True if ``now`` lies in [start, end) local time; windows may cross midnight."""
    if not start or not end:
        return True
    local = now.astimezone(ZoneInfo(tz)).time().replace(second=0, microsecond=0)
    begin, finish = _parse(start), _parse(end)
    if begin == finish:
        return True
    if begin < finish:
        return begin <= local < finish
    return local >= begin or local < finish


def next_window_start(now: datetime, start: str, tz: str) -> datetime:
    """The next UTC instant at which local time reaches ``start`` (DST-aware)."""
    zone = ZoneInfo(tz)
    local_now = now.astimezone(zone)
    begin = _parse(start)
    for days in range(0, 3):
        day = (local_now + timedelta(days=days)).date()
        candidate = datetime.combine(day, begin, tzinfo=zone)
        # Round-trip through UTC normalises times that do not exist (spring forward).
        candidate_utc = candidate.astimezone(UTC)
        if candidate_utc > now:
            return candidate_utc
    raise AssertionError("unreachable: a start time occurs within two days")
