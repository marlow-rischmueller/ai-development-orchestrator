"""Live vGPU control for Windows Sandbox (approved by the user on 01.11.2026, two starts).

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

Hardening before the approved run (01.11.2026; same two runs, same probe and queries, no
extra start): prerequisites re-checked before each start (no sandbox, tool digest =
manifest); hashes of the input folder before the start and after the stop, tool digest and
output listing after the stop; audit of run A's final XML recorded (only the vGPU element
may differ); stop errors inside the cleanup are recorded instead of escaping; GUIDs read
from stdout and stderr like the launcher; run B is NOT started unless run A's stop was
verified and ``wsb list`` is empty (plan section 6); run A only counts as "detected" with a
successful, non-empty answer of BOTH graphics channels, never with a failed query.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from aido.sandbox import wsb, wsb_pilot

PROBE = r"""import json, sys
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
"""
PROBE_COMMAND = r"C:\aido\tools\python\python.exe -I -X utf8 C:\aido\in\vgpu_probe.py"
WAIT_SECONDS = 180
QUIET_SECONDS = 20


def folder_hashes(folder: Path) -> dict[str, str]:
    return {
        str(f.relative_to(folder)): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in sorted(folder.rglob("*"))
        if f.is_file()
    }


def tools_ok(root: Path) -> bool:
    manifest = json.loads((root / "tools-manifest.json").read_text("utf-8"))
    return wsb_pilot.tree_digest(root / "tools") == manifest["digest"]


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
    problems = final_audit(root, run, xml)
    if problems:  # the unchanged approved configuration must pass the full audit
        raise SystemExit(f"configuration refused: {problems}")
    if label == "A-vgpu-on":
        if xml.count("<vGPU>Disable</vGPU>") != 1:
            raise SystemExit("unexpected vGPU element count; nothing started")
        xml = xml.replace("<vGPU>Disable</vGPU>", "<vGPU>Enable</vGPU>")  # the ONLY change
    (run / "sandbox.wsb").write_text(xml, "utf-8")
    return run, xml


def final_audit(root: Path, run: Path, xml: str) -> list[str]:
    return wsb.audit_config(
        xml,
        allowed_root=root,
        input_dir=run / "in",
        tools_dir=root / "tools",
        output_dir=run / "out",
    )


def wsb_exe() -> str:
    launcher = wsb.WindowsSandboxLauncher()
    if launcher.wsb is None:
        raise SystemExit("wsb.exe not available")
    return str(launcher.wsb)


def control(root: Path, label: str) -> dict:
    launcher = wsb.WindowsSandboxLauncher()
    if launcher.any_running():
        raise SystemExit("a sandbox is running; nothing started")
    if not tools_ok(root):
        raise SystemExit("tool folder differs from its manifest; nothing started")
    run, xml = stage(root, label)
    record: dict = {
        "label": label,
        "run": str(run),
        "config_xml": xml,
        "config_sha256": hashlib.sha256(xml.encode()).hexdigest(),
        "final_config_audit": final_audit(root, run, xml),
        "guest_sha256": hashlib.sha256((run / "in" / "wsb_guest.py").read_bytes()).hexdigest(),
        "repo_guest_sha256": hashlib.sha256(
            Path(wsb.__file__).with_name("wsb_guest.py").read_bytes()
        ).hexdigest(),
        "input_before": folder_hashes(run / "in"),
        "output_before": sorted(x.name for x in (run / "out").iterdir()),
    }
    before = launcher.ids()
    record["listed_before"] = sorted(before)
    sid = None
    try:
        started = subprocess.run(  # noqa: S603 - fixed executable, argument list
            [wsb_exe(), "start", "--config", xml],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        ids = set(wsb.GUID.findall((started.stdout + started.stderr).lower())) - before
        sid = ids.pop() if len(ids) == 1 else None
        record["start"] = {"rc": started.returncode, "id": sid}
        if sid is None:
            raise RuntimeError("no single new id")
        execd = subprocess.run(  # noqa: S603
            [wsb_exe(), "exec", "--id", sid, "-c", PROBE_COMMAND, "-r", "System"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=WAIT_SECONDS,
        )
        record["exec"] = {"rc": execd.returncode, "stdout": execd.stdout[-300:]}
    except Exception as exc:  # noqa: BLE001 - recorded; the stop below always runs
        record["error"] = f"{type(exc).__name__}: {exc}"[:300]
    except BaseException as exc:  # Ctrl+C: stop first (finally), then re-raise
        record["error"] = type(exc).__name__
        raise
    finally:
        events: list[str] = []
        record["stopped"] = stop_all_new(launcher, before, sid, events)
        record["stop_events"] = events
        try:
            record["listed_after"] = sorted(launcher.ids())
        except wsb.LauncherError as exc:
            record["listed_after"] = f"unknown ({exc})"
    record["input_after"] = folder_hashes(run / "in")
    record["input_unchanged"] = record["input_after"] == record["input_before"]
    record["tools_unchanged"] = tools_ok(root)
    record["output_after"] = sorted(x.name for x in (run / "out").iterdir())
    if record["stopped"]:  # read only after a verified stop
        probe = run / "out" / "probe.json"
        if probe.is_file() and probe.stat().st_size <= 256 * 1024:
            record["probe"] = json.loads(probe.read_text("utf-8"))
    return record


def stop_all_new(
    launcher: wsb.WindowsSandboxLauncher, before: set[str], sid: str | None, events: list[str]
) -> bool:
    """Stop every new id until ``wsb list`` has been empty of new ids for QUIET_SECONDS.
    True only then; errors are recorded, never raised (the record must survive)."""
    deadline = time.monotonic() + 120
    quiet = None
    stopped: set[str] = set()
    while time.monotonic() < deadline:
        try:
            new = launcher.ids() - before
        except wsb.LauncherError as exc:
            events.append(f"status query failed: {exc}")
            if sid:
                with contextlib.suppress(wsb.LauncherError, OSError, subprocess.SubprocessError):
                    launcher.stop(sid)
            quiet = None
            time.sleep(2)
            continue
        if not new:
            quiet = quiet or time.monotonic()
            if time.monotonic() - quiet >= QUIET_SECONDS:
                events.append(f"stopped and verified: {sorted(stopped) or 'none'}")
                return True
        else:
            quiet = None
            for handle in sorted(new):
                try:
                    launcher.stop(handle)
                    stopped.add(handle)
                except (wsb.LauncherError, OSError, subprocess.SubprocessError) as exc:
                    events.append(f"stop error {type(exc).__name__}")
        time.sleep(2)
    events.append("stop NOT verified within 120 s")
    return False


def graphics(probe: dict | None) -> dict:
    """Both graphics channels as the pilot judges them (``judge_boundary``)."""
    probe = probe or {}
    video, devices = probe.get("video"), probe.get("display_devices")
    answered = wsb_pilot._string_list(video) and wsb_pilot._string_list(devices)
    return {
        "video": video,
        "display_devices": devices,
        "answered": answered,
        "detected": answered and len(video) >= 1 and len(devices) >= 1,
        "video_ok": video == [] and devices == [],  # pilot rule: only both empty passes
    }


def main() -> int:
    if "--i-have-approval" not in sys.argv:
        print("Not approved. See VGPU_CONTROL_PLAN.md; nothing was started.")
        return 2
    root = wsb.check_pilot_root(wsb_pilot.default_root(), forbidden=[wsb_pilot.REPO])
    report = root / "reports" / f"{time.strftime('%Y%m%d-%H%M%S')}-vgpu-control.json"
    results = [control(root, "A-vgpu-on")]
    halted = None
    if results[0].get("stopped") is not True or results[0].get("listed_after") != []:
        halted = "stop_failed: run A not verified as stopped - run B NOT started, check manually"
    else:
        results.append(control(root, "B-vgpu-off"))
    for result in results:
        result["graphics"] = graphics(result.get("probe"))
        probe = result.get("probe")
        result["network"] = wsb_pilot.judge_network(probe) if probe else None
    a = results[0]
    b = results[1] if len(results) > 1 else {}
    expected = (
        halted is None
        and a.get("stopped") is True
        and b.get("stopped") is True
        and a.get("listed_after") == []
        and b.get("listed_after") == []
        and a["graphics"]["detected"]  # A: GPU reported by both channels -> boundary fails
        and a["graphics"]["video_ok"] is False
        and b["graphics"]["answered"]
        and b["graphics"]["video_ok"] is True  # B: none -> vGPU part of the boundary passes
        and b.get("final_config_audit") == []
        and all(r.get("input_unchanged") and r.get("tools_unchanged") for r in results)
        and all(r.get("output_after") == ["probe.json"] for r in results)
    )
    body = {"results": results, "halted": halted, "as_expected": bool(expected)}
    report.write_text(json.dumps(body, indent=2), "utf-8")
    print(json.dumps({"as_expected": bool(expected), "halted": halted, "report": str(report)}))
    return 0 if expected else 1


if __name__ == "__main__":
    sys.exit(main())
