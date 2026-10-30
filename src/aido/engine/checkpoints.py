"""Verified project checkpoints and controlled, loss-free restoring.

A *checkpoint* is a commit AIDO itself has verified: the base commit a run
started from, and every task commit that passed the tests and the review gate
and was fast-forwarded onto the run's integration branch. Nothing else counts,
because only for these commits AIDO holds matching test and review records.

Restoring moves the integration branch of the **latest finished run** back to
one of its checkpoints. It is designed so that code, Git and AIDO's state fit
together afterwards and nothing is lost:

* a preview names every task that is undone and what happens to it,
* the current head is kept under ``refs/aido/backup/<run>/<n>`` (undo possible),
* the branch moves by compare-and-set (refused if it changed meanwhile),
* undone tasks go back to the queue in the same database transaction; their
  old evidence stays in the history, but it never approves a new commit,
* refused if the run is still open, a later run builds on it, or the undone
  commits are already in the base branch (then only a new change can undo them).

The local completion into the base branch can be undone the same way, as long
as the branch still points at what AIDO put there.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aido.engine.advisory import binding_reviews
from aido.git.repo import GitError, GitRepo
from aido.models import Run, Verdict
from aido.storage.engine import NotFoundError

if TYPE_CHECKING:
    from aido.engine.scheduler import Orchestrator


class RestoreError(Exception):
    """Restoring was refused; the message is safe to show to the user (German)."""


# Restores and undos change a branch and AIDO's state together; one at a time per process.
_LOCK = threading.Lock()


def _checked_out_at(repo: GitRepo, branch: str) -> str | None:
    holder = next(
        (w for w in repo.worktrees() if w.get("branch") == branch and w.get("path")), None
    )
    return str(holder["path"]) if holder else None


def _repo(orch: Orchestrator, project_id: str) -> GitRepo:
    return orch._git(Path(orch.store.project_path(project_id)))  # noqa: SLF001


def run_checkpoints(orch: Orchestrator, run: Run) -> list[dict[str, Any]]:
    """The run's verified states in order: its base, then each integrated task commit."""
    store = orch.store
    order = {
        e.task_id: e.id
        for e in store.events(run_id=run.id, limit=5000)
        if e.type == "integrated" and e.task_id
    }
    tasks = sorted(
        (t for t in store.list_tasks(run.project_id) if t.run_id == run.id and t.integrated_sha),
        key=lambda t: order.get(t.id, 0),
    )
    points: list[dict[str, Any]] = [
        {"sha": run.base_sha, "kind": "base", "label": f"Ausgangsstand ({run.base_branch})"}
    ]
    for task in tasks:
        sha = task.integrated_sha or ""
        latest: dict[str, str] = {}
        for test in store.test_executions(task_id=task.id, sha=sha):
            latest[test.command_id] = test.status
        reviews = binding_reviews(store.reviews(task_id=task.id, sha=sha))
        approved = [r for r in reviews if r.verdict is Verdict.APPROVED]
        points.append(
            {
                "sha": sha,
                "kind": "task",
                "task_key": task.key,
                "task_id": task.id,
                "label": f"{task.key} {task.title}",
                "tests": latest,
                "review": approved[-1].harness if approved else None,
                "verified": bool(latest)
                and all(s == "passed" for s in latest.values())
                and bool(approved),
            }
        )
    return points


def overview(orch: Orchestrator, project_id: str) -> dict[str, Any]:
    store = orch.store
    repo = _repo(orch, project_id)
    latest_finished = store.last_finished_run(project_id)
    open_run = store.open_run_for_project(project_id)
    runs = []
    last_verified = None
    for run in store.list_runs(project_id, limit=10):
        points = run_checkpoints(orch, run)
        head = repo.try_rev_parse(f"refs/heads/{run.integration_branch}")
        base_head = repo.try_rev_parse(f"refs/heads/{run.base_branch}")
        for point in points:
            point["current"] = point["sha"] == head
            point["in_base"] = bool(base_head) and repo.is_ancestor(point["sha"], base_head)
        verified = [p for p in points if p["kind"] == "task" and p["verified"]]
        if last_verified is None and verified:
            last_verified = {**verified[-1], "run_id": run.id}
        restorable = (
            open_run is None
            and latest_finished is not None
            and latest_finished.id == run.id
            and head == run.integration_sha
        )
        runs.append(
            {
                "run_id": run.id,
                "state": run.state.value,
                "integration_branch": run.integration_branch,
                "head": head,
                "checkpoints": points,
                "restorable": restorable,
                "finalizations": store.finalizations(run.id),
            }
        )
    return {"last_verified": last_verified, "runs": runs}


