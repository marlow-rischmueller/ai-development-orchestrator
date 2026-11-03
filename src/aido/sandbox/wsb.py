"""Windows Sandbox as a disposable test backend (pilot, 30.10.2026).

One run = one fresh Windows Sandbox VM. The host stages a *copy* of the test project and a
small guest runner into a per-run input folder, maps it read-only together with a
read-only offline Python/pytest folder, and maps one empty per-run output folder writable.
The guest copies the project to its own disk, runs pytest with a timeout, writes a bounded
``result.json`` and shuts down. The host waits with its own deadline, watches the output
folder (every call on it bounded in time on a separate thread - WSB13-2; a blocked OS call
is abandoned, not cancelled), always stops the VM it started and reads ``result.json`` - as
untrusted data, and only after the VM is verified to be stopped, the host-side ``wsb exec``
client is confirmed as ended (WSB13-3) and a strict final audit passed (WSB13-1).

Hard rules enforced here (see docs/WINDOWS_SANDBOX_PILOT.md):

- networking, vGPU, clipboard, audio/video input and printer redirection disabled,
  protected client enabled, memory fixed (default 4 GB);
- only folders strictly inside the dedicated pilot root are mapped; the root must be a
  local path outside the repository, AIDO's config/data directories, private profile
  folders and network drives; no reparse point on the path to, or inside, a mapped folder
  (checked from the drive root downward, before anything is resolved, when staging and
  again right before the launch - WSB10-1);
- nothing the guest can write is followed: the output folder is listed through a handle
  held since before the start, the completion marker comes from that same listing, and
  each listed entry is opened only relative to that handle, as itself, for metadata while
  the guest may run; content (``result.json``) is read only after the verified stop
  (WSB10-2, WSB11-3);
- only ``wsb.exe`` is used: it starts a sandbox with an id and stops exactly that id. Without
  it, or while any sandbox runs, nothing is started; a sandbox we did not start is never
  stopped (review WSB1);
- the original project/benchmark data is never mapped, only a copy.

Trust boundary: other processes of the same Windows user are trusted (they could change
anything this user can). The guest and everything it writes are untrusted.

Not wired into AIDO's runtime test selection yet; ``aido.sandbox.wsb_pilot`` drives it.
"""

from __future__ import annotations

import contextlib
import functools
import json
import os
import queue
import re
import shutil
import stat
import struct
import subprocess
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from typing import Any, Protocol
from xml.sax.saxutils import escape

GUEST_IN = r"C:\aido\in"
GUEST_TOOLS = r"C:\aido\tools"
GUEST_OUT = r"C:\aido\out"
GUEST_RUNNER = "wsb_guest.py"
# Started by ``wsb exec ... -r System`` after the confirmed start. A ``LogonCommand`` never
# runs under ``wsb start`` without ``wsb connect`` (live check 31.10.2026, app 0.8.107.0).
GUEST_COMMAND = f"{GUEST_TOOLS}\\python\\python.exe -I -X utf8 {GUEST_IN}\\{GUEST_RUNNER}"
RESULT_FILE = "result.json"
DONE_FILE = "done"
RUN_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
GUID = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")
GUID_LINE = re.compile(
    r"\s*(?:\{([0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12})\}|([0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}))\s*"
)
STATUSES = frozenset({"passed", "failed", "timeout", "error"})
PYTEST_ARGS = re.compile(r"^[A-Za-z0-9_.:=/\\-]{1,200}$")
# Processes that indicate a running sandbox (hand-opened windows and sessions). Not listed:
# ``WindowsSandboxServer.exe`` - the broker of the Store app (0.8.107.0) is started by every
# ``wsb`` call and stays resident without any sandbox (live check 31.10.2026), so it would
# report "busy" forever. Running sandboxes of that app are seen through ``wsb list``.
SANDBOX_PROCESSES = (
    "WindowsSandbox.exe",
    "WindowsSandboxClient.exe",
    "WindowsSandboxRemoteSession.exe",
)
DRIVE_FIXED = 3
DRIVE_REMOTE = 4


APPROVED_MEMORY_MB = 4096


class WsbError(RuntimeError):
    """Configuration or staging refused; nothing was started."""


@dataclass(frozen=True)
class WsbSettings:
    memory_mb: int = 4096
    start_timeout: float = 240.0  # until the guest has written its result, beyond the test
    test_timeout: float = 300.0  # pytest inside the guest
    stop_timeout: float = 90.0
    poll_interval: float = 2.0
    # WSB18-3: a *detection threshold* checked at every poll and in the final audit - NOT a
    # quota. The guest-writable host folder can grow beyond it between two looks (or while an
    # inspection is stalled); the worst case is bounded only by the free space of the host
    # volume. ``host_free_floor_bytes`` stops the run when the volume falls below it - also a
    # polled, soft guard. The size bound comes from the dedicated output volume (variant A,
    # ``check_output_volume``), which answer execution requires.
    output_limit_bytes: int = 16 * 1024 * 1024
    host_free_floor_bytes: int = 10 * 1024**3
    output_file_limit: int = 20  # top-level regular files only; no folders allowed
    result_limit_bytes: int = 256 * 1024
    stage_limit_bytes: int = 64 * 1024 * 1024
    stage_file_limit: int = 5000  # files and folders together
    # Real seconds one call on the guest-writable output may take before the supervisor
    # gives up on it, stops the sandbox and reports ``io_stalled`` (WSB13-2).
    inspect_timeout: float = 30.0

    def __post_init__(self) -> None:
        # The user approved 4 GB; any other size needs a separate, explicit approval (WSB7-2).
        if type(self.memory_mb) is not int or self.memory_mb != APPROVED_MEMORY_MB:
            raise WsbError(f"memory_mb must be {APPROVED_MEMORY_MB} (approved size)")


# --- paths ---------------------------------------------------------------------------------


def _inside(child: Path, parent: Path) -> bool:
    return child == parent or parent in child.parents


# --- file system access without following anything (WSB10) ---------------------------------
# ``os.stat``, ``Path.exists``, ``os.open`` and ``realpath`` follow links and junctions - to a
# share, too, where Windows answers with the user's credentials. So every reparse check reads
# the entry *from its parent's directory listing* (``FindFirstFileExW`` with the exact name):
# the entry itself is never opened. Paths are checked from the drive root downward, so a
# component is only looked up after all of its ancestors passed (review WSB10-1). Files the
# guest controls are listed through a handle of the output folder held since before the
# start; its entries are opened only relative to that handle (``NtCreateFile`` with
# ``RootDirectory``), as themselves (``FILE_OPEN_REPARSE_POINT``) - review WSB10-2/WSB11-3.

REPARSE_SYMLINK = 0xA000000C
REPARSE_MOUNT_POINT = 0xA0000003  # junctions and volume mount points
_REPARSE = stat.FILE_ATTRIBUTE_REPARSE_POINT
_DIRECTORY = stat.FILE_ATTRIBUTE_DIRECTORY
_DEVICE = 0x40  # FILE_ATTRIBUTE_DEVICE
_FIND_SPECIALS = frozenset('*?<>"')  # wildcards for FindFirstFileExW, never in a valid name
_NOT_FOUND = (2, 3, 267)  # ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND, ERROR_DIRECTORY
_MAX_LINKS = 32
_VOLUME_PREFIX = re.compile(
    r"\\\\\?\\Volume\{[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\}\\", re.IGNORECASE
)
GENERIC_READ = 0x80000000
FILE_READ_ATTRIBUTES = 0x80
FILE_LIST_DIRECTORY = 0x1
SYNCHRONIZE = 0x00100000
FILE_SHARE_ALL = 0x7  # read, write, delete: never blocks the guest
OPEN_EXISTING = 3
FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
_INFO_STANDARD, _INFO_STREAMS, _INFO_ATTRIBUTE_TAG, _INFO_ID = 1, 7, 9, 18
_INFO_DIR_FULL, _INFO_DIR_FULL_RESTART = 14, 15
_ERROR_NO_MORE_FILES = 18
_ERROR_HANDLE_EOF = 38


@functools.cache
def _k32() -> Any:
    """kernel32 with own prototypes (64-bit handles), separate from ``ctypes.windll``."""
    import ctypes
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.FindFirstFileExW.argtypes = [
        wintypes.LPCWSTR,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    k.FindFirstFileExW.restype = wintypes.HANDLE
    k.FindClose.argtypes = [wintypes.HANDLE]
    k.FindClose.restype = wintypes.BOOL
    k.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    k.CreateFileW.restype = wintypes.HANDLE
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.CloseHandle.restype = wintypes.BOOL
    k.GetFileInformationByHandleEx.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    k.GetFileInformationByHandleEx.restype = wintypes.BOOL
    k.ReadFile.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    ]
    k.ReadFile.restype = wintypes.BOOL
    return k


def _invalid(handle: int | None) -> bool:
    return handle is None or handle == 2**64 - 1 or handle == 2**32 - 1 or handle == -1


@dataclass(frozen=True)
class EntryFacts:
    """A directory entry as its parent lists it; the entry itself was not opened."""

    attributes: int
    reparse_tag: int  # 0 unless the entry is a reparse point

    @property
    def reparse(self) -> bool:
        return bool(self.attributes & _REPARSE)

    @property
    def directory(self) -> bool:
        return bool(self.attributes & _DIRECTORY)


def entry_facts(path: str | Path) -> EntryFacts | None:
    """Attributes of ``path`` from its parent's listing, None if it does not exist.

    The parent folder is listed; ``path`` itself is never opened, so no link, junction or
    other reparse point is followed. Any unclear answer raises ``WsbError`` (fail closed)."""
    text = str(path)
    name = PureWindowsPath(text).name if os.name == "nt" else Path(text).name
    if not name or set(name) & _FIND_SPECIALS:
        raise WsbError(f"path component cannot be checked without opening it: {text}")
    if os.name != "nt":
        try:
            info = os.lstat(text)  # POSIX lstat never follows
        except (FileNotFoundError, NotADirectoryError):
            return None
        except OSError as exc:
            raise WsbError(f"entry {text} cannot be inspected ({type(exc).__name__})") from exc
        link = stat.S_ISLNK(info.st_mode)
        attributes = (_REPARSE if link else 0) | (_DIRECTORY if stat.S_ISDIR(info.st_mode) else 0)
        return EntryFacts(attributes, REPARSE_SYMLINK if link else 0)
    import ctypes
    from ctypes import wintypes

    data = wintypes.WIN32_FIND_DATAW()
    k = _k32()
    handle = k.FindFirstFileExW(text, 0, ctypes.byref(data), 0, None, 0)  # exact name match
    if _invalid(handle):
        error = ctypes.get_last_error()
        if error in _NOT_FOUND:
            return None
        raise WsbError(f"entry {text} cannot be inspected (Windows error {error})")
    k.FindClose(handle)
    wanted = name.upper()
    if wanted not in (data.cFileName.upper(), data.cAlternateFileName.upper()):
        raise WsbError(f"entry {text} was not answered exactly")
    attributes = int(data.dwFileAttributes)
    return EntryFacts(attributes, int(data.dwReserved0) if attributes & _REPARSE else 0)


def _split_local(full: str) -> tuple[str, list[str]]:
    """``(anchor, names)`` of an absolute drive-letter or volume-GUID path; ``.``/``..`` are
    applied lexically, as Windows does before any access."""
    volume = _VOLUME_PREFIX.match(full)
    if volume:
        anchor, rest = full[: volume.end()], full[volume.end() :]
    else:
        pure = PureWindowsPath(full)
        if not _LETTER_DRIVE.fullmatch(pure.drive) or not pure.root:
            raise WsbError(f"not an absolute local path: {full}")
        anchor, rest = pure.drive.upper() + "\\", full[len(pure.drive) + 1 :]
    names: list[str] = []
    for name in re.split(r"[\\/]+", rest):
        if name in ("", "."):
            continue
        if name == "..":
            if names:
                names.pop()
            continue
        names.append(name)
    return anchor, names


def _components(anchor: str, names: list[str]) -> list[str]:
    return [anchor + "\\".join(names[: i + 1]) for i in range(len(names))]


def _link_target(link: str, what: str) -> str:
    """Absolute, normalised target of a symlink or junction, read without following it.
    Network, device and unclear targets raise ``WsbError`` - they are never resolved."""
    try:
        target = os.readlink(link)  # FSCTL_GET_REPARSE_POINT on the link itself
    except (OSError, ValueError) as exc:
        raise WsbError(f"{what}: link {link} cannot be read ({type(exc).__name__})") from exc
    if target.startswith(("\\\\?\\", "\\??\\")):
        body = target[4:]
        if _LETTER_DRIVE.fullmatch(body[:2]) and (len(body) == 2 or body[2] in "\\/"):
            target = body
        elif _VOLUME_PREFIX.match("\\\\?\\" + body + ("\\" if body.endswith("}") else "")):
            return "\\\\?\\" + body + ("\\" if body.endswith("}") else "")
        else:
            raise WsbError(f"{what}: link {link} points to a network or device location")
    if _is_unc(target) or target.startswith(_DEVICE_PREFIXES):
        raise WsbError(f"{what}: link {link} points to a network (UNC) or device location")
    drive = PureWindowsPath(target).drive
    if drive and not PureWindowsPath(target).root:
        raise WsbError(f"{what}: link {link} has a drive-relative target")
    if drive:
        return target
    if target.startswith(("\\", "/")):
        # Root-relative ("\\x") and native NT names ("\\Device\\Mup\\...") read alike
        # from readlink(); the latter would name a redirector. Never guessed (WSB11-1).
        raise WsbError(f"{what}: link {link} has a root-relative or NT namespace target")
    anchor, names = _split_local(link)
    return anchor + "\\".join([*names[:-1], target])


