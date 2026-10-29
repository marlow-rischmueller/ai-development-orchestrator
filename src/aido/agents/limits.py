"""Best-effort classification of agent CLI failures.

Reset times are only reported when the message states them explicitly (epoch
seconds, "try again in ...", or "resets <time> (<zone>)"); otherwise the
caller falls back to a conservative backoff. Nothing here is guessed from
quota percentages - AIDO does not know them.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from aido.models import ErrorCategory

# A reported reset further away than this is not trusted (a parse error, a wrong clock).
MAX_PLAUSIBLE_RESET = timedelta(days=8)
_WEEKLY = re.compile(r"weekly (usage )?limit|limit .{0,20}week|7-day limit", re.IGNORECASE)
_LIMIT = re.compile(
    r"usage limit|rate[ _-]?limit|hit your (\w+ )?limit|limit reached|too many requests|"
    r"\b429\b|quota exceeded|usage_limit_reached|out of (credits|usage)|weekly limit|"
    r"\d+-hour limit",
    re.IGNORECASE,
)
_AUTH = re.compile(
    r"\b401\b|unauthori[sz]ed|invalid api key|please run /login|not logged in|log ?in again|"
    r"oauth token (has )?expired|authentication (failed|required|error)|token (is )?expired|"
    r"please log in",
    re.IGNORECASE,
)
_NETWORK = re.compile(
    r"ENOTFOUND|ECONNRESET|ECONNREFUSED|ETIMEDOUT|EAI_AGAIN|network error|"
    r"stream disconnected|connection (reset|refused|error)|\b50[234]\b|overloaded|"
    r"service unavailable|model is at capacity|at capacity|temporarily unavailable",
    re.IGNORECASE,
)
_EPOCH = re.compile(r"limit reached\|(\d{10})")
_TRY_IN = re.compile(
    r"try again in\s+(?:(\d+)\s*d(?:ays?)?\s*)?(?:(\d+)\s*h(?:ours?)?\s*)?"
    r"(?:(\d+)\s*m(?:in(?:ute)?s?)?\s*)?(?:(\d+)\s*s(?:ec(?:ond)?s?)?)?",
    re.IGNORECASE,
)
_RESETS_AT = re.compile(
    r"(?:resets?|try again)(?: at)?\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?"
    r"(?:\s*\(([A-Za-z_]+/[A-Za-z_]+)\))?",
    re.IGNORECASE,
)


def classify_failure(text: str) -> ErrorCategory:
    if _WEEKLY.search(text) and _LIMIT.search(text):
        return ErrorCategory.WEEKLY_LIMIT
    if _LIMIT.search(text):
        return ErrorCategory.RATE_LIMIT
    if _AUTH.search(text):
        return ErrorCategory.AUTH_EXPIRED
    if _NETWORK.search(text):
        return ErrorCategory.NETWORK_ERROR
    return ErrorCategory.UNKNOWN


def parse_reset_time(
    text: str, now: datetime | None = None, default_tz: str = "Europe/Berlin"
) -> datetime | None:
    """Return the stated reset time in UTC, or None if the message does not state one."""
    now = now or datetime.now(UTC)
    if match := _EPOCH.search(text):
        return datetime.fromtimestamp(int(match.group(1)), UTC)
    match = _TRY_IN.search(text)
    if match and any(match.groups()):
        days, hours, minutes, seconds = (int(g) if g else 0 for g in match.groups())
        delta = timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)
        if delta > timedelta(0):
            return now + delta
    if match := _RESETS_AT.search(text):
        hour = int(match.group(1))
        minute = int(match.group(2) or 0)
        meridiem = (match.group(3) or "").lower()
        if meridiem == "pm" and hour < 12:
            hour += 12
        if meridiem == "am" and hour == 12:
            hour = 0
        if hour > 23 or minute > 59:
            return None
        try:
            zone = ZoneInfo(match.group(4) or default_tz)
        except Exception:
            return None
        local_now = now.astimezone(zone)
        candidate = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= local_now:
            candidate += timedelta(days=1)
        return candidate.astimezone(UTC)
    return None


def backoff_delay(category: ErrorCategory, attempt: int) -> timedelta:
    """Conservative waiting time when no reset time is known."""
    if category is ErrorCategory.WEEKLY_LIMIT:
        return timedelta(hours=6)
    if category is ErrorCategory.RATE_LIMIT:
        # 30 min, 1 h, 2 h, then every 2 h: at most a few probes per 5-hour window.
        return timedelta(minutes=min(30 * 2**attempt, 120))
    return timedelta(seconds=min(60 * 2**attempt, 900))
