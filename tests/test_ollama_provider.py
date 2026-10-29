"""Ollama as AIDO provider (agents/ollama) - all three roles against a fake server.

No model and no network: ``FakeServer`` stands in for the Ollama HTTP API at the transport
level of ``OllamaClient``. Planner, worker and reviewer run through AIDO's real scheduler,
gate, Git and planning service with temporary repositories.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import pytest

from aido.agents.base import AgentError, PlanRequest, ReviewRequest, WorkerRequest
from aido.agents.capabilities import needs_inline_material, worker_isolation_problem
from aido.agents.ollama import UNREACHABLE
from aido.agents.ollama.adapter import (
    OllamaPlanner,
    OllamaReviewer,
    OllamaWorker,
    contains_secret,
    scrub,
    select_context,
)
from aido.agents.ollama.assessments import (
    binding_local_reviewers,
    import_file,
    load,
    profile_fingerprint,
    recommendations,
)
from aido.agents.ollama.client import (
    OllamaCancelled,
    OllamaClient,
    OllamaUnavailable,
    validate_endpoint,
)
from aido.agents.ollama.edits import EditRejected, apply_edits, path_problem
from aido.config import DEFAULT_OLLAMA_PROFILES, AidoConfig, OllamaConfig
from aido.engine.factory import build_agents
from aido.engine.gate import evaluate_gate
from aido.engine.planning import PlanningService
from aido.engine.scheduler import AgentSet
from aido.models import (
    ErrorCategory,
    Finding,
    ProjectSettings,
    ReviewRecord,
    RunState,
    TaskStatus,
    TestRecord,
    Verdict,
)

from engine_helpers import make_env

DIGEST = "d" * 64
TAG = "local-coder:7b"
VERSION = f"{TAG}@{DIGEST}"
CONFIG = OllamaConfig(endpoint="http://192.168.0.20:11434")
# What a review with the built-in "standard" profile records as observed model.
STANDARD = f"{VERSION}/standard:{profile_fingerprint(DEFAULT_OLLAMA_PROFILES['standard'])}"


class FakeServer:
    """Ollama API at the transport level; answers by output schema."""

    def __init__(self) -> None:
        self.down = False
        self.models = [{"name": TAG, "digest": DIGEST, "size": 1}]
        self.chats: list[dict[str, Any]] = []
        self.review_verdicts = ["approved"]
        self.worker_edits: list[dict[str, Any]] = [
            {"action": "write_file", "path": "feature.py", "content": "VALUE = 1\n"}
        ]
        self.done_reason = "stop"
        self.capabilities = ["completion"]
        self.show_extra: dict[str, Any] = {}

    def __call__(
        self,
        method: str,
        url: str,
        body: bytes | None,
        connect_timeout: float,
        read_timeout: float,
        cancel: threading.Event | None,
    ) -> tuple[int, bytes]:
        if self.down:
            raise OllamaUnavailable("connection refused")
        path = url.split("11434", 1)[1]
        request = json.loads(body) if body else {}
        if path == "/api/tags":
            return 200, json.dumps({"models": self.models}).encode()
        if path == "/api/show":
            return 200, json.dumps({"capabilities": self.capabilities, **self.show_extra}).encode()
        if path == "/api/version":
            return 200, b'{"version": "0.0-fake"}'
        assert path == "/api/chat", path
        self.chats.append(request)
        properties = request["format"]["properties"]
        if "verdict" in properties:
            verdict = self.review_verdicts.pop(0) if self.review_verdicts else "approved"
            findings = (
                []
                if verdict == "approved"
                else [
                    {
                        "severity": "high",
                        "file": "feature.py",
                        "line": 1,
                        "title": "Wert falsch",
                        "explanation": "VALUE muss 2 sein.",
                    }
                ]
            )
            content: dict[str, Any] = {
                "verdict": verdict,
                "summary": "geprüft",
                "findings": findings,
                "requested_checks": [],
                "context_complete": True,
                "missing_context": [],
            }
        elif "edits" in properties:
            content = {"summary": "Datei angelegt", "question": None, "edits": self.worker_edits}
            self.worker_edits = [
                {"action": "replace_text", "path": "feature.py", "old": "1", "new": "2"}
            ]
        else:
            task = {
                "ref": "P1",
                "title": "CSV-Export",
                "description": "Export bauen",
                "acceptance": "Test grün",
                "priority": 1,
                "depends_on": [],
                "relevant_files": [],
                "size": "S",
            }
            content = {
                "summary": "Plan",
                "tasks": [task],
                "risks": [],
                "questions": [],
                "assumptions": [],
            }
        answer = {
            "message": {"content": json.dumps(content), "thinking": ""},
            "done": True,
            "done_reason": self.done_reason,
            "total_duration": 2_000_000_000,
            "eval_count": 20,
            "eval_duration": 1_000_000_000,
        }
        return 200, json.dumps(answer).encode()


def ollama_env(tmp_path: Path, server: FakeServer, **settings: Any) -> Any:
    values = {
        "agent_mode": "real",
        "worker_harness": "ollama",
        "worker_model": TAG,
        "worker_effort": "standard",
        "reviewer_harness": "ollama",
        "reviewer_model": TAG,
        "reviewer_effort": "standard",
        "planner_harness": "ollama",
        "planner_model": TAG,
        "planner_effort": "standard",
        **settings,
    }
    env = make_env(tmp_path, allow_real=True, **values)
    agents = AgentSet(
        worker=OllamaWorker(CONFIG, transport=server),
        reviewer=OllamaReviewer(CONFIG, transport=server),
        planner=OllamaPlanner(CONFIG, transport=server),
    )
    env.orchestrator._agents = lambda _settings: agents  # noqa: SLF001
    return env


def assess(
    data_dir: Path,
    status: str = "PASS",
    levels: tuple[str, ...] = ("easy", "medium", "hard"),
    profile: str = "standard",
) -> None:
    entries = [
        {
            "model_version": VERSION,
            "role": "reviewer",
            "difficulty": level,
            "aido_profile": profile,
            "status": status,
            "cases": 1,
            "objective_passed": 1,
            "evaluations": {"objective": True, "claude": True, "codex": True},
        }
        for level in levels
    ]
    source = data_dir / "assessment-source.json"
    source.write_text(json.dumps({"assessments": entries}), encoding="utf-8")
    import_file(source, data_dir)


# --- end to end through the scheduler -----------------------------------------------------


def test_worker_and_reviewer_run_end_to_end_but_local_approval_is_advisory(
    tmp_path: Path,
) -> None:
    server = FakeServer()
    env = ollama_env(tmp_path, server)
    env.store.create_task(env.project_id, title="Feature", description="feature.py", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    task = env.task("T1")
    assert task.status is TaskStatus.BLOCKED
    assert "advisory" in (task.status_reason or "")
    review = env.store.reviews(task_id=task.id, sha=task.head_sha)[-1]
    assert review.harness == "ollama" and review.observed_model == STANDARD
    assert review.coverage is not None  # the material was inline, coverage recorded
    prompts = [c["messages"][0]["content"] for c in server.chats]
    assert any("VALUE = 1" in p for p in prompts[1:])  # the reviewer saw the worker's change
    assert not task.integrated_sha  # nothing was integrated on an advisory approval
    assert env.store.get_run(run.id).state is not RunState.WAITING_PROVIDER


def test_an_activated_and_assessed_local_reviewer_approves_after_a_correction(
    tmp_path: Path,
) -> None:
    server = FakeServer()
    server.review_verdicts = ["changes_requested", "approved"]
    env = ollama_env(
        tmp_path,
        server,
        ollama_binding_reviews=True,
        ollama_binding_review_models=[VERSION],
    )
    assess(env.orchestrator.data_dir)
    env.store.create_task(env.project_id, title="Feature", description="feature.py", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED
    assert (env.repo / "feature.py").exists() is False  # integration branch, not the checkout
    worker_prompts = [c for c in server.chats if "edits" in c["format"]["properties"]]
    assert (
        len(worker_prompts) == 2
        and "VALUE muss 2 sein" in (worker_prompts[1]["messages"][0]["content"])
    )
    assert env.store.get_run(run.id).state is RunState.COMPLETED


def test_a_provisional_or_incomplete_assessment_never_binds(tmp_path: Path) -> None:
    settings = ProjectSettings(ollama_binding_reviews=True, ollama_binding_review_models=[VERSION])
    bound = {STANDARD}
    assess(tmp_path, status="PROVISIONAL")
    assert binding_local_reviewers(settings, load(tmp_path)) == frozenset()
    assess(tmp_path, levels=("easy", "medium"))  # hard not proven
    assert binding_local_reviewers(settings, load(tmp_path)) == frozenset()
    assess(tmp_path)
    assert binding_local_reviewers(settings, load(tmp_path)) == bound
    # Only for the assessed profile, and only while it keeps its built-in options.
    assess(tmp_path, profile="long")  # assessed for another profile only
    assert binding_local_reviewers(settings, load(tmp_path)) == {
        f"{VERSION}/long:{profile_fingerprint(DEFAULT_OLLAMA_PROFILES['long'])}"
    }
    assess(tmp_path)
    # Malformed evidence is refused on import (no truthy strings, no zero cases).
    bad = {
        "model_version": VERSION,
        "role": "reviewer",
        "difficulty": "easy",
        "aido_profile": "standard",
        "status": "PASS",
        "cases": 0,
        "evaluations": {"objective": "false", "claude": True, "codex": True},
    }
    (tmp_path / "bad.json").write_text(json.dumps({"assessments": [bad]}), encoding="utf-8")
    with pytest.raises(ValueError):
        import_file(tmp_path / "bad.json", tmp_path / "other")
    off = settings.model_copy(update={"ollama_binding_reviews": False})
    assert binding_local_reviewers(off, load(tmp_path)) == frozenset()
    other = settings.model_copy(update={"ollama_binding_review_models": [f"{TAG}@{'e' * 64}"]})
    assert binding_local_reviewers(other, load(tmp_path)) == frozenset()  # other digest
    (tmp_path / "ollama-assessments.json").write_text("{broken", encoding="utf-8")
    assert load(tmp_path) == []
    assert recommendations([], "reviewer") == []


def test_an_unreachable_server_waits_without_retries_and_resumes(tmp_path: Path) -> None:
    server = FakeServer()
    server.down = True
    env = ollama_env(
        tmp_path, server, ollama_binding_reviews=True, ollama_binding_review_models=[VERSION]
    )
    assess(env.orchestrator.data_dir)
    env.store.create_task(env.project_id, title="Feature", description="feature.py", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    state = env.store.get_run(run.id)
    assert state.state is RunState.WAITING_PROVIDER
    first_resume = state.resume_at
    assert env.task("T1").technical_retries == 0
    env.clock.advance(minutes=1, seconds=5)
    env.run_all()
    state = env.store.get_run(run.id)
    assert state.state is RunState.WAITING_PROVIDER and state.resume_at > first_resume
    assert state.resume_at - env.clock.now >= first_resume - env.clock.now  # growing pause
    assert env.task("T1").technical_retries == 0 and not server.chats
    server.down = False
    env.clock.advance(minutes=5)
    env.run_all()
    assert env.task("T1").status is TaskStatus.COMPLETED
    assert len([c for c in server.chats if "edits" in c["format"]["properties"]]) == 1


def test_the_wait_for_the_server_is_bounded(tmp_path: Path) -> None:
    server = FakeServer()
    server.down = True
    env = ollama_env(tmp_path, server)
    env.orchestrator.ollama_max_wait = __import__("datetime").timedelta(minutes=10)
    env.store.create_task(env.project_id, title="Feature", description="x", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    for _ in range(12):
        env.run_all()
        env.clock.advance(minutes=3)
    state = env.store.get_run(run.id)
    assert state.state is RunState.NEEDS_USER and "Höchstwartezeit" in (state.state_reason or "")


def test_the_planner_plans_with_an_overview_through_the_planning_service(
    tmp_path: Path,
) -> None:
    server = FakeServer()
    env = ollama_env(tmp_path, server)
    plan = PlanningService(env.orchestrator).start(env.project_id, "CSV-Export", wait=True)
    assert plan["status"] == "ready", plan
    assert plan["result"]["tasks"][0]["title"] == "CSV-Export"
    prompt = server.chats[-1]["messages"][0]["content"]
    assert "README.md" in prompt  # the overview was inline
    assert server.chats[-1]["options"]["num_ctx"] == 16384


# --- adapter rules ------------------------------------------------------------------------


def _review_request(tmp_path: Path, **change: Any) -> ReviewRequest:
    values: dict[str, Any] = {
        "task_key": "T1",
        "title": "t",
        "description": "d",
        "acceptance": "a",
        "checkout": tmp_path,
        "base_sha": "0" * 40,
        "sha": "1" * 40,
        "diff": "diff",
        "diff_truncated": False,
        "attempt": 1,
        "test_summary": "ok",
        "model": TAG,
        "effort": "standard",
        "can_read_files": False,
        **change,
    }
    return ReviewRequest(**values)


def test_missing_cloud_and_unconfigured_models_need_the_user(tmp_path: Path) -> None:
    server = FakeServer()
    reviewer = OllamaReviewer(CONFIG, transport=server)
    with pytest.raises(AgentError) as missing:
        reviewer.review(_review_request(tmp_path, model="other:1b"))
    assert missing.value.category is ErrorCategory.POLICY_BLOCK
    server.models.append({"name": "big:cloud", "digest": "x", "remote_host": "ollama.com"})
    with pytest.raises(AgentError) as cloud:
        reviewer.review(_review_request(tmp_path, model="big:cloud"))
    assert cloud.value.category is ErrorCategory.POLICY_BLOCK
    with pytest.raises(AgentError) as unconfigured:
        OllamaReviewer(OllamaConfig(), transport=server).review(_review_request(tmp_path))
    assert unconfigured.value.category is ErrorCategory.POLICY_BLOCK
    server.down = True
    with pytest.raises(AgentError) as down:
        reviewer.review(_review_request(tmp_path))
    assert down.value.category is ErrorCategory.NETWORK_ERROR
    assert down.value.detail == UNREACHABLE
    assert not server.chats


def test_cut_off_answers_secrets_and_file_access_are_refused(tmp_path: Path) -> None:
    server = FakeServer()
    reviewer = OllamaReviewer(CONFIG, transport=server)
    server.done_reason = "length"
    with pytest.raises(AgentError) as cut:
        reviewer.review(_review_request(tmp_path))
    assert cut.value.category is ErrorCategory.BAD_OUTPUT
    server.done_reason = "stop"
    token = "ghp_" + "a" * 30
    result = reviewer.review(_review_request(tmp_path, diff=f"+TOKEN = '{token}'"))
    sent = server.chats[-1]["messages"][0]["content"]
    assert token not in sent and "[ENTFERNT]" in sent  # the value never left the computer
    assert result.usage and result.usage["values_removed"] >= 1
    with pytest.raises(AgentError):
        reviewer.review(_review_request(tmp_path, can_read_files=True))
    assert contains_secret("-----BEGIN RSA PRIVATE KEY-----") and not contains_secret("x = 1")
    planner = OllamaPlanner(CONFIG, transport=server)
    with pytest.raises(AgentError):
        planner.plan(PlanRequest(project_name="p", repo=tmp_path, request_text="x"))


def test_profiles_set_context_sampling_and_reasoning() -> None:
    worker = OllamaWorker(CONFIG)
    assert worker.options("standard") == (
        {"num_ctx": 16384, "temperature": 0.2, "top_p": 0.9},
        False,
    )
    assert worker.options("reasoning") == ({"num_ctx": 32768}, True)
    custom = OllamaConfig(
        endpoint="http://10.0.0.5:11434", profiles={"long": {"num_ctx": 65536, "think": True}}
    )
    assert OllamaWorker(custom).options("long") == ({"num_ctx": 65536}, True)
    with pytest.raises(ValueError, match="unknown Ollama profile"):
        OllamaConfig(profiles={"turbo": {"num_ctx": 4096}})


def test_the_worker_sees_named_files_first_and_never_hidden_ones(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("SECRET=1", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("x", encoding="utf-8")
    (tmp_path / "big.py").write_text("x" * 5000, encoding="utf-8")
    (tmp_path / "named.py").write_text("y = 1\n" * 300, encoding="utf-8")
    (tmp_path / "small.py").write_text("z = 1\n", encoding="utf-8")
    chosen, left_out, files = select_context(tmp_path, "Bitte named.py anpassen", 4000)
    names = [p for p, _ in chosen]
    assert names[0] == "named.py" and "small.py" in names and "big.py" in left_out
    assert all(not p.startswith(".") for p, _ in files)


# --- edit protocol ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "../x.py",
        "/abs.py",
        "C:/x.py",
        "a\\b.py",
        ".git/config",
        "src/.env",
        ".github/workflows/x.yml",
        "a/./b.py",
        "nul.txt",
        "file.py:stream",
        "key.pem",
        "secrets/x.py",
        "trailing.py.",
        "",
    ],
)
def test_unsafe_paths_are_refused(path: str) -> None:
    assert path_problem(path) is not None


def test_edits_are_all_checked_before_anything_is_written(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_bytes(b"one\r\ntwo\r\n")
    good = {"action": "replace_text", "path": "a.py", "old": "two", "new": "three"}
    with pytest.raises(EditRejected) as unsafe:
        apply_edits(
            {"edits": [good, {"action": "write_file", "path": "../x", "content": ""}]}, tmp_path
        )
    assert unsafe.value.unsafe
    assert (tmp_path / "a.py").read_bytes() == b"one\r\ntwo\r\n"  # nothing written
    with pytest.raises(EditRejected) as unusable:
        apply_edits({"edits": [{**good, "old": "missing"}]}, tmp_path)
    assert not unusable.value.unsafe
    outcome = apply_edits(
        {"edits": [good, {"action": "write_file", "path": "pkg/new.py", "content": "n\n"}]},
        tmp_path,
    )
    assert outcome.written == ["a.py", "pkg/new.py"]
    assert (tmp_path / "a.py").read_bytes() == b"one\r\nthree\r\n"  # line endings kept


def test_a_link_cannot_redirect_an_edit(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    try:
        (work / "link").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks are not available here")
    with pytest.raises(EditRejected) as rejected:
        apply_edits(
            {"edits": [{"action": "write_file", "path": "link/x.py", "content": "x"}]}, work
        )
    assert rejected.value.unsafe and not (outside / "x.py").exists()


def test_an_unsafe_worker_answer_writes_nothing(tmp_path: Path) -> None:
    server = FakeServer()
    server.worker_edits = [{"action": "write_file", "path": "../escape.py", "content": "x"}]
    request = WorkerRequest(
        task_key="T1",
        title="t",
        description="d",
        acceptance="a",
        worktree=tmp_path,
        branch="b",
        attempt=1,
        kind="implement",
        model=TAG,
        effort="standard",
    )
    with pytest.raises(AgentError) as failed:
        OllamaWorker(CONFIG, transport=server).implement(request)
    assert failed.value.category is ErrorCategory.BAD_OUTPUT
    assert not (tmp_path.parent / "escape.py").exists()


# --- configuration, capabilities, gate ----------------------------------------------------


def test_the_endpoint_is_validated_and_only_local_http_is_allowed() -> None:
    assert validate_endpoint("http://192.168.178.5:11434/") == "http://192.168.178.5:11434"
    assert validate_endpoint("http://gpu-pc:11434") == "http://gpu-pc:11434"
    for bad in (
        "http://8.8.8.8:11434",
        "http://ollama.example.com:11434",
        "http://u:p@10.0.0.1:11434",
        "http://10.0.0.1:11434/api",
        "ftp://10.0.0.1",
        "http://10.0.0.1:11434?x=1",
    ):
        with pytest.raises(ValueError):
            validate_endpoint(bad)
    assert validate_endpoint("https://ollama.example.com") == "https://ollama.example.com"
    with pytest.raises(ValueError):
        AidoConfig(ollama={"endpoint": "http://8.8.8.8:11434"})
    assert AidoConfig().ollama.endpoint == ""


def test_settings_require_a_chosen_local_model_and_valid_versions() -> None:
    with pytest.raises(ValueError, match="no automatic choice"):
        ProjectSettings(worker_harness="ollama", worker_model="auto", worker_effort="standard")
    with pytest.raises(ValueError):
        ProjectSettings(worker_harness="ollama", worker_model=TAG, worker_effort="high")
    with pytest.raises(ValueError):
        ProjectSettings(ollama_binding_review_models=["model-without-digest"])
    settings = ProjectSettings(
        reviewer_harness="ollama", reviewer_model=TAG, reviewer_effort="reasoning"
    )
    assert settings.reviewer_harness == "ollama"


def test_capabilities_always_inline_material_for_local_models() -> None:
    assert needs_inline_material("ollama", "none") and needs_inline_material("ollama", "sandbox")
    assert not needs_inline_material("claude-code", "none")
    assert worker_isolation_problem("ollama", "sandbox") is None


def test_the_factory_builds_ollama_adapters_with_the_configuration() -> None:
    settings = ProjectSettings(
        agent_mode="real",
        worker_harness="ollama",
        worker_model=TAG,
        worker_effort="long",
        reviewer_harness="codex-cli",
        planner_harness="ollama",
        planner_model=TAG,
        planner_effort="standard",
    )
    agents = build_agents(settings, True, CONFIG)
    assert isinstance(agents.worker, OllamaWorker) and agents.worker.config is CONFIG
    assert agents.reviewer.harness == "codex-cli"
    assert isinstance(agents.planner, OllamaPlanner)


def _records(verdict: Verdict, findings: list[Finding] | None = None) -> tuple[Any, Any]:
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    sha = "a" * 40
    test = TestRecord(
        "t", "task", "run", sha, "python-unittest", ["x"], "passed", 0, None, now, now
    )
    review = ReviewRecord(
        "r",
        "task",
        "run",
        1,
        "reviewer",
        "ollama",
        TAG,
        STANDARD,
        "standard",
        None,
        sha,
        verdict,
        "s",
        findings or [],
        "single-review",
        1,
        now,
        context_complete=True,
        coverage={"complete": True, "files": [], "missing": []},
    )
    return test, review


def test_the_gate_treats_local_reviews_as_advisory_unless_bound() -> None:
    test, review = _records(Verdict.APPROVED)
    common = {
        "sha": "a" * 40,
        "branch_tip": "a" * 40,
        "test_command_id": "python-unittest",
        "tests": [test],
        "reviews": [review],
        "required_roles": ("reviewer",),
        "agent_mode": "real",
        "settings_version": 1,
    }
    advisory = evaluate_gate(**common)
    assert advisory.outcome == "blocked" and "advisory" in advisory.reasons[0]
    bound = evaluate_gate(**common, binding_local_reviewers=frozenset({STANDARD}))
    other_profile = evaluate_gate(
        **common, binding_local_reviewers=frozenset({STANDARD.replace("standard", "reasoning")})
    )
    assert other_profile.outcome == "blocked" and "advisory" in other_profile.reasons[0]
    assert bound.outcome in ("approved", "blocked")
    if bound.outcome == "blocked":  # only for a coverage reason, never for "advisory"
        assert "advisory" not in bound.reasons[0]
    _, objection = _records(
        Verdict.CHANGES_REQUESTED, [Finding(severity="high", file="a.py", title="bug")]
    )
    rejected = evaluate_gate(**{**common, "reviews": [objection]})
    assert rejected.outcome == "changes_requested"  # objections always count
    mock = evaluate_gate(**{**common, "agent_mode": "mock"})
    assert mock.outcome == "blocked" and "not accepted" in mock.reasons[0]


def test_the_client_reads_server_errors_without_crashing() -> None:
    def transport(*args: Any) -> tuple[int, bytes]:
        return 404, b'{"error": "model \\"x\\" not found, try pulling it first"}'

    from aido.agents.ollama.client import OllamaModelMissing

    with pytest.raises(OllamaModelMissing):
        OllamaClient("http://10.0.0.2:11434", transport=transport).show("x")


def test_cloud_aliases_secrets_and_numeric_hosts_are_refused(tmp_path: Path) -> None:
    server = FakeServer()
    server.show_extra = {"remote_host": "https://ollama.com", "remote_model": "big"}
    with pytest.raises(AgentError) as cloud:
        OllamaReviewer(CONFIG, transport=server).review(_review_request(tmp_path))
    assert cloud.value.category is ErrorCategory.POLICY_BLOCK and not server.chats
    for text in (
        'DB_PASSWORD="ordinary-private-password"',
        "postgres://app:hunter2secret@db.local/app",
        "API_KEY=abcdefghijk123",
    ):
        assert contains_secret(text), text
    assert not contains_secret("password = $DB_PASSWORD")
    for bad in ("http://134744072:11434", "http://0x8080808:11434", "http://-x:11434"):
        with pytest.raises(ValueError):
            validate_endpoint(bad)
    assert path_problem("src/secrets/credentials.json") is not None
    assert path_problem("app/credentials/x.py") is not None


def test_reasoning_is_only_sent_to_models_that_have_it() -> None:
    from aido.agents.ollama.adapter import model_think

    assert model_think("m:1b", ["completion"], True) is None
    assert model_think("m:1b", ["thinking"], False) is False
    assert model_think("gpt-oss:20b", ["thinking"], True) == "high"
    assert model_think("gpt-oss:20b", ["thinking"], False) == "low"


def test_a_failed_write_undoes_every_change(tmp_path: Path) -> None:
    (tmp_path / "keep.py").write_text("old\n", encoding="utf-8")
    edits = [
        {"action": "write_file", "path": "keep.py", "content": "new\n"},
        {"action": "write_file", "path": "pkg", "content": "x"},
        {"action": "write_file", "path": "pkg/file.py", "content": "y"},
    ]
    with pytest.raises(EditRejected):
        apply_edits({"edits": edits}, tmp_path)
    assert (tmp_path / "keep.py").read_text(encoding="utf-8") == "old\n"
    assert not (tmp_path / "pkg").exists()


def test_the_worker_context_never_follows_a_junction(tmp_path: Path) -> None:
    import subprocess
    import sys

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "leak.py").write_text("SECRET_VALUE = 1\n", encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    (work / "main.py").write_text("x = 1\n", encoding="utf-8")
    if sys.platform != "win32":
        pytest.skip("junctions exist on Windows only")
    made = subprocess.run(  # noqa: S603 - fixed argv
        ["cmd", "/c", "mklink", "/J", str(work / "bridge"), str(outside)],  # noqa: S607
        capture_output=True,
        check=False,
    )
    if made.returncode != 0:
        pytest.skip("cannot create a junction here")
    chosen, _, files = select_context(work, "leak.py bridge", 100_000)
    assert [p for p, _ in files] == ["main.py"]
    assert all("leak" not in p for p, _ in chosen)


def test_a_review_with_changed_options_never_binds_even_after_restoring_them(
    tmp_path: Path,
) -> None:
    server = FakeServer()
    changed = OllamaConfig(
        endpoint="http://192.168.0.20:11434", profiles={"standard": {"num_ctx": 2048}}
    )
    result = OllamaReviewer(changed, transport=server).review(_review_request(tmp_path))
    assert result.observed_model != STANDARD and result.observed_model.startswith(VERSION)
    assess(tmp_path)
    settings = ProjectSettings(ollama_binding_reviews=True, ollama_binding_review_models=[VERSION])
    assert result.observed_model not in binding_local_reviewers(settings, load(tmp_path))
    normal = OllamaReviewer(CONFIG, transport=server).review(_review_request(tmp_path))
    assert normal.observed_model == STANDARD


def test_contradictory_pass_evidence_is_refused(tmp_path: Path) -> None:
    entry = {
        "model_version": VERSION,
        "role": "reviewer",
        "difficulty": "easy",
        "aido_profile": "standard",
        "status": "PASS",
        "cases": 1,
        "objective_passed": 0,
        "evaluations": {"objective": True, "claude": True, "codex": True},
    }
    (tmp_path / "a.json").write_text(json.dumps({"assessments": [entry]}), encoding="utf-8")
    with pytest.raises(ValueError, match="objectively passed"):
        import_file(tmp_path / "a.json", tmp_path / "d")


def test_unwritable_content_and_folder_conversions_change_nothing(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("old\n", encoding="utf-8")
    (tmp_path / "pkg").write_text("file\n", encoding="utf-8")
    surrogate = [
        {"action": "write_file", "path": "a.py", "content": "new\n"},
        {"action": "write_file", "path": "b.py", "content": "bad \ud800"},
    ]
    with pytest.raises(EditRejected):
        apply_edits({"edits": surrogate}, tmp_path)
    conversion = [
        {"action": "delete_file", "path": "pkg"},
        {"action": "write_file", "path": "pkg/file.py", "content": "x\n"},
    ]
    with pytest.raises(EditRejected):
        apply_edits({"edits": conversion}, tmp_path)
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "old\n"
    assert (tmp_path / "pkg").read_text(encoding="utf-8") == "file\n"
    assert not (tmp_path / "b.py").exists()


def test_one_deadline_covers_model_check_and_the_request(tmp_path: Path) -> None:
    import time as _time

    server = FakeServer()
    slow_calls: list[float] = []

    def slow(method: str, url: str, body: Any, connect: float, read: float, cancel: Any) -> Any:
        slow_calls.append(read)
        if url.endswith("/api/tags"):
            _time.sleep(1.2)
        return server(method, url, body, connect, read, cancel)

    request = _review_request(tmp_path, timeout_seconds=2.0)
    OllamaReviewer(CONFIG, transport=slow).review(request)
    assert slow_calls[-1] < 1.0  # the chat got only what was left of the 2 s


def test_shell_style_and_crlf_credential_lines_are_refused() -> None:
    assert contains_secret("export DB_PASSWORD=ordinary-private-password;")
    assert contains_secret("DB_PASSWORD=ordinary-private-password\r\nX=1")
    assert not contains_secret("password = ${X};")


def test_a_slow_connection_cannot_extend_the_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    import http.client
    import time as _time

    from aido.agents.ollama.client import OllamaTimeout, http_transport

    def slow_connect(self: Any) -> None:
        _time.sleep(3.0)  # e.g. slow name resolution; nothing may be sent afterwards

    sent: list[bool] = []
    monkeypatch.setattr(http.client.HTTPConnection, "connect", slow_connect)
    monkeypatch.setattr(http.client.HTTPConnection, "request", lambda *a, **k: sent.append(True))
    started = _time.monotonic()
    with pytest.raises(OllamaTimeout):
        http_transport("POST", "http://10.0.0.9:11434/api/chat", b"{}", 5, 1.0, None)
    assert _time.monotonic() - started < 2.5 and not sent
    _time.sleep(1.2)
    assert not sent  # the abandoned worker did not send after the deadline


def test_importing_assessments_respects_update_coordination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typer.testing import CliRunner

    from aido.cli import app
    from aido.updater.launcher import CoordinationError, DataGate

    monkeypatch.setenv("AIDO_HOME", str(tmp_path / "home"))
    assess(tmp_path)
    source = tmp_path / "assessment-source.json"

    def blocked(self: Any, **_: Any) -> Any:
        raise CoordinationError("Ein AIDO-Update läuft. Änderungen sind gesperrt.")

    monkeypatch.setattr(DataGate, "operation", blocked)
    result = CliRunner().invoke(app, ["ollama", "import-assessments", str(source)])
    assert result.exit_code == 1 and "gesperrt" in result.output
    assert not (tmp_path / "home" / "ollama-assessments.json").exists()


def test_shell_separators_and_inline_assignments_are_refused() -> None:
    assert contains_secret("export DB_PASSWORD=ordinary-private-password && python app.py")
    assert contains_secret("DB_PASSWORD=ordinary-private-password python app.py")
    assert contains_secret("API_TOKEN=abcdefgh123 | tee log")
    assert not contains_secret("export DB_PASSWORD=$DB_PASSWORD")
    assert scrub("api_key = default_key_value or other")[0] == "api_key = [ENTFERNT]"


def test_a_cancelled_request_never_sends_after_returning(monkeypatch: pytest.MonkeyPatch) -> None:
    import http.client
    import time as _time

    from aido.agents.ollama.client import http_transport

    release = threading.Event()
    sent: list[bool] = []

    def pending_connect(self: Any) -> None:
        release.wait(5)  # connection completes only after the caller gave up

    monkeypatch.setattr(http.client.HTTPConnection, "connect", pending_connect)
    monkeypatch.setattr(http.client.HTTPConnection, "request", lambda *a, **k: sent.append(True))
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(OllamaCancelled):
        http_transport("POST", "http://10.0.0.9:11434/api/chat", b"{}", 5, 30, cancel)
    release.set()
    _time.sleep(0.5)
    assert not sent


def test_windows_set_assignments_are_refused_but_keyword_arguments_are_not() -> None:
    assert contains_secret('set "DB_PASSWORD=ordinary-private-password"')
    assert contains_secret('set "DB_PASSWORD=ordinary-private-password" && python app.py')
    assert contains_secret("set db_password=ordinary-private-password")
    assert not contains_secret('set "DB_PASSWORD=%DB_PASSWORD%"')
    # Code that reads a value loses the rest of the line in the prompt - never refused.
    assert scrub("client = Client(api_key=settings.api_key)")[0] == (
        "client = Client(api_key=[ENTFERNT]"
    )
    # A keyword argument may lose its value in the prompt, but is never refused.
    assert scrub("connect(password=password_value)")[0] == "connect(password=[ENTFERNT]"
    assert not contains_secret("API_KEY=%API_KEY%")


def test_a_closed_connection_is_never_reopened_to_send(monkeypatch: pytest.MonkeyPatch) -> None:
    import http.client
    import socket as _socket

    from aido.agents.ollama.client import OllamaError, http_transport

    reconnects: list[bool] = []

    def connect(self: Any) -> None:
        if getattr(self, "_connected_once", False):
            reconnects.append(True)
        self._connected_once = True
        self.sock = _socket.socket()  # never connected; closed by the caller

    def slow_settimeout(*_: Any) -> None:
        cancel.set()  # the caller gives up right before the request is sent
        import time as _time

        _time.sleep(0.6)

    cancel = threading.Event()
    monkeypatch.setattr(http.client.HTTPConnection, "connect", connect)
    monkeypatch.setattr(_socket.socket, "settimeout", slow_settimeout)
    with pytest.raises(OllamaError):
        http_transport("POST", "http://10.0.0.9:11434/api/chat", b"{}", 5, 30, cancel)
    import time as _time

    _time.sleep(1.0)
    assert not reconnects


def test_every_assignment_form_loses_its_value_before_sending(tmp_path: Path) -> None:
    secret = "ordinary-private-password"  # noqa: S105 - synthetic test value
    forms = [
        f'@set "DB_PASSWORD={secret}" && python app.py',
        f"db_password={secret} python app.py",
        f"(DB_PASSWORD={secret} python app.py)",
        f"export DB_PASSWORD={secret};",
        f'DB_PASSWORD="{secret}"',
        f"password: {secret}",
        f"postgres://app:{secret}@db.local/app",
        f"set db_password={secret}",
        f"-----BEGIN RSA PRIVATE KEY-----\n{secret}\n-----END RSA PRIVATE KEY-----",
    ]
    for form in forms:
        cleaned, removed = scrub(form)
        assert secret not in cleaned and removed >= 1, form
    server = FakeServer()
    OllamaReviewer(CONFIG, transport=server).review(
        _review_request(tmp_path, diff="\n".join(f"+{f}" for f in forms))
    )
    assert secret not in server.chats[-1]["messages"][0]["content"]
    for reference in (
        "export DB_PASSWORD=$DB_PASSWORD",
        'set "DB_PASSWORD=%DB_PASSWORD%"',
        "password: ${DB_PASSWORD}",
        "tokens_per_second = round(x, 1)",
        "max_tokens = 100",
    ):
        assert scrub(reference) == (reference, 0), reference


def test_no_fragment_of_a_value_reaches_the_server(tmp_path: Path) -> None:
    pieces = ["quokka", "zebrafish", "lantern", "marmalade", "second-private-pw"]
    forms = [
        "DB_PASSWORD=quokka.zebrafish.lantern.marmalade python app.py",
        '@set "DB_PASSWORD=quokka.zebrafish.lantern.marmalade"',
        "password: |\n  quokka zebrafish lantern marmalade\nnext: 1",
        'DB_PASSWORD="first\\"second-private-pw"',
        "password: quokka zebrafish lantern marmalade",
        'PASSWORD = (\n    "quokka zebrafish"\n)',
        'token = """\nquokka lantern marmalade\n"""',
        'password = \\\n   "quokka marmalade"',
    ]
    server = FakeServer()
    result = OllamaReviewer(CONFIG, transport=server).review(
        _review_request(tmp_path, diff="\n".join(forms))
    )
    sent = server.chats[-1]["messages"][0]["content"]
    for piece in pieces:
        assert piece not in sent, piece
    assert result.usage and result.usage["values_removed"] >= len(forms)
    assert "next: 1" in sent  # what follows a YAML block stays


def test_review_8_forms_lose_every_fragment_inside_a_real_diff(tmp_path: Path) -> None:
    fragments = ["quokkapw1", "zebrafishpw2", "lanternpw3", "marmaladepw4", "otterpw5"]
    diff = "\n".join(
        [
            "diff --git a/config.yaml b/config.yaml",
            "--- a/config.yaml",
            "+++ b/config.yaml",
            "@@ -1,2 +1,9 @@",
            "+DB_PWD=quokkapw1",
            "+API_KEY_PROD=zebrafishpw2",
            "+password:",
            "+  lanternpw3",
            "+db_secret: |",
            "+  marmaladepw4",
            "+next: 1",
            '+PASSWORD = ("first"',
            '+    "otterpw5")',
            " unchanged: true",
        ]
    )
    server = FakeServer()
    OllamaReviewer(CONFIG, transport=server).review(_review_request(tmp_path, diff=diff))
    sent = server.chats[-1]["messages"][0]["content"]
    for fragment in fragments:
        assert fragment not in sent, fragment
    assert "+next: 1" in sent and "unchanged: true" in sent


def test_metric_and_file_names_are_not_treated_as_credentials() -> None:
    for line in (
        "tokens_per_second = 3",
        "max_tokens = 4",
        "PASSWORD_FILE = '/run/secrets/db'",
        "token_limit: 100",
        "prompt_tokens: 12",
    ):
        assert scrub(line) == (line, 0), line


def test_review_9_and_further_forms_lose_every_fragment(tmp_path: Path) -> None:
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJzeW50aGV0aWMifQ.c3ludGhldGljc2ln"
    lines = [
        f"+ID_TOKEN={jwt}",
        "+PASSWORD_RESET_TOKEN=resetpw11",
        '+password = r"""rawpw12',
        '+rawpw13"""',
        '+$DB_PASSWORD = @"',
        "+herepw14",
        '+"@',
        "+db_password: # production",
        "+  commentpw15",
        "+ENV DB_PASSWORD dockerpw16",
        "+mysql --password clipw17 -h db",
        "+Connect-Db -Password pspw18",
        "+machine h login me password netrcpw19",
        '+var token = @"cspw20',
        '+cspw21";',
        "+next: 1",
    ]
    server = FakeServer()
    OllamaReviewer(CONFIG, transport=server).review(
        _review_request(tmp_path, diff="\n".join(["@@ -0,0 +1,16 @@", *lines]))
    )
    sent = server.chats[-1]["messages"][0]["content"]
    for secret in [jwt, *(f"pw{n}" for n in range(11, 22))]:
        assert secret not in sent, secret
    assert "+next: 1" in sent
    for keep in (
        'parser.add_argument("--password", help="db password")',
        "Der Nutzer gibt sein password ein.",
        "--max-tokens 100",
        "TOKEN_LIMIT = 9",
    ):
        assert scrub(keep) == (keep, 0), keep


