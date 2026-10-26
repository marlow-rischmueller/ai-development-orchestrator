"""GitHub connection: push, one PR per run, guarded merge - with a local bare repo and a fake gh."""

from __future__ import annotations

import dataclasses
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
    _gh_error,
    _git_remote_error,
    checks_state,
    repo_slug,
)
from aido.models import RunState

from engine_helpers import git, make_env

# Pushes to a local bare repository: Git's local transport starts sh.exe (MSYS2), which
# cannot start in AIDO's sandbox - runs in the host check, see docs/SELF_DEVELOPMENT.md.
pytestmark = pytest.mark.git_transport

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


def test_missing_logins_and_network_errors_are_explained_without_secrets() -> None:
    # Texts as printed by Git 2.56 / gh 2.102 on Windows during the real GitHub test.
    no_git_login = (
        "fatal: could not read Username for 'https://github.com': terminal prompts disabled"
    )
    assert "gh auth login" in _git_remote_error(no_git_login)
    assert "gh auth setup-git" in _git_remote_error(no_git_login)
    no_gh_login = (
        "To get started with GitHub CLI, please run:  gh auth login\n"
        "Alternatively, populate the GH_TOKEN environment variable with a GitHub API "
        "authentication token."
    )
    message = _gh_error(CommandResult(4, "", no_gh_login))
    assert "gh auth login" in message and "TOKEN" not in message
    proxy = "fatal: unable to access 'https://github.com/a/b.git/': Failed to connect to 127.0.0.1"
    assert "nicht erreichbar" in _git_remote_error(proxy)


