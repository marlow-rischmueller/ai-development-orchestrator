# ruff: noqa: F811 - the fixtures imported from test_wsb_sandbox are used as parameters
"""Minimal answer driver (``aidobench.wsbdriver``) with synthetic answers only.

No sandbox is started (fake launcher), no model is called, no stored worker answer is read
or executed, and the synthetic answers are never executed either: the fake guest only looks
for a marker in the staged copy and writes a result like the real guest runner would.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from aido.sandbox import wsb, wsb_pilot
from aido.sandbox.wsb import WsbError
from aidobench import wsbdriver
from aidobench.wsbdriver import DriverHalt, ManifestError
from test_wsb_sandbox import (  # noqa: F401 - fixtures env, root are used by name
    SETTINGS,
    Clock,
    FakeGuestProcess,
    FakeLauncher,
    _junction,
    env,
    root,
)

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows Sandbox is Windows-only")

TASK = "W-E1-slugify"
OK_MARKER = "# SYNTHETIC-PASS"
APPROVAL = {"by": "test", "date": "2026-11-03", "scope": "synthetic fixtures only"}
# A fixed release identity for the synthetic series; the real check is tested on its own.
IDENTITY = {"git_sha": "a" * 40, "digest": "b" * 64, "files": 1, "python": "3.13.0"}
RELEASE = {k: IDENTITY[k] for k in ("git_sha", "digest", "python")}


def _answer(marker: str = OK_MARKER) -> bytes:
    edits = [
        {
            "action": "write_file",
            "path": "minitask/synthetic_note.py",
            "content": f"{marker}\nVALUE = 1\n",
        }
    ]
    return json.dumps({"edits": edits, "question": None}).encode("utf-8")


def _ref(name: str, data: bytes, entry: str, model: str = "synthetic-model:1b") -> dict:
    return {
        "entry": entry,
        "campaign": "synthetic-20261103",
        "task_id": TASK,
        "model": model,
        "model_digest": "",
        "answer_file": name,
        "answer_sha256": hashlib.sha256(data).hexdigest(),
    }


@pytest.fixture(autouse=True)
def _repo_elsewhere(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The driver forbids the repository as pilot root; pytest's short temp folder may lie
    inside the repository here, so the check gets a stand-in (tested separately below)."""
    monkeypatch.setattr(wsb_pilot, "REPO", tmp_path / "repo-stand-in")


VOLUME_GUID = "\\\\?\\volume{00000000-0000-0000-0000-00000000a1d0}\\"


def fake_volume(root: Path, monkeypatch: pytest.MonkeyPatch, **facts) -> dict:
    """An approved output volume spec whose facts are simulated (no VHDX in tests)."""
    out = root.parent / wsb.OUTPUT_ROOT_NAME
    out.mkdir(exist_ok=True)
    spec = {
        "root": str(out),
        "volume_guid": VOLUME_GUID,
        "serial": "0000a1d0",
        "label": "AIDO-WSB-OUT",
        "max_volume_bytes": 1024**3,
        "min_free_bytes": 64 * 1024**2,
    }
    values = {
        "drive_type": wsb.DRIVE_FIXED,
        "bus_type": wsb.BUS_FILE_BACKED_VIRTUAL,
        "file_system": "NTFS",
        "label": "AIDO-WSB-OUT",
        "serial": "0000a1d0",
        "volume_guid": VOLUME_GUID,
        "total_bytes": 1024**3 - 4096,
        "free_bytes": 900 * 1024**2,
        "device": wsb.VIRTUAL_DISK_DEVICE,
        **facts,
    }
    monkeypatch.setattr(wsb, "_volume_facts", lambda drive: wsb.VolumeFacts(**values))
    (root / wsb.OUTPUT_VOLUME_FILE).write_text(json.dumps(spec), "utf-8")
    return spec


