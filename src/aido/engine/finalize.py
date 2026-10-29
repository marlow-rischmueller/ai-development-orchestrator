"""Git completion of a run: overview, transfer into a target branch, branch clean-up.

Strategy (chosen after comparing per-task PRs, merge commits, rebase stacks
and a per-run integration branch): every approved task is fast-forwarded
onto ``aido/integration/<run>``; dependent tasks start from that state. The
integration branch therefore is a linear history of commits that were each
tested and reviewed exactly as they are. Completing a run moves a target
branch to the integration head:

* only as a fast-forward (the target's new state is a commit that was tested
  and reviewed byte for byte; nothing is merged that nobody checked),
* with a compare-and-set ``update-ref`` if the target is not checked out, or
  ``merge --ff-only`` in the worktree where it is checked out (refused if
  that worktree has uncommitted changes),
* automatically only if the project allows it (``merge_mode="target"``),
  and the project's base branch (e.g. ``main``) additionally needs the
  separate ``allow_base_branch_update`` permission. A user-confirmed click in
  the GUI is an explicit decision and needs no setting.

Clean-up deletes only AIDO's own branches whose commits are contained in the
base branch or in an integration branch, never anything else, and only after
the user selected them.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from aido.agents.ollama.assessments import binding_local_reviewers
from aido.agents.ollama.assessments import load as load_assessments
from aido.engine.gate import evaluate_run_gate
from aido.git.repo import GitError, GitRepo
from aido.models import Run, RunState, TaskStatus

if TYPE_CHECKING:
    from aido.engine.scheduler import Orchestrator


class FinalizeError(Exception):
    """Finalization was refused; the message is safe to show to the user."""


def _repo(orch: Orchestrator, project_id: str) -> GitRepo:
    return orch._git(Path(orch.store.project_path(project_id)))  # noqa: SLF001


def _base_branch(orch: Orchestrator, project_id: str, repo: GitRepo) -> str | None:
    settings, _ = orch.store.get_settings(project_id)
    return settings.base_branch or repo.current_branch()


def run_git_state(orch: Orchestrator, run: Run, repo: GitRepo) -> dict[str, Any]:
    head = repo.try_rev_parse(f"refs/heads/{run.integration_branch}")
    base_head = repo.try_rev_parse(f"refs/heads/{run.base_branch}")
    tasks = [
        t for t in orch.store.list_tasks(run.project_id) if t.run_id == run.id and t.integrated_sha
    ]
    state: dict[str, Any] = {
        "run_id": run.id,
        "run_state": run.state.value,
        "integration_branch": run.integration_branch,
        "integration_head": head,
        # The last commit AIDO itself verified (the branch tip may differ if moved outside AIDO).
        "verified_head": run.integration_sha,
        "base_branch": run.base_branch,
        "base_head": base_head,
        "run_base_sha": run.base_sha,
        "integrated_tasks": [t.key for t in tasks],
        "finalizations": orch.store.finalizations(run.id),
    }
    if head is None:
        state.update(status="missing", label="Integrationsbranch existiert nicht mehr", ahead=0)
        return state
    ahead = repo.count_commits(base_head, head) if base_head else 0
    state["ahead"] = ahead
    if run.is_open:
        state.update(status="open", label="Run läuft noch – Integrationsstand wächst")
    elif head == run.base_sha:
        state.update(status="empty", label="Nichts integriert")
    elif base_head and repo.is_ancestor(head, base_head):
        state.update(status="merged", label=f"In {run.base_branch} übernommen")
    elif base_head and repo.is_ancestor(base_head, head):
        state.update(
            status="ready",
            label=f"{ahead} geprüfte(r) Commit(s) bereit zur Übernahme in {run.base_branch}",
        )
    else:
        state.update(
            status="diverged",
            label=f"{run.base_branch} hat eigene neue Commits – keine direkte Übernahme möglich",
        )
    return state


def git_overview(orch: Orchestrator, project_id: str) -> dict[str, Any]:
    repo = _repo(orch, project_id)
    base = _base_branch(orch, project_id, repo)
    runs = orch.store.list_runs(project_id, limit=50)
    return {
        "base_branch": base,
        "base_head": repo.try_rev_parse(f"refs/heads/{base}") if base else None,
        "checked_out": repo.current_branch(),
        "worktree_dirty": repo.is_dirty(include_untracked=False),
        "runs": [run_git_state(orch, run, repo) for run in runs],
        "branches": cleanup_candidates(orch, project_id),
    }


def _verify_evidence(orch: Orchestrator, run: Run) -> None:
    """Revalidate integrated SHAs under the same frozen policy as regular approval.

    Task branches may already have been cleaned up. Git's commit object, rather than
    the former task branch or a mutable task head, identifies the transferred code.
    """
    repo = _repo(orch, run.project_id)
    for task in orch.store.list_tasks(run.project_id):
        if task.run_id != run.id or not task.integrated_sha:
            continue
        sha = task.integrated_sha
        tests = orch.store.test_executions(task_id=task.id, sha=sha)
        reviews = orch.store.reviews(task_id=task.id, sha=sha)
        decision = evaluate_run_gate(
            run=run,
            sha=sha,
            branch_tip=repo.try_rev_parse(f"{sha}^{{commit}}"),
            tests=tests,
            reviews=reviews,
            binding_local_reviewers=binding_local_reviewers(
                run.settings, load_assessments(orch.data_dir), orch.ollama_unchanged_profiles
            ),
        )
        if decision.outcome != "approved":
            raise FinalizeError(
                f"{task.key}: Freigabeprüfung für {sha[:12]} nicht bestanden: "
                + "; ".join(decision.reasons)
                + ". Erneute vollständige Prüfung dieses Commits unter den Run-Einstellungen "
                "erforderlich (Tests, Pflichtprüfungen und Review mit vollständiger Abdeckung)."
            )
        # The project's tests and every extra check recorded for this commit must have passed.
        latest = {test.command_id: test.status for test in tests}
        failed = [name for name, status in latest.items() if status != "passed"]
        if failed:
            raise FinalizeError(f"{task.key}: nicht bestanden für {sha[:12]}: {', '.join(failed)}")


def _verify_inherited_evidence(orch: Orchestrator, repo: GitRepo, run: Run, base_sha: str) -> None:
    """Earlier unmerged runs must pass too, with an unbroken chain to the target base."""
    commits = set(repo.run("rev-list", f"{base_sha}..{run.integration_sha}").stdout.split())
    tasks = [t for t in orch.store.list_tasks(run.project_id) if t.integrated_sha in commits]
    points = {task.integrated_sha for task in tasks}
    runs = {run.id: run}
    for task in tasks:
        if task.run_id not in runs:
            runs[task.run_id] = orch.store.get_run(task.run_id)
    for other in runs.values():
        if other.id != run.id:
            try:
                _verify_evidence(orch, other)
            except FinalizeError as exc:
                raise FinalizeError(
                    f"Nachweise des früheren Runs {other.id} fehlen: {exc}"
                ) from exc
        if other.base_sha not in points and not repo.is_ancestor(other.base_sha, base_sha):
            raise FinalizeError(
                f"Run {other.id} baut auf {other.base_sha[:10]} auf, das weder in "
                f"{run.base_branch} enthalten noch von AIDO geprüft ist – keine Übernahme."
            )


def finalize_run(
    orch: Orchestrator,
    run_id: str,
    target_branch: str | None = None,
    *,
    automatic: bool = False,
) -> dict[str, Any]:
    run = orch.store.get_run(run_id)
    if run.is_open:
        raise FinalizeError("Der Run läuft noch. Bitte erst beenden lassen oder stoppen.")
    repo = _repo(orch, run.project_id)
    target = (target_branch or run.settings.target_branch or run.base_branch).strip()
    if not target:
        raise FinalizeError("Kein Zielbranch angegeben.")
    if target.startswith("aido/"):
        raise FinalizeError("AIDO-eigene Branches sind kein Zielbranch.")
    if automatic and target == run.base_branch and not run.settings.allow_base_branch_update:
        raise FinalizeError(
            f"Automatische Übernahme in den Basis-Branch {target} ist nicht erlaubt "
            "(Einstellung 'Basis-Branch automatisch aktualisieren' ist aus)."
        )
    head = repo.try_rev_parse(f"refs/heads/{run.integration_branch}")
    if head is None:
        raise FinalizeError(f"{run.integration_branch} existiert nicht mehr.")
    if head != run.integration_sha:
        raise FinalizeError(
            f"{run.integration_branch} wurde außerhalb von AIDO verändert "
            f"(erwartet {run.integration_sha[:12]}, gefunden {head[:12]})."
        )
    if head == run.base_sha:
        raise FinalizeError("In diesem Run wurde nichts integriert.")
    _verify_evidence(orch, run)
    current = repo.try_rev_parse(f"refs/heads/{target}")
    evidence_base = current or repo.try_rev_parse(f"refs/heads/{run.base_branch}")
    if evidence_base is None:
        raise FinalizeError("Basisbranch fehlt – die Nachweiskette kann nicht geprüft werden.")
    _verify_inherited_evidence(orch, repo, run, evidence_base)
    method = ""
    if current is None:
        repo.create_branch(target, head)
        method = "created"
    elif current == head:
        method = "up-to-date"
    elif not repo.is_ancestor(current, head):
        raise FinalizeError(
            f"{target} enthält Commits, die nicht im geprüften Integrationsstand sind. Eine "
            "direkte Übernahme würde ungeprüften Code mischen; bitte einen neuen Run auf dem "
            f"aktuellen Stand von {target} starten oder manuell zusammenführen."
        )
    else:
        holder = next(
            (w for w in repo.worktrees() if w.get("branch") == target and w.get("path")), None
        )
        try:
            if holder is not None:
                worktree = repo.at(Path(str(holder["path"])))
                if worktree.is_dirty(include_untracked=False):
                    raise FinalizeError(
                        f"{target} ist in {holder['path']} ausgecheckt und hat ungespeicherte "
                        "Änderungen. Bitte zuerst committen oder verwerfen."
                    )
                worktree.merge_ff_only(head)
                method = "fast-forward (checked-out worktree updated)"
            else:
                repo.fast_forward_branch(target, head, current)
                method = "fast-forward"
        except GitError as exc:
            orch.store.add_finalization(
                run.id,
                target_branch=target,
                from_sha=current,
                to_sha=head,
                method="fast-forward",
                status="failed",
                detail=f"Git hat die Übernahme abgelehnt: {exc} {exc.detail or ''}".strip(),
            )
            raise FinalizeError(f"Git hat die Übernahme abgelehnt: {exc}") from exc
    detail = (
        f"{target} zeigt jetzt auf den getesteten und geprüften Stand {head[:12]} "
        f"({'automatisch' if automatic else 'vom Benutzer bestätigt'}; {method})"
    )
    orch.store.add_finalization(
        run.id,
        target_branch=target,
        from_sha=current,
        to_sha=head,
        method=method,
        status="done",
        detail=detail,
    )
    return {"target_branch": target, "from_sha": current, "to_sha": head, "method": method}


def auto_finalize(orch: Orchestrator, run: Run) -> None:
    """Called when a run finished: transfer into the target branch if the project allows it."""
    settings = run.settings
    if settings.merge_mode != "target" or run.state is not RunState.COMPLETED:
        return
    blocked = [
        t.key
        for t in orch.store.list_tasks(run.project_id)
        if t.run_id == run.id and t.status is TaskStatus.BLOCKED
    ]
    target = settings.target_branch or run.base_branch
    if blocked:
        orch.store.add_finalization(
            run.id,
            target_branch=target,
            from_sha=None,
            to_sha=run.integration_sha,
            method="automatic",
            status="skipped",
            detail="nicht automatisch übernommen: blockierte Aufgaben " + ", ".join(blocked),
        )
        return
    if run.integration_sha == run.base_sha:
        return
    try:
        finalize_run(orch, run.id, target, automatic=True)
    except FinalizeError as exc:
        orch.store.add_finalization(
            run.id,
            target_branch=target,
            from_sha=None,
            to_sha=run.integration_sha,
            method="automatic",
            status="skipped",
            detail=f"nicht automatisch übernommen: {exc}",
        )


# --- clean-up ------------------------------------------------------------------------


def cleanup_candidates(orch: Orchestrator, project_id: str) -> list[dict[str, Any]]:
    repo = _repo(orch, project_id)
    base = _base_branch(orch, project_id, repo)
    base_head = repo.try_rev_parse(f"refs/heads/{base}") if base else None
    task_branches = repo.branches("aido/task")
    integration = repo.branches("aido/integration")
    runs = {r.integration_branch: r for r in orch.store.list_runs(project_id, limit=500)}
    checked_out = {w.get("branch"): w.get("path") for w in repo.worktrees() if w.get("branch")}
    data_root = orch.data_dir.resolve()
    active = {
        t.branch
        for t in orch.store.list_tasks(project_id)
        if t.branch and t.status not in (TaskStatus.COMPLETED, TaskStatus.CANCELLED)
    }
    result: list[dict[str, Any]] = []

    def contained(sha: str, exclude: str | None = None) -> str | None:
        if base_head and repo.is_ancestor(sha, base_head):
            return f"in {base} enthalten"
        for name, tip in integration.items():
            if name != exclude and repo.is_ancestor(sha, tip):
                return f"in {name} enthalten"
        return None

    for name, sha in sorted(integration.items()):
        run = runs.get(name)
        holder = checked_out.get(name)
        if run is not None and run.is_open:
            entry = (False, "Run läuft noch")
        elif holder and not _inside(Path(holder), data_root):
            entry = (False, f"in {holder} ausgecheckt")
        elif run is not None and sha == run.base_sha:
            entry = (True, "leer – nichts integriert")
        else:
            where = contained(sha, exclude=name)
            entry = (
                (True, where) if where else (False, "enthält nicht übernommene, geprüfte Arbeit")
            )
        result.append(
            {
                "branch": name,
                "sha": sha,
                "kind": "integration",
                "cleanable": entry[0],
                "reason": entry[1],
            }
        )
    for name, sha in sorted(task_branches.items()):
        holder = checked_out.get(name)
        if name in active:
            entry = (False, "gehört zu einer offenen oder blockierten Aufgabe")
        elif holder and not _inside(Path(holder), data_root):
            entry = (False, f"in {holder} ausgecheckt")
        else:
            where = contained(sha)
            entry = (
                (True, where)
                if where
                else (False, "nicht integriert – enthält ungeprüfte oder abgelehnte Arbeit")
            )
        result.append(
            {"branch": name, "sha": sha, "kind": "task", "cleanable": entry[0], "reason": entry[1]}
        )
    return result


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root)
    except ValueError:
        return False
    return True


def cleanup(orch: Orchestrator, project_id: str, branches: list[str]) -> list[dict[str, Any]]:
    repo = _repo(orch, project_id)
    candidates = {c["branch"]: c for c in cleanup_candidates(orch, project_id)}
    holders = {w.get("branch"): w.get("path") for w in repo.worktrees() if w.get("branch")}
    results = []
    for name in branches:
        candidate = candidates.get(name)
        if candidate is None:
            results.append({"branch": name, "deleted": False, "reason": "kein AIDO-Branch"})
            continue
        if not candidate["cleanable"]:
            results.append({"branch": name, "deleted": False, "reason": candidate["reason"]})
            continue
        try:
            holder = holders.get(name)
            if holder:
                repo.remove_worktree(Path(str(holder)))
            repo.delete_branch(name, candidate["sha"])
        except GitError as exc:
            results.append({"branch": name, "deleted": False, "reason": f"Git: {exc}"})
            continue
        results.append({"branch": name, "deleted": True, "reason": candidate["reason"]})
    deleted = [r["branch"] for r in results if r["deleted"]]
    if deleted:
        from aido.storage.engine import EventIn

        orch.store.add_event(
            project_id,
            EventIn(
                "branches_cleaned",
                f"{len(deleted)} AIDO branch(es) deleted after confirmation: " + ", ".join(deleted),
                payload={"branches": deleted},
            ),
        )
    return results
