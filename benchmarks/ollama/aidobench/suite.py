"""Benchmark tasks: loading, validation helpers and materializing their workspaces."""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BENCH_ROOT = Path(__file__).resolve().parents[1]
TASKS_DIR = BENCH_ROOT / "tasks"
FIXTURES_DIR = BENCH_ROOT / "fixtures"
# Separately versioned task sets (e.g. corrected tasks under new ids). Never part of the
# 20-task suite above, its digest or its campaigns; used only by focused campaigns.
SUITES_DIR = BENCH_ROOT / "suites"
_SUITE_ID = re.compile(r"[a-z0-9][a-z0-9.-]{0,63}")
ROLES = ("planner", "worker", "reviewer")
DIFFICULTIES = ("easy", "medium", "hard")
KINDS = ("task", "control")
_IGNORED = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache")


@dataclass(frozen=True)
class Task:
    id: str
    path: Path
    spec: dict[str, Any]

    @property
    def role(self) -> str:
        return str(self.spec["role"])

    @property
    def difficulty(self) -> str:
        return str(self.spec["difficulty"])

    @property
    def kind(self) -> str:
        return str(self.spec.get("kind", "task"))

    @property
    def variants(self) -> dict[str, str]:
        """Statement files of tasks offered in several wordings (e.g. goal vs. detailed)."""
        return dict(self.spec.get("variants") or {})

    @property
    def statement(self) -> str:
        """``task.md``; a task with variants has none and must name its variant."""
        if self.variants and not (self.path / "task.md").is_file():
            raise ValueError(f"{self.id}: choose a variant ({', '.join(self.variants)})")
        return (self.path / "task.md").read_text(encoding="utf-8")

    def statement_for(self, variant: str | None) -> str:
        if variant is None:
            return self.statement
        if variant not in self.variants:
            raise ValueError(f"{self.id} has no variant {variant!r}")
        return (self.path / self.variants[variant]).read_text(encoding="utf-8")

    @property
    def fixture(self) -> Path:
        """The suite's own fixture of that name if it has one, else the shared fixture."""
        name = str(self.spec["fixture"])
        local = self.path.parent.parent / "fixtures" / name
        return local if local.is_dir() else FIXTURES_DIR / name

    def reference_json(self, key: str) -> dict[str, Any]:
        return json.loads((self.path / self.spec["objective"][key]).read_text(encoding="utf-8"))


def load_tasks(root: Path = TASKS_DIR) -> list[Task]:
    tasks = []
    for spec_path in sorted(root.glob("*/task.json")):
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        tasks.append(Task(spec["id"], spec_path.parent, spec))
    return tasks


def problems(task: Task) -> list[str]:
    """Structural problems of one task definition (empty if it is usable)."""
    found = []
    spec = task.spec
    if spec.get("id") != task.path.name:
        found.append("id differs from the directory name")
    if spec.get("role") not in ROLES:
        found.append(f"unknown role {spec.get('role')!r}")
    if spec.get("difficulty") not in DIFFICULTIES:
        found.append(f"unknown difficulty {spec.get('difficulty')!r}")
    if task.kind not in KINDS:
        found.append(f"unknown kind {task.kind!r}")
    if task.variants:
        missing = [v for v, f in task.variants.items() if not (task.path / f).is_file()]
        if missing:
            found.append(f"variant statement(s) missing: {', '.join(missing)}")
    elif not (task.path / "task.md").is_file():
        found.append("task.md is missing")
    if not task.fixture.is_dir():
        found.append(f"fixture {spec.get('fixture')!r} is missing")
    objective = spec.get("objective") or {}
    needed = {
        "worker": "hidden_tests",
        "reviewer": "known_defects",
        "planner": "plan_checks",
    }.get(task.role)
    if needed and not (task.path / str(objective.get(needed, ""))).exists():
        found.append(f"objective {needed!r} does not exist")
    return found


