"""Worker stage 2 in focused campaigns: planned wording per case, profile W, one-shot rule.

Fake Ollama server, temporary result folders; no model is called and no answer is executed
(worker answers stay PENDING_SANDBOX until the sandbox driver scores them).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import test_ollama_campaign as shared
from aidobench import workerv2
from aidobench.campaign import harness_digest
from test_ollama_campaign import DIGEST_A, DIGEST_B, FakeOllama, two_models

env = shared.env
private_locks = shared.private_locks

SUITE = "worker-v2"
TASKS = {t.id: t for t in workerv2.load()}
PAIR = ("W2-E1-config-env", "W2-E2-workspace-list")
RENDERED = {
    workerv2.render(TASKS[tid], variant)[0]: (tid, variant)
    for tid in PAIR
    for variant in ("goal", "detailed")
}


def fake() -> FakeOllama:
    ollama = FakeOllama(two_models())
    ollama.answer = lambda tag, req: workerv2.reference_answer(
        TASKS[RENDERED[req["messages"][0]["content"]][0]]
    )
    return ollama


def init(env: Any, ollama: FakeOllama, cid: str, tasks: str = ",".join(PAIR)) -> int:
    models = ",".join(ollama.models)
    return env.cli(
        ollama, "init", "--id", cid, "--models", models, "--suite", SUITE, "--tasks", tasks
    )


def test_worker_v2_campaign_uses_profile_w_and_the_planned_wording(env: Any) -> None:
    ollama = fake()
    assert init(env, ollama, "w1") == 0
    plan = env.store().read_json("campaigns/w1/plan.json")
    assert plan["kind"] == "focused" and plan["suite_id"] == SUITE
    assert plan["focused_profile"] == "W" and set(plan["profiles"]) == {"W"}
    assert plan["variants"] is True and plan["harness_digest"] == harness_digest(SUITE)
    expected = workerv2.assignment(list(ollama.models), list(TASKS.values()))
    for model in plan["models"]:
        assert set(model["assignment"].values()) == {"W"}
        assert model["variants"] == {t: expected[model["tag"]][t] for t in PAIR}
    # Counterbalanced: within the pair each model has one goal and one detailed wording,
    # and the two models are opposite.
    first, second = (m["variants"] for m in plan["models"])
    assert sorted(first.values()) == ["detailed", "goal"]
    assert all(first[t] != second[t] for t in PAIR)

    assert env.cli(ollama, "run", "--id", "w1", "--confirm-model-calls") == 0
    measured = [c for c in ollama.chats if "format" in c]
    assert len(measured) == 4 and {c["options"]["num_ctx"] for c in measured} == {32768}
    seen = {(c["model"], RENDERED[c["messages"][0]["content"]]) for c in measured}
    assert seen == {(m["tag"], (t, m["variants"][t])) for m in plan["models"] for t in PAIR}
    for tag, digest in (("fake-even:7b", DIGEST_A), ("fake-odd:7b", DIGEST_B)):
        variants = next(m["variants"] for m in plan["models"] if m["tag"] == tag)
        for tid in PAIR:
            verdict = env.verdict(digest, tag, tid, "w1")
            assert verdict["status"] == "PENDING_SANDBOX", verdict  # never executed here
            assert verdict["variant"] == variants[tid] and verdict["profile"] == "W"
            assert verdict["family"] == TASKS[tid].spec.get("family")

    # The one-shot rule holds across campaigns: the same tasks are refused.
    assert init(env, ollama, "w2") == 2


def test_the_claim_binds_variant_and_prompt_hash(env: Any) -> None:
    ollama = fake()
    assert init(env, ollama, "w3", PAIR[0]) == 0
    assert env.cli(ollama, "run", "--id", "w3", "--confirm-model-calls") == 0
    claims = [
        json.loads(p.read_text("utf-8")) for p in env.root.rglob("claim.json") if "w3" in p.parts
    ]
    assert len(claims) == 2
    for claim in claims:
        prompt = workerv2.render(TASKS[claim["task"]], claim["variant"])[0]
        assert claim["prompt_sha256"] == hashlib.sha256(prompt.encode("utf-8")).hexdigest()
