"""Live check of cancellation and Ctrl+C with complete stop evidence (WSB9-3). NOT EXECUTED.

Prepared 02.11.2026 for the next user-approved live probe; runs only after explicit approval.
Successor of live-20261101-full/wsb_cancel_live.py (same synthetic hanging test, same 60 s
trigger, same halt rule). New:

- the ``SandboxRun`` of *both* runs is stored in full - for Ctrl+C via ``on_result``, which
  ``run_staged`` calls before it re-raises the interrupt: status, ``stopped``, events and
  ``stop_checks`` (queries, quiet window, poll interval, timing, stopped/last listed ids);
- after each run an independent quiet window: ``wsb list`` every 2 s, each answer with its
  time, until 20 s of successful empty answers (bounded to 60 s);
- the interrupt run is not started unless the cancel run's stop is verified both ways;
- success needs, for both runs, ``stopped`` and a verified last stop check, plus a verified
  independent window - nothing is inferred from the exception alone.

Usage (only after approval): .venv/Scripts/python.exe <this file>
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from aido.sandbox import wsb_pilot
from aido.sandbox.wsb import (
    LauncherError,
    SandboxRun,
    WindowsSandboxLauncher,
    WsbSettings,
    check_chain,
    check_pilot_root,
    open_regular_nofollow,
    run_staged,
    stage_run,
)

TRIGGER_S = 60.0
QUIET_S = 20.0
WINDOW_LIMIT_S = 60.0
POLL_S = 2.0


def quiet_window(launcher: Any, clock: Any, sleep: Any) -> dict[str, Any]:
    """Independent of run_staged: successful, empty ``wsb list`` answers for QUIET_S."""
    began = clock()
    answers: list[dict[str, Any]] = []
    quiet_since: float | None = None
    while clock() - began <= WINDOW_LIMIT_S:
        now = clock()
        try:
            ids = sorted(launcher.ids())
            answers.append({"t_s": round(now - began, 1), "ids": ids})
        except (LauncherError, OSError) as exc:
            answers.append({"t_s": round(now - began, 1), "error": type(exc).__name__})
            ids = None
        if ids == []:
            quiet_since = now if quiet_since is None else quiet_since
            if now - quiet_since >= QUIET_S:
                return {
                    "verified": True,
                    "quiet_s": round(now - quiet_since, 1),
                    "answers": answers,
                }
        else:
            quiet_since = None
        sleep(POLL_S)
    return {"verified": False, "quiet_s": 0.0, "answers": answers}


def _verified(run: dict[str, Any] | None) -> bool:
    return bool(
        run
        and run.get("stopped") is True
        and run.get("stop_checks")
        and run["stop_checks"][-1].get("verified") is True
        and run["stop_checks"][-1].get("completed") is True
    )


def main(
    root: Path | None = None,
    launcher: Any = None,
    clock: Any = time.monotonic,
    sleep: Any = time.sleep,
) -> int:
    root = check_pilot_root(root or wsb_pilot.default_root(), forbidden=[wsb_pilot.REPO])
    launcher = launcher or WindowsSandboxLauncher()
    manifest_path = root / "tools-manifest.json"
    check_chain(manifest_path)  # WSB11-4: never read through a link
    with open(open_regular_nofollow(manifest_path), "rb") as handle:
        manifest = json.loads(handle.read().decode("utf-8"))
    out: dict[str, Any] = {"script": "wsb9-live-plan/wsb_cancel_live.py", "root": str(root)}
    if wsb_pilot.tree_digest(root / "tools") != manifest["digest"]:
        out["halted"] = "tools folder differs from its manifest - nothing started"
        return _finish(root, out, 4)

    def stage(name: str):
        run_id = time.strftime("%Y%m%d-%H%M%S").lower() + f"-{name}"
        source = root / "sources" / run_id
        check_chain(source)  # WSB11-4: nothing is created through a link
        wsb_pilot.write_project(source, wsb_pilot.SLEEPING)
        settings = WsbSettings(test_timeout=600.0)
        staged = stage_run(
            root=root,
            tools_dir=root / "tools",
            run_id=run_id,
            project=source,
            pytest_args=wsb_pilot.PYTEST_ARGS,
            settings=settings,
            forbidden=[wsb_pilot.REPO],
        )
        return settings, staged

    # 1) cancel
    settings, staged = stage("live-cancel")
    t0 = clock()
    cancel = run_staged(
        staged,
        launcher=launcher,
        settings=settings,
        clock=clock,
        sleep=sleep,
        cancelled=lambda: clock() - t0 > TRIGGER_S,
    )
    out["cancel"] = asdict(cancel)
    out["cancel_window"] = quiet_window(launcher, clock, sleep)
    print("cancel:", cancel.status, cancel.stopped, cancel.stop_checks[-1:], flush=True)
    if not (_verified(out["cancel"]) and out["cancel_window"]["verified"]):
        out["halted"] = "stop_failed: cancel stop not verified - interrupt run not started"
        return _finish(root, out, 3)

    # 2) Ctrl+C (KeyboardInterrupt raised where a real Ctrl+C in the watch loop surfaces)
    settings, staged = stage("live-interrupt")
    handed: list[SandboxRun] = []
    t1 = clock()

    def interrupt() -> bool:
        if clock() - t1 > TRIGGER_S:
            raise KeyboardInterrupt
        return False

    try:
        run_staged(
            staged,
            launcher=launcher,
            settings=settings,
            clock=clock,
            sleep=sleep,
            cancelled=interrupt,
            on_result=handed.append,
        )
        out["interrupt_raised"] = False
    except KeyboardInterrupt:
        out["interrupt_raised"] = True
    out["interrupt_seconds"] = round(clock() - t1, 1)
    out["interrupt_results_handed_over"] = len(handed)
    out["interrupt"] = asdict(handed[0]) if len(handed) == 1 else None
    out["interrupt_window"] = quiet_window(launcher, clock, sleep)
    print(
        "interrupt:", out["interrupt_raised"], (out["interrupt"] or {}).get("stopped"), flush=True
    )

    interrupt_run = out["interrupt"] or {}
    ok = (
        out["cancel"]["status"] == "cancelled"
        and out["interrupt_raised"] is True
        and len(handed) == 1
        and interrupt_run.get("status") == "cancelled"
        and "interrupted in start/watch: KeyboardInterrupt" in interrupt_run.get("events", [])
        and _verified(interrupt_run)
        and out["interrupt_window"]["verified"]
    )
    out["all_as_expected"] = ok
    return _finish(root, out, 0 if ok else 1)


def _finish(root: Path, out: dict[str, Any], code: int) -> int:
    out["exit_code"] = code
    reports = root / "reports"
    check_chain(reports)  # WSB11-4: before mkdir and before writing
    reports.mkdir(exist_ok=True)
    path = reports / (time.strftime("%Y%m%d-%H%M%S").lower() + "-cancel-live-wsb9.json")
    check_chain(path)
    with open(path, "x", encoding="utf-8") as handle:  # never an existing file/link
        handle.write(json.dumps(out, indent=2))
    print("report:", path, "exit", code, flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
