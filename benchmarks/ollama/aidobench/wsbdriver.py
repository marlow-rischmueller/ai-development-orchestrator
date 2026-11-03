"""Minimal answer driver: stored worker answers -> objective tests in Windows Sandbox.

Phase-1 tool (03.11.2026), deliberately small; not wired into AIDO. Design and limits:
``docs/WSB_ANSWER_DRIVER_DESIGN_2026-11-02.md`` (corrected after review WSB10-EXT).

Per answer, strictly one after the other:

1. **Import:** the answer file is read from a local import folder - drive and chain checked,
   opened as itself, exactly one name (no hard link), size-limited - and the SHA-256 of
   exactly the bytes read must equal the ledger's hash. Only text is imported; no directory
   structure of the answer is ever copied.
2. **Workspaces:** ``scoring.score_worker`` (unchanged) builds two fresh workspaces on the
   host from the suite's own fixture and writes the answer's JSON edits as new text files
   (paths checked). Nothing of the answer runs on the host.
3. **Tests:** every pytest call of ``score_worker`` goes to ``WsbTestRunner``: the workspace
   is staged (no links, no hard links, limits) into a fresh per-run folder and tested in one
   fresh sandbox (``run_staged``). Only a *settled* run - VM verified as stopped, host-side
   client confirmed as ended, no stalled output call - yields an outcome; input and tool
   folders are compared afterwards. Anything else halts the whole series (``DriverHalt``).
4. **Record:** an append-only journal holds ids, hashes, code/tool/config digests, stop
   evidence and statuses. A result is **guest-reported**: test code and model code run in
   the same guest process and can forge it (``forged-valid``). It is provisional evidence for
   a benchmark, never an acceptance of the code.

Executing real answers needs an approval recorded in the manifest *and* ``execute=True``;
without it only ``plan`` (validation, hashes, parse) runs and no sandbox is started.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aido.engine.testrun import TestOutcome
from aido.sandbox import wsb, wsb_pilot
from aido.sandbox.wsb import (
    Launcher,
    SandboxRun,
    WsbError,
    WsbSettings,
    check_chain,
    local_fixed_path,
    open_regular_nofollow,
    run_staged,
    stage_run,
)
from aidobench import workerv2
from aidobench.scoring import parse_answer, score_worker
from aidobench.suite import Task, load_tasks

SCHEMA = 1
MAX_ANSWER_BYTES = 512 * 1024
MIN_FREE_RAM_MB = 6 * 1024
MIN_FREE_DISK_GB = 20
SHA256 = re.compile(r"^[0-9a-f]{64}$")
IDENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}$")
TRUST = "guest_reported"  # see module docstring; never "verified"
# Shown with every displayed result (WSB17-4).
DISCLOSURE = {
    "trust": TRUST,
    "provisional": True,
    "accepted": False,
    "limitation": (
        "guest-reported: model code and test code run in the same guest process and can "
        "forge a valid-looking report (forged-valid); the hidden-test count check is a "
        "plausibility check for claimed passes only, not proof. Never an acceptance of code."
    ),
    # WSB18-3: execution requires the approved fixed-size output volume; the 16 MiB
    # threshold and the host free-space floor stay polled (soft) checks on top of it.
    "host_output_bound": (
        "bounded by the size of the dedicated output volume (approved maximum, checked as a "
        "Windows virtual disk); 16 MiB threshold and free-space floor polled (soft)"
    ),
}
CODE_FILES = (
    Path(wsb.__file__),
    Path(wsb.__file__).with_name("wsb_guest.py"),
    Path(wsb_pilot.__file__),
    Path(__file__),
    Path(__file__).with_name("scoring.py"),
    Path(__file__).with_name("protocol.py"),
    Path(__file__).with_name("suite.py"),
)


class DriverHalt(RuntimeError):
    """The series stops here; nothing further may start until a person has looked."""


class Unscored(RuntimeError):
    """A sandbox run ended cleanly but without a pytest result of the guest."""

    def __init__(self, run_id: str, status: str, detail: str) -> None:
        super().__init__(f"{run_id}: {status}: {detail}")
        self.run_id, self.status, self.detail = run_id, status, detail
        # output_violation = the answer's code broke the output rules: a person looks at it.
        self.category = "boundary_violation" if status == "output_violation" else "infrastructure"


class ManifestError(ValueError):
    """The answer manifest is malformed; nothing was read or started."""


@dataclass(frozen=True)
class AnswerRef:
    """One stored answer, as recorded in the benchmark ledger."""

    entry: str  # ledger entry id (unique)
    campaign: str
    task_id: str
    model: str  # tag as recorded
    model_digest: str  # as recorded; "" = unknown (shown as unknown, never invented)
    answer_file: str  # file name inside the import folder (one plain name)
    answer_sha256: str

    @property
    def key(self) -> str:
        return f"{self.entry}:{self.answer_sha256}"


def all_tasks() -> dict[str, Task]:
    tasks = {t.id: t for t in load_tasks()}
    tasks.update({t.id: t for t in workerv2.load()})
    return tasks


def load_manifest(data: Any, tasks: dict[str, Task]) -> tuple[dict | None, list[AnswerRef]]:
    """Strict: schema, field types and patterns, worker tasks only, no duplicates."""
    if not isinstance(data, dict) or type(data.get("schema")) is not int:
        raise ManifestError("manifest schema must be 1")
    if data["schema"] != SCHEMA:
        raise ManifestError("manifest schema must be 1")
    if not set(data) <= {"schema", "approval", "answers", "expected_hidden_total", "release"}:
        raise ManifestError("unknown manifest field")
    release = data.get("release")
    if release is not None and not (
        isinstance(release, dict)
        and set(release) == RELEASE_KEYS
        and all(isinstance(release[k], str) for k in RELEASE_KEYS)
        and re.fullmatch(r"[0-9a-f]{40}", release["git_sha"])
        and SHA256.fullmatch(release["digest"])
        and SHA256.fullmatch(release["tools_digest"])
        and SHA256.fullmatch(release["output_volume"])
    ):
        raise ManifestError(
            "release must have git_sha (40 hex), digest, tools_digest, output_volume, python"
        )
    expected = data.get("expected_hidden_total", {})
    if not isinstance(expected, dict) or not all(
        k in tasks and tasks[k].role == "worker" and type(v) is int and v > 0
        for k, v in expected.items()
    ):
        raise ManifestError("expected_hidden_total: worker task id -> positive int")
    approval = data.get("approval")
    if approval is not None and not (
        isinstance(approval, dict)
        and set(approval) == {"by", "date", "scope"}
        and all(isinstance(approval[k], str) and approval[k].strip() for k in approval)
    ):
        raise ManifestError("approval must be null or have non-empty by, date and scope")
    answers = data.get("answers")
    if not isinstance(answers, list) or not answers:
        raise ManifestError("answers must be a non-empty list")
    refs: list[AnswerRef] = []
    seen_entries: set[str] = set()
    seen_pairs: set[tuple[str, str, str]] = set()
    fields = AnswerRef.__dataclass_fields__
    for index, item in enumerate(answers):
        if not isinstance(item, dict) or set(item) != set(fields):
            raise ManifestError(f"answer {index}: exactly the fields {sorted(fields)}")
        if not all(isinstance(item[k], str) for k in fields):
            raise ManifestError(f"answer {index}: every field must be a string")
        ref = AnswerRef(**item)
        for name in ("entry", "campaign", "task_id", "model"):
            if not IDENT.fullmatch(getattr(ref, name)):
                raise ManifestError(f"answer {index}: {name} malformed")
        if ref.model_digest and not re.fullmatch(r"[0-9a-f]{12,64}", ref.model_digest):
            raise ManifestError(f"answer {index}: model_digest malformed")
        if not SHA256.fullmatch(ref.answer_sha256):
            raise ManifestError(f"answer {index}: answer_sha256 must be 64 lowercase hex")
        if not wsb._plain_name(ref.answer_file) or not ref.answer_file.endswith((".md", ".json")):
            raise ManifestError(f"answer {index}: answer_file must be one plain .md/.json name")
        task = tasks.get(ref.task_id)
        if task is None or task.role != "worker":
            raise ManifestError(f"answer {index}: unknown worker task {ref.task_id}")
        pair = (ref.campaign, ref.task_id, ref.model)
        if ref.entry in seen_entries or pair in seen_pairs:
            raise ManifestError(f"answer {index}: duplicate entry or campaign/task/model")
        seen_entries.add(ref.entry)
        seen_pairs.add(pair)
        refs.append(ref)
    return approval, refs


def read_answer(folder: Path, ref: AnswerRef, *, max_bytes: int = MAX_ANSWER_BYTES) -> str:
    """The answer text, bound to the bytes actually read (WSB13-4): local fixed drive, chain
    checked from the root down, opened as itself, one name only, bounded, hash-checked."""
    check_chain(wsb._spelled_local(folder, "answer folder"))  # before resolving (WSB10-1)
    folder = local_fixed_path(folder, "answer folder")
    path = folder / ref.answer_file
    check_chain(path)
    fd = open_regular_nofollow(path)
    try:
        info = os.fstat(fd)
        if info.st_nlink != 1:
            raise WsbError(f"answer is a hard link: {ref.answer_file}")
        if info.st_size > max_bytes:
            raise WsbError(f"answer larger than {max_bytes} bytes: {ref.answer_file}")
        raw = b""
        while len(raw) <= max_bytes:
            chunk = os.read(fd, max_bytes + 1 - len(raw))
            if not chunk:
                break
            raw += chunk
    finally:
        os.close(fd)
    if len(raw) > max_bytes:
        raise WsbError(f"answer larger than {max_bytes} bytes: {ref.answer_file}")
    if hashlib.sha256(raw).hexdigest() != ref.answer_sha256:
        raise WsbError(f"answer hash differs from the ledger: {ref.answer_file}")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise WsbError(f"answer is not UTF-8: {ref.answer_file}") from exc


def code_digest() -> str:
    """sha256 over the driver, sandbox and scoring sources that decide a result."""
    digest = hashlib.sha256()
    for path in CODE_FILES:
        digest.update(path.name.encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def git_head() -> str:
    """Commit of the code tree, or "unknown"."""
    git = shutil.which("git")
    if git is None:
        return "unknown"
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [git, "-C", str(Path(__file__).parent), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    head = done.stdout.strip()
    return head if done.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", head) else "unknown"


# --- release binding (WSB18-1) ------------------------------------------------------------

RELEASE_SCOPE = ("src", "benchmarks/ollama", "pyproject.toml")
RELEASE_KEYS = {"git_sha", "digest", "python", "tools_digest", "output_volume"}
_IGNORED_OK = ("__pycache__/", ".pytest_cache/", ".ruff_cache/")  # never importable


class ReleaseError(DriverHalt):
    """The running code is not exactly the approved, clean release (WSB18-1)."""


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def check_loaded_modules(root: Path) -> None:
    """Every loaded ``aido``/``aidobench`` module comes from ``root`` (no stray copy, e.g. an
    editable install of another worktree shadowing the reviewed one)."""
    root = root.resolve()
    for name, module in list(sys.modules.items()):
        if name.split(".")[0] not in ("aido", "aidobench"):
            continue
        origin = getattr(module, "__file__", None)
        if origin is None:  # namespace package: nothing executes from it
            continue
        if root not in Path(origin).resolve().parents:
            raise ReleaseError(f"module {name} is loaded from outside the release tree")


def check_runtime(root: Path) -> None:
    """The interpreter may not read bytecode from the release tree (SUB18-M1): a stale or
    forged ``__pycache__`` would run code that the source check never saw. Required:
    ``python -X pycache_prefix=<folder outside the tree>`` (then in-tree caches are ignored)."""
    check_loaded_modules(root)
    prefix = getattr(sys, "pycache_prefix", None)
    if not prefix:
        raise ReleaseError("run with -X pycache_prefix=<folder outside the release tree>")
    resolved = Path(prefix).resolve()
    if resolved == root or root in resolved.parents:
        raise ReleaseError("pycache_prefix lies inside the release tree")


def _git(git: str, root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    # No inherited GIT_DIR/GIT_WORK_TREE/GIT_INDEX_FILE etc.: the tree at ``root`` decides.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [git, "-C", str(root), *args],
            input=stdin,
            capture_output=True,
            timeout=120,
            check=False,
            env=env,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ReleaseError(f"git failed: {type(exc).__name__}") from exc
    if done.returncode != 0:
        raise ReleaseError(f"git {args[0]} failed ({done.returncode})")
    return done.stdout


def release_identity(
    root: Path | None = None, *, git: str | None = "", check_modules: bool = True
) -> dict[str, Any]:
    """Identity of the running code, fail closed: exact commit, **clean** scope (no change, no
    untracked file, no ignored file except caches) and a digest over the bytes of every
    tracked file in ``RELEASE_SCOPE`` - all driver/sandbox/guest code, suites, tasks,
    hidden tests and fixtures. Raises ``ReleaseError`` on any doubt (no git = no release)."""
    root = (root or repo_root()).resolve()
    if check_modules:
        check_runtime(root)
    git = shutil.which("git") if git == "" else git
    if not git:
        raise ReleaseError("git is not available: provenance unknown")
    if root in Path(git).resolve().parents:  # SUB18-L2: never a git.exe from the tree itself
        raise ReleaseError("git resolves inside the release tree")
    sha = _git(git, root, "rev-parse", "HEAD").decode("ascii", "replace").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ReleaseError("HEAD is not a commit")
    status = _git(
        git,
        root,
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=all",
        "--ignored=matching",
        "--",
        *RELEASE_SCOPE,
    )
    for entry in filter(None, status.decode("utf-8", "replace").split("\0")):
        if entry.startswith("!! ") and any(
            "/" + part in "/" + entry[3:] for part in _IGNORED_OK
        ):  # anchored to a path component (SUB18-M1); with pycache_prefix never read anyway
            continue
        raise ReleaseError(f"release scope is not clean: {entry[:120]!r}")
    # The committed content (blob ids of HEAD) - the same in every worktree, whatever its line
    # endings; the clean status above guarantees that the files on disk are exactly these.
    tree = _git(git, root, "ls-tree", "-r", "-z", "HEAD", "--", *RELEASE_SCOPE)
    entries = []
    for item in filter(None, tree.decode("utf-8", "replace").split("\0")):
        meta, _tab, rel = item.partition("\t")
        mode, kind, oid = meta.split(" ")
        if kind != "blob" or mode not in ("100644", "100755"):
            raise ReleaseError(f"release scope holds a {kind} {mode}: {rel[:120]!r}")
        entries.append((rel, oid))
    files = sorted(entries)
    # A clean filter could make different bytes look committed (SUB18-M2): none may apply.
    attrs = _git(git, root, "check-attr", "--stdin", "-z", "filter", stdin=paths_z(files))
    fields = attrs.decode("utf-8", "replace").split("\0")
    for index in range(2, len(fields) - 1, 3):
        if fields[index] != "unspecified":
            raise ReleaseError(f"a git filter applies in the release scope: {fields[index - 2]!r}")
    # ``git status`` hides files flagged assume-unchanged/skip-worktree: hash every file on disk
    # as git would store it and require exactly the committed blob (WSB18-1).
    paths = "\n".join(rel for rel, _oid in files).encode("utf-8") + b"\n"
    on_disk = _git(git, root, "hash-object", "--stdin-paths", stdin=paths).decode().split()
    if len(on_disk) != len(files):
        raise ReleaseError("could not hash every file of the release scope")
    for (rel, oid), found in zip(files, on_disk, strict=True):
        if found != oid:
            raise ReleaseError(f"file on disk differs from the commit: {rel[:120]!r}")
    digest = hashlib.sha256()
    for rel, oid in files:
        digest.update(rel.encode() + b"\0" + oid.encode() + b"\n")
    return {
        "git_sha": sha,
        "digest": digest.hexdigest(),
        "files": len(files),
        "python": platform.python_version(),
    }


def paths_z(files: list[tuple[str, str]]) -> bytes:
    return b"".join(rel.encode("utf-8") + b"\0" for rel, _oid in files)


def output_volume_digest(spec: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode("utf-8")).hexdigest()


def approved_output_volume(root: Path, release: dict[str, Any]) -> dict[str, Any]:
    """WSB18-3: answers run only with the approved fixed-size output volume, checked now and
    again before every launch (``stage_run``/``recheck_staged``)."""
    spec = wsb.load_output_volume(root)
    if spec is None:
        raise ReleaseError("execution needs the dedicated output volume (output-volume.json)")
    if output_volume_digest(spec) != release.get("output_volume"):
        raise ReleaseError("output volume differs from the approved release")
    wsb.check_output_volume(spec)
    return spec


def check_release(approved: Any, identity: dict[str, Any]) -> None:
    """The approved release block must match the running identity exactly."""
    if not isinstance(approved, dict):
        raise ReleaseError("execution needs an approved release block in the manifest")
    for key in ("git_sha", "digest", "python"):
        if approved.get(key) != identity.get(key):
            raise ReleaseError(f"release {key} differs from the approved one")


class Journal:
    """Append-only JSON lines; one ``os.write`` per record, flushed to disk."""

    def __init__(self, path: Path) -> None:
        check_chain(path.parent)
        check_chain(path)
        self.path = path

    def records(self) -> list[dict[str, Any]]:
        if not os.path.lexists(self.path):
            return []
        with os.fdopen(open_regular_nofollow(self.path), "rb") as handle:
            if os.fstat(handle.fileno()).st_nlink != 1:
                raise WsbError("journal is a hard link")
            text = handle.read().decode("utf-8")
        found = []
        for number, line in enumerate(text.splitlines(), 1):
            try:
                record = json.loads(line)
            except ValueError as exc:
                raise WsbError(f"journal line {number} is not JSON") from exc
            if not isinstance(record, dict):
                raise WsbError(f"journal line {number} is not an object")
            found.append(record)
        return found

    def add(self, event: str, **facts: Any) -> None:
        record = {"event": event, "at": datetime.now(UTC).isoformat(), **facts}
        line = (json.dumps(record, sort_keys=True, default=str) + "\n").encode("utf-8")
        check_chain(self.path)
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0)
        fd = os.open(self.path, flags, 0o600)
        try:
            if os.fstat(fd).st_nlink != 1:
                raise WsbError("journal is a hard link")
            if os.write(fd, line) != len(line):
                raise WsbError("journal write incomplete; repair the journal before going on")
            os.fsync(fd)
        finally:
            os.close(fd)


def guest_args(argv: Sequence[str]) -> list[str]:
    """pytest arguments of a ``score_worker`` call for the guest: the interpreter prefix and
    the host-side ``--basetemp`` are dropped (the guest sets its own temp); everything else
    must pass the sandbox's argument pattern (checked again by ``stage_run``)."""
    args = list(argv)
    if len(args) < 3 or args[1:3] != ["-m", "pytest"]:
        raise WsbError("not a pytest call")
    rest = [a for a in args[3:] if not a.startswith("--basetemp=")]
    for arg in rest:
        if not wsb.PYTEST_ARGS.match(arg):
            raise WsbError(f"pytest argument refused: {arg!r}")
    return rest


