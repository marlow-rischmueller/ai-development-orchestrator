"""Offline check of wsb9-live-plan/wsb_cancel_live.py with fakes - no sandbox, no wsb.exe.

Usage: python cancel_harness_check.py <path to wsb_cancel_live.py> <empty temp folder>
The real staging, audit and run_staged code runs; only the launcher, the clock and the pilot
root are fakes. Prints one line per scenario and exits 1 if any expectation fails.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

from aido.sandbox import wsb_pilot
from aido.sandbox.wsb import LauncherError

SCRIPT = Path(sys.argv[1])
TMP = Path(sys.argv[2])
spec = importlib.util.spec_from_file_location("wsb9cancel", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += max(seconds, 1.0)


class Client:
    def __init__(self) -> None:
        self.code = None

    def poll(self):
        return self.code

    def kill(self) -> None:
        self.code = 1

    def wait(self, timeout=None):
        return self.code


class FakeLauncher:
    """Sandbox n (1 = cancel, 2 = interrupt) may ignore stops; list may fail after a start."""

    def __init__(self, stuck=(), list_fails_after_start=None) -> None:
        self.live: set[str] = set()
        self.started = 0
        self.stuck = set(stuck)
        self.list_fails_after_start = list_fails_after_start

    def available(self):
        return True

    def any_running(self):
        return bool(self.live)

    def ids(self):
        if self.list_fails_after_start is not None and self.started >= self.list_fails_after_start:
            raise LauncherError("wsb list failed (1)")
        return set(self.live)

    def start(self, staged, owned):
        self.started += 1
        handle = f"{self.started:08d}-0000-0000-0000-000000000000"
        self.live.add(handle)
        owned.add(handle)
        return handle

    def launch_guest(self, handle):
        return Client()

    def running(self, handle):
        return handle in self.live

    def stop(self, handle):
        if int(handle[:8]) not in self.stuck:
            self.live.discard(handle)


def scenario(name: str, launcher: FakeLauncher, tools_changed: bool = False):
    root = TMP / name
    (root / "tools" / "python").mkdir(parents=True)
    (root / "tools" / "python" / "python.exe").write_bytes(b"x")
    digest = wsb_pilot.tree_digest(root / "tools")
    (root / "tools-manifest.json").write_text(json.dumps({"digest": digest}), "utf-8")
    if tools_changed:
        (root / "tools" / "extra.txt").write_text("changed", "utf-8")
    clock = Clock()
    code = mod.main(root=root, launcher=launcher, clock=clock, sleep=clock.sleep)
    report = json.loads(sorted((root / "reports").iterdir())[-1].read_text("utf-8"))
    return code, report


failures = 0


def expect(label: str, condition: bool, detail: object) -> None:
    global failures
    failures += 0 if condition else 1
    print(("ok   " if condition else "FAIL ") + label, detail)


code, rep = scenario("normal", FakeLauncher())
run = rep["interrupt"]
expect(
    "normal: exit 0, interrupt run handed over with verified stop and window",
    code == 0
    and rep["all_as_expected"]
    and rep["interrupt_raised"]
    and rep["interrupt_results_handed_over"] == 1
    and run["stopped"]
    and run["stop_checks"][-1]["verified"]
    and rep["interrupt_window"]["verified"],
    (
        code,
        run["status"],
        run["stop_checks"][-1]["quiet_s"],
        len(rep["interrupt_window"]["answers"]),
    ),
)

code, rep = scenario("interrupt-stuck", FakeLauncher(stuck={2}))
run = rep["interrupt"]
expect(
    "Ctrl+C sandbox ignores stop: exit 1, stopped false, no check verified, window not verified",
    code == 1
    and rep["interrupt_raised"]
    and run["stopped"] is False
    and not any(c["verified"] for c in run["stop_checks"])
    and not rep["interrupt_window"]["verified"],
    (code, run["stopped"], run["stop_checks"][-1]["last_listed"]),
)

launcher = FakeLauncher(stuck={1})
code, rep = scenario("cancel-stuck", launcher)
expect(
    "cancel sandbox ignores stop: exit 3, halted, interrupt run never started",
    code == 3 and "halted" in rep and "interrupt" not in rep and launcher.started == 1,
    (code, rep.get("halted"), launcher.started),
)

code, rep = scenario("list-fails", FakeLauncher(list_fails_after_start=2))
run = rep["interrupt"]
expect(
    "list fails after the Ctrl+C start: exit 1, nothing verified",
    code == 1
    and run["stopped"] is False
    and run["stop_checks"][-1]["list_queries_ok"] == 0
    and not rep["interrupt_window"]["verified"],
    (code, run["stopped"], run["stop_checks"][-1]["list_queries_failed"]),
)

launcher = FakeLauncher()
code, rep = scenario("tools-changed", launcher, tools_changed=True)
expect(
    "tools differ from manifest: exit 4, nothing started",
    code == 4 and launcher.started == 0,
    (code, rep.get("halted")),
)

print("failures:", failures)
sys.exit(1 if failures else 0)
