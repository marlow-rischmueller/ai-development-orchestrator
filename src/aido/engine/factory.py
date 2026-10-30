"""Wiring of the orchestrator with real dependencies."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Any

from aido.agents.base import AgentError
from aido.agents.catalog import ModelCatalog
from aido.agents.claude import ClaudeCodePlanner, ClaudeCodeReviewer, ClaudeCodeWorker
from aido.agents.codex import CodexPlanner, CodexReviewer, CodexWorker
from aido.agents.codex_quota import CodexQuotaReader
from aido.agents.mock import MockPlanner, MockReviewer, MockWorker
from aido.agents.ollama.adapter import OllamaPlanner, OllamaReviewer, OllamaWorker
from aido.config import AidoConfig, AidoPaths, OllamaConfig
from aido.engine.scheduler import AgentSet, Orchestrator
from aido.engine.testrun import SubprocessTestRunner
from aido.git.repo import GitRepo
from aido.models import ErrorCategory, ProjectSettings, Run
from aido.sandbox.backend import CodexSandbox
from aido.sandbox.provider import SandboxProvider
from aido.storage.database import Database
from aido.storage.engine import EngineStore

WORKERS: dict[str, Any] = {
    "claude-code": ClaudeCodeWorker,
    "codex-cli": CodexWorker,
    "ollama": OllamaWorker,
}
REVIEWERS: dict[str, Any] = {
    "claude-code": ClaudeCodeReviewer,
    "codex-cli": CodexReviewer,
    "ollama": OllamaReviewer,
}
PLANNERS: dict[str, Any] = {
    "claude-code": ClaudeCodePlanner,
    "codex-cli": CodexPlanner,
    "ollama": OllamaPlanner,
}


def _make(table: dict[str, Any], harness: str, ollama: OllamaConfig) -> Any:
    # Ollama adapters need the endpoint from config.yaml; the CLIs use the user's login.
    return table[harness](ollama) if harness == "ollama" else table[harness]()


def build_agents(
    settings: ProjectSettings, allow_real: bool, ollama: OllamaConfig | None = None
) -> AgentSet:
    if settings.agent_mode == "real":
        if not allow_real:
            raise AgentError(ErrorCategory.POLICY_BLOCK, "real agent calls are disabled")
        local = ollama or OllamaConfig()
        return AgentSet(
            worker=_make(WORKERS, settings.worker_harness, local),
            reviewer=_make(REVIEWERS, settings.reviewer_harness, local),
            planner=_make(PLANNERS, settings.planner_harness, local),
            # Advisory reviewers are local models only (no automatic provider switch).
            advisory=tuple(OllamaReviewer(local) for _ in settings.advisory_review_models),
            escalation={h: REVIEWERS[h]() for h in ("claude-code", "codex-cli")},
        )
    return AgentSet(
        worker=MockWorker(),
        reviewer=MockReviewer(),
        planner=MockPlanner(),
        advisory=tuple(MockReviewer() for _ in settings.advisory_review_models),
        escalation={h: MockReviewer() for h in ("claude-code", "codex-cli")},
    )


def self_test_bin() -> Path | None:
    """The folder of the ``aido`` launcher the worker may call for sandboxed self-tests."""
    folder = Path(sys.executable).parent
    for name in ("aido.exe", "aido"):
        if (folder / name).is_file():
            return folder
    found = shutil.which("aido")
    return Path(found).parent if found else None


def build_orchestrator(config: AidoConfig, paths: AidoPaths, database: Database) -> Orchestrator:
    hooks_dir = paths.data_dir / "git-hooks-disabled"
    store = EngineStore(database)

    def git(path: Path) -> GitRepo:
        return GitRepo(path, hooks_dir=hooks_dir)

    def agents(settings: ProjectSettings) -> AgentSet:
        return build_agents(settings, config.allow_real_agent_calls, config.ollama)

    def login_check(agent_set: AgentSet, cwd: Path) -> None:
        checked: set[str] = set()
        for agent in (agent_set.worker, agent_set.reviewer):
            check = getattr(agent, "check_login", None)
            if check is not None and agent.harness not in checked:
                check(cwd)
                checked.add(agent.harness)

    sandbox = SandboxProvider(
        store,
        paths.data_dir / "sandbox-probe",
        CodexSandbox(extra_read_roots=[Path(r) for r in config.sandbox_read_roots]),
    )
    from aido.agents.ollama.status import harness_info

    catalog = ModelCatalog(
        evidence=store.model_evidence,
        extra_models=config.extra_models,
        ollama=lambda: harness_info(config.ollama),
    )
    from aido.engine.finalize import auto_finalize

    orchestrator = Orchestrator(
        store=store,
        data_dir=paths.data_dir,
        test_commands=config.allowed_test_commands(),
        agents=agents,
        test_runner=SubprocessTestRunner(),
        git=git,
        allow_real_agent_calls=config.allow_real_agent_calls,
        login_check=login_check,
        sandbox=sandbox,
        catalog=catalog,
        self_test_bin=self_test_bin(),
        quota_reader=CodexQuotaReader(),
        ollama_max_wait_minutes=config.ollama.max_wait_minutes,
    )
    from aido.engine.github import GitHubService

    github = GitHubService(orchestrator)

    def finished(run: Run) -> None:
        auto_finalize(orchestrator, run)
        github.after_run(run)

    orchestrator.on_run_finished = finished
    orchestrator.routing.tier_overrides = dict(config.model_tiers)
    orchestrator.on_task_integrated = github.after_integration
    return orchestrator