class WsbTestRunner:
    """``TestRunner`` for ``score_worker``: one fresh Windows Sandbox per pytest call."""

    isolated = True
    trust = TRUST

    def __init__(
        self,
        *,
        root: Path,
        prefix: str,
        launcher: Launcher,
        journal: Journal,
        tools_digest: str,
        output_volume: dict[str, Any] | None = None,
        settings: WsbSettings | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        free_mb: Callable[[], int | None] = wsb._free_mb,
        context: dict[str, Any] | None = None,
    ) -> None:
        self.root, self.prefix, self.launcher, self.journal = root, prefix, launcher, journal
        self.tools_digest = tools_digest
        self.output_volume = output_volume
        self.settings = settings or WsbSettings()
        self.clock, self.sleep, self.free_mb = clock, sleep, free_mb
        self.context = dict(context or {})
        self.runs: list[dict[str, Any]] = []
        self.halted: str = ""

    def _halt(self, reason: str) -> DriverHalt:
        self.halted = reason
        return DriverHalt(reason)

    def run(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: float,
        log_path: Path | None,
        cancel: threading.Event,
    ) -> TestOutcome:
        if self.halted:
            raise DriverHalt(f"series halted earlier: {self.halted}")
        started = datetime.now(UTC)
        args = guest_args(argv)
        run_id = f"{self.prefix}-{len(self.runs) + 1}"
        settings = replace(self.settings, test_timeout=float(min(timeout, 600)))
        staged = stage_run(
            root=self.root,
            tools_dir=self.root / "tools",
            run_id=run_id,
            project=cwd,
            pytest_args=args,
            settings=settings,
            forbidden=[wsb_pilot.REPO],
            output_volume=self.output_volume,
        )
        input_digest = wsb_pilot.tree_digest(staged.input_dir)
        record: dict[str, Any] = {
            **self.context,
            "run_id": run_id,
            "pytest_args": args,
            "input_digest": input_digest,
            "config_sha256": hashlib.sha256(staged.config_xml.encode("utf-8")).hexdigest(),
            "tools_digest": self.tools_digest,
            "run_dir": str(staged.run_dir),
            "output_dir": str(staged.output_dir),  # on the dedicated volume (WSB18-3)
        }
        self.runs.append(record)
        self.journal.add("sandbox_start", **record)

        evidence_failed: list[str] = []

        def evidence(run: SandboxRun) -> None:  # also on an interrupt (on_result)
            record["sandbox"] = asdict(run)
            try:
                self.journal.add("sandbox_end", run_id=run_id, sandbox=asdict(run))
            except BaseException as exc:  # noqa: BLE001 - judged after the run (WSB15-4)
                evidence_failed.append(type(exc).__name__)
                raise

        def integrity() -> str:  # WSB18-5: after the verified stop, before the result is read
            problems = []
            if wsb_pilot.tree_digest(staged.input_dir) != input_digest:
                problems.append("input changed")
            if wsb_pilot.tree_digest(self.root / "tools") != self.tools_digest:
                problems.append("tools changed")
            return ", ".join(problems)

        run = run_staged(
            staged,
            launcher=self.launcher,
            settings=settings,
            clock=self.clock,
            sleep=self.sleep,
            cancelled=cancel.is_set,
            free_mb=self.free_mb,
            on_result=evidence,
            pre_read=integrity,
        )
        if evidence_failed:  # no durable stop evidence: nothing may follow (WSB15-4)
            raise self._halt(f"{run_id}: stop evidence not recorded ({evidence_failed[0]})")
        if run.status == "integrity_failed":  # nothing of the guest was read (WSB18-5)
            self.journal.add("integrity", run_id=run_id, problems=[run.problem])
            raise self._halt(f"{run_id}: {run.problem}")
        if not wsb_pilot.settled(run):
            raise self._halt(f"{run_id}: {run.status}: {run.problem}"[:400])
        problems = []
        if wsb_pilot.tree_digest(staged.input_dir) != input_digest:
            problems.append("input changed")
        if wsb_pilot.tree_digest(self.root / "tools") != self.tools_digest:
            problems.append("tools changed")
        if problems:
            self.journal.add("integrity", run_id=run_id, problems=problems)
            raise self._halt(f"{run_id}: {', '.join(problems)}")
        guest = (run.guest or {}).get("pytest") if run.status == "completed" else None
        if guest is None:
            # No pytest result from the guest: an infrastructure or boundary outcome, never a
            # test result of the answer (WSB15-3). score_worker is left; the answer is
            # recorded as unscored, without any pass/fail attribution.
            detail = (run.guest or {}).get("guest_error") or run.problem
            raise Unscored(run_id, run.status, f"{detail}"[:400])
        return TestOutcome(
            guest["status"],
            guest["exit_code"],
            tuple(argv),
            None,
            started,
            datetime.now(UTC),
            guest["output_tail"],
        )


