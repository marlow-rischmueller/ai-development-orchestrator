"""Suitability assessments of local models, imported from benchmark results.

The file ``<data_dir>/ollama-assessments.json`` is written only by ``aido ollama
import-assessments`` from a benchmark summary; nothing here is guessed. An assessment is
bound to the exact model version (tag + digest), role, difficulty and profile.

Uses:

* **Recommendations** in the GUI - only recommendations; the user always picks the model.
* **Binding local reviews** - the gate accepts an approval of an Ollama reviewer only if the
  project switch is on, the exact ``tag@digest`` is listed for the project, the review ran
  with an AIDO profile that is still at its built-in options, and that model version has a
  ``PASS`` assessment for the reviewer role with this profile at *every* difficulty, each
  with the objective check and both independent evaluations. ``PROVISIONAL``, missing,
  partial or outdated (other digest/profile) assessments never qualify.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from aido.models import OLLAMA_MODEL_VERSION_RE, ProjectSettings

FILE_NAME = "ollama-assessments.json"
STATUSES = frozenset(
    {
        "PASS",
        "FAIL",
        "PROVISIONAL",
        "NEEDS_HUMAN_REVIEW",
        "NOT_RUN_ADAPTIVE",
        "NOT_RUN_INFRA",
        "GPU_NOT_ELIGIBLE",
    }
)
ROLES = frozenset({"planner", "worker", "reviewer"})
DIFFICULTIES = frozenset({"easy", "medium", "hard"})
AIDO_PROFILES = frozenset({"standard", "long", "reasoning"})
EVIDENCE = ("objective", "claude", "codex")


class AssessmentError(ValueError):
    """The assessment file does not have the expected structure."""


def validate(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict) or not isinstance(data.get("assessments"), list):
        raise AssessmentError("expected {'assessments': [...]}")
    out = []
    for index, item in enumerate(data["assessments"]):
        if not isinstance(item, dict):
            raise AssessmentError(f"entry {index}: not an object")
        model = item.get("model_version")
        if not isinstance(model, str) or not OLLAMA_MODEL_VERSION_RE.fullmatch(model):
            raise AssessmentError(f"entry {index}: model_version must be <tag>@<sha256>")
        if item.get("role") not in ROLES or item.get("difficulty") not in DIFFICULTIES:
            raise AssessmentError(f"entry {index}: unknown role or difficulty")
        if item.get("status") not in STATUSES:
            raise AssessmentError(f"entry {index}: unknown status {item.get('status')!r}")
        evaluations = item.get("evaluations")
        if not isinstance(evaluations, dict) or any(
            not isinstance(evaluations.get(k), bool) for k in EVIDENCE
        ):
            raise AssessmentError(f"entry {index}: evaluations need booleans {EVIDENCE}")
        cases = item.get("cases")
        if not isinstance(cases, int) or isinstance(cases, bool) or cases < 0:
            raise AssessmentError(f"entry {index}: cases must be a non-negative integer")
        if item["status"] in ("PASS", "FAIL") and (
            cases < 1 or not all(evaluations[k] is True for k in EVIDENCE)
        ):
            raise AssessmentError(f"entry {index}: PASS/FAIL needs cases and all evaluations")
        profile = item.get("aido_profile")
        if profile is not None and profile not in AIDO_PROFILES:
            raise AssessmentError(f"entry {index}: unknown aido_profile {profile!r}")
        out.append(item)
    return out


def load(data_dir: Path) -> list[dict[str, Any]]:
    path = data_dir / FILE_NAME
    if not path.is_file():
        return []
    try:
        return validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, AssessmentError):
        return []  # an unreadable file grants nothing


def import_file(source: Path, data_dir: Path) -> int:
    """Validate ``source`` and replace the stored assessments atomically; count of entries."""
    data = json.loads(source.read_text(encoding="utf-8"))
    entries = validate(data)
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / FILE_NAME
    temp = target.with_name(f".{FILE_NAME}.{os.getpid()}.part")
    temp.write_text(json.dumps({"assessments": entries}, indent=2), encoding="utf-8")
    os.replace(temp, target)
    return len(entries)


def qualifies_for_binding_review(item: dict[str, Any]) -> bool:
    evaluations = item.get("evaluations") or {}
    return (
        item.get("role") == "reviewer"
        and item.get("status") == "PASS"
        and item.get("aido_profile") in AIDO_PROFILES
        and isinstance(item.get("cases"), int)
        and item["cases"] >= 1
        and all(evaluations.get(k) is True for k in EVIDENCE)
    )


def binding_local_reviewers(
    settings: ProjectSettings,
    assessments: list[dict[str, Any]],
    unchanged_profiles: frozenset[str] = AIDO_PROFILES,
) -> frozenset[tuple[str, str]]:
    """(``tag@digest``, profile) pairs whose review approvals count for this project.

    A pair qualifies only with PASS at every difficulty for that profile, and only while the
    profile still has its built-in options (``unchanged_profiles``).
    """
    if not settings.ollama_binding_reviews:
        return frozenset()
    passed: dict[tuple[str, str], set[str]] = {}
    for item in assessments:
        if qualifies_for_binding_review(item):
            key = (item["model_version"], item["aido_profile"])
            passed.setdefault(key, set()).add(item["difficulty"])
    return frozenset(
        (version, profile)
        for (version, profile), levels in passed.items()
        if levels == DIFFICULTIES
        and profile in unchanged_profiles
        and version in settings.ollama_binding_review_models
    )


def recommendations(assessments: list[dict[str, Any]], role: str) -> list[dict[str, Any]]:
    """Assessed model versions for ``role``, best documented first; never a ranking claim."""
    order = {"PASS": 0, "PROVISIONAL": 1, "NEEDS_HUMAN_REVIEW": 2, "FAIL": 3}
    rows = [a for a in assessments if a.get("role") == role and a.get("status") in order]
    rank = {"hard": 0, "medium": 1, "easy": 2}
    return sorted(
        rows, key=lambda a: (order[a["status"]], rank.get(a["difficulty"], 3), a["model_version"])
    )