def _plan(orch: Orchestrator, run: Run, sha: str) -> tuple[GitRepo, str, list[dict[str, Any]]]:
    store = orch.store
    if run.is_open:
        raise RestoreError("Der Run läuft noch – bitte erst stoppen und schließen.")
    if store.open_run_for_project(run.project_id) is not None:
        raise RestoreError("Für das Projekt läuft gerade ein Run.")
    latest = store.last_finished_run(run.project_id)
    if latest is None or latest.id != run.id:
        raise RestoreError(
            "Nur der zuletzt beendete Run kann zurückgesetzt werden – spätere Runs bauen "
            "auf seinem Stand auf."
        )
    repo = _repo(orch, run.project_id)
    head = repo.try_rev_parse(f"refs/heads/{run.integration_branch}")
    if head != run.integration_sha:
        raise RestoreError(
            f"{run.integration_branch} wurde außerhalb von AIDO verändert – kein Zurücksetzen."
        )
    if (path := _checked_out_at(repo, run.integration_branch)) is not None:
        raise RestoreError(
            f"{run.integration_branch} ist in {path} ausgecheckt. Bitte dort zuerst einen anderen "
            "Branch auschecken – sonst stünden die zurückgenommenen Änderungen als ungespeichert "
            "im Ordner."
        )
    points = run_checkpoints(orch, run)
    shas = [p["sha"] for p in points]
    if sha not in shas:
        raise RestoreError("Das ist kein geprüfter Checkpoint dieses Runs.")
    if sha == head:
        raise RestoreError("Der Integrationsbranch steht bereits auf diesem Checkpoint.")
    undone = points[shas.index(sha) + 1 :]
    base_head = repo.try_rev_parse(f"refs/heads/{run.base_branch}")
    merged = [p for p in undone if base_head and repo.is_ancestor(p["sha"], base_head)]
    if merged:
        raise RestoreError(
            f"{', '.join(p['task_key'] for p in merged)} ist bereits in {run.base_branch} "
            "übernommen. Zurücksetzen würde dort nichts ändern; bitte die Übernahme zuerst "
            "rückgängig machen oder eine neue Aufgabe für die Änderung anlegen."
        )
    return repo, head, undone


def restore_preview(orch: Orchestrator, run_id: str, sha: str) -> dict[str, Any]:
    run = orch.store.get_run(run_id)
    _, head, undone = _plan(orch, run, sha)
    return {
        "run_id": run.id,
        "branch": run.integration_branch,
        "from_sha": head,
        "to_sha": sha,
        "undone_tasks": [
            {"key": p["task_key"], "label": p["label"], "sha": p["sha"]} for p in undone
        ],
        "explain": [
            f"{run.integration_branch} wird von {head[:12]} auf {sha[:12]} zurückgesetzt.",
            "Diese Aufgaben kommen zurück in die Warteschlange und werden beim nächsten Run neu "
            "umgesetzt, getestet und geprüft: " + ", ".join(p["task_key"] for p in undone) + ".",
            f"Der bisherige Stand bleibt als Sicherung erhalten (refs/aido/backup/{run.id}/…).",
            f"{run.base_branch} und Ihre Arbeitskopie bleiben unverändert.",
        ],
    }


def restore(
    orch: Orchestrator, run_id: str, sha: str, *, confirm: bool, expected_head: str
) -> dict[str, Any]:
    if not confirm:
        raise RestoreError("Bitte das Zurücksetzen ausdrücklich bestätigen.")
    with _LOCK:
        return _restore(orch, run_id, sha, expected_head)


def _restore(orch: Orchestrator, run_id: str, sha: str, expected_head: str) -> dict[str, Any]:
    run = orch.store.get_run(run_id)
    repo, head, undone = _plan(orch, run, sha)
    if expected_head != head:
        raise RestoreError("Der Stand hat sich seit der Vorschau geändert – bitte neu laden.")
    backups = repo.run(
        "for-each-ref", "--format=%(refname)", f"refs/aido/backup/{run.id}/", check=False
    ).stdout.split()
    backup = f"refs/aido/backup/{run.id}/{len(backups) + 1}"
    # The intent names the exact move; only with it can recovery finish an interrupted restore.
    intent = _intent_path(orch, run.id)
    intent.parent.mkdir(parents=True, exist_ok=True)
    intent.write_text(
        json.dumps({"run_id": run.id, "from": head, "to": sha, "backup": backup}),
        encoding="utf-8",
    )
    try:
        repo.run("update-ref", "-m", "aido: backup before restoring a checkpoint", backup, head, "")
        repo.run(
            "update-ref",
            "-m",
            f"aido: restore checkpoint {sha[:12]}",
            f"refs/heads/{run.integration_branch}",
            sha,
            head,
        )
    except GitError as exc:
        intent.unlink(missing_ok=True)
        raise RestoreError(f"Git hat das Zurücksetzen abgelehnt: {exc}") from exc
    try:
        _record(orch, run, head, sha, backup, undone)
        intent.unlink(missing_ok=True)
    except Exception as exc:
        # Keep Git and AIDO's state together: move the branch back (compare-and-set).
        repo.run(
            "update-ref",
            "-m",
            "aido: undo incomplete restore",
            f"refs/heads/{run.integration_branch}",
            head,
            sha,
            check=False,
        )
        intent.unlink(missing_ok=True)
        raise RestoreError(
            "Der Zustand konnte nicht gespeichert werden; der Branch wurde zurückgestellt."
        ) from exc
    return {
        "from_sha": head,
        "to_sha": sha,
        "backup": backup,
        "requeued": [p["task_key"] for p in undone],
    }


