"""Wiring of the orchestrator with real dependencies."""

from __future__ import annotations

from pathlib import Path

from aido.agents.base import AgentError
from aido.agents.claude import ClaudeCodeWorker
from aido.agents.codex import CodexReviewer
from aido.agents.mock import MockReviewer, MockWorker
from aido.config import AidoConfig, AidoPaths
from aido.engine.scheduler import AgentSet, Orchestrator
from aido.engine.testrun import SubprocessTestRunner
from aido.git.repo import GitRepo
from aido.models import ErrorCategory, ProjectSettings
from aido.storage.database import Database
from aido.storage.engine import EngineStore


def build_orchestrator(config: AidoConfig, paths: AidoPaths, database: Database) -> Orchestrator:
    hooks_dir = paths.data_dir / "git-hooks-disabled"

    def git(path: Path) -> GitRepo:
        return GitRepo(path, hooks_dir=hooks_dir)

    def agents(settings: ProjectSettings) -> AgentSet:
        if settings.agent_mode == "real":
            if not config.allow_real_agent_calls:
                raise AgentError(ErrorCategory.POLICY_BLOCK, "real agent calls are disabled")
            return AgentSet(worker=ClaudeCodeWorker(), reviewer=CodexReviewer())
        return AgentSet(worker=MockWorker(), reviewer=MockReviewer())

    def login_check(agent_set: AgentSet, cwd: Path) -> None:
        for agent in (agent_set.worker, agent_set.reviewer):
            check = getattr(agent, "check_login", None)
            if check is not None:
                check(cwd)

    return Orchestrator(
        store=EngineStore(database),
        data_dir=paths.data_dir,
        test_commands=config.allowed_test_commands(),
        agents=agents,
        test_runner=SubprocessTestRunner(),
        git=git,
        allow_real_agent_calls=config.allow_real_agent_calls,
        login_check=login_check,
    )