def preflight_tools(root: Path) -> tuple[Path, str]:
    """Checked pilot root and the guest tools digest, which must equal its manifest."""
    root = wsb.check_pilot_root(root, forbidden=[wsb_pilot.REPO])
    manifest_path = root / "tools-manifest.json"
    check_chain(manifest_path)
    with os.fdopen(open_regular_nofollow(manifest_path), "rb") as handle:
        manifest = json.loads(handle.read().decode("utf-8"))
    digest = wsb_pilot.tree_digest(root / "tools")
    if digest != manifest.get("digest"):
        raise DriverHalt("tool folder differs from its manifest")
    return root, digest


def preflight(
    root: Path,
    launcher: Launcher,
    *,
    free_mb: Callable[[], int | None] = wsb._free_mb,
    disk_free: Callable[[str], int] = lambda p: shutil.disk_usage(p).free,
) -> tuple[Path, str]:
    """Before any start: pilot root, tools digest = manifest, wsb.exe, no sandbox running,
    enough RAM and disk. Returns (checked root, tools digest); raises DriverHalt."""
    root, digest = preflight_tools(root)
    if not launcher.available():
        raise DriverHalt("wsb.exe is not available")
    if launcher.any_running():
        raise DriverHalt("a Windows Sandbox is already running")
    free = free_mb()
    if free is not None and free < MIN_FREE_RAM_MB:
        raise DriverHalt(f"only {free} MB RAM free (need {MIN_FREE_RAM_MB})")
    system = os.environ.get("SYSTEMDRIVE", "C:") + "\\"
    if disk_free(system) < MIN_FREE_DISK_GB * 1024**3:
        raise DriverHalt(f"less than {MIN_FREE_DISK_GB} GB free on {system}")
    return root, digest