def _vet_resolution(full: str, what: str) -> None:
    """Make ``realpath(full)`` safe before it runs (WSB10-1): from the root downward every
    existing component is read from its parent's listing; a symlink or junction is accepted
    only when its target - read without following - is a local drive or volume path that
    passes the same check (bounded). Network, device, unknown reparse points and non-local
    drives raise ``WsbError`` without being touched."""
    links = 0
    current = full
    while True:
        anchor, names = _split_local(current)
        if not anchor.startswith("\\\\?\\"):
            check_local_drive(anchor[:2], what)
        redirected = None
        for index, component in enumerate(_components(anchor, names)):
            facts = entry_facts(component)
            if facts is None:
                return  # nothing below a missing component exists - nothing else is followed
            if not facts.reparse:
                continue
            if facts.reparse_tag not in (REPARSE_SYMLINK, REPARSE_MOUNT_POINT):
                raise WsbError(
                    f"{what}: {component} is a reparse point of another kind "
                    f"(tag {facts.reparse_tag:#x}); not followed"
                )
            links += 1
            if links > _MAX_LINKS:
                raise WsbError(f"{what}: too many links on the way")
            target = _link_target(component, what)
            rest = names[index + 1 :]
            redirected = target.rstrip("\\") + ("\\" + "\\".join(rest) if rest else "")
            if redirected.endswith("}"):
                redirected += "\\"
            break
        if redirected is None:
            return
        current = redirected


# --- filesystem identity (WSB8-2) ----------------------------------------------------------
# Spelling is not identity on Windows: case, 8.3 short names (``DOCUME~1``), ``..``,
# separators and links can name the same folder. Protected-folder and layout checks compare
# canonical long paths *and* the file ids of every existing ancestor; anything that cannot be
# resolved is refused.

_DEVICE_PREFIXES = ("\\\\?\\", "\\\\.\\", "//?/", "//./", "\\??\\")


def canonical(path: str | Path) -> Path:
    """Absolute long-name path with existing links and 8.3 aliases resolved.

    Network (UNC) and device spellings are refused untouched; on Windows every link on the
    way is vetted before ``realpath`` follows it (WSB10-1), so resolving never reaches a
    share, a non-local drive or an unknown reparse point."""
    raw = str(path)
    if raw.startswith(_DEVICE_PREFIXES):
        raise WsbError(f"device or extended-length paths are refused: {raw}")
    if _is_unc(raw):
        raise WsbError(f"network (UNC) paths are never resolved: {raw}")
    try:
        full = os.path.abspath(raw)
    except (OSError, ValueError) as exc:
        raise WsbError(f"path identity cannot be resolved: {raw} ({type(exc).__name__})") from exc
    if full.startswith(_DEVICE_PREFIXES) or _is_unc(full):
        raise WsbError(f"path is a network (UNC) or device path after abspath: {raw}")
    if os.name == "nt":
        _vet_resolution(full, raw)
    try:
        real = os.path.realpath(full)
    except (OSError, ValueError) as exc:
        raise WsbError(f"path identity cannot be resolved: {raw} ({type(exc).__name__})") from exc
    if real.startswith(_DEVICE_PREFIXES):
        raise WsbError(f"path resolves to a device or extended-length form: {raw}")
    if _is_unc(real):
        raise WsbError(f"path resolves to a network (UNC) path: {raw}")
    return Path(real)


def _file_id(path: Path) -> tuple[int, int] | None:
    """(volume, file id) of an existing path, None if it does not exist; unclear = refused."""
    try:
        info = os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as exc:
        raise WsbError(f"identity of {path} cannot be determined ({type(exc).__name__})") from exc
    if not info.st_ino:
        raise WsbError(f"identity of {path} is not reported by the file system")
    return (info.st_dev, info.st_ino)


def _ancestor_ids(path: Path) -> set[tuple[int, int]]:
    ids: set[tuple[int, int]] = set()
    probe = canonical(path)
    while True:
        found = _file_id(probe)
        if found is not None:
            ids.add(found)
        if probe.parent == probe:
            return ids
        probe = probe.parent


def same_location(a: str | Path, b: str | Path) -> bool:
    """Same folder by canonical spelling or, where both exist, by file id."""
    ca, cb = canonical(a), canonical(b)
    if os.path.normcase(ca) == os.path.normcase(cb):
        return True
    ida, idb = _file_id(ca), _file_id(cb)
    return ida is not None and ida == idb


def is_within(child: str | Path, parent: str | Path) -> bool:
    """``child`` is ``parent`` or lies below it - by canonical spelling or by file identity
    of an existing ancestor (catches 8.3 aliases and case variants of protected folders)."""
    cc, cp = canonical(child), canonical(parent)
    if _inside(Path(os.path.normcase(cc)), Path(os.path.normcase(cp))):
        return True
    parent_id = _file_id(cp)
    return parent_id is not None and parent_id in _ancestor_ids(cc)


def overlaps(a: str | Path, b: str | Path) -> bool:
    return is_within(a, b) or is_within(b, a)


def drive_type(path: str | Path) -> int | None:
    """``GetDriveTypeW`` of the path's drive (None off Windows or for UNC paths)."""
    drive = PureWindowsPath(str(path)).drive
    if os.name != "nt" or not drive or drive.startswith("\\\\"):
        return None
    import ctypes

    return int(ctypes.windll.kernel32.GetDriveTypeW(drive + "\\"))


def is_remote(path: str | Path) -> bool:
    """UNC paths and mapped network drives: never touched by host-side probes."""
    text = str(path)
    return text.startswith(("\\\\", "//")) or drive_type(text) == DRIVE_REMOTE


# --- local fixed drives only (WSB9-1) ------------------------------------------------------
# ``os.path.realpath`` turns a mapped network drive (``X:\`` -> SMB share) into a UNC path,
# and ``GetDriveTypeW`` has no answer for UNC paths. So the drive is judged by its *spelled*
# letter before anything below it is touched, and the resolved path must stay on that same
# letter. A letter counts as local only when it is a fixed drive whose DOS device is exactly
# one plain volume (``\Device\HarddiskVolumeN``) with a volume GUID: SUBST aliases
# (``\??\C:\...``), network redirectors, removable/RAM/optical drives and anything that cannot
# be queried are refused (fail closed).

DRIVE_NAMES = {
    0: "of unknown type",
    1: "not a drive",
    2: "removable",
    3: "fixed",
    4: "a network drive",
    5: "an optical drive",
    6: "a RAM disk",
}
_LETTER_DRIVE = re.compile(r"[A-Za-z]:")
_VOLUME_DEVICE = re.compile(r"\\Device\\HarddiskVolume[0-9]{1,4}")
_VOLUME_GUID = re.compile(
    r"\\\\\?\\Volume\{[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\}\\"
)


@dataclass(frozen=True)
class DriveFacts:
    """What Windows reports about one drive letter; empty/None = not answered."""

    kind: int | None  # GetDriveTypeW
    targets: tuple[str, ...]  # QueryDosDeviceW
    volume: str | None  # GetVolumeNameForVolumeMountPointW


def drive_facts(drive: str) -> DriveFacts:
    """Query the drive letter itself (``X:``); nothing below it is opened. Device and volume
    are asked only for fixed drives."""
    if os.name != "nt" or not _LETTER_DRIVE.fullmatch(drive):
        return DriveFacts(None, (), None)
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # own prototypes, not windll's
    kernel32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetDriveTypeW.restype = wintypes.UINT
    kernel32.QueryDosDeviceW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    kernel32.QueryDosDeviceW.restype = wintypes.DWORD
    kernel32.GetVolumeNameForVolumeMountPointW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    kernel32.GetVolumeNameForVolumeMountPointW.restype = wintypes.BOOL
    kind = int(kernel32.GetDriveTypeW(drive + "\\"))
    if kind != DRIVE_FIXED:  # refused anyway; a network/removable drive is not queried further
        return DriveFacts(kind, (), None)
    buffer = ctypes.create_unicode_buffer(4096)
    length = int(kernel32.QueryDosDeviceW(drive, buffer, len(buffer)))
    targets = tuple(t for t in buffer[:length].split("\0") if t) if length else ()
    volume_buffer = ctypes.create_unicode_buffer(64)
    ok = kernel32.GetVolumeNameForVolumeMountPointW(drive + "\\", volume_buffer, len(volume_buffer))
    return DriveFacts(kind, targets, volume_buffer.value if ok else None)


def _is_unc(text: str) -> bool:
    return len(text) >= 2 and text[0] in "\\/" and text[1] in "\\/"


def check_local_drive(drive: str, what: str) -> None:
    """``drive`` (``X:``) is provably a plain local fixed volume, else ``WsbError``."""
    if not _LETTER_DRIVE.fullmatch(drive):
        raise WsbError(f"{what} is not on a drive letter")
    facts = drive_facts(drive.upper())
    if facts.kind != DRIVE_FIXED:
        name = DRIVE_NAMES.get(facts.kind, "unknown") if facts.kind is not None else "unknown"
        raise WsbError(f"{what} must be on a local fixed drive; {drive} is {name}")
    if len(facts.targets) != 1 or not _VOLUME_DEVICE.fullmatch(facts.targets[0]):
        raise WsbError(
            f"{what}: {drive} is not a plain local volume (SUBST alias, redirection or an "
            "unknown mapping)"
        )
    if facts.volume is None or not _VOLUME_GUID.fullmatch(facts.volume):
        raise WsbError(f"{what}: {drive} has no local volume identity")


def _spelled_local(path: str | Path, what: str, *, drive: bool = True) -> str:
    """``abspath`` of a path spelled on a drive letter; UNC and device spellings are refused
    as typed and after ``abspath``, the drive letter is judged before anything is touched."""
    raw = str(path)
    if raw.startswith(_DEVICE_PREFIXES):
        raise WsbError(f"{what} must not be a device or extended-length path")
    if _is_unc(raw):
        raise WsbError(f"{what} must not be a network (UNC) path")
    try:
        spelled = os.path.abspath(raw)
    except (OSError, ValueError) as exc:
        raise WsbError(f"{what} cannot be made absolute ({type(exc).__name__})") from exc
    if spelled.startswith(_DEVICE_PREFIXES) or _is_unc(spelled):
        raise WsbError(f"{what} must not be a network (UNC) or device path")
    if drive:
        check_local_drive(PureWindowsPath(spelled).drive, what)
    return spelled


def local_fixed_path(path: str | Path, what: str = "path") -> Path:
    """Canonical path on a local fixed volume - judged before and after resolving (WSB9-1).

    UNC and device spellings are refused as typed, after ``abspath`` and after resolving; the
    spelled drive letter is checked before the path is resolved, so a mapped network drive is
    never touched; links on the way are vetted before they are followed (WSB10-1); the
    resolved path must stay on that letter."""
    spelled = _spelled_local(path, what)
    spelled_drive = PureWindowsPath(spelled).drive
    resolved = canonical(spelled)
    text = str(resolved)
    if _is_unc(text):
        raise WsbError(f"{what} resolves to a network (UNC) path")
    resolved_drive = PureWindowsPath(text).drive
    if resolved_drive.upper() != spelled_drive.upper():
        raise WsbError(f"{what} resolves to another drive ({resolved_drive or 'none'})")
    return resolved


# --- dedicated output volume (WSB18-3, variant A) ------------------------------------------
# The guest-writable folder lives on its own fixed-size VHDX volume: the host exposure is then
# bounded by that volume's size, independent of polling. The volume is identified strictly
# (pinned volume GUID and serial, label, NTFS, fixed drive, *file-backed virtual* bus, total
# size at most the approved maximum) before staging and again right before every launch.

OUTPUT_VOLUME_FILE = "output-volume.json"
OUTPUT_VOLUME_KEYS = {
    "root",
    "volume_guid",
    "serial",
    "label",
    "max_volume_bytes",
    "min_free_bytes",
}
OUTPUT_ROOT_NAME = "AIDO-WSB-OUT"
BUS_FILE_BACKED_VIRTUAL = 15  # STORAGE_BUS_TYPE BusTypeFileBackedVirtual (VHD/VHDX)
DRIVE_FIXED = 3


@dataclass(frozen=True)
class VolumeFacts:
    drive_type: int
    bus_type: int | None
    file_system: str
    label: str
    serial: str
    volume_guid: str
    total_bytes: int
    free_bytes: int
    device: str = ""  # "<VendorId>|<ProductId>" of the disk descriptor, "" = unknown


VIRTUAL_DISK_DEVICE = "Msft|Virtual Disk"  # what Windows reports for an attached VHD(X)


def _volume_facts(drive: str) -> VolumeFacts:
    """Read-only facts of a drive letter (no admin rights needed); raises WsbError."""
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    root = drive + "\\"
    name, fs = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261)
    serial, maxlen, flags = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
    if not k32.GetVolumeInformationW(
        root, name, 261, ctypes.byref(serial), ctypes.byref(maxlen), ctypes.byref(flags), fs, 261
    ):
        raise WsbError(f"volume information of {drive} unavailable ({ctypes.get_last_error()})")
    guid = ctypes.create_unicode_buffer(100)
    if not k32.GetVolumeNameForVolumeMountPointW(root, guid, 100):
        raise WsbError(f"volume GUID of {drive} unavailable ({ctypes.get_last_error()})")
    free, total = ctypes.c_ulonglong(), ctypes.c_ulonglong()
    if not k32.GetDiskFreeSpaceExW(root, ctypes.byref(free), ctypes.byref(total), None):
        raise WsbError(f"size of {drive} unavailable ({ctypes.get_last_error()})")
    bus, device = _disk_descriptor(drive)
    return VolumeFacts(
        drive_type=int(k32.GetDriveTypeW(root)),
        bus_type=bus,
        device=device,
        file_system=fs.value,
        label=name.value,
        serial=f"{serial.value:08x}",
        volume_guid=guid.value.lower(),
        total_bytes=int(total.value),
        free_bytes=int(free.value),
    )


