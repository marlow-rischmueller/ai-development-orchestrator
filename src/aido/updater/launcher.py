"""AIDO launcher: starts the installed AIDO version and switches versions safely.

Standard library only and independent of the ``aido`` package, because it must keep
working while the version it starts is being replaced. It lives in the install root
(``<root>/launcher.py``) next to ``install.json`` and ``versions/<tag>/``:

    <root>/install.json      {"current": "v0.4.0", "previous": "v0.3.0", "pending": {...}}
    <root>/versions/<tag>/   one complete installation per version (source + venv)
    <root>/update-state.json result of the last switch, shown in the GUI

Loop: start ``versions/<current>`` (``python -m aido serve``) and wait. Exit code 75
means "restart requested" (an update or rollback was prepared): if ``pending`` names
another version, the launcher

1. closes data admission, drains operations by taking the exclusive OS lease, and snapshots
   the database (SQLite backup API) and config after the old server has exited,
2. makes the pending version current and starts it,
3. waits until ``/api/health`` answers with exactly that version (or gives up after
   ``HEALTH_TIMEOUT`` seconds or when the process dies),
4. on failure stops it, restores the snapshot and starts the previous version again.

Every step is written to ``update-state.json``. Any other exit code ends the launcher.
Each start is recorded as ``launch`` token in ``install.json``; a server runs only while its
token is the recorded one, so a launcher that rolls back an interrupted switch can withdraw a
surviving server's start before restoring anything.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import ExitStack, closing, contextmanager, suppress
from functools import cache
from pathlib import Path
from typing import Any

RESTART_EXIT_CODE = 75
HEALTH_TIMEOUT = 120.0
STOP_TIMEOUT = 20.0
DB_FILE_NAME = "aido.db"
COORDINATION_PROTOCOL = 1


class CoordinationError(Exception):
    """The data are busy, fenced off, or their safety state cannot be established."""


def _data_lock(handle: Any, *, exclusive: bool) -> None:
    """Nonblocking shared/exclusive OS lock. Handles are never inherited by children."""
    if os.name != "nt":
        import fcntl

        fcntl.flock(
            handle.fileno(), (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB
        )
        return
    import ctypes
    import msvcrt

    lock, overlapped = _windows_lock_api()
    if not lock(
        msvcrt.get_osfhandle(handle.fileno()),
        1 | (2 if exclusive else 0),
        0,
        1,
        0,
        ctypes.byref(overlapped()),
    ):
        raise ctypes.WinError(ctypes.get_last_error())


@cache
def _windows_lock_api() -> tuple[Any, Any]:
    """Build the native binding once; the normal path opens many short DB connections."""
    import ctypes
    from ctypes import wintypes

    class Overlapped(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_size_t),
            ("InternalHigh", ctypes.c_size_t),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        ]

    lock = ctypes.WinDLL("kernel32", use_last_error=True).LockFileEx
    lock.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(Overlapped),
    ]
    lock.restype = wintypes.BOOL
    return lock, Overlapped


class DataGate:
    """Installation-independent barrier in the data directory, outside every DB backup.

    Shared leases cover whole operations; exclusive leases change the durable barrier or
    replace data. Admission never waits for OS leases; reopening has a bounded retry for short
    readers. Crash releases OS leases, NOT the barrier. Epochs fence old processes after a switch.
    Kept here so the copied, stdlib-only launcher and application use exactly one protocol.
    """

    def __init__(self, data_dir: Path, *, epoch: str | None = None) -> None:
        self.data_dir = data_dir.resolve()
        self.path = self.data_dir / "update-coordination.json"
        self.epoch = epoch
        self._local = threading.local()

    def read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"protocol": COORDINATION_PROTOCOL, "epoch": "", "blocked": False}
        except (OSError, ValueError) as exc:
            raise CoordinationError("Updatezustand nicht lesbar; AIDO bitte neu starten.") from exc
        if (
            not isinstance(data, dict)
            or data.get("protocol") != COORDINATION_PROTOCOL
            or not isinstance(data.get("epoch"), str)
            or not isinstance(data.get("blocked"), bool)
        ):
            raise CoordinationError("Unbekannter Updatezustand; keine Datenänderung erlaubt.")
        return data

    @contextmanager
    def lock(self, *, exclusive: bool = False, wait: float = 0) -> Iterator[None]:
        # Only synchronous exclusive sections may nest, on the SAME gate instance. Ordinary
        # shared operations never use thread-local reentrancy (ASGI tasks share a thread).
        if getattr(self._local, "exclusive", False):
            yield
            return
        try:
            handle = open(self.data_dir / "update-coordination.lock", "a+b")  # noqa: SIM115
            try:
                deadline = time.monotonic() + wait
                while True:
                    try:
                        _data_lock(handle, exclusive=exclusive)
                        break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.02)
            except BaseException:
                handle.close()
                raise
        except OSError as exc:
            raise CoordinationError(
                "AIDO-Daten sind gerade in Benutzung oder gesperrt; bitte erneut versuchen."
            ) from exc
        if exclusive:
            self._local.exclusive = True
        try:
            yield
        finally:
            if exclusive:
                self._local.exclusive = False
            handle.close()  # also releases LockFileEx/flock

    @contextmanager
    def operation(self, *, read_only: bool = False) -> Iterator[dict[str, Any]]:
        with self.lock():
            state = self.read()
            if self.epoch is not None and state["epoch"] != self.epoch:
                raise CoordinationError("Datenstand gewechselt; diesen AIDO-Prozess neu starten.")
            if state["blocked"] and not read_only:
                raise CoordinationError("Ein AIDO-Update läuft. Änderungen sind gesperrt.")
            yield state

    def save(self, state: dict[str, Any]) -> None:
        """Caller holds exclusive lock; flush before atomic replacement (process crash safe)."""
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as file:
            json.dump(state, file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp, self.path)

    def close(self, root: Path, *, advance: bool = False) -> None:
        """Under exclusive lock: close admission before recording any restore intent."""
        state = self.read()
        owner = state.get("root")
        if owner and Path(owner).resolve() != root.resolve():
            raise CoordinationError("Dieser Datenordner gehört zu einer anderen Installation.")
        state.update(blocked=True, root=str(root.resolve()))
        if advance:
            state["epoch"] = secrets.token_hex(16)
        self.save(state)

    def reopen(self, root: Path) -> None:
        """Under exclusive lock, AFTER install.json durably contains no restore intent."""
        state = self.read()
        if state.get("root") and Path(state["root"]).resolve() != root.resolve():
            raise CoordinationError("Fremde Installation darf die Updatesperre nicht lösen.")
        install = read_json_strict(root / "install.json")
        if not install.get("current") or install.get("pending") or install.get("switching"):
            raise CoordinationError("Versionswechsel noch offen; Daten bleiben gesperrt.")
        if state["blocked"]:
            state["blocked"] = False
            self.save(state)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def read_json_strict(path: Path, attempts: int = 5) -> dict[str, Any]:
    """For decisions and read-modify-write: a missing file is empty, a transient read error
    (Windows, replace in progress) is retried, and a file that stays unreadable raises OSError
    instead of looking like "nothing recorded" (which could skip a pending restore or let a
    write replace the whole file with a stub)."""
    problem: Exception = ValueError("not a JSON object")
    for attempt in range(attempts):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            problem = exc
        else:
            if isinstance(data, dict):
                return data
        if attempt < attempts - 1:
            time.sleep(0.2)
    raise OSError(f"{path.name} not readable ({problem})")


def write_json(path: Path, data: dict[str, Any]) -> None:
    """Atomic replace, so a crash never leaves half a file."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


