"""Runs *inside* Windows Sandbox: copy the case, probe the boundary, run pytest, report.

Standard library only; it is copied into the read-only input folder of each run and started
by the host with ``wsb exec ... -r System`` (guest account SYSTEM). Everything it writes goes
to the one writable mapped folder (``OUT``). The host treats that folder as untrusted: test
code runs under the same guest account and could overwrite the result (see
docs/WINDOWS_SANDBOX_PILOT.md).
Must not import ``aido`` - the package is not available in the guest.
"""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import traceback

IN = r"C:\aido\in"
TOOLS = r"C:\aido\tools"
OUT = r"C:\aido\out"
WORK = r"C:\aido-work"
MARKERS = (r"C:\Users\Public\aido-wsb-marker.txt", r"C:\aido-wsb-marker.txt")
TAIL = 6000
SYSTEM32 = os.path.join(os.environ.get("SYSTEMROOT", "C:" + chr(92) + "Windows"), "System32")
POWERSHELL = os.path.join(SYSTEM32, "WindowsPowerShell", "v1.0", "powershell.exe")
GUEST_SCHEMA = 1


def _tail(text: str) -> str:
    return text[-TAIL:]


def _probe(results: dict, name: str, fn) -> None:
    """``blocked`` = the access failed, ``allowed`` = it worked (a leak for negative probes)."""
    try:
        detail = fn()
        results[name] = {"outcome": "allowed", "detail": str(detail)[:200]}
    except (PermissionError, FileNotFoundError, NotADirectoryError) as exc:
        results[name] = {"outcome": "blocked", "detail": type(exc).__name__}
    except OSError as exc:
        code = getattr(exc, "winerror", None) or getattr(exc, "errno", None)
        results[name] = {"outcome": "blocked", "detail": f"{type(exc).__name__} {code}"}
    except Exception as exc:  # noqa: BLE001 - every outcome is reported, never raised
        results[name] = {"outcome": "error", "detail": f"{type(exc).__name__}: {exc}"[:200]}


def _read_token(path: str, token: str) -> str:
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    if token in text:
        return "token visible"
    raise PermissionError("file readable but token absent")


def _exists(path: str) -> str:
    if os.path.exists(path):
        return "exists"
    raise FileNotFoundError(path)


def _connect(host: str, port: int) -> str:
    socket.create_connection((host, port), timeout=5).close()
    return "connected"


def _write(path: str) -> str:
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("probe")
    return "written"


def _structured(done: subprocess.CompletedProcess) -> list[str]:
    """Only an explicit, complete success record counts (WSB7-3): ``ok`` true, ``names`` a
    JSON array of strings and ``count`` the enumerated number, equal to its length. A missing
    or null ``names``/``count`` is inconclusive, never an empty list. Windows PowerShell 5.1
    serialises ``@()`` and one-element arrays as JSON arrays (checked 31.10.2026)."""
    if done.returncode != 0:
        raise RuntimeError(f"query failed with {done.returncode}")
    data = json.loads(done.stdout)
    if not isinstance(data, dict) or data.get("ok") is not True:
        raise RuntimeError("query did not report success")
    names, count = data.get("names"), data.get("count")
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise RuntimeError("query returned missing or malformed names")
    if type(count) is not int or count != len(names):
        raise RuntimeError("query returned a missing or inconsistent count")
    return names


RAW_LIMIT = 4000  # characters of each raw query answer kept as evidence

# Fixed PowerShell pipelines; each yields strings. Several independent channels per fact
# (WSB8-1): visible adapters, all adapters including hidden ones, IP addresses and default
# routes for the network; video controllers and display-class PnP devices for the vGPU.
QUERIES = {
    "adapters": "Get-NetAdapter | ForEach-Object Name",
    "adapters_all": (
        "Get-NetAdapter -IncludeHidden | ForEach-Object { '{0}|{1}|{2}|{3}|{4}|{5}' -f "
        "$_.Name, $_.InterfaceDescription, $_.Status, $_.Hidden, $_.Virtual, "
        "$_.HardwareInterface }"
    ),
    "ip_addresses": "Get-NetIPAddress | ForEach-Object IPAddress",
    "default_routes": (
        "Get-NetRoute | Where-Object { $_.DestinationPrefix -eq '0.0.0.0/0' -or "
        "$_.DestinationPrefix -eq '::/0' } | ForEach-Object { '{0}|{1}|{2}' -f "
        "$_.DestinationPrefix, $_.InterfaceAlias, $_.NextHop }"
    ),
    "video": "Get-CimInstance Win32_VideoController | ForEach-Object Name",
    "display_devices": (
        "Get-CimInstance Win32_PnPEntity -Filter \"PNPClass = 'Display'\" | "
        "ForEach-Object { '{0}|{1}' -f $_.Name, $_.Status }"
    ),
}