@pytest.fixture
def setup(root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Pilot root with a tools manifest and an approved (simulated) output volume, an answer
    folder with two synthetic answers."""
    (root / "tools" / "python.txt").write_text("stand-in", "utf-8")
    digest = wsb_pilot.tree_digest(root / "tools")
    (root / "tools-manifest.json").write_text(json.dumps({"digest": digest}), "utf-8")
    volume = wsbdriver.output_volume_digest(fake_volume(root, monkeypatch))
    answers = tmp_path / "answers"
    answers.mkdir()
    good, bad = _answer(), _answer("# SYNTHETIC-FAIL")
    (answers / "a1.md").write_bytes(good)
    (answers / "a2.md").write_bytes(bad)
    manifest = {
        "schema": 1,
        "approval": APPROVAL,
        "expected_hidden_total": {TASK: 3},  # the fake guest reports 3 tests
        "release": {**RELEASE, "tools_digest": digest, "output_volume": volume},  # WSB18-1/3
        "answers": [_ref("a1.md", good, "e1"), _ref("a2.md", bad, "e2", "other-model:2b")],
    }
    journal = wsbdriver.Journal(tmp_path / "journal.jsonl")
    return root, answers, manifest, journal


class GuestLauncher(FakeLauncher):
    """Fake guest that never executes the staged code: it reads job.json, looks for the
    marker in the staged copy and writes a guest result like ``wsb_guest`` does."""

    def __init__(self, *, forge: bool = False, tamper: bool = False, **kwargs) -> None:
        super().__init__(**kwargs)
        self.forge, self.tamper = forge, tamper
        self.jobs: list[dict] = []
        self._ran: set[str] = set()

    def running(self, handle):
        staged = self.staged
        if staged is not None and staged.run_id not in self._ran:
            self._ran.add(staged.run_id)
            job = json.loads((staged.input_dir / "job.json").read_text("utf-8"))
            self.jobs.append(job)
            note = staged.input_dir / "project" / "minitask" / "synthetic_note.py"
            passed = self.forge or (note.is_file() and OK_MARKER in note.read_text("utf-8"))
            tail = "3 passed in 0.10s" if passed else "1 failed, 2 passed in 0.10s"
            result = {
                "schema": 1,
                "run_id": job["run_id"],
                "pytest": {
                    "status": "passed" if passed else "failed",
                    "exit_code": 0 if passed else 1,
                    "timed_out": False,
                    "seconds": 0.1,
                    "output_tail": tail,
                },
                "stale_markers": [],
            }
            (staged.output_dir / "result.json").write_text(json.dumps(result), "utf-8")
            (staged.output_dir / "done").write_text("done", "utf-8")
            if self.tamper:  # stands in for a broken read-only mapping
                (staged.input_dir / "job.json").write_text("{}", "utf-8")
        return self.alive


def _series(setup, launcher, **kwargs):
    root, answers, manifest, journal = setup
    clock = Clock()
    return wsbdriver.run_series(
        kwargs.pop("manifest", manifest),
        answer_folder=answers,
        root=root,
        journal=journal,
        launcher=launcher,
        execute=kwargs.pop("execute", True),
        settings=SETTINGS,
        clock=clock,
        sleep=clock.sleep,
        free_mb=kwargs.pop("free_mb", lambda: 8000),
        disk_free=kwargs.pop("disk_free", lambda _: 100 * 1024**3),
        stamp="20261103-000000",
        release=kwargs.pop("release", lambda: IDENTITY),
        **kwargs,
    )


# --- manifest and import ------------------------------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        {"schema": 2},
        {"approval": {"by": "x"}},
        {"answers": []},
    ],
)
def test_malformed_manifests_are_refused(setup, change) -> None:
    manifest = {**setup[2], **change}
    with pytest.raises(ManifestError):
        wsbdriver.load_manifest(manifest, wsbdriver.all_tasks())


@pytest.mark.parametrize(
    "field, value",
    [
        ("answer_sha256", "ABC"),
        ("answer_file", "..\\a1.md"),
        ("answer_file", "sub/a1.md"),
        ("answer_file", "a1.py"),
        ("task_id", "R-E1-unknown-dependency"),  # a reviewer task
        ("task_id", "W-X9-missing"),
        ("model", "bad model with spaces"),
        ("model_digest", "not-hex"),
        ("entry", 5),
    ],
)
def test_malformed_answer_entries_are_refused(setup, field, value) -> None:
    manifest = setup[2]
    manifest["answers"][0][field] = value
    with pytest.raises(ManifestError):
        wsbdriver.load_manifest(manifest, wsbdriver.all_tasks())


def test_duplicates_and_extra_fields_are_refused(setup) -> None:
    manifest = setup[2]
    first = manifest["answers"][0]
    for duplicate in ({**first}, {**first, "entry": "e9"}):  # same entry / same pair
        with pytest.raises(ManifestError, match="duplicate"):
            wsbdriver.load_manifest(
                {**manifest, "answers": [first, duplicate]}, wsbdriver.all_tasks()
            )
    with pytest.raises(ManifestError):
        wsbdriver.load_manifest(
            {**manifest, "answers": [{**first, "extra": "x"}]}, wsbdriver.all_tasks()
        )


def test_the_answer_is_bound_to_the_bytes_read(setup, tmp_path) -> None:
    _, answers, manifest, _ = setup
    ref = wsbdriver.AnswerRef(**manifest["answers"][0])
    assert OK_MARKER in wsbdriver.read_answer(answers, ref)
    (answers / "a1.md").write_bytes(_answer("# CHANGED"))
    with pytest.raises(WsbError, match="hash"):
        wsbdriver.read_answer(answers, ref)


def test_a_hard_linked_answer_is_refused(setup, tmp_path) -> None:
    _, answers, manifest, _ = setup
    private = tmp_path / "private.md"
    private.write_bytes(_answer())
    (answers / "a1.md").unlink()
    os.link(private, answers / "a1.md")  # same bytes, so only the link count can refuse it
    with pytest.raises(WsbError, match="hard link"):
        wsbdriver.read_answer(answers, wsbdriver.AnswerRef(**manifest["answers"][0]))


def test_an_answer_folder_behind_a_junction_is_refused(setup, tmp_path) -> None:
    _, answers, manifest, _ = setup
    linked = tmp_path / "linked-answers"
    _junction(linked, answers)
    with pytest.raises(WsbError):
        wsbdriver.read_answer(linked, wsbdriver.AnswerRef(**manifest["answers"][0]))


def test_oversized_and_non_utf8_answers_are_refused(setup) -> None:
    _, answers, manifest, _ = setup
    big = b"x" * 2048
    (answers / "big.md").write_bytes(big)
    ref = wsbdriver.AnswerRef(**_ref("big.md", big, "e3"))
    with pytest.raises(WsbError, match="larger"):
        wsbdriver.read_answer(answers, ref, max_bytes=1024)
    latin = "café".encode("latin-1")
    (answers / "latin.md").write_bytes(latin)
    with pytest.raises(WsbError, match="UTF-8"):
        wsbdriver.read_answer(answers, wsbdriver.AnswerRef(**_ref("latin.md", latin, "e4")))


def test_plan_starts_nothing_and_reports_every_answer(setup) -> None:
    _, answers, manifest, _ = setup
    (answers / "a2.md").write_bytes(b"tampered")
    data = wsbdriver.plan(manifest, answers)
    assert [r["ok"] for r in data["answers"]] == [True, False] and not data["ok"]
    assert data["answers"][0]["edits"] == 1


def test_guest_args_drop_the_host_basetemp_and_refuse_odd_arguments() -> None:
    argv = ["py", "-m", "pytest", "-q", "--basetemp=C:\\host\\t", "--noconftest", "tests/x.py"]
    assert wsbdriver.guest_args(argv) == ["-q", "--noconftest", "tests/x.py"]
    with pytest.raises(WsbError):
        wsbdriver.guest_args(["py", "-m", "pytest", "--rootdir=C:\\a b"])
    with pytest.raises(WsbError):
        wsbdriver.guest_args(["py", "-c", "print(1)"])


# --- series --------------------------------------------------------------------------------


def test_nothing_starts_without_approval_or_execute(setup) -> None:
    launcher = GuestLauncher()
    with pytest.raises(DriverHalt):
        _series(setup, launcher, execute=False)
    with pytest.raises(DriverHalt):
        _series(setup, launcher, manifest={**setup[2], "approval": None})
    assert launcher.launched == [] and setup[3].records() == []


def test_a_series_scores_each_answer_in_fresh_sandboxes_provisionally(setup) -> None:
    launcher = GuestLauncher()
    data = _series(setup, launcher)
    assert not data["halted"] and len(data["results"]) == 2
    first, second = data["results"]
    assert first["scored"]["passed"] is True and second["scored"]["passed"] is False
    for result in data["results"]:
        assert result["trust"] == "guest_reported" and result["provisional"] is True
        assert result["accepted"] is False and len(result["sandbox_runs"]) == 2
    # Visible run, then hidden run without conftest; never a host --basetemp.
    assert len(launcher.jobs) == 4
    assert "--noconftest" not in launcher.jobs[0]["pytest_args"]
    assert "--noconftest" in launcher.jobs[1]["pytest_args"]
    assert all(not a.startswith("--basetemp") for j in launcher.jobs for a in j["pytest_args"])
    events = [r["event"] for r in setup[3].records()]
    assert events.count("sandbox_start") == 4 == events.count("sandbox_end")
    assert events.count("answer_done") == 2 and "halt" not in events
    start = next(r for r in setup[3].records() if r["event"] == "answer_start")
    assert start["answer_sha256"] == setup[2]["answers"][0]["answer_sha256"]
    assert start["code_digest"] == wsbdriver.code_digest() and start["model_digest"] == ""
    end = next(r for r in setup[3].records() if r["event"] == "sandbox_end")
    assert end["sandbox"]["cleanup_complete"] is True and end["sandbox"]["client_ended"]


def test_a_finished_answer_is_never_run_twice(setup) -> None:
    _series(setup, GuestLauncher())
    again = GuestLauncher()
    data = _series(setup, again)
    assert data["results"] == [] and again.launched == []


def test_a_forged_pass_stays_guest_reported_and_never_accepted(setup) -> None:
    data = _series(setup, GuestLauncher(forge=True))
    forged = data["results"][1]  # the failing synthetic answer, reported as passed
    assert forged["scored"]["passed"] is True  # the known limit (forged-valid) ...
    assert forged["trust"] == "guest_reported" and forged["accepted"] is False  # ... labelled


def test_an_unconfirmed_client_end_halts_the_series(setup) -> None:
    client = FakeGuestProcess(kill_error=OSError("access denied"))
    launcher = GuestLauncher(client=client)
    data = _series(setup, launcher)
    assert data["halted"] and len(data["results"]) == 1  # the second answer never started
    assert "stop_failed" in data["results"][0]["halted"]
    assert len(launcher.jobs) == 1
    with pytest.raises(DriverHalt, match="acknowledge"):
        _series(setup, GuestLauncher())
    resumed = _series(setup, GuestLauncher(), acknowledge_halt=True)  # explicit, after a look
    assert not resumed["halted"] and len(resumed["results"]) == 2


def test_a_changed_input_folder_halts_the_series(setup) -> None:
    data = _series(setup, GuestLauncher(tamper=True))
    assert data["halted"] and "input changed" in data["results"][0]["halted"]
    assert any(r["event"] == "integrity" for r in setup[3].records())


def test_an_invalid_guest_result_is_unscored_not_a_failure(setup) -> None:
    # counter-check (WSB15-3): 0b4ced5 scored it as a failed answer (passed=False, valid).
    class Broken(GuestLauncher):
        def running(self, handle):
            alive = super().running(handle)
            if self.staged is not None:
                (self.staged.output_dir / "result.json").write_text("{}", "utf-8")
            return alive

    data = _series(setup, Broken())
    assert not data["halted"] and data["unscored"] == 2
    first = data["results"][0]
    assert first["unscored"] and first["category"] == "infrastructure"
    assert first["status"] == "invalid_result" and "scored" not in first
    events = [r["event"] for r in setup[3].records()]
    assert events.count("answer_unscored") == 2 and "answer_done" not in events
    # Never retried automatically; only on explicit request.
    assert _series(setup, GuestLauncher())["results"] == []
    again = _series(setup, GuestLauncher(), retry_unscored=True)
    assert len(again["results"]) == 2 and all("scored" in r for r in again["results"])


def test_an_output_violation_is_a_boundary_case_for_a_person(setup) -> None:
    class Flooding(GuestLauncher):
        def running(self, handle):
            alive = super().running(handle)
            if self.staged is not None:
                (self.staged.output_dir / "extra").mkdir(exist_ok=True)
            return alive

    data = _series(setup, Flooding())
    assert data["results"][0]["category"] == "boundary_violation"
    assert data["results"][0]["status"] == "output_violation"


def test_an_interrupt_is_journaled_with_its_stop_evidence(setup) -> None:
    calls = [0]

    def interrupt():
        calls[0] += 1
        if calls[0] > 1:  # preflight passes, the first sandbox run is interrupted
            raise KeyboardInterrupt
        return 8000

    with pytest.raises(KeyboardInterrupt):
        _series(setup, GuestLauncher(), free_mb=interrupt)
    records = setup[3].records()
    assert [r["event"] for r in records][-2:] == ["sandbox_end", "interrupted"]
    assert records[-2]["sandbox"]["stopped"] is True


@pytest.mark.parametrize(
    "problem, kwargs",
    [
        ("differs from its manifest", {"tools": True}),
        ("already running", {"launcher": GuestLauncher(busy=True)}),
        ("not available", {"launcher": GuestLauncher(available=False)}),
        ("RAM", {"free_mb": lambda: 1000}),
        ("GB free", {"disk_free": lambda _: 1024**3}),
    ],
)
def test_preflight_refuses_before_any_start(setup, problem, kwargs) -> None:
    if kwargs.pop("tools", False):
        (setup[0] / "tools" / "extra.txt").write_text("x", "utf-8")
    launcher = kwargs.pop("launcher", GuestLauncher())
    with pytest.raises(DriverHalt, match=problem):
        _series(setup, launcher, **kwargs)
    assert launcher.launched == []


def test_a_stalled_inspection_halts_the_series(setup, monkeypatch) -> None:
    import threading

    release = threading.Event()
    real = wsb.OutputWatch.final_audit

    def blocked(self, *args, **kwargs):
        release.wait(60)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(wsb.OutputWatch, "final_audit", blocked)
    root, answers, manifest, journal = setup
    clock = Clock()
    try:
        data = wsbdriver.run_series(
            manifest,
            answer_folder=answers,
            root=root,
            journal=journal,
            launcher=GuestLauncher(),
            execute=True,
            settings=replace(SETTINGS, inspect_timeout=0.3),
            clock=clock,
            sleep=clock.sleep,
            free_mb=lambda: 8000,
            disk_free=lambda _: 100 * 1024**3,
            stamp="20261103-000001",
            release=lambda: IDENTITY,
        )
    finally:
        release.set()
    assert data["halted"] and "io_stalled" in data["results"][0]["halted"]


def test_the_repository_is_never_a_pilot_root(setup, monkeypatch) -> None:
    root = setup[0]
    monkeypatch.setattr(wsb_pilot, "REPO", root.parent)
    with pytest.raises(WsbError, match="protected"):
        _series(setup, GuestLauncher())


def test_a_hidden_test_count_unlike_the_reference_is_marked_invalid(setup) -> None:
    manifest = {**setup[2], "expected_hidden_total": {TASK: 3}}
    data = _series(setup, GuestLauncher(), manifest=manifest)
    first, second = data["results"]
    assert first["plausible"] is True and first["valid"] is True  # "3 passed"
    assert second["plausible"] is True  # "1 failed, 2 passed" is three tests too
    manifest = {**setup[2], "expected_hidden_total": {TASK: 7}}
    data = _series(setup, GuestLauncher(), manifest=manifest, acknowledge_halt=False)
    assert data["results"] == []  # already done: never scored twice, also not to "fix" it
    with pytest.raises(ManifestError):
        wsbdriver.load_manifest(
            {**setup[2], "expected_hidden_total": {TASK: 0}}, wsbdriver.all_tasks()
        )
    with pytest.raises(ManifestError):
        wsbdriver.load_manifest({**setup[2], "surprise": 1}, wsbdriver.all_tasks())


def test_a_wrong_hidden_count_makes_the_result_invalid(setup) -> None:
    manifest = {**setup[2], "expected_hidden_total": {TASK: 7}}
    data = _series(setup, GuestLauncher(), manifest=manifest)
    rows = {r["key"].split(":")[0]: r for r in data["results"]}
    assert all(r["plausible"] is False for r in rows.values())
    # WSB17-2: the count guards a claimed pass only; an implausible failure stays a failure.
    assert rows["e1"]["valid"] is False and rows["e1"]["scored"]["passed"] is True
    assert rows["e2"]["valid"] is True and rows["e2"]["scored"]["passed"] is False
    cells = {c["model"]: c for c in wsbdriver.summary(setup[3].records())["cells"]}
    assert cells["synthetic-model:1b"]["unscored"] == 1
    assert cells["other-model:2b"]["failed"] == 1


@pytest.mark.parametrize("text", [b"not JSON", b"{}", b'{"edits": null}'])
def test_protocol_failures_count_as_failures_with_reference_counts(setup, text) -> None:
    # WSB17-2 (Codex WSB16-CODEX): no hidden tests ran, so plausibility does not apply;
    # the answer is a scored failure and stays in the denominator.
    root, answers, manifest, journal = setup
    (answers / "p.md").write_bytes(text)
    one = {**manifest, "answers": [_ref("p.md", text, "p1")]}
    one["expected_hidden_total"] = {TASK: 3}
    launcher = GuestLauncher()
    data = _series((root, answers, one, journal), launcher, manifest=one)
    (row,) = data["results"]
    assert row["plausible"] is None and row["valid"] is True
    assert row["scored"]["passed"] is False and launcher.stops == 0  # no sandbox needed
    (cell,) = wsbdriver.summary(journal.records())["cells"]
    assert (cell["failed"], cell["unscored"], cell["n"]) == (1, 0, 1)


def test_results_carry_the_disclosure(setup) -> None:
    # WSB17-4: both displayed forms state non-acceptance and the forged-report limit.
    data = _series(setup, GuestLauncher())
    summary = wsbdriver.summary(setup[3].records())
    for shown in (data, summary):
        assert shown["accepted"] is False and shown["provisional"] is True
        assert shown["trust"] == "guest_reported" and "forged-valid" in shown["limitation"]


def test_a_second_cooperating_series_is_refused_while_one_holds_the_lock(setup) -> None:
    # WSB17-1: one machine-wide lock covers journal admission and every sandbox.
    launcher = GuestLauncher()
    with wsb.ExclusiveLock(), pytest.raises(WsbError, match="holds"):
        _series(setup, launcher)
    assert launcher.staged is None and setup[3].records() == []  # nothing started/written
    assert len(_series(setup, GuestLauncher())["results"]) == 2  # free again afterwards


def test_reference_manifest_is_valid_and_its_answers_pass_the_plan(tmp_path) -> None:
    folder = tmp_path / "ref-answers"
    folder.mkdir()
    manifest = wsbdriver.reference_manifest(folder, ["W-E1-slugify", "W2-E1-config-env"])
    assert manifest["approval"] is None  # the user approves explicitly
    data = wsbdriver.plan(manifest, folder)
    assert data["ok"] and all(r["edits"] >= 1 for r in data["answers"])
    with pytest.raises(FileExistsError):  # never overwritten
        wsbdriver.reference_manifest(folder, ["W-E1-slugify"])
    with pytest.raises(ManifestError):
        wsbdriver.reference_manifest(folder, ["R-E1-unknown-dependency"])


def test_calibration_counts_the_reference_hidden_tests() -> None:
    from aidobench.execution import TrustedHostRunner

    data = wsbdriver.calibrate(TrustedHostRunner(), ["W-E1-slugify"])  # suite code only
    assert data == {"expected_hidden_total": {"W-E1-slugify": 11}, "problems": {}}


def test_an_interrupt_blocks_the_next_series_until_acknowledged(setup) -> None:
    # counter-check (WSB15-2): 0b4ced5 only looked for literal "halt" records.
    calls = [0]

    def interrupt():
        calls[0] += 1
        if calls[0] > 1:
            raise KeyboardInterrupt
        return 8000

    with pytest.raises(KeyboardInterrupt):
        _series(setup, GuestLauncher(), free_mb=interrupt)
    with pytest.raises(DriverHalt, match="unresolved"):
        _series(setup, GuestLauncher())
    data = _series(setup, GuestLauncher(), acknowledge_halt=True)
    assert len(data["results"]) == 2
    assert any(r["event"] == "acknowledged" for r in setup[3].records())
    assert wsbdriver.unresolved(setup[3].records()) == []


def test_a_crash_without_end_evidence_is_unresolved() -> None:
    history = [
        {"event": "answer_start", "key": "k"},
        {"event": "sandbox_start", "run_id": "r-1"},
    ]
    issues = wsbdriver.unresolved(history)
    assert "sandbox r-1 without end evidence" in issues and "answer k not finished" in issues
    stalled = {"stopped": True, "cleanup_complete": True, "io_stalled": True, "status": "x"}
    history += [{"event": "sandbox_end", "run_id": "r-1", "sandbox": stalled}]
    assert any("unsettled sandbox r-1" in i for i in wsbdriver.unresolved(history))
    assert wsbdriver.unresolved([*history, {"event": "acknowledged"}]) == []


def test_lost_stop_evidence_halts_before_any_outcome(setup, monkeypatch) -> None:
    # counter-check (WSB15-4): 0b4ced5 returned "passed" with no sandbox_end on record.
    journal = setup[3]
    real_add = journal.add

    def failing_add(event, **facts):
        if event == "sandbox_end":
            raise OSError("disk full")
        real_add(event, **facts)

    monkeypatch.setattr(journal, "add", failing_add)
    data = _series(setup, GuestLauncher())
    assert data["halted"] and "stop evidence not recorded" in data["results"][0]["halted"]


def test_a_short_journal_write_fails(setup, monkeypatch) -> None:
    journal = setup[3]
    monkeypatch.setattr(wsbdriver.os, "write", lambda fd, data: 1)
    with pytest.raises(WsbError, match="incomplete"):
        journal.add("probe")


def test_a_hard_linked_journal_is_refused_on_replay(setup, tmp_path) -> None:
    journal = setup[3]
    journal.add("probe")
    os.link(journal.path, tmp_path / "alias.jsonl")
    with pytest.raises(WsbError, match="hard link"):
        journal.records()


@pytest.mark.parametrize(
    "change",
    [
        {"schema": True},
        {"approval": {**APPROVAL, "extra": "x"}},
        {"approval": {**APPROVAL, "by": "  "}},
        {"expected_hidden_total": {"R-E1-unknown-dependency": 3}},
    ],
)
def test_manifest_strictness(setup, change) -> None:
    # counter-check (WSB15-7): 0b4ced5 accepted each of these.
    with pytest.raises(ManifestError):
        wsbdriver.load_manifest({**setup[2], **change}, wsbdriver.all_tasks())


def test_identifiers_must_match_completely(setup) -> None:
    manifest = setup[2]
    manifest["answers"][0]["entry"] = "e1\n"
    with pytest.raises(ManifestError):
        wsbdriver.load_manifest(manifest, wsbdriver.all_tasks())


def test_summary_counts_valid_results_and_keeps_unscored_apart(setup) -> None:
    _series(setup, GuestLauncher())
    data = wsbdriver.summary(setup[3].records())
    assert data["trust"] == "guest_reported" and data["provisional"] is True
    cells = {c["model"]: c for c in data["cells"]}
    assert cells["synthetic-model:1b"]["passed"] == 1 and cells["other-model:2b"]["failed"] == 1
    records = [
        {"event": "answer_start", "key": "k", "task_id": TASK, "model": "m", "campaign": "c"},
        {"event": "answer_unscored", "key": "k"},
    ]
    plan = {"campaign": "c", "models": [{"tag": "m", "variants": {TASK: "goal"}}]}
    unscored = wsbdriver.summary(records, [plan])
    assert unscored["cells"][0]["unscored"] == 1 and unscored["cells"][0]["variant"] == "goal"


def test_summary_counts_a_retried_answer_once(setup) -> None:
    # SUB-1 (Claude-subagent review): unscored first, scored after --retry-unscored.
    records = [
        {"event": "answer_start", "key": "k", "task_id": TASK, "model": "m", "campaign": "c"},
        {"event": "answer_unscored", "key": "k"},
        {"event": "answer_start", "key": "k", "task_id": TASK, "model": "m", "campaign": "c"},
        {"event": "answer_done", "key": "k", "valid": True, "scored": {"passed": True}},
        {"event": "answer_done", "key": ["bad"]},  # malformed: ignored (SUB-3)
        {"event": "answer_start"},
    ]
    cell = wsbdriver.summary(records)["cells"][0]
    assert (cell["n"], cell["passed"], cell["unscored"]) == (1, 1, 0)
    records[3]["scored"] = {}  # no boolean result: unscored, not failed (SUB-2)
    cell = wsbdriver.summary(records)["cells"][0]
    assert (cell["failed"], cell["unscored"]) == (0, 1)


def test_execution_needs_a_reference_count_for_every_task(setup) -> None:
    # SUB-M1 (internal Claude review of 2459f5e): no count = no check of a forged pass.
    manifest = {k: v for k, v in setup[2].items() if k != "expected_hidden_total"}
    launcher = GuestLauncher()
    with pytest.raises(DriverHalt, match="expected_hidden_total"):
        _series(setup, launcher, manifest=manifest)
    assert launcher.staged is None and setup[3].records() == []


# --- WSB18 (external review WSB17-EXT) -----------------------------------------------------


def test_execution_needs_an_approved_release_block(setup) -> None:
    # WSB18-1: no release identity in the manifest = nothing is admitted.
    manifest = {k: v for k, v in setup[2].items() if k != "release"}
    launcher = GuestLauncher()
    with pytest.raises(wsbdriver.ReleaseError, match="approved release"):
        _series(setup, launcher, manifest=manifest)
    assert launcher.staged is None and setup[3].records() == []


@pytest.mark.parametrize("key", ["git_sha", "digest", "python"])
def test_a_different_running_release_is_refused_before_anything(setup, key) -> None:
    # WSB18-1: a modified tree / other commit / other interpreter never runs an answer.
    other = {
        **IDENTITY,
        key: ("c" * 40 if key == "git_sha" else "d" * 64 if key == "digest" else "3.12.0"),
    }
    launcher = GuestLauncher()
    with pytest.raises(wsbdriver.ReleaseError, match=key):
        _series(setup, launcher, release=lambda: other)
    assert launcher.staged is None and setup[3].records() == []


def test_an_unknown_provenance_is_refused(setup) -> None:
    def unknown():
        raise wsbdriver.ReleaseError("git is not available: provenance unknown")

    launcher = GuestLauncher()
    with pytest.raises(wsbdriver.ReleaseError, match="provenance"):
        _series(setup, launcher, release=unknown)
    assert launcher.staged is None and setup[3].records() == []


def test_guest_tools_must_match_the_approved_release(setup) -> None:
    root, answers, manifest, journal = setup
    changed = {**manifest, "release": {**manifest["release"], "tools_digest": "e" * 64}}
    launcher = GuestLauncher()
    with pytest.raises(wsbdriver.ReleaseError, match="tools"):
        _series(setup, launcher, manifest=changed)
    assert launcher.staged is None and journal.records() == []


@pytest.mark.parametrize(
    "release",
    [
        {"git_sha": "a" * 40, "digest": "b" * 64, "python": "3.13.0"},  # key missing
        {"git_sha": "A" * 40, "digest": "b" * 64, "python": "3", "tools_digest": "c" * 64},
        {"git_sha": "a" * 40, "digest": "short", "python": "3", "tools_digest": "c" * 64},
        "a" * 40,
    ],
)
def test_a_malformed_release_block_is_refused(setup, release) -> None:
    with pytest.raises(ManifestError, match="release"):
        wsbdriver.load_manifest({**setup[2], "release": release}, wsbdriver.all_tasks())


def test_the_series_start_records_the_release(setup) -> None:
    _series(setup, GuestLauncher())
    start = next(r for r in setup[3].records() if r["event"] == "series_start")
    assert start["release"] == IDENTITY


def test_a_changed_input_is_caught_before_the_result_is_even_opened(setup, monkeypatch) -> None:
    # WSB18-5: the integrity check runs after the verified stop and *before* read_result.
    def never(self, *args, **kwargs):
        raise AssertionError("result read before the integrity check")

    monkeypatch.setattr(wsb.OutputWatch, "read_result", never)
    data = _series(setup, GuestLauncher(tamper=True))
    assert data["halted"] and "input changed" in data["results"][0]["halted"]
    ends = [r for r in setup[3].records() if r["event"] == "sandbox_end"]
    assert ends[-1]["sandbox"]["status"] == "integrity_failed"
    assert ends[-1]["sandbox"]["guest"] is None and ends[-1]["sandbox"]["stopped"] is True
    assert any(r["event"] == "integrity" for r in setup[3].records())


def test_every_answer_level_record_carries_the_full_disclosure(setup) -> None:
    # WSB18-6: done and unscored records and results, not only the envelope.
    class Broken(GuestLauncher):
        def running(self, handle):
            alive = super().running(handle)
            if self.staged is not None and self.staged.run_id.endswith("02-1"):
                (self.staged.output_dir / "result.json").write_text("{}", "utf-8")
            return alive

    data = _series(setup, Broken())
    records = [r for r in setup[3].records() if r["event"] in ("answer_done", "answer_unscored")]
    assert {r["event"] for r in records} == {"answer_done", "answer_unscored"}
    for item in [*records, *data["results"]]:
        assert item["trust"] == "guest_reported" and item["provisional"] is True
        assert item["accepted"] is False and "forged-valid" in item["limitation"]
        assert item["host_output_bound"].startswith("bounded by the size of the dedicated")


def test_a_release_change_during_the_series_halts_before_the_next_answer(setup) -> None:
    # SUB18-L3: the release is checked again before every answer.
    calls = {"n": 0}

    def drifting():
        calls["n"] += 1
        return IDENTITY if calls["n"] <= 2 else {**IDENTITY, "digest": "f" * 64}

    data = _series(setup, GuestLauncher(), release=drifting)
    assert data["halted"] and "release changed" in data["results"][-1]["halted"]
    assert len([r for r in data["results"] if "scored" in r]) == 1


# --- WSB18-3 variant A: dedicated fixed-size output volume ---------------------------------


def test_outputs_land_on_the_dedicated_volume(setup) -> None:
    root = setup[0]
    launcher = GuestLauncher()
    _series(setup, launcher)
    out_root = root.parent / wsb.OUTPUT_ROOT_NAME
    staged = launcher.staged
    assert staged.output_dir.parent.parent == out_root and staged.output_dir.name == "out"
    assert not (staged.run_dir / "out").exists()  # nothing writable below the pilot root
    assert (staged.output_dir / "result.json").is_file()
    assert dict(staged.output_volume)["volume_guid"] == VOLUME_GUID
    assert str(staged.output_dir) in staged.config_xml


@pytest.mark.parametrize(
    ("facts", "reason"),
    [
        ({"bus_type": 17}, "file-backed virtual"),
        ({"bus_type": None}, "file-backed virtual"),
        ({"drive_type": 2}, "fixed drive"),
        ({"file_system": "FAT32"}, "file system"),
        ({"label": "OTHER"}, "label"),
        ({"serial": "12345678"}, "serial"),
        ({"volume_guid": "\\\\?\\volume{11111111-0000-0000-0000-000000000000}\\"}, "GUID"),
        ({"total_bytes": 2 * 1024**3}, "larger than approved"),
        ({"free_bytes": 1024}, "bytes free"),
        ({"device": "|KBG50ZNS256G NVMe KIOXIA 256GB"}, "Windows virtual disk"),
        ({"device": ""}, "Windows virtual disk"),
    ],
)
def test_a_wrong_output_volume_starts_nothing(setup, monkeypatch, facts, reason) -> None:
    root = setup[0]
    fake_volume(root, monkeypatch, **facts)
    launcher = GuestLauncher()
    with pytest.raises(WsbError, match=reason):
        _series(setup, launcher)
    assert launcher.staged is None and launcher.launched == []


def test_execution_needs_the_output_volume(setup) -> None:
    (setup[0] / wsb.OUTPUT_VOLUME_FILE).unlink()
    launcher = GuestLauncher()
    with pytest.raises(wsbdriver.ReleaseError, match="output volume"):
        _series(setup, launcher)
    assert launcher.staged is None


def test_a_changed_volume_spec_is_not_the_approved_release(setup, monkeypatch) -> None:
    root = setup[0]
    spec = json.loads((root / wsb.OUTPUT_VOLUME_FILE).read_text("utf-8"))
    spec["max_volume_bytes"] = 4 * 1024**3  # someone widens the limit after approval
    (root / wsb.OUTPUT_VOLUME_FILE).write_text(json.dumps(spec), "utf-8")
    with pytest.raises(wsbdriver.ReleaseError, match="output volume differs"):
        _series(setup, GuestLauncher())


def test_the_volume_is_checked_again_right_before_the_launch(setup, monkeypatch) -> None:
    # Between staging and launch the volume is swapped (e.g. detached and another attached).
    calls = {"n": 0}
    real = wsb.check_output_volume

    def flaky(spec, facts_of=None):
        calls["n"] += 1
        if calls["n"] >= 3:  # preflight and staging pass, the pre-launch recheck fails
            raise WsbError("output volume refused: volume GUID differs")
        return real(spec)

    monkeypatch.setattr(wsb, "check_output_volume", flaky)
    launcher = GuestLauncher()
    data = _series(setup, launcher)
    assert data["halted"] and launcher.launched == []


@pytest.mark.parametrize(
    "spec",
    [
        {"root": "x"},
        {
            "root": "W:\\AIDO-WSB-OUT",
            "volume_guid": "g",
            "serial": "s",
            "label": "l",
            "max_volume_bytes": 0,
            "min_free_bytes": 1,
        },
        {
            "root": "W:\\AIDO-WSB-OUT",
            "volume_guid": "g",
            "serial": "s",
            "label": "l",
            "max_volume_bytes": 9 * 1024**3,
            "min_free_bytes": 1,
        },
        {
            "root": "W:\\AIDO-WSB-OUT",
            "volume_guid": "g",
            "serial": "s",
            "label": "l",
            "max_volume_bytes": True,
            "min_free_bytes": 1,
        },
    ],
)
def test_a_malformed_volume_spec_is_refused(root, spec) -> None:
    (root / wsb.OUTPUT_VOLUME_FILE).write_text(json.dumps(spec), "utf-8")
    with pytest.raises(WsbError, match="output-volume.json"):
        wsb.load_output_volume(root)


def test_the_output_root_must_have_the_fixed_name(root, monkeypatch) -> None:
    spec = fake_volume(root, monkeypatch)
    spec["root"] = str(root.parent / "elsewhere")
    with pytest.raises(WsbError, match="AIDO-WSB-OUT"):
        wsb.check_output_volume(spec)


def test_the_real_system_drive_is_never_an_output_volume() -> None:
    # Windows, read-only queries: the system volume is no file-backed VHDX and far too large.
    facts = wsb._volume_facts(os.environ.get("SYSTEMDRIVE", "C:"))
    spec = {
        "root": os.environ.get("SYSTEMDRIVE", "C:") + "\\AIDO-WSB-OUT",
        "volume_guid": facts.volume_guid,
        "serial": facts.serial,
        "label": facts.label,
        "max_volume_bytes": 8 * 1024**3,
        "min_free_bytes": 1,
    }
    with pytest.raises(WsbError, match="file-backed virtual"):
        wsb.check_output_volume(spec)