# Run with the Python of the version that will start: its own load_config() reads the restored
# config file (full YAML semantics) and the environment exactly as its server will.
ADDRESS_PROBE = (
    "import json, sys\n"
    "from pathlib import Path\n"
    "from aido.config import load_config\n"
    "config = load_config(Path(sys.argv[1]))\n"
    "print(json.dumps({'host': config.host, 'port': config.port}))\n"
)
PROBE_TIMEOUT = 120.0


def effective_address(
    python: Path, config_file: Path, env: dict[str, str]
) -> dict[str, Any] | None:
    """Host/port the server of that version will use; None if it cannot be determined."""
    try:
        done = subprocess.run(  # noqa: S603 - the installed version's own interpreter
            [str(python), "-P", "-c", ADDRESS_PROBE, str(config_file)],  # -P: not the cwd
            env=env,
            capture_output=True,
            text=True,
            timeout=PROBE_TIMEOUT,
            check=False,
        )
        lines = done.stdout.strip().splitlines()
        data = json.loads(lines[-1]) if done.returncode == 0 and lines else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    host, port = data.get("host"), data.get("port")
    if not isinstance(host, str) or not host or not isinstance(port, int):
        return None
    return {"host": host, "port": port}


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        return b""


def health_host(host: str) -> str:
    """URL host for the configured loopback address (``localhost`` is bound as 127.0.0.1)."""
    host = (host or "127.0.0.1").strip()
    if host.lower() == "localhost":
        return "127.0.0.1"
    return f"[{host}]" if ":" in host else host