def plan(manifest: Any, answer_folder: Path) -> dict[str, Any]:
    """Without any sandbox: manifest, answer bytes and hashes, JSON parse, edit count."""
    tasks = all_tasks()
    approval, refs = load_manifest(manifest, tasks)
    rows = []
    for ref in refs:
        row: dict[str, Any] = {"entry": ref.entry, "task": ref.task_id, "model": ref.model}
        try:
            answer, error = parse_answer(read_answer(answer_folder, ref))
        except (WsbError, OSError) as exc:
            row.update(ok=False, problem=f"{type(exc).__name__}: {exc}"[:300])
        else:
            edits = (answer or {}).get("edits")
            row.update(
                ok=True,
                parse_error=error,
                edits=len(edits) if isinstance(edits, list) else None,
            )
        rows.append(row)
    return {"approval": approval, "answers": rows, "ok": all(r["ok"] for r in rows)}


def run_series(
    manifest: Any,
    *,
    answer_folder: Path,
    root: Path,
    journal: Journal,
    launcher: Launcher,
    execute: bool,
    acknowledge_halt: bool = False,
    retry_unscored: bool = False,
    settings: WsbSettings | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    free_mb: Callable[[], int | None] = wsb._free_mb,
    disk_free: Callable[[str], int] = lambda p: shutil.disk_usage(p).free,
    stamp: str | None = None,
    lock_path: Path | None = None,
    release: Callable[[], dict[str, Any]] = release_identity,
) -> dict[str, Any]:
    """Score every not-yet-recorded answer, one after the other; stop at the first halt."""
    tasks = all_tasks()
    approval, refs = load_manifest(manifest, tasks)
    if not execute or approval is None:
        raise DriverHalt("execution needs an approval in the manifest and execute=True")
    # SUB-M1 (internal review of 2459f5e): without a reference count a forged pass would be
    # counted unchecked - executing needs one for every task of the manifest.
    expected = manifest.get("expected_hidden_total") or {}
    missing = sorted({ref.task_id for ref in refs} - set(expected))
    if missing:
        raise DriverHalt(f"execution needs expected_hidden_total for every task: {missing[:5]}")
    # WSB18-1: the exact approved, clean release - before the lock, the journal or a sandbox.
    identity = release()
    check_release(manifest.get("release"), identity)
    # WSB17-1: journal admission and every sandbox of the series under one machine-wide
    # lock of cooperating processes (pilot and driver).
    with wsb.ExclusiveLock(lock_path):
        history = journal.records()
        open_issues = unresolved(history)
        if open_issues and not acknowledge_halt:
            raise DriverHalt(
                "the journal holds unresolved states; look at them, then acknowledge explicitly: "
                + "; ".join(open_issues[:5])
            )
        finished = {"answer_done"} | (set() if retry_unscored else {"answer_unscored"})
        done = {r["key"] for r in history if r.get("event") in finished}
        root, tools_digest = preflight(root, launcher, free_mb=free_mb, disk_free=disk_free)
        if tools_digest != manifest["release"]["tools_digest"]:
            raise ReleaseError("guest tools differ from the approved release")
        output_volume = approved_output_volume(root, manifest["release"])
        if open_issues:
            journal.add("acknowledged", issues=open_issues)
        # Run ids never collide with an earlier invocation (a run folder is never reused).
        stamp = (stamp or datetime.now(UTC).strftime("%Y%m%d-%H%M%S")) + "-" + secrets.token_hex(3)
        session = {
            "code_digest": code_digest(),
            "git_head": git_head(),
            "tools_digest": tools_digest,
        }
        journal.add(
            "series_start", approval=approval, answers=len(refs), release=identity, **session
        )
        results = []
        for number, ref in enumerate(refs, 1):
            if ref.key in done:
                continue
            if release() != identity:  # SUB18-L3: same release before every answer
                journal.add("halt", key=ref.key, reason="release changed during the series")
                results.append({"key": ref.key, "halted": "release changed during the series"})
                break
            context = {"key": ref.key, **asdict(ref), **session}
            journal.add("answer_start", **context)
            runner = WsbTestRunner(
                root=root,
                prefix=f"a{stamp}-{number:02d}".lower(),
                launcher=launcher,
                journal=journal,
                tools_digest=tools_digest,
                output_volume=output_volume,
                settings=settings,
                clock=clock,
                sleep=sleep,
                free_mb=free_mb,
                context={"key": ref.key},
            )
            try:
                text = read_answer(answer_folder, ref)
                scored = score_worker(tasks[ref.task_id], text, runner=runner)
            except Unscored as exc:
                unscored = {
                    **DISCLOSURE,  # WSB18-6: every answer-level record carries it
                    "key": ref.key,
                    "category": exc.category,
                    "status": exc.status,
                    "detail": exc.detail,
                    "sandbox_runs": [r["run_id"] for r in runner.runs],
                }
                journal.add("answer_unscored", **unscored)
                results.append({**unscored, "unscored": True})
                continue
            except DriverHalt as exc:
                journal.add("halt", key=ref.key, reason=str(exc)[:400])
                results.append({"key": ref.key, "halted": str(exc)[:400]})
                break
            except (WsbError, OSError) as exc:
                reason = f"{type(exc).__name__}: {exc}"[:400]
                journal.add("halt", key=ref.key, reason=reason)
                results.append({"key": ref.key, "halted": reason})
                break
            except BaseException as exc:  # noqa: BLE001 - Ctrl+C: recorded, then re-raised
                journal.add("interrupted", key=ref.key, reason=type(exc).__name__)
                raise
            hidden = scored.get("hidden_tests") or {}
            want = (manifest.get("expected_hidden_total") or {}).get(ref.task_id)
            # Plausibility only (a forged report can print any count): the collected hidden tests
            # must match the reference run of the same task; None = no reference count given.
            # Applies only where hidden tests ran: a protocol failure (no JSON, no edits)
            # never reaches the sandbox and is a scored failure, not "implausible" (WSB17-2).
            ran = bool(hidden)
            plausible = None if want is None or not ran else hidden.get("total") == want
            # The count guards a claimed *pass* only (that is what a forged report fakes); an
            # implausible failure stays a failure and never leaves the denominator (WSB17-2).
            claimed_pass = scored.get("passed") is True
            outcome = {
                "key": ref.key,
                "plausible": plausible,
                "valid": not (claimed_pass and plausible is False),
                **DISCLOSURE,  # never an acceptance of the code (WSB18-6: incl. limitation)
                "sandbox_runs": [r["run_id"] for r in runner.runs],
                "scored": scored,
            }
            journal.add("answer_done", **outcome)
            results.append(outcome)
        return {
            **DISCLOSURE,
            "results": results,
            "halted": any("halted" in r for r in results),
            "unscored": sum(1 for r in results if r.get("unscored")),
        }


