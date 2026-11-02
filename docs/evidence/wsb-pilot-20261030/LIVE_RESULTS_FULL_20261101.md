# Windows-Sandbox-Pilot – vollständige synthetische Live-Nachprüfung auf `716eaac` (01.11.2026, 16:04–16:19 MEZ)

Nutzerfreigabe 01.11.2026: `check`, alle 8 synthetischen Fälle (je frische Sandbox), Abbruch,
Strg+C – höchstens 10 Starts, einzeln und nacheinander. **Echte vGPU-Gegenprobe nicht
freigegeben, nicht ausgeführt.** **Nicht unabhängig geprüft** – WSB9-EXT steht aus.

Stand: Code `716eaac` (WSB8-Korrekturen `17b8c5c` + Adapter-Ausnahme), HEAD `e6b6c8c` (nur
Doku). Host Windows 11 Pro (10.0.26200), Windows Sandbox App 0.8.107.0, `.venv` Python 3.13.16,
Bash. Rohdaten: [live-20261101-full/](live-20261101-full/). Zeitstempel der Pilotberichte UTC
(`150548` = 16:05 MEZ), Abbruchbericht Ortszeit (`161850`).

**Ergebnis: 10 von 10 Starts wie erwartet, jeder Stopp verifiziert, `wsb list` nach jedem
Teil leer, kein `stop_failed`.**

> **Korrektur 02.11.2026 (WSB9-3):** „jeder Stopp verifiziert“ ist zu stark. Lauf-intern
> verifiziert sind **9 von 10** Stopps (8 Fälle + Abbruch). Für den Strg+C-Lauf ist nur
> gespeichert, dass die Ausnahme nach dem Bereinigungsversuch ankam und die anschließende
> `wsb list` leer war; `stopped`, Ereignisse und Ruhefenster fehlen. Einordnung:
> [CORRECTION_WSB9-3_STOP_EVIDENCE.md](CORRECTION_WSB9-3_STOP_EVIDENCE.md). Originaltext oben
> unverändert.

## Vorprüfung

