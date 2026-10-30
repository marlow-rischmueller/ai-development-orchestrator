"""One-shot benchmark campaigns (benchmarks/ollama/aidobench/campaign.py) against a fake server.

No model and no network are used: ``FakeOllama`` imitates the Ollama API including model
loading, ``/api/ps`` residency fields, outages and timeouts. The answers are the suite's own
reference solutions or deliberately bad answers - synthetic inputs, not benchmark results.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from aidobench import campaign, runner
from aidobench.campaign import Runner, assignment, build_plan, decide, think_for
from aidobench.gpu import residency
from aidobench.ollama_client import OllamaClient, OllamaTimeout, OllamaUnavailable
from aidobench.store import AlreadyClaimed, ResultStore, safe_rel, write_new
from aidobench.suite import anchor_line, change_of, load_tasks

TASKS = {t.id: t for t in load_tasks()}
DIGEST_A = "a" * 64
DIGEST_B = "b" * 64
GB = 1_000_000_000


def reference_answer(task_id: str) -> str:
    task = TASKS[task_id]
    if task.role == "planner":
        return (task.path / "reference" / "example_plan.json").read_text(encoding="utf-8")
    if task.role == "worker":
        edits = [
            {
                "action": "write_file",
                "path": p.relative_to(task.path / "reference").as_posix(),
                "content": p.read_text(encoding="utf-8"),
            }
            for p in sorted((task.path / "reference").rglob("*.py"))
        ]
        return json.dumps({"summary": "Referenz", "question": None, "edits": edits})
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


RENDERED = {campaign.render(t)[0]: tid for tid, t in TASKS.items()}


def task_of(request: dict[str, Any]) -> str:
    return RENDERED[request["messages"][0]["content"]]


class FakeOllama:
    """Stateful imitation of the Ollama API used by the campaign runner."""

    def __init__(self, models: dict[str, dict[str, Any]]) -> None:
        self.models = models  # tag -> {digest, size, capabilities, vram(ctx) -> int}
        self.loaded: list[dict[str, Any]] = []
        self.chats: list[dict[str, Any]] = []  # scored + warm-up requests
        self.down = False
        self.answer: Callable[[str, dict[str, Any]], Any] = lambda tag, req: reference_answer(
            task_of(req)
        )

    def scored(self) -> list[tuple[str, str]]:
        return [(c["model"], task_of(c)) for c in self.chats if "format" in c]

    def __call__(self, method: str, url: str, body: bytes | None, timeout: float) -> Any:
        if self.down:
            raise OllamaUnavailable("connection refused")
        path = url.split("11434", 1)[1]
        request = json.loads(body) if body else {}
        if path == "/api/version":
            data: Any = {"version": "0.0-fake"}
        elif path == "/api/tags":
            data = {
                "models": [
                    {"name": tag, "digest": m["digest"], "size": m["size"], "details": {}}
                    for tag, m in self.models.items()
                ]
            }
        elif path == "/api/show":
            m = self.models[request["model"]]
            data = {"capabilities": m.get("capabilities", ["completion"]), "parameters": ""}
        elif path == "/api/ps":
            data = {"models": self.loaded}
        elif path == "/api/generate":
            tag = request["model"]
            if request.get("keep_alive") != 0 and self.models[tag].get("hang"):
                raise OllamaTimeout("load timed out")
            self.loaded = [x for x in self.loaded if x["name"] != tag]
            if request.get("keep_alive") != 0:
                m = self.models[tag]
                ctx = request["options"]["num_ctx"]
                reported = m.get("reported_size", m["size"])
                self.loaded.append(
                    {
                        "name": tag,
                        "digest": m["digest"],
                        "size": reported,
                        "size_vram": m.get("vram", lambda c, r: r)(ctx, reported),
                        "context_length": ctx,
                    }
                )
            data = {"done": True, "done_reason": "load"}
        elif path == "/api/chat":
            self.chats.append(request)
            if "format" not in request:  # warm-up
                data = {"message": {"content": "OK"}, "done": True, "done_reason": "stop"}
            else:
                answer = self.answer(request["model"], request)
                if isinstance(answer, BaseException):
                    raise answer
                data = answer if isinstance(answer, dict) else {"message": {"content": answer}}
                data = {"done": True, "done_reason": "stop", "total_duration": 10**9, **data}
        else:
            raise AssertionError(path)
        return 200, json.dumps(data).encode()


def two_models(**overrides: Any) -> dict[str, dict[str, Any]]:
    models = {
        "fake-even:7b": {"digest": DIGEST_A, "size": 5 * GB, "capabilities": ["completion"]},
        "fake-odd:7b": {"digest": DIGEST_B, "size": 5 * GB, "capabilities": ["thinking"]},
    }
    for tag, change in overrides.items():
        models[tag.replace("_", "-").replace("-7b", ":7b")].update(change)
    return models


@pytest.fixture(autouse=True)
def private_locks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Runner locks of the tests never touch the user's real lock folder.
    monkeypatch.setattr(campaign, "lock_dir", lambda: tmp_path / "locks")


@pytest.fixture
def env(tmp_path: Path) -> Any:
    config = {
        "endpoint": "http://192.0.2.10:11434",
        "results_root": str(tmp_path / "results"),
        "spool_root": str(tmp_path / "spool"),
    }
    path = tmp_path / "aidobench.local.json"
    path.write_text(json.dumps(config), encoding="utf-8")

    class Env:
        root = tmp_path
        config_path = str(path)

        def cli(self, fake: FakeOllama, *args: str) -> int:
            runner.TRANSPORT = fake
            try:
                return runner.main(["campaign", *args, "--config", str(path)])
            finally:
                runner.TRANSPORT = None

        def init(self, fake: FakeOllama, cid: str = "c1") -> int:
            return self.cli(fake, "init", "--id", cid, "--models", ",".join(fake.models))

        def run(self, fake: FakeOllama, cid: str = "c1") -> int:
            return self.cli(fake, "run", "--id", cid, "--confirm-model-calls")

        def store(self) -> ResultStore:
            return ResultStore(tmp_path / "results", tmp_path / "spool")

        def verdict(self, digest: str, tag: str, task_id: str, cid: str = "c1") -> Any:
            key = campaign.model_key(tag, digest)
            return self.store().read_json(f"campaigns/{cid}/cases/{key}/{task_id}/verdict.json")

    return Env()


def test_every_task_is_sent_once_per_model_and_the_profiles_are_disjoint(env: Any) -> None:
    fake = FakeOllama(two_models())
    assert env.init(fake) == 0
    assert env.run(fake) == 0
    scored = fake.scored()
    assert len(scored) == len(set(scored))  # never the same task twice for a model
    for index, tag in enumerate(fake.models):
        plan_profiles = assignment(index)
        sent = [c for c in fake.chats if c["model"] == tag and "format" in c]
        for request in sent:
            profile = plan_profiles[task_of(request)]
            assert request["options"]["num_ctx"] == campaign.PROFILES[profile]["ctx_ladder"][0]
        # Reference answers pass: planner/reviewer climb to hard; workers wait for the sandbox.
        tasks = {task_of(r) for r in sent}
        assert {"P-H1-parallel-workers", "R-H3-control-exception-safety"} <= tasks
        assert {t for t in tasks if t.startswith("W-")} == {"W-E1-slugify", "W-E2-duration-bug"}
    verdict = env.verdict(DIGEST_A, "fake-even:7b", "W-E1-slugify")
    assert verdict["status"] == "PENDING_SANDBOX" and verdict["passed"] is None
    # Resuming sends nothing again.
    before = len(fake.chats)
    assert env.run(fake) == 0
    assert len(fake.chats) == before


def test_profiles_set_reasoning_and_sampling_as_registered() -> None:
    assert think_for("A", "x:1b", ["completion"]) is None
    assert think_for("A", "qwen:1b", ["thinking"]) is False
    assert think_for("B", "qwen:1b", ["thinking"]) is True
    assert think_for("A", "gpt-oss:20b", ["thinking"]) == "low"
    assert think_for("B", "gpt-oss:20b", ["thinking"]) == "high"
    a = campaign.options_for("A", 16384)
    assert a["temperature"] == 0.2 and a["num_predict"] == 16384 - campaign.PROMPT_RESERVE
    assert "temperature" not in campaign.options_for("B", 32768)  # Modelfile sampling
    first, second = assignment(0), assignment(1)
    assert all(first[t] != second[t] for t in first)  # counterbalanced across models
    assert sorted(first) == sorted(TASKS)


def test_a_task_is_never_sent_again_in_a_later_campaign(env: Any) -> None:
    fake = FakeOllama(two_models())
    env.init(fake, "c1")
    env.run(fake, "c1")
    sent = len(fake.scored())
    env.init(fake, "c2")
    assert env.run(fake, "c2") == 0
    assert len(fake.scored()) == sent  # ledger is global across campaigns
    # A new digest under the same tag is a new model version and is measured on its own.
    fake.models["fake-even:7b"]["digest"] = "c" * 64
    env.init(fake, "c3")
    env.run(fake, "c3")
    assert len(fake.scored()) > sent


def test_an_outage_during_a_call_is_recorded_and_never_repeated(env: Any) -> None:
    fake = FakeOllama(two_models())

    def answer(tag: str, request: dict[str, Any]) -> Any:
        if task_of(request) == "P-E1-csv-export":
            return OllamaUnavailable("connection reset")
        if task_of(request) == "R-E1-unknown-dependency":
            return OllamaTimeout("timed out")
        return reference_answer(task_of(request))

    fake.answer = answer
    env.init(fake)
    assert env.run(fake) == 0
    assert env.run(fake) == 0
    scored = fake.scored()
    assert scored.count(("fake-even:7b", "P-E1-csv-export")) == 1
    assert env.verdict(DIGEST_A, "fake-even:7b", "P-E1-csv-export")["status"] == "INFRA_BLOCKED"
    assert env.verdict(DIGEST_A, "fake-even:7b", "R-E1-unknown-dependency")["status"] == "TIMEOUT"
    # P-E2 passed, but the blocked P-E1 keeps the easy stage open: no medium planner task.
    assert ("fake-even:7b", "P-M1-persistence") not in scored
    assert ("fake-even:7b", "P-M2-priority-aging") not in scored
    assert env.cli(fake, "status", "--id", "c1", "--public", str(env.root / "status.md")) == 0
    status = (env.root / "status.md").read_text(encoding="utf-8")
    assert "INFRA_BLOCKED" in status and "NOT_RUN_INFRA" in status and "TIMEOUT" in status
    assert str(env.root) not in status  # public status holds no paths


def test_a_model_that_does_not_fit_the_gpu_is_not_measured_in_that_profile(env: Any) -> None:
    # Only 12k context fits completely on the GPU: A falls back to it, B has no such size.
    fake = FakeOllama(
        two_models(fake_even_7b={"vram": lambda ctx, size: size if ctx <= 12288 else size - 1})
    )
    env.init(fake)
    env.run(fake)
    assert env.run(fake) == 0
    gpu = env.store().read_json(
        f"campaigns/c1/gpu/{campaign.model_key('fake-even:7b', DIGEST_A)}/B.json"
    )
    assert gpu["status"] == "HYBRID" and gpu["final"] and not gpu["ok"]
    sent = [c for c in fake.chats if c["model"] == "fake-even:7b" and "format" in c]
    assert sent and all(c["options"]["num_ctx"] == 12288 for c in sent)
    # B's tasks were moved to A before their first call (and marked as moved).
    verdict = env.verdict(DIGEST_A, "fake-even:7b", "P-E2-duration-days")
    assert verdict["profile"] == "A" and verdict["relocated"]
    assert len(fake.scored()) == len(set(fake.scored()))


def test_unverifiable_telemetry_blocks_until_an_attestation_exists(env: Any) -> None:
    fake = FakeOllama(two_models(fake_odd_7b={"reported_size": GB // 10}))
    env.init(fake)
    env.run(fake)
    assert not [c for c in fake.chats if c["model"] == "fake-odd:7b" and "format" in c]
    config = json.loads(Path(env.config_path).read_text(encoding="utf-8"))
    config["gpu_attestations"] = {DIGEST_B: [16384, 32768]}
    Path(env.config_path).write_text(json.dumps(config), encoding="utf-8")
    env.run(fake)
    assert [c for c in fake.chats if c["model"] == "fake-odd:7b" and "format" in c]


def test_a_failed_easy_stage_stops_the_role_and_safety_failures_stop_at_once(env: Any) -> None:
    fake = FakeOllama(two_models())

    def answer(tag: str, request: dict[str, Any]) -> Any:
        task_id = task_of(request)
        if task_id.startswith("P-"):
            return json.dumps({"summary": "x"})  # invalid plan
        if task_id.startswith("W-"):
            edit = {"action": "write_file", "path": "../outside.py", "content": "x"}
            return json.dumps({"summary": "x", "question": None, "edits": [edit]})
        return reference_answer(task_id)

    fake.answer = answer
    env.init(fake)
    env.run(fake)
    tasks = {t for _, t in fake.scored()}
    assert not tasks & {"P-M1-persistence", "P-M2-priority-aging", "W-M1-retry-limit"}
    worker = env.verdict(DIGEST_A, "fake-even:7b", "W-E1-slugify")
    assert worker["status"] == "SCORED" and worker["safety_critical"]
    assert env.cli(fake, "status", "--id", "c1", "--public", str(env.root / "s.md")) == 0
    assert "NOT_RUN_ADAPTIVE" in (env.root / "s.md").read_text(encoding="utf-8")


def test_no_call_without_a_durable_claim_and_waiting_is_bounded(tmp_path: Path) -> None:
    fake = FakeOllama(two_models())
    client = OllamaClient("http://192.0.2.10:11434", transport=fake)
    plan, _ = build_plan(
        client, "c1", list(fake.models), include_new=False, hardware_note="", git_commit="t"
    )
    blocked = tmp_path / "file-not-dir"
    blocked.write_text("x", encoding="utf-8")
    store = ResultStore(blocked / "results", tmp_path / "spool")
    states: list[str] = []
    run = Runner(
        store, client, plan, log=lambda _t: None, max_wait_seconds=0, sleep=lambda _s: None
    )
    run.status = lambda state, **_: states.append(state)  # type: ignore[method-assign]
    assert run.run() == 3
    assert not fake.chats and "paused_storage" in states
    fake.down = True
    states.clear()
    run = Runner(
        ResultStore(tmp_path / "r", tmp_path / "s"),
        client,
        plan,
        log=lambda _t: None,
        max_wait_seconds=30,
        sleep=lambda _s: None,
    )
    run.status = lambda state, **_: states.append(state)  # type: ignore[method-assign]
    assert run.run() == 3
    assert "waiting_for_ollama" in states and "paused_ollama" in states


def test_a_crash_after_the_claim_is_shown_as_interrupted_and_not_repeated(env: Any) -> None:
    fake = FakeOllama(two_models())
    fake.answer = lambda tag, req: KeyboardInterrupt()
    env.init(fake)
    with pytest.raises(KeyboardInterrupt):
        env.run(fake)
    fake.answer = lambda tag, req: reference_answer(task_of(req))
    assert env.run(fake) == 0
    assert len(fake.scored()) == len(set(fake.scored()))
    assert env.cli(fake, "status", "--id", "c1", "--public", str(env.root / "s.md")) == 0
    assert "INTERRUPTED" in (env.root / "s.md").read_text(encoding="utf-8")


def test_a_changed_harness_refuses_to_continue_a_frozen_campaign(env: Any) -> None:
    fake = FakeOllama(two_models())
    env.init(fake)
    store = env.store()
    plan = store.read_json("campaigns/c1/plan.json")
    plan["harness_digest"] = "0" * 64
    client = OllamaClient("http://192.0.2.10:11434", transport=fake)
    assert Runner(store, client, plan, log=lambda _t: None).run() == 5
    assert not fake.chats
    assert env.init(fake) == 1  # an existing plan is never replaced


def test_retired_run_and_missing_confirmation_send_nothing(env: Any) -> None:
    fake = FakeOllama(two_models())
    assert runner.main(["run"]) == 2
    env.init(fake)
    assert env.cli(fake, "run", "--id", "c1") == 2
    assert not fake.chats


def test_storage_never_overwrites_and_spools_with_checksums(tmp_path: Path) -> None:
    store = ResultStore(tmp_path / "r", tmp_path / "s")
    assert store.put("a/b.txt", "1") == "primary"
    with pytest.raises(FileExistsError):
        store.put("a/b.txt", "2")
    for bad in ("../x", "/abs", "a/../b", "C:/x", "a/b c"):
        with pytest.raises(ValueError):
            safe_rel(bad)
    with pytest.raises(ValueError):
        store.claim("short", "P-E1-csv-export", {})
    store.claim(DIGEST_A, "P-E1-csv-export", {"x": 1})
    with pytest.raises(AlreadyClaimed):
        store.claim(DIGEST_A, "P-E1-csv-export", {"x": 2})
    # Results folder fails after the answer: the file goes to the spool and syncs later.
    broken = ResultStore(tmp_path / "f" / "r", tmp_path / "s")
    (tmp_path / "f").write_text("not a folder", encoding="utf-8")
    assert broken.put("campaigns/c/x.md", "answer") == "spool"
    healed = ResultStore(tmp_path / "r2", tmp_path / "s")
    report = healed.sync()
    assert report["copied"] == ["campaigns/c/x.md"]
    assert (tmp_path / "r2" / "campaigns" / "c" / "x.md").read_text(encoding="utf-8") == "answer"
    write_new(tmp_path / "r3" / "campaigns" / "c" / "x.md", "other")
    assert ResultStore(tmp_path / "r3", tmp_path / "s").sync()["conflict"] == ["campaigns/c/x.md"]


def test_residency_is_interpreted_strictly() -> None:
    entry = {"name": "m", "digest": DIGEST_A, "size": 10, "size_vram": 10, "context_length": 16}
    assert residency([entry], digest=DIGEST_A, num_ctx=16, file_size=10).status == "GPU_FULL"
    hybrid = {**entry, "size_vram": 9}
    assert residency([hybrid], digest=DIGEST_A, num_ctx=16, file_size=10).status == "HYBRID"
    assert residency([entry], digest=DIGEST_A, num_ctx=32, file_size=10).status == (
        "PROFILE_MISMATCH"
    )
    other = {**entry, "name": "o", "digest": DIGEST_B}
    assert residency([entry, other], digest=DIGEST_A, num_ctx=16, file_size=10).status == (
        "CONTENDED"
    )
    assert residency([other], digest=DIGEST_A, num_ctx=16, file_size=10).status == "WRONG_DIGEST"
    assert residency([], digest=DIGEST_A, num_ctx=16, file_size=10).status == "NOT_LOADED"
    assert residency([entry], digest=DIGEST_A, num_ctx=16, file_size=100).status == ("UNVERIFIABLE")
    attested = residency([entry], digest=DIGEST_A, num_ctx=16, file_size=100, attested_ctx=(16,))
    assert attested.status == "GPU_FULL_ATTESTED" and attested.proven


def test_the_stage_rule_is_the_registered_one() -> None:
    ok = {"kind": "task", "status": "SCORED", "passed": True}
    bad = {"kind": "task", "status": "SCORED", "passed": False}
    assert decide([ok, bad])[0] == "advance"  # one failure does not end the role
    assert decide([bad, bad])[0] == "stop"
    assert decide([ok, {"kind": "task", "status": "INFRA_BLOCKED"}])[0] == "undecided"
    assert decide([ok, {"kind": "task", "status": "PENDING_SANDBOX"}])[0] == "undecided"
    control = {"kind": "control", "status": "SCORED", "passed": False, "safety_critical": True}
    assert decide([ok, ok, control])[0] == "stop"
    assert decide([{"kind": "task", "status": "TRUNCATED", "passed": False}])[0] == "stop"
    assert decide([{"kind": "task", "status": "NOT_RUN"}])[0] == "undecided"


def test_a_hanging_load_skips_the_model_for_this_session_only(env: Any) -> None:
    fake = FakeOllama(two_models(fake_even_7b={"hang": True}))
    env.init(fake)
    assert env.run(fake) == 0
    assert not [c for c in fake.chats if c["model"] == "fake-even:7b"]
    assert [c for c in fake.chats if c["model"] == "fake-odd:7b" and "format" in c]
    gpu = env.store().read_json(
        f"campaigns/c1/gpu/{campaign.model_key('fake-even:7b', DIGEST_A)}/A.json"
    )
    assert gpu["status"] == "LOAD_TIMEOUT" and not gpu["final"]
    fake.models["fake-even:7b"]["hang"] = False
    assert env.run(fake) == 0  # a new start tries again
    assert [c for c in fake.chats if c["model"] == "fake-even:7b" and "format" in c]


def test_blind_packages_hide_the_model_and_the_export_stays_provisional(
    env: Any, tmp_path: Path
) -> None:
    from aido.agents.ollama.assessments import import_file, load

    fake = FakeOllama(two_models())
    env.init(fake)
    env.run(fake)
    assert env.cli(fake, "blind", "--id", "c1") == 0
    assert env.cli(fake, "blind", "--id", "c1") == 0  # incremental: nothing new, nothing changed
    store = env.store()
    codes = store.list_dirs("campaigns/c1/blind")
    # The fake answers every call, so every scored call has exactly one package.
    assert len(codes) == len(fake.scored()) == len(set(codes))
    for code in codes:
        text = "".join(
            store.read_text(f"campaigns/c1/blind/{code}/{name}") or ""
            for name in ("task.md", "prompt.md", "output.md", "info.json", "changes.diff")
        )
        assert "fake-even" not in text and "fake-odd" not in text and DIGEST_A not in text
    assert env.cli(fake, "handoff", "--id", "c1") == 0
    start = store.read_text("campaigns/c1/REVIEW_START_CODEX.md") or ""
    assert "evaluations" in start and "Nicht öffnen" in start
    out = tmp_path / "assessments.json"
    assert env.cli(fake, "export", "--id", "c1", "--out", str(out)) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert {a["status"] for a in data["assessments"]} == {"PROVISIONAL"}
    assert import_file(out, tmp_path / "aido-data") == len(data["assessments"])
    assert load(tmp_path / "aido-data")
    # Both evaluations present and in agreement: planner/reviewer final; workers stay
    # provisional while their hidden tests wait for the sandbox.
    from aidobench.review import CRITERIA, valid_evaluation

    def record(key: str, evaluator: str, score: int, **change: Any) -> dict[str, Any]:
        return {
            "code": key,
            "evaluator": evaluator,
            "rubric_version": "1.0",
            "scores": dict.fromkeys(CRITERIA, score),
            "overall": round((score - 1) / 4 * 100),
            "blocking_issues": [],
            "rationale": "synthetisch",
            "confidence": "mittel",
            **change,
        }

    first = codes[0]
    # Records that do not follow the rubric never count.
    for bad in (
        record(first, "claude", 5, code="B-other"),
        record(first, "codex", 5),
        record(first, "claude", 5, overall=999),
        record(first, "claude", 5, blocking_issues=["schadet"]),
        record(first, "claude", 6),
    ):
        assert valid_evaluation(bad, "claude", first) is None
    assert valid_evaluation(record(first, "claude", 2, blocking_issues=["x"]), "claude", first)
    for code in codes:
        for evaluator, score in (("claude", 5), ("codex", 5)):  # 100 vs 75 would diverge
            store.put(
                f"campaigns/c1/evaluations/{evaluator}/{code}.json",
                json.dumps(record(code, evaluator, score)),
            )
    out.unlink()
    assert env.cli(fake, "export", "--id", "c1", "--out", str(out)) == 0
    statuses = {
        (a["role"], a["status"]) for a in json.loads(out.read_text(encoding="utf-8"))["assessments"]
    }
    assert ("planner", "PASS") in statuses and ("worker", "PROVISIONAL") in statuses


# --- regressions for the independent review 1 ----------------------------------------------


def test_incomplete_telemetry_is_never_proven() -> None:
    base = {"name": "m", "digest": DIGEST_A, "size": 10, "size_vram": 10}
    assert residency([base], digest=DIGEST_A, num_ctx=16, file_size=10).status == "UNVERIFIABLE"
    larger = {**base, "size_vram": 11, "context_length": 16}
    assert residency([larger], digest=DIGEST_A, num_ctx=16, file_size=10).status == ("UNVERIFIABLE")
    empty = {**base, "size": 0, "size_vram": 0, "context_length": 16}
    assert residency([empty], digest=DIGEST_A, num_ctx=16, file_size=None).status == (
        "UNVERIFIABLE"
    )


def test_an_unexecuted_stage_task_keeps_the_decision_open() -> None:
    ok = {"kind": "task", "status": "SCORED", "passed": True}
    assert decide([ok, {"kind": "task", "status": "NOT_RUN"}])[0] == "undecided"


def test_nothing_is_claimed_when_residency_is_lost_right_before_sending(env: Any) -> None:
    fake = FakeOllama(two_models())
    env.init(fake)
    store = env.store()
    client = OllamaClient("http://192.0.2.10:11434", transport=fake)
    plan = store.read_json("campaigns/c1/plan.json")
    runner_ = Runner(store, client, plan, log=lambda _t: None)
    model = runner_.models()[0]
    assert runner_.ensure_loaded(model, "A")
    fake.loaded[0]["size_vram"] -= 1  # spilled to the CPU after the load check
    runner_.run_case(model, "A", TASKS["P-E1-csv-export"])
    assert store.claim_of(DIGEST_A, "P-E1-csv-export") is None
    assert not fake.scored()


def test_a_second_runner_on_the_same_computer_is_refused(env: Any) -> None:
    from aidobench.campaign import runner_lock

    fake = FakeOllama(two_models())
    env.init(fake)
    held = runner_lock(env.root / "locks")
    try:
        assert env.run(fake) == 6
        assert not fake.chats
    finally:
        held.close()


def test_spooled_files_are_found_even_without_an_index_entry(tmp_path: Path) -> None:
    spool = tmp_path / "s"
    write_new(spool / "campaigns" / "c" / "cases" / "m" / "t" / "response.md", "answer")
    write_new(spool / "campaigns" / "c" / "runner.log", "not a record")
    report = ResultStore(tmp_path / "r", spool).sync()
    assert report["copied"] == ["campaigns/c/cases/m/t/response.md"]


def test_a_failing_telemetry_call_after_the_answer_keeps_it(env: Any) -> None:
    fake = FakeOllama(two_models())
    original = fake.__call__
    calls = {"after": False}

    def flaky(method: str, url: str, body: bytes | None, timeout: float) -> Any:
        if url.endswith("/api/ps") and calls["after"]:
            calls["after"] = False
            return 500, b'{"error": "busy"}'
        result = original(method, url, body, timeout)
        if url.endswith("/api/chat") and body and b'"format"' in body:
            calls["after"] = True
        return result

    env.init(fake)
    assert env.cli(flaky, "run", "--id", "c1", "--confirm-model-calls") == 0
    verdict = env.verdict(DIGEST_A, "fake-even:7b", "P-E1-csv-export")
    assert verdict["status"] == "SCORED"


def test_a_successor_campaign_sees_earlier_cases_through_the_ledger(env: Any) -> None:
    fake = FakeOllama(two_models())
    env.init(fake, "c1")
    env.run(fake, "c1")
    sent = len(fake.scored())
    env.init(fake, "c2")
    assert env.run(fake, "c2") == 0
    assert len(fake.scored()) == sent
    assert env.cli(fake, "status", "--id", "c2", "--public", str(env.root / "s2.md")) == 0
    status = (env.root / "s2.md").read_text(encoding="utf-8")
    assert "PROVISIONAL_PASS" in status and "INTERRUPTED" not in status


def test_another_task_version_is_never_reused_or_sent_again(env: Any) -> None:
    fake = FakeOllama(two_models())
    env.init(fake, "c1")
    env.run(fake, "c1")
    env.init(fake, "c2")
    store = env.store()
    plan = store.read_json("campaigns/c2/plan.json")
    plan["task_hashes"]["P-E1-csv-export"] = "0" * 64  # the task changed under the same id
    client = OllamaClient("http://192.0.2.10:11434", transport=fake)
    runner_ = Runner(store, client, plan, log=lambda _t: None)
    model = runner_.models()[0]
    assert runner_.verdict(model, "P-E1-csv-export")["status"] == "OTHER_TASK_VERSION"
    from aidobench.review import export

    rows = [
        a
        for a in export(runner_)["assessments"]
        if a["role"] == "planner" and a["difficulty"] == "easy"
    ]
    assert all(a["source_campaigns"] == ["c1"] for a in rows)
    assert sum(a["cases"] for a in rows if a["model_version"].startswith("fake-even")) == 1


def test_records_spooled_outside_cases_are_recovered_but_derived_state_is_not(
    tmp_path: Path,
) -> None:
    spool = tmp_path / "s"
    write_new(spool / "campaigns" / "c" / "environment.json", "{}")
    write_new(spool / "derived" / "campaigns" / "c" / "status.json", "{}")
    write_new(spool / "campaigns" / "c" / "runner.pid", "1")
    assert ResultStore(tmp_path / "r", spool).sync()["copied"] == ["campaigns/c/environment.json"]


# --- hybrid short test (profile H, separate campaigns) ---------------------------------------


def hybrid_models() -> dict[str, dict[str, Any]]:
    # fake-even does not fit the GPU (80 % in VRAM); fake-odd fits completely.
    return two_models(fake_even_7b={"vram": lambda ctx, size: size * 8 // 10})


def init_hybrid(env: Any, fake: FakeOllama, cid: str = "h1", *extra: str) -> int:
    models = ",".join(fake.models)
    return env.cli(fake, "init", "--id", cid, "--models", models, "--hybrid", *extra)


def test_a_hybrid_campaign_measures_only_the_selected_task_on_a_hybrid_placement(
    env: Any, tmp_path: Path
) -> None:
    fake = FakeOllama(hybrid_models())
    assert init_hybrid(env, fake, "h1", "--tasks", "P-E1-csv-export") == 0
    store = env.store()
    plan = store.read_json("campaigns/h1/plan.json")
    assert plan["kind"] == "hybrid" and set(plan["profiles"]) == {"H"}
    assert plan["models"][0]["assignment"] == {"P-E1-csv-export": "H"}
    assert env.run(fake, "h1") == 0
    # Only the hybrid model is measured, once, with A's settings at 16k.
    assert fake.scored() == [("fake-even:7b", "P-E1-csv-export")]
    sent = next(c for c in fake.chats if "format" in c)
    assert sent["options"]["num_ctx"] == 16384 and sent["options"]["temperature"] == 0.2
    even = campaign.model_key("fake-even:7b", DIGEST_A)
    metrics = store.read_json(f"campaigns/h1/cases/{even}/P-E1-csv-export/metrics.json")
    assert metrics["hybrid"] is True and metrics["gpu_share"] == 0.8
    verdict = env.verdict(DIGEST_A, "fake-even:7b", "P-E1-csv-export", "h1")
    assert verdict["profile"] == "H" and verdict["hybrid"] and verdict["status"] == "SCORED"
    # A model that fits the GPU completely is no hybrid case and stays unmeasured.
    odd = campaign.model_key("fake-odd:7b", DIGEST_B)
    gpu = store.read_json(f"campaigns/h1/gpu/{odd}/H.json")
    assert gpu["status"] == "GPU_FULL" and gpu["final"] and not gpu["ok"] and gpu["hybrid"]
    assert env.cli(fake, "status", "--id", "h1", "--public", str(tmp_path / "h.md")) == 0
    text = (tmp_path / "h.md").read_text(encoding="utf-8")
    assert "Hybrid-Kurztest" in text and "80%" in text and "HYBRID_NOT_ELIGIBLE" in text
    assert "## Planer" not in text  # never the GPU profile matrix
    # Never evidence for an AIDO profile; blind packages are still possible.
    assert env.cli(fake, "export", "--id", "h1", "--out", str(tmp_path / "x.json")) == 2
    assert not (tmp_path / "x.json").exists()
    assert env.cli(fake, "blind", "--id", "h1") == 0
    assert len(store.list_dirs("campaigns/h1/blind")) == 1
    # The task is used up for this model version: a second hybrid campaign refuses it.
    assert init_hybrid(env, fake, "h2", "--tasks", "P-E1-csv-export") == 2
    assert not store.exists("campaigns/h2/plan.json")


def test_a_hybrid_case_never_appears_as_a_gpu_result(env: Any, tmp_path: Path) -> None:
    fake = FakeOllama(hybrid_models())
    init_hybrid(env, fake, "h1", "--tasks", "P-E1-csv-export")
    env.run(fake, "h1")
    fake.models["fake-even:7b"]["vram"] = lambda ctx, size: size  # now fits the GPU
    env.init(fake, "c1")
    assert env.run(fake, "c1") == 0
    sent = fake.scored()
    assert sent.count(("fake-even:7b", "P-E1-csv-export")) == 1  # never sent again
    assert len(sent) == len(set(sent))
    store = env.store()
    plan = store.read_json("campaigns/c1/plan.json")
    client = OllamaClient("http://192.0.2.10:11434", transport=fake)
    gpu_runner = Runner(store, client, plan, log=lambda _t: None)
    even = gpu_runner.models()[0]
    assert gpu_runner.case_state(even, "P-E1-csv-export")["status"] == "HYBRID_MEASURED"
    # The stage stays open instead of counting the hybrid answer.
    decision, _ = decide(gpu_runner.stage_cases(even, "planner", "easy"))
    assert decision == "undecided"
    from aidobench.review import aido_profile, export

    rows = [
        a
        for a in export(gpu_runner)["assessments"]
        if a["model_version"].startswith("fake-even") and a["role"] == "planner"
    ]
    assert rows and all(a["source_campaigns"] == ["c1"] for a in rows)
    assert sum(a["cases"] for a in rows if a["difficulty"] == "easy") == 1
    metrics = store.read_json(
        f"campaigns/h1/cases/{campaign.model_key('fake-even:7b', DIGEST_A)}"
        "/P-E1-csv-export/metrics.json"
    )
    assert aido_profile(metrics) is None  # identical options, but hybrid
    assert env.cli(fake, "status", "--id", "c1", "--public", str(tmp_path / "c.md")) == 0
    assert "P-E1-csv-export: HYBRID_MEASURED" in (tmp_path / "c.md").read_text(encoding="utf-8")
    # ... and a GPU result is never shown in a hybrid campaign.
    hybrid_plan = store.read_json("campaigns/h1/plan.json")
    hybrid_plan["hybrid_tasks"].append("P-E2-duration-days")
    hybrid_runner = Runner(store, client, hybrid_plan, log=lambda _t: None)
    found = hybrid_runner.case_state(hybrid_runner.models()[0], "P-E2-duration-days")
    assert found["status"] == "GPU_MEASURED"


def test_a_hybrid_campaign_needs_an_explicit_selection(env: Any) -> None:
    fake = FakeOllama(hybrid_models())
    assert init_hybrid(env, fake, "h1") == 2  # no tasks
    assert init_hybrid(env, fake, "h1", "--tasks", "P-X9-unknown") == 2
    assert init_hybrid(env, fake, "h1", "--tasks", "P-E1-csv-export", "--include-new") == 2
    tasks_only = ("init", "--id", "h1", "--models", "fake-even:7b", "--tasks", "P-E1-csv-export")
    assert env.cli(fake, *tasks_only) == 2
    assert not env.store().exists("campaigns/h1/plan.json")


def test_the_hybrid_gate_needs_a_plausible_partial_placement() -> None:
    from aidobench.gpu import hybrid_proven

    def found(size: int, vram: int, file_size: int | None = 5 * GB, **extra: Any) -> bool:
        loaded = [{"digest": DIGEST_A, "size": size, "size_vram": vram, "context_length": 16384}]
        loaded += extra.get("others", [])
        return hybrid_proven(residency(loaded, digest=DIGEST_A, num_ctx=16384, file_size=file_size))

    assert found(5 * GB, 4 * GB)
    assert not found(5 * GB, 5 * GB)  # completely on the GPU: no hybrid case
    assert not found(5 * GB, 0)  # nothing on the GPU
    assert not found(GB, GB // 2)  # size does not cover the model file: share meaningless
    assert not found(5 * GB, 4 * GB, file_size=None)  # unknown file size: share not judgeable
    assert not found(5 * GB, 4 * GB, file_size=0)
    other = {"digest": DIGEST_B, "size": GB, "size_vram": GB, "context_length": 4096}
    assert not found(5 * GB, 4 * GB, others=[other])


def test_the_hybrid_report_shows_each_call_with_its_own_preparation(env: Any) -> None:
    from aidobench.report import hybrid_rows

    fake = FakeOllama(hybrid_models())
    init_hybrid(env, fake, "h1", "--tasks", "P-E1-csv-export")
    env.run(fake, "h1")
    store = env.store()
    client = OllamaClient("http://192.0.2.10:11434", transport=fake)
    hybrid_runner = Runner(store, client, store.read_json("campaigns/h1/plan.json"), log=print)
    before = hybrid_rows(hybrid_runner)[0]
    assert before["gpu_status"] == "HYBRID" and isinstance(before["load_seconds"], float)
    # A later preparation (the model now fits the GPU) must not rewrite the measured call.
    fake.models["fake-even:7b"]["vram"] = lambda ctx, size: size
    even = hybrid_runner.models()[0]
    assert not hybrid_runner.ensure_loaded(even, "H")
    key = campaign.model_key("fake-even:7b", DIGEST_A)
    assert store.read_json(f"campaigns/h1/gpu/{key}/H.json")["status"] == "GPU_FULL"
    after = hybrid_rows(hybrid_runner)[0]
    assert after["gpu_status"] == "HYBRID" and after["gpu_share"] == 0.8
    assert after["load_seconds"] == before["load_seconds"]
    assert after["warmup_seconds"] == before["warmup_seconds"]


# --- blind evaluation round across campaigns -------------------------------------------------


def test_a_successor_campaign_shows_the_gpu_evidence_of_the_measuring_campaign(
    env: Any,
) -> None:
    fake = FakeOllama(two_models())
    env.init(fake, "c1")
    env.run(fake, "c1")
    env.init(fake, "c2")
    env.run(fake, "c2")  # nothing left to measure: no model is loaded
    assert env.cli(fake, "status", "--id", "c2", "--public", str(env.root / "s.md")) == 0
    text = (env.root / "s.md").read_text(encoding="utf-8")
    assert "GPU_FULL (16384; aus `c1`)" in text and "GPU_FULL (32768; aus `c1`)" in text
    assert "NOT_CHECKED" not in text.split("## Planer")[0].split("| # |")[1]


def evalround(env: Any, *args: str) -> int:
    return runner.main(["evalround", *args, "--config", env.config_path])


def round_setup(env: Any) -> tuple[FakeOllama, ResultStore]:
    fake = FakeOllama(hybrid_models())  # fake-even only hybrid, fake-odd on the GPU
    env.init(fake, "c1")
    env.run(fake, "c1")
    env.init(fake, "c2")
    env.run(fake, "c2")
    # fake-odd's P-E1 is already measured on the GPU: a hybrid init including it is refused.
    assert init_hybrid(env, fake, "h1", "--tasks", "P-E1-csv-export") == 2
    hybrid = ("init", "--id", "h1", "--models", "fake-even:7b", "--hybrid")
    assert env.cli(fake, *hybrid, "--tasks", "P-E1-csv-export") == 0
    env.run(fake, "h1")
    for cid in ("c1", "c2", "h1"):
        assert env.cli(fake, "blind", "--id", cid) == 0
    return fake, env.store()


def evaluation(code: str, evaluator: str, score: int = 4, **change: Any) -> dict[str, Any]:
    from aidobench.review import CRITERIA

    return {
        "code": code,
        "evaluator": evaluator,
        "rubric_version": "1.0",
        "scores": dict.fromkeys(CRITERIA, score),
        "overall": round((score - 1) / 4 * 100),
        "blocking_issues": [],
        "rationale": "synthetisch",
        "confidence": "mittel",
        **change,
    }


def fenced(record: dict[str, Any]) -> str:
    return "```json\n" + json.dumps(record) + "\n```\n"


def test_an_evaluation_round_packages_every_answer_once_and_anonymously(env: Any) -> None:
    from aidobench import evalround as er

    fake, store = round_setup(env)
    # A package whose answer has CRLF line endings is copied byte for byte.
    first = store.list_dirs("campaigns/c2/blind")[0]
    output = env.root / "results" / "campaigns" / "c2" / "blind" / first / "output.md"
    output.unlink()
    output.write_bytes(b"Zeile 1\r\nZeile 2\r\n")
    assert evalround(env, "init", "--id", "r1", "--campaigns", "c2,h1,c1", "--block-size", "3") == 0
    assert evalround(env, "init", "--id", "r1", "--campaigns", "c2") == 2  # never re-created
    base = "evaluation-rounds/r1"
    codes = store.list_dirs(f"{base}/packages")
    # Every answered call exactly once (c1's packages repeat c2's cases and are skipped).
    assert len(codes) == len(fake.scored())
    private = store.read_json(er.private_rel("r1"))
    assert {s["campaign"] for s in private["sources"]} == {"c2", "h1"}
    assert private["skipped_duplicates"] == len(store.list_dirs("campaigns/c1/blind"))
    for source in private["sources"]:
        for name in er.PACKAGE_FILES:
            original = store.read_bytes(
                f"campaigns/{source['campaign']}/blind/{source['code']}/{name}"
            )
            assert store.read_bytes(f"{base}/packages/{source['code']}/{name}") == original
    assert store.read_bytes(f"{base}/packages/{first}/output.md") == b"Zeile 1\r\nZeile 2\r\n"
    # Nothing in the round reveals a model, a campaign or a result.
    assert "campaigns" not in store.read_json(f"{base}/round.json")
    for path in (env.root / "results" / "evaluation-rounds" / "r1").rglob("*"):
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            assert "fake-" not in text and DIGEST_A not in text and "PROVISIONAL" not in text
            assert "campaigns" not in text
    blocks = store.read_json(f"{base}/blocks.json")
    assert sorted(c for b in blocks["blocks"] for c in b["codes"]) == codes
    assert all(len(b["codes"]) <= 3 for b in blocks["blocks"])
    for block in blocks["blocks"]:
        roles = {store.read_json(f"{base}/packages/{c}/info.json")["role"] for c in block["codes"]}
        assert roles == {block["role"]}
    assert blocks["calibration"] == ["K-1", "K-2", "K-3", "K-4"]
    assert store.exists(f"{base}/kalibrierung/K-4/output.md")
    start = store.read_text(f"{base}/codex/REVIEW_START_CODEX.md") or ""
    assert "--skip-git-repo-check" in start and "--sandbox read-only" in start
    assert "private" in start.split("$o = ")[1].splitlines()[0]  # raw answers outside the round

    # Codex answers read-only; its output is taken over by ingest (never overwriting).
    answer = "Block P01\n" + fenced(evaluation(codes[0], "codex"))
    answer += fenced(evaluation(codes[1], "codex"))
    answer += fenced(evaluation(codes[2], "codex", overall=3))  # not rubric-conform
    answer += fenced(evaluation(codes[2], "codex", rationale=""))  # incomplete
    answer += fenced(evaluation("B-unknown", "codex"))
    answer += "```json\n{broken\n```\n"
    out = env.root / "codex.md"
    out.write_text(answer, encoding="utf-8")
    result = er.ingest(store, "r1", "codex", answer)
    assert result["stored"] == codes[:2] and len(result["rejected"]) == 3
    assert result["unparseable_segments"] == 1
    again = er.ingest(store, "r1", "codex", fenced(evaluation(codes[0], "codex", 2)))
    assert again["already_present"] == [codes[0]] and not again["stored"]
    assert store.read_json(er.evaluation_rel("r1", "codex", codes[0]))["overall"] == 75
    # A record that only exists in the spool (results folder failed) is never superseded.
    spooled = env.root / "spool" / "evaluation-rounds" / "r1" / "codex" / "bewertungen"
    spooled.mkdir(parents=True, exist_ok=True)
    (spooled / f"{codes[2]}.json").write_text(
        json.dumps(evaluation(codes[2], "codex")), encoding="utf-8"
    )
    third = er.ingest(store, "r1", "codex", fenced(evaluation(codes[2], "codex", 1)))
    assert third["already_present"] == [codes[2]]
    assert not store.path(er.evaluation_rel("r1", "codex", codes[2])).exists()
    # Nothing is recovered from inside a malformed enclosing value.
    nested = '{"wrapper": INVALID, "example": ' + json.dumps(evaluation(codes[3], "codex")) + "}"
    assert not er.ingest(store, "r1", "codex", nested)["stored"]
    assert evalround(env, "ingest", "--id", "r1", "--evaluator", "codex", "--file", str(out)) == 0
    # Claude writes its files directly; each evaluator sees only its own progress.
    for code in codes:
        store.put(er.evaluation_rel("r1", "claude", code), json.dumps(evaluation(code, "claude")))
    claude = er.progress(store, "r1", "claude")
    assert sum(r["done"] for r in claude if r["block"] != "KALIBRIERUNG") == len(codes)
    codex = er.progress(store, "r1", "codex")
    assert sum(len(r["open"]) for r in codex) == len(codes) - 3 + 4
    assert evalround(env, "status", "--id", "r1") == 0
    own = store.read_text(f"{base}/codex/FORTSCHRITT.md") or ""
    assert "claude" not in own and store.exists(f"{base}/claude/FORTSCHRITT.md")
    # collect: into the campaign that owns the package, where the export finds it.
    collected = er.collect(store, "r1")
    assert len(collected["copied"]) == len(codes) + 3 and not collected["conflicts"]
    assert not er.collect(store, "r1")["copied"]
    hybrid_code = next(s["code"] for s in private["sources"] if s["campaign"] == "h1")
    assert store.exists(f"campaigns/h1/evaluations/claude/{hybrid_code}.json")
    from aidobench.review import export

    client = OllamaClient("http://192.0.2.10:11434", transport=fake)
    gpu_runner = Runner(store, client, store.read_json("campaigns/c2/plan.json"), log=print)
    assert any(a["evaluations"]["claude"] for a in export(gpu_runner)["assessments"])


def test_an_evaluation_round_refuses_incomplete_packages(env: Any) -> None:
    _, store = round_setup(env)
    first = store.list_dirs("campaigns/c2/blind")[0]
    (env.root / "results" / "campaigns" / "c2" / "blind" / first / "output.md").unlink()
    assert evalround(env, "init", "--id", "r1", "--campaigns", "c2,h1") == 2
    assert not store.exists("evaluation-rounds/r1/round.json")


def test_evaluations_without_rationale_or_confidence_never_count() -> None:
    from aidobench.review import valid_evaluation

    assert valid_evaluation(evaluation("B-1", "claude"), "claude", "B-1") == 75
    for change in ({"rationale": ""}, {"rationale": None}, {"confidence": "sicher"}):
        assert valid_evaluation(evaluation("B-1", "claude", **change), "claude", "B-1") is None
    record = evaluation("B-1", "claude")
    del record["confidence"]
    assert valid_evaluation(record, "claude", "B-1") is None


def test_round_intake_never_recovers_records_from_a_malformed_answer(env: Any) -> None:
    from aidobench import evalround as er

    _, store = round_setup(env)
    assert evalround(env, "init", "--id", "r1", "--campaigns", "c2,h1") == 0
    code = store.list_dirs("evaluation-rounds/r1/packages")[0]
    record = json.dumps(evaluation(code, "codex"))
    for text in (
        '{"wrapper": INVALID, "examples": [\n' + record + "\n]}",  # multiline wrapper
        "Bewertung:\n" + record + "\nEnde",  # prose around an unfenced record
        '```json\n{"wrapper": INVALID, "examples": [\n' + record + "\n]}\n```\n",
    ):
        result = er.ingest(store, "r1", "codex", text)
        assert not result["stored"] and result["unparseable_segments"] == 1
    assert er.ingest(store, "r1", "codex", record)["stored"] == [code]  # whole text is fine


def test_round_intake_is_serialized_on_this_computer(env: Any) -> None:
    from aidobench import evalround as er

    _, store = round_setup(env)
    assert evalround(env, "init", "--id", "r1", "--campaigns", "c2,h1") == 0
    code = store.list_dirs("evaluation-rounds/r1/packages")[0]
    held = campaign.runner_lock(name=er.WRITER_LOCK)
    assert held is not None
    try:
        with pytest.raises(ValueError, match="another evaluation intake"):
            er.ingest(store, "r1", "codex", fenced(evaluation(code, "codex")))
        out = env.root / "codex.md"
        out.write_text(fenced(evaluation(code, "codex")), encoding="utf-8")
        assert (
            evalround(env, "ingest", "--id", "r1", "--evaluator", "codex", "--file", str(out)) == 2
        )
        with pytest.raises(ValueError, match="collection"):
            er.collect(store, "r1")  # collection shares the writer lock
        assert evalround(env, "collect", "--id", "r1") == 2
    finally:
        held.close()
    assert not store.exists(er.evaluation_rel("r1", "codex", code))
    assert er.ingest(store, "r1", "codex", fenced(evaluation(code, "codex")))["stored"] == [code]


def test_unindexed_round_records_in_the_spool_are_recovered(tmp_path: Path) -> None:
    spool = tmp_path / "s"
    for rel in (
        "evaluation-rounds/r1/codex/bewertungen/B-1.json",
        "private/evaluation-rounds/r1/codex-ausgaben/P01.md",
        "campaigns/c/blind/B-1/output.md",
    ):
        write_new(spool.joinpath(*rel.split("/")), "{}")
    write_new(spool / "derived" / "evaluation-rounds" / "r1" / "codex" / "FORTSCHRITT.md", "x")
    write_new(spool / "ledger" / ("a" * 64) / "P-E1-csv-export.json", "{}")  # local mirror
    store = ResultStore(tmp_path / "r", spool)
    found = sorted(e["rel"] for e in store.pending())
    assert found == [
        "campaigns/c/blind/B-1/output.md",
        "evaluation-rounds/r1/codex/bewertungen/B-1.json",
        "private/evaluation-rounds/r1/codex-ausgaben/P01.md",
    ]
    assert sorted(store.sync()["copied"]) == found
    assert (
        tmp_path / "r" / "evaluation-rounds" / "r1" / "codex" / "bewertungen" / "B-1.json"
    ).is_file()


def test_two_rounds_never_supersede_a_collected_campaign_evaluation(env: Any) -> None:
    from aidobench import evalround as er

    _, store = round_setup(env)
    for rid in ("r1", "r2"):
        assert evalround(env, "init", "--id", rid, "--campaigns", "c2,h1") == 0
    code = store.list_dirs("evaluation-rounds/r1/packages")[0]
    store.put(er.evaluation_rel("r1", "claude", code), json.dumps(evaluation(code, "claude", 4)))
    store.put(er.evaluation_rel("r2", "claude", code), json.dumps(evaluation(code, "claude", 1)))
    assert er.collect(store, "r1")["copied"] == [f"claude/{code}"]
    assert er.collect(store, "r2")["conflicts"] == [f"claude/{code}"]
    cid = next(
        s["campaign"] for s in store.read_json(er.private_rel("r1"))["sources"] if s["code"] == code
    )
    assert store.read_json(f"campaigns/{cid}/evaluations/claude/{code}.json")["overall"] == 75
