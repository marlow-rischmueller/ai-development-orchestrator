# ruff: noqa: S101, S603 - evidence script: fixed subst.exe argument lists, asserts as guards
"""WSB10 Windows path checks, stages A (offline) and B (temporary SUBST). No sandbox start.

Approved 02.11.2026 (user order for the WSB10 cycle). Every check runs the real code from
``src`` against the real Windows answers; file-system calls of the code are recorded and
must never reach a refused location. Only folders created here (below ``<out>``) are used;
no private data, no network share, no mapped drive is queried or opened. Stage B creates
exactly one SUBST letter on a letter that is unassigned before, pointing into ``<out>``,
removes it again and verifies the removal; if that fails, the script exits 3.

Usage: python wsb10_path_checks.py <empty folder below Projects\\AIDO-Reviews>
Writes ``<out>/path-checks.json`` (machine output) and prints one line per check.
"""

from __future__ import annotations

import builtins
import ctypes
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from aido.sandbox import wsb, wsb_pilot
from aido.sandbox.wsb import WsbError

OUT = Path(sys.argv[1]).resolve()
ALLOWED_PARENT = Path(r"C:\Users\Darts\Projects\AIDO-Reviews")
assert ALLOWED_PARENT in OUT.parents, OUT
OUT.mkdir(parents=True, exist_ok=True)
assert not any(OUT.iterdir()), "output folder must be empty"
SUBST = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "subst.exe"
calls: list[tuple[str, str]] = []
results: list[dict[str, Any]] = []


def record(api: str, path: object) -> None:
    if isinstance(path, (str, os.PathLike)):
        calls.append((api, os.fspath(path)))


def install_recorder() -> None:
    real_stat, real_lstat, real_open, real_scandir = os.stat, os.lstat, os.open, os.scandir
    real_realpath, real_readlink, real_bopen = os.path.realpath, os.readlink, builtins.open

    def wrap(name, real):
        def call(path, *args, **kwargs):
            record(name, path)
            return real(path, *args, **kwargs)

        return call

    os.stat, os.lstat, os.open = (
        wrap("stat", real_stat),
        wrap("lstat", real_lstat),
        wrap("open", real_open),
    )
    os.scandir, os.readlink = wrap("scandir", real_scandir), wrap("readlink", real_readlink)
    os.path.realpath, builtins.open = wrap("realpath", real_realpath), wrap("bopen", real_bopen)
    kernel = wsb._k32()

    class Proxy:
        def __getattr__(self, name):
            return getattr(kernel, name)

        def FindFirstFileExW(self, path, *args):  # noqa: N802
            record("find", path)
            return kernel.FindFirstFileExW(path, *args)

        def CreateFileW(self, path, *args):  # noqa: N802
            record("create", path)
            return kernel.CreateFileW(path, *args)

    proxy = Proxy()
    wsb._k32 = lambda: proxy  # type: ignore[assignment]


def touched(prefixes: list[str]) -> list[tuple[str, str]]:
    wanted = [os.path.normcase(p) for p in prefixes]
    return [c for c in calls if any(os.path.normcase(c[1]).startswith(w) for w in wanted)]


def check(name: str, action, *, expect: str, untouched: list[str] = ()) -> None:
    calls.clear()
    try:
        value = action()
        outcome, detail = "accepted", str(value)
    except WsbError as exc:
        outcome, detail = "refused", str(exc)
    hits = touched(list(untouched))
    ok = outcome == expect and not hits
    results.append(
        {
            "check": name,
            "expected": expect,
            "outcome": outcome,
            "detail": detail[:300],
            "calls_to_refused_locations": hits,
            "ok": ok,
        }
    )
    print(("ok  " if ok else "FAIL"), name, outcome, detail[:120], flush=True)


def drive_type(letter: str) -> int:
    return int(ctypes.windll.kernel32.GetDriveTypeW(letter + "\\"))


def junction(link: Path, target: Path) -> None:
    import _winapi

    _winapi.CreateJunction(str(target), str(link))


def subst_listing() -> str:
    done = subprocess.run([str(SUBST)], capture_output=True, text=True, timeout=30, check=False)
    return done.stdout.strip()


