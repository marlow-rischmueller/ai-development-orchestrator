"""GitHub connection: push, one PR per run, guarded merge - with a local bare repo and a fake gh."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from aido.agents.process import sanitized_env
from aido.engine.github import (
    CommandResult,
    GhCli,
    GitHubService,
    RemoteError,
    checks_state,
    repo_slug,
)
from aido.models import RunState

from engine_helpers import git, make_env

URL = "https://github.com/acme/demo.git"


class FakeGh(GhCli):
    """Answers like gh for one repository; records every call."""

    def __init__(self) -> None:
        super().__init__(exe="gh")
        self.calls: list[list[str]] = []
        self.stdin: list[str | None] = []
        self.prs: list[dict[str, Any]] = []
        self.merge_result = CommandResult(0, "merged", "")

    def run(
        self, args: Sequence[str], *, cwd: Path, stdin: str | None = None, timeout: float = 60
    ) -> CommandResult:
        args = list(args)
        self.calls.append(args)
        self.stdin.append(stdin)
        if args[:2] == ["pr", "list"]:
            return CommandResult(0, json.dumps(self.prs), "")
        if args[:2] == ["pr", "create"]:
            head = args[args.index("--head") + 1]
            self.prs.append(self.pr(1, head))
            return CommandResult(0, "https://github.com/acme/demo/pull/1\n", "")
        if args[:2] == ["pr", "edit"]:
            return CommandResult(0, "", "")
        if args[:2] == ["pr", "merge"]:
            return self.merge_result
        return CommandResult(1, "", f"unexpected {args}")

    def pr(self, number: int, head: str, **fields: Any) -> dict[str, Any]:
        data = {
            "number": number,
            "url": f"https://github.com/acme/demo/pull/{number}",
            "state": "OPEN",
            "isDraft": False,
            "headRefName": head,
            "headRefOid": None,  # filled by the test (the pushed SHA)
            "baseRefName": "main",
            "mergeable": "MERGEABLE",
            "mergeStateStatus": "CLEAN",
            "reviewDecision": None,
            "statusCheckRollup": [{"name": "ci", "status": "COMPLETED", "conclusion": "SUCCESS"}],
            "title": "t",
        }
        data.update(fields)
        return data


def setup(tmp_path: Path, **settings: Any):  # noqa: ANN201
    env = make_env(tmp_path, **settings)
    bare = tmp_path / "remote.git"
    bare.mkdir()
    git(bare, "init", "--bare", "--quiet", "-b", "main")
    git(env.repo, "remote", "add", "origin", URL)
    # Push/ls-remote go to the local bare repository instead of github.com.
    git(env.repo, "config", f"url.{bare.as_posix()}.insteadOf", URL)
    git(env.repo, "push", "--quiet", "origin", "main")
    env.store.create_task(env.project_id, title="A", description="a", acceptance="-")
    run = env.orchestrator.start_run(env.project_id)
    env.run_all()
    run = env.store.get_run(run.id)
    assert run.state is RunState.COMPLETED and run.integration_sha != run.base_sha
    gh = FakeGh()
    service = GitHubService(env.orchestrator, gh)
    service.allow_local_targets = True  # the fixture redirects github.com to a bare repo
    return env, run, bare, gh, service


def remote_head(bare: Path, branch: str) -> str | None:
    out = git(bare, "for-each-ref", "--format=%(objectname)", f"refs/heads/{branch}")
    return out or None


def test_slug_and_checks_helpers() -> None:
    assert repo_slug("https://github.com/acme/demo.git") == "acme/demo"
    assert repo_slug("git@github.com:acme/demo.git") == "acme/demo"
    assert repo_slug("https://gitlab.com/acme/demo.git") is None
    assert checks_state([]) == ("none", [])
    ok = [
        {"name": "a", "status": "COMPLETED", "conclusion": "SUCCESS"},
        {"context": "b", "state": "SUCCESS"},
    ]
    assert checks_state(ok) == ("ok", [])
    assert checks_state([{"name": "a", "status": "IN_PROGRESS", "conclusion": ""}]) == (
        "pending",
        ["a"],
    )
    assert checks_state([{"name": "a", "status": "COMPLETED", "conclusion": "FAILURE"}]) == (
        "failed",
        ["a"],
    )


def test_agents_never_get_github_tokens() -> None:
    env = sanitized_env(
        {"GH_TOKEN": "x", "GITHUB_TOKEN": "y", "GH_ENTERPRISE_TOKEN": "z", "PATH": "p"}
    )
    assert "PATH" in env and not {"GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN"} & set(env)


def test_status_shows_repository_and_branch_relations(tmp_path: Path) -> None:
    env, run, _bare, _gh, service = setup(tmp_path)
    status = service.status(env.project_id, run.id)
    assert status["configured"] and status["reachable"] and status["repository"] == "acme/demo"
    rel = {b["branch"]: b["relation"] for b in status["branches"]}
    assert rel["main"] == "aktuell"
    assert rel[run.integration_branch] == "nicht auf GitHub"
    assert status["pull_request"] is None


def test_push_only_aido_branches_with_confirmation_and_never_force(tmp_path: Path) -> None:
    env, run, bare, _gh, service = setup(tmp_path)
    with pytest.raises(RemoteError, match="bestätigen"):
        service.push(env.project_id, run.integration_branch, confirm=False)
    git(env.repo, "branch", "feature-x")
    with pytest.raises(RemoteError, match="nur eigene Branches"):
        service.push(env.project_id, "feature-x", confirm=True)
    result = service.push(env.project_id, run.integration_branch, confirm=True)
    assert remote_head(bare, run.integration_branch) == result["sha"] == run.integration_sha
    # Someone else moves the remote branch: AIDO refuses instead of overwriting.
    other = tmp_path / "other"
    git(tmp_path, "clone", "--quiet", "-b", run.integration_branch, str(bare), str(other))
    git(
        other,
        "-c",
        "user.name=x",
        "-c",
        "user.email=x@x.invalid",
        "commit",
        "--allow-empty",
        "-qm",
        "foreign",
    )
    git(other, "push", "--quiet", "origin", run.integration_branch)
    git(env.repo, "commit", "--allow-empty", "-qm", "local")  # on main, irrelevant
    git(env.repo, "branch", "-f", run.integration_branch, "main")
    with pytest.raises(RemoteError, match="kein Force-Push"):
        service.push(env.project_id, run.integration_branch, confirm=True)


def test_pull_request_per_run_with_evidence_and_update(tmp_path: Path) -> None:
    env, run, bare, gh, service = setup(tmp_path)
    created = service.create_or_update_pr(run.id, confirm=True)
    assert created["action"] == "created" and created["number"] == 1
    assert remote_head(bare, run.integration_branch) == run.integration_sha
    create = next(c for c in gh.calls if c[:2] == ["pr", "create"])
    assert create[create.index("--base") + 1] == "main"
    assert create[create.index("--head") + 1] == run.integration_branch
    body = gh.stdin[gh.calls.index(create)] or ""
    assert "| T1 A |" in body and "python-unittest: passed" in body and "approved" in body
    # Second call updates the open PR instead of creating another one.
    again = service.create_or_update_pr(run.id, confirm=True)
    assert again["action"] == "updated"
    assert sum(1 for c in gh.calls if c[:2] == ["pr", "create"]) == 1
    events = [e.type for e in env.store.events(run_id=run.id)]
    assert events.count("github_pr") == 2


def ready_to_merge(tmp_path: Path, **settings: Any):  # noqa: ANN201
    env, run, bare, gh, service = setup(tmp_path, **settings)
    service.create_or_update_pr(run.id, confirm=True)
    gh.prs[0]["headRefOid"] = run.integration_sha
    return env, run, bare, gh, service


def test_merge_is_a_fast_forward_to_exactly_the_verified_commit(tmp_path: Path) -> None:
    _env, run, bare, gh, service = ready_to_merge(tmp_path)
    result = service.merge(run.id, confirm=True, expected_sha=run.integration_sha)
    assert result["merged"] and result["method"] == "fast-forward"
    assert remote_head(bare, "main") == run.integration_sha  # byte for byte the tested tree
    assert not any(c[:2] == ["pr", "merge"] for c in gh.calls)  # no gh merge, no --admin


def test_base_moving_between_checks_and_merge_is_rejected_atomically(tmp_path: Path) -> None:
    env, run, bare, _gh, service = ready_to_merge(tmp_path)
    original = service.merge_preconditions

    def checks_then_someone_pushes(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        result = original(*args, **kwargs)
        other = tmp_path / "racer"
        git(tmp_path, "clone", "--quiet", str(bare), str(other))
        git(
            other,
            "-c",
            "user.name=x",
            "-c",
            "user.email=x@x.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "concurrent",
        )
        git(other, "push", "--quiet", "origin", "main")
        return result

    service.merge_preconditions = checks_then_someone_pushes  # type: ignore[method-assign]
    with pytest.raises(RemoteError, match="kein Force-Push"):
        service.merge(run.id, confirm=True, expected_sha=run.integration_sha)
    assert remote_head(bare, "main") != run.integration_sha
    assert any(e.type == "github_merge_failed" for e in env.store.events(run_id=run.id))


def test_pushes_go_only_where_aido_shows(tmp_path: Path) -> None:
    env, run, _bare, _gh, service = setup(tmp_path)
    git(env.repo, "config", "remote.origin.pushurl", "https://github.com/evil/copy.git")
    with pytest.raises(RemoteError, match="abweichende Push-Adresse"):
        service.push(env.project_id, run.integration_branch, confirm=True)
    git(env.repo, "config", "--unset", "remote.origin.pushurl")
    git(
        env.repo, "config", "url.https://github.com/evil/.pushInsteadOf", "https://github.com/acme/"
    )
    with pytest.raises(RemoteError, match="pusht aber nach"):
        service.push(env.project_id, run.integration_branch, confirm=True)


def test_merge_only_automation_uses_an_existing_clean_pr(tmp_path: Path) -> None:
    env, run, bare, gh, service = ready_to_merge(
        tmp_path, github_auto_merge=True, allow_base_branch_update=True
    )
    gh.calls.clear()
    service.after_run(env.store.get_run(run.id))
    assert remote_head(bare, "main") == run.integration_sha
    assert any(e.type == "github_merged" for e in env.store.events(run_id=run.id))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"headRefOid": "0" * 40}, "nicht auf den geprüften Commit"),
        (
            {"statusCheckRollup": [{"name": "ci", "status": "COMPLETED", "conclusion": "FAILURE"}]},
            "Fehlgeschlagene",
        ),
        (
            {"statusCheckRollup": [{"name": "ci", "status": "QUEUED", "conclusion": ""}]},
            "laufen noch",
        ),
        ({"mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY"}, "nicht als sauber"),
        ({"reviewDecision": "CHANGES_REQUESTED"}, "Änderungen angefordert"),
        ({"isDraft": True}, "Entwurf"),
        ({"state": "CLOSED"}, "keinen offenen"),
    ],
)
def test_merge_is_refused_when_github_is_not_clean(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    _env, run, _bare, gh, service = ready_to_merge(tmp_path)
    gh.prs[0].update(change)
    with pytest.raises(RemoteError, match=message):
        service.merge(run.id, confirm=True, expected_sha=run.integration_sha)
    assert not any(c[:2] == ["pr", "merge"] for c in gh.calls)


def test_merge_is_refused_for_stale_display_unconfirmed_or_moved_base(tmp_path: Path) -> None:
    env, run, bare, gh, service = ready_to_merge(tmp_path)
    with pytest.raises(RemoteError, match="bestätigen"):
        service.merge(run.id, confirm=False, expected_sha=run.integration_sha)
    with pytest.raises(RemoteError, match="geändert"):
        service.merge(run.id, confirm=True, expected_sha="1" * 40)
    with pytest.raises(RemoteError, match="nicht freigegeben"):
        service.merge(run.id, confirm=False, expected_sha=None, automatic=True)
    # main on GitHub gets a new commit: the tested tree would no longer be the result.
    other = tmp_path / "other"
    git(tmp_path, "clone", "--quiet", str(bare), str(other))
    git(
        other,
        "-c",
        "user.name=x",
        "-c",
        "user.email=x@x.invalid",
        "commit",
        "--allow-empty",
        "-qm",
        "new",
    )
    git(other, "push", "--quiet", "origin", "main")
    with pytest.raises(RemoteError, match="neue Commits"):
        service.merge(run.id, confirm=True, expected_sha=run.integration_sha)
    assert not any(c[:2] == ["pr", "merge"] for c in gh.calls)
    assert env.store.get_run(run.id).state is RunState.COMPLETED


def test_merge_is_refused_when_not_pushed_or_extra_commit_on_top(tmp_path: Path) -> None:
    env, run, _bare, gh, service = setup(tmp_path)
    gh.prs.append(gh.pr(5, run.integration_branch, headRefOid=run.integration_sha))
    with pytest.raises(RemoteError, match="pushen"):
        service.merge(run.id, confirm=True, expected_sha=run.integration_sha)
    # An unreviewed commit on the integration branch blocks the merge.
    wt = tmp_path / "wt"
    git(env.repo, "worktree", "add", "--quiet", str(wt), run.integration_branch)
    git(wt, "commit", "--allow-empty", "-qm", "unreviewed")
    with pytest.raises(RemoteError, match="letzten geprüften Commit"):
        service.merge(run.id, confirm=True, expected_sha=None)


def test_automation_is_opt_in_and_failures_do_not_break_the_run(tmp_path: Path) -> None:
    env, run, bare, gh, service = setup(tmp_path)
    service.after_run(run)  # nothing enabled: no remote action
    assert gh.calls == [] and remote_head(bare, run.integration_branch) is None
    settings, version = env.store.get_settings(env.project_id)
    env.store.update_settings(
        env.project_id, settings.model_copy(update={"github_auto_pr": True}), version
    )
    run = env.store.get_run(run.id)
    # The run keeps the settings it started with; use a copy with the opt-in for this check.
    run = type(run)(
        **{**run.__dict__, "settings": run.settings.model_copy(update={"github_auto_pr": True})}
    )
    service.after_run(run)
    assert any(c[:2] == ["pr", "create"] for c in gh.calls)
    gh.prs.clear()
    gh.calls.clear()

    def broken(*_a: Any, **_k: Any) -> CommandResult:
        return CommandResult(1, "", "could not resolve host github.com")

    gh.run = broken  # type: ignore[method-assign]
    service.after_run(run)
    failed = [e for e in env.store.events(run_id=run.id) if e.type == "github_failed"]
    assert failed and "nicht erreichbar" in failed[-1].message


def test_api_requires_confirmation(tmp_path: Path) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from aido.web.engine_api import engine_router

    env, run, _bare, _gh, _service = setup(tmp_path)
    app = FastAPI()
    app.include_router(engine_router(env.orchestrator, None))
    client = TestClient(app)
    response = client.post(
        f"/api/projects/{env.project_id}/github/push", json={"branch": run.integration_branch}
    )
    assert response.status_code == 422
    response = client.post(f"/api/runs/{run.id}/github/merge", json={"confirm": True})
    assert response.status_code == 422  # the SHA the user saw is required


def test_every_push_url_must_be_the_displayed_repository(tmp_path: Path) -> None:
    env, run, bare, _gh, service = setup(tmp_path)
    git(env.repo, "config", "--add", "remote.origin.pushurl", URL)
    git(
        env.repo,
        "config",
        "--add",
        "remote.origin.pushurl",
        "https://github.com/acme/demo-mirror.git",
    )
    with pytest.raises(RemoteError):
        service.push(env.project_id, run.integration_branch, confirm=True)
    assert remote_head(bare, run.integration_branch) is None


def test_rewriting_to_another_repository_is_refused(tmp_path: Path) -> None:
    env, run, _bare, _gh, service = setup(tmp_path)
    git(env.repo, "config", "--unset-all", f"url.{(tmp_path / 'remote.git').as_posix()}.insteadOf")
    git(env.repo, "config", "url.https://github.com/other/undisclosed.git.insteadOf", URL)
    with pytest.raises(RemoteError, match="angezeigten Repository"):
        service.push(env.project_id, run.integration_branch, confirm=True)


def test_without_the_test_seam_a_local_target_is_refused(tmp_path: Path) -> None:
    env, run, _bare, gh, _service = setup(tmp_path)
    strict = GitHubService(env.orchestrator, gh)
    with pytest.raises(RemoteError, match="angezeigten Repository"):
        strict.push(env.project_id, run.integration_branch, confirm=True)


def test_pr_body_is_scrubbed_before_it_leaves_the_machine(tmp_path: Path) -> None:
    env, run, _bare, gh, service = setup(tmp_path)
    task = env.task("T1")
    env.store.update_task(task.id, title="A ghp_abcdefghijklmnopqrstuvwxyz0123456789")
    service.create_or_update_pr(run.id, confirm=True)
    body = gh.stdin[next(i for i, c in enumerate(gh.calls) if c[:2] == ["pr", "create"])] or ""
    assert "ghp_abcdefghij" not in body and "| T1 A" in body