def test_review_10_forms_lose_every_fragment(tmp_path: Path) -> None:
    lines = [
        '+API_KEYS = ["pluralpw31", "pluralpw32"]',
        '+PASSWORDS = ["pluralpw33"]',
        '+secrets: {db: "pluralpw34"}',
        '+var token = @"first ""quoted"" verbpw35',
        '+verbpw36";',
        '+config["password"] = "indexpw37"',
        '+config["password"] = """indexpw38',
        '+indexpw39"""',
        "+default login alice password netrcpw40",
        '+os.environ.setdefault("API_KEY", "kvpw41")',
        '+:password => "rocketpw42"',
        '+password := "gopw43"',
        "+next: 1",
    ]
    server = FakeServer()
    OllamaReviewer(CONFIG, transport=server).review(
        _review_request(tmp_path, diff="\n".join(["@@ -0,0 +1,13 @@", *lines]))
    )
    sent = server.chats[-1]["messages"][0]["content"]
    for number in range(31, 44):
        assert f"pw{number}" not in sent, number
    assert "+next: 1" in sent
    for keep in ("if password == other:", "max_tokens = 100", "prompt_tokens: 12"):
        assert scrub(keep) == (keep, 0), keep


def test_review_11_forms_lose_every_fragment(tmp_path: Path) -> None:
    lines = [
        '+ACCESS_TOKENS = ["tokpw51"]',
        '+auth_tokens: {alice: "tokpw52"}',
        '+config["password" ] = "idxpw53"',
        '+config[ "password" ] = """idxpw54',
        '+idxpw55"""',
        "+default login alice account app password netpw56",
        "+machine h password netpw57 login bob",
        "+max_tokens = 100",
    ]
    server = FakeServer()
    OllamaReviewer(CONFIG, transport=server).review(
        _review_request(tmp_path, diff="\n".join(["@@ -0,0 +1,8 @@", *lines]))
    )
    sent = server.chats[-1]["messages"][0]["content"]
    for number in range(51, 58):
        assert f"pw{number}" not in sent, number
    assert "+max_tokens = 100" in sent