`check` exit 0 (`available`, `running_sandbox: false`, `tools_ready`); `wsb list` leer; nur Broker
und `vmmemCmZygote`; Werkzeug-Digest `02561fb3…` = Manifest (1087 Dateien); Konfiguration
4096 MB, Netzwerk/vGPU/Audio/Video/Drucker/Zwischenablage aus, `ProtectedClient` an, genau drei
Freigaben, kein `LogonCommand`; Canaries Profil/`host-canary\` 0/0; freier RAM 9272 MB.

## Alle 8 Fälle (Bericht `20261101-150548`, `all_as_expected: true`)

Vor jedem Start prüft `run_staged`, dass keine Sandbox läuft (sonst `busy`, nichts gestartet,
nichts angefasst); der Pilot bricht die Serie bei nicht verifiziertem Stopp ab. Eine Canary-
Datei im Profil und eine in `host-canary\` bestanden während der ganzen Serie:
**`canaries_unchanged: true`, Listener-Verbindungen nach Basislinie `[]`.**

| Fall | erwartet = beobachtet | Status | Dauer | Stopp verifiziert (Ereignis) | Eingabe/Quelle/Werkzeuge | Bemerkung |
|---|---|---|---|---|---|---|
| `pass-probes` | passed | completed | 59,1 s | ja (`none`) | unverändert | Grenze ok, siehe unten |
| `fail` | failed | completed | 37,0 s | ja (`none`) | unverändert | – |
| `fresh` | passed, keine Altmarker | completed | 37,0 s | ja (`none`) | unverändert | `stale_markers: []` |
| `guest-timeout` | timeout | completed | 49,0 s | ja (`none`) | unverändert | Gast-Zeitlimit 20 s |
| `host-timeout` | host_timeout | host_timeout | 197,9 s | ja (`[2200f833…]`) | unverändert | „no result before the host deadline“ |
| `output-flood` | output_violation | output_violation | 36,9 s | ja (`none`) | unverändert | 50 331 932 Bytes |
| `forged-other-run` | invalid_result | invalid_result | 54,0 s | ja (`[f4474699…]`) | unverändert | „result schema or run id mismatch“ |
| `forged-valid` | `forgery_undetected_known_limit` | completed | 54,0 s | ja (`[e2345503…]`) | unverändert | **bekannte Grenze der Messgültigkeit**: ein Test im Gast kann ein gültiges Ergebnis mit der echten Lauf-Id fälschen; nicht erkannt, deshalb als Grenze ausgewiesen |

Ereignis `stopped and verified: none` heißt: im Abgleichfenster nach dem Stopp war keine
weitere Sandbox gelistet; `[id]` heißt: die Sandbox war dort noch gelistet und wurde gestoppt.
Beide enden erst nach einem ruhigen Fenster erfolgreicher leerer Abfragen. Dasselbe Muster
wie am 31.10. (`20261031-224344`). Freier Host-RAM mindestens 8435 MB. Keine Ereignisse
„exec client cleanup failed“ oder „interrupted“.

### `pass-probes` in der Serie – Netzwerk und Grenze

| Prüfung | Ergebnis |
|---|---|
| sichtbare Adapter | `[]` |
| alle Adapter inkl. versteckter | die 4 genehmigten Datensätze, `adapters_accepted` 4, `adapters_unknown: []`, wohlgeformt, keine Duplikate |
| IP-Adressen / Standardrouten | `::1`, `127.0.0.1` / `[]` |
| TCP (Internet, DNS-Server, Router, Host-SMB, Canary-Listener), DNS | alle `blocked` |
| Kindprozess | alle `blocked`, `child_ok` |
| fehlende / nicht blockierte Proben | `[]` / `[]`; Pflicht-Basislinie vollständig |
| Grafik / PnP-Display | `[]` / `[]` |
| Gast-RAM | 4094 MB |
| Konfiguration | `04-rendered-config-pass-probes.wsb.xml`, bis auf Lauf-ID identisch mit den Läufen 133424/145619 |

Die Adapter-Ausnahme hat in der Serie **keine** unerwarteten Ergebnisse verursacht: gleiche vier
Datensätze wie in beiden Vorläufen, alle unabhängigen Kanäle sauber.

## Abbruch und Strg+C (Bericht `20261101-161850-cancel-live.json`)

Skript [live-20261101-full/wsb_cancel_live.py](live-20261101-full/wsb_cancel_live.py) = Skript
vom 31.10. (gleiche Fälle, gleiche Zeitpunkte: hängender Test, Auslösung nach 60 s), ergänzt nur
um einen Halt: Wäre der Stopp des Abbruchlaufs nicht bestätigt oder eine Sandbox gelistet
geblieben, wäre der Strg+C-Lauf **nicht** gestartet worden (`stop_failed`, manuelle Kontrolle).

| Lauf | erwartet | beobachtet | Dauer | Stopp | danach `wsb list` |
|---|---|---|---|---|---|
| Abbruch (`cancelled` nach 60 s) | `cancelled`, gestoppt | `cancelled`, `stopped: true`, Ereignis `stopped and verified: ['1e49d420…']` | 106,8 s | verifiziert | leer |
| Strg+C (`KeyboardInterrupt` nach 60 s in der Überwachung) | Stopp zuerst, dann Weitergabe | `raised_after_cleanup: true` | 107,5 s | Liste leer | leer |

> **WSB9-3:** In der Strg+C-Zeile ist „Liste leer“ die einzige gespeicherte Stoppbeobachtung –
> kein lauf-intern verifizierter Stopp (siehe
> [CORRECTION_WSB9-3_STOP_EVIDENCE.md](CORRECTION_WSB9-3_STOP_EVIDENCE.md)).

Eingabeordner beider Läufe nach dem Lauf: Projekt = Quelle, `wsb_guest.py` = Repository-Stand;
Ausgabeordner leer (kein Ergebnis gelesen). Diese beiden Läufe nutzen keine Canaries/Listener
(nur hängender Test).

## Nach der Serie

| Prüfung | Ergebnis |
|---|---|
| `wsb list` | leer |
| Prozesse | Broker (neue PID) und `vmmemCmZygote` (PID 12260 unverändert) |
| Canaries Profil / `host-canary\` | 0 / 0 |
| Werkzeugordner | Digest = Manifest |
| Laufdaten | `runs\`, `sources\`, `reports\` der 10 Läufe erhalten; nichts bereinigt |

## Grenzen (unverändert)

- `forged-valid`: gefälschtes gültiges Ergebnis wird nicht erkannt (Rückkanal ist Gastdaten).
- Netzwerkfakten sind gastgemeldet; hostseitig beobachtet nur der Canary-Listener.
- Ein Stopp ist nicht unter allen Umständen garantiert; bei unklarem Stopp `stop_failed` und Halt.
- vGPU-an nur simuliert; echte Gegenprobe ([Plan](vgpu-control/VGPU_CONTROL_PLAN.md)) offen.
- Handgeöffnete/parallele Sandboxen: akzeptierte Grenze, exklusiv betreiben.
- `17b8c5c` und `716eaac` nicht unabhängig geprüft; Freigabe der Sandbox-Sicherheit offen bis
  WSB9-EXT.