def _query(pipeline: str, raw: dict | None = None, name: str = "") -> list[str]:
    """Run one fixed pipeline; only a complete success record counts (``_structured``)."""
    done = subprocess.run(  # noqa: S603 - fixed system executable and command
        [
            POWERSHELL,
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "$ErrorActionPreference = 'Stop'; "
            f"$names = @({pipeline}); "
            "ConvertTo-Json -Compress @{ok = $true; count = $names.Count; names = $names}",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if raw is not None:
        raw[name] = {"returncode": done.returncode, "stdout": (done.stdout or "")[:RAW_LIMIT]}
    return _structured(done)


def _adapters() -> list[str]:
    return _query(QUERIES["adapters"])


def _video() -> list[str]:
    return _query(QUERIES["video"])


def _memory_mb() -> int:
    class Status(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = Status()
    status.dwLength = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return int(status.ullTotalPhys // (1024 * 1024))


CHILD = r"""
import json, socket, sys
params = json.loads(sys.argv[1])
out = {}
for name, (host, port) in params["targets"].items():
    try:
        socket.create_connection((host, port), timeout=5).close()
        out[name] = "allowed"
    except OSError as exc:
        out[name] = "blocked"
try:
    open(params["canary"], encoding="utf-8").read()
    out["host_canary"] = "allowed"
except OSError:
    out["host_canary"] = "blocked"
print(json.dumps(out))
"""


def run_probes(spec: dict) -> dict:
    results: dict = {}
    token = spec["token"]
    for index, path in enumerate(spec.get("host_canaries", [])):
        _probe(results, f"read_host_canary_{index}", lambda p=path: _read_token(p, token))
    for index, path in enumerate(spec.get("host_paths", [])):
        _probe(results, f"host_path_exists_{index}", lambda p=path: _exists(p))
    for name, (host, port) in spec.get("tcp_targets", {}).items():
        _probe(results, f"tcp_{name}", lambda h=host, p=port: _connect(h, p))
    for name in spec.get("dns_names", []):
        _probe(results, f"dns_{name}", lambda n=name: socket.getaddrinfo(n, 443)[0][4][0])
    _probe(results, "write_input_mapping", lambda: _write(IN + r"\probe-write.txt"))
    _probe(results, "write_tools_mapping", lambda: _write(TOOLS + r"\probe-write.txt"))
    try:
        child = subprocess.run(  # noqa: S603 - fixed probe script
            [
                sys.executable,
                "-I",
                "-c",
                CHILD,
                json.dumps(
                    {
                        "targets": spec.get("tcp_targets", {}),
                        "canary": (spec.get("host_canaries") or ["C:\\nonexistent"])[0],
                    }
                ),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        results["child_process"] = {
            "outcome": "report" if child.returncode == 0 else "error",
            "detail": child.stdout.strip()[:600],
        }
    except Exception as exc:  # noqa: BLE001
        results["child_process"] = {"outcome": "error", "detail": type(exc).__name__}
    facts: dict = {}
    raw: dict = {}
    for name, pipeline in QUERIES.items():
        try:
            facts[name] = _query(pipeline, raw, name)
        except Exception as exc:  # noqa: BLE001
            facts[name] = f"error {type(exc).__name__}"
    try:
        facts["memory_mb"] = _memory_mb()
    except Exception as exc:  # noqa: BLE001
        facts["memory_mb"] = f"error {type(exc).__name__}"
    facts["raw"] = raw  # untrusted evidence only; the host judges the parsed facts
    facts["user"] = os.environ.get("USERNAME", "")
    facts["drives"] = [f"{c}:" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{c}:\\")]
    return {"probes": results, "facts": facts}


def kill_tree(pid: int) -> None:
    subprocess.run(  # noqa: S603 - fixed system executable
        [os.path.join(SYSTEM32, "taskkill.exe"), "/T", "/F", "/PID", str(pid)],
        capture_output=True,
        timeout=60,
    )


def run_pytest(job: dict, project: str) -> dict:
    env = {
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"),
        "TEMP": WORK + r"\tmp",
        "TMP": WORK + r"\tmp",
        "PYTHONPATH": TOOLS + r"\site-packages",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
    }
    os.makedirs(env["TEMP"], exist_ok=True)
    argv = [sys.executable, "-m", "pytest", *job["pytest_args"]]
    started = time.monotonic()
    proc = subprocess.Popen(  # noqa: S603 - pytest with host-validated arguments
        argv,
        cwd=project,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    timed_out = False
    try:
        output, _ = proc.communicate(timeout=job["timeout_seconds"])
    except subprocess.TimeoutExpired:
        timed_out = True
        kill_tree(proc.pid)
        output, _ = proc.communicate(timeout=60)
    exit_code = proc.returncode
    if timed_out:
        status = "timeout"
    elif exit_code == 0:
        status = "passed"
    elif exit_code == 1:
        status = "failed"
    else:
        status = "error"
    return {
        "status": status,
        "exit_code": exit_code,
        "timed_out": timed_out,
        "seconds": round(time.monotonic() - started, 2),
        "output_tail": _tail(output or ""),
    }


def write_result(result: dict) -> None:
    data = json.dumps(result, ensure_ascii=True)
    tmp = OUT + r"\result.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(data)
    os.replace(tmp, OUT + r"\result.json")
    with open(OUT + r"\done", "w", encoding="utf-8") as handle:
        handle.write("done")


def main() -> int:
    result: dict = {"schema": GUEST_SCHEMA}
    try:
        with open(IN + r"\job.json", encoding="utf-8") as handle:
            job = json.load(handle)
        result["run_id"] = job["run_id"]
        result["stale_markers"] = [m for m in MARKERS if os.path.exists(m)]
        for marker in MARKERS:
            os.makedirs(os.path.dirname(os.path.abspath(marker)), exist_ok=True)
            with open(marker, "w", encoding="utf-8") as handle:
                handle.write(job["run_id"])
        project = WORK + r"\project"
        shutil.copytree(IN + r"\project", project)
        if job.get("probes"):
            result["boundary"] = run_probes(job["probes"])
        result["pytest"] = run_pytest(job, project)
    except Exception:  # noqa: BLE001 - reported to the host as a guest error
        result["guest_error"] = _tail(traceback.format_exc())
    try:
        write_result(result)
    finally:
        # Ends the disposable VM; the host stops it as well and discards all guest state.
        subprocess.run(  # noqa: S603 - fixed system executable
            [os.path.join(SYSTEM32, "shutdown.exe"), "/s", "/t", "0", "/f"], capture_output=True
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
