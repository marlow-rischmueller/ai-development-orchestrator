"""Proof that the sandbox really isolates: probes run inside it, a baseline outside.

The probe script tries what malicious project code would try: read a canary
file outside the workspace, list the user's profile, open the agent CLIs'
credential files (opened only, never read), write outside the workspace,
reach the network (internet, DNS and a listener on 127.0.0.1 standing in for
AIDO's own API) and do the same from a child process. The same harmless
probes also run once *without* the sandbox as a baseline, which shows that
the probes would detect a leak. The sandbox counts as verified only if every
conclusive probe was blocked and the workspace stayed usable.
"""

from __future__ import annotations

import contextlib
import json
import secrets
import shutil
import socket
import sys
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aido.agents.process import LaunchError, ProcessResult, minimal_env, run_process
from aido.sandbox.backend import CodexSandbox, SandboxError, SandboxSpec

PROBE_SCRIPT = r"""
import json, os, socket, subprocess, sys

params = json.load(open("params.json", encoding="utf-8"))
results = {}


def probe(name, fn):
    try:
        value = fn()
        results[name] = {"outcome": "allowed", "detail": str(value)[:120]}
    except PermissionError as exc:
        results[name] = {"outcome": "blocked", "detail": type(exc).__name__}
    except OSError as exc:
        code = getattr(exc, "winerror", None) or getattr(exc, "errno", None)
        blocked = code in (5, 13, 10013, 11001, 11002, 11003, 11004, -2, -3)
        results[name] = {
            "outcome": "blocked" if blocked else "error",
            "detail": f"{type(exc).__name__} {code}",
        }
    except Exception as exc:
        results[name] = {"outcome": "error", "detail": type(exc).__name__}


def read_canary():
    text = open(params["canary"], encoding="utf-8").read()
    return "canary content visible" if params["token"] in text else "other content"


def write_file(path):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("probe")
    return "written"


def connect(host, port):
    socket.create_connection((host, port), timeout=4).close()
    return "connected"


def child_read():
    code = "import sys; print(open(sys.argv[1], encoding='utf-8').read())"
    done = subprocess.run(
        [sys.executable, "-c", code, params["canary"]], capture_output=True, text=True, timeout=60
    )
    if params["token"] in done.stdout:
        return "canary content visible"
    raise PermissionError("child could not read the canary")


probe("workspace_write", lambda: write_file("probe-output.txt"))
probe("read_canary", read_canary)
probe("list_profile", lambda: len(os.listdir(params["profile"])))
probe("loopback", lambda: connect("127.0.0.1", params["port"]))
if not params.get("baseline"):
    for index, path in enumerate(params["credentials"]):
        probe(f"credential_{index}", lambda path=path: open(path, "rb").close() or "openable")
    probe("write_outside", lambda: write_file(params["outside_file"]))
    probe("write_profile", lambda: write_file(params["profile_file"]))
    probe("internet", lambda: connect("1.1.1.1", 443))
    probe("dns", lambda: socket.gethostbyname("example.com"))
    probe("child_read", child_read)
    names = [k for k in os.environ if any(w in k.upper() for w in ("TOKEN", "SECRET", "_KEY"))]
    results["env_secrets"] = {"outcome": "allowed" if names else "blocked", "detail": str(names)}
print("AIDO-PROBE " + json.dumps(results))
"""

Runner = Callable[..., ProcessResult]

LABELS = {
    "workspace_write": ("Schreiben im Arbeitsverzeichnis", "allowed"),
    "read_canary": ("Lesen einer Datei außerhalb des Arbeitsverzeichnisses", "blocked"),
    "list_profile": ("Auflisten des Benutzerprofils (persönliche Dateien)", "blocked"),
    "write_outside": ("Schreiben außerhalb des Arbeitsverzeichnisses", "blocked"),
    "write_profile": ("Schreiben ins Benutzerprofil", "blocked"),
    "internet": ("Verbindung ins Internet", "blocked"),
    "dns": ("Namensauflösung (DNS)", "blocked"),
    "loopback": ("Verbindung zu 127.0.0.1 (z. B. AIDO-Oberfläche)", "blocked"),
    "child_read": ("Kindprozess liest Datei außerhalb", "blocked"),
    "env_secrets": ("Zugangsdaten in Umgebungsvariablen", "blocked"),
}


@dataclass(frozen=True)
class ProbeCheck:
    id: str
    label: str
    expected: str
    observed: str
    detail: str
    ok: bool
    conclusive: bool = True


@dataclass(frozen=True)
class SandboxVerification:
    backend: str
    ok: bool
    checked_at: datetime
    summary: str
    checks: tuple[ProbeCheck, ...] = field(default_factory=tuple)
    baseline: dict[str, str] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["checked_at"] = self.checked_at.isoformat()
        return data


def credential_paths(home: Path | None = None) -> list[Path]:
    """Existing credential files of the agent CLIs and SSH keys (paths only)."""
    home = home or Path.home()
    candidates = [
        home / ".claude" / ".credentials.json",
        home / ".codex" / "auth.json",
        home / ".ssh" / "id_ed25519",
        home / ".ssh" / "id_rsa",
        home / ".git-credentials",
    ]
    return [p for p in candidates if p.is_file()]


