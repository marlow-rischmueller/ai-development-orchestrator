"""Plain-language descriptions of routing and review-coverage events."""

from __future__ import annotations

from typing import Any

from aido.engine.narrative import describe
from aido.models import Event


def _event(event_type: str, message: str, payload: dict[str, Any]) -> Event:
    return Event(
        id=1,
        project_id="p1",
        run_id="r1",
        task_id=None,
        type=event_type,
        message=message,
        payload=payload,
    )


def test_routing_rule_changed_by_rule_is_german_and_informative() -> None:
    rule = {
        "id": "abc123def456",
        "role": "worker",
        "harness": "claude-code",
        "task_class": "docs",
        "delta": 1,
        "origin": "learned",
        "status": "active",
    }
    event = _event(
        "routing_rule_changed",
        "routing rule for worker/claude-code/docs: offset 0 -> 1: too many corrections",
        {"rule": rule},
    )
    result = describe(event)
    assert result["title"] == "Modellwahl-Regel angepasst"
    assert result["tone"] == "info"
    assert result["phase"] == "done"


def test_routing_rule_reset_with_several_ids_is_german_and_informative() -> None:
    event = _event(
        "routing_rule_changed",
        "2 routing rule(s) reset by the user",
        {"reset": ["abc123def456", "012345abcdef"]},
    )
    result = describe(event)
    assert result["title"] == "Modellwahl-Regeln zurückgesetzt"
    assert result["tone"] == "info"
    assert result["title"] != event.message


def test_review_incomplete_with_omitted_diffs_warns_in_german() -> None:
    message = (
        "T1 blocked: change too large for a complete review: the diffs of 2 file(s) "
        "(a.py, b.py) exceed the limit of 100 KB; split the task or raise the limit in the settings"
    )
    event = _event(
        "review_incomplete",
        message,
        {
            "coverage": {
                "complete": False,
                "inline": False,
                "diff_chars": 0,
                "context_chars": 0,
                "omitted_diffs": ["a.py", "b.py"],
                "unreviewable": [],
                "files": [],
            }
        },
    )
    result = describe(event)
    assert result["title"] == "Review unvollständig – Aufgabe angehalten"
    assert result["tone"] == "warning"
    assert result["title"] != message


def test_review_incomplete_with_unreviewable_changes_warns_in_german() -> None:
    event = _event(
        "review_incomplete",
        "T2 blocked: change too large for a complete review: ...",
        {
            "coverage": {
                "complete": False,
                "inline": True,
                "diff_chars": 120,
                "context_chars": 0,
                "omitted_diffs": [],
                "unreviewable": ["blob.bin"],
                "files": [],
            }
        },
    )
    result = describe(event)
    assert result["title"] == "Review unvollständig – Aufgabe angehalten"
    assert result["tone"] == "warning"


def test_other_event_types_keep_their_handling() -> None:
    unknown = _event("something_new", "raw technical message", {})
    assert describe(unknown) == {"title": "raw technical message", "tone": "info", "phase": "done"}
    paused = _event("run_paused", "run paused", {})
    assert describe(paused)["tone"] == "warning"
    # A routing event without the known payload shapes keeps the raw message.
    odd = _event("routing_rule_changed", "raw routing message", {})
    assert describe(odd)["title"] == "raw routing message"
