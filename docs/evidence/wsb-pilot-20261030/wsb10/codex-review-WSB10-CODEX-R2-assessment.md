# Codex-Runde WSB10-CODEX-R2 – Protokoll, Bewertung und Entscheidung (02.11.2026)

Zweite und **letzte** freigegebene Runde dieses Zyklus. Keine weitere Codex-Runde ohne neue
Freigabe.

| Feld | Wert |
|---|---|
| Auftrag | [review-request-WSB10-CODEX-R2.md](review-request-WSB10-CODEX-R2.md), sha256 `603b6e74…39fb` |
| Ergebnis (wörtliche Kopie) | [codex-review-WSB10-CODEX-R2-84d6a18.md](codex-review-WSB10-CODEX-R2-84d6a18.md), sha256 `2747deb03714d07098e90837db0d31defc77c2220a93a53af99f4e504c6e76bd` = Original in `C:\Users\Darts\Projects\AIDO-Reviews\WSB10-CODEX-R2_20261102\` |
| Mitschrift (lokal, nicht in Git) | `…\WSB10-CODEX-R2_20261102\codex-transcript.txt`, sha256 `d1d2ea2208a756df1a46314911be58de08cb423401dccc212a262d1824ed364b` |
| Aufruf | Codex CLI 0.166.0, `codex exec -s read-only --ephemeral -C C:\Users\Darts\Projects\aw10c` (detached `84d6a18`, sauber), 18:46–18:55 UTC, exit 0 |
| Geprüft | `84d6a180ebdb8243e9e4a7804c743eb54d8647dd`, `d669c03..84d6a18` + Gesamtzyklus `b84926a..84d6a18` |
| Urteil | **CHANGES_REQUESTED** (ein medium), `CONTEXT_COMPLETE: true` |
| Mitschrift-Prüfung | 35 Befehle; keine Sandbox, kein `wsb.exe`-Start/-Stopp, keine Freigabe, kein SUBST, kein Zugriff auf `Z:` |

## Status aller Befunde laut R2

WSB10-1/2/3, WSB11-1, WSB11-2, WSB11-4 **FIXED**; WSB11-5 FIXED für den gemeldeten Fehler;
WSB11-3 **teilweise** (wegen WSB12-1). Kein kritischer oder hoher Befund in irgendeiner Runde.

## Neue Befunde, Bewertung des Autors, Korrektur in `3c13416` (nicht mehr unabhängig geprüft)

| ID | Codex | Autor | Korrektur |
|---|---|---|---|
| WSB12-1 | medium | **bestätigt und am Code `84d6a18` reproduziert**: `len(name) * 2` ist für Zeichen außerhalb der BMP zu kurz; Datei „verschwand“, ihre Größe fiel weg, Übergröße/ADS endeten als `host_timeout` | exakte UTF-16-Länge; Namen mit `surrogatepass` dekodiert, unpaarige Surrogate = Verstoß; verschwundene Einträge zählen mit gelisteter Größe; Tests (Übergröße und ADS mit Emoji-Namen ohne `done`, exakte Öffnung, Surrogat) |
| WSB12-2 | low | bestätigt (Handle-/fd-Lecks bei Unterbrechung; keine Sicherheitswirkung, VM-Bereinigung lief) | Handle wird von Windows direkt in ein Objekt des Aufrufers geschrieben und im `finally` geschlossen (`OutputWatch.entry`); `_fd_of_regular` schließt Handle bzw. fd bei jeder Ausnahme; `result.json` wird über das eigene Handle gelesen (`ReadFile`). **Restgrenze:** Python kann eine asynchrone Unterbrechung zwischen Rückkehr von `CreateFileW` (pfadbasierte Hostöffnungen) und der Übernahme nicht vollständig ausschließen – schlimmstenfalls bleibt ein Handle bis Prozessende offen |
| WSB12-3 | low | bestätigt | Rekorder erfasst `NtCreateFile` (Name, Root-Handle, Zugriff, Optionen); Lauftest prüft „nur nicht folgende Metadatenöffnungen relativ zu einem gehaltenen Handle“; Mutationskontrolle ohne `FILE_OPEN_REPARSE_POINT` wird erkannt |
| WSB12-4 | info | bestätigt | Kommentare und `WINDOWS_SANDBOX_PILOT.md` angeglichen |

Gegenprobe am Stand `84d6a18`: beide WSB12-1-Lauftests scheitern dort (`host_timeout`), der
Test der exakten Öffnung scheitert über fehlende neue API. Tests auf `3c13416`: WSB-Dateien
**387 passed, 3 skipped**, Harness 5/5, Ruff/Format/`git diff --check` sauber.

## Entscheidung zu den Live-Prüfungen (Auftrag §5/§7)

- Der Stand ist **nicht unabhängig freigegeben**: R2 meldete einen medium-Befund; dessen
  Korrektur (`3c13416`) wurde nur vom Autor geprüft (Tests, Gegenprobe).
- Die synthetischen Live-Läufe werden trotzdem durchgeführt. Begründung: (1) R2 bestätigte
  alle Befunde zu Hostzugriffen über Links (WSB10-1/2, WSB11-1/4) als behoben; (2) WSB12-1
  betrifft die Größen-/Stromzählung bei Namen außerhalb der BMP, die kein synthetischer Fall
  verwendet; (3) die Läufe enthalten ausschließlich synthetische Projekte, keine privaten
  Daten, keine Worker-Antworten; (4) offene Fragen aus beiden Runden (Links/ADS über die
  Freigabe, Verhalten echter Stopps) lassen sich nur live klären. Abbruchregeln des Auftrags
  gelten unverändert.
