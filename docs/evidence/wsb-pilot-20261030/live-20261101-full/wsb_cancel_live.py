"""Live check of cancellation and Ctrl+C (KeyboardInterrupt) during a running sandbox.

Synthetic hanging test only. Copy of live-20261031/wsb_cancel_live.py (same cases and
timing); 01.11.2026 only adds a halt: if the cancel run's stop is not confirmed or a sandbox
remains listed, the interrupt run is NOT started (stop_failed, manual check required). Uses the pilot's own staging and run_staged; the interrupt is
raised from the ``cancelled`` callback at a fixed moment, which is where a real Ctrl+C in the
watch loop would surface.
"""

import json
import sys
import time
from dataclasses import asdict

from aido.sandbox import wsb_pilot
from aido.sandbox.wsb import WindowsSandboxLauncher, WsbSettings, run_staged, stage_run

ROOT = wsb_pilot.default_root()
launcher = WindowsSandboxLauncher()
out = {}


def stage(name: str):
    run_id = time.strftime("%Y%m%d-%H%M%S") + f"-{name}"
    source = ROOT / "sources" / run_id
    wsb_pilot.write_project(source, wsb_pilot.SLEEPING)
    settings = WsbSettings(test_timeout=600.0)
    return settings, stage_run(
        root=ROOT, tools_dir=ROOT / "tools", run_id=run_id, project=source,
        pytest_args=wsb_pilot.PYTEST_ARGS, settings=settings, forbidden=[wsb_pilot.REPO],
    )


settings, staged = stage("live-cancel")
t0 = time.monotonic()
run = run_staged(staged, launcher=launcher, settings=settings,
                 cancelled=lambda: time.monotonic() - t0 > 60)
out["cancel"] = asdict(run)
print("cancel:", run.status, run.stopped, run.seconds, run.events, flush=True)
after_cancel = sorted(launcher.ids())
out["list_after_cancel"] = after_cancel
print("list after cancel:", after_cancel, flush=True)
if not run.stopped or after_cancel:
    out["halted"] = "stop_failed: cancel stop not confirmed - interrupt run not started"
    print(out["halted"], flush=True)
    (ROOT / "reports" / (time.strftime("%Y%m%d-%H%M%S") + "-cancel-live.json")).write_text(
        json.dumps(out, indent=2), "utf-8"
    )
    sys.exit(3)


def interrupt():
    if time.monotonic() - t1 > 60:
        raise KeyboardInterrupt
    return False


settings, staged = stage("live-interrupt")
t1 = time.monotonic()
try:
    run_staged(staged, launcher=launcher, settings=settings, cancelled=interrupt)
    out["interrupt"] = "NOT RAISED"
except KeyboardInterrupt:
    out["interrupt"] = {"raised_after_cleanup": True, "seconds": round(time.monotonic() - t1, 1)}
print("interrupt:", out["interrupt"], flush=True)
remaining = sorted(launcher.ids())
out["list_after_interrupt"] = remaining
print("list after interrupt:", remaining, flush=True)
(ROOT / "reports" / (time.strftime("%Y%m%d-%H%M%S") + "-cancel-live.json")).write_text(
    json.dumps(out, indent=2), "utf-8"
)
sys.exit(0 if out["cancel"]["status"] == "cancelled" and out["cancel"]["stopped"]
         and isinstance(out["interrupt"], dict) and not remaining else 1)
