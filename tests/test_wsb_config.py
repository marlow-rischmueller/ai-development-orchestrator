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

    source = inspect.getsource(wsb_guest._query)
    assert "count = $names.Count; names = $names" in source
    assert set(wsb_guest.QUERIES) == {
        "adapters",
        "adapters_all",
        "ip_addresses",
        "default_routes",
        "video",
        "display_devices",
    }
    # WSB8-1: hidden adapters are enumerated, not only the visible ones.
    assert "Get-NetAdapter -IncludeHidden" in wsb_guest.QUERIES["adapters_all"]


# --- review WSB8-3: lexical profile ---------------------------------------------------------

LEXICAL_VARIANTS = {
    "comment": lambda x: x.replace("<vGPU>", "<!-- c --><vGPU>", 1),
    "processing instruction": lambda x: x.replace("<vGPU>", "<?pi x?><vGPU>", 1),
    "xml declaration": lambda x: '<?xml version="1.0" encoding="utf-8"?>\n' + x,
    "bom": lambda x: "﻿" + x,
    "cdata": lambda x: x.replace(">Disable</vGPU>", "><![CDATA[Disable]]></vGPU>", 1),
    "numeric character reference": lambda x: x.replace(">Disable</vGPU>", ">&#68;isable</vGPU>"),
    "internal entity": lambda x: (
        '<!DOCTYPE Configuration [<!ENTITY d "Disable">]>\n'
        + x.replace(">Disable</vGPU>", ">&d;</vGPU>")
    ),
    "external doctype": lambda x: (
        '<!DOCTYPE Configuration SYSTEM "https://invalid.example/dtd">\n' + x
    ),
    "unknown entity": lambda x: x.replace(">Disable</vGPU>", ">&x;</vGPU>"),
    "control character": lambda x: x.replace("<vGPU>", "\x01<vGPU>", 1),
    "carriage returns": lambda x: x.replace("\n", "\r\n"),
    "extra whitespace": lambda x: x.replace("  <vGPU>", "   <vGPU>", 1),
    "trailing newline missing": lambda x: x.rstrip("\n"),
}


@pytest.mark.parametrize("name", sorted(LEXICAL_VARIANTS))
def test_only_the_canonical_text_passes(layout, name) -> None:
    variant = LEXICAL_VARIANTS[name](layout.xml)
    assert variant != layout.xml
    assert layout.audit(variant), f"{name} passed the audit"


def test_dtds_and_entities_never_reach_the_parser(layout, monkeypatch) -> None:
    import xml.etree.ElementTree as ET

    def refuse(*_args, **_kwargs):
        raise AssertionError("parser called for a DTD")

    monkeypatch.setattr(ET, "fromstring", refuse)
    problems = layout.audit(LEXICAL_VARIANTS["external doctype"](layout.xml))
    assert any("DTD" in p for p in problems)


@pytest.mark.parametrize("field", ["HostFolder", "SandboxFolder", "ReadOnly"])
@pytest.mark.parametrize("index", [0, 1, 2])
@pytest.mark.parametrize("kind", ["missing", "duplicate", "empty"])
def test_every_mapping_field_is_required_exactly_once(layout, field, index, kind) -> None:
    # WSB7-EXT task 3(a): each field of each of the three mappings.
    head, rest = layout.xml.split("  <MappedFolders>\n", 1)
    blocks = rest.split("    </MappedFolder>\n")
    lines = blocks[index].splitlines(keepends=True)
    line = next(i for i, text in enumerate(lines) if f"<{field}>" in text)
    if kind == "missing":
        del lines[line]
    elif kind == "duplicate":
        lines.insert(line, lines[line])
    else:
        lines[line] = f"      <{field}></{field}>\n"
    blocks[index] = "".join(lines)
    mutated = head + "  <MappedFolders>\n" + "    </MappedFolder>\n".join(blocks)
    assert mutated != layout.xml
    assert layout.audit(mutated)