def _disk_descriptor(drive: str) -> tuple[int | None, str]:
    """(STORAGE_BUS_TYPE, "<vendor>|<product>") of the disk behind a drive letter, read from
    STORAGE_DEVICE_DESCRIPTOR with a handle opened without access rights; (None, "") if
    unknown."""
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    k32.DeviceIoControl.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    ]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]  # SUB19-L3
    handle = k32.CreateFileW("\\\\.\\" + drive, 0, 3, None, 3, 0, None)
    if not handle or handle == wintypes.HANDLE(-1).value:
        return None, ""
    try:
        query = (ctypes.c_ubyte * 12)()  # STORAGE_PROPERTY_QUERY: DeviceProperty, Standard
        out = (ctypes.c_ubyte * 1024)()
        got = wintypes.DWORD()
        if (
            not k32.DeviceIoControl(handle, 0x2D1400, query, 12, out, 1024, ctypes.byref(got), None)
            or got.value < 32
        ):
            return None, ""
        raw = bytes(out[: got.value])

        def text(offset_at: int) -> str:  # VendorIdOffset @12, ProductIdOffset @16
            offset = int.from_bytes(raw[offset_at : offset_at + 4], "little")
            if not 0 < offset < len(raw):
                return ""
            return raw[offset:].split(b"\0", 1)[0].decode("ascii", "replace").strip()

        bus = int.from_bytes(raw[28:32], "little")  # STORAGE_DEVICE_DESCRIPTOR.BusType
        return bus, f"{text(12)}|{text(16)}"
    finally:
        k32.CloseHandle(handle)


def load_output_volume(pilot_root: Path) -> dict[str, Any] | None:
    """The approved output volume of a pilot root, or None if the root has none."""
    path = pilot_root / OUTPUT_VOLUME_FILE
    check_chain(path)
    if not os.path.lexists(path):
        return None
    with os.fdopen(open_regular_nofollow(path), "rb") as handle:
        spec = json.loads(handle.read(64 * 1024).decode("utf-8"))
    if not (
        isinstance(spec, dict)
        and set(spec) == OUTPUT_VOLUME_KEYS
        and all(isinstance(spec[k], str) for k in ("root", "volume_guid", "serial", "label"))
        and all(
            type(spec[k]) is int and spec[k] > 0 for k in ("max_volume_bytes", "min_free_bytes")
        )
        and spec["max_volume_bytes"] <= 8 * 1024**3
    ):
        raise WsbError(f"{OUTPUT_VOLUME_FILE}: exactly {sorted(OUTPUT_VOLUME_KEYS)}, sizes > 0")
    return spec


def check_output_volume(
    spec: dict[str, Any], facts_of: Callable[[str], VolumeFacts] = lambda d: _volume_facts(d)
) -> Path:
    """The approved output root on its approved, size-limited volume - or WsbError."""
    spelled = _spelled_local(spec["root"], "output root")
    drive = PureWindowsPath(spelled).drive
    if PureWindowsPath(spelled).name != OUTPUT_ROOT_NAME:
        raise WsbError(f"output root must be a folder named {OUTPUT_ROOT_NAME}")
    facts = facts_of(drive)
    problems = []
    if facts.drive_type != DRIVE_FIXED:
        problems.append("not a fixed drive")
    if facts.bus_type != BUS_FILE_BACKED_VIRTUAL:
        problems.append(f"not a file-backed virtual disk (bus type {facts.bus_type})")
    if facts.device != VIRTUAL_DISK_DEVICE:  # SUB19-M1: Windows' own VHD(X) disk only
        problems.append(f"not a Windows virtual disk (device {facts.device!r})")
    if facts.file_system != "NTFS":
        problems.append(f"file system {facts.file_system!r}")
    if facts.label != spec["label"]:
        problems.append("volume label differs")
    if facts.serial != spec["serial"].lower().removeprefix("0x"):
        problems.append("volume serial differs")
    if facts.volume_guid != spec["volume_guid"].lower():
        problems.append("volume GUID differs")
    if facts.total_bytes > spec["max_volume_bytes"]:
        problems.append(f"volume larger than approved ({facts.total_bytes} bytes)")
    if facts.free_bytes < spec["min_free_bytes"]:
        problems.append(f"only {facts.free_bytes} bytes free on the output volume")
    if problems:
        raise WsbError("output volume refused: " + "; ".join(problems))
    check_chain(spelled)
    root = local_fixed_path(spelled, "output root")
    if not root.is_dir():
        raise WsbError("output root does not exist on the output volume")
    return root


def private_roots(env: os._Environ[str] | dict[str, str] | None = None) -> list[Path]:
    """Folders that must neither contain nor be inside a mapped folder."""
    env = os.environ if env is None else env
    home = Path(env.get("USERPROFILE") or Path.home())
    roaming = Path(env.get("APPDATA") or home / "AppData" / "Roaming")
    local = Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local")
    names = ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", "OneDrive")
    hidden = (".ssh", ".codex", ".claude", ".config", ".aws", ".azure", ".docker", ".git")
    roots = [home / n for n in names + hidden] + [roaming, local / "AIDO"]
    return [Path(os.path.abspath(r)) for r in roots]


def check_chain(path: str | Path) -> None:
    """No existing component from the drive root down to ``path`` is a link, junction, mount
    point or other reparse point (WSB10-1).

    UNC and device spellings are refused and the drive letter is judged first (WSB9-1). Then
    the components are checked from the drive root *downward*, each read from its parent's
    listing without being opened, and only after all of its ancestors passed - so nothing
    behind a refused component is ever looked at. Checking ends at the first component that
    does not exist."""
    if os.name != "nt":
        probe = Path(os.path.abspath(path))
        for component in [*reversed(probe.parents), probe][1:]:
            facts = entry_facts(component)
            if facts is None:
                return
            if facts.reparse:
                raise WsbError(f"path contains a link or junction: {component}")
        return
    spelled = _spelled_local(path, "path")
    anchor, names = _split_local(spelled)
    for component in _components(anchor, names):
        facts = entry_facts(component)
        if facts is None:
            return
        if facts.reparse:
            raise WsbError(f"path contains a link or junction: {component}")


def check_pilot_root(
    root: Path,
    *,
    forbidden: Iterable[Path] = (),
    env: dict[str, str] | None = None,
) -> Path:
    """The pilot root must be local, absolute and apart from repository and user data."""
    raw = str(root)
    if raw.startswith(_DEVICE_PREFIXES):
        raise WsbError("pilot root must not be a device or extended-length path")
    if _is_unc(raw):
        raise WsbError("pilot root must not be a network (UNC) path")
    if not root.is_absolute():
        raise WsbError("pilot root must be absolute")
    spelled = Path(os.path.abspath(root))
    # The spelled drive letter first (WSB9-1): a mapped network drive is refused before
    # check_chain or realpath touch anything on it.
    check_local_drive(PureWindowsPath(spelled).drive, "pilot root")
    check_chain(spelled)  # links on the spelled path are refused before resolving them
    resolved = local_fixed_path(spelled, "pilot root")  # UNC / other drive after resolving
    drive = PureWindowsPath(resolved).drive
    if not drive or resolved == Path(drive + "\\"):
        raise WsbError("pilot root must be a folder below a drive root")
    home = (env or os.environ).get("USERPROFILE") or str(Path.home())
    for other in [*private_roots(env), *(Path(os.path.abspath(f)) for f in forbidden)]:
        if overlaps(resolved, other):  # by identity, not spelling (WSB8-2)
            raise WsbError(f"pilot root overlaps a protected folder: {other}")
    if is_within(home, resolved):
        raise WsbError("pilot root must not contain the user profile")
    check_chain(resolved)
    return resolved


def verify_tree(folder: Path, *, max_entries: int, max_bytes: int) -> tuple[int, int]:
    """Every entry below ``folder`` is a plain folder or regular file, within the limits."""
    check_chain(folder)
    entries = total = 0
    stack = [folder]
    while stack:
        with os.scandir(stack.pop()) as items:
            for item in items:
                entries += 1
                info = item.stat(follow_symlinks=False)
                attributes = getattr(info, "st_file_attributes", 0)
                if stat.S_ISLNK(info.st_mode) or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise WsbError(f"link or junction in a mapped folder: {item.path}")
                if stat.S_ISDIR(info.st_mode):
                    stack.append(Path(item.path))
                elif stat.S_ISREG(info.st_mode):
                    total += info.st_size
                else:
                    raise WsbError(f"not a regular file: {item.path}")
                if entries > max_entries or total > max_bytes:
                    raise WsbError(f"folder exceeds its limits: {folder}")
    return entries, total


def _extended(path: str | Path) -> str:
    """``\\\\?\\`` form of an absolute local path: Windows applies no name rewriting (trailing
    dots/spaces, DOS device names such as ``CON``) to it."""
    full = os.path.abspath(str(path))
    return full if full.startswith("\\\\?\\") else "\\\\?\\" + full


def _open_nofollow(path: str | Path, access: int, *, directory: bool = False) -> int:
    """Windows handle of ``path`` itself: a link, junction or other reparse point is opened
    as such and never followed (``FILE_FLAG_OPEN_REPARSE_POINT``). Raises OSError."""
    import ctypes

    flags = FILE_FLAG_OPEN_REPARSE_POINT | (FILE_FLAG_BACKUP_SEMANTICS if directory else 0)
    handle = _k32().CreateFileW(
        _extended(path), access, FILE_SHARE_ALL, None, OPEN_EXISTING, flags, None
    )
    if _invalid(handle):
        error = ctypes.get_last_error()
        raise OSError(None, f"cannot open {path}", str(path), error)
    return int(handle)


def _handle_info(handle: int, info_class: int, size: int) -> bytes:
    import ctypes

    buffer = ctypes.create_string_buffer(size)
    if not _k32().GetFileInformationByHandleEx(handle, info_class, buffer, size):
        error = ctypes.get_last_error()
        raise OSError(None, "file information not available", None, error)
    return buffer.raw


def _attribute_tag(handle: int) -> tuple[int, int]:
    attributes, tag = struct.unpack_from("<II", _handle_info(handle, _INFO_ATTRIBUTE_TAG, 8))
    return attributes, tag


def _close_handle(handle: int) -> None:
    _k32().CloseHandle(handle)


@functools.cache
def _ntdll() -> Any:
    import ctypes
    from ctypes import wintypes

    class UnicodeString(ctypes.Structure):
        _fields_ = [
            ("Length", wintypes.USHORT),
            ("MaximumLength", wintypes.USHORT),
            ("Buffer", ctypes.c_wchar_p),
        ]

    class ObjectAttributes(ctypes.Structure):
        _fields_ = [
            ("Length", wintypes.ULONG),
            ("RootDirectory", wintypes.HANDLE),
            ("ObjectName", ctypes.POINTER(UnicodeString)),
            ("Attributes", wintypes.ULONG),
            ("SecurityDescriptor", ctypes.c_void_p),
            ("SecurityQualityOfService", ctypes.c_void_p),
        ]

    class IoStatusBlock(ctypes.Structure):
        _fields_ = [("Status", ctypes.c_void_p), ("Information", ctypes.c_size_t)]

    nt = ctypes.WinDLL("ntdll")
    nt.NtCreateFile.argtypes = [
        ctypes.POINTER(wintypes.HANDLE),
        wintypes.DWORD,
        ctypes.POINTER(ObjectAttributes),
        ctypes.POINTER(IoStatusBlock),
        ctypes.c_void_p,
        wintypes.ULONG,
        wintypes.ULONG,
        wintypes.ULONG,
        wintypes.ULONG,
        ctypes.c_void_p,
        wintypes.ULONG,
    ]
    nt.NtCreateFile.restype = ctypes.c_long
    nt.UnicodeString, nt.ObjectAttributes, nt.IoStatusBlock = (
        UnicodeString,
        ObjectAttributes,
        IoStatusBlock,
    )
    return nt


_OBJ_CASE_INSENSITIVE = 0x40
_FILE_OPEN = 1
_FILE_NON_DIRECTORY_FILE = 0x40
_FILE_SYNCHRONOUS_IO_NONALERT = 0x20
_FILE_OPEN_REPARSE_POINT = 0x00200000
_STATUS_NOT_FOUND = (0xC0000034, 0xC000003A)  # OBJECT_NAME_NOT_FOUND, OBJECT_PATH_NOT_FOUND


def _nt_open_child(root: int, name: str, access: int, box: Any, *, regular: bool = False) -> bool:
    """``name`` opened *relative to the folder handle* ``root`` - the name is looked up in that
    folder object, no path is parsed or resolved - with ``FILE_OPEN_REPARSE_POINT``: a link,
    junction or other reparse point is opened as itself, never followed. ``name`` must be a
    single plain entry name. The handle is written by Windows straight into the caller's
    ``box`` (a ``wintypes.HANDLE``), whose owner closes it on every path, also after an
    interrupt (WSB12-2). False if it does not exist; any other failure raises OSError."""
    import ctypes

    if not _plain_name(name):
        raise OSError(None, "not a plain entry name", name)
    nt = _ntdll()
    size = len(name.encode("utf-16-le"))  # UTF-16 code units, not Python characters (WSB12-1)
    if size > 0xFFFE:
        raise OSError(None, "entry name too long", name)
    text = nt.UnicodeString(size, size, name)
    attributes = nt.ObjectAttributes(
        ctypes.sizeof(nt.ObjectAttributes),
        root,
        ctypes.pointer(text),
        _OBJ_CASE_INSENSITIVE,
        None,
        None,
    )
    status_block = nt.IoStatusBlock()
    options = _FILE_OPEN_REPARSE_POINT | _FILE_SYNCHRONOUS_IO_NONALERT
    if regular:
        options |= _FILE_NON_DIRECTORY_FILE
    status = (
        nt.NtCreateFile(
            ctypes.byref(box),
            access | SYNCHRONIZE,
            ctypes.byref(attributes),
            ctypes.byref(status_block),
            None,
            0,
            FILE_SHARE_ALL,
            _FILE_OPEN,
            options,
            None,
            0,
        )
        & 0xFFFFFFFF
    )
    if status in _STATUS_NOT_FOUND:
        return False
    if status != 0 or _invalid(box.value):
        raise OSError(None, f"entry cannot be opened (NTSTATUS {status:#010x})", name)
    return True