def unresolved(history: list[dict[str, Any]]) -> list[str]:
    """States since the last ``acknowledged`` record that forbid an automatic restart
    (WSB15-2): a halt, an interrupt, a sandbox run without durable end evidence (crash) or
    with an unsettled end, an answer started but never finished."""
    last = max((i for i, r in enumerate(history) if r.get("event") == "acknowledged"), default=-1)
    issues: list[str] = []
    started: dict[str, int] = {}
    answers: dict[str, int] = {}
    for index, record in enumerate(history[last + 1 :], last + 1):
        event = record.get("event")
        if event in ("halt", "interrupted", "integrity"):
            issues.append(f"{event} at line {index + 1}")
        elif event == "sandbox_start":
            started[str(record.get("run_id"))] = index
        elif event == "sandbox_end":
            run_id = str(record.get("run_id"))
            started.pop(run_id, None)
            run = record.get("sandbox") or {}
            settled = (
                run.get("stopped") is True
                and run.get("cleanup_complete") is True
                and run.get("io_stalled") is False
            )
            if not settled:
                issues.append(f"unsettled sandbox {run_id} ({run.get('status')})")
        elif event == "answer_start":
            answers[str(record.get("key"))] = index
        elif event in ("answer_done", "answer_unscored"):
            answers.pop(str(record.get("key")), None)
    issues += [f"sandbox {run_id} without end evidence" for run_id in started]
    issues += [f"answer {key} not finished" for key in answers]
    return issues


