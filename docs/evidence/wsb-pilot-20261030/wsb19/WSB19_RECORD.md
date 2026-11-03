# WSB19 – Variante A (Ausgabe-VHDX) umgesetzt, offline geprüft (03.11.2026, spät)

Nutzerentscheidung (03.11.2026): WSB18-3 über **Variante A** (eigenes VHDX fester Größe) lösen;
Variante B nur, wenn nachweislich einfacher und gleich sicher; **Variante E nicht freigegeben**;
kein VHDX anlegen/einbinden/formatieren ohne ausdrückliche Freigabe; keine Live-Starts.

## 1. Ergebnis

- **Variante A geeignet** – Bewertung, Sicherheitsanforderungen, Einrichtungs- und Rückbauplan:
  [VHDX_OUTPUT_VOLUME.md](VHDX_OUTPUT_VOLUME.md). Admin-Rechte: einmalig (Anlegen/Formatieren)
  **und nach jedem Neustart** (Einbinden), außer eine geplante Startaufgabe wird gesondert freigegeben.
- **Variante B verworfen** (laut Microsoft gibt `wsb exec` keine Prozessausgabe zurück; unsere
  Implementierung verwirft sie bewusst) – keine Probe.
- **Code** (ohne Admin, ohne Systemänderung): `90c8bf8` (Volume-Prüfung, Layout
  `<W:>\AIDO-WSB-OUT\<id>\out`, Pflicht für die Antwortausführung, Release-Bindung der
  Spezifikation), `8c0a819` (Pilotfall `volume-fill`, `host_exposure`, `volume-spec`),
  `1c20fd2` (interne Prüfung SUB19).
- **Kein VHDX erstellt, keine Live-Starts, keine Modellantwort ausgeführt.**

## 2. Interne Claude-Prüfung (Sonnet, read-only; kein Ersatz für ein unabhängiges Review)

Auf `8c0a819`: APPROVE für den Code (keine kritischen/hohen Befunde); Korrekturen in `1c20fd2`
bzw. im Plan:

| Id | Schwere | Befund | Stand |
|---|---|---|---|
| SUB19-M1 | medium | „hart/fixed“ behauptet, Code prüft nur Größe + Bustyp; VHDX auf Netz/Wechselmedium meldet ebenfalls Bustyp 15 | Gerät „Msft / Virtual Disk“ zusätzlich geprüft; Formulierung „bounded by the size of the dedicated output volume“; Lage/Typ des VHDX per `Get-DiskImage` in der Einrichtung |
| SUB19-M2 | medium | ACL im Plan zu weit (geerbte Benutzer-Einträge) | `icacls /inheritance:r /grant:r` nur `darts`, SYSTEM, Administratoren |
| SUB19-M3 | medium | Laufwerksbuchstabe nach Neustart nicht garantiert | Prüf-/Setzschritt ergänzt; Treiber verweigert bei Abweichung (fail-closed) |
| SUB19-L1 | low | Volume-Prüfung in `recheck_staged` nach dem Auflösen | Volume zuerst |
| SUB19-L2 | low | TOCTOU zwischen mehreren Abfragen desselben Buchstabens | dokumentiert (Umhängen braucht Admin; Handle während des Laufs) |
| SUB19-L3 | low | `CloseHandle` ohne `argtypes` | ergänzt |
| SUB19-L4 | low | `volume-spec` liest die Identität vom selben Laufwerk | Hinweis zur Kontrolle, Obergrenze 8192 MiB |
| SUB19-L5 | low | Pilot ohne Volume fällt still zurück | `output_location` je Ergebnis |
| SUB19-L6 | low | veralteter Kommentar; `volume-fill` beweist die Grenze nur, wenn der Gast schneller als die Abfrage füllt | Kommentar korrigiert; Nachweiskriterium im Live-Plan |
| SUB19-L7 | low | alte Ausgaben füllen das Volume; Indizierung/Sicherung | Betrieb und Ausschlüsse im Plan |

## 3. Tests (Windows 11, `.venv` Python 3.13.16)

- Relevante Dateien auf `1c20fd2`: **669 passed / 4 skipped**; Ruff, Format (156 Dateien),
  `git diff --check` sauber; Suite A **1403 passed / 33 skipped / 214 deselected** (12:17 min,
  Worktree `aw20`). Läufe auf `90c8bf8` und `8c0a819` wurden zugunsten des Endstands
  abgebrochen (Teilprotokolle im Paket, kein Ergebnis).
- Neue Offline-Negativtests: falscher Bustyp/Gerät/Laufwerkstyp/Dateisystem/Label/Serie/GUID,
  Übergröße, zu wenig frei, fehlende/fehlerhafte/geänderte Spezifikation, falscher Ordnername,
  Volume-Tausch zwischen Staging und Start, echtes Systemlaufwerk wird abgelehnt, Ausgabe liegt
  nur auf dem Volume, `volume-fill` ohne Volume verweigert, `volume-spec`-Prüfungen.
- Gegenprobe: Die neuen Tests verwenden die neuen Schnittstellen (`check_output_volume`,
  `VolumeFacts`, Release-Schlüssel `output_volume`); am Vorstand scheitern sie daher bereits beim
  Import/Fixture – kein aussagekräftigerer Gegenbeweis möglich.

## 4. Vorbereitung der 47 Antworten (ohne Ausführung)

- Exporte vollständig: 47 Antworten (12 Modelle; `qwen3.8:27b` 19, `qwen3-coder:30b` 8, je 2 für 10
  weitere), alle hash-gebunden, alle parsen, Referenzzahl für alle 19 Aufgaben vorhanden, keine
  doppelten Schlüssel/Modell×Aufgabe, keine unbekannten Digests, kein `W2-M5`, Screening ohne
  Treffer, `approval: null` überall.
- Zusammengeführt: `%LOCALAPPDATA%\AIDO\benchmark-import\run47-20261103\` (Manifest + 47 Dateien,
  `plan` ok). **Geplante Sandbox-Läufe: 94** (sichtbare + verdeckte Tests je Antwort). Keine
  dieser Antworten wurde je ausgeführt (nur die zwei Referenz-Journale existieren).
- Auswertungskette (`aidobench.evaluation`, `answers summary`) auf dem Manifest mit leerem Journal
  geprüft: alle 47 korrekt `not_run`/`unscored`, Offenlegung vollständig.

## 5. Externes Paket WSB19-EXT

`C:\Users\Darts\Projects\AIDO-Reviews\WSB19-EXT_20261103\AIDO_review_WSB19-EXT_440f593.zip`, sha256 `abe7630411ec89b194d92bee1db49a8315ce956506edad73b82abb5cbf50168b`, REVIEWED_SHA `440f593` (Code `1c20fd2`), 849 Dateien, Manifest geprüft; Git-Bundle, Rohprotokolle, keine Modellantworten (Datenschutz-Scan: nur synthetische Test-Token); Ergebnis als `REVIEW_RESULT_WSB19-EXT.md` dorthin. Ein vorbereitetes Paket ist keine bestandene Prüfung. Codex nicht versucht (Limit bis 04.11.2026 17:56).