@pytest.mark.parametrize(
    "spelling",
    [
        lambda p: r"\\?" + "\\" + str(p),  # \\?\C:\...
        lambda p: r"\\." + "\\" + str(p),  # \\.\C:\...
        lambda p: r"\??" + "\\" + str(p),  # \??\C:\...
    ],
)
def test_device_and_extended_length_spellings_are_refused(layout, spelling) -> None:
    from aido.sandbox import wsb

    with pytest.raises(WsbError):
        wsb.canonical(spelling(layout.input_dir))
    assert layout.audit(input_dir=Path(spelling(layout.input_dir)))


@pytest.mark.parametrize("field", ["input_dir", "tools_dir", "output_dir"])
@pytest.mark.parametrize(
    "share", [r"\\fileserver.invalid\share\x", "//fileserver.invalid/share/x", r"\/fs\s\x"]
)
def test_a_mapped_folder_spelled_as_a_share_is_a_problem(layout, field, share) -> None:
    # WSB9-1: a network path is refused by its spelling, whatever its file identity, and
    # is never resolved (no network access from the audit).
    host = str(getattr(layout, field))
    xml = layout.xml.replace(
        f"<HostFolder>{host}</HostFolder>", f"<HostFolder>{share}</HostFolder>"
    )
    assert xml != layout.xml
    assert any("UNC" in p for p in layout.audit(xml))
    assert any("UNC" in p for p in layout.audit(xml, **{field: Path(share)}))


def test_the_tools_and_run_layout_is_fixed(layout) -> None:
    other_tools = layout.root / "tools2"
    other_tools.mkdir()
    xml = layout.xml.replace(str(layout.tools_dir), str(other_tools))
    assert any("tools folder" in p for p in layout.audit(xml, tools_dir=other_tools))
    odd = layout.root / "runs" / "r1" / "input"
    odd.mkdir()
    xml = layout.xml.replace(str(layout.input_dir), str(odd))
    assert layout.audit(xml, input_dir=odd)


# --- review WSB8-1: network evidence from independent channels ----------------------------

NETWORK_OK = {
    "adapters": [],
    "adapters_all": [],
    "ip_addresses": ["127.0.0.1", "::1"],
    "default_routes": [],
}
HIDDEN_WAN = "LAN-Verbindung* 6|WAN Miniport (IP)|Up|True|True|False"


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"adapters": ["Ethernet"]}, "visible adapter"),
        ({"adapters_all": [HIDDEN_WAN]}, "hidden adapter not approved"),
        ({"adapters_all": ["Ethernet|Intel(R) I219-LM|Disconnected|False|False|True"]}, "nic"),
        ({"adapters_all": ["broken record"]}, "malformed record"),
        ({"adapters_all": "error RuntimeError"}, "hidden query failed"),
        ({"adapters_all": None}, "hidden query missing"),
        ({"ip_addresses": ["127.0.0.1", "::1", "169.254.10.1"]}, "link-local address"),
        ({"ip_addresses": ["127.0.0.1", "fe80::1%4"]}, "ipv6 link-local"),
        ({"ip_addresses": ["127.0.0.1", "192.168.178.50"]}, "lan address"),
        ({"ip_addresses": []}, "no loopback: enumeration did not run"),
        ({"ip_addresses": ["::1"]}, "ipv4 loopback missing"),
        ({"ip_addresses": "error RuntimeError"}, "address query failed"),
        ({"default_routes": ["0.0.0.0/0|Ethernet|192.168.178.1"]}, "default route"),
        ({"default_routes": None}, "route query missing"),
    ],
)
def test_any_sign_of_a_usable_network_fails(change, reason) -> None:
    from aido.sandbox import wsb_pilot

    assert wsb_pilot.judge_network(NETWORK_OK)["ok"] is True
    verdict = wsb_pilot.judge_network({**NETWORK_OK, **change})
    assert verdict["ok"] is False, reason