def calibrate(runner: Any, task_ids: Sequence[str] | None = None) -> dict[str, Any]:
    """Hidden-test counts of the suite's own reference solutions (``expected_hidden_total``).

    Runs only reference code written for the suite, like ``workerv2 self-check`` (trusted
    host runner); never a model answer. A task whose reference does not pass is reported and
    left out of the counts."""
    tasks = all_tasks()
    chosen = sorted(task_ids or [t for t, task in tasks.items() if task.role == "worker"])
    counts: dict[str, int] = {}
    problems: dict[str, str] = {}
    for task_id in chosen:
        scored = score_worker(
            tasks[task_id], workerv2.reference_answer(tasks[task_id]), runner=runner
        )
        hidden = scored.get("hidden_tests") or {}
        if scored.get("passed") and hidden.get("total", 0) > 0:
            counts[task_id] = int(hidden["total"])
        else:
            problems[task_id] = "reference does not pass"
    return {"expected_hidden_total": counts, "problems": problems}


def reference_manifest(folder: Path, task_ids: Sequence[str]) -> dict[str, Any]:
    """Answer files and a manifest made from the suite's *reference* solutions: the first
    supervised sandbox trial checks the whole chain (toolchain in the guest, counts, stop
    evidence) with trusted code before any model answer. ``approval`` stays null; the user
    fills it in. Files are created new (never overwritten)."""
    tasks = all_tasks()
    folder = local_fixed_path(folder, "answer folder")
    check_chain(folder)
    answers = []
    for task_id in task_ids:
        task = tasks.get(task_id)
        if task is None or task.role != "worker":
            raise ManifestError(f"unknown worker task {task_id}")
        data = workerv2.reference_answer(task).encode("utf-8")
        name = f"reference-{task_id}.json"
        with open(folder / name, "xb") as handle:
            handle.write(data)
        answers.append(
            {
                "entry": f"reference-{task_id}",
                "campaign": "reference-trial",
                "task_id": task_id,
                "model": "reference",
                "model_digest": "",
                "answer_file": name,
                "answer_sha256": hashlib.sha256(data).hexdigest(),
            }
        )
    return {"schema": SCHEMA, "approval": None, "answers": answers}


