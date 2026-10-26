"""Command-line interface for AIDO."""

from __future__ import annotations

import contextlib
import json
import os
import time
from pathlib import Path
from typing import Annotated

import typer

from aido import __version__
from aido.config import ConfigError, default_paths, load_config
from aido.doctor import CheckResult, Status, has_blocking_failure, run_checks
from aido.engine.factory import build_orchestrator
from aido.engine.planning import PlanningService
from aido.engine.service import SchedulerService
from aido.storage import StorageError, initialize_database
from aido.web.app import create_app
from aido.web.server import ServerError, bind_socket, run_server, server_url

app = typer.Typer(
    name="aido",
    help="AIDO - local-first AI development orchestrator.",
    no_args_is_help=True,
    add_completion=False,
)

_STATUS_LABELS = {
    Status.OK: "[OK]",
    Status.WARNING: "[WARN]",
    Status.MISSING: "[MISSING]",
    Status.ERROR: "[ERROR]",
}


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"aido {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            help="Show the AIDO version and exit.",
            callback=_version_callback,
            is_eager=True,
        ),
    ] = False,
) -> None:
    """AIDO - local-first AI development orchestrator."""


@app.command()
def doctor() -> None:
    """Check Python, Git, Claude Code and Codex CLI availability.

    Only version queries are run; no AI/model calls are made.
    """
    results = run_checks()

    typer.echo("Tools")
    for result in results:
        typer.echo(_format_check(result))

    typer.echo("")
    typer.echo("Configuration")
    config_ok = _report_config()

    typer.echo("")
    if has_blocking_failure(results) or not config_ok:
        typer.echo("Result: required checks failed.")
        raise typer.Exit(code=1)
    # Every required check is OK at this point, so remaining issues are optional tools.
    if any(r.status is not Status.OK for r in results):
        typer.echo("Result: usable, with warnings for optional tools.")
    else:
        typer.echo("Result: all checks passed.")


@app.command()
def serve() -> None:
    """Start the local web dashboard (loopback address only).

    Host and port come from the configuration. Creates the AIDO data directory
    and database on first start. No agent or model calls are made.
    """
    try:
        config = load_config()
    except ConfigError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None

    try:
        sock = bind_socket(config.host, config.port)
    except ServerError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None

    paths = default_paths()
    with sock:
        try:
            database = initialize_database(paths.data_dir)
        except StorageError as exc:
            typer.echo(f"Error: {exc}", err=True)
            raise typer.Exit(code=1) from None

        orchestrator = build_orchestrator(config, paths, database)
        service = (
            SchedulerService(orchestrator, keep_awake=config.keep_awake)
            if config.scheduler_enabled
            else None
        )
        web_app = create_app(
            config=config,
            paths=paths,
            database=database,
            orchestrator=orchestrator,
            service=service,
        )
        typer.echo(f"AIDO dashboard: {server_url(config.host, config.port)}")
        typer.echo(f"Database: {database.path}")
        if service is not None:
            service.start()
            typer.echo("Scheduler: running (open runs continue automatically)")
        else:
            typer.echo("Scheduler: disabled (scheduler_enabled: false)")
        typer.echo("Press Ctrl+C to stop.")
        try:
            # Uvicorn re-raises SIGINT after its graceful shutdown.
            with contextlib.suppress(KeyboardInterrupt):
                run_server(web_app, sock, config.host, config.port)
        finally:
            if service is not None:
                typer.echo("Stopping scheduler; a running step is repeated on the next start.")
                service.stop()
    typer.echo("AIDO dashboard stopped.")


@app.command()
def scheduler() -> None:
    """Run only the background scheduler (no dashboard), e.g. from Windows Task Scheduler.

    Continues all open runs from their persisted state. Stop with Ctrl+C.
    """
    try:
        config = load_config()
        paths = default_paths()
        database = initialize_database(paths.data_dir)
    except (ConfigError, StorageError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None
    orchestrator = build_orchestrator(config, paths, database)
    planning = PlanningService(orchestrator)
    planning.recover()
    service = SchedulerService(orchestrator, keep_awake=config.keep_awake, planning=planning)
    service.start()
    typer.echo("AIDO scheduler running. Press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        service.stop()
    typer.echo("AIDO scheduler stopped.")


@app.command("sandbox-test")
def sandbox_test() -> None:
    """Run the approved tests of the current task inside the verified sandbox.

    Meant for the implementing agent, which may call exactly this command. It
    takes no arguments: what runs is defined by a file AIDO wrote outside the
    worktree (``AIDO_SANDBOX_SPEC``), so the agent cannot change the command.
    """
    from aido.agents.process import LaunchError, minimal_env, run_process

    spec_path = os.environ.get("AIDO_SANDBOX_SPEC", "")
    try:
        # AIDO sets the variable for the agent process; the agent's allowed command is exactly
        # `aido sandbox-test`, so it cannot point it elsewhere. The file lives in AIDO's data
        # directory (selftest/), outside the worktree the agent may write to.
        path = Path(spec_path).resolve()
        if not spec_path or path.parent.name != "selftest" or path.suffix != ".json":
            raise ValueError("no sandbox test is prepared for this session")
        spec = json.loads(path.read_text(encoding="utf-8"))
        argv = [str(a) for a in spec["argv"]]
        if "sandbox" not in argv[:4] or "--" not in argv:
            raise ValueError("the prepared command is not a sandboxed command")
        result = run_process(
            argv,
            cwd=Path(spec["cwd"]),
            timeout=float(spec.get("timeout", 900)),
            env=minimal_env(extra={"PYTHONDONTWRITEBYTECODE": "1", "CI": "1"}),
        )
    except (ConfigError, OSError, ValueError, KeyError, LaunchError) as exc:
        typer.echo(f"aido sandbox-test: {exc}", err=True)
        raise typer.Exit(code=2) from None
    typer.echo(result.stdout, nl=False)
    typer.echo(result.stderr, nl=False, err=True)
    if result.timed_out:
        typer.echo("aido sandbox-test: tests timed out", err=True)
        raise typer.Exit(code=124)
    raise typer.Exit(code=result.exit_code or 0)


def _format_check(result: CheckResult) -> str:
    label = _STATUS_LABELS[result.status]
    parts = [f"  {label:<10}{result.name:<17}"]
    if result.version:
        parts.append(result.version)
    if result.path:
        parts.append(f"({result.path})")
    if result.detail:
        parts.append(f"- {result.detail}")
    if not result.required and result.status is not Status.OK:
        parts.append("[optional]")
    return " ".join(parts).rstrip()


def _report_config() -> bool:
    try:
        paths = default_paths()
    except ConfigError as exc:
        typer.echo(f"  [ERROR]   {exc}")
        return False
    config_file = paths.config_file
    source = "found" if config_file.is_file() else "not found, using defaults"
    typer.echo(f"  config file:      {config_file} ({source})")
    typer.echo(f"  data directory:   {paths.data_dir}")
    try:
        config = load_config(config_file)
    except ConfigError as exc:
        typer.echo(f"  [ERROR]   {exc}")
        return False
    typer.echo(f"  server address:   {config.host}:{config.port}")
    real_calls = "enabled" if config.allow_real_agent_calls else "disabled"
    typer.echo(f"  real agent calls: {real_calls}")
    return True
