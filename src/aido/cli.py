"""Command-line interface for AIDO."""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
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
from aido.web.server import (
    RESTART_EXIT_CODE,
    Lifecycle,
    ServerError,
    bind_socket,
    run_server,
    server_url,
)

app = typer.Typer(
    name="aido",
    help="AIDO - local-first AI development orchestrator.",
    no_args_is_help=True,
    add_completion=False,
)

ollama_app = typer.Typer(help="Local models on an Ollama server (docs/ollama/).")
app.add_typer(ollama_app, name="ollama")


@ollama_app.command("status")
def ollama_status_command() -> None:
    """Show the configured Ollama server, its models and loaded models (no generation)."""
    from aido.agents.ollama.status import server_status

    try:
        config = load_config()
    except ConfigError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(server_status(config.ollama, fresh=True), indent=2, ensure_ascii=False))


@ollama_app.command("import-assessments")
def ollama_import_assessments(
    source: Annotated[Path, typer.Argument(exists=True, dir_okay=False, readable=True)],
) -> None:
    """Replace the stored suitability assessments with a validated benchmark export."""
    from aido.agents.ollama.assessments import AssessmentError, import_file
    from aido.updater.launcher import CoordinationError, DataGate

    data_dir = default_paths().data_dir
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        # Like every write to the data directory: refused during an update/restore.
        with DataGate(data_dir).operation():
            count = import_file(source, data_dir)
    except (AssessmentError, CoordinationError, ValueError, OSError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(f"{count} assessments imported")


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

    paths = default_paths()
    install_root = os.environ.get("AIDO_INSTALL_ROOT")
    server_lock = None
    if install_root:
        # Started by the launcher of the stable installation: hold its server lock for the
        # whole lifetime, so an interrupted switch is never restored under a running server,
        # and run only if the launcher has not withdrawn this start meanwhile (both before the
        # port or the database are touched).
        from aido.updater.launcher import hold_server_lock, launch_allowed

        try:
            server_lock = hold_server_lock(Path(install_root))
        except OSError:
            typer.echo(
                "Error: another AIDO server of this installation is still running.", err=True
            )
            raise typer.Exit(code=1) from None
        token = os.environ.get("AIDO_LAUNCH_TOKEN")
        if token and not launch_allowed(Path(install_root), token):
            server_lock.close()
            typer.echo(
                "Error: the AIDO launcher withdrew this start (an interrupted update was rolled "
                "back); start AIDO again with the launcher.",
                err=True,
            )
            raise typer.Exit(code=1)

    try:
        sock = bind_socket(config.host, config.port)
    except ServerError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None

    with sock:
        try:
            token = os.environ.get("AIDO_LAUNCH_TOKEN")
            bootstrap = (Path(install_root), token) if install_root and token else None
            database = (
                initialize_database(paths.data_dir, bootstrap=bootstrap)
                if bootstrap
                else initialize_database(paths.data_dir)
            )
        except StorageError as exc:
            typer.echo(f"Error: {exc}", err=True)
            raise typer.Exit(code=1) from None

        orchestrator = build_orchestrator(config, paths, database)
        lifecycle = Lifecycle()
        service = (
            SchedulerService(orchestrator, keep_awake=config.keep_awake)
            if config.scheduler_enabled
            else None
        )
        try:
            web_app = create_app(
                config=config,
                paths=paths,
                database=database,
                orchestrator=orchestrator,
                service=service,
                lifecycle=lifecycle,
            )
        except StorageError as exc:
            typer.echo(f"Error: {exc}", err=True)
            raise typer.Exit(code=1) from None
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
                run_server(web_app, sock, config.host, config.port, lifecycle)
        finally:
            if service is not None:
                typer.echo("Stopping scheduler; a running step is repeated on the next start.")
                service.stop()
    typer.echo("AIDO dashboard stopped.")
    if server_lock is not None:
        server_lock.close()
    if lifecycle.restart_requested:
        # The launcher of the stable installation switches the version and starts it again.
        typer.echo("Restart requested (update/rollback) - the launcher continues.")
        raise typer.Exit(code=RESTART_EXIT_CODE)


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
    try:
        planning.recover()
    except StorageError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None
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


@app.command("install-stable")
def install_stable(
    source: str = typer.Option(..., help="Git source: https URL or local path"),
    tag: str = typer.Option("", help="released version to install (default: newest released)"),
    ref: str = typer.Option(
        "", help="install an UNRELEASED branch/commit instead (marked as development build)"
    ),
    branch: str = typer.Option("main", help="release branch of the source"),
    root: str = typer.Option("", help="install folder (default: per-user programs folder)"),
) -> None:
    """Set up the stable AIDO installation once; later updates come from the GUI.

    The installation is separate from any development checkout: its own source copy and
    virtual environment per version, started with "AIDO starten" in the install folder.
    Data (projects, settings, database) stay in the normal AIDO data folders.
    """
    from aido.updater.install import Installation, default_root
    from aido.updater.releases import SourceError

    target = Path(root).expanduser() if root else default_root()
    if tag and ref:
        typer.echo("Error: use either --tag or --ref.", err=True)
        raise typer.Exit(code=2)
    installation = Installation(target)
    if installation.data().get("current"):
        typer.echo(f"Error: {target} already contains an installation; update it in the GUI.")
        raise typer.Exit(code=1)
    try:
        record = installation.bootstrap(
            source, branch=branch, tag=tag or None, ref=ref or None, progress=typer.echo
        )
    except (SourceError, OSError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None
    if record.get("unreleased"):
        typer.echo("Note: this is an unreleased development build, not a released version.")
    start = "AIDO starten.cmd" if os.name == "nt" else "aido-start.command"
    typer.echo(f"Start AIDO with: {target / start}")


@app.command("release-gates")
def release_gates(
    tag: bool = typer.Option(False, "--tag", help="create the annotated release tag locally"),
    notes: str = typer.Option("", help="release notes for the tag message"),
) -> None:
    """Run every release gate on the current clean commit; optionally tag it as released."""
    from aido.updater import gates

    repo = Path.cwd()
    try:
        version = gates.code_version(repo)
        sha, results = gates.run_gates(repo, echo=typer.echo)
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None
    failed = [r.name for r in results if not r.passed]
    if failed:
        typer.echo(f"Release gates FAILED: {', '.join(failed)} - no release.", err=True)
        raise typer.Exit(code=1)
    typer.echo(gates.gate_line(sha, results))
    if tag:
        name = gates.create_tag(repo, version, sha, results, notes or f"AIDO {version}")
        typer.echo(f"Created local tag {name}. Push it yourself after merging into main.")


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
