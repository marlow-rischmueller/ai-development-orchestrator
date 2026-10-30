"""Focused campaigns: corrected tasks of a separately versioned suite, profile A only.

Fake Ollama server, temporary result folders; no model is called.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

import test_ollama_campaign as shared
from aidobench import campaign
from aidobench.campaign import Runner, harness_digest
from aidobench.ollama_client import OllamaClient
from aidobench.suite import BENCH_ROOT, anchor_line, change_of, extra_suite, load_tasks
from test_ollama_campaign import DIGEST_A, DIGEST_B, FakeOllama, two_models

# The shared fixtures (temporary result folders, private runner locks).
env = shared.env
private_locks = shared.private_locks

SUITE = "reviewer-order-v2"
V2 = {t.id: t for t in load_tasks(BENCH_ROOT / "suites" / SUITE / "tasks")}
V2_RENDERED = {campaign.render(t)[0]: tid for tid, t in V2.items()}


def ideal(task_id: str) -> str:
    task = V2[task_id]
    reference = task.reference_json("known_defects")
    _, _, contents = change_of(task)
    findings = [
        {
            "severity": d["min_severity"],
            "file": d["file"],
            "line": anchor_line(contents[d["file"]], d["anchor"]),
            "title": " ".join(group[0] for group in d["keywords"]),
            "explanation": d["description"],
        }
        for d in reference["defects"]
    ]
    return json.dumps(
        {
            "verdict": reference["expected_verdict"],
            "summary": "ideal",
            "findings": findings,
            "requested_checks": [],
            "context_complete": True,
            "missing_context": [],
        }
    )


def focused_fake(**overrides: Any) -> FakeOllama:
    fake = FakeOllama(two_models(**overrides))
    fake.answer = lambda tag, req: ideal(V2_RENDERED[req["messages"][0]["content"]])
    return fake


def scored(fake: FakeOllama) -> list[tuple[str, str]]:
    return [
        (c["model"], V2_RENDERED[c["messages"][0]["content"]]) for c in fake.chats if "format" in c
    ]


def init(env: Any, fake: FakeOllama, cid: str, *extra: str) -> int:
    models = ",".join(fake.models)
    return env.cli(fake, "init", "--id", cid, "--models", models, "--suite", SUITE, *extra)


TASKS = "R-E2-control-docs-v2,R-E2-negative-id-order-v2"


def test_focused_campaign_measures_each_selected_task_once_in_profile_a(env: Any) -> None:
    fake = focused_fake()
    assert init(env, fake, "f1", "--tasks", TASKS) == 0
    plan = env.store().read_json("campaigns/f1/plan.json")
    assert plan["kind"] == "focused" and plan["suite_id"] == SUITE
    assert plan["suite_version"] == "1.1-prepared"
    assert set(plan["profiles"]) == {"A"} and plan["pairs"] == []
    assert plan["focused_tasks"] == sorted(TASKS.split(","))
    assert all(set(m["assignment"].values()) == {"A"} for m in plan["models"])
    assert plan["harness_digest"] == harness_digest(SUITE) != harness_digest()
    assert env.cli(fake, "run", "--id", "f1", "--confirm-model-calls") == 0

    calls = scored(fake)
    assert sorted(calls) == sorted((tag, tid) for tag in fake.models for tid in TASKS.split(","))
    # Profile A: 16k context, thinking off, the shared sampling; warm-up before measuring.
    measured = [c for c in fake.chats if "format" in c]
    assert {c["options"]["num_ctx"] for c in measured} == {16384}
    assert all(c["options"]["temperature"] == 0.2 for c in measured)
    assert any("format" not in c for c in fake.chats)  # warm-up happened
    for tag, digest in (("fake-even:7b", DIGEST_A), ("fake-odd:7b", DIGEST_B)):
        for tid in TASKS.split(","):
            verdict = env.verdict(digest, tag, tid, "f1")
            assert verdict["status"] == "SCORED" and verdict["passed"], verdict
            assert verdict["profile"] == "A"

    # The one-shot rule: the same tasks are refused for the same model versions.
    assert init(env, fake, "f2", "--tasks", TASKS) == 2
    status = env.cli(fake, "status", "--id", "f1", "--public", str(env.root / "pub.md"))
    assert status == 0
    text = (env.root / "pub.md").read_text(encoding="utf-8")
    assert "Fokussierte Messung" in text and "R-E2-negative-id-order-v2" in text
    assert str(env.root) not in text  # public status without paths
    # No AIDO assessment export for a separately versioned suite.
    assert env.cli(fake, "export", "--id", "f1", "--out", str(env.root / "x.json")) != 0


def test_focused_campaign_never_falls_back_to_profile_b(env: Any) -> None:
    def partial(ctx: int, size: int) -> int:
        return size // 2  # never completely on the GPU

    fake = focused_fake(fake_even_7b={"vram": partial})
    assert init(env, fake, "f1", "--tasks", "R-E2-control-docs-v2") == 0
    assert env.cli(fake, "run", "--id", "f1", "--confirm-model-calls") == 0
    assert scored(fake) == [("fake-odd:7b", "R-E2-control-docs-v2")]
    gpu = env.store().read_json(
        f"campaigns/f1/gpu/{campaign.model_key('fake-even:7b', DIGEST_A)}/A.json"
    )
    assert not gpu["ok"]


def test_focused_campaign_needs_an_explicit_known_selection(env: Any) -> None:
    fake = focused_fake()
    assert init(env, fake, "f1") == 2  # no tasks
    assert init(env, fake, "f1", "--tasks", "R-E2-control-docs") == 2  # old id, other suite
    assert init(env, fake, "f1", "--tasks", TASKS, "--include-new") == 2
    assert env.cli(fake, "init", "--id", "f1", "--suite", "../tasks", "--tasks", TASKS) == 2
    assert (
        env.cli(
            fake,
            "init",
            "--id",
            "f1",
            "--models",
            "fake-even:7b",
            "--suite",
            SUITE,
            "--hybrid",
            "--tasks",
            TASKS,
        )
        == 2
    )
    assert not env.store().exists("campaigns/f1/plan.json")


def test_a_changed_suite_refuses_to_continue_the_frozen_campaign(
    env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = focused_fake()
    assert init(env, fake, "f1", "--tasks", TASKS) == 0
    monkeypatch.setattr(campaign, "extra_suite_digest", lambda _s: "0" * 64)
    assert env.cli(fake, "run", "--id", "f1", "--confirm-model-calls") == 5
    assert scored(fake) == []


def test_extra_suite_ids_are_validated_and_never_part_of_the_main_suite() -> None:
    for bad in ("../tasks", "Suite", "", "a/b"):
        with pytest.raises(ValueError):
            extra_suite(bad)
    main_ids = {t.id for t in load_tasks()}
    assert not main_ids & set(V2)
    tasks_dir, manifest = extra_suite(SUITE)
    assert manifest["suite_id"] == SUITE and tasks_dir.is_dir()


def test_runner_of_a_focused_plan_only_knows_the_selected_tasks(env: Any) -> None:
    fake = focused_fake()
    assert init(env, fake, "f1", "--tasks", "R-E2-negative-id-order-v2") == 0
    store = env.store()
    plan = store.read_json("campaigns/f1/plan.json")
    client = OllamaClient("http://192.0.2.10:11434", transport=fake)
    focused = Runner(store, client, plan, log=lambda _t: None)
    assert focused.focused and not focused.hybrid
    assert set(focused.tasks) == {"R-E2-negative-id-order-v2"}
    assert focused.effective_profile(focused.models()[0], "R-E2-negative-id-order-v2") == "A"
