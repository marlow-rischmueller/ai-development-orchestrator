# Codex-Runde WSB10-CODEX-R1 – Protokoll und Bewertung des Autors (02.11.2026)

Erste von höchstens zwei freigegebenen Runden (Nutzerauftrag 02.11.2026).

| Feld | Wert |
|---|---|
| Auftrag | [review-request-WSB10-CODEX-R1.md](review-request-WSB10-CODEX-R1.md), sha256 `4e4b614e…3ce9` |
| Ergebnis (wörtliche Kopie) | [codex-review-WSB10-CODEX-R1-d669c03.md](codex-review-WSB10-CODEX-R1-d669c03.md), sha256 `65445417b38aa2625ef5e09a170d13023c375e671001f09ee2843c64657dc317` = Original in `C:\Users\Darts\Projects\AIDO-Reviews\WSB10-CODEX-R1_20261102\` |
| Mitschrift (lokal, nicht in Git) | `…\WSB10-CODEX-R1_20261102\codex-transcript.txt`, sha256 `d3c0c0973ab184be9a44634be1d6e9e2a2e27a02aec07058c670f808428b4bf4` |
| Aufruf | Codex CLI 0.166.0, `codex exec -s read-only --ephemeral -C C:\Users\Darts\Projects\aw10c` (detached `d669c03`, sauber), Auftrag per stdin, 17:52–18:03 UTC, exit 0 |
| Geprüft | `d669c03109d9fceee93769a60256a3d7458b3be9`, Bereich `b84926a..d669c03` + vollständige Sandbox-Dateien |
| Urteil | **CHANGES_REQUESTED**, `CONTEXT_COMPLETE: true` |
| Mitschrift-Prüfung | 33 Befehle; keine Sandbox, kein `wsb.exe`-Start/-Stopp, keine Freigabe, kein SUBST/`net use`, kein Zugriff auf `Z:` |

## Bewertung (am Code `d669c03` nachvollzogen) und Korrektur in `84d6a18`

| ID | Codex | Autor | Korrektur |
|---|---|---|---|
| WSB10-1 | teilweise behoben | bestätigt (wegen WSB11-1) | s. WSB11-1 |
| WSB10-2 | behoben | – | – |
| WSB10-3 | behoben (30/30, 30/0, 30/15 unabhängig nachgezählt) | – | – |
| WSB11-1 | medium | **bestätigt**: `\Device\Mup\…` aus `readlink` wurde als wurzelrelativ `C:\Device\Mup\…` geprüft (nicht vorhanden → „sicher“), danach folgte `realpath` dem echten Ziel | wurzelrelative und NT-Namensraum-Ziele werden ohne Raten abgelehnt; Tests mit `\Device\Mup`, `\Device\LanmanRedirector`, `\GLOBAL??\UNC`, `\x`, `/x` |
| WSB11-2 | medium | **bestätigt**: `continue` nach dem zweiten Blick übersprang Abbruch und Frist | zweiter Blick wird sofort entschieden (Verstoß/Fertig/`launch_error`) |
| WSB11-3 | medium (bedingt) | **bestätigt**: benannte Datenströme während des Laufs unsichtbar; ohne `done` nie geprüft | jeder Blick öffnet jeden Eintrag relativ zum gehaltenen Ordner-Handle (`NtCreateFile` mit `RootDirectory`, `FILE_OPEN_REPARSE_POINT`), zählt alle Ströme; benannte Ströme (auch am Ordner selbst) und Hardlinks sind sofort Verstöße |
| WSB11-4 | medium | **bestätigt** (vertrauter Host, aber unnötiger Zugriff): `build_tools` schrieb das Manifest per Pfad; vorbereitetes Abbruchskript las/schrieb ohne Kettenprüfung | Kettenprüfungen vor Lesen/Anlegen/Schreiben, Manifest ohne Linkverfolgung gelesen, Bericht exklusiv angelegt |
| WSB11-5 | low | **bestätigt**: Rekorder zählte folgendes `CreateFileW` nicht als „folgend“ | `create` im Prädikat; Test mit regulärem Dateiziel (übersprungen ohne Symlink-Recht); falsch benannter ADS-Test umbenannt, Lauf-ADS-Tests ergänzt |

Gegenprobe der neuen WSB11-Tests am Stand `d669c03` (temporärer Worktree, danach entfernt):
13 scheitern (u. a. viermal „DID NOT RAISE“ bei NT-Zielen, zweimal `host_timeout` statt
`output_violation` bei Datenströmen, zweimal `PermissionError` beim Öffnen **durch** die
Manifest-Junction = Zugriff über den Link), 3 davon nur über fehlende neue API (`strict`,
`open_entry`).

Tests auf `84d6a18`: WSB-Dateien **379 passed, 3 skipped** (Symlink-Recht), Harness 5/5,
Ruff/Format/`git diff --check` sauber; Suite A siehe [WSB10_RECORD.md](WSB10_RECORD.md).
Nächster Schritt: zweite und letzte freigegebene Runde WSB10-CODEX-R2 auf `84d6a18`.