def materialize(
    task: Task, dest: Path, *, reference: bool = False, hidden_tests: bool = False
) -> Path:
    """Copy fixture + overlay (+ worker reference solution, + hidden tests) to ``dest``."""
    shutil.copytree(task.fixture, dest, ignore=_IGNORED)
    overlay = task.path / "overlay"
    if overlay.is_dir():
        shutil.copytree(overlay, dest, dirs_exist_ok=True, ignore=_IGNORED)
    if reference and task.role == "worker":
        shutil.copytree(task.path / "reference", dest, dirs_exist_ok=True, ignore=_IGNORED)
    if hidden_tests and task.role == "worker":
        for test in sorted((task.path / task.spec["objective"]["hidden_tests"]).glob("*.py")):
            shutil.copy2(test, dest / "tests" / test.name)
    return dest


def project_files(root: Path) -> dict[str, str]:
    """Readable text files of a materialized project, keyed by POSIX relative path."""
    files = {}
    for path in sorted(root.rglob("*")):
        if (
            path.is_file()
            and "__pycache__" not in path.parts
            and path.suffix
            in (
                ".py",
                ".md",
                ".toml",
                ".txt",
            )
        ):
            files[path.relative_to(root).as_posix()] = path.read_text(encoding="utf-8")
    return files


def change_of(task: Task) -> tuple[str, list[str], dict[str, str]]:
    """Reviewer tasks: unified diff fixture → overlay, changed paths, changed files' new text."""
    before = project_files(task.fixture)
    after = dict(before)
    overlay = task.path / "overlay"
    for path in sorted(overlay.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            after[path.relative_to(overlay).as_posix()] = path.read_text(encoding="utf-8")
    changed = [p for p in sorted(after) if before.get(p) != after[p]]
    diff = []
    for path in changed:
        old = before.get(path)
        diff += difflib.unified_diff(
            [] if old is None else old.splitlines(keepends=True),
            after[path].splitlines(keepends=True),
            fromfile="/dev/null" if old is None else f"a/{path}",
            tofile=f"b/{path}",
        )
    return "".join(diff), changed, {p: after[p] for p in changed}


def anchor_line(text: str, anchor: str) -> int | None:
    """1-based line of the first line containing ``anchor``."""
    for number, line in enumerate(text.splitlines(), start=1):
        if anchor in line:
            return number
    return None


def suite_digest(root: Path = BENCH_ROOT) -> str:
    """SHA-256 over all task and fixture files: identifies the exact suite a run used."""
    digest = hashlib.sha256()
    for base in (root / "tasks", root / "fixtures"):
        for path in sorted(base.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                digest.update(path.relative_to(root).as_posix().encode())
                digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def extra_suite(suite_id: str) -> tuple[Path, dict[str, Any]]:
    """(tasks folder, manifest) of a separately versioned suite under ``suites/``."""
    if not _SUITE_ID.fullmatch(suite_id):
        raise ValueError(f"invalid suite id {suite_id!r}")
    root = SUITES_DIR / suite_id
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file() or not (root / "tasks").is_dir():
        raise ValueError(f"unknown suite {suite_id!r}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("suite_id") != suite_id:
        raise ValueError(f"suite {suite_id!r}: manifest names {manifest.get('suite_id')!r}")
    return root / "tasks", manifest


def extra_suite_digest(suite_id: str) -> str:
    """SHA-256 over the suite's manifest, tasks and every fixture they use (LF-normalized)."""
    tasks_dir, _ = extra_suite(suite_id)
    tasks = load_tasks(tasks_dir)
    digest = hashlib.sha256()
    bases = [tasks_dir.parent / "manifest.json", tasks_dir]
    bases += sorted({t.fixture for t in tasks})
    for base in bases:
        paths = [base] if base.is_file() else sorted(base.rglob("*"))
        for path in paths:
            if path.is_file() and "__pycache__" not in path.parts:
                digest.update(path.relative_to(BENCH_ROOT).as_posix().encode())
                digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()
