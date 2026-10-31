"""One-off live diagnosis of wsb.exe behaviour (synthetic, no project code in the guest).

Same restrictive settings as the pilot; guest commands are fixed `cmd /c echo`.
Always stops the sandbox it started.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

WSB = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WindowsApps" / "wsb.exe"
ROOT = Path(os.environ["LOCALAPPDATA"]) / "AIDO-WSB-Pilot" / "diag" / time.strftime("%Y%m%d-%H%M%S")
LOG: list[dict] = []


def run(*args: str, timeout: float = 120) -> subprocess.CompletedProcess:
    t = time.monotonic()
    done = subprocess.run(
        [str(WSB), *args], capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=timeout, check=False,
    )
    LOG.append({"argv": list(args[:1]) + [a if len(a) < 200 else "<config>" for a in args[1:]],
                "rc": done.returncode, "stdout": done.stdout, "stderr": done.stderr,
                "seconds": round(time.monotonic() - t, 1)})
    print(json.dumps(LOG[-1], ensure_ascii=False), flush=True)
    return done


def wait_for(path: Path, seconds: float) -> float | None:
    t = time.monotonic()
    while time.monotonic() - t < seconds:
        if path.exists():
            return round(time.monotonic() - t, 1)
        time.sleep(2)
    return None


def main() -> int:
    inp, out = ROOT / "in", ROOT / "out"
    inp.mkdir(parents=True)
    out.mkdir()
    (inp / "marker.txt").write_text("diag", "utf-8")
    config = f"""<Configuration>
  <VGpu>Disable</VGpu>
  <Networking>Disable</Networking>
  <AudioInput>Disable</AudioInput>
  <VideoInput>Disable</VideoInput>
  <ProtectedClient>Enable</ProtectedClient>
  <PrinterRedirection>Disable</PrinterRedirection>
  <ClipboardRedirection>Disable</ClipboardRedirection>
  <MemoryInMB>4096</MemoryInMB>
  <MappedFolders>
    <MappedFolder><HostFolder>{inp}</HostFolder><SandboxFolder>C:\\aido\\in</SandboxFolder><ReadOnly>true</ReadOnly></MappedFolder>
    <MappedFolder><HostFolder>{out}</HostFolder><SandboxFolder>C:\\aido\\out</SandboxFolder><ReadOnly>false</ReadOnly></MappedFolder>
  </MappedFolders>
  <LogonCommand><Command>cmd.exe /c echo logon&gt;C:\\aido\\out\\logon.txt</Command></LogonCommand>
</Configuration>"""
    before = run("list", "--raw")
    if json.loads(before.stdout).get("WindowsSandboxEnvironments"):
        print("a sandbox is already running; abort")
        return 2
    sid = None
    try:
        started = run("start", "--config", config, timeout=300)
        import re
        m = re.findall(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", started.stdout.lower())
        sid = m[0] if len(m) == 1 else None
        listed = run("list", "--raw")
        run("list")
        if sid is None:
            envs = json.loads(listed.stdout).get("WindowsSandboxEnvironments") or []
            if len(envs) == 1:
                sid = envs[0].get("Id")
        print("id:", sid, flush=True)
        if sid:
            t0 = time.monotonic()
            for attempt in range(60):
                d = run("exec", "--id", sid, "-c",
                        r"cmd.exe /c ping -n 16 127.0.0.1 >nul & whoami>C:\aido\out\exec.txt",
                        "-r", "System", timeout=180)
                if d.returncode == 0:
                    break
                time.sleep(2)
            print("exec attempts", attempt + 1, "total s", round(time.monotonic() - t0, 1), flush=True)
            print("exec.txt after s:", wait_for(out / "exec.txt", 60), flush=True)
            d = run("exec", "--id", sid, "-c", r"cmd.exe /c exit 7", "-r", "System")
            d = run("exec", "--id", sid, "-c", r"C:\does\not\exist.exe", "-r", "System")
            print("logon.txt still after exec:", (out / "logon.txt").exists(), flush=True)
            run("list", "--raw")
    finally:
        if sid:
            run("stop", "--id", sid, timeout=180)
        for _ in range(30):
            done = run("list", "--raw")
            if done.returncode == 0 and not json.loads(done.stdout).get("WindowsSandboxEnvironments"):
                print("verified stopped", flush=True)
                break
            time.sleep(3)
        else:
            print("STOP NOT VERIFIED", flush=True)
        print("out files:", {p.name: p.read_text("utf-8", "replace")[:500] for p in out.iterdir()})
        (ROOT / "diag-log.json").write_text(json.dumps(LOG, indent=2, ensure_ascii=False), "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