def export_campaign(store: Any, campaign: str, folder: Path) -> dict[str, Any]:
    """Worker answers of ``campaign`` that wait for the sandbox (``PENDING_SANDBOX``) as
    answer files in a local import folder plus a manifest (``approval`` null). The bytes are
    copied as stored - never parsed, never executed - and hashed; files are created new, never
    overwritten. Reads the result store only (no model call)."""
    folder = local_fixed_path(folder, "answer folder")
    check_chain(folder)
    tasks = all_tasks()
    found: list[tuple[dict[str, str], bytes]] = []
    skipped: list[str] = []
    base = f"campaigns/{campaign}/cases"
    for model_dir in store.list_dirs(base):
        for task_id in store.list_dirs(f"{base}/{model_dir}"):
            rel = f"{base}/{model_dir}/{task_id}"
            verdict = store.read_json(f"{rel}/verdict.json")
            claim = store.read_json(f"{rel}/claim.json")
            if not isinstance(verdict, dict) or not isinstance(claim, dict):
                skipped.append(f"{rel}: verdict or claim unreadable")
                continue
            if verdict.get("role") != "worker" or verdict.get("status") != "PENDING_SANDBOX":
                continue
            data = store.read_bytes(f"{rel}/response.md")
            if data is None or len(data) > MAX_ANSWER_BYTES:
                skipped.append(f"{rel}: response missing or too large")
                continue
            digest = str(claim.get("digest") or verdict.get("digest") or "")
            digest = digest.removeprefix("sha256:")
            sha = hashlib.sha256(data).hexdigest()
            entry = {
                "entry": f"{campaign}/{model_dir}/{task_id}",
                "campaign": campaign,
                "task_id": task_id,
                "model": str(claim.get("model") or verdict.get("model") or ""),
                "model_digest": digest if re.fullmatch(r"[0-9a-f]{12,64}", digest) else "",
                "answer_file": f"{len(found) + 1:03d}-{sha[:12]}-{task_id}.md",
                "answer_sha256": sha,
            }
            try:  # each entry must pass the driver's own strict check (SUB-4)
                load_manifest({"schema": SCHEMA, "answers": [entry]}, tasks)
            except ManifestError as exc:
                skipped.append(f"{rel}: {exc}")
                continue
            found.append((entry, data))
    if not found:
        raise ManifestError("no exportable PENDING_SANDBOX worker answers in this campaign")
    manifest = {"schema": SCHEMA, "approval": None, "answers": [e for e, _ in found]}
    load_manifest(manifest, tasks)  # also across entries (duplicates), before any file
    taken = [e["answer_file"] for e, _ in found if os.path.lexists(folder / e["answer_file"])]
    if taken:
        raise ManifestError(f"answer files already exist (never overwritten): {taken[:3]}")
    for entry, data in found:
        with open(folder / entry["answer_file"], "xb") as handle:
            handle.write(data)
    return {"manifest": manifest, "skipped": skipped}


