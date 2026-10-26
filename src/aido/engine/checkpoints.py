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

from pathlib import Path
from typing import TYPE_CHECKING, Any

from aido.git.repo import GitError, GitRepo
from aido.models import Run, Verdict

if TYPE_CHECKING:
    from aido.engine.scheduler import Orchestrator


class RestoreError(Exception):
    """Restoring was refused; the message is safe to show to the user (German)."""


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
        reviews = store.reviews(task_id=task.id, sha=sha)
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
    run = orch.store.get_run(run_id)
    repo, head, undone = _plan(orch, run, sha)
    if expected_head != head:
        raise RestoreError("Der Stand hat sich seit der Vorschau geändert – bitte neu laden.")
    backups = repo.run(
        "for-each-ref", "--format=%(refname)", f"refs/aido/backup/{run.id}/", check=False
    ).stdout.split()
    backup = f"refs/aido/backup/{run.id}/{len(backups) + 1}"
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
        raise RestoreError(f"Git hat das Zurücksetzen abgelehnt: {exc}") from exc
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
    return {
        "from_sha": head,
        "to_sha": sha,
        "backup": backup,
        "requeued": [p["task_key"] for p in undone],
    }


def undo_finalize(orch: Orchestrator, run_id: str, *, confirm: bool) -> dict[str, Any]:
    """Move the target branch back to where it was before AIDO's last completion."""
    if not confirm:
        raise RestoreError("Bitte das Rückgängigmachen ausdrücklich bestätigen.")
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
    holder = next(
        (w for w in repo.worktrees() if w.get("branch") == target and w.get("path")), None
    )
    try:
        if holder is not None:
            worktree = repo.at(Path(str(holder["path"])))
            if worktree.is_dirty(include_untracked=False):
                raise RestoreError(
                    f"{target} ist in {holder['path']} ausgecheckt und hat ungespeicherte "
                    "Änderungen. Bitte zuerst committen oder verwerfen."
                )
            # --keep refuses instead of overwriting anything local.
            worktree.run("reset", "--keep", before)
        else:
            repo.run(
                "update-ref", "-m", "aido: undo completion", f"refs/heads/{target}", before, after
            )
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