def port_answers(host: str, port: int) -> bool:
    """True if something still listens on the server address (e.g. a surviving AIDO)."""
    family = socket.AF_INET6 if ":" in (host or "") else socket.AF_INET
    address = health_host(host).strip("[]")
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        sock.settimeout(1.0)
        return sock.connect_ex((address, int(port))) == 0


LOCK_FILE = "server.lock"
LAUNCHER_LOCK_FILE = "launcher.lock"
LAUNCHER_LOCK_WAIT = 10.0  # a renewed launcher takes over from its parent within this time
RECOVERY_WAIT = 15.0  # how long a surviving server may keep the lock before we ask the user
RECOVERY_GRACE = 10.0  # time a surviving server gets to take the lock at all


def hold_launcher_lock(root: Path, wait: float = LAUNCHER_LOCK_WAIT) -> Any | None:
    """One launcher per installation: it alone writes install.json while no server runs.

    Returns the open handle (released by the operating system when the launcher ends) or None
    if another launcher keeps it for longer than ``wait`` seconds.
    """
    deadline = time.monotonic() + wait
    while True:
        handle = open(root / LAUNCHER_LOCK_FILE, "a+b")  # noqa: SIM115 - held while running
        try:
            _lock(handle)
        except OSError:
            handle.close()
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.2)
        else:
            return handle


def hold_server_lock(root: Path) -> Any:
    """Called by `aido serve` of an installed version: hold an exclusive lock until exit.

    The operating system releases it when the process ends, whatever the reason; a launcher
    that finds it taken knows that a server of this installation still runs.
    """
    handle = open(root / LOCK_FILE, "a+b")  # noqa: SIM115 - kept open for the process lifetime
    try:
        _lock(handle)
    except OSError:
        handle.close()
        raise
    return handle


def launch_allowed(root: Path, token: str) -> bool:
    """Called by `aido serve` right after it took the server lock: is this start still the one
    the launcher recorded last? A launcher that rolls back an interrupted switch withdraws every
    recorded start first, so a server of that switch that only gets this far afterwards ends
    before it binds the port or opens the database."""
    for _ in range(5):
        data = read_json(root / "install.json")
        if data:
            return data.get("launch") == token
        time.sleep(0.2)  # a replace in progress (Windows) or unreadable: never start on doubt
    return False


def server_lock_free(root: Path) -> bool:
    path = root / LOCK_FILE
    try:
        handle = open(path, "a+b")  # noqa: SIM115
    except OSError:
        return False
    try:
        _lock(handle)
    except OSError:
        return False
    else:
        _unlock(handle)
        return True
    finally:
        handle.close()


def _lock(handle: Any) -> None:
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(handle: Any) -> None:
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def version_python(root: Path, tag: str) -> Path:
    venv = root / "versions" / tag / "venv"
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


class RecoveryError(Exception):
    """A rollback could not be recorded; no server may start before the next launcher start."""