def _fd_of_regular(handle: int, what: str | Path) -> int:
    """Read-only fd for a handle that must be a regular, non-reparse file; the handle is
    consumed: on any failure or interrupt the handle - or, once converted, the fd - is
    closed (WSB12-2)."""
    import msvcrt

    owned_handle: int | None = handle
    fd: int | None = None
    try:
        attributes, _ = _attribute_tag(handle)
        if attributes & (_REPARSE | _DIRECTORY | _DEVICE):
            raise WsbError(f"not a regular file: {what}")
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | getattr(os, "O_BINARY", 0))
        owned_handle = None  # now owned by fd
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise WsbError(f"not a regular file: {what}")
        result, fd = fd, None
        return result
    finally:
        if fd is not None:
            os.close(fd)
        elif owned_handle is not None:
            _close_handle(owned_handle)


def open_regular_nofollow(path: str | Path) -> int:
    """Read-only fd of the regular file ``path``; links, junctions, other reparse points,
    folders and devices are refused without being followed (WSB10-2). Raises
    FileNotFoundError, OSError or ``WsbError``."""
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | os.O_NONBLOCK)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise WsbError(f"not a regular file: {path}")
        return fd
    try:
        handle = _open_nofollow(path, GENERIC_READ, directory=True)  # a folder: refused below
    except OSError as exc:
        if getattr(exc, "winerror", None) in _NOT_FOUND:
            raise FileNotFoundError(str(path)) from exc
        raise
    return _fd_of_regular(handle, path)


def _copy_file_bounded(source: Path, target: Path, budget: int, *, single_link: bool = True) -> int:
    """Copy one regular file without following links; reads at most ``budget`` + 1 bytes.

    ``single_link`` (WSB13-4): the opened file must have exactly one name. A hard link is
    the same file as another name that may lie outside the source tree (private data); it
    is refused, judged on the opened object itself (``nNumberOfLinks``), not by its path."""
    try:
        fd = open_regular_nofollow(source)
    except OSError as exc:
        raise WsbError(f"not a regular file: {source} ({type(exc).__name__})") from exc
    try:
        if single_link and os.fstat(fd).st_nlink != 1:
            raise WsbError(f"hard link refused: {source}")
        data = b""
        while len(data) <= budget:
            chunk = os.read(fd, min(1024 * 1024, budget + 1 - len(data)))
            if not chunk:
                break
            data += chunk
    finally:
        os.close(fd)
    if len(data) > budget:
        raise WsbError("project copy exceeds the staging limits")
    with open(target, "xb") as handle:  # new file; never through an existing link
        handle.write(data)
    return len(data)


def copy_tree_safe(source: Path, target: Path, *, max_bytes: int, max_files: int) -> int:
    """Copy regular files and folders only; links, junctions, hard links (WSB13-4) and
    devices abort the copy.

    Files are read through checked handles with a byte budget; folders count towards
    ``max_files``. The finished copy is verified again (review WSB1). Only for trees whose
    origin is known; untrusted answers are not imported as trees at all
    (``aido.sandbox.wsb_answers`` writes fresh files from checked bytes)."""
    check_chain(source)
    if not source.is_dir():
        raise WsbError(f"source must be a plain folder: {source}")
    target.mkdir(parents=True, exist_ok=False)
    total = entries = 0
    stack = [Path()]
    while stack:
        relative = stack.pop()
        with os.scandir(source / relative) as items:
            for item in items:
                if item.name in ("__pycache__", ".pytest_cache"):
                    continue
                entries += 1
                if entries > max_files:
                    raise WsbError("project copy exceeds the staging limits")
                info = item.stat(follow_symlinks=False)
                attributes = getattr(info, "st_file_attributes", 0)
                if stat.S_ISLNK(info.st_mode) or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise WsbError(f"link or junction refused: {relative / item.name}")
                if stat.S_ISDIR(info.st_mode):
                    (target / relative / item.name).mkdir()
                    stack.append(relative / item.name)
                elif stat.S_ISREG(info.st_mode):
                    total += _copy_file_bounded(
                        Path(item.path), target / relative / item.name, max_bytes - total
                    )
                else:
                    raise WsbError(f"not a regular file: {relative / item.name}")
    verify_tree(target, max_entries=max_files, max_bytes=max_bytes)
    return entries


# --- configuration -------------------------------------------------------------------------


def render_config(
    *, input_dir: Path, tools_dir: Path, output_dir: Path, settings: WsbSettings
) -> str:
    """The ``.wsb`` XML. Every sharing feature is off; three mapped folders, two read-only."""

    def folder(host: Path, guest: str, read_only: bool) -> str:
        return (
            "    <MappedFolder>\n"
            f"      <HostFolder>{escape(str(host))}</HostFolder>\n"
            f"      <SandboxFolder>{escape(guest)}</SandboxFolder>\n"
            f"      <ReadOnly>{'true' if read_only else 'false'}</ReadOnly>\n"
            "    </MappedFolder>\n"
        )

    return (
        "<Configuration>\n"
        "  <vGPU>Disable</vGPU>\n"
        "  <Networking>Disable</Networking>\n"
        "  <AudioInput>Disable</AudioInput>\n"
        "  <VideoInput>Disable</VideoInput>\n"
        "  <ProtectedClient>Enable</ProtectedClient>\n"
        "  <PrinterRedirection>Disable</PrinterRedirection>\n"
        "  <ClipboardRedirection>Disable</ClipboardRedirection>\n"
        f"  <MemoryInMB>{int(settings.memory_mb)}</MemoryInMB>\n"
        "  <MappedFolders>\n"
        + folder(input_dir, GUEST_IN, True)
        + folder(tools_dir, GUEST_TOOLS, True)
        + folder(output_dir, GUEST_OUT, False)
        + "  </MappedFolders>\n"
        "</Configuration>\n"
    )


# Element names are case-sensitive: ``<VGpu>`` was silently ignored and left the vGPU on
# (live check 31.10.2026), so the audit accepts exactly these names and nothing else.
REQUIRED_SETTINGS = {
    "vGPU": "Disable",
    "Networking": "Disable",
    "AudioInput": "Disable",
    "VideoInput": "Disable",
    "ProtectedClient": "Enable",
    "PrinterRedirection": "Disable",
    "ClipboardRedirection": "Disable",
}


MAPPING_FIELDS = ("HostFolder", "SandboxFolder", "ReadOnly")


def _same_path(text: str, expected: Path) -> bool:
    """Same location by identity; an unresolvable spelling never matches (WSB8-2)."""
    try:
        return same_location(text, expected)
    except WsbError:
        return False


# Lexical profile (WSB8-3): the configuration is plain elements and text only. No DTD or
# entity declarations, comments, processing instructions or XML declaration, CDATA, BOM,
# character references or control characters - nothing a different XML parser (wsb.exe)
# could expand or read differently from ElementTree.
_ALLOWED_ENTITY = re.compile(r"&(?:amp|lt|gt|quot|apos);")
_FORBIDDEN_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f﻿]")


def _lexical_problems(xml_text: str) -> list[str]:
    problems = []
    for marker, what in (("<!", "DTD, comment or CDATA"), ("<?", "processing instruction")):
        if marker in xml_text:
            problems.append(f"configuration contains a {what} ({marker!r})")
    if "&" in _ALLOWED_ENTITY.sub("", xml_text):
        problems.append("configuration contains an entity or character reference")
    if _FORBIDDEN_CONTROL.search(xml_text):
        problems.append("configuration contains a BOM or control character")
    return problems


def audit_config(
    xml_text: str,
    *,
    allowed_root: Path,
    input_dir: Path,
    tools_dir: Path,
    output_dir: Path,
    output_root: Path | None = None,
) -> list[str]:
    """Independent re-check of a rendered configuration; returns the problems found.

    The whole tree is validated against the one approved shape (WSB7-1/2): root
    ``Configuration`` with exactly the setting elements, ``MemoryInMB`` = 4096 and one
    ``MappedFolders`` holding exactly the three expected (host, guest, read-only) tuples of
    this run - input and tools read-only, the run's empty output folder writable. No
    attributes, no unexpected or nested elements, no stray text. Containment is also checked
    on disk: no existing component of a mapped path may be a link or junction."""
    import xml.etree.ElementTree as ET  # noqa: N817 - own generated XML, no external input

    if not isinstance(xml_text, str):
        return ["configuration is not text"]
    # WSB9-1: a share is refused by its spelling, whatever its file identity, and is never
    # resolved or listed (no network access from the audit).
    shares = [
        p
        for p in (allowed_root, input_dir, tools_dir, output_dir, output_root)
        if p is not None
        if _is_unc(str(p))
    ]
    if shares:
        return [f"mapped folder or pilot root is a network (UNC) path: {p}" for p in shares]
    lexical = _lexical_problems(xml_text)
    if lexical:  # never hand DTDs or entities to the parser at all
        return lexical
    try:
        root = ET.fromstring(xml_text)  # noqa: S314 - our own rendered XML, not external
    except ET.ParseError as exc:
        return [f"configuration is not well-formed XML: {exc}"]
    problems: list[str] = []
    try:
        canonical_text = render_config(
            input_dir=input_dir, tools_dir=tools_dir, output_dir=output_dir, settings=WsbSettings()
        )
    except WsbError as exc:
        canonical_text = None
        problems.append(f"canonical configuration cannot be rendered: {exc}")
    if canonical_text is not None and xml_text != canonical_text:
        problems.append("configuration text differs from the one canonical rendering")

    def blank(text: str | None) -> bool:
        return text is None or not text.strip()

    def plain(element: ET.Element, where: str) -> None:
        if element.attrib:
            problems.append(f"{where} has attributes")
        if not blank(element.tail):
            problems.append(f"{where} is followed by text")

    def leaf(element: ET.Element, where: str) -> str:
        plain(element, where)
        if len(element):
            problems.append(f"{where} must not contain elements")
        return element.text or ""

    def single_children(parent: ET.Element, wanted: Iterable[str], where: str) -> dict:
        found: dict[str, ET.Element] = {}
        for child in parent:
            if child.tag not in wanted:
                problems.append(f"unknown or misspelt element {child.tag!r} in {where}")
            elif child.tag in found:
                problems.append(f"element {child.tag!r} appears more than once in {where}")
            else:
                found[child.tag] = child
        for name in wanted:
            if name not in found:
                problems.append(f"element {name!r} is missing in {where}")
        return found

    if root.tag != "Configuration":
        problems.append(f"root element is {root.tag!r}, not 'Configuration'")
    if root.attrib:
        problems.append("Configuration has attributes")
    if not blank(root.text):
        problems.append("Configuration contains text")
    top = single_children(
        root, [*REQUIRED_SETTINGS, "MemoryInMB", "MappedFolders"], "Configuration"
    )
    for name, value in REQUIRED_SETTINGS.items():
        if name in top and leaf(top[name], name) != value:
            problems.append(f"{name} is not {value}")
    if "MemoryInMB" in top and leaf(top["MemoryInMB"], "MemoryInMB") != str(APPROVED_MEMORY_MB):
        problems.append(f"MemoryInMB is not {APPROVED_MEMORY_MB}")
    expected = [
        (input_dir, GUEST_IN, "true"),
        (tools_dir, GUEST_TOOLS, "true"),
        (output_dir, GUEST_OUT, "false"),
    ]
    if "MappedFolders" in top:
        folders = top["MappedFolders"]
        plain(folders, "MappedFolders")
        if not blank(folders.text):
            problems.append("MappedFolders contains text")
        mappings = []
        for mapped in folders:
            if mapped.tag != "MappedFolder":
                problems.append(f"unknown or misspelt element {mapped.tag!r} in MappedFolders")
                continue
            plain(mapped, "MappedFolder")
            if not blank(mapped.text):
                problems.append("MappedFolder contains text")
            fields = single_children(mapped, MAPPING_FIELDS, "MappedFolder")
            if len(fields) == len(MAPPING_FIELDS):
                mappings.append(tuple(leaf(fields[f], f) for f in MAPPING_FIELDS))
        if len(mappings) != len(expected) or len(folders) != len(expected):
            problems.append(f"expected exactly three mapped folders, found {len(folders)}")
        for (host, guest, read_only), (want_host, want_guest, want_ro) in zip(
            mappings, expected, strict=False
        ):
            if _is_unc(host) or host.startswith(_DEVICE_PREFIXES):  # WSB9-1: never resolved
                problems.append(f"mapped folder is a network (UNC) or device path: {host!r}")
                continue
            if not (_same_path(host, want_host) and guest == want_guest and read_only == want_ro):
                problems.append(
                    f"mapping {host!r} -> {guest!r} (ReadOnly={read_only!r}) is not the "
                    f"expected {str(want_host)!r} -> {want_guest!r} (ReadOnly={want_ro!r})"
                )
    chains_ok = True
    for want_host, _, _ in expected:
        host = Path(os.path.abspath(want_host))
        # The writable output may live on the dedicated output volume instead (WSB18-3).
        base = (
            output_root
            if output_root is not None and host == Path(os.path.abspath(output_dir))
            else allowed_root
        )
        try:
            check_chain(host)  # drive first, then root downward, before anything resolves
            if not is_within(host, base) or same_location(host, base):
                problems.append(f"mapped folder outside the pilot root: {host}")
        except WsbError as exc:
            chains_ok = False
            problems.append(str(exc))
    # Fixed layout by identity (WSB8-2): <root>\tools and <root>\runs\<id>\in|out.
    run_dir = Path(os.path.abspath(input_dir)).parent
    out_parent = Path(os.path.abspath(output_dir)).parent
    if output_root is None:
        out_ok = _same_path(str(out_parent), run_dir)
    else:  # <output root>\<same run id>\out on the dedicated volume (WSB18-3)
        out_ok = out_parent.name == run_dir.name and _same_path(
            str(out_parent.parent), Path(os.path.abspath(output_root))
        )
    if not (
        Path(os.path.abspath(input_dir)).name == "in"
        and Path(os.path.abspath(output_dir)).name == "out"
        and out_ok
        and _same_path(str(run_dir.parent), Path(allowed_root) / "runs")
    ):
        problems.append("input and output are not <root>\\runs\\<id>\\in and \\out")
    if not _same_path(str(tools_dir), Path(allowed_root) / "tools"):
        problems.append("tools folder is not <root>\\tools")
    if _same_path(str(input_dir), output_dir) or _same_path(str(tools_dir), output_dir):
        problems.append("the writable output folder is also mapped read-only")
    if not chains_ok:  # never list a folder whose chain was refused (WSB10-1)
        return problems
    try:
        with os.scandir(output_dir) as items:
            if any(True for _ in items):
                problems.append("the writable output folder is not empty")
    except OSError as exc:
        problems.append(f"output folder not readable: {type(exc).__name__}")
    return problems  # a LogonCommand is an unknown element: the runner starts via wsb exec


