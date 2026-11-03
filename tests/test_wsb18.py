"""WSB18 (external review WSB17-EXT): release binding, machine-wide lock, output exposure,
evaluation disclosure. Temporary git repositories and fakes only; no sandbox is started."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from aido.sandbox import wsb
from aido.sandbox.wsb import WsbError
from aidobench import evaluation, runner, wsbdriver

GIT = shutil.which("git")
needs_git = pytest.mark.skipif(GIT is None, reason="git is needed for the release tests")
windows = pytest.mark.skipif(os.name != "nt", reason="Windows kernel objects")


def _git(root: Path, *args: str) -> None:
    subprocess.run(  # noqa: S603 - fixed git argv in a temp repo
        [GIT, "-C", str(root), *args],
        check=True,
        capture_output=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",
        },
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "rel"
    for rel, text in {
        "src/aido/sandbox/wsb.py": "X = 1\n",
        "benchmarks/ollama/aidobench/wsbdriver.py": "Y = 2\n",
        "benchmarks/ollama/tasks/W-E1/hidden_tests/test_h.py": "def test_h(): pass\n",
        "pyproject.toml": "[project]\nname = 'x'\n",
        ".gitignore": "__pycache__/\n*.secret\n",
    }.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "release")
    return root


def _identity(root: Path) -> dict:
    return wsbdriver.release_identity(root, check_modules=False)


# --- WSB18-1: release identity -------------------------------------------------------------


@needs_git
def test_a_clean_release_has_a_stable_identity(repo: Path) -> None:
    first, second = _identity(repo), _identity(repo)
    assert first == second and first["files"] == 4 and len(first["git_sha"]) == 40
    (repo / "src" / "aido" / "__pycache__").mkdir()
    (repo / "src" / "aido" / "__pycache__" / "x.cpython-313.pyc").write_bytes(b"cache")
    assert _identity(repo) == first  # caches are ignored, nothing else is


@needs_git
@pytest.mark.parametrize(
    "change",
    [
        "modify_code",
        "modify_hidden_test",
        "untracked_module",
        "ignored_file",
        "staged_change",
    ],
)
def test_any_difference_in_the_release_scope_is_refused(repo: Path, change: str) -> None:
    if change == "modify_code":
        (repo / "src/aido/sandbox/wsb.py").write_text("X = 2\n", encoding="utf-8")
    elif change == "modify_hidden_test":
        (repo / "benchmarks/ollama/tasks/W-E1/hidden_tests/test_h.py").write_text(
            "def test_h(): assert True\n", encoding="utf-8"
        )
    elif change == "untracked_module":
        (repo / "benchmarks/ollama/aidobench/evil.py").write_text("import os\n", "utf-8")
    elif change == "ignored_file":
        (repo / "src/aido/sandbox/payload.secret").write_text("x", encoding="utf-8")
    else:
        (repo / "pyproject.toml").write_text("[project]\nname = 'y'\n", encoding="utf-8")
        _git(repo, "add", "pyproject.toml")
    with pytest.raises(wsbdriver.ReleaseError, match="not clean"):
        _identity(repo)


@needs_git
def test_a_new_commit_is_a_different_release(repo: Path) -> None:
    before = _identity(repo)
    (repo / "src/aido/sandbox/wsb.py").write_text("X = 3\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "next")
    after = _identity(repo)
    assert after["git_sha"] != before["git_sha"] and after["digest"] != before["digest"]
    with pytest.raises(wsbdriver.ReleaseError, match="git_sha"):
        wsbdriver.check_release({**before, "tools_digest": "0" * 64}, after)


def test_without_git_the_provenance_is_unknown(tmp_path: Path) -> None:
    with pytest.raises(wsbdriver.ReleaseError, match="not available"):
        wsbdriver.release_identity(tmp_path, git=None, check_modules=False)


@needs_git
def test_a_tree_without_a_commit_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "empty"
    root.mkdir()
    _git(root, "init", "-q")
    with pytest.raises(wsbdriver.ReleaseError):
        _identity(root)


def test_modules_from_another_tree_are_refused(tmp_path: Path) -> None:
    with pytest.raises(wsbdriver.ReleaseError, match="outside the release tree"):
        wsbdriver.check_loaded_modules(tmp_path)
    wsbdriver.check_loaded_modules(wsbdriver.repo_root())  # this test run's own tree


def test_the_release_scope_covers_suites_tasks_and_guest_code() -> None:
    assert set(wsbdriver.RELEASE_SCOPE) == {"src", "benchmarks/ollama", "pyproject.toml"}
    root = wsbdriver.repo_root()
    for rel in (
        "src/aido/sandbox/wsb_guest.py",
        "benchmarks/ollama/aidobench/workerv2.py",
        "benchmarks/ollama/aidobench/runner.py",
        "benchmarks/ollama/suites/worker-v2/manifest.json",
    ):
        assert (root / rel).is_file() and rel.startswith(wsbdriver.RELEASE_SCOPE)


def test_the_release_cli_refuses_a_dirty_tree(monkeypatch, capsys, tmp_path) -> None:
    def dirty():
        raise wsbdriver.ReleaseError("release scope is not clean: ' M x'")

    monkeypatch.setattr(wsbdriver, "release_identity", dirty)
    assert runner.main(["answers", "release", "--root", str(tmp_path)]) == 2
    assert "not clean" in capsys.readouterr().err


# --- WSB18-4: machine-wide exclusivity -------------------------------------------------------


def _name(tag: str) -> str:
    return f"Local\\AIDO-test-{tag}-{os.getpid()}-{hashlib.sha256(tag.encode()).hexdigest()[:8]}"


@windows
def test_the_named_mutex_excludes_other_profiles_lock_files(tmp_path: Path) -> None:
    # Two different profile paths (as for two accounts) - the shared kernel object decides.
    name = _name("profiles")
    with wsb.ExclusiveLock(tmp_path / "a" / "l.lock", mutex_name=name):  # noqa: SIM117
        with (
            pytest.raises(WsbError, match="holds"),
            wsb.ExclusiveLock(tmp_path / "b" / "l.lock", mutex_name=name),
        ):
            pass
    with wsb.ExclusiveLock(tmp_path / "b" / "l.lock", mutex_name=name):
        pass  # released with the first holder


@windows
def test_the_named_mutex_excludes_another_process(tmp_path: Path) -> None:
    name = _name("process")
    holder = subprocess.Popen(  # noqa: S603 - fixed test helper
        [
            sys.executable,
            "-c",
            "import ctypes, sys; k = ctypes.WinDLL('kernel32');"
            "h = k.CreateMutexW(None, True, sys.argv[1]); print('held', flush=True);"
            "sys.stdin.readline()",
            name,
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout.readline().strip() == "held"
        with (
            pytest.raises(WsbError, match="holds"),
            wsb.ExclusiveLock(tmp_path / "c.lock", mutex_name=name),
        ):
            pass
    finally:
        holder.communicate("\n", timeout=30)
    with wsb.ExclusiveLock(tmp_path / "c.lock", mutex_name=name):
        pass  # the object died with the other process: never a stale lock


@windows
def test_a_failed_file_lock_releases_the_mutex(tmp_path: Path) -> None:
    name, path = _name("release"), tmp_path / "d.lock"
    with wsb.ExclusiveLock(path, mutex_name=None):  # noqa: SIM117 - file held elsewhere
        with pytest.raises(WsbError, match="holds"), wsb.ExclusiveLock(path, mutex_name=name):
            pass
    with wsb.ExclusiveLock(tmp_path / "e.lock", mutex_name=name):
        pass  # the mutex was not left behind


@windows
def test_the_default_is_the_global_namespace() -> None:
    assert wsb.GLOBAL_MUTEX.startswith("Global" + chr(92))
    assert wsb.ExclusiveLock().mutex_name == wsb.GLOBAL_MUTEX


# --- WSB18-3: soft output bound, honestly labelled -----------------------------------------


def test_the_output_bound_statement_is_exact() -> None:
    # Variant A: hard only through the dedicated volume; the 16 MiB threshold stays soft.
    text = wsbdriver.DISCLOSURE["host_output_bound"]
    assert text.startswith("bounded by the size of the dedicated output volume")
    assert "16 MiB threshold" in text and "(soft)" in text
    assert wsb.WsbSettings().output_limit_bytes == 16 * 1024 * 1024
    assert wsb.WsbSettings().host_free_floor_bytes >= 10 * 1024**3


# --- WSB18-6: per-row disclosure in the evaluation JSON ------------------------------------


def test_every_evaluation_json_row_carries_the_disclosure(tmp_path: Path) -> None:
    data = json.dumps(
        {"edits": [{"action": "write_file", "path": "minitask/x.py", "content": "X = 1\n"}]}
    ).encode()
    folder = tmp_path / "answers"
    folder.mkdir()
    (folder / "a.json").write_bytes(data)
    ref = {
        "entry": "e",
        "campaign": "c",
        "task_id": "W-E1-slugify",
        "model": "m",
        "model_digest": "",
        "answer_file": "a.json",
        "answer_sha256": hashlib.sha256(data).hexdigest(),
    }
    (tmp_path / "m.json").write_text(json.dumps({"schema": 1, "answers": [ref]}), "utf-8")
    (tmp_path / "j.jsonl").write_text("", "utf-8")
    out = tmp_path / "rows.json"
    evaluation.main(
        [
            "--journal",
            str(tmp_path / "j.jsonl"),
            "--manifest",
            str(tmp_path / "m.json"),
            "--answers",
            str(folder),
            "--json",
            str(out),
            "--out",
            str(tmp_path / "r.md"),
        ]
    )
    (row,) = json.loads(out.read_text(encoding="utf-8"))
    for key, value in wsbdriver.DISCLOSURE.items():
        assert row[key] == value
    assert row["accepted"] is False and row["screen_advisory"] is True


@needs_git
@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_hidden_modifications_are_found_by_hashing(repo: Path, flag: str) -> None:
    # git status does not show files flagged like this; the blob comparison does.
    target = "src/aido/sandbox/wsb.py"
    _git(repo, "update-index", flag, target)
    (repo / target).write_text("X = 666\n", encoding="utf-8")
    with pytest.raises(wsbdriver.ReleaseError, match="differs from the commit"):
        _identity(repo)


@needs_git
def test_git_environment_variables_cannot_redirect_the_check(repo, tmp_path, monkeypatch):
    other = tmp_path / "other"
    other.mkdir()
    _git(other, "init", "-q")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    assert _identity(repo)["files"] == 4  # still the tree at ``repo``


# --- internal review of d0ca696 (SUB18) ------------------------------------------------------


def test_bytecode_from_the_tree_is_never_allowed(monkeypatch) -> None:
    # SUB18-M1: without a pycache prefix outside the tree a forged __pycache__ could run.
    root = wsbdriver.repo_root()
    monkeypatch.setattr(sys, "pycache_prefix", None)
    with pytest.raises(wsbdriver.ReleaseError, match="pycache_prefix"):
        wsbdriver.check_runtime(root)
    monkeypatch.setattr(sys, "pycache_prefix", str(root / "src" / ".pyc"))
    with pytest.raises(wsbdriver.ReleaseError, match="inside the release tree"):
        wsbdriver.check_runtime(root)
    outside = Path(tempfile.gettempdir()) / "aido-test-pyc"  # basetemp may lie in the tree
    monkeypatch.setattr(sys, "pycache_prefix", str(outside))
    wsbdriver.check_runtime(root)


@needs_git
def test_a_clean_filter_in_the_scope_is_refused(repo: Path) -> None:
    # SUB18-M2: a filter could make different bytes look committed.
    (repo / ".gitattributes").write_text("*.py filter=hide\n", encoding="utf-8")
    _git(repo, "config", "filter.hide.clean", "cat")
    _git(repo, "add", ".gitattributes")
    _git(repo, "commit", "-qm", "attrs")
    with pytest.raises(wsbdriver.ReleaseError, match="filter"):
        _identity(repo)


@needs_git
def test_a_git_inside_the_tree_is_refused(repo: Path) -> None:
    fake = repo / "git.exe"
    fake.write_text("x", encoding="utf-8")
    with pytest.raises(wsbdriver.ReleaseError, match="inside the release tree"):
        wsbdriver.release_identity(repo, git=str(fake), check_modules=False)


# --- WSB18-3 variant A: pilot support -------------------------------------------------------


def _facts(**over) -> wsb.VolumeFacts:
    values = {
        "drive_type": wsb.DRIVE_FIXED,
        "bus_type": wsb.BUS_FILE_BACKED_VIRTUAL,
        "file_system": "NTFS",
        "label": "AIDO-WSB-OUT",
        "serial": "0000a1d0",
        "volume_guid": "\\\\?\\volume{00000000-0000-0000-0000-00000000a1d0}\\",
        "total_bytes": 1024**3 - 4096,
        "free_bytes": 900 * 1024**2,
        "device": wsb.VIRTUAL_DISK_DEVICE,
    }
    return wsb.VolumeFacts(**{**values, **over})


def test_volume_fill_needs_the_dedicated_volume(tmp_path: Path) -> None:
    from aido.sandbox import wsb_pilot

    with pytest.raises(WsbError, match="dedicated output volume"):
        wsb_pilot.run_case(
            "volume-fill",
            tmp_path,
            "s",
            settings=wsb.WsbSettings(),
            launcher=None,
            probes=None,
            tools_digest="",
            log=lambda _: None,
            output_volume=None,
        )
    assert "volume-fill" not in wsb_pilot.DEFAULT_CASES


def test_volume_spec_reads_facts_and_applies_the_driver_check(monkeypatch) -> None:
    from aido.sandbox import wsb_pilot

    monkeypatch.setattr(wsb, "_volume_facts", lambda d: _facts())
    monkeypatch.setattr(wsb_pilot, "_volume_facts", lambda d: _facts())
    monkeypatch.setattr(wsb, "check_chain", lambda p: None)  # no real W: drive in tests
    monkeypatch.setattr(wsb, "_spelled_local", lambda p, what, drive=True: str(p))
    monkeypatch.setattr(wsb, "local_fixed_path", lambda p, what="": Path(tempfile.gettempdir()))
    out = wsb_pilot.volume_spec("w:", 1024)
    assert out["output_volume"]["root"] == r"W:\AIDO-WSB-OUT"
    assert out["output_volume"]["max_volume_bytes"] == 1024**3
    monkeypatch.setattr(wsb, "_volume_facts", lambda d: _facts(bus_type=17))
    with pytest.raises(WsbError, match="file-backed virtual"):
        wsb_pilot.volume_spec("W:", 1024)
    with pytest.raises(WsbError, match="drive letter"):
        wsb_pilot.volume_spec(r"W:\x", 1024)


def test_host_exposure_records_both_volumes(monkeypatch) -> None:
    from aido.sandbox import wsb_pilot

    monkeypatch.setattr(wsb_pilot, "_volume_facts", lambda d: _facts(free_bytes=5))
    facts = wsb_pilot.host_exposure({"root": r"W:\AIDO-WSB-OUT"})
    assert facts["output_volume"] == {"total": 1024**3 - 4096, "free": 5}
    assert facts["system_free_bytes"] > 0


def test_volume_spec_is_capped_and_asks_for_a_review(monkeypatch) -> None:
    from aido.sandbox import wsb_pilot

    with pytest.raises(WsbError, match="1..8192"):
        wsb_pilot.volume_spec("W:", 9000)
    monkeypatch.setattr(wsb, "_volume_facts", lambda d: _facts())
    monkeypatch.setattr(wsb_pilot, "_volume_facts", lambda d: _facts())
    monkeypatch.setattr(wsb, "check_chain", lambda p: None)
    monkeypatch.setattr(wsb, "_spelled_local", lambda p, what, drive=True: str(p))
    monkeypatch.setattr(wsb, "local_fixed_path", lambda p, what="": Path(tempfile.gettempdir()))
    assert "confirm it is the AIDO VHDX" in wsb_pilot.volume_spec("W:", 1024)["review"]