# Live guest data of report 20261101-133424 (identical on the host image), approved by the
# user on 01.11.2026 as exact six-field records.
KDNET = (
    "Ethernet (Kerneldebugger)|Microsoft Kernel Debug Network Adapter|Not Present|True|True|False"
)
TEREDO = "Teredo Tunneling Pseudo-Interface||Not Present|True|True|False"
IPHTTPS = "Microsoft IP-HTTPS Platform Interface||Not Present|True|True|False"
SIXTOFOUR = "6to4 Adapter||Not Present|True|True|False"
LIVE_HIDDEN = [KDNET, TEREDO, IPHTTPS, SIXTOFOUR]
NETWORK_LIVE = {**NETWORK_OK, "adapters_all": list(LIVE_HIDDEN)}


def test_the_approved_reference_is_exactly_the_four_live_records() -> None:
    from aido.sandbox import wsb_pilot

    assert tuple(LIVE_HIDDEN) == wsb_pilot.HIDDEN_ADAPTER_ALLOWLIST
    assert isinstance(wsb_pilot.HIDDEN_ADAPTER_ALLOWLIST, tuple)  # fixed, not a mutable set
    assert len(set(wsb_pilot.HIDDEN_ADAPTER_ALLOWLIST)) == 4
    for record in wsb_pilot.HIDDEN_ADAPTER_ALLOWLIST:
        name, _description, *rest = record.split("|")
        assert name
        assert rest == ["Not Present", "True", "True", "False"]


def test_the_live_guest_enumeration_passes_and_is_reported() -> None:
    from aido.sandbox import wsb_pilot

    verdict = wsb_pilot.judge_network(NETWORK_LIVE)
    assert verdict["ok"] is True
    assert verdict["adapters_accepted"] == LIVE_HIDDEN
    assert verdict["adapters_unknown"] == []
    for subset in ([], [TEREDO], [KDNET, SIXTOFOUR], list(reversed(LIVE_HIDDEN))):
        assert wsb_pilot.judge_network({**NETWORK_OK, "adapters_all": subset})["ok"] is True


def _variants(record: str) -> list[str]:
    """Every single-field change of a record, plus spelling and separator tricks."""
    parts = record.split("|")
    alternatives = {
        0: ["", parts[0] + " ", parts[0].upper(), parts[0][:-1], "Ethernet", "x"],
        1: ["", "x", " ", "WAN Miniport (IP)", "Microsoft Kernel Debug Network Adapter"],
        2: ["Up", "Disconnected", "Disabled", "Not present", "", "Unknown", "NotPresent"],
        3: ["False", "true", "", "1"],
        4: ["False", "true", "", "1"],
        5: ["True", "false", "", "0"],
    }
    out = []
    for i, values in alternatives.items():
        for value in values:
            if value != parts[i]:
                out.append("|".join([*parts[:i], value, *parts[i + 1 :]]))
    out += [
        record + "|",  # seventh field
        "|".join(parts[:-1]),  # five fields
        record.replace("|", "||", 1),
        " " + record,
        record + " ",
        record + "\n",
        record.replace("|", ";"),
    ]
    return out


@pytest.mark.parametrize("record", LIVE_HIDDEN)
def test_any_change_of_a_single_field_is_refused(record) -> None:
    from aido.sandbox import wsb_pilot

    variants = _variants(record)
    assert len(variants) > 30
    others = [r for r in LIVE_HIDDEN if r != record]
    for variant in variants:
        verdict = wsb_pilot.judge_network({**NETWORK_OK, "adapters_all": [*others, variant]})
        assert verdict["ok"] is False, variant
        assert verdict["adapters_unknown"] == [variant]


