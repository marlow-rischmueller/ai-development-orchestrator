"""Worker stage 2 in focused campaigns: planned wording per case, profile W, one-shot rule.

Fake Ollama server, temporary result folders; no model is called and no answer is executed
(worker answers stay PENDING_SANDBOX until the sandbox driver scores them).
"""

from __future__ import annotations

import hashlib
import json
import os
from typing import Any

import pytest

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


@pytest.mark.skipif(os.name != "nt", reason="the sandbox driver is Windows-only")
def test_pending_worker_answers_export_to_a_valid_driver_manifest(env: Any, tmp_path) -> None:
    from aidobench import wsbdriver

    ollama = fake()
    assert init(env, ollama, "w4") == 0
    assert env.cli(ollama, "run", "--id", "w4", "--confirm-model-calls") == 0
    folder = tmp_path / "import"
    folder.mkdir()
    data = wsbdriver.export_campaign(env.store(), "w4", folder)
    manifest = data["manifest"]
    assert data["skipped"] == [] and len(manifest["answers"]) == 4
    assert manifest["approval"] is None
    plan = wsbdriver.plan(manifest, folder)  # bytes and hashes check out, nothing started
    assert plan["ok"]
    assert {a["model"] for a in manifest["answers"]} == set(ollama.models)
    assert all(len(a["model_digest"]) >= 12 for a in manifest["answers"])
    with pytest.raises(wsbdriver.ManifestError):  # never overwritten
        wsbdriver.export_campaign(env.store(), "w4", folder)


@pytest.mark.skipif(os.name != "nt", reason="the sandbox driver is Windows-only")
def test_export_refuses_cleanly_and_never_writes_a_partial_set(env: Any, tmp_path) -> None:
    from aidobench import wsbdriver

    ollama = fake()
    assert init(env, ollama, "w5") == 0
    assert env.cli(ollama, "run", "--id", "w5", "--confirm-model-calls") == 0
    folder = tmp_path / "import"
    folder.mkdir()
    first = wsbdriver.export_campaign(env.store(), "w5", folder)["manifest"]["answers"][0]
    before = sorted(p.name for p in folder.iterdir())
    with pytest.raises(wsbdriver.ManifestError, match="already exist"):
        wsbdriver.export_campaign(env.store(), "w5", folder)
    assert sorted(p.name for p in folder.iterdir()) == before  # nothing new, nothing replaced
    assert first["answer_file"] in before
    with pytest.raises(wsbdriver.ManifestError, match="no exportable"):
        wsbdriver.export_campaign(env.store(), "missing-campaign", tmp_path)


def test_cli_export_reserves_the_manifest_before_any_answer_file(env: Any, tmp_path) -> None:
    # WSB17-3 (Codex WSB16-CODEX): an existing manifest refuses before any answer file is
    # written; a failed export leaves no empty manifest reservation behind.
    from aidobench import runner

    ollama = fake()
    assert init(env, ollama, "w6") == 0
    assert env.cli(ollama, "run", "--id", "w6", "--confirm-model-calls") == 0
    folder = tmp_path / "import6"
    folder.mkdir()
    manifest = tmp_path / "m6.json"
    manifest.write_text("keep", encoding="utf-8")
    args = ["answers", "export", "--config", env.config_path, "--campaign", "w6"]
    args += ["--answers", str(folder), "--manifest", str(manifest)]
    assert runner.main(args) == 2
    assert list(folder.iterdir()) == [] and manifest.read_text(encoding="utf-8") == "keep"
    missing = tmp_path / "m7.json"
    bad = ["answers", "export", "--config", env.config_path, "--campaign", "no-such"]
    assert runner.main([*bad, "--answers", str(folder), "--manifest", str(missing)]) == 2
    assert not missing.exists() and list(folder.iterdir()) == []
    manifest.unlink()
    assert runner.main(args) == 0
    assert json.loads(manifest.read_text(encoding="utf-8"))["approval"] is None
    assert len(list(folder.iterdir())) == 4


def test_cli_export_drops_its_reservation_on_an_interrupt(env: Any, tmp_path, monkeypatch) -> None:
    # SUB-L1 (internal Claude review of 2459f5e): any failure leaves no empty manifest.
    from aidobench import runner, wsbdriver

    def interrupted(*_a, **_k):
        raise KeyboardInterrupt

    monkeypatch.setattr(wsbdriver, "export_campaign", interrupted)
    manifest = tmp_path / "m8.json"
    args = ["answers", "export", "--config", env.config_path, "--campaign", "any"]
    with pytest.raises(KeyboardInterrupt):
        runner.main([*args, "--answers", str(tmp_path), "--manifest", str(manifest)])
    assert not manifest.exists()
