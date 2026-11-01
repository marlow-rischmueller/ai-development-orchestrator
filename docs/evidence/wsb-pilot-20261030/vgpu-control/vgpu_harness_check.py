"""Offline check of wsb_vgpu_control.py with fakes - no sandbox, no wsb.exe call.

Usage: python vgpu_harness_check.py <path to wsb_vgpu_control.py> <empty temp folder>
Ran on 01.11.2026 before the approved live run (results in VGPU_CONTROL_RESULTS_20261101.md).
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import time as real_time
from pathlib import Path

from aido.sandbox import wsb, wsb_pilot

SCRIPT = Path(sys.argv[1])
TMP = sys.argv[2]
spec = importlib.util.spec_from_file_location("vgc", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class FakeTime:
    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        self.t += 7.0
        return self.t

    def sleep(self, _):
        pass

    def strftime(self, fmt):
        return real_time.strftime(fmt) + f"{int(self.t)}"


GPU = {"video": ["Intel(R) UHD Graphics 630"], "display_devices": ["Intel(R) UHD Graphics 630|OK"]}
NONE = {"video": [], "display_devices": []}
NET = {
    "adapters": [],
    "adapters_all": list(wsb_pilot.HIDDEN_ADAPTER_ALLOWLIST),
    "ip_addresses": ["::1", "127.0.0.1"],
    "default_routes": [],
}


def scenario(stop_fails_for_a: bool, a_probe: dict, b_probe: dict):
    root = Path(tempfile.mkdtemp(prefix="vgc", dir=TMP))
    (root / "tools" / "python").mkdir(parents=True)
    (root / "tools" / "python" / "python.exe").write_bytes(b"x")
    (root / "runs").mkdir()
    (root / "reports").mkdir()
    (root / "tools-manifest.json").write_text(
        json.dumps({"digest": wsb_pilot.tree_digest(root / "tools")})
    )
    state = {"running": set(), "starts": [], "n": 0, "stuck": set()}

    class FakeLauncher:
        wsb = Path("C:/fake/wsb.exe")

        def any_running(self):
            return bool(state["running"])

        def ids(self):
            return set(state["running"])

        def stop(self, handle):
            if handle not in state["stuck"]:
                state["running"].discard(handle)

    def fake_run(argv, **kw):
        if argv[1] == "start":
            state["n"] += 1
            sid = f"0000000{state['n']}-0000-0000-0000-000000000000"
            state["running"].add(sid)
            state["starts"].append("Enable" if "<vGPU>Enable</vGPU>" in argv[3] else "Disable")
            if stop_fails_for_a and state["n"] == 1:
                state["stuck"].add(sid)
            return subprocess.CompletedProcess(argv, 0, f"started {sid}\n", "")
        if argv[1] == "exec":
            run = sorted((root / "runs").iterdir())[-1]
            probe = {**NET, **(a_probe if state["n"] == 1 else b_probe)}
            (run / "out" / "probe.json").write_text(json.dumps(probe), "utf-8")
            return subprocess.CompletedProcess(argv, 0, "", "")
        raise AssertionError(argv)

    mod.wsb.WindowsSandboxLauncher = FakeLauncher
    mod.subprocess.run = fake_run
    mod.time = FakeTime()
    mod.wsb_exe = lambda: "C:/fake/wsb.exe"
    mod.wsb_pilot.default_root = lambda: root
    mod.wsb.check_pilot_root = lambda r, forbidden: r
    orig_audit = wsb.audit_config
    mod.wsb.audit_config = lambda xml, **kw: orig_audit(xml, **kw)
    sys.argv = [str(SCRIPT), "--i-have-approval"]
    rc = mod.main()
    report = json.loads(sorted((root / "reports").iterdir())[-1].read_text("utf-8"))
    return rc, report, state


orig_run = subprocess.run
rc, rep, st = scenario(False, GPU, NONE)
subprocess.run = orig_run
print(
    "normal:",
    rc,
    rep["as_expected"],
    rep["halted"],
    st["starts"],
    [r["graphics"]["detected"] for r in rep["results"]],
    [r["final_config_audit"] for r in rep["results"]],
    [r["stop_events"] for r in rep["results"]],
)
rc, rep, st = scenario(True, GPU, NONE)
print(
    "A stop fails:",
    rc,
    rep["as_expected"],
    rep["halted"],
    st["starts"],
    len(rep["results"]),
    rep["results"][0]["stop_events"][-1],
)
rc, rep, st = scenario(False, {"video": "error RuntimeError", "display_devices": "error X"}, NONE)
print("A query failed:", rc, rep["as_expected"], [r["graphics"] for r in rep["results"]][0])
rc, rep, st = scenario(False, GPU, GPU)
print("B shows GPU:", rc, rep["as_expected"])
rc, rep, st = scenario(False, {"video": ["x"], "display_devices": []}, NONE)
print("A one channel only:", rc, rep["as_expected"])
