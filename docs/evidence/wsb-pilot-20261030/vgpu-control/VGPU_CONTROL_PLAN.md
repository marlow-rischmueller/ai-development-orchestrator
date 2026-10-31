# Testplan: echte vGPU-Gegenprobe (vorbereitet, NICHT freigegeben, NICHT ausgeführt)

Anlass: externes Review WSB8-EXT, `LIVE_VGPU_ON_CONTROL_NEEDED: yes` – es soll gezeigt
werden, dass die **aktuelle** Gastabfrage (mit `count`, zwei Kanäle) eine eingeschaltete
vGPU tatsächlich meldet und eine ausgeschaltete nicht. Skript:
[`wsb_vgpu_control.py`](wsb_vgpu_control.py) – startet ohne `--i-have-approval` nichts
(geprüft: Exitcode 2, „Not approved“).

## 1. Zwei Läufe, nacheinander, je eine eigene Wegwerf-Sandbox

| Lauf | Zweck | einzige Abweichung von der Pilotkonfiguration |
|---|---|---|
| A | Negativkontrolle | `<vGPU>Enable</vGPU>` statt `Disable` |
| B | Positivkontrolle | keine (exakt die Pilotkonfiguration, volles Audit muss `[]` liefern) |

Die normale Pilotkonfiguration (`render_config`, `audit_config`) bleibt **unverändert**; die
Umschaltung für A geschieht nur im Diagnoseskript per exakt einer Textersetzung, nachdem die
unveränderte Konfiguration das volle Audit bestanden hat.

## 2. Konfiguration (beide Läufe, außer vGPU in A)

`Networking=Disable`, `AudioInput=Disable`, `VideoInput=Disable`, `ProtectedClient=Enable`,
`PrinterRedirection=Disable`, `ClipboardRedirection=Disable`, `MemoryInMB=4096`, **kein**
`LogonCommand`. Ordnerfreigaben (genau drei, wie im Pilot):

| Host | Gast | Modus | Inhalt |
|---|---|---|---|
| `%LOCALAPPDATA%\AIDO-WSB-Pilot\tools` | `C:\aido\tools` | nur lesen | Python 3.13.16 + pytest (Manifest-Digest `02561fb3…`) |
| `…\runs\vgpu-<Zeit>-<lauf>\in` | `C:\aido\in` | nur lesen | bytegleiche Kopie von `wsb_guest.py` (Hash protokolliert) + `vgpu_probe.py` (fest im Skript) |
| `…\runs\vgpu-<Zeit>-<lauf>\out` | `C:\aido\out` | schreiben | leer; danach nur `probe.json` |

Keine Projektdateien, keine Worker-Antworten, keine privaten Daten, kein Netzwerk.

## 3. Befehle

1. `wsb list` (Start nur, wenn keine Sandbox läuft – auch keine Fenster-/Sitzungsprozesse).
2. `wsb start --config <XML>` → genau eine neue Id.
3. `wsb exec --id <Id> -c "C:\aido\tools\python\python.exe -I -X utf8 C:\aido\in\vgpu_probe.py" -r System`
   – führt ausschließlich die sechs festen Abfragen aus `wsb_guest.QUERIES` aus
   (`Get-NetAdapter`, `Get-NetAdapter -IncludeHidden`, `Get-NetIPAddress`, Standardrouten,
   `Win32_VideoController`, `Win32_PnPEntity` Klasse Display) und schreibt `probe.json`.
   Kein pytest, kein `main()`, kein Herunterfahren aus dem Gast.
4. `wsb stop --id <Id>`; danach jede seit dem Start neue Id stoppen, bis `wsb list` 20 s lang
   leer ist (wie `_reconcile`). Ergebnis erst **nach** bestätigtem Stopp lesen (≤ 256 KB).

## 4. Erwartung und Bewertung

| | Lauf A (vGPU an) | Lauf B (vGPU aus) |
|---|---|---|
| `video` | mindestens ein Adapter (31.10.: `Intel(R) UHD Graphics 630`) | `[]` |
| `display_devices` | mindestens ein Gerät | `[]` |
| Netzwerkfakten | protokolliert (kein Netz; Datenpunkt für WSB8-1) | protokolliert |
| Bewertung | `video_ok = false` → Grenze würde **abgelehnt** | `video_ok = true` |

`as_expected` nur, wenn beide Läufe gestoppt und bestätigt, A eine GPU meldet und B keine.
Jede andere Kombination = Befund (z. B. A ohne GPU: Abfrage erkennt vGPU nicht → Grenze nicht
belastbar).

## 5. Risiko

Lauf A erhöht für ca. 1 Minute die Angriffsfläche (paravirtualisierte Host-GPU). Im Gast
läuft nur eigener, fester Abfragecode; kein Netzwerk; keine Zwischenablage; nur ein
beschreibbarer, leerer Ordner. Dasselbe Risiko bestand bereits unbeabsichtigt am 31.10.
(Lauf mit `<VGpu>`).

## 6. Abbruch und Bereinigung

- Jede Ausnahme, Zeitüberschreitung (exec 180 s) oder Strg+C: Stopp der eigenen Id und
  Abgleich im `finally`; Ergebnis wird ohne bestätigten Stopp nicht gelesen.
- Gelingt der bestätigte Stopp nicht in 120 s: Ergebnis `stopped: false`, Abbruch der
  Gegenprobe, Meldung an den Nutzer (keine weiteren Starts).
- Vorher/nachher: `wsb list` leer, `tasklist` ohne Sandbox-Fenster/Sitzungsprozesse.
- Laufordner `runs\vgpu-*` und der Bericht `reports\*-vgpu-control.json` bleiben als
  Nachweis erhalten (nicht löschen bis nach dem nächsten externen Review).

## 7. Dauer

2 Starts, je ca. 1–2 Minuten.
