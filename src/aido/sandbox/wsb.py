"""Windows Sandbox as a disposable test backend (pilot, 30.10.2026).

One run = one fresh Windows Sandbox VM. The host stages a *copy* of the test project and a
small guest runner into a per-run input folder, maps it read-only together with a
read-only offline Python/pytest folder, and maps one empty per-run output folder writable.
The guest copies the project to its own disk, runs pytest with a timeout, writes a bounded
``result.json`` and shuts down. The host waits with its own hard timeout, watches the output
folder, always stops the VM it started and reads ``result.json`` - as untrusted data, and
only after the VM is verified to be stopped.

Hard rules enforced here (see docs/WINDOWS_SANDBOX_PILOT.md):

- networking, vGPU, clipboard, audio/video input and printer redirection disabled,
  protected client enabled, memory fixed (default 4 GB);
- only folders strictly inside the dedicated pilot root are mapped; the root must be a
  local path outside the repository, AIDO's config/data directories, private profile
  folders and network drives; no reparse point on the path to, or inside, a mapped folder
  (checked when staging and again right before the launch);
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
import json
import os
import re
import stat
import subprocess
import time
from collections.abc import Callable, Iterable, Sequence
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
    output_limit_bytes: int = 16 * 1024 * 1024
    output_file_limit: int = 20  # top-level regular files only; no folders allowed
    result_limit_bytes: int = 256 * 1024
    stage_limit_bytes: int = 64 * 1024 * 1024
    stage_file_limit: int = 5000  # files and folders together

    def __post_init__(self) -> None:
        # The user approved 4 GB; any other size needs a separate, explicit approval (WSB7-2).
        if type(self.memory_mb) is not int or self.memory_mb != APPROVED_MEMORY_MB:
            raise WsbError(f"memory_mb must be {APPROVED_MEMORY_MB} (approved size)")


# --- paths ---------------------------------------------------------------------------------


def _is_reparse(path: Path) -> bool:
    info = os.lstat(path)
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _inside(child: Path, parent: Path) -> bool:
    return child == parent or parent in child.parents


# --- filesystem identity (WSB8-2) ----------------------------------------------------------
# Spelling is not identity on Windows: case, 8.3 short names (``DOCUME~1``), ``..``,
# separators and links can name the same folder. Protected-folder and layout checks compare
# canonical long paths *and* the file ids of every existing ancestor; anything that cannot be
# resolved is refused.

_DEVICE_PREFIXES = ("\\\\?\\", "\\\\.\\", "//?/", "//./", "\\??\\")


def canonical(path: str | Path) -> Path:
    """Absolute long-name path with existing links and 8.3 aliases resolved."""
    raw = str(path)
    if raw.startswith(_DEVICE_PREFIXES):
        raise WsbError(f"device or extended-length paths are refused: {raw}")
    try:
        real = os.path.realpath(os.path.abspath(raw))
    except (OSError, ValueError) as exc:
        raise WsbError(f"path identity cannot be resolved: {raw} ({type(exc).__name__})") from exc
    if real.startswith(_DEVICE_PREFIXES):
        raise WsbError(f"path resolves to a device or extended-length form: {raw}")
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


def local_fixed_path(path: str | Path, what: str = "path") -> Path:
    """Canonical path on a local fixed volume - judged before and after resolving (WSB9-1).

    UNC and device spellings are refused as typed, after ``abspath`` and after resolving; the
    spelled drive letter is checked before the path is resolved, so a mapped network drive is
    never touched; the resolved path must stay on that letter."""
    raw = str(path)
    if raw.startswith(_DEVICE_PREFIXES):
        raise WsbError(f"{what} must not be a device or extended-length path")
    if _is_unc(raw):
        raise WsbError(f"{what} must not be a network (UNC) path")
    spelled = os.path.abspath(raw)
    if spelled.startswith(_DEVICE_PREFIXES) or _is_unc(spelled):
        raise WsbError(f"{what} must not be a network (UNC) or device path")
    spelled_drive = PureWindowsPath(spelled).drive
    check_local_drive(spelled_drive, what)
    resolved = canonical(spelled)
    text = str(resolved)
    if _is_unc(text):
        raise WsbError(f"{what} resolves to a network (UNC) path")
    resolved_drive = PureWindowsPath(text).drive
    if resolved_drive.upper() != spelled_drive.upper():
        raise WsbError(f"{what} resolves to another drive ({resolved_drive or 'none'})")
    return resolved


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


def check_chain(path: Path) -> None:
    """No existing component from the drive root down to ``path`` is a link or junction."""
    probe = Path(os.path.abspath(path))
    while True:
        if os.path.lexists(probe) and _is_reparse(probe):
            raise WsbError(f"path contains a link or junction: {probe}")
        if probe.parent == probe:
            return
        probe = probe.parent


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


def _copy_file_bounded(source: Path, target: Path, budget: int) -> int:
    """Copy one regular file without following links; reads at most ``budget`` + 1 bytes."""
    before = os.lstat(source)
    attributes = getattr(before, "st_file_attributes", 0)
    if not stat.S_ISREG(before.st_mode) or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise WsbError(f"not a regular file: {source}")
    fd = os.open(source, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    try:
        after = os.fstat(fd)
        if (after.st_ino, after.st_dev) != (before.st_ino, before.st_dev):
            raise WsbError(f"file replaced while copying: {source}")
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
    """Copy regular files and folders only; links, junctions and devices abort the copy.

    Files are read through checked handles with a byte budget; folders count towards
    ``max_files``. The finished copy is verified again (review WSB1)."""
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
    shares = [p for p in (allowed_root, input_dir, tools_dir, output_dir) if _is_unc(str(p))]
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
    for want_host, _, _ in expected:
        host = Path(os.path.abspath(want_host))
        try:
            check_chain(host)
            if not is_within(host, allowed_root) or same_location(host, allowed_root):
                problems.append(f"mapped folder outside the pilot root: {host}")
        except WsbError as exc:
            problems.append(str(exc))
    # Fixed layout by identity (WSB8-2): <root>\tools and <root>\runs\<id>\in|out.
    run_dir = Path(os.path.abspath(output_dir)).parent
    if not (
        Path(os.path.abspath(input_dir)).name == "in"
        and Path(os.path.abspath(output_dir)).name == "out"
        and _same_path(str(run_dir), Path(os.path.abspath(input_dir)).parent)
        and _same_path(str(run_dir.parent), Path(allowed_root) / "runs")
    ):
        problems.append("input and output are not <root>\\runs\\<id>\\in and \\out")
    if not _same_path(str(tools_dir), Path(allowed_root) / "tools"):
        problems.append("tools folder is not <root>\\tools")
    if _same_path(str(input_dir), output_dir) or _same_path(str(tools_dir), output_dir):
        problems.append("the writable output folder is also mapped read-only")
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
) -> StagedRun:
    """Fresh per-run folders below ``root/runs``; the project is copied, never mapped."""
    forbidden = tuple(Path(os.path.abspath(f)) for f in forbidden)
    root = check_pilot_root(root, forbidden=forbidden)
    if not RUN_ID.match(run_id):
        raise WsbError("run id must be lowercase letters, digits and dashes")
    # WSB9-1: the tools folder by its own spelling too (a share of the same folder could
    # match by file identity); the drive is judged before the folder is touched.
    resolved_tools = local_fixed_path(tools_dir, "tools folder")
    check_chain(Path(os.path.abspath(tools_dir)))
    tools_dir = resolved_tools
    # Fixed layout at the public boundary (WSB8-2): the tools are exactly <root>\tools.
    if not same_location(tools_dir, root / "tools") or not tools_dir.is_dir():
        raise WsbError("tools folder must be the plain folder <pilot root>\\tools")
    limits = (settings.stage_file_limit * 4, settings.stage_limit_bytes * 4)
    verify_tree(tools_dir, max_entries=limits[0], max_bytes=limits[1])
    for arg in pytest_args:
        if not PYTEST_ARGS.match(arg):
            raise WsbError(f"pytest argument refused: {arg!r}")
    runs = root / "runs"
    runs.mkdir(exist_ok=True)
    check_chain(runs)
    run_dir = runs / run_id
    try:
        run_dir.mkdir()
    except FileExistsError as exc:
        raise WsbError(f"run folder already exists: {run_dir}") from exc
    check_chain(run_dir)
    input_dir, output_dir = run_dir / "in", run_dir / "out"
    input_dir.mkdir()
    output_dir.mkdir()
    copy_tree_safe(
        project,
        input_dir / "project",
        max_bytes=settings.stage_limit_bytes,
        max_files=settings.stage_file_limit,
    )
    runner = Path(__file__).with_name(GUEST_RUNNER)
    _copy_file_bounded(runner, input_dir / GUEST_RUNNER, 1024 * 1024)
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
    )


def recheck_staged(staged: StagedRun) -> None:
    """Right before the launch: root and drive identity, chains, trees and the configuration
    audit once more (a drive letter can be remapped between staging and launch, WSB9-1)."""
    root = check_pilot_root(staged.root, forbidden=staged.forbidden)
    if not same_location(root, staged.root):
        raise WsbError("pilot root changed its identity since staging")
    for folder in (staged.input_dir, staged.tools_dir, staged.output_dir):
        local_fixed_path(folder, "mapped folder")
    problems = audit_config(
        staged.config_xml,
        allowed_root=staged.root,
        input_dir=staged.input_dir,
        tools_dir=staged.tools_dir,
        output_dir=staged.output_dir,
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


def output_usage(output_dir: Path, *, max_files: int) -> OutputState:
    """Look at the writable folder without recursion or following anything.

    Only regular files at the top level are allowed; any folder, link or junction is a
    violation, and counting stops after ``max_files`` + 1 entries (review WSB1)."""
    if _is_reparse(output_dir):
        return OutputState(0, 0, "output folder became a link")
    total = files = 0
    with os.scandir(output_dir) as items:
        for item in items:
            files += 1
            if files > max_files:
                return OutputState(total, files, f"more than {max_files} entries")
            info = item.stat(follow_symlinks=False)
            attributes = getattr(info, "st_file_attributes", 0)
            if stat.S_ISLNK(info.st_mode) or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                return OutputState(total, files, "link or junction in the output")
            if not stat.S_ISREG(info.st_mode):
                return OutputState(total, files, "folder or special file in the output")
            total += info.st_size
    return OutputState(total, files, "")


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


def read_guest_result(output_dir: Path, run_id: str, limit: int) -> tuple[dict | None, str]:
    """Read ``result.json`` as untrusted data. Returns (result, problem); problem is ''.

    Every malformed input becomes a problem string, never an exception (review WSB1)."""
    path = output_dir / RESULT_FILE
    try:
        before = os.lstat(path)
    except FileNotFoundError:
        return None, "no result file"
    except OSError as exc:
        return None, f"result not readable: {type(exc).__name__}"
    if _is_reparse(path) or not stat.S_ISREG(before.st_mode):
        return None, "result is not a regular file"
    if before.st_size > limit:
        return None, "result file too large"
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    except OSError as exc:
        return None, f"result not readable: {type(exc).__name__}"
    try:
        after = os.fstat(fd)
        if (after.st_ino, after.st_dev) != (before.st_ino, before.st_dev):
            return None, "result file changed while opening"
        raw = os.read(fd, limit + 1)
    finally:
        os.close(fd)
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
        self._run([str(self.wsb), "stop", "--id", handle], 120)


# --- one run -------------------------------------------------------------------------------


RECONCILE_QUIET = 20.0  # seconds without any of our ids before "stopped" is believed


@dataclass
class SandboxRun:
    run_id: str
    status: str  # completed, host_timeout, output_violation, invalid_result, launch_error,
    #             busy, unavailable, cancelled, stop_failed, refused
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
                with contextlib.suppress(LauncherError, OSError, subprocess.SubprocessError):
                    record["stop_calls"] += 1
                    launcher.stop(handle)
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
                try:
                    record["stop_calls"] += 1
                    launcher.stop(handle)
                    stopped.add(handle)
                except (LauncherError, OSError, subprocess.SubprocessError) as exc:
                    record["stop_errors"] += 1
                    run.events.append(f"stop error {type(exc).__name__}")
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
) -> SandboxRun:
    """Start, watch, always stop what we started, then read the result as untrusted data.

    ``on_result`` (evidence, WSB9-3) receives the final ``SandboxRun`` exactly once - also
    when an interrupt is re-raised after the cleanup, where no return value exists. It runs
    after the cleanup, can change nothing about it and never replaces the interrupt."""
    run = SandboxRun(staged.run_id, "launch_error")
    try:
        _run_staged(staged, run, launcher, settings, clock, sleep, cancelled, free_mb)
    except BaseException:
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
        before = launcher.ids()
    except (LauncherError, OSError, subprocess.SubprocessError) as exc:
        run.status, run.problem = "busy", f"sandbox state unknown ({exc}); nothing started"
        return run
    started = clock()
    deadline = started + settings.test_timeout + settings.start_timeout
    handle: str | None = None
    guest_process: GuestProcess | None = None
    client_ended = True
    body_error: BaseException | None = None  # interrupt of the start/watch body (WSB8-4)
    known: set[str] = set()
    attempted = False
    try:
        attempted = True  # from here on, cleanup reconciles whatever may have started
        handle = launcher.start(staged, known)
        run.events.append(f"started {handle}")
        guest_process = launcher.launch_guest(handle)
        run.events.append("guest runner launched (wsb exec)")
        while True:
            free = free_mb()
            if free is not None:
                run.host_min_free_mb = min(free, run.host_min_free_mb or free)
            state = output_usage(staged.output_dir, max_files=settings.output_file_limit)
            run.output_bytes, run.output_files = state.bytes, state.files
            if state.violation:
                run.status, run.problem = "output_violation", state.violation
                break
            if state.bytes > settings.output_limit_bytes:
                run.status, run.problem = "output_violation", f"{state.bytes} bytes"
                break
            if (staged.output_dir / DONE_FILE).exists():
                run.status = "completed"
                break
            code = guest_process.poll()
            if code not in (None, 0):
                if (staged.output_dir / DONE_FILE).exists():  # finished just now
                    continue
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
    if attempted and not client_ended:
        run.events.append("WARNING: the wsb exec client could not be confirmed as ended")
        run.status, run.problem = "stop_failed", "exec client may still run; result not read"
        return run
    if attempted and not run.stopped:
        run.events.append("WARNING: sandbox not verified as stopped (or ownership unknown)")
        run.status, run.problem = "stop_failed", "sandbox may still run; result not read"
        return run
    if run.status == "completed":
        guest, problem = read_guest_result(
            staged.output_dir, staged.run_id, settings.result_limit_bytes
        )
        if guest is None:
            run.status, run.problem = "invalid_result", problem
        else:
            run.guest = guest
    return run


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