# --- staging -------------------------------------------------------------------------------


@dataclass(frozen=True)
class StagedRun:
    run_id: str
    root: Path
    tools_dir: Path
    run_dir: Path
    input_dir: Path
    output_dir: Path
    config_path: Path
    config_xml: str
    limits: tuple[int, int]  # entries, bytes of input and tools trees
    forbidden: tuple[Path, ...] = ()  # protected folders, checked again before the launch
    output_volume: tuple[tuple[str, Any], ...] = ()  # approved spec (WSB18-3); () = in run dir


def stage_run(
    *,
    root: Path,
    tools_dir: Path,
    run_id: str,
    project: Path,
    pytest_args: Sequence[str],
    settings: WsbSettings,
    probes: dict[str, Any] | None = None,
    forbidden: Iterable[Path] = (),
    output_volume: dict[str, Any] | None = None,
) -> StagedRun:
    """Fresh per-run folders below ``root/runs``; the project is copied, never mapped.

    With ``output_volume`` (WSB18-3) the writable output is ``<output root>\\<id>\\out`` on
    the approved, fixed-size output volume instead of ``runs\\<id>\\out``."""
    forbidden = tuple(Path(os.path.abspath(f)) for f in forbidden)
    root = check_pilot_root(root, forbidden=forbidden)
    if not RUN_ID.match(run_id):
        raise WsbError("run id must be lowercase letters, digits and dashes")
    # WSB9-1: the tools folder by its own spelling too (a share of the same folder could
    # match by file identity); the drive is judged before the folder is touched. WSB10-1:
    # its chain is checked from the drive root down *before* anything resolves it.
    check_chain(_spelled_local(tools_dir, "tools folder"))
    tools_dir = local_fixed_path(tools_dir, "tools folder")
    # Fixed layout at the public boundary (WSB8-2): the tools are exactly <root>\tools.
    if not same_location(tools_dir, root / "tools") or not tools_dir.is_dir():
        raise WsbError("tools folder must be the plain folder <pilot root>\\tools")
    limits = (settings.stage_file_limit * 4, settings.stage_limit_bytes * 4)
    verify_tree(tools_dir, max_entries=limits[0], max_bytes=limits[1])
    for arg in pytest_args:
        if not PYTEST_ARGS.match(arg):
            raise WsbError(f"pytest argument refused: {arg!r}")
    runs = root / "runs"
    check_chain(runs)  # before mkdir: an existing link is never followed by is_dir()
    runs.mkdir(exist_ok=True)
    check_chain(runs)
    run_dir = runs / run_id
    try:
        run_dir.mkdir()
    except FileExistsError as exc:
        raise WsbError(f"run folder already exists: {run_dir}") from exc
    check_chain(run_dir)
    output_root = None if output_volume is None else check_output_volume(output_volume)
    input_dir = run_dir / "in"
    if output_root is None:
        output_dir = run_dir / "out"
    else:
        out_run = output_root / run_id
        check_chain(out_run)
        try:
            out_run.mkdir()
        except FileExistsError as exc:
            raise WsbError(f"output folder already exists: {out_run}") from exc
        output_dir = out_run / "out"
    input_dir.mkdir()
    output_dir.mkdir()
    copy_tree_safe(
        project,
        input_dir / "project",
        max_bytes=settings.stage_limit_bytes,
        max_files=settings.stage_file_limit,
    )
    runner = Path(__file__).with_name(GUEST_RUNNER)
    # AIDO's own code (an installer may hard-link package files): not an untrusted import.
    _copy_file_bounded(runner, input_dir / GUEST_RUNNER, 1024 * 1024, single_link=False)
    job = {
        "run_id": run_id,
        "pytest_args": list(pytest_args),
        "timeout_seconds": settings.test_timeout,
        "probes": probes,
    }
    with open(input_dir / "job.json", "x", encoding="utf-8") as handle:
        handle.write(json.dumps(job, indent=2))
    verify_tree(input_dir, max_entries=limits[0], max_bytes=limits[1])
    xml_text = render_config(
        input_dir=input_dir, tools_dir=tools_dir, output_dir=output_dir, settings=settings
    )
    problems = audit_config(
        xml_text,
        allowed_root=root,
        input_dir=input_dir,
        tools_dir=tools_dir,
        output_dir=output_dir,
        output_root=output_root,
    )
    if problems:
        raise WsbError("generated configuration failed its audit: " + "; ".join(problems))
    config_path = run_dir / "sandbox.wsb"
    with open(config_path, "x", encoding="utf-8") as handle:
        handle.write(xml_text)
    return StagedRun(
        run_id,
        root,
        tools_dir,
        run_dir,
        input_dir,
        output_dir,
        config_path,
        xml_text,
        limits,
        forbidden,
        tuple(sorted(output_volume.items())) if output_volume is not None else (),
    )


def recheck_staged(staged: StagedRun) -> None:
    """Right before the launch: root and drive identity, chains, trees and the configuration
    audit once more (a drive letter can be remapped between staging and launch, WSB9-1)."""
    root = check_pilot_root(staged.root, forbidden=staged.forbidden)
    if not same_location(root, staged.root):
        raise WsbError("pilot root changed its identity since staging")
    output_root = None
    if staged.output_volume:  # the volume first, once more: letter, GUID, size (WSB18-3)
        output_root = check_output_volume(dict(staged.output_volume))
    for folder in (staged.input_dir, staged.tools_dir, staged.output_dir):
        check_chain(_spelled_local(folder, "mapped folder"))  # WSB10-1: before resolving
        local_fixed_path(folder, "mapped folder")
    problems = audit_config(
        staged.config_xml,
        allowed_root=staged.root,
        input_dir=staged.input_dir,
        tools_dir=staged.tools_dir,
        output_dir=staged.output_dir,
        output_root=output_root,
    )
    if problems:
        raise WsbError("configuration audit failed before launch: " + "; ".join(problems))
    for tree in (staged.input_dir, staged.tools_dir):
        verify_tree(tree, max_entries=staged.limits[0], max_bytes=staged.limits[1])
    with os.scandir(staged.output_dir) as items:
        if any(True for _ in items):
            raise WsbError("output folder is not empty before the launch")


# --- untrusted output ----------------------------------------------------------------------


@dataclass(frozen=True)
class OutputState:
    bytes: int
    files: int
    violation: str  # '' = fine
    done: bool = False  # the completion marker, from this same listing (WSB10-2)


_RESERVED_NAMES = re.compile(r"(?:CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³]|CONIN\$|CONOUT\$)", re.I)


def _plain_name(name: str) -> bool:
    """A name that means the same file to every Windows API: no control characters, no
    stream or wildcard syntax, no trailing dot or space, no DOS device name."""
    return (
        0 < len(name) <= 255
        and not any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in name)
        and not set(name) & set('\\/:*?"<>|')
        and name[-1] not in ". "
        and not _RESERVED_NAMES.fullmatch(name.split(".")[0].rstrip(" "))
    )


class OutputWatch:
    """The writable output folder, opened once before the sandbox starts (WSB10-2).

    Every look lists the entries of that very directory object through the held handle -
    no path is resolved again - and then opens each listed entry *relative to that handle*,
    as itself and for metadata only (attributes, link count, streams), so a link, junction
    or other reparse point the guest creates or swaps in is reported, never followed
    (WSB11-3). The completion marker is taken from the same look as the link check, so
    there is no check-then-use gap; the marker's content is never read. ``result.json`` is
    read (``read_result``) only after the sandbox is verified as stopped and a strict
    ``final_audit`` of this same object passed (WSB13-1).

    While a sandbox may run, every call goes through an ``Inspector`` thread, so a call that
    blocks in the OS cannot hold up the supervisor (WSB13-2)."""

    def __init__(self, path: Path, handle: int | None, fd: int | None) -> None:
        self.path, self._handle, self._fd = path, handle, fd
        self._audited = False  # set only by a passing final_audit (WSB13-1)

    @classmethod
    def open(cls, path: Path) -> OutputWatch:
        check_chain(path)  # host side, before the start: no link from the root down
        if os.name != "nt":
            flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
            return cls(path, None, os.open(path, flags))
        handle = _open_nofollow(
            path, FILE_LIST_DIRECTORY | FILE_READ_ATTRIBUTES | SYNCHRONIZE, directory=True
        )
        watch = cls(path, handle, None)
        try:
            attributes, _ = _attribute_tag(handle)
        except OSError:
            watch.close()
            raise
        if attributes & _REPARSE or not attributes & _DIRECTORY:
            watch.close()
            raise WsbError(f"output folder is not a plain folder: {path}")
        return watch

    def __enter__(self) -> OutputWatch:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        handle, fd, self._handle, self._fd = self._handle, self._fd, None, None
        if handle is not None:
            _close_handle(handle)
        if fd is not None:
            os.close(fd)

    def _own_attributes(self) -> int:
        if self._handle is None:
            info = os.fstat(self._fd)  # type: ignore[arg-type]
            return _DIRECTORY if stat.S_ISDIR(info.st_mode) else 0
        return _attribute_tag(self._handle)[0]

    def _entries(self, limit: int) -> list[tuple[str, int, int]]:
        """Up to ``limit`` entries as (name, attributes, size of the unnamed stream)."""
        if self._handle is None:
            found = []
            with os.scandir(self._fd) as items:  # type: ignore[arg-type]
                for item in items:
                    info = item.stat(follow_symlinks=False)
                    link = stat.S_ISLNK(info.st_mode)
                    kind = _DIRECTORY if stat.S_ISDIR(info.st_mode) else 0
                    if not (link or kind or stat.S_ISREG(info.st_mode)):
                        kind = _DEVICE
                    found.append((item.name, (_REPARSE if link else 0) | kind, info.st_size))
                    if len(found) >= limit:
                        break
            return found
        import ctypes

        found = []
        info_class = _INFO_DIR_FULL_RESTART
        size = 64 * 1024
        buffer = ctypes.create_string_buffer(size)
        while len(found) < limit:
            if not _k32().GetFileInformationByHandleEx(self._handle, info_class, buffer, size):
                error = ctypes.get_last_error()
                if error == _ERROR_NO_MORE_FILES:
                    break
                raise OSError(None, "output folder cannot be listed", str(self.path), error)
            info_class = _INFO_DIR_FULL
            raw, offset = buffer.raw, 0
            while True:
                (step, _, _, _, _, _, end_of_file, _, attributes, name_bytes, _) = (
                    struct.unpack_from("<IIqqqqqqIII", raw, offset)
                )
                # surrogatepass: an unpaired surrogate stays visible and is refused by
                # _plain_name instead of becoming a different name (WSB12-1)
                name = raw[offset + 68 : offset + 68 + name_bytes].decode(
                    "utf-16-le", "surrogatepass"
                )
                if name not in (".", ".."):
                    found.append((name, attributes, end_of_file))
                    if len(found) >= limit:
                        break
                if step == 0:
                    break
                offset += step
        return found

    def still_at_path(self) -> bool:
        """The output path still names the watched folder object: chain checked from the
        root down (nothing followed), then the file ids of path and held handle compared."""
        try:
            check_chain(self.path)
            if self._handle is None:
                info = os.stat(self.path, follow_symlinks=False)
                own = os.fstat(self._fd)  # type: ignore[arg-type]
                return (info.st_dev, info.st_ino) == (own.st_dev, own.st_ino)
            handle = _open_nofollow(self.path, FILE_READ_ATTRIBUTES, directory=True)
            try:
                return _handle_info(handle, _INFO_ID, 24) == _handle_info(
                    self._handle, _INFO_ID, 24
                )
            finally:
                _close_handle(handle)
        except (WsbError, OSError):
            return False

    @contextlib.contextmanager
    def entry(self, name: str, access: int, *, regular: bool = False) -> Iterator[int | None]:
        """Handle of the entry ``name`` *inside the held folder object* (``NtCreateFile``
        relative to the folder handle, ``FILE_OPEN_REPARSE_POINT``): no path is resolved, a
        link is opened as itself and never followed (WSB11-3); None if it no longer exists.
        Closed when the block ends, also on an interrupt (WSB12-2). A metadata open
        (``FILE_READ_ATTRIBUTES``) does not break oplocks of the guest's writer."""
        if self._handle is None:  # POSIX fallback: relative to the held folder, no follow
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | os.O_NONBLOCK
            try:
                fd = os.open(name, flags, dir_fd=self._fd)
            except FileNotFoundError:
                yield None
                return
            try:
                yield fd
            finally:
                os.close(fd)
            return
        from ctypes import wintypes

        box = wintypes.HANDLE()
        try:
            found = _nt_open_child(self._handle, name, access, box, regular=regular)
            yield int(box.value) if found else None
        finally:
            if box.value and not _invalid(box.value):
                _close_handle(int(box.value))

    def _streams(self, handle: int, *, directory: bool) -> tuple[int, bool]:
        """(bytes of all data streams, any named stream) of an open handle."""
        try:
            raw = _handle_info(handle, _INFO_STREAMS, 64 * 1024)
        except OSError as exc:
            if directory and getattr(exc, "winerror", None) == _ERROR_HANDLE_EOF:
                return 0, False  # a folder without any stream
            raise
        total, named, offset = 0, False, 0
        while True:
            step, name_bytes, size, _ = struct.unpack_from("<IIqq", raw, offset)
            stream = raw[offset + 24 : offset + 24 + name_bytes].decode("utf-16-le", "replace")
            named = named or stream != "::$DATA"
            total += size
            if step == 0:
                return total, named
            offset += step

    def usage(self, *, max_files: int, strict: bool = False) -> OutputState:
        """Only regular files with plain names at the top level are allowed; any folder,
        link, junction or other reparse point is a violation, and counting stops after
        ``max_files`` + 1 entries (review WSB1). Every entry is then opened *relative to the
        held folder* as itself (never followed): hard links and alternate data streams -
        also on the folder itself - are violations, and ``bytes`` counts all streams
        (WSB11-3), on every look, while the guest may still run. ``strict`` (after the stop):
        an entry that vanished between listing and opening is a violation."""
        own = self._own_attributes()
        if own & _REPARSE or not own & _DIRECTORY:
            return OutputState(0, 0, "output folder became a link")
        listed: list[tuple[str, int, int]] = []
        done = False
        for name, attributes, size in self._entries(max_files + 1):
            listed.append((name, attributes, size))
            if len(listed) > max_files:
                return OutputState(0, len(listed), f"more than {max_files} entries")
            if attributes & _REPARSE:
                return OutputState(0, len(listed), "link or junction in the output")
            if attributes & (_DIRECTORY | _DEVICE):
                return OutputState(0, len(listed), "folder or special file in the output")
            if not _plain_name(name):
                return OutputState(0, len(listed), "unusual file name in the output")
            done = done or name.upper() == DONE_FILE.upper()
        if self._handle is None:
            return OutputState(sum(s for _, _, s in listed), len(listed), "", done)
        _, folder_named = self._streams(self._handle, directory=True)
        if folder_named:
            return OutputState(0, len(listed), "alternate data stream in the output")
        total = 0
        for name, _, listed_size in listed:
            with self.entry(name, FILE_READ_ATTRIBUTES | SYNCHRONIZE) as handle:
                if handle is None:  # removed by the guest after the listing
                    if strict:
                        return OutputState(total, len(listed), "output entry vanished")
                    total += listed_size  # counted conservatively (WSB12-1)
                    continue
                attributes, _ = _attribute_tag(handle)
                links, _, directory = struct.unpack_from(
                    "<IBB", _handle_info(handle, _INFO_STANDARD, 24), 16
                )
                if attributes & (_REPARSE | _DIRECTORY | _DEVICE) or directory:
                    return OutputState(total, len(listed), "link or junction in the output")
                if links != 1:
                    return OutputState(total, len(listed), "hard link in the output")
                size, named = self._streams(handle, directory=False)
            if named:
                return OutputState(total, len(listed), "alternate data stream in the output")
            total += max(size, listed_size)
        return OutputState(total, len(listed), "", done)

    def final_audit(self, *, max_files: int, max_bytes: int) -> OutputState:
        """After the verified stop only: the folder path still names the watched object, then
        one strict look (every entry opened as itself, all streams counted)."""
        self._audited = False
        if not self.still_at_path():
            return OutputState(0, 0, "output folder was replaced")
        state = self.usage(max_files=max_files, strict=True)
        if not state.violation and state.bytes > max_bytes:
            return OutputState(state.bytes, state.files, f"{state.bytes} bytes")
        self._audited = not state.violation
        return state

    def read_result(self, run_id: str, limit: int) -> tuple[dict | None, str]:
        """``result.json`` opened relative to the held folder as itself (never followed) and
        read through that same handle; only after a passing ``final_audit`` of this object,
        which the supervisor runs only after the verified stop (WSB13-1). This is the only
        reader of guest results: there is no path-based one (a path's parent components
        could be links). At most ``limit`` + 1 bytes are read; strict schema and run id."""
        if not self._audited:
            return None, "output not audited after a verified stop; nothing read"
        try:
            with self.entry(RESULT_FILE, GENERIC_READ | SYNCHRONIZE, regular=True) as handle:
                if handle is None:
                    return None, "no result file"
                if self._handle is None:
                    if not stat.S_ISREG(os.fstat(handle).st_mode):
                        return None, "result is not a regular file"
                    raw = _read_bounded(lambda n: os.read(handle, n), limit)
                else:
                    attributes, _ = _attribute_tag(handle)
                    if attributes & (_REPARSE | _DIRECTORY | _DEVICE):
                        return None, "result is not a regular file"
                    raw = _read_bounded(lambda n: _read_handle(handle, n), limit)
        except OSError as exc:
            return None, f"result not readable: {type(exc).__name__}"
        return _decode_result(raw, run_id, limit)


