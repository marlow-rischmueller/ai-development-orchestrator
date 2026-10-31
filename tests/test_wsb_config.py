"""Platform-neutral checks of the Windows Sandbox configuration audit and guest fact parsing.

Pure Python (no Windows API, no sandbox): they also run off Windows, unlike
``test_wsb_sandbox.py`` (review WSB7-EXT, task 3).
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from aido.sandbox import wsb_guest
from aido.sandbox.wsb import (
    APPROVED_MEMORY_MB,
    WsbError,
    WsbSettings,
    audit_config,
    render_config,
)


@dataclass
class Layout:
    root: Path
    input_dir: Path
    tools_dir: Path
    output_dir: Path
    xml: str

    def audit(self, xml_text: str | None = None, **overrides: Path) -> list[str]:
        paths = {
            "input_dir": self.input_dir,
            "tools_dir": self.tools_dir,
            "output_dir": self.output_dir,
            **overrides,
        }
        return audit_config(
            self.xml if xml_text is None else xml_text, allowed_root=self.root, **paths
        )


@pytest.fixture
def layout(tmp_path: Path) -> Layout:
    root = tmp_path / "pilot"
    tools = root / "tools"
    run = root / "runs" / "r1"
    for folder in (tools, run / "in", run / "out", root / "host-canary"):
        folder.mkdir(parents=True)
    xml = render_config(
        input_dir=run / "in", tools_dir=tools, output_dir=run / "out", settings=WsbSettings()
    )
    return Layout(root, run / "in", tools, run / "out", xml)


def test_the_rendered_configuration_passes_and_has_the_approved_settings(layout) -> None:
    for line in (
        "<vGPU>Disable</vGPU>",
        "<Networking>Disable</Networking>",
        "<AudioInput>Disable</AudioInput>",
        "<VideoInput>Disable</VideoInput>",
        "<ProtectedClient>Enable</ProtectedClient>",
        "<PrinterRedirection>Disable</PrinterRedirection>",
        "<ClipboardRedirection>Disable</ClipboardRedirection>",
        "<MemoryInMB>4096</MemoryInMB>",
    ):
        assert line in layout.xml
    assert "LogonCommand" not in layout.xml
    assert layout.audit() == []


def _swap(old: str, new: str, count: int = 1) -> Callable[[Layout], str]:
    def mutate(lay: Layout) -> str:
        assert old in lay.xml, old
        return lay.xml.replace(old, new, count)

    return mutate


def _mapping(host: Path | str, guest: str, read_only: str) -> str:
    return (
        "    <MappedFolder>\n"
        f"      <HostFolder>{host}</HostFolder>\n"
        f"      <SandboxFolder>{guest}</SandboxFolder>\n"
        f"      <ReadOnly>{read_only}</ReadOnly>\n"
        "    </MappedFolder>\n"
    )


def _with_mappings(*items: Callable[[Layout], tuple[Path | str, str, str]]):
    def mutate(lay: Layout) -> str:
        head, rest = lay.xml.split("  <MappedFolders>\n", 1)
        tail = rest.split("  </MappedFolders>\n", 1)[1]
        body = "".join(_mapping(*item(lay)) for item in items)
        return head + "  <MappedFolders>\n" + body + "  </MappedFolders>\n" + tail

    return mutate


IN = lambda lay: (lay.input_dir, r"C:\aido\in", "true")  # noqa: E731
TOOLS = lambda lay: (lay.tools_dir, r"C:\aido\tools", "true")  # noqa: E731
OUT = lambda lay: (lay.output_dir, r"C:\aido\out", "false")  # noqa: E731

MUTATIONS: dict[str, Callable[[Layout], str]] = {
    # settings (WSB7-2)
    "network default": _swap("<Networking>Disable", "<Networking>Default"),
    "vgpu misspelt": _swap("<vGPU>Disable</vGPU>", "<VGpu>Disable</VGpu>"),
    "vgpu missing": _swap("  <vGPU>Disable</vGPU>\n", ""),
    "clipboard on": _swap("<ClipboardRedirection>Disable", "<ClipboardRedirection>Enable"),
    "protected client off": _swap("<ProtectedClient>Enable", "<ProtectedClient>Disable"),
    "setting duplicated": _swap(
        "<Networking>Disable</Networking>",
        "<Networking>Disable</Networking><Networking>Enable</Networking>",
    ),
    "setting with attribute": _swap("<Networking>", '<Networking mode="x">'),
    "setting with child": _swap(
        "<Networking>Disable</Networking>", "<Networking>Disable<Extra>1</Extra></Networking>"
    ),
    "memory missing": _swap("  <MemoryInMB>4096</MemoryInMB>\n", ""),
    "memory 1024": _swap("<MemoryInMB>4096", "<MemoryInMB>1024"),
    "memory 2048": _swap("<MemoryInMB>4096", "<MemoryInMB>2048"),
    "memory 8192": _swap("<MemoryInMB>4096", "<MemoryInMB>8192"),
    "memory 12288": _swap("<MemoryInMB>4096", "<MemoryInMB>12288"),
    "memory fullwidth digits": _swap("<MemoryInMB>4096", "<MemoryInMB>\uff14\uff10\uff19\uff16"),
    "memory huge": _swap("<MemoryInMB>4096", "<MemoryInMB>" + "9" * 40),
    "memory nested child": _swap(
        "<MemoryInMB>4096</MemoryInMB>", "<MemoryInMB>4096<Child>x</Child></MemoryInMB>"
    ),
    "logon command": _swap(
        "</Configuration>",
        "  <LogonCommand><Command>cmd.exe</Command></LogonCommand>\n</Configuration>",
    ),
    "logon command nested in mappings": _swap(
        "  </MappedFolders>",
        "    <LogonCommand><Command>cmd</Command></LogonCommand>\n  </MappedFolders>",
    ),
    "root renamed": lambda lay: lay.xml.replace("<Configuration>", "<Config>").replace(
        "</Configuration>", "</Config>"
    ),
    "root attribute": _swap("<Configuration>", '<Configuration version="2">'),
    "root namespace": _swap("<Configuration>", '<Configuration xmlns="urn:x">'),
    "root text": _swap("<Configuration>\n", "<Configuration>stray\n"),
    "tail text": _swap("<vGPU>Disable</vGPU>\n", "<vGPU>Disable</vGPU>stray\n"),
    "not xml": lambda lay: lay.xml.replace("</Configuration>", ""),
    # mappings (WSB7-1)
    "canary mapped as input": _with_mappings(
        lambda lay: (lay.root / "host-canary", r"C:\aido\in", "true"), TOOLS, OUT
    ),
    "tools writable, output read-only": _with_mappings(
        IN,
        lambda lay: (lay.tools_dir, r"C:\aido\tools", "false"),
        lambda lay: (lay.output_dir, r"C:\aido\out", "true"),
    ),
    "input writable": _with_mappings(
        lambda lay: (lay.input_dir, r"C:\aido\in", "false"), TOOLS, OUT
    ),
    "duplicate guest destination": _with_mappings(
        IN, lambda lay: (lay.tools_dir, r"C:\aido\in", "true"), OUT
    ),
    "empty guest destination": _with_mappings(IN, lambda lay: (lay.tools_dir, "", "true"), OUT),
    "guest destination moved": _with_mappings(
        IN, TOOLS, lambda lay: (lay.output_dir, r"C:\Users\Public", "false")
    ),
    "readonly spelled TRUE": _with_mappings(
        lambda lay: (lay.input_dir, r"C:\aido\in", "TRUE"), TOOLS, OUT
    ),
    "fourth mapping": _with_mappings(IN, TOOLS, OUT, lambda lay: (lay.root, r"C:\x", "true")),
    "two mappings only": _with_mappings(IN, OUT),
    "order changed": _with_mappings(TOOLS, IN, OUT),
    "outside the pilot root": _with_mappings(
        lambda lay: (lay.root.parent, r"C:\aido\in", "true"), TOOLS, OUT
    ),
    "missing readonly field": _swap("      <ReadOnly>true</ReadOnly>\n", ""),
    "duplicate host field": _swap(
        "      <SandboxFolder>C:\\aido\\in</SandboxFolder>\n",
        "      <SandboxFolder>C:\\aido\\in</SandboxFolder>\n      <HostFolder>C:\\x</HostFolder>\n",
    ),
    "extra mapping field": _swap(
        "      <ReadOnly>false</ReadOnly>\n",
        "      <ReadOnly>false</ReadOnly>\n      <Writable>true</Writable>\n",
    ),
    "mapping attribute": _swap("<MappedFolder>", '<MappedFolder readonly="false">'),
    "unknown child in MappedFolders": _swap(
        "  </MappedFolders>", "    <Folder>x</Folder>\n  </MappedFolders>"
    ),
    "second MappedFolders": _swap(
        "</Configuration>", "  <MappedFolders></MappedFolders>\n</Configuration>"
    ),
    "MappedFolder at top level": _swap(
        "</Configuration>",
        "  <MappedFolder><HostFolder>C:\\x</HostFolder><SandboxFolder>C:\\y</SandboxFolder>"
        "<ReadOnly>false</ReadOnly></MappedFolder>\n</Configuration>",
    ),
}


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_every_deviation_from_the_approved_shape_is_a_problem(layout, name) -> None:
    problems = layout.audit(MUTATIONS[name](layout))
    assert problems, f"{name} passed the audit"


def test_audit_never_raises_on_malformed_xml(layout) -> None:
    assert layout.audit("<Configuration><vGPU>") != []
    assert layout.audit("") != []


def test_the_writable_output_must_be_this_runs_empty_folder(layout) -> None:
    (layout.output_dir / "stale.txt").write_text("x", "utf-8")
    assert any("not empty" in p for p in layout.audit())
    (layout.output_dir / "stale.txt").unlink()
    other = layout.root / "runs" / "r2" / "out"
    other.mkdir(parents=True)
    xml = layout.xml.replace(str(layout.output_dir), str(other))
    assert layout.audit(xml, output_dir=other)  # output of another run
    assert layout.audit(output_dir=layout.input_dir)  # output = input


@pytest.mark.parametrize("memory", [1024, 2048, 3072, 8192, 16384, 4096.0, True])
def test_only_the_approved_memory_size_is_accepted(memory) -> None:
    with pytest.raises(WsbError):
        WsbSettings(memory_mb=memory)
    assert WsbSettings().memory_mb == APPROVED_MEMORY_MB == 4096


@pytest.mark.parametrize(
    ("stdout", "code", "names"),
    [
        ('{"ok":true,"count":0,"names":[]}', 0, []),
        ('{"ok":true,"count":1,"names":["Ethernet"]}', 0, ["Ethernet"]),
        ('{"ok":true,"count":2,"names":["A","B"]}', 0, ["A", "B"]),
        # inconclusive (WSB7-3): never an empty list
        ('{"ok":true}', 0, None),
        ('{"ok":true,"count":0}', 0, None),
        ('{"ok":true,"count":0,"names":null}', 0, None),
        ('{"ok":true,"names":[]}', 0, None),
        ('{"ok":true,"count":null,"names":[]}', 0, None),
        ('{"ok":true,"count":1,"names":[]}', 0, None),
        ('{"ok":true,"count":true,"names":["A"]}', 0, None),
        ('{"ok":true,"count":1,"names":"Ethernet"}', 0, None),
        ('{"ok":true,"count":1,"names":[1]}', 0, None),
        ('{"ok":"true","count":0,"names":[]}', 0, None),
        ('{"ok":false,"count":0,"names":[]}', 0, None),
        ('{"ok":true,"count":0,"names":[]}', 1, None),
        ("[]", 0, None),
        ("", 0, None),
    ],
)
def test_guest_fact_queries_need_a_complete_success_record(stdout, code, names) -> None:
    done = subprocess.CompletedProcess([], code, stdout, "")
    if names is None:
        with pytest.raises((RuntimeError, ValueError)):
            wsb_guest._structured(done)
    else:
        assert wsb_guest._structured(done) == names


def test_guest_queries_report_the_enumerated_count() -> None:
    import inspect

    source = inspect.getsource(wsb_guest)
    assert source.count("count = $names.Count; names = $names") == 2