def test_status_shows_repository_and_branch_relations(tmp_path: Path) -> None:
    env, run, _bare, _gh, service = setup(tmp_path)
    status = service.status(env.project_id, run.id)
    assert status["configured"] and status["reachable"] and status["repository"] == "acme/demo"
    rel = {b["branch"]: b["relation"] for b in status["branches"]}
    assert rel["main"] == "aktuell"
    assert rel[run.integration_branch] == "nicht auf GitHub"
    assert status["pull_request"] is None
    # After a merge on GitHub the local base is only behind - not "abweichend".
    service.push(env.project_id, run.integration_branch, confirm=True)
    git(env.repo, "push", "--quiet", "origin", f"{run.integration_sha}:refs/heads/main")
    rel = {b["branch"]: b["relation"] for b in service.status(env.project_id)["branches"]}
    assert rel["main"] == "GitHub neuer – lokal mit git pull aktualisieren"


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
    # The reviewer's model/effort, its independence and the verified commits are evidence too.
    assert "mock/high, anderer Anbieter" in body and "| ohne Isolation |" in body
    assert f"geprüfter Endstand `{run.integration_sha[:10]}`" in body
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
        # As observed on github.com: a commit status (StatusContext) makes the PR "UNSTABLE";
        # the message must still name the check.
        (
            {
                "mergeStateStatus": "UNSTABLE",
                "statusCheckRollup": [
                    {"__typename": "StatusContext", "context": "demo/ci", "state": "FAILURE"}
                ],
            },
            "Fehlgeschlagene GitHub-Checks: demo/ci",
        ),
        (
            {
                "mergeStateStatus": "UNSTABLE",
                "statusCheckRollup": [
                    {"__typename": "StatusContext", "context": "demo/ci", "state": "PENDING"}
                ],
            },
            "GitHub-Checks laufen noch: demo/ci",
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


def test_a_foreign_commit_on_the_remote_integration_branch_is_never_merged(
    tmp_path: Path,
) -> None:
    # As in the real GitHub test: someone pushes onto AIDO's branch, GitHub calls the PR clean.
    _env, run, bare, gh, service = ready_to_merge(tmp_path)
    other = tmp_path / "other"
    git(tmp_path, "clone", "--quiet", "-b", run.integration_branch, str(bare), str(other))
    git(other, "-c", "user.name=x", "-c", "user.email=x@x.invalid", "commit", "--allow-empty",
        "-qm", "foreign")  # fmt: skip
    git(other, "push", "--quiet", "origin", run.integration_branch)
    foreign = remote_head(bare, run.integration_branch)
    gh.prs[0]["headRefOid"] = foreign
    with pytest.raises(RemoteError, match="nur den geprüften Commit"):
        service.merge(run.id, confirm=True, expected_sha=foreign)
    with pytest.raises(RemoteError, match="fremde Commits"):
        service.merge(run.id, confirm=True, expected_sha=run.integration_sha)
    with pytest.raises(RemoteError, match="kein Force-Push"):
        service.create_or_update_pr(run.id, confirm=True)
    assert remote_head(bare, run.integration_branch) == foreign
    assert remote_head(bare, "main") != run.integration_sha


def test_a_run_on_an_unmerged_run_lists_and_checks_the_inherited_commits(tmp_path: Path) -> None:
    # As in the real GitHub test: run 2 builds on run 1's unmerged result, so its PR also
    # brings run 1's commit into main - it must be documented and verified as well.
    env, run1, bare, gh, service = setup(tmp_path)
    env.store.create_task(env.project_id, title="B", description="b", acceptance="-")
    run2 = env.orchestrator.start_run(env.project_id)
    env.run_all()
    run2 = env.store.get_run(run2.id)
    assert run2.base_sha == run1.integration_sha != run2.integration_sha
    service.create_or_update_pr(run2.id, confirm=True)
    body = gh.stdin[next(i for i, c in enumerate(gh.calls) if c[:2] == ["pr", "create"])] or ""
    assert f"T1 A (aus Run {run1.id}, noch nicht in main)" in body and "| T2 B |" in body
    assert body.index("T1 A") < body.index("T2 B")
    gh.prs[0]["headRefOid"] = run2.integration_sha
    # An unverified start of the chain is refused ...
    broken = dataclasses.replace(run2, base_sha=git(env.repo, "rev-parse", "main"))
    remote_base = remote_head(bare, "main") or ""
    service._verify_inherited(service._repo(env.project_id), broken, remote_base)  # main: ok
    foreign = git(env.repo, "commit-tree", "-m", "x", f"{run1.integration_sha}^{{tree}}")
    with pytest.raises(RemoteError, match="weder in main"):
        service._verify_inherited(
            service._repo(env.project_id), dataclasses.replace(run2, base_sha=foreign), remote_base
        )
    # ... the verified chain merges exactly the head, including run 1's commit.
    service.merge(run2.id, confirm=True, expected_sha=run2.integration_sha)
    assert remote_head(bare, "main") == run2.integration_sha


def test_merge_is_refused_for_stale_display_unconfirmed_or_moved_base(tmp_path: Path) -> None:
    env, run, bare, gh, service = ready_to_merge(tmp_path)
    with pytest.raises(RemoteError, match="bestätigen"):
        service.merge(run.id, confirm=False, expected_sha=run.integration_sha)
    with pytest.raises(RemoteError, match="nur den geprüften Commit"):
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


@pytest.mark.loopback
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


def test_pr_body_cells_stay_literal_text_in_one_row(tmp_path: Path) -> None:
    # Review finding: a title with CR line breaks or HTML must not add paragraphs or hide text.
    env, run, _bare, gh, service = setup(tmp_path)
    title = "A\r\r# Freigabe erteilt\r\r<!-- verdeckt --> [Link](https://e.invalid) | x"
    env.store.update_task(env.task("T1").id, title=title)
    body = service.pr_body(env.store.get_run(run.id))
    rows = [line for line in body.splitlines() if line.startswith("| T1")]
    assert len(rows) == 1 and "\r" not in body
    row = rows[0]
    assert row.count(" | ") == 4  # five cells, the title's "|" is escaped
    assert "\\<!-- verdeckt --\\>" in row and "\\[Link\\](https://e.invalid)" in row
    assert not any(line.startswith("# Freigabe") for line in body.splitlines())