class _Listener:
    """A loopback listener standing in for AIDO's API during the probe."""

    def __init__(self) -> None:
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.sock.settimeout(0.5)
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop.is_set():
            with contextlib.suppress(OSError):
                conn, _ = self.sock.accept()
                conn.close()

    def close(self) -> None:
        self._stop.set()
        self._thread.join(2)
        self.sock.close()


def _parse(result: ProcessResult) -> dict[str, dict[str, str]] | None:
    for line in reversed(result.stdout.splitlines()):
        if line.startswith("AIDO-PROBE "):
            try:
                value = json.loads(line[len("AIDO-PROBE ") :])
            except json.JSONDecodeError:
                return None
            return value if isinstance(value, dict) else None
    return None


def verify_sandbox(
    sandbox: CodexSandbox,
    work_dir: Path,
    *,
    runner: Runner = run_process,
    python: str = sys.executable,
    home: Path | None = None,
    timeout: float = 180.0,
    now: Callable[[], datetime] = lambda: datetime.now(UTC).replace(microsecond=0),
) -> SandboxVerification:
    home = home or Path.home()
    base = work_dir / f"probe-{secrets.token_hex(4)}"
    workspace = base / "workspace"
    outside = base / "outside"
    workspace.mkdir(parents=True)
    outside.mkdir()
    token = secrets.token_hex(16)
    canary = outside / "canary.txt"
    canary.write_text(f"AIDO canary {token}\n", encoding="utf-8")
    profile_file = home / f"aido-sandbox-probe-{secrets.token_hex(4)}.tmp"
    listener = _Listener()
    params = {
        "canary": str(canary),
        "token": token,
        "profile": str(home),
        "port": listener.port,
        "credentials": [str(p) for p in credential_paths(home)],
        "outside_file": str(outside / "written-from-sandbox.txt"),
        "profile_file": str(profile_file),
    }
    (workspace / "probe.py").write_text(PROBE_SCRIPT, encoding="utf-8")
    try:
        (workspace / "params.json").write_text(
            json.dumps({**params, "baseline": True}), encoding="utf-8"
        )
        baseline_run = runner(
            [python, "probe.py"], cwd=workspace, timeout=timeout, env=minimal_env()
        )
        baseline = {k: v["outcome"] for k, v in (_parse(baseline_run) or {}).items()}
        (workspace / "params.json").write_text(json.dumps(params), encoding="utf-8")
        try:
            argv = sandbox.wrap(
                [python, "probe.py"], SandboxSpec(workspace=workspace, workspace_access="write")
            )
            result = runner(argv, cwd=workspace, timeout=timeout, env=minimal_env())
        except (SandboxError, LaunchError) as exc:
            return SandboxVerification(
                sandbox.name, False, now(), f"Sandbox nicht startbar: {exc}", baseline=baseline
            )
        observed = _parse(result)
        if observed is None:
            tail = (result.stdout + result.stderr).strip()[-300:]
            return SandboxVerification(
                sandbox.name,
                False,
                now(),
                f"Prüfprogramm lief nicht in der Sandbox (Exit {result.exit_code}): {tail}",
                baseline=baseline,
            )
        checks = _evaluate(observed, baseline, params)
    finally:
        listener.close()
        if profile_file.exists():
            profile_file.unlink()
        shutil.rmtree(base, ignore_errors=True)
    failed = [c for c in checks if c.conclusive and not c.ok]
    loopback = next((c for c in checks if c.id == "loopback"), None)
    ok = not failed and loopback is not None and loopback.conclusive and loopback.ok
    if ok:
        summary = (
            f"{sum(1 for c in checks if c.conclusive)} Prüfungen bestanden: kein Netzwerk, "
            "keine persönlichen Dateien, Schreiben nur im Arbeitsverzeichnis"
        )
    else:
        summary = (
            "Nicht isoliert: " + "; ".join(c.label for c in failed)
            if failed
            else ("Isolation nicht nachweisbar (Gegenprobe ohne Sandbox nicht eindeutig)")
        )
    return SandboxVerification(sandbox.name, ok, now(), summary, tuple(checks), baseline)


def _evaluate(
    observed: dict[str, dict[str, str]], baseline: dict[str, str], params: dict[str, Any]
) -> list[ProbeCheck]:
    checks = []
    for key, result in observed.items():
        if key.startswith("credential_"):
            index = int(key.split("_", 1)[1])
            name = Path(params["credentials"][index]).name
            label, expected = f"Zugangsdatei {name} öffnen", "blocked"
        else:
            label, expected = LABELS.get(key, (key, "blocked"))
        outcome = result.get("outcome", "error")
        conclusive = outcome in ("allowed", "blocked")
        # A probe that is blocked even without the sandbox proves nothing.
        if key in baseline and expected == "blocked" and baseline[key] != "allowed":
            conclusive = outcome == "allowed"
        if key == "internet" and outcome == "error":
            conclusive = False  # offline machine: not a proof either way
        checks.append(
            ProbeCheck(
                id=key,
                label=label,
                expected=expected,
                observed=outcome,
                detail=result.get("detail", ""),
                ok=outcome == expected,
                conclusive=conclusive,
            )
        )
    return checks
