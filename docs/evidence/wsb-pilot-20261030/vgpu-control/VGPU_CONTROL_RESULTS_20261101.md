# Echte vGPU-Gegenprobe – Ergebnis (01.11.2026, 17:07–17:09 MEZ)

Nutzerfreigabe 01.11.2026: genau die zwei Läufe aus [VGPU_CONTROL_PLAN.md](VGPU_CONTROL_PLAN.md),
nacheinander, maximal zwei Starts. Plan unverändert; der Plantitel „nicht freigegeben“ ist
historisch. **Nicht unabhängig geprüft** – WSB9-EXT steht aus.

**Ergebnis: bestanden (`as_expected: true`).** Lauf A: vGPU eingeschaltet und von **beiden**
Grafikkanälen erkannt, also nach der Pilotregel unzulässig. Lauf B: keine Grafikgeräte,
sicherer Zustand akzeptiert. Beide Stopps verifiziert, `wsb list` danach leer.

Stand: Skript `wsb_vgpu_control.py` auf `fafddd5`, Code `716eaac`; Host Windows 11 Pro
(10.0.26200), Windows Sandbox App 0.8.107.0, `.venv` Python 3.13.16. Rohdaten:
[01-vgpu-control-fafddd5.json](01-vgpu-control-fafddd5.json) (Kopie von
`%LOCALAPPDATA%\AIDO-WSB-Pilot\reports\20261101-170701-vgpu-control.json`), Konfigurationen
[02-config-A-vgpu-on.wsb.xml](02-config-A-vgpu-on.wsb.xml) und
[03-config-B-vgpu-off.wsb.xml](03-config-B-vgpu-off.wsb.xml).

## Härtung des Skripts vor dem Lauf (`fafddd5`)

Gleiche zwei Läufe, gleiche Probe, gleiche sechs Abfragen, kein zusätzlicher Start:
- Vor **jedem** Start erneut geprüft: keine Sandbox (Liste + Prozesse), Werkzeug-Digest =
  Manifest.
- **B wird nicht gestartet**, wenn der Stopp von A nicht verifiziert ist oder `wsb list` nicht
  leer ist (Plan §6). Fehler beim Stoppen werden protokolliert, statt den Bericht zu verlieren.
- A gilt nur als „erkannt“, wenn **beide** Grafikkanäle erfolgreich und nicht leer antworten.
  Eine fehlgeschlagene Abfrage zählt nie als Erkennung.
- Protokolliert werden außerdem:
  - Hashes des Eingabeordners vor dem Start und nach dem Stopp,
  - Werkzeug-Digest und Inhalt des Ausgabeordners nach dem Stopp,
  - das Audit der endgültigen XML von A,
  - die Netzwerkbewertung (`judge_network`).

Die Härtung wurde offline mit einem Fake-Launcher geprüft (Skript in der Scratch-Ablage, nicht
im Repository):

| Szenario | Ergebnis |
|---|---|
| Normalfall | bestanden |
| Stopp von A schlägt fehl | `halted: stop_failed`, **nur 1 Start**, B nicht gestartet |
| Grafikabfrage in A fehlgeschlagen | nicht bestanden |
| B zeigt eine GPU | nicht bestanden |
| A nur mit einem Kanal | nicht bestanden |

## Vorprüfung

`check` exit 0 (`available`, `running_sandbox: false`, `tools_ready`). Außerdem: `wsb list`
leer, nur Broker und `vmmemCmZygote`, Werkzeug-Digest = Manifest, 4096 MB, freier RAM 9404 MB.

## Konfiguration

Beide Konfigurationen unterscheiden sich **nur** in `<vGPU>` und in den laufbezogenen Pfaden
von `in`/`out`:

| | Lauf A (`vgpu-20261101-170702-a-vgpu-on`) | Lauf B (`vgpu-20261101-170755-b-vgpu-off`) |
|---|---|---|
| `vGPU` | **Enable** | Disable |
| Networking, AudioInput, VideoInput, Printer-, Clipboard-Umleitung | Disable | Disable |
| ProtectedClient / MemoryInMB / LogonCommand | Enable / 4096 / keines | Enable / 4096 / keines |
| Freigaben | `tools` ro, `in` ro (nur `wsb_guest.py` + `vgpu_probe.py`), `out` rw (leer) | gleich |
| Audit vor der vGPU-Umschaltung | `[]` | – |
| Audit der endgültigen XML | genau 2 Befunde: „vGPU is not Disable“ und „text differs from the one canonical rendering“ (erwartet) | **`[]`** |
| `config_sha256` | `2a2fd2b4…` | `ebc06161…` |

