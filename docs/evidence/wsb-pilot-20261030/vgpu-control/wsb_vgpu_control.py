"""Live vGPU control for Windows Sandbox - PREPARED, NOT APPROVED, NOT EXECUTED.

Runs only after an explicit user approval (see VGPU_CONTROL_PLAN.md). Two sandboxes, one
after the other, that differ in exactly one element:

    A  <vGPU>Enable</vGPU>   negative control: the current guest queries must report a GPU
    B  <vGPU>Disable</vGPU>  positive control: the same queries must report none

Everything else is the approved pilot configuration: no network, no audio/video input, no
printer or clipboard redirection, protected client, 4096 MB, no LogonCommand. Mapped: the
offline tools (read-only), an input folder with exactly the current ``wsb_guest.py`` and
the fixed probe below (read-only), and one empty output folder (writable). No project, no
worker answer, no private data. The probe only calls ``wsb_guest._query`` for the six
fixed fact queries and writes ``probe.json``; it never runs pytest or ``main()``.

Usage (after approval only):  .venv\\Scripts\\python.exe <this file> --i-have-approval
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from aido.sandbox import wsb, wsb_pilot

PROBE = r'''import json, sys
sys.path.insert(0, r"C:\aido\in")
import wsb_guest
out = {}
for name, pipeline in wsb_guest.QUERIES.items():
    raw = {}
    try:
        out[name] = wsb_guest._query(pipeline, raw, name)
    except Exception as exc:
        out[name] = "error " + type(exc).__name__
    out[name + "_raw"] = raw.get(name)
with open(r"C:\aido\out\probe.json.tmp", "w", encoding="utf-8") as handle:
    json.dump(out, handle)
import os
os.replace(r"C:\aido\out\probe.json.tmp", r"C:\aido\out\probe.json")
'''
PROBE_COMMAND = r"C:\aido\tools\python\python.exe -I -X utf8 C:\aido\in\vgpu_probe.py"
WAIT_SECONDS = 180
QUIET_SECONDS = 20


def stage(root: Path, label: str) -> tuple[Path, str]:
    run = root / "runs" / f"vgpu-{time.strftime('%Y%m%d-%H%M%S')}-{label.lower()}"
    (run / "in").mkdir(parents=True)
    (run / "out").mkdir()
    shutil.copy2(Path(wsb.__file__).with_name("wsb_guest.py"), run / "in" / "wsb_guest.py")
    (run / "in" / "vgpu_probe.py").write_text(PROBE, "utf-8")
    xml = wsb.render_config(
        input_dir=run / "in",
        tools_dir=root / "tools",
        output_dir=run / "out",
        settings=wsb.WsbSettings(),
    )
    problems = wsb.audit_config(
        xml,
        allowed_root=root,
        input_dir=run / "in",
        tools_dir=root / "tools",
        output_dir=run / "out",
    )
    if problems:  # the unchanged approved configuration must pass the full audit
        raise SystemExit(f"configuration refused: {problems}")
    if label == "A-vgpu-on":
        assert xml.count("<vGPU>Disable</vGPU>") == 1
        xml = xml.replace("<vGPU>Disable</vGPU>", "<vGPU>Enable</vGPU>")  # the ONLY change
    (run / "sandbox.wsb").write_text(xml, "utf-8")
    return run, xml


def wsb_exe() -> str:
    launcher = wsb.WindowsSandboxLauncher()
    if launcher.wsb is None:
        raise SystemExit("wsb.exe not available")
    return str(launcher.wsb)


def control(root: Path, label: str) -> dict:
    launcher = wsb.WindowsSandboxLauncher()
    if launcher.any_running():
        raise SystemExit("a sandbox is running; nothing started")
    run, xml = stage(root, label)
    record: dict = {
        "label": label,
        "run": str(run),
        "config_sha256": hashlib.sha256(xml.encode()).hexdigest(),
        "guest_sha256": hashlib.sha256((run / "in" / "wsb_guest.py").read_bytes()).hexdigest(),
    }
    before = launcher.ids()
    sid = None
    try:
        started = subprocess.run(  # noqa: S603 - fixed executable, argument list
            [wsb_exe(), "start", "--config", xml], capture_output=True, text=True, timeout=300
        )
        ids = set(wsb.GUID.findall(started.stdout.lower())) - before
        sid = ids.pop() if len(ids) == 1 else None
        record["start"] = {"rc": started.returncode, "id": sid}
        if sid is None:
            raise RuntimeError("no single new id")
        execd = subprocess.run(  # noqa: S603
            [wsb_exe(), "exec", "--id", sid, "-c", PROBE_COMMAND, "-r", "System"],
            capture_output=True,
            text=True,
            timeout=WAIT_SECONDS,
        )
        record["exec"] = {"rc": execd.returncode, "stdout": execd.stdout[-300:]}
    except Exception as exc:  # noqa: BLE001 - recorded; the stop below always runs
        record["error"] = f"{type(exc).__name__}: {exc}"[:300]
    finally:
        record["stopped"] = stop_all_new(launcher, before, sid)
    if record["stopped"]:  # read only after a verified stop
        probe = run / "out" / "probe.json"
        if probe.is_file() and probe.stat().st_size <= 256 * 1024:
            record["probe"] = json.loads(probe.read_text("utf-8"))
    return record


def stop_all_new(launcher: wsb.WindowsSandboxLauncher, before: set[str], sid: str | None) -> bool:
    deadline = time.monotonic() + 120
    quiet = None
    while time.monotonic() < deadline:
        try:
            new = launcher.ids() - before
        except wsb.LauncherError:
            if sid:
                launcher.stop(sid)
            quiet = None
            time.sleep(2)
            continue
        if not new:
            quiet = quiet or time.monotonic()
            if time.monotonic() - quiet >= QUIET_SECONDS:
                return True
        else:
            quiet = None
            for handle in new:
                launcher.stop(handle)
        time.sleep(2)
    return False


def main() -> int:
    if "--i-have-approval" not in sys.argv:
        print("Not approved. See VGPU_CONTROL_PLAN.md; nothing was started.")
        return 2
    root = wsb.check_pilot_root(wsb_pilot.default_root(), forbidden=[wsb_pilot.REPO])
    results = [control(root, "A-vgpu-on"), control(root, "B-vgpu-off")]
    for result in results:
        probe = result.get("probe") or {}
        result["video_ok"] = probe.get("video") == [] and probe.get("display_devices") == []
    expected = (
        results[0].get("stopped")
        and results[1].get("stopped")
        and results[0].get("probe") is not None
        and results[0]["video_ok"] is False  # A: GPU visible -> boundary would fail
        and results[1]["video_ok"] is True  # B: none -> boundary vGPU part passes
    )
    report = root / "reports" / f"{time.strftime('%Y%m%d-%H%M%S')}-vgpu-control.json"
    report.write_text(json.dumps({"results": results, "as_expected": bool(expected)}, indent=2))
    print(json.dumps({"as_expected": bool(expected), "report": str(report)}, indent=2))
    return 0 if expected else 1


if __name__ == "__main__":
    sys.exit(main())