def test_review_12_forms_lose_every_fragment(tmp_path: Path) -> None:
    lines = [
        '+MAX_TOKENS_API_KEY = "metricpw61"',
        "+password: &db_password",
        "+  anchorpw62",
        "+db_secret: !!str |",
        "+  tagpw63",
        "+<server><id>repo</id><password>xmlpw64</password></server>",
        "+<password>",
        "+  xmlpw65",
        "+</password>",
        '+<add key="ClearTextPassword" value="nugetpw66" />',
        '+<apiToken value="attrpw67">x</apiToken>',
        '+<passwordPolicy minLength="8"/>',
        "+next: 1",
    ]
    server = FakeServer()
    OllamaReviewer(CONFIG, transport=server).review(
        _review_request(tmp_path, diff="\n".join(["@@ -0,0 +1,13 @@", *lines]))
    )
    sent = server.chats[-1]["messages"][0]["content"]
    for number in range(61, 68):
        assert f"pw{number}" not in sent, number
    assert '+<passwordPolicy minLength="8"/>' in sent and "+next: 1" in sent


def test_review_13_forms_lose_every_fragment(tmp_path: Path) -> None:
    lines = [
        '+password: &db_password "first',
        '+  quotedpw71"',
        '+db_secret: !!str "first',
        '+  taggedpw72"',
        '+<add value="reorderpw73" key="ClearTextPassword" />',
        "+<add",
        '+  key="ClearTextPassword"',
        '+  value="multipw74" />',
        "+<password",
        '+  xmlns="urn:config">',
        "+splitpw75",
        "+</password>",
        "+const t: Promise<AccessToken> = load();",
        "+next: 1",
    ]
    server = FakeServer()
    OllamaReviewer(CONFIG, transport=server).review(
        _review_request(tmp_path, diff="\n".join(["@@ -0,0 +1,14 @@", *lines]))
    )
    sent = server.chats[-1]["messages"][0]["content"]
    for number in range(71, 76):
        assert f"pw{number}" not in sent, number
    assert "+const t: Promise<AccessToken> = load();" in sent and "+next: 1" in sent


def test_review_14_forms_lose_every_fragment(tmp_path: Path) -> None:
    lines = [
        '+<add key="ClearTextPassword" value="first>gtpw81" />',
        "+<root>text<password>mixedpw82</password></root>",
        '+<property name="password">',
        "+  <value>springpw83</value>",
        "+</property>",
        "+password: &db_password 'it''s",
        "+  aposp84'",
        "+const t: Promise<AccessToken> = load();",
        "+<password>",
        "+  excerptpw85",
    ]
    server = FakeServer()
    OllamaReviewer(CONFIG, transport=server).review(
        _review_request(tmp_path, diff="\n".join(["@@ -0,0 +1,10 @@", *lines]))
    )
    sent = server.chats[-1]["messages"][0]["content"]
    for secret in ("gtpw81", "mixedpw82", "springpw83", "aposp84", "excerptpw85"):
        assert secret not in sent, secret
    assert "+const t: Promise<AccessToken> = load();" in sent
    assert scrub("SELECT 'it''s' FROM t;") == ("SELECT 'it''s' FROM t;", 0)
