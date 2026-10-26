"""Precautionary pause before a subscription window runs out.

Sources (only values the CLIs report themselves, never estimates from tokens or
context size):

* Claude Code: the ``rate_limit_event`` of every real call (5-hour and weekly
  window, utilization and reset time). There is no way to ask Claude without a
  call, so the value is as old as the last call; it is shown with its age.
* Codex: ``codex app-server`` ``account/rateLimits/read`` (see
  ``aido.agents.codex_quota``), read freshly before every Codex call at no
  token cost.

A window takes part only if both utilization *and* reset time are known; a
window whose reset time has passed counts as reset. Without reliable numbers
AIDO does not pause early - it reacts to the CLI's real limit message instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

# A little after the reported reset, so the first call does not race the reset.
RESUME_MARGIN = timedelta(minutes=2)
WINDOW_LABELS = {"five_hour": "5-Stunden-Fenster", "seven_day": "Wochenfenster"}


@dataclass(frozen=True)
class QuotaWindow:
    name: str
    utilization: float  # 0.0 - 1.0
    resets_at: datetime


@dataclass(frozen=True)
class QuotaPause:
    harness: str
    window: str
    utilization: float
    threshold: int
    resets_at: datetime
    observed_at: str | None
    source: str

    @property
    def resume_at(self) -> datetime:
        return self.resets_at + RESUME_MARGIN

    def payload(self) -> dict[str, Any]:
        return {
            "precaution": True,
            "harness": self.harness,
            "window": self.window,
            "utilization": round(self.utilization, 4),
            "threshold": self.threshold,
            "resets_at": self.resets_at.isoformat(),
            "resume_at": self.resume_at.isoformat(),
            "observed_at": self.observed_at,
            "source": self.source,
            "observed": True,
        }


def reliable_windows(snapshot: dict[str, Any] | None, now: datetime) -> list[QuotaWindow]:
    """Windows with known utilization and a reset time still in the future."""
    if not snapshot:
        return []
    result = []
    for name, window in (snapshot.get("windows") or {}).items():
        if not isinstance(window, dict):
            continue
        utilization = window.get("utilization")
        resets = window.get("resets_at")
        if not isinstance(utilization, int | float) or not resets:
            continue
        try:
            resets_at = datetime.fromisoformat(resets)
        except (TypeError, ValueError):
            continue
        if resets_at.tzinfo is None or resets_at <= now:
            continue  # unknown zone or already reset
        result.append(QuotaWindow(name, float(utilization), resets_at))
    return result


def precaution(
    harness: str, snapshot: dict[str, Any] | None, threshold: int, now: datetime
) -> QuotaPause | None:
    """The pause to take before the next call of ``harness``, or None.

    ``threshold`` is a percentage (50-100). If several windows are over it, AIDO
    waits for the latest reset, so it does not wake up into the next block.
    """
    over = [w for w in reliable_windows(snapshot, now) if w.utilization * 100 >= threshold]
    if not over:
        return None
    latest = max(over, key=lambda w: w.resets_at)
    return QuotaPause(
        harness=harness,
        window=latest.name,
        utilization=latest.utilization,
        threshold=threshold,
        resets_at=latest.resets_at,
        observed_at=(snapshot or {}).get("observed_at"),
        source=str((snapshot or {}).get("source") or harness),
    )
