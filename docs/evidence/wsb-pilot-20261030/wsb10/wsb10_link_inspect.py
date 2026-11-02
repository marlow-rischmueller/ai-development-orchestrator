"""After a ``link-probe`` run: what the guest left in its output folder - nothing followed.

Runs only when the pilot report shows the run verified as stopped and ``wsb list`` is empty
now. Lists the output folder through a no-follow handle (``OutputWatch``), records each
entry's attributes and reparse tag, reads link targets with ``os.readlink`` (reads the
reparse data of the link itself, never its target) and counts the streams of plain files
through handles opened with ``FILE_FLAG_OPEN_REPARSE_POINT``. ``attempts.json`` (written by
the guest, untrusted) is read only as a plain, bounded, non-reparse file.

Usage: python wsb10_link_inspect.py <report.json of the link-probe run> <out json>
"""

from __future__ import annotations

import json
import os
import struct
import sys
from pathlib import Path
from typing import Any

from aido.sandbox import wsb, wsb_pilot


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    (case,) = [c for c in report["cases"] if c["case"] == "link-probe"]
    run = case["run"]
    out: dict[str, Any] = {
        "report": sys.argv[1],
        "run_status": run["status"],
        "problem": run["problem"],
        "stopped": run["stopped"],
    }
    if run["stopped"] is not True or not run["stop_checks"][-1]["verified"]:
        out["halted"] = "run not verified as stopped - output not inspected"
        Path(sys.argv[2]).write_text(json.dumps(out, indent=2), "utf-8")
        return 3
    listed = wsb.WindowsSandboxLauncher().ids()
    out["wsb_list_now"] = sorted(listed)
    if listed:
        out["halted"] = "a sandbox is listed - output not inspected"
        Path(sys.argv[2]).write_text(json.dumps(out, indent=2), "utf-8")
        return 3
    root = wsb_pilot.default_root()
    folder = root / "runs" / f"{report['stamp']}-link-probe" / "out"
    entries = []
    with wsb.OutputWatch.open(folder) as watch:
        for name, attributes, size in watch._entries(64):
            entry: dict[str, Any] = {"name": name, "attributes": hex(attributes), "size": size}
            if attributes & wsb._REPARSE:
                facts = wsb.entry_facts(folder / name)
                entry["reparse_tag"] = hex(facts.reparse_tag) if facts else None
                try:
                    entry["link_target"] = os.readlink(folder / name)  # never followed
                except OSError as exc:
                    entry["link_target"] = f"unreadable {type(exc).__name__}"
            elif not attributes & wsb._DIRECTORY:
                handle = wsb._open_nofollow(folder / name, wsb.FILE_READ_ATTRIBUTES)
                try:
                    standard = wsb._handle_info(handle, wsb._INFO_STANDARD, 24)
                    streams_raw = wsb._handle_info(handle, wsb._INFO_STREAMS, 64 * 1024)
                finally:
                    wsb._close_handle(handle)
                entry["links"] = struct.unpack_from("<I", standard, 16)[0]
                streams, offset = [], 0
                while True:
                    step, name_bytes, length, _ = struct.unpack_from("<IIqq", streams_raw, offset)
                    stream = streams_raw[offset + 24 : offset + 24 + name_bytes].decode("utf-16-le")
                    streams.append([stream, length])
                    if step == 0:
                        break
                    offset += step
                entry["streams"] = streams
            entries.append(entry)
    out["entries"] = entries
    attempts = folder / "attempts.json"
    try:
        fd = wsb.open_regular_nofollow(attempts)
        with os.fdopen(fd, "rb") as handle:
            raw = handle.read(4097)
        out["guest_attempts_untrusted"] = json.loads(raw[:4096].decode("utf-8"))
    except (OSError, wsb.WsbError, ValueError) as exc:
        out["guest_attempts_untrusted"] = f"not read: {type(exc).__name__}"
    Path(sys.argv[2]).write_text(json.dumps(out, indent=2), "utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