Die reguläre Pilot-Konfiguration (`render_config`/`audit_config`) ist unverändert. vGPU war
**nur** in Lauf A eingeschaltet, durch eine einzige Textersetzung im Diagnoseskript.

## Rohdaten der Grafik- und Netzwerkabfragen (Gast)

| Abfrage | Lauf A (vGPU an) | Lauf B (vGPU aus) |
|---|---|---|
| `Win32_VideoController` | rc 0, `{"ok":true,"count":1,"names":["Intel(R) UHD Graphics 630"]}` | rc 0, `{"ok":true,"count":0,"names":[]}` |
| `Win32_PnPEntity` Klasse Display | rc 0, `{"ok":true,"count":1,"names":["Intel(R) UHD Graphics 630\|OK"]}` | rc 0, `{"ok":true,"count":0,"names":[]}` |
| Bewertung | beantwortet, **erkannt**, `video_ok: false` → Grenze würde **abgelehnt** | beantwortet, nicht erkannt, `video_ok: true` |
| sichtbare Adapter | `[]` | `[]` |
| alle Adapter inkl. versteckter | die 4 genehmigten, `adapters_unknown: []` | die 4 genehmigten, `adapters_unknown: []` |
| IP-Adressen / Standardrouten | `::1`, `127.0.0.1` / `[]` | `::1`, `127.0.0.1` / `[]` |
| `judge_network` | alle Prüfungen ✓ | alle Prüfungen ✓ |

`video_ok` ist derselbe Ausdruck wie in `judge_boundary`
(`video == [] and display_devices == []`). Die eingeschaltete vGPU wird also auf demselben Weg
erkannt wie am 31.10. beim unbeabsichtigten Lauf mit `<VGpu>`, jetzt aber mit der aktuellen
Abfrage (`count`, zwei Kanäle).

## Ablauf, Stopp, Integrität

| | Lauf A | Lauf B |
|---|---|---|
| vorher gelistet | `[]` | `[]` |
| `wsb start` | rc 0, eine neue Id `495ac692…` | rc 0, eine neue Id `effd3fe3…` |
| `wsb exec` (Probe, System) | rc 0, „Prozess beendet mit Code: 0“ | rc 0, ebenso |
| Stopp | **verifiziert** (`stopped and verified: ['495ac692…']`) | **verifiziert** (`['effd3fe3…']`) |
| danach gelistet | `[]` | `[]` |
| Eingabeordner (Hashes vorher = nachher) | unverändert; `wsb_guest.py` = Repository-Stand (`fb9c1ef2…`) | unverändert, ebenso |
| Werkzeugordner | Digest = Manifest | Digest = Manifest |
| Ausgabeordner vorher / nachher | leer / nur `probe.json` | leer / nur `probe.json` |

Nach beiden Läufen: `wsb list` leer, nur Broker (neue PID) und `vmmemCmZygote` (PID 12260
unverändert), Canaries 0/0. Gesamtdauer etwa 1:45 min. Kein pytest, keine Worker-Antwort und
keine Netzwerkverbindung im Gast. Keine globale Windows- oder GPU-Einstellung geändert.
Laufordner `runs\vgpu-*` und Bericht bleiben erhalten.

## Grenzen

- Belegt für diesen Host (Intel UHD 630, App 0.8.107.0). Auf anderer Hardware oder nach
  Updates kann sich der gemeldete Gerätename ändern; die Regel prüft aber keinen Namen,
  sondern lehnt **jedes** gemeldete oder unklare Grafikgerät ab.
- Die Grafikfakten meldet der Gast selbst; dieselbe Vertrauensgrenze wie bei den
  Netzwerkfakten.
- Ein verifizierter Stopp ist nicht unter allen Umständen garantiert. Bei unklarem Stopp
  gilt `stop_failed` und Halt.
