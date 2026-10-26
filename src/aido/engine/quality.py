"""Task quality checks without a model call: too big, too vague, hard to test, near-duplicates.

Small, precisely specified tasks are the cheapest way to finished work: they
need less context, fewer correction rounds and smaller reviews. These rules
are deliberately simple and explainable; they *warn*, they do not judge the
content. Only two findings stop a run from starting until the user confirms
once: tasks without acceptance criteria and tasks that are clearly too large.

Contradictions between tasks are not detected automatically (that would need
a model); exact and near-duplicate titles are.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

MAX_CRITERIA = 8
MAX_DESCRIPTION = 4000
MAX_FILES = 12
MIN_TEXT = 40
NEAR_DUPLICATE = 0.75

_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)]|\[[ xX]\])\s+\S", re.MULTILINE)
_WORD = re.compile(r"[a-zäöüß0-9]+", re.IGNORECASE)
_VAGUE = re.compile(
    r"\b(funktioniert|gut|besser|schnell(er)?|schön(er)?|optimal|benutzerfreundlich|"
    r"sinnvoll|ordentlich|sauber|robust|intuitiv|etc|usw|irgendwie|works|nice|better|"
    r"fast|properly|user[- ]friendly)\b",
    re.IGNORECASE,
)
# Something an automated test or a reviewer can check: numbers, code, quotes, paths, or
# observable verbs.
_CONCRETE = re.compile(
    r"\d|`|\"|„|'|/|\.py\b|\.js\b|\b(gibt|liefert|zeigt|meldet|enthält|speichert|lehnt|"
    r"erzeugt|antwortet|wirft|returns?|raises?|shows?|contains?|rejects?|test)\w*",
    re.IGNORECASE,
)
_STOP = frozenset(
    [
        "der",
        "die",
        "das",
        "und",
        "oder",
        "für",
        "mit",
        "von",
        "im",
        "in",
        "zu",
        "den",
        "dem",
        "ein",
        "eine",
        "einen",
        "auf",
        "als",
        "bei",
        "aus",
        "an",
        "the",
        "a",
        "an",
        "and",
        "or",
        "for",
        "with",
        "of",
        "to",
        "in",
        "on",
    ]
)


@dataclass(frozen=True)
class QualityIssue:
    code: str  # too_large | no_acceptance | too_short | untestable | near_duplicate
    level: str  # "warning" or "stop" (a run start needs one confirmation)
    message: str


_MARKER = re.compile(r"^\s*(?:[-*•]|\d+[.)]|\[[ xX]\])\s+")


def _vague_criteria(acceptance: str) -> list[str]:
    """Criteria (one per line, list markers removed) that are vague and name nothing concrete."""
    found = []
    for line in acceptance.splitlines():
        text = _MARKER.sub("", line).strip()
        if text and _VAGUE.search(text) and not _CONCRETE.search(text):
            found.append(text[:60])
    return found


def criteria_count(acceptance: str) -> int:
    bullets = len(_BULLET.findall(acceptance))
    if bullets:
        return bullets
    return len([line for line in acceptance.splitlines() if line.strip()])


def _tokens(title: str) -> set[str]:
    return {w.lower() for w in _WORD.findall(title) if w.lower() not in _STOP}


def similarity(a: str, b: str) -> float:
    left, right = _tokens(a), _tokens(b)
    if len(left) < 2 or len(right) < 2:
        return 0.0
    return len(left & right) / len(left | right)


def check_task(
    title: str,
    description: str,
    acceptance: str,
    *,
    size: str | None = None,
    relevant_files: int = 0,
) -> list[QualityIssue]:
    issues: list[QualityIssue] = []
    criteria = criteria_count(acceptance)
    reasons = []
    if criteria > MAX_CRITERIA:
        reasons.append(f"{criteria} Akzeptanzkriterien")
    if len(description) > MAX_DESCRIPTION:
        reasons.append(f"{len(description)} Zeichen Beschreibung")
    if relevant_files > MAX_FILES:
        reasons.append(f"{relevant_files} betroffene Dateien")
    if size == "L":
        reasons.append("vom Planer als groß (L) eingestuft")
    if reasons:
        issues.append(
            QualityIssue(
                "too_large",
                "stop" if len(reasons) > 1 or criteria > MAX_CRITERIA * 2 else "warning",
                "Wahrscheinlich zu groß (" + ", ".join(reasons) + ") – besser in kleinere "
                "Aufgaben teilen: weniger Kontext, kleinere Reviews, seltener Korrekturen.",
            )
        )
    if not acceptance.strip():
        issues.append(
            QualityIssue(
                "no_acceptance",
                "stop",
                "Keine Akzeptanzkriterien – ohne prüfbare Kriterien sind Korrekturrunden "
                "wahrscheinlich.",
            )
        )
    elif vague := _vague_criteria(acceptance):
        issues.append(
            QualityIssue(
                "untestable",
                "warning",
                f"Vage Akzeptanzkriterien ({'; '.join(vague[:2])}) – besser beobachtbares "
                "Verhalten, Ein-/Ausgaben oder einen Test nennen.",
            )
        )
    if len(f"{title} {description} {acceptance}".strip()) < MIN_TEXT:
        issues.append(
            QualityIssue(
                "too_short",
                "warning",
                "Sehr knapp beschrieben – der Worker muss raten; ein, zwei Sätze zu Ziel und "
                "Rahmen sparen Rückfragen.",
            )
        )
    return issues


def near_duplicates(
    titles: Sequence[tuple[str, str]],
    existing: Iterable[tuple[str, str]] = (),
    *,
    include_identical: bool = False,
) -> dict[str, list[str]]:
    """Map label -> similar labels (titles that share most words).

    Identical titles are left out by default because the import skips them itself; tasks
    created on the board have no such step, so the run check includes them.
    """
    pool = list(existing)
    result: dict[str, list[str]] = {}
    for index, (label, title) in enumerate(titles):
        others = [*titles[:index], *titles[index + 1 :], *pool]
        similar = [
            other_label
            for other_label, other in others
            if (include_identical or other.strip().lower() != title.strip().lower())
            and (
                other.strip().lower() == title.strip().lower()
                or similarity(title, other) >= NEAR_DUPLICATE
            )
        ]
        if similar:
            result[label] = similar
    return result


def duplicate_issue(similar: Sequence[str]) -> QualityIssue:
    return QualityIssue(
        "near_duplicate",
        "warning",
        "Sehr ähnlich zu " + ", ".join(similar[:3]) + " – Dublette oder Widerspruch? Bitte prüfen.",
    )