def summary(records: list[dict[str, Any]], plans: Sequence[dict[str, Any]] = ()) -> dict:
    """Driver journal (+ frozen campaign plans for the wording) -> ``workerv2.summarize``.

    One row per answer key - its **last** terminal record after its last start (a retried
    answer is never counted twice, SUB-1). ``passed`` only from ``answer_done`` with
    ``valid is True`` and a boolean ``passed``; ``answer_unscored`` and implausible results
    count as unscored (None), never as a failure. The values stay guest-reported and
    provisional."""
    tasks = all_tasks()
    started: dict[str, dict[str, Any]] = {}
    final: dict[str, dict[str, Any]] = {}
    for record in records:
        key = record.get("key") if isinstance(record, dict) else None
        if not isinstance(key, str):
            continue
        event = record.get("event")
        if event == "answer_start":
            started[key] = record
            final.pop(key, None)  # a new attempt replaces any earlier outcome
        elif event in ("answer_done", "answer_unscored") and key in started:
            final[key] = record
    variants: dict[tuple[str, str, str], str] = {}
    for plan in plans:
        for model in plan.get("models") or []:
            for task_id, variant in (model.get("variants") or {}).items():
                variants[(str(plan.get("campaign")), str(model.get("tag")), task_id)] = variant
    rows = []
    for key, record in final.items():
        ref = started[key]
        task = tasks.get(str(ref.get("task_id")))
        if task is None:
            continue
        passed = None
        if record.get("event") == "answer_done" and record.get("valid") is True:
            value = (record.get("scored") or {}).get("passed")
            passed = value if isinstance(value, bool) else None
        rows.append(
            {
                "model": ref.get("model"),
                "task": task.id,
                "variant": variants.get(
                    (str(ref.get("campaign")), str(ref.get("model")), task.id), "single"
                ),
                "difficulty": task.difficulty,
                "family": task.spec.get("family", task.id),
                "passed": passed,
            }
        )
    return {**DISCLOSURE, **workerv2.summarize(rows)}


def load_json(path: Path) -> Any:
    check_chain(path)
    with os.fdopen(open_regular_nofollow(path), "rb") as handle:
        return json.loads(handle.read(MAX_ANSWER_BYTES * 4).decode("utf-8"))
