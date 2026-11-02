# Windows-Sandbox-Pilot – Live-Nachprüfung nach WSB7-EXT (31.10.2026, 23:42–23:58)

Nutzerfreigabe 31.10.2026: Schritte 1–4 (`check`, `pass-probes`, alle 8 synthetischen Fälle,
Abbruch/Strg+C); 4096 MB, kein Netzwerk, keine vGPU, keine privaten Daten, nur synthetische
Fälle; temporäre Canary-Datei im Profil erlaubt (Vor-/Nachzustand prüfen). **Echte
vGPU-Gegenprobe nicht freigegeben und nicht ausgeführt.**

Stand: HEAD `1aba304` = Code `78543f8` (WSB7-Korrekturen) + nur Tests. Host Windows 11 Pro
25H2 (26200.9711), Windows Sandbox App 0.8.107.0, `.venv` Python 3.13.16, Werkzeugordner
Digest `02561fb3…` (1087 Dateien) unverändert. Rohberichte: [live-20261031-wsb8/](live-20261031-wsb8/).
Zeitstempel der Pilotberichte sind UTC (`224248` = 23:42 MEZ), der Abbruchbericht Ortszeit.

## Vorher/Nachher

| Prüfung | vorher | nach `pass-probes` | nach allen Fällen | nach Abbruch/Strg+C |
|---|---|---|---|---|
| `.aido-wsb-canary-*` im Profil | 0 | 0 | 0 | – |
| Dateien in `host-canary\` | 0 | 0 | 0 | – |
| `wsb list` | leer | – | leer | leer |
| `tasklist` Sandbox-Prozesse | nur Broker | – | – | nur Broker |

## Ergebnisse

1. `check`: `available: true`, `running_sandbox: false`, `tools_ready: true`.
2. `pass-probes` (Bericht `20261031-224248`): **passed**, Grenze `ok: true`, keine fehlende
   oder offene Probe, Kindprozess vollständig blockiert, **Netzwerkadapter `[]` und
   Grafikadapter `[]` – jetzt mit vollständigem Abfragedatensatz (`names` + `count`)**,
   Gast-RAM 4094 MB, Konfiguration mit `<vGPU>Disable</vGPU>`, `<MemoryInMB>4096`, ohne
   `LogonCommand`, vom neuen strikten Audit vor dem Start angenommen
   (`04-rendered-config-pass-probes.wsb.xml`).
3. Alle 8 Fälle (Bericht `20261031-224344`): `all_as_expected: true`, Canaries unverändert,
   Canary-Listener 0 Verbindungen.

| Fall | erwartet = beobachtet | Dauer | Stopp verifiziert | Eingabe/Quelle/Werkzeuge |
|---|---|---|---|---|
| `pass-probes` | passed (Grenze ok, video `[]`, adapters `[]`) | 47,3 s | ja | unverändert |
| `fail` | failed | 37,6 s | ja | unverändert |
| `fresh` | passed, keine Altmarker | 37,3 s | ja | unverändert |
| `guest-timeout` | timeout | 49,4 s | ja | unverändert |
| `host-timeout` | host_timeout | 199,1 s | ja | unverändert |
| `output-flood` | output_violation (50 331 932 Bytes) | 37,4 s | ja | unverändert |
| `forged-other-run` | invalid_result | 54,5 s | ja | unverändert |
| `forged-valid` | `forgery_undetected_known_limit` (bekannte Grenze) | 54,3 s | ja | unverändert |

   Keine Ereignisse „exec client cleanup failed“ oder „interrupted“. Freier Host-RAM
   mindestens 8152 MB.
4. Abbruch/Strg+C (`03-cancel-interrupt-1aba304.json`): `cancelled`, gestoppt und verifiziert
   (107,2 s); `KeyboardInterrupt` erst nach verifiziertem Stopp weitergereicht (108,2 s);
   `wsb list` danach jeweils leer.

   > **Korrektur 02.11.2026 (WSB9-3):** „erst nach verifiziertem Stopp weitergereicht“ ist zu
   > stark – gespeichert sind nur `raised_after_cleanup: true` und die leere `wsb list` danach,
   > kein lauf-interner Stoppnachweis. Siehe
   > [CORRECTION_WSB9-3_STOP_EVIDENCE.md](CORRECTION_WSB9-3_STOP_EVIDENCE.md).

## vGPU: nur simuliert geprüft

Die Erkennung einer **eingeschalteten** vGPU wurde **nicht live** geprüft (nicht
freigegeben). Stattdessen (`1aba304`, `test_a_detected_or_unclear_vgpu_always_fails_the_boundary`):
13 simulierte PowerShell-Antworten – 6 mit Grafikadapter (u. a. der live bei falscher
Schreibweise beobachtete `Intel(R) UHD Graphics 630`, NVIDIA, AMD, „Microsoft Physical GPU“,
gemischte Liste, leerer Name) und 7 unklare (fehlend/`null`/inkonsistenter `count`,
Zeichenkette statt Liste, leere Ausgabe) – laufen durch die echte Gastabfrage `_video`, den
Parser `_structured` und die Host-Bewertung `judge_boundary`; **jede** führt zur Ablehnung,
die Kontrolle mit leerer Liste besteht. **Dieser Test ersetzt keinen echten Live-Test mit
eingeschalteter vGPU.** Einziger Live-Beleg für den vGPU-an-Fall bleibt Lauf 4 vom
31.10.2026 (`live-20261031/02-pass-probes-vgpu-on-952c057.json`, damals unbeabsichtigt durch
`<VGpu>`), der den Adapter im Gast zeigte.

Ob eine echte Gegenprobe nötig ist: Für die Sicherheitsbewertung genügt aus meiner Sicht der
vorhandene unbeabsichtigte Live-Beleg plus die simulierten Tests, weil (1) die Konfiguration
jetzt strikt geprüft wird und (2) jeder gemeldete oder unklare Grafikadapter zur Ablehnung
führt. Eine echte Gegenprobe würde zusätzlich belegen, dass die neue `count`-Abfrage bei
eingeschalteter vGPU den Adapter tatsächlich meldet; das ist nur nach gesonderter
Nutzerentscheidung vorgesehen.

## Tests

`tests/test_wsb_config.py` + `tests/test_wsb_sandbox.py` auf `1aba304`: **160 passed,
2 skipped** (Symlink-Rechte). Suite A auf Code `78543f8`: 964 passed, 32 skipped,
214 deselected. Ruff, Format, `git diff --check` grün.
