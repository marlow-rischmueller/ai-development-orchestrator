# Nachweise: Git-Konsolidierung und Release-Vorbereitung

28.10.2026. Ergebnis/Entscheidungspunkt: [GIT_CONSOLIDATION.md](../../GIT_CONSOLIDATION.md).
Release- und Einführungsplan: [RELEASE_PREPARATION.md](../../RELEASE_PREPARATION.md).

## Eingecheckte Bestandsaufnahme

- `refs-before-integration.json`: alle 19 benannten refs nach Anweisungsmigration
  (12 lokale Branches, 6 Remote-Branches und origin/HEAD); lange SHAs, beidseitige
  Commitzahlen und alle Commits außerhalb des ursprünglichen Entwicklungsstands 8421063.
- `ancestry-before-integration.tsv`: paarweiser `merge-base --is-ancestor` für alle
  damaligen lokalen Branches; Zeile ist vollständig in Spalte enthalten, wenn `yes`.
- `history-before-integration.txt`: vollständiger Graph aller damals referenzierten Commits.
  Die später aufgefundenen dangling WIPs fehlen absichtlich in diesem Ausgangsgraphen;
  sie sind inzwischen durch die im Abschlussbericht genannten Archivbranches gesichert.
- `release-preflight.txt`: tatsächliche Ausgabe der vier Release-Gates, ohne `--tag`.

Git-Lesebefehle: `status --porcelain=v1`, `for-each-ref`, `rev-list --left-right --count`,
`merge-base --is-ancestor`, `log --all --graph`, `show`, `diff`, `patch-id --stable`,
`worktree list --porcelain`, `stash list`, `fsck --full --no-reflogs`.
Remote-Lesen: `ls-remote --symref origin`, `gh pr list --state all --limit 100`,
`gh release list`. Live-Ergebnis: Remote-SHAs identisch zum Inventar; PRs/Releases leer;
keine Tags. Kein Push und keine Veränderung von Remote-Tracking-Referenzen.

## Test- und Buildnachweise

Prüfcommit: `a807d24a16cb628c3aa42c45bb01b71f0118289d`.
Aufruf: `.venv/Scripts/python.exe -m aido release-gates` (Windows-Host, alle
AIDO-Instanzen gestoppt/keine Python-AIDO-Prozesse vor Start). A 488 passed + 28 skipped,
B 191 passed; zusammen 679 passed, 28 skipped. A 396,94 s, B 195,72 s.
Ruff sauber, 96 Dateien formatiert; Exitcode 0. Der finale Dokumentationscommit ändert
keine Datei in `src/`, `tests/` oder `pyproject.toml` gegenüber diesem Prüfcommit.

Die Skip-Zahl entspricht der historischen Windows-Prüfung (POSIX-Rechte/Symlink-Grenzen).
Kein neuer Marker/Skip und keine entfernten Tests. Beide Auswahlen auf dem Host;
kein neuer Sandbox-Livenachweis. Kein neuer unabhängiger Gesamtreview.

Wheel-Bau: `python -m pip wheel --no-deps --wheel-dir .agent-output/release-wheel .`.
Erzeugt `aido_orchestrator-0.2.0-py3-none-any.whl` (331896 Bytes), SHA256:
`1b2b0bfd4883033f7c8a7e045d4afac88e36cfb34a1e4fa48fcde55c1941237e`.
Wheel-Metadaten/CLI-Einstieg/GUI-Dateien geprüft. Extrahierter Paket-Smoke mit `python -I`
und explizitem Paketpfad, bestehende venv-Abhängigkeiten: `0.2.0`, Schema 5, Protokoll 1,
`aido 0.2.0`, Exit 0. Keine Anwendung/DB oder stabile Installation gestartet.
Lokale ausführliche Logs/Smoke-Skripte bleiben ignoriert unter `.agent-output/`.
Das Wheel wurde nicht veröffentlicht; es ist ein lokales Buildartefakt.

Patchgleichheit Selbstentwicklung: `git diff 2fe55ae 1bbc247 -- src tests` und
`git show --format= 807fa8b -- src tests` haben dieselbe stabile Patch-ID
`c3090fa07dd214581ff663b8315571084b707c70`.

Historische Suite selbst aus JUnit gelesen: `.agent-output/coordination-e357032.xml`,
702 Fälle, Fehler 0, Failures 0, Skips 28, Suitezeit 601,140 s. Die Datei ist lokales
Laufartefakt, kein neu erzeugter Nachweis. Produktdiff `3bef448..8421063` ist leer.

## Sicherungen und begrenzte Hindernisse

Vor Integration: `.agent-output/pre-consolidation-20261028.bundle`, `git bundle verify`
bestanden; vollständige Geschichte der damaligen 22 refs einschließlich Worktree-HEADs.
SHA256 `4bf94ba63b00bec6e223a8c547476ce29505384d960da2f14d163b5225e0dc66`.
Dieses erste Bundle enthält die damals noch nicht referenzierten WIP-Objekte nicht.

Nach Abschluss wird zusätzlich `.agent-output/consolidation-ready-20261028.bundle`
mit `git bundle create ... --all` erstellt und verifiziert: alle nun referenzierten
Stände einschließlich Archivbranches und Abschlusscommit. Der danebenliegende
`consolidation-backup-manifest.json` enthält endgültige SHA256 und refs. Bei Fortsetzung
Manifest lesen, Hash vergleichen und `git bundle verify` ausführen. Sicherungen sind
lokal auf demselben Datenträger; keine Benutzerdaten-/Konfigsicherung und kein Cloud-Backup.
Wiederherstellung zunächst in einen neuen Clone aus dem Bundle, niemals per stillem
Reset/Force-Push oder über eine bestehende Arbeitskopie.

Sandboxgrenzen wurden regulär behandelt: Git-Ref-Schreiben, Remote-DNS, CIM und zwei
externe Worktree-Pfade brauchten reguläre Freigabe/Eskalation. Der erste pip-Versuch
scheiterte am nicht beschreibbaren Sandbox-Temp; der regulär freigegebene Host-Bau
gelang. Keine Umgehung und keine Windows-Sicherheitsänderung. Ein atomarer rein
additiver `update-ref --stdin`-Versuch scheiterte am Windows-Zeilenformat (`start?`),
ohne refs anzulegen; danach vier einzelne neue Sicherungsbranches regulär angelegt.
Die gefundenen WIPs sind keine Produktfreigabe; ihre Historie wird lediglich erhalten.