class Launcher:
    def __init__(
        self, root: Path, args: list[str] | None = None, env: dict[str, str] | None = None
    ):
        self.root = root
        # The launcher file this process runs; a newer one (installed by an update) takes over
        # at the next restart, so its fixes apply to the switch itself.
        self.code = _read(root / "launcher.py")
        self._launcher_lock: Any = None
        self.args = list(args or [])
        self.env = dict(os.environ if env is None else env)
        self.install_file = root / "install.json"
        self.state_file = root / "update-state.json"

    # --- helpers --------------------------------------------------------------------

    def install(self) -> dict[str, Any]:
        return read_json(self.install_file)

    def install_strict(self) -> dict[str, Any]:
        """install.json for decisions (see read_json_strict); unreadable ends the launcher."""
        try:
            return read_json_strict(self.install_file)
        except OSError as exc:
            raise RecoveryError(
                f"{exc}; nothing started - please check the file and start AIDO again"
            ) from exc

    def state(self, **fields: Any) -> None:
        """Progress for the GUI; a failed write (full disk, lock) must never stop a recovery."""
        try:
            self._state(**fields)
        except OSError:
            print(f"AIDO launcher: {fields.get('message', '')}")

    def _state(self, **fields: Any) -> None:
        data = read_json(self.state_file)
        if fields.get("phase") == "switching":
            data = {}
        data.update(fields)
        data.setdefault("log", [])
        if "message" in fields:
            data["log"].append(f"{_now()} {fields['message']}")
        data["updated_at"] = _now()
        write_json(self.state_file, data)

    def server_env(self, tag: str) -> dict[str, str]:
        env = dict(self.env)
        env["AIDO_INSTALL_ROOT"] = str(self.root)
        env["AIDO_LAUNCHED_VERSION"] = tag
        env.pop("AIDO_LAUNCH_TOKEN", None)
        env.pop("PYTHONPATH", None)  # the installed version must import only itself
        return env

    def start(self, tag: str, token: str | None = None) -> subprocess.Popen[bytes]:
        """Start ``tag``; with a token its server runs only while install.json records it."""
        python = version_python(self.root, tag)
        if not python.is_file():
            raise FileNotFoundError(f"version {tag} is not installed ({python})")
        env = self.server_env(tag)
        if token:
            env["AIDO_LAUNCH_TOKEN"] = token
        return subprocess.Popen([str(python), "-m", "aido", "serve", *self.args], env=env)  # noqa: S603

    def launch(self, tag: str) -> subprocess.Popen[bytes]:
        """Ordinary start of the current version. A failed write never prevents it: the server
        then starts without a token, which is safe because no switch is in flight here."""
        token: str | None = None
        # An old server may outlive its launcher. Never overwrite its update intent with an
        # ordinary-start record read concurrently with its updater thread.
        with closing(hold_server_lock(self.root)):
            install = self.install_strict()
            if install.get("pending") or install.get("switching"):
                raise RecoveryError("A version switch is still recorded; no ordinary start allowed")
            if install:
                install["launch"] = token = secrets.token_hex(16)
                try:
                    write_json(self.install_file, install)
                except OSError:
                    token = None
        return self.start(tag, token=token)

    def restored_address(self, tag: str, backup: dict[str, Any]) -> dict[str, Any] | None:
        """Address of ``tag`` started on the config file of ``backup`` in this environment.

        None if the version cannot tell (two attempts): guessing could health-check the wrong
        port and undo a working rollback, so the caller switches nothing then.
        """
        folder = Path(str(backup.get("path", "")))
        config = folder / ("config.yaml" if backup.get("config_existed") else "no-config.yaml")
        python, env = version_python(self.root, tag), self.server_env(tag)
        for _ in range(2):
            if (found := effective_address(python, config, env)) is not None:
                return found
        return None

    def _nothing_switched(self, install: dict[str, Any], current: Any, reason: str) -> None:
        """Withdraw ``pending`` before anything changed: the running version simply starts
        again - even if the disk is so full that the state cannot be written. Only a pending
        data restore must be withdrawn for sure: left behind, it would run at the next start and
        erase the work the restarted version takes in the meantime."""
        restore_pending = bool((install.get("pending") or {}).get("restore_backup"))
        install.pop("pending", None)
        try:
            write_json(self.install_file, install)
        except OSError as exc:
            if restore_pending:
                raise RecoveryError(
                    f"{reason}; install.json not writable ({exc}), so the confirmed data restore "
                    "is still pending - no server starts; please free disk space and start AIDO "
                    "again"
                ) from exc
            print(f"AIDO launcher: install.json not writable ({exc}); the switch is retried later")
        self.state(
            phase="done",
            result="failed",
            reason=reason,
            message=f"{reason}; nothing switched, starting {current} again",
        )

    def healthy(
        self, process: subprocess.Popen[bytes], host: str, port: int, version: str
    ) -> tuple[bool, str]:
        deadline = time.monotonic() + HEALTH_TIMEOUT
        url = f"http://{health_host(host)}:{port}/api/health"
        last = "no answer"
        while time.monotonic() < deadline:
            if process.poll() is not None:
                return False, f"process ended with exit code {process.returncode}"
            try:
                with urllib.request.urlopen(url, timeout=3) as response:  # noqa: S310 - loopback
                    data = json.loads(response.read().decode("utf-8"))
                if data.get("version") == version.lstrip("v"):
                    return True, "healthy"
                last = f"answered with version {data.get('version')!r}"
            except (urllib.error.URLError, OSError, ValueError) as exc:
                last = str(exc)
            time.sleep(1.0)
        return False, f"no healthy answer within {HEALTH_TIMEOUT:.0f} s ({last})"

    @staticmethod
    def stop(process: subprocess.Popen[bytes]) -> None:
        if process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(STOP_TIMEOUT)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(STOP_TIMEOUT)

    # --- data snapshot ------------------------------------------------------------------

    @staticmethod
    def snapshot(data_dir: Path, config_file: Path | None, target: Path) -> dict[str, Any]:
        with DataGate(data_dir).lock(exclusive=True):
            return Launcher._snapshot(data_dir, config_file, target)

    @staticmethod
    def _snapshot(data_dir: Path, config_file: Path | None, target: Path) -> dict[str, Any]:
        """Database (SQLite backup API) and config file; returns the backup record."""
        target.mkdir(parents=True, exist_ok=True)
        source = data_dir / DB_FILE_NAME
        schema = None
        if source.is_file():
            # closing(): sqlite3's own context manager only commits; an open handle would keep
            # the file locked on Windows and make a later restore fail.
            with (
                closing(sqlite3.connect(source)) as src,
                closing(sqlite3.connect(target / DB_FILE_NAME)) as dst,
            ):
                src.backup(dst)
                schema = int(src.execute("PRAGMA user_version").fetchone()[0])
        config_existed = config_file is not None and config_file.is_file()
        if config_existed and config_file is not None:
            shutil.copy2(config_file, target / "config.yaml")
        if os.name == "posix":
            for item in target.iterdir():
                item.chmod(0o600)
        return {
            "path": str(target),
            "schema": schema,
            "database": source.is_file(),
            "config_file": str(config_file) if config_file else None,
            "config_existed": config_existed,
        }

    @staticmethod
    def restore(backup: dict[str, Any], data_dir: Path) -> None:
        gate = DataGate(data_dir)
        with gate.lock(exclusive=True):
            if not gate.read()["blocked"]:
                raise CoordinationError("Wiederherstellung braucht eine dauerhafte Updatesperre.")
            Launcher._restore(backup, data_dir)

    @staticmethod
    def _restore(backup: dict[str, Any], data_dir: Path) -> None:
        """Put database and config file back exactly as they were at the snapshot."""
        folder = Path(backup["path"])
        saved = folder / DB_FILE_NAME
        if backup.get("database") and saved.is_file():
            for suffix in ("-wal", "-shm", "-journal"):
                (data_dir / (DB_FILE_NAME + suffix)).unlink(missing_ok=True)
            tmp = data_dir / (DB_FILE_NAME + ".restore")
            shutil.copy2(saved, tmp)
            if os.name == "posix":
                tmp.chmod(0o600)
            os.replace(tmp, data_dir / DB_FILE_NAME)
        elif backup.get("database"):
            raise OSError("Die gesicherte Datenbank fehlt; keine Wiederherstellung möglich.")
        else:
            # A failed first startup may have created a DB where the snapshot had none.
            for suffix in ("", "-wal", "-shm", "-journal"):
                (data_dir / (DB_FILE_NAME + suffix)).unlink(missing_ok=True)
        if backup.get("config_file"):
            config = Path(backup["config_file"])
            if backup.get("config_existed"):
                shutil.copy2(folder / "config.yaml", config)
            else:
                config.unlink(missing_ok=True)

    # --- switching ----------------------------------------------------------------------
    #
    # install.json holds the switch as a transaction until the new version answered:
    #   "switching": {"from", "to", "backup", "data_dir", "host", "port", "kind"}
    # "current" changes only after the health check. A launcher that dies in between finds
    # "switching" at its next start and rolls back (data from the backup, old version).

    def switch(self) -> subprocess.Popen[bytes] | None:
        """Apply ``pending``; returns the running process of the version that ended up current."""
        install = self.install_strict()
        pending = install.get("pending") or {}
        target = pending.get("to")
        current = install.get("current")
        if not target or (target == current and not pending.get("restore_backup")):
            install.pop("pending", None)
            write_json(self.install_file, install)
            return None
        manifest = read_json(self.root / "versions" / target / "aido-version.json")
        if manifest.get("coordination_protocol") != COORDINATION_PROTOCOL:
            self._nothing_switched(
                install, current, "Zielversion unterstützt die sichere Update-Koordination nicht"
            )
            return None
        data_dir = Path(pending["data_dir"])
        self._close_data(data_dir, advance=True)
        install = self.install_strict()
        config_file = Path(pending["config_file"]) if pending.get("config_file") else None
        kind = pending.get("kind", "update")
        self.state(
            phase="switching",
            kind=kind,
            from_version=current,
            to_version=target,
            message=f"{kind}: {current} -> {target}",
        )
        restore_from = pending.get("restore_backup") or None
        if restore_from:
            # A restored config file brings back its own address, read by the target version
            # itself (same YAML semantics and AIDO_HOST/AIDO_PORT overrides as its server).
            address = self.restored_address(target, restore_from)
            if address is None:
                self._nothing_switched(
                    install,
                    current,
                    f"Adresse von {target} mit der gesicherten Konfiguration nicht ermittelbar",
                )
                return None
        else:
            # AIDO_HOST/AIDO_PORT of the launcher environment win over the running server's
            # address (same order as aido.config), so they also win for the health check.
            address = {
                "host": self.env.get("AIDO_HOST") or pending.get("host") or "127.0.0.1",
                "port": int(self.env.get("AIDO_PORT") or pending.get("port") or 8000),
            }
        try:
            folder = (
                data_dir
                / "update-backups"
                / (time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(4))
            )
            backup = self.snapshot(data_dir, config_file, folder)
        except (OSError, sqlite3.Error) as exc:
            self._nothing_switched(install, current, f"Datensicherung fehlgeschlagen: {exc}")
            return None
        backup.update(
            {
                "from_version": current,
                "to_version": target,
                "kind": kind,
                "host": pending.get("host") or "127.0.0.1",
                "port": int(pending.get("port") or 8000),
            }
        )
        install.setdefault("backups", []).append(backup)
        install["backups"] = install["backups"][-20:]
        install["switching"] = {
            "from": current,
            "to": target,
            "kind": kind,
            "backup": backup,
            "data_dir": str(data_dir),
            "host": address["host"],
            "port": int(address["port"]),
        }
        install["launch"] = token = secrets.token_hex(16)
        install.pop("pending", None)
        try:
            write_json(self.install_file, install)
        except OSError as exc:
            # Without a recorded transaction no switch may start: the old version runs again -
            # unless a confirmed data restore stays pending in the unchanged install.json (it
            # would erase the work taken in meanwhile at the next start).
            if restore_from:
                raise RecoveryError(
                    f"switch not recorded ({exc}); the confirmed data restore is still pending - "
                    "no server starts; please free disk space and start AIDO again"
                ) from exc
            print(f"AIDO launcher: switch not recorded ({exc}); starting {current} again")
            return None
        self.state(backup=backup["path"], message=f"data snapshot in {backup['path']}")
        try:
            if pending.get("restore_backup"):
                # Rollback to a version that cannot read the newer schema: the user confirmed
                # that the data return to the snapshot taken before that update.
                self.restore(pending["restore_backup"], data_dir)
                self.state(message=f"data restored from {pending['restore_backup']['path']}")
            process = self.start(target, token=token)
        except (OSError, KeyError) as exc:
            return self._rollback(f"start failed: {exc}")
        ok, detail = self.healthy(
            process, install["switching"]["host"], install["switching"]["port"], target
        )
        if not ok:
            self.stop(process)
            return self._rollback(detail)
        try:
            install = self.install_strict()
            install.update({"current": target, "previous": current})
            install.pop("switching", None)
            install.pop("failed", None)
            for attempt in range(3):
                try:
                    write_json(self.install_file, install)
                    break
                except OSError:
                    if attempt == 2:
                        raise
                    time.sleep(0.5)
        except (OSError, RecoveryError) as exc:
            # Unconfirmed, the switch stays recorded and the next start rolls it back: the new
            # server must not take work that this rollback would erase. Stop it (our own child).
            self.stop(process)
            raise RecoveryError(
                f"{target} answered, but the switch could not be confirmed in install.json "
                f"({exc}); it was stopped again - the next start returns to {current} and the "
                "data before the switch"
            ) from exc
        self.state(phase="done", result="succeeded", message=f"{target} is running ({detail})")
        self._open_data()
        return process

    def _rollback(self, reason: str) -> subprocess.Popen[bytes] | None:
        install = self.install_strict()
        switching = install.get("switching") or {}
        previous, failed = switching.get("from"), switching.get("to")
        self.state(message=f"{failed} failed: {reason}; restoring {previous}")
        if switching.get("data_dir"):
            self._close_data(Path(switching["data_dir"]), advance=True)
            install = self.install_strict()
        if switching.get("backup"):
            self.restore(switching["backup"], Path(switching["data_dir"]))
        # "current"/"previous" were never changed: the rollback target stays what it was.
        install.pop("switching", None)
        install["failed"] = failed
        install["launch"] = token = secrets.token_hex(16)
        try:
            write_json(self.install_file, install)
        except OSError as exc:
            # Not recorded: a server started now could take new work that the next start would
            # erase by repeating this restore. Stop here; the data are already restored, so the
            # next start repeats the restore harmlessly and then runs the old version.
            raise RecoveryError(
                f"install.json not writable ({exc}); data restored, please free disk space and "
                "start AIDO again"
            ) from exc
        if not previous:
            self.state(phase="done", result="failed", message="no previous version to return to")
            return None
        self._open_data()
        process = self.start(previous, token=token)
        self.state(
            phase="done",
            result="rolled_back",
            reason=reason,
            message=f"back on {previous}; data restored from "
            f"{(switching.get('backup') or {}).get('path')}",
        )
        return process

    def no_server_left(self, switching: dict[str, Any]) -> bool:
        """True once no server of this installation runs (lock free and port silent)."""
        # A surviving server may still be importing: wait a grace period before trusting
        # "lock free and port silent".
        time.sleep(min(RECOVERY_GRACE, RECOVERY_WAIT))
        deadline = time.monotonic() + RECOVERY_WAIT
        while True:
            alive = not server_lock_free(self.root) or port_answers(
                switching.get("host", "127.0.0.1"), switching.get("port", 8000)
            )
            if not alive:
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(1.0)

    def _record_code(self) -> None:
        install = self.install()
        digest = hashlib.sha256(self.code).hexdigest() if self.code else None
        if install and (
            install.get("launcher_sha") != digest
            or install.get("launcher_protocol") != COORDINATION_PROTOCOL
        ):
            install["launcher_sha"] = digest
            install["launcher_protocol"] = COORDINATION_PROTOCOL
            with suppress(OSError):
                write_json(self.install_file, install)

    def renewed(self) -> bool:
        return bool(self.code) and _read(self.root / "launcher.py") not in (b"", self.code)

    def run(self) -> int:
        # Only one launcher per installation: a second one (e.g. a double click) could write an
        # outdated install.json over a switch or give a withdrawn start back its token.
        try:
            self._launcher_lock = hold_launcher_lock(self.root, LAUNCHER_LOCK_WAIT)
        except OSError as exc:
            print(f"AIDO launcher: cannot take {LAUNCHER_LOCK_FILE} ({exc})")
            return 4
        if self._launcher_lock is None:
            print("AIDO is already running (another AIDO launcher of this installation).")
            return 4
        try:
            return self._run()
        except (RecoveryError, CoordinationError, OSError) as exc:
            print(f"AIDO launcher: {exc}")
            return 3
        finally:
            self._release_launcher_lock()

    def _release_launcher_lock(self) -> None:
        handle, self._launcher_lock = self._launcher_lock, None
        if handle is not None:
            handle.close()

    def _run(self) -> int:
        try:
            server_guard = hold_server_lock(self.root)
        except OSError:
            print("AIDO: an earlier server still runs - close it before restarting the launcher.")
            return 2
        with closing(server_guard):
            self._record_code()
        install = self.install_strict()
        process: subprocess.Popen[bytes] | None = None
        if install.get("switching"):
            # The launcher ended during a switch. If the new server still runs (its process can
            # outlive the launcher on Windows), restoring the data under it would be unsafe and
            # killing by a stored pid could hit an unrelated process: ask the user instead.
            switching = install["switching"]
            # Withdraw every recorded start before looking for survivors: a server of the
            # interrupted switch that takes the lock only later finds its start withdrawn and
            # ends before port or database (versions with this check; older ones rely on the
            # grace period below).
            install.pop("launch", None)
            try:
                write_json(self.install_file, install)
            except OSError as exc:
                raise RecoveryError(
                    f"install.json not writable ({exc}); nothing restored or started, please "
                    "free disk space and start AIDO again"
                ) from exc
            if not self.no_server_left(switching):
                self.state(
                    phase="done",
                    result="failed",
                    reason="interrupted switch: a server still answers on its port",
                    message="An AIDO server from the interrupted switch still runs. Close all "
                    "AIDO windows (or end python.exe of AIDO) and start AIDO again; it then "
                    "returns to the previous version and its data.",
                )
                print("AIDO: an earlier AIDO server still runs - please close it and start again.")
                return 2
            process = self._rollback("the launcher was interrupted during the switch")
        elif install.get("pending"):
            process = self.switch()
        if process is None:
            self._open_data(require_no_server=True)
            current = self.install_strict().get("current")
            if not current:
                print("AIDO is not installed here (install.json has no current version).")
                return 1
            process = self.launch(current)
        while True:
            try:
                code = process.wait()
            except KeyboardInterrupt:
                self.stop(process)
                return 0
            if code != RESTART_EXIT_CODE:
                return code
            if self.renewed():
                # An update installed a newer launcher: it performs this switch (nested, so the
                # console window and its exit code stay the same) and takes over the lock.
                self._release_launcher_lock()
                return subprocess.call(  # noqa: S603 - our own launcher file
                    [sys.executable, str(self.root / "launcher.py"), *self.args], env=self.env
                )
            process = self.switch()
            if process is None:
                self._open_data(require_no_server=True)
                process = self.launch(self.install_strict()["current"])

    def _close_data(self, data_dir: Path, *, advance: bool) -> None:
        gate = DataGate(data_dir)
        with gate.lock(exclusive=True), ExitStack() as stack:
            if advance:
                # A restarted launcher must not race an old server's still-running updater
                # thread (which also writes install.json). A free data lease alone is not proof
                # that that server has finished preparing the switch.
                try:
                    stack.enter_context(closing(hold_server_lock(self.root)))
                except OSError as exc:
                    raise CoordinationError(
                        "Ein AIDO-Server läuft noch; kein Datenwechsel."
                    ) from exc
            install = self.install_strict()
            if advance:
                install.pop("launch", None)  # fence delayed old starts before releasing server.lock
            install["coordination_dir"] = str(gate.data_dir)
            write_json(self.install_file, install)
            gate.close(self.root, advance=advance)

    def _open_data(self, *, require_no_server: bool = False) -> None:
        install = self.install_strict()
        if directory := install.get("coordination_dir"):
            gate = DataGate(Path(directory))
            with gate.lock(exclusive=True, wait=2), ExitStack() as stack:
                if require_no_server and gate.read()["blocked"]:
                    # No pending intent may mean a crashed preparation, or a LIVE server that
                    # has not written pending yet. Only the former can safely be abandoned.
                    try:
                        stack.enter_context(closing(hold_server_lock(self.root)))
                    except OSError as exc:
                        raise CoordinationError(
                            "Vorbereitung noch in einem AIDO-Server aktiv; Sperre bleibt bestehen."
                        ) from exc
                    install = self.install_strict()
                    install.pop("launch", None)
                    write_json(self.install_file, install)
                gate.reopen(self.root)


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parent
    return Launcher(root, list(sys.argv[1:] if argv is None else argv)).run()


if __name__ == "__main__":
    sys.exit(main())