@pytest.mark.parametrize(
    ("adapters_all", "reason"),
    [
        ([*LIVE_HIDDEN, KDNET], "duplicate"),
        ([TEREDO, TEREDO], "duplicate only"),
        ([*LIVE_HIDDEN, HIDDEN_WAN], "additional hidden adapter"),
        (
            [*LIVE_HIDDEN, "LAN-Verbindung* 6|WAN Miniport (IP)|Not Present|True|True|False"],
            "additional not-present adapter",
        ),
        ([*LIVE_HIDDEN, "Ethernet|Intel(R) I219-LM|Disconnected|False|False|True"], "nic"),
        (
            [*LIVE_HIDDEN, "Ethernet|Microsoft Hyper-V Network Adapter|Up|False|True|False"],
            "virtual nic",
        ),
        ([*LIVE_HIDDEN, "Unknown||Not Present|True|True|False"], "other empty description"),
        (
            [*LIVE_HIDDEN, "Teredo Tunneling Pseudo-Interface 2||Not Present|True|True|False"],
            "name prefix",
        ),
        ([*LIVE_HIDDEN, ""], "empty record"),
        ([*LIVE_HIDDEN, None], "null record"),
        ([*LIVE_HIDDEN, 1], "number record"),
        ([*LIVE_HIDDEN, LIVE_HIDDEN], "nested list"),
        ([*LIVE_HIDDEN, {"Name": "6to4 Adapter"}], "object record"),
        (tuple(LIVE_HIDDEN), "tuple instead of list"),
        ("|".join(LIVE_HIDDEN), "string instead of list"),
        ({"names": LIVE_HIDDEN}, "object instead of list"),
        ("error RuntimeError", "query failed"),
        (None, "query missing"),
    ],
)
def test_unknown_duplicate_or_malformed_adapters_are_refused(adapters_all, reason) -> None:
    from aido.sandbox import wsb_pilot

    verdict = wsb_pilot.judge_network({**NETWORK_OK, "adapters_all": adapters_all})
    assert verdict["ok"] is False, reason
    checks = verdict["checks"]
    assert not (checks["all_adapters_allowed"] and checks["no_duplicate_adapters"]), reason


def test_a_missing_adapter_query_fails_even_with_the_approved_list() -> None:
    from aido.sandbox import wsb_pilot

    facts = {k: v for k, v in NETWORK_LIVE.items() if k != "adapters_all"}
    assert wsb_pilot.judge_network(facts)["ok"] is False


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"adapters": ["Teredo Tunneling Pseudo-Interface"]}, "approved adapter visible"),
        ({"adapters": ["Ethernet"]}, "visible adapter"),
        ({"adapters": None}, "visible query missing"),
        ({"ip_addresses": ["127.0.0.1", "::1", "2001:0:53aa:64c::1"]}, "teredo address"),
        ({"ip_addresses": ["127.0.0.1", "::1", "2002:c0a8:b232::c0a8:b232"]}, "6to4 address"),
        ({"ip_addresses": ["127.0.0.1", "::1", "169.254.10.1"]}, "link-local address"),
        ({"ip_addresses": ["127.0.0.1", "192.168.178.50"]}, "lan address"),
        ({"ip_addresses": ["::1"]}, "ipv4 loopback missing"),
        ({"ip_addresses": None}, "address query missing"),
        ({"default_routes": ["::/0|Teredo Tunneling Pseudo-Interface|::"]}, "teredo route"),
        ({"default_routes": ["::/0|6to4 Adapter|2002:c058:6301::c058:6301"]}, "6to4 route"),
        ({"default_routes": ["0.0.0.0/0|Ethernet|192.168.178.1"]}, "default route"),
        ({"default_routes": "error RuntimeError"}, "route query failed"),
    ],
)
def test_addresses_and_routes_still_fail_with_all_four_approved_adapters(change, reason) -> None:
    from aido.sandbox import wsb_pilot

    assert wsb_pilot.judge_network(NETWORK_LIVE)["ok"] is True
    verdict = wsb_pilot.judge_network({**NETWORK_LIVE, **change})
    assert verdict["ok"] is False, reason
    assert verdict["checks"]["all_adapters_allowed"] is True  # failed on its own channel


def test_the_reference_is_never_extended_from_guest_data() -> None:
    from aido.sandbox import wsb_pilot

    before = wsb_pilot.HIDDEN_ADAPTER_ALLOWLIST
    for _ in range(2):
        wsb_pilot.judge_network({**NETWORK_OK, "adapters_all": [HIDDEN_WAN]})
    assert wsb_pilot.HIDDEN_ADAPTER_ALLOWLIST is before
    assert not wsb_pilot.judge_network({**NETWORK_OK, "adapters_all": [HIDDEN_WAN]})["ok"]
