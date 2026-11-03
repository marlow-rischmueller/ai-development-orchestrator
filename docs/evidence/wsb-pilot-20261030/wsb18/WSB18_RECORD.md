# WSB18 – Korrekturen zum externen Review WSB17-EXT (03.11.2026, abends)

Externes Review: `C:\Users\Darts\Projects\AIDO-Reviews\WSB17-EXT_20261103\REVIEW_RESULT_WSB17-EXT.md`
(auf `49d399f`, Code `c8190be`) – **CHANGES_REQUESTED**, WSB18-1…4 medium, WSB18-5/6 low,
`SUFFICIENT_FOR_24_STORED_ANSWERS: no`. Alle sechs Befunde wurden am Code nachvollzogen und
bestätigt. Branch `feat/windows-sandbox-pilot-20261030`, lokal; `main` = `fa22d4b` unverändert.

## 1. Befunde und Stand

| Id | Schwere | Korrektur | Stand |
|---|---|---|---|
| WSB18-1 | medium | `370496a`, `79bd9a2`, `d0ca696`: `run_series` lässt nichts zu ohne Release-Block im Manifest (`git_sha`, `digest`, `python`, `tools_digest`), der der laufenden Identität exakt entspricht. Die Identität ist fail-closed: genauer HEAD; **sauberer Umfang** `src`, `benchmarks/ollama`, `pyproject.toml` (keine geänderte, gestagte, unversionierte oder ignorierte Datei außer `__pycache__`/`.pytest_cache`/`.ruff_cache`); Digest über die Blob-IDs aller versionierten Dateien des Umfangs (Treiber, Sandbox, Gastcode, Suiten, Aufgaben, verdeckte Tests, Fixtures), worktree- und zeilenendenunabhängig; nur reguläre Dateien; alle geladenen `aido`/`aidobench`-Module stammen aus diesem Baum; gleiche Python-Version; Gastwerkzeuge = genehmigter Digest. Ohne Git: verweigert. `answers release` gibt den Block aus; `series_start` protokolliert ihn | **behoben** (unabhängig zu prüfen) |
| WSB18-2 | medium | `370496a`: `protocol.check_path` lässt je Pfadteil nur `[A-Za-z0-9_][A-Za-z0-9._-]{0,99}` zu, lehnt DOS-Gerätenamen auch mit Endung (`con.txt`, `NUL.log`, `aux.tar.gz`), `:` (ADS), `~` (8.3-Aliasse), Endpunkt/-leerzeichen, Nicht-ASCII, Steuerzeichen, Pfade > 200 Zeichen ab; geschützte/erlaubte Präfixe werden ohne Groß-/Kleinschreibung verglichen (`TESTS/…` umgeht `tests/` nicht mehr); beide Gründe zählen als `unsafe` | **behoben**; Windows-nativer Test: keine Datei, kein Gerät, kein Datenstrom angelegt |
| WSB18-3 | medium | `370496a`: Schwelle **ehrlich als weich** gekennzeichnet (Kommentar `WsbSettings`, `DISCLOSURE.host_output_bound = "soft: polled threshold and free-space floor, not a quota"` an jedem Ergebnis); neue, ebenfalls nur abgefragte **Untergrenze freien Host-Speichers** (10 GiB, `host_free_floor_bytes`) beendet den Lauf. **Keine harte Grenze.** Live-Beleg der Lücke: Fall `output-flood` (`2459f5e`, Lauf `20261103-113825`) schrieb **48 MiB** (`flood.bin`, 50 331 648 Byte) bei 16-MiB-Schwelle | **OFFEN** – harte Lösung braucht Nutzerentscheidung (§2) |
| WSB18-4 | medium | `370496a`: `ExclusiveLock` erzeugt und besitzt zusätzlich einen **benannten Mutex im Kernel-Namensraum `Global\`** (ein Objekt für alle Konten/Sitzungen); existiert er (beliebiges Konto) oder ist er nicht zugänglich → verweigert, nie gewartet, nie veraltet (stirbt mit dem letzten Handle). Datei-Sperre im Profil bleibt als zweite Schicht. Grenze: nicht kooperierende/hand gestartete Sandboxen nur best effort (TOCTOU zwischen letztem `wsb list` und `wsb start`) | **behoben für kooperierende Prozesse** (prozessübergreifend getestet; zweites Windows-Konto nicht verfügbar → Live-Plan L5) |
| WSB18-5 | low | `370496a`: `run_staged(pre_read=…)` prüft Eingabe-/Werkzeug-Digests **nach** verifiziertem Stopp, beendetem Client und bestandener Abschlussprüfung, **bevor** die Ergebnisdatei geöffnet wird; Fehlschlag → `integrity_failed`, nichts gelesen, Treiber hält an | **behoben** |
| WSB18-6 | low | `370496a`: volles `DISCLOSURE` (`trust`, `provisional`, `accepted=false`, `limitation`, `host_output_bound`) an jedem `answer_done`/`answer_unscored`-Datensatz und -Ergebnis und an jeder JSON-Zeile von `aidobench.evaluation` (`screen_advisory: true`) | **behoben** |

WSB13-2 (Restgrenze, aus dem Review bestätigt): blockierte native Aufrufe werden verlassen, nicht
abgebrochen; die Oplock-Probe war **inconclusive** (Gast erhält kein Batch-Oplock, Fehler 1) – der
Blockadepfad ist **nicht** live nachgewiesen. Bleibt offengelegt; s. Live-Plan L6.

### Interne Claude-Prüfung von `d0ca696` (Sonnet, read-only; kein Ersatz für ein unabhängiges Review)

APPROVE ohne kritische/hohe Befunde. Umgesetzt in `7cc1822` und `bb0cde9`:

| Id | Schwere | Befund | Korrektur |
|---|---|---|---|
| SUB18-M1 | medium | ignorierter `__pycache__` im Baum: ein gefälschter/veralteter Bytecode liefe am Quelltextvergleich vorbei | Release-Prüfung verlangt `python -X pycache_prefix=<Ordner außerhalb des Baums>` (In-Baum-Caches werden nie gelesen); Cache-Ausnahmen an Pfadteile gebunden |
| SUB18-M2 | medium | `git status` verbirgt `assume-unchanged`/`skip-worktree`, Stat-Cache, Clean-Filter | jede Datei auf der Platte per `git hash-object` = Commit-Blob (`7cc1822`); kein `filter`-Attribut im Umfang (`bb0cde9`) |
| SUB18-L1 | low | geerbte `GIT_*`-Variablen | entfernt (`7cc1822`) |
| SUB18-L2 | low | `git` könnte aus dem Baum aufgelöst werden | verweigert |
| SUB18-L3 | low | Prüfung nur einmal je Serie | vor **jeder** Antwort erneut; Änderung → Halt |
| SUB18-L4 | low | Whitelist lehnt auch harmlose Namen ab (`.gitignore`, Leerzeichen) | bewusst so (fail closed); zählt als `unsafe` |
| SUB18-L5 | low | `resolve()` außerhalb `try` | Fehler → „resolves outside“ |
| SUB18-L6 | low | Speicherprüfung nicht über den Inspector | Lauf-Ordner ist laut `check_pilot_root` lokal und fest; dokumentiert |
| SUB18-L3b | low | Interpreter/stdlib/site-packages nur über die Versionszeichenkette gebunden (`.pth`/`sitecustomize` der venv) | **offengelegt** (Betreiberumgebung) |
| – | – | `wsb_pilot` ist nicht release-gebunden | dokumentiert: der Pilot führt nur vertrauenswürdige Fälle aus |

## 2. WSB18-3 – Varianten für eine harte Begrenzung

| Variante | Harte Grenze? | Aufwand | Voraussetzung | Bewertung |
|---|---|---|---|---|
| A. Ausgabefreigabe auf einem **eigenen VHDX-Volume fester Größe** (z. B. 256 MiB, NTFS, eigener Laufwerksbuchstabe; Pilot-Wurzel `runs\…\out` dort) | **ja** – Dateisystem des Volumes kann nicht größer werden | klein im Code (Pfad + Prüfung „Volume-Größe ≤ Grenze“ vor jedem Start) | VHDX anlegen/einbinden braucht **einmalig Administratorrechte** (`New-VHD`/`Mount-VHD` oder `diskpart`); Einbindung bis Neustart | **empfohlen**, braucht Nutzerfreigabe (Admin, Systemänderung auf Zeit) |
| B. **Keine beschreibbare Freigabe**: Ergebnis über die Standardausgabe von `wsb exec`, Host liest höchstens N Byte aus einer Pipe | ja (Host-Speicher) | mittel (Gast-Runner, Launcher, Ergebnisweg) | **ungeklärt**, ob `wsb exec` die Gastausgabe überhaupt an den Host weitergibt (Hilfe nennt es nicht) → Live-Probe L4 (1 Start) | Kandidat; beseitigt zugleich WSB13-2 und die ADS/Hardlink-Fläche der Ausgabe |
| C. Ergebnis über **Exit-Codes** mehrerer `wsb exec`-Aufrufe | ja | hoch, langsam | Live-Probe | verworfen (zu umständlich) |
| D. NTFS-Kontingente / FSRM | ja | – | Administrator; FSRM nur Server | verworfen (globale Systemänderung) |
| E. **Weiche Grenze + Untergrenze freien Speichers** (umgesetzt) | **nein** | – | ausdrückliche Annahme des Restrisikos durch den Nutzer | Zwischenstand; Schaden = vorübergehende Belegung freien Host-Speichers bis zur nächsten Abfrage (beobachtet: 48 MiB in einem Abfrageintervall) |

## 3. Tests (Windows 11, `.venv` Python 3.13.16)

- 57 neue/geänderte Tests; **Gegenprobe: alle 57 scheitern an `c8190be`** (2 weitere ausgewählte
  Tests bestehen dort erwartungsgemäß: ein bestehender Lock-Test, `MINITASK/x.py` war schon vorher
  abgelehnt).
- Relevante Dateien auf dem Arbeitsstand von `370496a`: **637 passed / 4 skipped**
  (`test_wsb_sandbox`, `_config`, `_nofollow`, `test_wsb13`, `test_wsb18`, `test_wsb_answer_driver`,
  `test_ollama_worker_v2_campaign`, `_evaluation`, `_campaign`, `test_ollama_benchmark`).
- Code-Endstand **`bb0cde9`**: Suite A **1378 passed / 33 skipped / 214 deselected** (12:38 min,
  Worktree `aw19`, Basetemp außerhalb des Baums); relevante Dateien **644 passed / 4 skipped**.
  Ein Suite-A-Lauf auf `d0ca696` wurde zugunsten des Endstands **abgebrochen** (Teilprotokoll
  `suiteA-d0ca696.log` im Paket, kein Ergebnis). SUB18-Gegenprobe: 7/7 neue Tests scheitern an
  `d0ca696`. Suite B nicht ausgeführt: keine `loopback`/`git_transport`-Tests berührt; die neuen
  Git-Tests nutzen nur lokale Temp-Repos.
- Ruff, Format, `git diff --check` sauber.
- Release-Identität von `d0ca696` im Hauptbaum und in frischem Worktree identisch
  (`0a1d748e…`, 376 Dateien).

## 4. Keine Live-Starts in dieser Runde

Auftragsgemäß keine neue Sandbox, keine Modellantwort ausgeführt. Begrenzter Plan für die noch
nötigen Gegenproben: [WSB18_LIVE_PLAN.md](WSB18_LIVE_PLAN.md).

## 5. Externes Paket WSB18-EXT

`C:\Users\Darts\Projects\AIDO-Reviews\WSB18-EXT_20261103\AIDO_review_WSB18-EXT_776c03b.zip`, sha256 `a38aff4b20510e8fd64d1d7a8081988fa69479a605f66fc6b41fa00dbf2b091c`, REVIEWED_SHA `776c03b` (Code `bb0cde9`), 842 Dateien, Manifest geprüft; enthält Git-Bundle, Release-Identität (`fab1013d…`, 376 Dateien), Rohprotokolle (Suite A, Live-Läufe, Journale, `runs/<id>/`), keine Modellantworten; Datenschutz-Scan: nur synthetische Test-Token in Tests. Auftrag `REVIEW_TASK_WSB18-EXT.md` daneben; Ergebnis als `REVIEW_RESULT_WSB18-EXT.md` dorthin. Ein vorbereitetes Paket ist keine bestandene Prüfung. Codex nicht versucht (Limit bis 04.11.2026 17:56).