def _record(
    orch: Orchestrator, run: Run, head: str, sha: str, backup: str, undone: list[dict[str, Any]]
) -> None:
    orch.store.restore_run_checkpoint(
        run.id,
        sha,
        [p["task_id"] for p in undone],
        message=f"{run.integration_branch} restored from {head} to checkpoint {sha}; "
        f"backup {backup}; re-queued: {', '.join(p['task_key'] for p in undone)}",
        payload={
            "from_sha": head,
            "to_sha": sha,
            "backup": backup,
            "tasks": [p["task_key"] for p in undone],
        },
    )


def reconcile(orch: Orchestrator) -> list[str]:
    """After a crash between moving the branch and saving the state: finish the restore.

    Recognised only from the intent file a restore writes before it moves anything: the
    branch must stand exactly on the intended target, AIDO's record still on the intended
    source and the backup ref on that source. Anything else is left alone (and shows up as
    "changed outside AIDO"); a stale intent is removed.
    """
    done = []
    for intent in sorted((orch.data_dir / "restore-intents").glob("*.json")):
        try:
            data = json.loads(intent.read_text(encoding="utf-8"))
            run = orch.store.get_run(str(data["run_id"]))
        except (OSError, ValueError, KeyError, NotFoundError):
            intent.unlink(missing_ok=True)
            continue
        repo = _repo(orch, run.project_id)
        head = repo.try_rev_parse(f"refs/heads/{run.integration_branch}")
        backup = repo.try_rev_parse(str(data.get("backup") or ""))
        points = run_checkpoints(orch, run)
        shas = [p["sha"] for p in points]
        if (
            head == data.get("to")
            and run.integration_sha == data.get("from")
            and backup == data.get("from")
            and head in shas
        ):
            _record(
                orch,
                run,
                run.integration_sha,
                head,
                str(data["backup"]),
                points[shas.index(head) + 1 :],
            )
            done.append(run.id)
        intent.unlink(missing_ok=True)
    return done


def _intent_path(orch: Orchestrator, run_id: str) -> Path:
    return orch.data_dir / "restore-intents" / f"{run_id}.json"


def undo_finalize(orch: Orchestrator, run_id: str, *, confirm: bool) -> dict[str, Any]:
    """Move the target branch back to where it was before AIDO's last completion."""
    if not confirm:
        raise RestoreError("Bitte das Rückgängigmachen ausdrücklich bestätigen.")
    with _LOCK:
        return _undo_finalize(orch, run_id)


def _undo_finalize(orch: Orchestrator, run_id: str) -> dict[str, Any]:
    run = orch.store.get_run(run_id)
    done = [f for f in orch.store.finalizations(run.id) if f["status"] == "done"]
    if not done:
        raise RestoreError("Für diesen Run gibt es keine Übernahme.")
    last = done[-1]
    target, before, after = last["target_branch"], last["from_sha"], last["to_sha"]
    if not before:
        raise RestoreError(f"{target} wurde von AIDO neu angelegt – nichts zurückzusetzen.")
    repo = _repo(orch, run.project_id)
    if repo.try_rev_parse(f"refs/heads/{target}") != after:
        raise RestoreError(
            f"{target} steht nicht mehr auf dem von AIDO übernommenen Stand – kein automatisches "
            "Rückgängigmachen (es würde fremde Commits verwerfen)."
        )
    if (path := _checked_out_at(repo, target)) is not None:
        # Moving a checked-out branch cannot be a compare-and-set together with the files.
        raise RestoreError(
            f"{target} ist in {path} ausgecheckt. Bitte dort kurz einen anderen Branch "
            f"auschecken und dann erneut versuchen (oder selbst: git reset --keep {before[:12]})."
        )
    try:
        repo.run("update-ref", "-m", "aido: undo completion", f"refs/heads/{target}", before, after)
    except GitError as exc:
        raise RestoreError(f"Git hat das Rückgängigmachen abgelehnt: {exc}") from exc
    orch.store.add_finalization(
        run.id,
        target_branch=target,
        from_sha=after,
        to_sha=before,
        method="undo",
        status="undone",
        detail=f"Übernahme rückgängig gemacht: {target} wieder auf {before[:12]} "
        f"(der geprüfte Stand {after[:12]} bleibt im Integrationsbranch)",
    )
    return {"target_branch": target, "from_sha": after, "to_sha": before}