def main() -> int:
    install_recorder()
    env = {k: os.environ[k] for k in ("USERPROFILE", "APPDATA", "LOCALAPPDATA")}
    root = wsb_pilot.default_root()
    real_root = os.path.abspath(root)
    lab = OUT / "lab"
    (lab / "pilot" / "tools").mkdir(parents=True)
    (lab / "elsewhere" / "child").mkdir(parents=True)

    # --- stage A ------------------------------------------------------------------------
    facts = wsb.drive_facts("C:")
    results.append(
        {
            "check": "drive_facts C:",
            "facts": [facts.kind, list(facts.targets), facts.volume is not None],
            "ok": facts.kind == 3,
        }
    )
    check(
        "A1 default pilot root accepted",
        lambda: wsb.check_pilot_root(root, forbidden=[wsb_pilot.REPO]),
        expect="accepted",
    )
    check(
        "A2 lab pilot root accepted",
        lambda: wsb.check_pilot_root(lab / "pilot", env=env),
        expect="accepted",
    )
    free = [f"{c}:" for c in "QRSTUVWXYMNOPJKL" if drive_type(f"{c}:") == 1]
    letter = free[0]
    check(
        f"A3 unassigned letter {letter} refused",
        lambda: wsb.check_pilot_root(Path(letter + "\\pilot"), env=env),
        expect="refused",
        untouched=[letter],
    )
    share_spellings = [
        "\\\\localhost\\C$" + real_root[2:],
        "//localhost/C$" + real_root[2:].replace("\\", "/"),
        "\\/localhost\\C$" + real_root[2:],
        "\\\\127.0.0.1\\C$" + real_root[2:],
        "\\\\?\\UNC\\localhost\\C$" + real_root[2:],
        "\\\\.\\C:" + real_root[2:],
        "\\\\?\\" + real_root,
    ]
    for i, spelled in enumerate(share_spellings):
        check(
            f"A4.{i} share/device spelling refused untouched: {spelled[:24]}",
            lambda s=spelled: wsb.check_pilot_root(Path(s), env=env),
            expect="refused",
            untouched=["\\\\", "//", "\\/"],
        )
        check(
            f"A5.{i} canonical refuses it untouched",
            lambda s=spelled: wsb.canonical(s),
            expect="refused",
            untouched=["\\\\", "//", "\\/"],
        )
    junction(lab / "jroot", lab / "pilot")
    check(
        "A6 pilot root through a junction refused, nothing behind it touched",
        lambda: wsb.check_chain(lab / "jroot" / "tools" / "x"),
        expect="refused",
        untouched=[str(lab / "jroot") + "\\", str(lab / "pilot" / "tools")],
    )
    junction(lab / "jprot", lab / "pilot" / "tools")
    check(
        "A7 protected folder junctioned into the pilot root refused (identity)",
        lambda: wsb.check_pilot_root(lab / "pilot", env={**env, "APPDATA": str(lab / "jprot")}),
        expect="refused",
    )
    check(
        "A8 case variant of the lab root accepted as the same folder",
        lambda: (
            wsb.same_location(str(lab / "pilot").upper(), lab / "pilot")
            or (_ for _ in ()).throw(WsbError("not same"))
        ),
        expect="accepted",
    )
    check(
        "A9 mixed separators and .. normalised, then accepted",
        lambda: wsb.check_pilot_root(Path(str(lab / "pilot" / "tools") + "/../"), env=env),
        expect="accepted",
    )

    # --- stage B: temporary SUBST --------------------------------------------------------
    before = subst_listing()
    free = [f"{c}:" for c in "QRSTUVWXYMNOPJKL" if drive_type(f"{c}:") == 1]
    letter = free[-1]
    target = lab / "subst-target"
    (target / "pilot" / "tools").mkdir(parents=True)
    stage_b: dict[str, Any] = {
        "letter": letter,
        "subst_before": before,
        "letter_type_before": drive_type(letter),
    }
    created = subprocess.run(
        [str(SUBST), letter, str(target)], capture_output=True, text=True, timeout=30, check=False
    )
    stage_b["create_exit"] = created.returncode
    try:
        if created.returncode == 0:
            sf = wsb.drive_facts(letter)
            stage_b["facts"] = [sf.kind, list(sf.targets), sf.volume]
            check(
                f"B1 SUBST {letter} pilot root refused",
                lambda: wsb.check_pilot_root(Path(letter + "\\pilot"), env=env),
                expect="refused",
                untouched=[letter],
            )
            check(
                f"B2 local_fixed_path on {letter} refused",
                lambda: wsb.local_fixed_path(letter + "\\pilot"),
                expect="refused",
                untouched=[letter],
            )
            check(
                f"B3 check_chain on {letter} refused",
                lambda: wsb.check_chain(letter + "\\pilot\\tools"),
                expect="refused",
                untouched=[letter],
            )
            check(
                f"B4 canonical on {letter} refused",
                lambda: wsb.canonical(letter + "\\pilot"),
                expect="refused",
                untouched=[letter],
            )
    finally:
        removed = subprocess.run(
            [str(SUBST), letter, "/D"], capture_output=True, text=True, timeout=30, check=False
        )
        stage_b["remove_exit"] = removed.returncode
        stage_b["subst_after"] = subst_listing()
        stage_b["letter_type_after"] = drive_type(letter)
    stage_b["restored"] = stage_b["subst_after"] == before and stage_b["letter_type_after"] == 1
    report = {
        "results": results,
        "stage_b": stage_b,
        "all_ok": all(r["ok"] for r in results)
        and stage_b["restored"]
        and stage_b["create_exit"] == 0,
    }
    (OUT / "path-checks.json").write_text(json.dumps(report, indent=2), "utf-8")
    print("stage B:", {k: stage_b[k] for k in ("letter", "create_exit", "remove_exit", "restored")})
    print("all_ok:", report["all_ok"])
    if not stage_b["restored"]:
        return 3
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    if True:
        sys.exit(main())