def output_usage(output_dir: Path, *, max_files: int) -> OutputState:
    """One look at the writable folder through a fresh ``OutputWatch`` (nothing followed)."""
    try:
        with OutputWatch.open(output_dir) as watch:
            return watch.usage(max_files=max_files)
    except (WsbError, OSError):
        return OutputState(0, 0, "output folder became a link")


class InspectionStalled(RuntimeError):
    """A call on the guest-writable output did not return within its time (WSB13-2)."""


class Inspector:
    """One dedicated daemon thread for every call on the guest-writable output (WSB13-2).

    The supervisor only *waits* for this thread - at most ``timeout`` seconds of real time
    per call, in short slices, so Ctrl+C still arrives - and never touches the output
    itself. A metadata call that blocks in the OS (an oplock, the folder redirector) can
    therefore not keep the supervisor from its deadline or from stopping the sandbox: that
    stop runs through ``wsb.exe`` subprocesses of the supervisor thread, each with its own
    timeout. A blocked call is *not* cancelled (no reliable way exists): the inspector is
    then ``stalled``, refuses every later call, and the folder handle stays with the blocked
    thread - it is never closed under a running call. A stalled run reads nothing and ends
    every series (fail closed); the thread may stay blocked until the process exits."""

    def __init__(self, timeout: float, *, slice_s: float = 0.2) -> None:
        self.timeout, self._slice = timeout, slice_s
        self.stalled = False
        self._jobs: queue.SimpleQueue[Any] = queue.SimpleQueue()
        self._thread = threading.Thread(target=self._serve, name="aido-wsb-inspect", daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None:
                return
            call, box, ready = job
            try:
                box.append((True, call()))
            except BaseException as exc:  # noqa: BLE001 - handed to the waiting caller
                box.append((False, exc))
            finally:
                ready.set()

    def call(self, call: Callable[[], Any]) -> Any:
        """``call()`` on the inspector thread; its result or exception, or InspectionStalled
        once ``timeout`` real seconds passed (then the inspector stays stalled). A wait left
        by an interrupt while the call is still unresolved also marks the inspector stalled
        (WSB14-1): its outcome is unknown and the folder handle stays with that call."""
        if self.stalled:
            raise InspectionStalled("an earlier output inspection is still blocked")
        box: list[tuple[bool, Any]] = []
        ready = threading.Event()
        try:  # from before the job is queued (WSB15-1): any exit leaves it known or stalled
            self._jobs.put((call, box, ready))
            end = time.monotonic() + self.timeout
            while not self._wait(ready, max(0.0, min(self._slice, end - time.monotonic()))):
                if time.monotonic() >= end:
                    self.stalled = True
                    raise InspectionStalled(f"output inspection blocked for {self.timeout}s")
        except BaseException:
            if not ready.is_set():
                self.stalled = True
            raise
        ok, value = box[0]
        if not ok:
            raise value
        return value

    @staticmethod
    def _wait(ready: threading.Event, seconds: float) -> bool:
        return ready.wait(seconds)  # one slice; a seam for interrupt tests

    def close(self, watch: OutputWatch) -> None:
        """Closes ``watch`` on the inspector thread after any call still running there, then
        ends the thread; never waits. A stalled call keeps its handle (see class)."""
        self._jobs.put((watch.close, [], threading.Event()))
        self._jobs.put(None)


def _bounded_str(value: Any, limit: int) -> bool:
    return isinstance(value, str) and len(value) <= limit


def _depth(value: Any, limit: int = 12) -> int:
    """Nesting depth, stopping early once ``limit`` is exceeded."""
    if limit < 0:
        return 1
    if isinstance(value, dict):
        return 1 + max((_depth(v, limit - 1) for v in value.values()), default=0)
    if isinstance(value, list):
        return 1 + max((_depth(v, limit - 1) for v in value), default=0)
    return 0


def _clean_result(data: Any, run_id: str) -> tuple[dict | None, str]:
    if not isinstance(data, dict) or data.get("schema") != 1 or data.get("run_id") != run_id:
        return None, "result schema or run id mismatch"
    if _depth(data) > 10:
        return None, "result nested too deeply"
    markers = data.get("stale_markers", [])
    if not isinstance(markers, list) or not all(_bounded_str(m, 260) for m in markers[:10]):
        return None, "stale markers malformed"
    if "guest_error" in data:
        if not _bounded_str(data["guest_error"], 8000):
            return None, "guest error malformed"
        return {"guest_error": data["guest_error"], "pytest": None, "stale_markers": []}, ""
    part = data.get("pytest")
    keys = ("status", "exit_code", "timed_out", "seconds", "output_tail")
    if not isinstance(part, dict) or not all(k in part for k in keys):
        return None, "pytest result malformed"
    status, exit_code, seconds = part["status"], part["exit_code"], part["seconds"]
    if (
        not isinstance(status, str)
        or status not in STATUSES
        or not (exit_code is None or type(exit_code) is int)
        or type(part["timed_out"]) is not bool
        or type(seconds) not in (int, float)
        or not _bounded_str(part["output_tail"], 8000)
    ):
        return None, "pytest result malformed"
    clean: dict[str, Any] = {
        "pytest": {k: part[k] for k in keys},
        "stale_markers": list(markers[:10]),
    }
    boundary = data.get("boundary")
    if boundary is not None:
        if not isinstance(boundary, dict) or len(json.dumps(boundary)) > 64 * 1024:
            return None, "boundary report malformed"
        clean["boundary"] = boundary
    return clean, ""


def _read_bounded(read: Callable[[int], bytes], limit: int) -> bytes:
    """At most ``limit`` + 1 bytes, however the reads are split."""
    raw = b""
    while len(raw) <= limit:
        chunk = read(limit + 1 - len(raw))
        if not chunk:
            break
        raw += chunk
    return raw


def _read_handle(handle: int, size: int) -> bytes:
    import ctypes
    from ctypes import wintypes

    buffer = ctypes.create_string_buffer(size)
    done = wintypes.DWORD()
    if not _k32().ReadFile(handle, buffer, size, ctypes.byref(done), None):
        raise OSError(None, "read failed", None, ctypes.get_last_error())
    return buffer.raw[: done.value]


def _decode_result(raw: bytes, run_id: str, limit: int) -> tuple[dict | None, str]:
    """Untrusted bytes to a clean result; every malformed input becomes a problem string,
    never an exception (review WSB1)."""
    if len(raw) > limit:
        return None, "result file too large"
    try:
        data = json.loads(raw.decode("utf-8"))
        return _clean_result(data, run_id)
    except (UnicodeDecodeError, ValueError, TypeError, KeyError, RecursionError):
        return None, "result is not valid"


# --- launching -----------------------------------------------------------------------------


class LauncherError(RuntimeError):
    """A query or command of the launcher failed; the state is unknown."""


class StartUnclear(LauncherError):
    """``start`` may have created a sandbox without a usable id; ``before`` is the id
    snapshot taken right before it, so every id appearing later is ours (review WSB2)."""

    def __init__(self, message: str, before: set[str], returned: set[str] | None = None) -> None:
        super().__init__(message)
        self.before = before
        self.returned = set(returned or ())  # ids ``wsb start`` reported (ours), review WSB4


class StartRefused(LauncherError):
    """``start`` refused before launching anything: a sandbox was already listed (WSB17-1).
    Nothing was started, so nothing is ours and nothing may be stopped."""


def default_lock_path() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "AIDO" / "wsb-exclusive.lock"


GLOBAL_MUTEX = "Global" + chr(92) + "AIDO-WSB-Exclusive-v1"
_ERROR_ALREADY_EXISTS = 183


class ExclusiveLock:
    """Exclusivity of cooperating AIDO sandbox processes (pilot and answer driver), held for
    the whole series - journal admission and every sandbox lifecycle.

    Two layers (WSB17-1, WSB18-4):

    * a **machine-wide named mutex** in the ``Global`` kernel namespace (Windows): one object
      for every account and session. It must be *created* by us; if it already exists (held by
      a process of any account) or cannot be opened (another account's object, access denied),
      the lock is refused - fail closed. It dies with the last handle, so it is never stale;
    * an OS byte-range lock on a file in the profile (journal admission of the same account,
      and the only layer on other platforms). The file is never deleted.

    Neither layer can stop a sandbox someone opens by hand or a non-cooperating launcher;
    those are caught only best effort (not atomically) by the empty-snapshot checks right
    before ``wsb start`` (``run_staged`` and ``WindowsSandboxLauncher.start``)."""

    def __init__(self, path: Path | None = None, mutex_name: str | None = GLOBAL_MUTEX) -> None:
        self.path = path or default_lock_path()
        self.mutex_name = mutex_name if os.name == "nt" else None
        self._fd: int | None = None
        self._mutex: int | None = None

    def __enter__(self) -> ExclusiveLock:
        if self.mutex_name is not None:
            self._mutex = _create_global_mutex(self.mutex_name)
        try:
            self._fd = self._file_lock()
        except BaseException:
            self._release_mutex()
            raise
        return self

    def _file_lock(self) -> int:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:  # pragma: no cover - the sandbox is Windows-only
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            os.close(fd)
            raise WsbError(
                f"another AIDO sandbox pilot/driver holds {self.path}; nothing started"
            ) from exc
        return fd

    def _release_mutex(self) -> None:
        handle, self._mutex = self._mutex, None
        if handle is None:
            return
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.ReleaseMutex(ctypes.c_void_p(handle))
        kernel32.CloseHandle(ctypes.c_void_p(handle))

    def __exit__(self, *exc: object) -> None:
        fd, self._fd = self._fd, None
        try:
            if fd is not None:
                try:
                    if os.name == "nt":
                        import msvcrt

                        os.lseek(fd, 0, os.SEEK_SET)
                        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass  # closing the handle releases the lock in any case
                finally:
                    os.close(fd)
        finally:
            self._release_mutex()


def _create_global_mutex(name: str) -> int:
    """Create (and own) the named mutex, or raise ``WsbError`` - never wait, never share."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    handle = kernel32.CreateMutexW(None, True, name)
    error = ctypes.get_last_error()
    if not handle:  # e.g. 5 = another account's object: someone else holds it
        raise WsbError(f"machine-wide sandbox lock {name} unavailable ({error}); nothing started")
    if error == _ERROR_ALREADY_EXISTS:  # a handle exists elsewhere: we do not own it
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        raise WsbError(f"another AIDO sandbox process holds {name}; nothing started")
    return int(handle)


class GuestProcess(Protocol):
    """The host-side ``wsb exec`` client; it ends when the guest runner ends."""

    def poll(self) -> int | None: ...
    def kill(self) -> None: ...
    def wait(self, timeout: float | None = None) -> int: ...


class Launcher(Protocol):
    def available(self) -> bool: ...
    def ids(self) -> set[str]: ...
    def any_running(self) -> bool: ...
    def start(self, staged: StagedRun, owned: set[str]) -> str: ...
    def launch_guest(self, handle: str) -> GuestProcess: ...
    def running(self, handle: str) -> bool: ...
    def stop(self, handle: str) -> None: ...


def _system32() -> Path:
    return Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"


class WindowsSandboxLauncher:
    """``wsb.exe`` only: start returns an id, stop takes exactly that id.

    Ownership: the ids listed before the start are recorded; if the start fails, its output
    carries no single new id, or that id is not listed afterwards, ``StartUnclear`` hands the
    snapshot to ``run_staged``, which treats every new id as ours and stops and verifies it.
    ``wsb list`` output is parsed strictly; anything unrecognised is an error, never "no
    sandbox" (review WSB2). Without ``wsb.exe`` the launcher is unavailable - there is no
    fallback that could stop someone else's sandbox (review WSB1)."""

    def __init__(self, system32: Path | None = None) -> None:
        self.system32 = system32 or _system32()

    @property
    def wsb(self) -> Path | None:
        candidates = [
            self.system32 / "wsb.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WindowsApps" / "wsb.exe",
        ]
        return next((c for c in candidates if c.is_file()), None)

    @property
    def exe(self) -> Path:
        return self.system32 / "WindowsSandbox.exe"

    def available(self) -> bool:
        return self.wsb is not None

    def _run(self, argv: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(  # noqa: S603 - fixed executables, argument list
                argv,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",  # undecodable output is data, never an exception
                timeout=timeout,
                check=False,
            )
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise LauncherError(f"{Path(argv[0]).name} failed: {type(exc).__name__}") from exc

    def ids(self) -> set[str]:
        """Running sandbox ids. Empty output = none; every other line must consist of one
        id and nothing else - any other format is unknown and raises (fail closed, WSB3)."""
        if self.wsb is None:
            raise LauncherError("wsb.exe is not available")
        done = self._run([str(self.wsb), "list"], 120)
        if done.returncode != 0:
            raise LauncherError(f"wsb list failed ({done.returncode})")
        found: set[str] = set()
        for line in done.stdout.splitlines():
            if not line.strip():
                continue
            match = GUID_LINE.fullmatch(line)
            if match is None:
                raise LauncherError("unrecognised wsb list output")
            found.add((match.group(1) or match.group(2)).lower())
        return found

    def _processes(self) -> bool:
        done = self._run([str(self.system32 / "tasklist.exe"), "/FO", "CSV", "/NH"], 60)
        if done.returncode != 0 or not done.stdout.strip():
            raise LauncherError("tasklist failed")
        listing = done.stdout.lower()
        return any(f'"{p.lower()}"' in listing for p in SANDBOX_PROCESSES)

    def any_running(self) -> bool:
        # Also sandboxes opened by hand (process check), not only those wsb.exe lists.
        return bool(self.ids()) or self._processes()

    def start(self, staged: StagedRun, owned: set[str]) -> str:
        """``owned`` is the caller's shared ownership set: every id ``wsb start`` reports is
        added *before* any further (interruptible) step, so cleanup can always target it
        (review WSB5)."""
        before = self.ids()
        if before:  # WSB17-1: one sandbox at a time, also against a late foreign start
            raise StartRefused(f"{len(before)} sandbox(es) already listed; nothing started")
        try:
            done = self._run([str(self.wsb), "start", "--config", staged.config_xml], 300)
        except LauncherError as exc:
            raise StartUnclear(str(exc), before) from exc
        ids = {i.lower() for i in GUID.findall(done.stdout + done.stderr)}
        owned |= ids - before
        if done.returncode != 0 or len(ids) != 1 or ids & before:
            raise StartUnclear(
                f"wsb start returned {done.returncode} with {len(ids)} ids",
                before,
                ids - before,
            )
        handle = ids.pop()
        try:
            listed = handle in self.ids()
        except LauncherError as exc:
            raise StartUnclear(f"start not confirmed: {exc}", before, {handle}) from exc
        if not listed:
            raise StartUnclear("started id is not listed", before, {handle})
        return handle

    def launch_guest(self, handle: str) -> GuestProcess:
        """Run the fixed runner command as SYSTEM in exactly our sandbox, without waiting.

        ``wsb exec`` blocks until the guest process ends; its exit code is non-zero only
        when the process could not be started (the guest's own code is just printed)."""
        if self.wsb is None:
            raise LauncherError("wsb.exe is not available")
        argv = [str(self.wsb), "exec", "--id", handle, "-c", GUEST_COMMAND, "-r", "System"]
        try:
            return subprocess.Popen(  # noqa: S603 - fixed executable and command, argument list
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, ValueError) as exc:
            raise LauncherError(f"wsb exec failed: {type(exc).__name__}") from exc

    def running(self, handle: str) -> bool:
        return handle.lower() in self.ids()

    def stop(self, handle: str) -> None:
        if self.wsb is None:
            raise LauncherError("wsb.exe is not available")
        done = self._run([str(self.wsb), "stop", "--id", handle], 120)
        if done.returncode != 0:  # a failed stop is an error, never a success (WSB10-3)
            raise LauncherError(f"wsb stop failed ({done.returncode})")


# --- one run -------------------------------------------------------------------------------


RECONCILE_QUIET = 20.0  # seconds without any of our ids before "stopped" is believed


@dataclass
class SandboxRun:
    run_id: str
    status: str  # completed, host_timeout, output_violation, invalid_result, launch_error,
    #             busy, unavailable, cancelled, stop_failed, refused, io_stalled,
    #             integrity_failed (WSB18-5: input/tools changed, nothing read);
    #             incomplete = marker seen, not yet audited/read (never a final state)
    guest: dict | None = None
    problem: str = ""
    seconds: float = 0.0
    output_bytes: int = 0
    output_files: int = 0
    stopped: bool = False
    host_min_free_mb: int | None = None
    events: list[str] = field(default_factory=list)
    # One record per reconciliation attempt (WSB9-3): queries, quiet window, timing, ids.
    stop_checks: list[dict[str, Any]] = field(default_factory=list)
    # WSB13-3: ``stopped`` covers the sandbox VM only. The host-side ``wsb exec`` client is
    # reported separately (None = none was launched), and ``cleanup_complete`` is True only
    # when both are confirmed; None = nothing was started, so nothing needed cleaning up.
    client_ended: bool | None = None
    cleanup_complete: bool | None = None
    # not_launched | unknown (launch_guest did not return) | not_created | launched | ended |
    # alive (WSB14-3); only not_launched, not_created and ended allow cleanup_complete.
    client_state: str = "not_launched"
    # WSB13-2: a call on the output did not return in time; nothing was read, stop the series.
    io_stalled: bool = False


def _host_free(path: Path) -> int:
    """Free bytes of the host volume of a host-only folder; 0 (stop) if unknown."""
    try:
        return int(shutil.disk_usage(path).free)
    except (OSError, ValueError):
        return 0


def _free_mb() -> int | None:
    if os.name != "nt":
        return None
    import ctypes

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
    return int(status.ullAvailPhys // (1024 * 1024))


def _running(launcher: Launcher, handle: str, run: SandboxRun) -> bool | None:
    """True/False, or None when the query failed (state unknown)."""
    try:
        return launcher.running(handle)
    except (LauncherError, OSError, subprocess.SubprocessError) as exc:
        run.events.append(f"status query failed: {type(exc).__name__}")
        return None


def _stop_counted(
    launcher: Launcher, handle: str, record: dict[str, Any], stopped: set[str], run: SandboxRun
) -> None:
    """One stop call with the same accounting in every branch (WSB10-3): the call is counted
    before it runs, a failure is counted and logged, a call that returned without error is
    listed in ``stopped_ids``. A returned call is not a verified stop - only the quiet window
    of successful empty listings is (``verified``)."""
    record["stop_calls"] += 1
    try:
        launcher.stop(handle)
    except (LauncherError, OSError, subprocess.SubprocessError) as exc:
        record["stop_errors"] += 1
        run.events.append(f"stop error {type(exc).__name__}")
        return
    stopped.add(handle)


def _reconcile(
    launcher: Launcher,
    before: set[str],
    settings: WsbSettings,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
    run: SandboxRun,
    known: set[str] | None = None,
) -> bool:
    """Stop every sandbox that appeared since ``before`` until successful queries show none
    for a quiet window (late, staggered ids are caught too). True only then (review WSB3).

    ``before`` is empty in practice: nothing is started while any sandbox runs.

    Every attempt leaves one record in ``run.stop_checks`` (WSB9-3): ``verified`` is True
    only on a completed quiet window; ``completed`` stays False if the attempt was cut off
    (interrupt), so a record never claims more than was observed."""
    began = clock()
    limit = max(settings.stop_timeout, RECONCILE_QUIET + 10.0)
    end = began + limit
    quiet_since: float | None = None
    stopped: set[str] = set()
    record: dict[str, Any] = {
        "verified": False,
        "completed": False,
        "quiet_window_s": RECONCILE_QUIET,
        "poll_interval_s": settings.poll_interval,
        "limit_s": limit,
        "list_queries_ok": 0,
        "list_queries_failed": 0,
        "stop_calls": 0,
        "stop_errors": 0,
        "stopped_ids": [],
        "last_listed": None,  # our ids in the last successful query; None = none succeeded
        "quiet_s": 0.0,
        "elapsed_s": 0.0,
    }
    run.stop_checks.append(record)

    def note() -> None:
        now = clock()
        record["elapsed_s"] = round(now - began, 1)
        record["quiet_s"] = round(now - quiet_since, 1) if quiet_since is not None else 0.0
        record["stopped_ids"] = sorted(stopped)

    # Shared with the caller (not a copy): ids found here survive an interrupted attempt
    # and are stopped again by the next one (review WSB5).
    owned = known if known is not None else set()
    while clock() < end:
        try:
            new = launcher.ids() - before
        except (LauncherError, OSError, subprocess.SubprocessError) as exc:
            record["list_queries_failed"] += 1
            run.events.append(f"status query failed: {type(exc).__name__}")
            quiet_since = None
            note()
            for handle in sorted(owned):  # state unknown: stop what we know is ours anyway
                _stop_counted(launcher, handle, record, stopped, run)
            note()
            sleep(settings.poll_interval)
            continue
        record["list_queries_ok"] += 1
        record["last_listed"] = sorted(new)
        owned |= new  # recorded before any (interruptible) stop
        if not new:
            quiet_since = clock() if quiet_since is None else quiet_since
            note()
            if clock() - quiet_since >= RECONCILE_QUIET:
                record["verified"] = record["completed"] = True
                run.events.append(f"stopped and verified: {sorted(stopped) or 'none'}")
                run.events.append(
                    f"stop verification: quiet {record['quiet_s']}s >= {RECONCILE_QUIET}s, "
                    f"{record['list_queries_ok']} ok / {record['list_queries_failed']} failed "
                    f"list queries, {record['elapsed_s']}s"
                )
                return True
        else:
            quiet_since = None
            note()
            for handle in sorted(new):
                _stop_counted(launcher, handle, record, stopped, run)
            note()
        sleep(settings.poll_interval)
    note()
    record["completed"] = True
    run.events.append(
        f"stop NOT verified within {limit}s: {record['list_queries_ok']} ok / "
        f"{record['list_queries_failed']} failed list queries, last listed "
        f"{record['last_listed']}"
    )
    return False


def run_staged(
    staged: StagedRun,
    *,
    launcher: Launcher,
    settings: WsbSettings,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    cancelled: Callable[[], bool] = lambda: False,
    free_mb: Callable[[], int | None] = _free_mb,
    on_result: Callable[[SandboxRun], None] | None = None,
    pre_read: Callable[[], str] | None = None,
) -> SandboxRun:
    """Start, watch, always stop what we started, then read the result as untrusted data.

    ``pre_read`` (WSB18-5) runs after the verified stop, the ended client and the passing
    final output audit, *before* the result file is opened: a non-empty answer (e.g. changed
    input or tools) ends the run as ``integrity_failed`` and nothing of the guest is read.

    ``on_result`` (evidence, WSB9-3) receives the final ``SandboxRun`` exactly once - also
    when an interrupt is re-raised after the cleanup, where no return value exists. It runs
    after the cleanup, can change nothing about it and never replaces the interrupt."""
    run = SandboxRun(staged.run_id, "launch_error")
    try:
        _run_staged(staged, run, launcher, settings, clock, sleep, cancelled, free_mb, pre_read)
    except BaseException as exc:
        if run.status == "incomplete":  # WSB14-2: never reported as a finished run
            run.status = "cancelled" if not isinstance(exc, Exception) else "launch_error"
            run.problem = f"{type(exc).__name__} after the completion marker; nothing read"
            run.guest = None
        _report(on_result, run, swallow_all=True)  # the original exception always wins
        raise
    _report(on_result, run, swallow_all=False)
    return run


def _report(
    on_result: Callable[[SandboxRun], None] | None, run: SandboxRun, *, swallow_all: bool
) -> None:
    if on_result is None:
        return
    try:
        on_result(run)
    except Exception as exc:  # noqa: BLE001 - evidence hook only; never changes the outcome
        run.events.append(f"result hook failed: {type(exc).__name__}")
    except BaseException as exc:  # noqa: BLE001 - only swallowed while another one propagates
        run.events.append(f"result hook interrupted: {type(exc).__name__}")
        if not swallow_all:
            raise


def _run_staged(
    staged: StagedRun,
    run: SandboxRun,
    launcher: Launcher,
    settings: WsbSettings,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
    cancelled: Callable[[], bool],
    free_mb: Callable[[], int | None],
    pre_read: Callable[[], str] | None = None,
) -> SandboxRun:
    if not launcher.available():
        run.status, run.problem = "unavailable", "wsb.exe (Windows Sandbox) is not installed"
        return run
    try:
        busy = launcher.any_running()
    except (LauncherError, OSError, subprocess.SubprocessError) as exc:
        run.status, run.problem = "busy", f"sandbox state unknown ({exc}); nothing started"
        return run
    if busy:
        run.status, run.problem = "busy", "another Windows Sandbox is running; not touched"
        return run
    try:
        recheck_staged(staged)
    except (WsbError, OSError) as exc:
        run.status, run.problem = "refused", str(exc)[:400]
        return run
    try:
        # Opened before the start (WSB10-2): the guest can never redirect this handle.
        watch = OutputWatch.open(staged.output_dir)
    except (WsbError, OSError) as exc:
        run.status, run.problem = "refused", f"output folder: {exc}"[:400]
        return run
    inspector = Inspector(settings.inspect_timeout)
    try:
        try:
            empty = not inspector.call(lambda: watch.usage(max_files=1)).files
        except (InspectionStalled, WsbError, OSError) as exc:
            run.status, run.problem = "refused", f"output folder: {type(exc).__name__}"
            run.io_stalled = inspector.stalled
            return run
        if not empty:
            run.status, run.problem = "refused", "output folder is not empty before the launch"
            return run
        try:
            before = launcher.ids()
        except (LauncherError, OSError, subprocess.SubprocessError) as exc:
            run.status, run.problem = "busy", f"sandbox state unknown ({exc}); nothing started"
            return run
        if before:  # WSB17-1: appeared after any_running(); never run beside it
            run.status, run.problem = "busy", "a sandbox appeared before the launch; not touched"
            return run
        return _supervise(
            staged,
            run,
            launcher,
            settings,
            clock,
            sleep,
            cancelled,
            free_mb,
            before,
            watch,
            inspector,
            pre_read,
        )
    finally:
        if inspector.stalled:  # every path, also an interrupt, before on_result (WSB14-1)
            run.io_stalled = True
            run.events.append("output folder handle left with the blocked inspection thread")
        inspector.close(watch)


def _supervise(
    staged: StagedRun,
    run: SandboxRun,
    launcher: Launcher,
    settings: WsbSettings,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
    cancelled: Callable[[], bool],
    free_mb: Callable[[], int | None],
    before: set[str],
    watch: OutputWatch,
    inspector: Inspector,
    pre_read: Callable[[], str] | None = None,
) -> SandboxRun:
    """Start, watch through ``watch`` (output entries are only opened relative to the held
    folder, as themselves, for metadata while the guest may run - nothing is followed),
    always stop, then - only after a verified stop *and* a confirmed end of the host-side
    ``wsb exec`` client - audit strictly and read.

    This thread is the watchdog (WSB13-2): from the launch on, every call on the output
    runs on ``inspector`` and is waited for at most ``settings.inspect_timeout`` real
    seconds (the pre-launch checks and opening the folder run before any sandbox exists and
    have no such bound - WSB14-6); the deadline is
    judged after every look, before a completion marker counts, so a look that returns late
    with ``done`` is still a ``host_timeout``."""
    started = clock()
    deadline = started + settings.test_timeout + settings.start_timeout
    handle: str | None = None
    guest_process: GuestProcess | None = None
    client_ended = True
    body_error: BaseException | None = None  # interrupt of the start/watch body (WSB8-4)
    known: set[str] = set()
    attempted = False
    limit = settings.output_file_limit

    def judge(state: OutputState) -> str:
        """'' to go on; otherwise the run ends here with the status set."""
        run.output_bytes, run.output_files = state.bytes, state.files
        if state.violation:
            run.status, run.problem = "output_violation", state.violation
        elif state.bytes > settings.output_limit_bytes:
            run.status, run.problem = "output_violation", f"{state.bytes} bytes"
        elif (free := _host_free(staged.run_dir)) < settings.host_free_floor_bytes:
            run.status = "output_violation"  # WSB18-3: polled guard of the host volume
            run.problem = f"host volume below its free-space floor ({free} bytes free)"
        elif clock() >= deadline:  # before the marker counts (WSB13-2)
            run.status, run.problem = "host_timeout", "no result before the host deadline"
        elif state.done:  # same look as the link check; the marker's content is never read
            # Provisional (WSB14-2): "completed" only after cleanup, audit and a valid result.
            run.status, run.problem = "incomplete", "completion marker seen; not yet read"
        else:
            return ""
        return run.status

    try:
        attempted = True  # from here on, cleanup reconciles whatever may have started
        try:
            handle = launcher.start(staged, known)
        except StartRefused as exc:  # nothing was started: nothing to stop (WSB17-1)
            attempted = False
            run.status, run.problem = "busy", str(exc)[:400]
            return run
        run.events.append(f"started {handle}")
        run.client_state = "unknown"  # from here until launch_guest returns (WSB14-3)
        try:
            guest_process = launcher.launch_guest(handle)
        except LauncherError:
            run.client_state = "not_created"  # Popen failed: no client process exists
            raise
        run.client_state = "launched"
        run.events.append("guest runner launched (wsb exec)")
        while True:
            free = free_mb()
            if free is not None:
                run.host_min_free_mb = min(free, run.host_min_free_mb or free)
            if judge(inspector.call(lambda: watch.usage(max_files=limit))):
                break
            code = guest_process.poll()
            if code not in (None, 0):
                # One more look, judged right here (WSB11-2): a violation stops, a marker that
                # appeared just now completes, anything else is the failed client.
                if not judge(inspector.call(lambda: watch.usage(max_files=limit))):
                    run.status, run.problem = "launch_error", f"wsb exec failed ({code})"
                break
            if cancelled():
                run.status, run.problem = "cancelled", "cancelled by the host"
                break
            if clock() >= deadline:
                run.status, run.problem = "host_timeout", "no result before the host deadline"
                break
            if _running(launcher, handle, run) is False:
                run.status, run.problem = "invalid_result", "sandbox ended without a result"
                break
            sleep(settings.poll_interval)
    except InspectionStalled as exc:
        run.io_stalled = True
        run.status, run.problem = "io_stalled", f"{exc}; sandbox stopped, nothing read"
    except Exception as exc:  # noqa: BLE001 - any start/watch failure: reported, then cleanup
        run.status, run.problem = "launch_error", f"{type(exc).__name__}: {exc}"[:400]
        if isinstance(exc, StartUnclear):
            known |= exc.returned
    except BaseException as exc:  # noqa: BLE001 - e.g. Ctrl+C: kept, re-raised after cleanup
        body_error = exc
        run.status, run.problem = "cancelled", f"interrupted: {type(exc).__name__}"
        run.events.append(f"interrupted in start/watch: {type(exc).__name__}")
    finally:
        # Also on KeyboardInterrupt: stop whatever appeared since the snapshot, then verify.
        # An interrupt during this bounded cleanup is deferred until it is done (WSB4); the
        # original interrupt of the body always wins over later ones (WSB8-4).
        if attempted:
            if handle is not None:
                known.add(handle)
            pending = _cleanup(launcher, before, known, handle, settings, clock, sleep, run)
            if guest_process is not None:
                # Host-side client only; the sandbox itself was stopped above (WSB7-4).
                client_pending, client_ended = _end_client(guest_process, run)  # always runs
                pending = pending or client_pending
                run.client_ended = client_ended
                run.client_state = "ended" if client_ended else "alive"
            elif run.client_state == "unknown":
                # launch_guest was left without a result (e.g. an interrupt after the process
                # was created): a client may run that nothing can reach (WSB14-3).
                client_ended = run.client_ended = False
                run.events.append("exec client launch outcome unknown")
            # WSB13-3: judged *before* any interrupt is re-raised, so on_result and every
            # caller see an incomplete cleanup on the interrupt path too.
            _settle(run, client_ended)
            run.seconds = round(clock() - started, 1)
            if body_error is not None:
                if pending is not None and pending is not body_error:
                    run.events.append(
                        f"later {type(pending).__name__} during cleanup; original kept"
                    )
                pending = body_error
            if pending is not None:
                raise pending
        run.seconds = round(clock() - started, 1)
        if body_error is not None:
            raise body_error
    if attempted and not run.cleanup_complete:
        return run  # stop_failed, set by _settle: nothing is read
    if run.status == "incomplete":
        # The guest is verified as stopped: a last look at everything it left, every entry
        # opened only as itself, before the one result file is read - both bounded too.
        try:
            final = inspector.call(
                lambda: watch.final_audit(max_files=limit, max_bytes=settings.output_limit_bytes)
            )
        except InspectionStalled as exc:
            run.io_stalled = True
            run.status, run.problem = "io_stalled", f"{exc} after the stop; nothing read"
            return run
        except (WsbError, OSError) as exc:
            final = OutputState(0, 0, f"output not inspectable: {type(exc).__name__}")
        run.output_bytes, run.output_files = final.bytes, final.files
        if final.violation or not final.done:
            run.status = "output_violation"
            run.problem = final.violation or "completion marker gone after the stop"
            return run
        if pre_read is not None:  # WSB18-5: integrity before the result is even opened
            try:
                broken = pre_read()
            except Exception as exc:  # noqa: BLE001 - a failing check is a failed check
                broken = f"integrity check failed: {type(exc).__name__}"
            if broken:
                run.status, run.problem = "integrity_failed", f"{broken}"[:400]
                return run
        try:
            guest, problem = inspector.call(
                lambda: watch.read_result(staged.run_id, settings.result_limit_bytes)
            )
        except InspectionStalled as exc:
            run.io_stalled = True
            run.status, run.problem = "io_stalled", f"{exc} while reading; nothing used"
            return run
        if guest is None:
            run.status, run.problem = "invalid_result", problem
        else:
            run.guest = guest
            run.status, run.problem = "completed", ""
    return run


def _settle(run: SandboxRun, client_ended: bool) -> None:
    """``cleanup_complete`` = sandbox verified as stopped *and* host-side client confirmed as
    ended (WSB13-3). Otherwise the run is ``stop_failed`` - whatever it was before, which is
    kept in ``problem`` and the events; nothing is read and no further run may start."""
    run.cleanup_complete = run.stopped and client_ended
    if run.cleanup_complete:
        return
    missing = []
    if not client_ended:
        run.events.append("WARNING: the wsb exec client could not be confirmed as ended")
        missing.append("exec client may still run")
    if not run.stopped:
        run.events.append("WARNING: sandbox not verified as stopped (or ownership unknown)")
        missing.append("sandbox may still run")
    before = f"{run.status}: {run.problem}" if run.problem else run.status
    run.events.append(f"status before the incomplete cleanup: {before}"[:400])
    run.status = "stop_failed"
    run.problem = f"{'; '.join(missing)}; result not read (was {before})"[:400]


def _cleanup(
    launcher: Launcher,
    before: set[str],
    known: set[str],
    handle: str | None,
    settings: WsbSettings,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
    run: SandboxRun,
) -> BaseException | None:
    """Grace period, then reconciliation; interrupts are recorded and returned, not raised,
    so that termination is always attempted and verified first (bounded: three tries)."""
    pending: BaseException | None = None
    if handle is not None:
        try:
            _grace(launcher, handle, settings, clock, sleep, run)
        except BaseException as exc:  # noqa: BLE001 - deferred until the sandbox is stopped
            pending = exc
            run.events.append(f"interrupted during grace: {type(exc).__name__}")
    run.stopped = False
    for _ in range(3):
        try:
            run.stopped = _reconcile(launcher, before, settings, clock, sleep, run, known)
            break
        except BaseException as exc:  # noqa: BLE001 - deferred until the sandbox is stopped
            pending = pending or exc
            run.events.append(f"interrupted during cleanup: {type(exc).__name__}")
    return pending


CLIENT_WAIT = 10.0  # seconds to reap the ``wsb exec`` client after the kill


def _end_client(process: GuestProcess, run: SandboxRun) -> tuple[BaseException | None, bool]:
    """Bounded: kill and reap the host-side ``wsb exec`` client. Returns (deferred interrupt,
    ended). Failures are recorded, never raised; an interrupt is returned so the caller
    re-raises it only after the finished cleanup (WSB7-4). ``ended`` is True only when the
    client was confirmed as exited - otherwise the run is reported as ``stop_failed``."""
    pending: BaseException | None = None
    try:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=CLIENT_WAIT)
    except Exception as exc:  # noqa: BLE001 - the VM is stopped; only report the client
        run.events.append(f"exec client cleanup failed: {type(exc).__name__}")
    except BaseException as exc:  # noqa: BLE001 - deferred to the caller
        run.events.append(f"interrupted during exec client cleanup: {type(exc).__name__}")
        pending = exc
    try:
        ended = process.poll() is not None
    except BaseException as exc:  # noqa: BLE001 - unknown state; an interrupt is deferred
        run.events.append(f"exec client state unknown: {type(exc).__name__}")
        ended = False
        if not isinstance(exc, Exception):
            pending = pending or exc
    return pending, ended


def _grace(
    launcher: Launcher,
    handle: str,
    settings: WsbSettings,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
    run: SandboxRun,
) -> None:
    """Give a guest that is shutting itself down a short moment before stopping it."""
    grace = clock() + min(20.0, settings.stop_timeout / 3)
    while clock() < grace and _running(launcher, handle, run) is True:
        sleep(settings.poll_interval)
