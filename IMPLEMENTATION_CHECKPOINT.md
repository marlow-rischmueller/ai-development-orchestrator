# Nachtrag: Push und lokales Aufräumen (06.12.2026)

Keine Code-Änderung; der Arbeitsstand unten (03.11.2026) gilt unverändert.

- **Gepusht (Nutzer):** `feat/windows-sandbox-pilot-20261030` (`7d7832f`, mit Upstream) sowie die
  enthaltenen Zwischen-Branches `docs/git-closeout-20261029`, `refactor/quality-phase1-20261029`,
  `prep/ollama-phase2-20261029`, `feat/ollama-integration-20261029`,
  `codex/sandbox-reviewer-v2-20261030`, `feat/ollama-local-workers-reviewers-20261030`
  (geprüft: Remote-SHAs = lokale SHAs). `main` = `fa22d4b` unverändert.
- **Entfernt (Freigabe Nutzer):** saubere detached Worktrees `C:\Users\Darts\aobw`, `aohy`, `aost`
  (Commits in Branches enthalten) und Worktree `.worktrees/codex-sbv2` (Branch gepusht); alte
  ignorierte `.pytest-running-*.log` und `.pytest-failures.log`. Die Diagnose
  `tmp/sandbox-diagnosis/result.json` aus `codex-sbv2` liegt jetzt unter
  `AIDO-Umfeld\Reviews\codex-sbv2-sandbox-diagnosis-20261030\`. Rest: `.worktrees/codex-sbv2/.pt`
  war für das Konto `darts` gesperrt (Sandbox-ACL); vom Nutzer als Administrator gelöscht.
- Hinweise auf `aobw`/`aost`/`aohy`/`codex-sbv2` in älteren Abschnitten sind damit historisch.
  Keine Branches gelöscht; `aobw-wv2` und die Worktrees der stabilen Installation unverändert.
- **Ordner zusammengelegt (Freigabe Nutzer):** AIDO-Nebenordner liegen jetzt gesammelt unter
  `C:\Users\Darts\Projects\AIDO-Umfeld\`. Ältere Pfadangaben in diesem Dokument und in
  Nachweisen sind historisch und so umzulesen:
  `Projects\AIDO-Reviews` → `AIDO-Umfeld\Reviews`; `Projects\AIDO-Pilot` → `AIDO-Umfeld\Pilot`;
  `Projects\AIDO-Status` → `AIDO-Umfeld\Status`; `Projects\aobw-wv2` → `AIDO-Umfeld\Worktrees\aobw-wv2`
  (per `git worktree move`, weiterhin `a2eecd1`); `Projects\AIDO-GitHub-Demo`, `AIDO-GitHub-Demo-Home`,
  `AIDO-Praxis-Test`, `AO-Testprojekt` → `AIDO-Umfeld\Testprojekte\…`. `AIDO-GitHub-Demo-Home`
  enthält absolute Pfade in `aido.db` und ist damit nur noch Archiv. Leere Hülle `Projects\aw18` und
  `.worktrees\` entfernt (gesperrter `.pt`-Rest vom Nutzer gelöscht). Das Repo `Projects\AIDO`
  bleibt am Ort (venv, stabile Installation und Sitzungsdaten hängen am Pfad).

---

# Aktueller Arbeitsstand: Variante A (Ausgabe-VHDX) umgesetzt, Einrichtung wartet auf Freigabe (03.11.2026, spät)

**Strategische Priorität (unverändert):** AIDO nur als Werkzeug; Ziel ist die schnellstmögliche
sichere objektive Bewertung der 47 gespeicherten Antworten – [STRATEGIC_PRIORITY_2026-11-03.md](docs/STRATEGIC_PRIORITY_2026-11-03.md).
Dartssoftware in separater Session; `CustomDartSoftware` unverändert.

Branch `feat/windows-sandbox-pilot-20261030` (lokal). **Code `1c20fd2`**, danach nur Doku.
`main` = `fa22d4b` unverändert. Nachweis: [WSB19_RECORD.md](docs/evidence/wsb-pilot-20261030/wsb19/WSB19_RECORD.md),
Bewertung + Einrichtungsplan [VHDX_OUTPUT_VOLUME.md](docs/evidence/wsb-pilot-20261030/wsb19/VHDX_OUTPUT_VOLUME.md),
Live-Plan [WSB19_LIVE_PLAN.md](docs/evidence/wsb-pilot-20261030/wsb19/WSB19_LIVE_PLAN.md).

- **Entscheidung Nutzer:** Variante A; B nur falls einfacher und gleich sicher (verworfen: `wsb exec`
  liefert keine Ausgabe); E nicht freigegeben; VHDX erst nach ausdrücklicher Freigabe.
- **Commits:** `90c8bf8` Ausgabe auf genehmigtem Volume (GUID/Serie/Label/NTFS/fest/Bustyp 15/
  Größe ≤ Maximum/frei ≥ Minimum; Prüfung in Preflight, Staging, vor jedem Start; Pflicht für
  Antworten; Release-Schlüssel `output_volume`); `8c0a819` Pilotfall `volume-fill`, `host_exposure`,
  `volume-spec`; `1c20fd2` interne Prüfung SUB19 (Gerät „Msft/Virtual Disk“, Formulierung, Reihenfolge).
- **Tests:** Suite A `1c20fd2` 1403/33/214; relevante Dateien 669 passed/4 skipped; Ruff/Format/
  `git diff --check` sauber.
- **Admin:** Konto `darts` ist kein Administrator → Anlegen/Formatieren einmalig, Einbinden nach
  jedem Neustart mit Admin-Konto (oder gesondert freizugebende Startaufgabe).
- **47 Antworten vorbereitet** (nicht ausgeführt): `%LOCALAPPDATA%\AIDO\benchmark-import\run47-20261103\`,
  vollständig, keine Duplikate, 94 Sandbox-Läufe geplant.
- **Externes Paket WSB19-EXT:** `C:\Users\Darts\Projects\AIDO-Umfeld\Reviews\WSB19-EXT_20261103\AIDO_review_WSB19-EXT_440f593.zip`, sha256 `abe7630411ec89b194d92bee1db49a8315ce956506edad73b82abb5cbf50168b`, REVIEWED_SHA `440f593` (Code `1c20fd2`), 849 Dateien, Manifest geprüft; Git-Bundle, Rohprotokolle, keine Modellantworten (Datenschutz-Scan: nur synthetische Test-Token); Ergebnis als `REVIEW_RESULT_WSB19-EXT.md` dorthin. WSB18-EXT bleibt als Nachweis des Vorstands erhalten.
- **Gate für die 47 Antworten: geschlossen** – fehlend: (1) Freigabe + Einrichtung des VHDX,
  (2) unabhängiges Review (WSB19-EXT oder Codex ab 04.11. 17:56) ohne offene k/h/m-Befunde,
  (3) Live-Plan V0–V4 (14 Starts) auf dem geprüften SHA mit Volume.

---

# Aktueller Arbeitsstand: WSB18 (externes Review WSB17-EXT) bearbeitet, Gate weiter geschlossen (03.11.2026, abends)

**Strategische Priorität (unverändert):** AIDO nur als Werkzeug; Ziel ist ein sicherer, unabhängig
geprüfter Ausführungsweg für die vorhandenen Modellantworten – [STRATEGIC_PRIORITY_2026-11-03.md](docs/STRATEGIC_PRIORITY_2026-11-03.md).
Die Dartssoftware wird in einer **separaten Claude-Code-Session** entwickelt; diese AIDO-Session
ändert nichts an `CustomDartSoftware`.

Branch `feat/windows-sandbox-pilot-20261030` (lokal). **Code `bb0cde9`**, danach nur Doku.
`main` = `fa22d4b` unverändert. Nachweis: [WSB18_RECORD.md](docs/evidence/wsb-pilot-20261030/wsb18/WSB18_RECORD.md),
Live-Plan [WSB18_LIVE_PLAN.md](docs/evidence/wsb-pilot-20261030/wsb18/WSB18_LIVE_PLAN.md).

- **Externes Review WSB17-EXT** (auf `49d399f`): CHANGES_REQUESTED, WSB18-1…4 medium, 5/6 low; alle
  am Code bestätigt.
- **Commits:** `370496a` WSB18-1…6; `79bd9a2`/`d0ca696`/`7cc1822`/`bb0cde9` Härtung der
  Release-Bindung (Blob-IDs, Caches, `hash-object`, `GIT_*`, `pycache_prefix`, Filter, Neuprüfung je
  Antwort; interne Claude-Prüfung SUB18: APPROVE mit M1/M2 → behoben).
- **Stand:** WSB18-1, -2, -5, -6 behoben; WSB18-4 behoben für kooperierende Prozesse (globaler
  Mutex; zweites Konto nicht testbar); **WSB18-3 OFFEN** (Ausgabegrenze nur weich; Live-Beleg 48 MiB
  bei 16-MiB-Schwelle) – Varianten A (VHDX fester Größe, einmalig Admin) / B (`wsb exec`-Ausgabe,
  Live-Probe) / E (Restrisiko ausdrücklich annehmen) brauchen eine **Nutzerentscheidung**.
- **Tests:** Suite A `bb0cde9` 1378/33/214; relevante Dateien 644 passed/4 skipped; Gegenproben
  57/57 (WSB18) + 7/7 (SUB18) scheitern am Vorstand; Ruff/Format/`git diff --check` sauber.
- **Codex:** Limit bis 04.11.2026 17:56 – nicht versucht. Externes Paket **WSB18-EXT**: `C:\Users\Darts\Projects\AIDO-Reviews\WSB18-EXT_20261103\AIDO_review_WSB18-EXT_776c03b.zip`, sha256 `a38aff4b20510e8fd64d1d7a8081988fa69479a605f66fc6b41fa00dbf2b091c`, REVIEWED_SHA `776c03b` (Code `bb0cde9`), 842 Dateien, Manifest geprüft; enthält Git-Bundle, Release-Identität (`fab1013d…`, 376 Dateien), Rohprotokolle (Suite A, Live-Läufe, Journale, `runs/<id>/`), keine Modellantworten; Datenschutz-Scan: nur synthetische Test-Token in Tests.
- **Keine Live-Starts, keine Modellantwort ausgeführt.** Gate für die 47 Antworten **geschlossen**:
  WSB18-3 offen, unabhängige Prüfung von `bb0cde9` fehlt, Live-Plan L0–L3 (13 Starts) nicht
  ausgeführt.
- **Betrieb ab jetzt:** Treiber nur aus einem sauberen detached Worktree auf dem geprüften SHA,
  `python -X pycache_prefix=<außerhalb>`; Release-Block per `answers release` ins Manifest.

---

# Aktueller Arbeitsstand: lokale Modelle gemessen, WSB17 behoben, Live-Nachweise, Gate wartet auf WSB17-EXT (03.11.2026, Tag)

**Strategische Priorität (Nutzer, dauerhaft ab 03.11.2026):** AIDO ist nur Werkzeug; nur noch
das, was den schnellsten sicheren Einsatz lokaler Coding-Modelle und die Zielanwendung voranbringt –
[STRATEGIC_PRIORITY_2026-11-03.md](docs/STRATEGIC_PRIORITY_2026-11-03.md). Alles andere zurückgestellt.

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). **Code `c8190be`**, danach nur
Doku. `main` = `fa22d4b` unverändert; keine Pushes, Merges, Branch-Löschungen.
Nachweise: [WSB17_RECORD.md](docs/evidence/wsb-pilot-20261030/wsb17/WSB17_RECORD.md),
[MEASUREMENTS_20261103.md](docs/ollama/MEASUREMENTS_20261103.md),
[LOCAL_MODEL_ASSESSMENT_20261103.md](docs/ollama/LOCAL_MODEL_ASSESSMENT_20261103.md).

- **Commits:** `7d579f0` Auswertemodul `aidobench.evaluation` (Tiers + hostseitiges Text-Screening,
  nur Lesen); `2459f5e` WSB17-1…4 (Codex WSB16-CODEX); `c8190be` SUB-M1/L1 (interne Claude-Prüfung).
- **Ollama (Nutzerfreigabe):** 0.40.13, 13 Modelle, Digests = Ledger, nichts installiert.
  27 Worker-v2-Aufrufe (`wv2-r1-20261103`: 12 = 2 Modelle × 6; `wv2-r2-q38-20261103`: 11 nur
  `qwen3.8:27b`) + 4 Reviewer-v2 (`rv2-20261103`); alle `stop`, GPU_FULL(_ATTESTED), nie zwei
  Modelle geladen. Budget: 23/36 Worker, 4/4 Reviewer. `W2-M5` gesperrt (W7 ungeklärt).
- **Inhaltsurteil** (1 blinder Claude-Bewerter, keine Ausführung): `qwen3.8:27b` 17 Aufgaben
  7A/7B/3C, ⌀ 62 (leicht ⌀ 79); `qwen3-coder:30b` 6 Aufgaben 0A/3B/3C, ⌀ 33 → gestoppt.
  Objektive Tests aller 47 Antworten **ausstehend** (Gate).
- **Codex:** WSB16-CODEX auf `a2eecd1` CHANGES_REQUESTED (WSB17-1/2 medium, 3/4 low) → behoben;
  Nachprüfung WSB17-CODEX scheiterte am **Codex-Limit (bis 04.11.2026 17:56)**, nicht wiederholt.
- **Tests:** Suite A `7d579f0` 1300/33/214, `2459f5e` 1310/33/214, `c8190be` 1312/33/214 (12:06 min);
  WSB-/Treiberdateien `c8190be` 532 passed/3 skipped; Gegenproben 12/12 (WSB17) + 2/2 (SUB);
  Ruff/Format/`git diff --check` sauber. Suite B nicht nötig (nicht berührt).
- **Live (vertrauenswürdiger Code, 23 Starts, jeder Stopp verifiziert, `wsb list` leer):**
  `2459f5e`: 8 Standardfälle 8/8, Abbruch+Strg+C bestanden, Oplock-Probe *inconclusive* (Gast
  bekommt kein Batch-Oplock, Fehler 1), Referenz-Probelauf 3/3; `c8190be`: Referenz-Probelauf 3/3.
- **Gate für die 24 (+23) Antworten: NICHT erfüllt** – unabhängige Prüfung von `c8190be` fehlt.
  Paket **WSB17-EXT**: `C:\Users\Darts\Projects\AIDO-Reviews\WSB17-EXT_20261103\AIDO_review_WSB17-EXT_49d399f.zip`, sha256 `ae6dda108b775ef4f28214a18426358485883af4dea8d71920a5b9b949c6f207`, REVIEWED_SHA `49d399f` (Code `c8190be`), 413 Dateien, Manifest geprüft, Datenschutz-Scan ohne echten Treffer (einziger Treffer: Redaktions-Regex in `agents/process.py`). Ergebnis als
  `REVIEW_RESULT_WSB17-EXT.md` dorthin; bei APPROVED ohne kritische/hohe/mittlere Befunde
  dürfen die Antworten gemäß Nutzerfreigabe §5 ausgeführt werden (Exporte bereit unter
  `%LOCALAPPDATA%\AIDO\benchmark-import\`, je Manifest `approval` + `expected_hidden_total`
  eintragen; Driver aus einem detached Worktree auf dem geprüften SHA). Alternativ neue
  Codex-Runde ab 04.11. 17:56 (Auftrag `AIDO-Reviews\WSB17-CODEX_20261103\`, SHA anpassen).
- **Zielanwendung:** vermutlich „Local Darts“ (`C:\Users\Darts\Projects\CustomDartSoftware`,
  nur gelesen, nichts geändert); Pilotplan außerhalb Git:
  `C:\Users\Darts\Projects\AIDO-Pilot\LOCAL_DARTS_PILOT_PLAN_20261103.md` (Nutzerentscheidungen offen).
- **Worktrees:** `aobw-wv2` (eingefrorene Harness `a2eecd1`) bleibt für weitere Kampagnen;
  `aw17c`/`aw17s`/`aw18` nach Paketbau entfernt (s. Record); keine Branches gelöscht.
- **Bekannte Lücke:** `campaign blind` unterstützt worker-v2-Fassungen nicht → Blindpakete per
  lokalem Hilfsskript (privat unter `%LOCALAPPDATA%\AIDO\benchmark-eval\`).

---

# Aktueller Arbeitsstand: WSB13–WSB16 behoben, minimaler Ausführungstreiber, Kampagnen vorbereitet (03.11.2026, Nacht)

**Neue strategische Priorität (Nutzer, 03.11.2026):** AIDO nur noch so weit, wie es für den
schnellsten sicheren Einsatz lokaler Coding-Modelle und die Zielanwendung nötig ist –
[STRATEGIC_PRIORITY_2026-11-03.md](docs/STRATEGIC_PRIORITY_2026-11-03.md).

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). **Code `8b4b5b4`**, danach
nur Doku. `main` = `fa22d4b` unverändert; keine Pushes, Merges, Branch-Löschungen.
Gesamtnachweis: [WSB13_RECORD.md](docs/evidence/wsb-pilot-20261030/wsb13/WSB13_RECORD.md).

- **Korrekturen:** `3722f5a` WSB13-1…6 (externes Review WSB10-EXT); `3f0ee5e` WSB14-1…7;
  `02038e6` WSB15-1…8; `d048898` WSB16-1; `8b4b5b4` SUB-1…4 – drei read-only Codex-Runden (WSB13-/14-/15-CODEX,
  Nutzerfreigabe 03.11.), jeweils CHANGES_REQUESTED, nie kritisch/hoch; R3 bestätigte
  WSB15-1…8 FIXED. **WSB16-1 und `d048898..8b4b5b4` nur durch Tests und eine Claude-Subagent-Prüfung (Sonnet;
  SUB-1 medium, SUB-2…5 low, behoben/dokumentiert) geprüft – kein Codex, kein externes Review.**
- **WSB13-2 bleibt teilweise offen:** blockierte native Aufrufe werden verlassen, nicht
  abgebrochen; reale Blockierbarkeit ungemessen (Oplock-Probe vorbereitet). Kein harter
  Timeout behauptet.
- **Treiber** `benchmarks/ollama/aidobench/wsbdriver.py`, CLI `aidobench answers
  plan|run|calibrate|reference-manifest|export|summary`; nur offline mit Fakes/synthetischen
  Antworten getestet; Ergebnisse immer `guest_reported`/`provisional`/`accepted=false`.
- **Kampagnen:** `worker-v2` mit Profil W und eingefrorener Fassung je Fall (`0b4ced5`);
  `W2-M5` getrennt ausgewiesen; Referenz-Kalibrierung `docs/ollama/expected_hidden_totals_20261103.json`.
  Vorbereitung + Startprozedur: [CAMPAIGN_PREP_20261103.md](docs/ollama/CAMPAIGN_PREP_20261103.md).
- **Tests** (Windows 11, `.venv` 3.13.16): Suite A `3722f5a` 1222/33/214, `0b4ced5`
  1268/33/214, `8b4b5b4` 1288/33/214 (12:16 min) (passed/skipped/deselected; Lauf auf `02038e6`
  zugunsten des Endstands abgebrochen); WSB-/Treiber-/Kampagnendateien 470 passed/3 skipped; Ruff/Format/`git diff --check` sauber;
  Gegenproben: 12/18, 6/8, 13/13 neue Tests scheitern am jeweiligen Vorstand. Suite B nicht
  ausgeführt (keine `loopback`/`git_transport`-Tests berührt).
- **Freigaben nötig:** (1) Live-Plan [WSB13_LIVE_PLAN.md](docs/evidence/wsb-pilot-20261030/wsb13/WSB13_LIVE_PLAN.md)
  (Regression, Strg+C, Oplock-Probe, Referenz-Probelauf); (2) externes Review **WSB16-EXT**
  (Paket `C:\Users\Darts\Projects\AIDO-Reviews\WSB16-EXT_20261103\AIDO_review_WSB16-EXT_6f9cdfd.zip`,
  sha256 `197fe60f91f3d58d2066da721eafb2c69ed4a5063736f1d685caf8b940540513`, REVIEWED_SHA `6f9cdfd`,
  404 Dateien, Manifest geprüft; Ergebnis als `REVIEW_RESULT_WSB16-EXT.md` dorthin); (3) Export/Ausführung der
  24 Altantworten; (4) Modellaufrufe (RTX-PC).
- **Worktrees:** `C:\Users\Darts\Projects\aw13a` (Suite-A-Läufe) und `aw14c` (Codex) –
  beide sowie aw13c nach den Läufen sauber entfernt (git worktree remove ohne --force; nur selbst erzeugte pytest-Temp-Ordner vorher gelöscht). Keine Sandbox-Starts, keine Modellaufrufe, keine Antwort ausgeführt.

---

# Aktueller Arbeitsstand: WSB10–WSB12 behoben, zwei Codex-Runden, Live-Validierung bestanden (02.11.2026, abends)

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). **Code `3c13416`**,
danach nur Doku. `main` = `fa22d4b` unverändert, keine Pushes, keine Merges.
Gesamtnachweis: [WSB10_RECORD.md](docs/evidence/wsb-pilot-20261030/wsb10/WSB10_RECORD.md).

- **Korrekturen:** `d669c03` WSB10-1/2/3 (Linkprüfung von der Wurzel abwärts vor jeder
  Auflösung; Ausgabeordner über gehaltenes Handle, Fertig-Markierung aus derselben Liste,
  Ergebnis ohne Linkverfolgung; Stoppzähler) + eigene Funde S1–S6; `84d6a18` WSB11-1…5 (NT-
  Namensraumziele, zweiter Blick, ADS/Hardlinks während des Laufs per `NtCreateFile` relativ
  zum Handle, Hilfspfade, Testrekorder); `3c13416` WSB12-1…4 (exakte UTF-16-Länge,
  Handle-Aufräumen, Rekorder für `NtCreateFile`, Doku).
- **Codex** (2 genehmigte Runden, read-only, Worktree `aw10c`): R1 auf `d669c03` und R2 auf
  `84d6a18` jeweils CHANGES_REQUESTED, nie kritisch/hoch; R2: alles bis auf WSB12 behoben.
  WSB12-Korrekturen **nicht unabhängig geprüft** → Stand **nicht unabhängig freigegeben**.
- **Tests** (`3c13416`, Windows, `.venv` 3.13.16): WSB-Dateien 387 passed/3 skipped; Suite A
  1204 passed/33 skipped/214 deselected; Harness 5/5; Ruff/Format/`git diff --check` sauber;
  Gegenproben: 33/38 (WSB10), 13 (WSB11), 2 (WSB12-1) neue Tests scheitern am jeweiligen
  Vorstand. Suite B nicht ausgeführt (keine loopback/git_transport-Berührung).
- **Windows-Gegenproben:** Stufe A (21 Pfadprüfungen) und B (SUBST `L:` angelegt, abgelehnt,
  zurückgebaut, verifiziert) bestanden; Stufe C (SMB) übersprungen (Admin/Isolation).
- **Live auf `3c13416`** (11 von 12 genehmigten Starts): `check`, `pass-probes`, Abbruch,
  Strg+C, `link-probe`, sieben weitere Fälle – alle wie erwartet, jeder Stopp verifiziert,
  `wsb list` leer. Gast konnte über die Ausgabefreigabe **keine Symlinks/Junctions**, aber
  **Hardlinks und ADS** anlegen; Host erkannte es, folgte nichts.
- **Paket WSB10-EXT** für externe ChatGPT-Prüfung: `C:\Users\Darts\Projects\AIDO-Reviews\WSB10-EXT_20261102\`
  (Auftrag [review-request-WSB10-EXT.md](docs/evidence/wsb-pilot-20261030/wsb10/review-request-WSB10-EXT.md)).
- **Entwurf** Ausführungstreiber (nur Planung): [WSB_ANSWER_DRIVER_DESIGN_2026-11-02.md](docs/WSB_ANSWER_DRIVER_DESIGN_2026-11-02.md).
- **Worktrees:** `aw9c` entfernt (sauber, `git worktree remove` ohne `--force`); temporäre
  Gegenprobe-Worktrees `aw10old`/`aw11old`/`aw12old` entfernt; Codex-Worktree `aw10c` nach beiden Runden entfernt (sauber, ohne `--force`).
  Keine Branches gelöscht. Keine Freigabe für die 24 Antworten.

---

# Aktueller Arbeitsstand: WSB9-Befunde behoben, Codex-Runde WSB9-CODEX: CHANGES_REQUESTED (02.11.2026)

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). **Code `b84926a`**,
danach nur Doku. `main` = `fa22d4b` unverändert, keine Pushes.

- **WSB9-EXT** (extern, auf `768de8a`): CHANGES_REQUESTED – WSB9-1 medium, WSB9-2/3 low;
  alle bestätigt und in `b84926a` behoben ([Protokoll](docs/evidence/wsb-pilot-20261030/external-review-WSB9-EXT.md)).
  WSB9-1: nur nachweislich lokale feste Volumes (geschriebener Laufwerksbuchstabe vor jedem
  Zugriff, UNC vor/nach Auflösung, gleicher Buchstabe, SUBST/Netz/Wechselmedien abgelehnt,
  erneute Prüfung direkt vor dem Start). WSB9-2: Transkription + Korrekturvermerk.
  WSB9-3: `stop_checks`, `on_result`, Korrektur „9/10 lauf-intern verifiziert“, neues
  Abbruchskript (nicht ausgeführt) + Harness 5/5.
- **Tests** (Windows 11, `.venv` Python 3.13.16, Bash): WSB-Dateien 324 passed/2 skipped;
  45 neue Tests scheitern auf `f5fb0ef`; Suite A auf `b84926a` 1141 passed/32 skipped/214
  deselected (11:00 min); Ruff, Format, `git diff --check` grün. Suite B nicht ausgeführt
  (nur Sandbox-Modul, keine loopback/git_transport-Tests betroffen). Kein Sandbox-Start.
- **Codex WSB9-CODEX** (eine freigegebene Runde, read-only, auf `b84926a`): **CHANGES_REQUESTED**
  – WSB9-1/2/3 FIXED; neu **WSB10-1 medium** (Link-Prüfung von unten nach oben, Tools vor
  `check_chain` aufgelöst), **WSB10-2 medium bedingt** (`done.exists()` folgt Links während
  der Gast läuft), **WSB10-3 low** (Zähler im Fehlzweig). Alle drei vom Autor bestätigt,
  **nicht behoben** ([Bewertung](docs/evidence/wsb-pilot-20261030/codex-review-WSB9-CODEX-assessment.md)).
- **Live-Plan** (nicht ausgeführt): [WSB9_LIVE_PLAN.md](docs/evidence/wsb-pilot-20261030/wsb9-live-plan/WSB9_LIVE_PLAN.md).
- **Offen / Freigaben nötig:** Korrekturrunde WSB10-1…3, erneutes Review, Live-Stufen 0–5.
  Review-Worktree `C:\Users\Darts\Projects\aw9c` (detached `b84926a`) bleibt bis zur Freigabe.
  Keine Freigabe für die 24 Antworten.

---

# Aktueller Arbeitsstand: vGPU-Gegenprobe bestanden, Review WSB9-EXT bereit (01.11.2026, Abend)

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). **Code `716eaac`**,
danach nur Doku/Nachweise. `main` unverändert, keine Pushes.

- **Echte vGPU-Gegenprobe** (Nutzerfreigabe, 2 Starts) **bestanden**: A (`<vGPU>Enable`)
  meldet `Intel(R) UHD Graphics 630` in beiden Kanälen → unzulässig; B (`Disable`, Audit `[]`)
  meldet nichts → zulässig; beide Stopps verifiziert, `wsb list` leer, Ordner unverändert
  ([VGPU_CONTROL_RESULTS_20261101.md](docs/evidence/wsb-pilot-20261030/vgpu-control/VGPU_CONTROL_RESULTS_20261101.md)).
  Steuerskript vorher gehärtet (`fafddd5`, Halt vor B ohne verifizierten Stopp von A).
- **Review WSB9-EXT** vorbereitet: Auftrag
  [review-request-WSB9-EXT.md](docs/evidence/wsb-pilot-20261030/review-request-WSB9-EXT.md); Paket unter
  `C:\Users\Darts\Projects\AIDO-Reviews\WSB9-EXT_20261101\` (nicht in Git):
  `AIDO_review_WSB9-EXT_768de8a.zip`, sha256
  `e4850037a1fdbc4ac8a419cf563a625c98427813ddc1c7f6dc45e3d71e0cac82`, REVIEWED_SHA `768de8a`,
  178 Dateien, Manifest geprüft, Tests aus dem Paket 278 passed/2 skipped. Ergebnis
  `REVIEW_RESULT_WSB9-EXT.md` legt der Nutzer dort ab.
- Nicht unabhängig geprüft: `17b8c5c`, `716eaac`. Keine Freigabe für die 24 Antworten.

---

# Aktueller Arbeitsstand: vollständige Live-Nachprüfung auf 716eaac bestanden (01.11.2026, spät)

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). **Code `716eaac`**,
danach nur Doku. `main` unverändert, keine Pushes.

- **Vollständige Live-Nachprüfung** (Nutzerfreigabe: `check`, 8 Fälle, Abbruch, Strg+C; max. 10
  Starts) **bestanden**: 10/10 wie erwartet, jeder Stopp verifiziert [*korrigiert 02.11.: 9/10 lauf-intern verifiziert, Strg+C nur leere Liste, s. CORRECTION_WSB9-3*], `wsb list` danach leer,
  Canaries unverändert, Listener 0, Eingabe/Quelle/Werkzeuge unverändert; `forged-valid` als
  bekannte Grenze ausgewiesen; Adapter-Ausnahme ohne Auffälligkeit (4 akzeptiert, 0 unbekannt)
  ([LIVE_RESULTS_FULL_20261101.md](docs/evidence/wsb-pilot-20261030/LIVE_RESULTS_FULL_20261101.md)).
- **Offen:** echte vGPU-Gegenprobe (Nutzerentscheidung), danach Paket **WSB9-EXT**
  (WSB8-1…4, Adapter-Ausnahme, Windows-Negativtests, Live-Ergebnisse 01.11.).
- Nicht unabhängig geprüft: `17b8c5c`, `716eaac`.

---

# Aktueller Arbeitsstand: Adapter-Ausnahme umgesetzt, pass-probes bestanden (01.11.2026, abends)

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). **Code `716eaac`**,
danach nur Doku. `main` unverändert, keine Pushes.

- **Adapter-Ausnahme** (Nutzerentscheidung 01.11.2026) in `716eaac`: genau vier exakte
  6-Feld-Datensätze versteckter `Not Present`-Basisgeräte (Kernel-Debug, Teredo, IP-HTTPS,
  6to4); Duplikate, unbekannte/fehlerhafte Einträge, Adressen, Routen, Proben lehnen weiter ab.
  Formulierung jetzt „keine nutzbaren oder unbekannten Netzwerkadapter nachgewiesen“.
- **Tests:** WSB-Dateien 278 passed/2 skipped; Suite A 1094 passed/32 skipped/214 deselected
  (11:17 min); Ruff, Format, `git diff --check` grün; Mutationsgegenproben scheitern. Suite B
  nicht ausgeführt.
- **Live** (genau `check` + ein `pass-probes`, Bericht `20261101-145619`): **bestanden**,
  4 Adapter exakt akzeptiert, `adapters_unknown: []`, nur Loopback, keine Route, alle Proben
  blockiert, Listener 0, Grafik `[]`, Stopp verifiziert, Canaries 0/0, Integrität unverändert
  ([LIVE_RESULTS_ALLOWLIST_20261101.md](docs/evidence/wsb-pilot-20261030/LIVE_RESULTS_ALLOWLIST_20261101.md)).
- **Gesperrt bis Nutzerentscheidung:** 8 Fälle, Abbruch/Strg+C, echte vGPU-Gegenprobe.
- **Nicht unabhängig geprüft:** `17b8c5c`, `716eaac` → Paket **WSB9-EXT** folgt.

---

# Aktueller Arbeitsstand: Live-Diagnose nach WSB8-Korrekturen (01.11.2026, nachmittags)

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). Code `17b8c5c`, danach
nur Doku. `main` unverändert, keine Pushes.

- **Live-Diagnose** (Nutzerfreigabe nur Schritte A+B,
  [LIVE_DIAGNOSE_20261101.md](docs/evidence/wsb-pilot-20261030/LIVE_DIAGNOSE_20261101.md)): `check` bestanden
  (Werkzeug-Digest = Manifest, Konfiguration 4096 MB/Netz aus/vGPU aus, `wsb list` leer).
  Genau ein `pass-probes`-Lauf (`20261101-133424`): **abgelehnt, einziger Grund
  `all_adapters_allowed`** – 4 versteckte `Not Present`-Adapter im Gast (Kernel-Debug,
  Teredo, IP-HTTPS, 6to4; identisch mit dem Host-Image). Keine sichtbaren Adapter, nur
  Loopback-Adressen, keine Standardroute, alle aktiven Proben blockiert, Grafik `[]`,
  Stopp verifiziert, Canaries vorher/nachher 0, Eingabe/Quelle/Werkzeuge unverändert.
- **Ausnahmeliste unverändert leer.** Vorschlag (nicht umgesetzt): exakte 6-Feld-Datensätze
  dieser vier Adapter, nur mit Status `Not Present`; Entscheidung des Nutzers offen.
- Keine weiteren Läufe; 8 Fälle, Abbruch/Strg+C, vGPU-Gegenprobe nicht freigegeben.
- Danach: Nutzerentscheidung → ggf. Korrektur + Tests → freigegebene Live-Läufe → **WSB9-EXT**.

---

# Aktueller Arbeitsstand: WSB8-EXT-Befunde behoben (01.11.2026)

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). **Code `17b8c5c`**,
danach nur Doku. `main` unverändert, keine Pushes.

- **Externes ChatGPT-Review WSB8-EXT** (auf `27ba008`): CHANGES_REQUESTED – WSB7-1…4
  behoben; neu WSB8-1/2 medium, WSB8-3/4 low; `SUFFICIENT_FOR_24_ANSWERS: no`;
  `LIVE_VGPU_ON_CONTROL_NEEDED: yes`. Alle vier bestätigt und in `17b8c5c` behoben
  ([Protokoll](docs/evidence/wsb-pilot-20261030/external-review-WSB8-EXT.md)); Bericht lokal
  unter `C:\Users\Darts\Projects\AIDO-Reviews\WSB8-EXT_20261031\` (nicht in Git).
- **Neue Negativtests** scheitern nachweislich am alten Stand `27ba008` (Gegenprobe).
- **Tests** (Host Windows 11, `.venv` Python 3.13.16, Bash): WSB-Dateien 239 passed/2 skipped
  (Symlink-Rechte); Suite A 1056 passed/32 skipped/214 deselected (11:19 min); Ruff, Format,
  `git diff --check` grün. Suite B nicht ausgeführt. Kein Sandbox-Lauf.
- **Live-Tests:** keine seit den Korrekturen. Umfang wartet auf Nutzerfreigabe; erwartet:
  `pass-probes` scheitert wahrscheinlich an versteckten Adaptern (Ausnahmeliste ist leer).
- **vGPU-Gegenprobe:** Plan + Skript vorbereitet
  ([VGPU_CONTROL_PLAN.md](docs/evidence/wsb-pilot-20261030/vgpu-control/VGPU_CONTROL_PLAN.md)),
  nicht freigegeben, nicht ausgeführt.
- Danach: Paket **WSB9-EXT** unter `C:\Users\Darts\Projects\AIDO-Reviews\`.

---

# Aktueller Arbeitsstand: WSB8-Live-Nachprüfung bestanden, Review WSB8-EXT bereit (31.10.2026, Nacht)

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). Code `78543f8`, Tests
bis `1aba304`, danach Doku. `main` unverändert, keine Pushes.

- **Live-Nachprüfung** (Nutzerfreigabe Schritte 1–4): `check`, `pass-probes`, alle 8 Fälle,
  Abbruch/Strg+C bestanden; Netzwerk- und Grafikadapter `[]` mit vollständigem Datensatz;
  Canaries vorher/nachher 0 ([LIVE_RESULTS_WSB8_20261031.md](docs/evidence/wsb-pilot-20261030/LIVE_RESULTS_WSB8_20261031.md)).
  vGPU-an **nur simuliert** (echte Gegenprobe nicht freigegeben).
- **Externes Review WSB8-EXT** bereit unter `C:\Users\Darts\Projects\AIDO-Reviews\` (Ordner
  `WSB8-EXT_*`); Auftrag [review-request-WSB8-EXT.md](docs/evidence/wsb-pilot-20261030/review-request-WSB8-EXT.md).
- **Tests:** WSB-Dateien 160 passed/2 skipped (`1aba304`); Suite A 964 passed/32 skipped
  (Code `78543f8`).
- **Laufdaten** unter `%LOCALAPPDATA%\AIDO-WSB-Pilot\runs` erst nach WSB8-EXT bereinigen.
  Worktrees `aobw`, `aost`, `aohy` und die stabile Installation bleiben unverändert.
- **Bereinigt (Nutzerfreigabe, 01.11.2026):** Worktrees `aorv`, `aq1t`, `aot7`, `aosa`,
  `aq1r` per `git worktree remove` (ohne `--force`) entfernt; vorher keine geänderten
  Dateien, keine Sperren, keine Prozesse/Skriptreferenzen; in `aot7`/`aosa` nur die
  geprüften pytest-Temp-Ordner `.pa`/`.pb` gezielt gelöscht, in `aot7` danach eine leere
  Test-Junction (`bridge`, Ziel bereits weg) einzeln entfernt. Alle fünf Commits bleiben
  über Branches erreichbar; keine Branches/Commits gelöscht.

---

# Aktueller Arbeitsstand: WSB7-EXT-Befunde behoben (31.10.2026, spät)

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). **Code-Endstand
`78543f8`**, danach nur Dokumentation. `main` unverändert, keine Pushes.

- **Externes ChatGPT-Review WSB7-EXT** (auf `36988e0`): CHANGES_REQUESTED – WSB7-1/2/3
  medium, WSB7-4 low; `SUFFICIENT_FOR_24_ANSWERS: no`. Alle vier bestätigt und in `78543f8`
  behoben ([Protokoll](docs/evidence/wsb-pilot-20261030/external-review-WSB7-EXT.md)).
  Bericht (lokal, nicht in Git): `C:\Users\Darts\Projects\AIDO-Reviews\WSB7-EXT_20261031\`.
- **Ablage (Nutzerregel 31.10.):** Reviewpakete/Prüfberichte nur unter
  `C:\Users\Darts\Projects\AIDO-Reviews\`; WSB7-EXT dorthin verschoben (Prüfsummen gleich,
  alter Ordner leer entfernt). `%LOCALAPPDATA%\AIDO-WSB-Pilot` bleibt (Laufzeitdaten).
- **Tests** (Host Windows 11, `.venv` Python 3.13.16, Bash, Arbeitsbaum mit Code `78543f8`):
  `tests/test_wsb_config.py` + `tests/test_wsb_sandbox.py` 147 passed/2 skipped; Suite A
  964 passed/32 skipped/214 deselected (12:23 min); Ruff, Format, `git diff --check` grün.
  Suite B nicht ausgeführt (nur `src/aido/sandbox/wsb*.py`). Kein Sandbox-Lauf von A.
- **Offen:** erneute Live-Probe (Umfang vom Nutzer zu bestätigen), dann Paket **WSB8-EXT**;
  Worktree-Bestandsaufnahme an den Nutzer übergeben (nichts verschoben/gelöscht).

---

# Aktueller Arbeitsstand: Windows-Sandbox-Live-Pilot (31.10.2026, abends)

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). Code-Endstand
`0ba4b53`, danach nur Dokumentation. `main` unverändert; keine Pushes, keine
Branch-Löschungen, keine Änderung an der stabilen Installation oder an Nutzerdaten.

- **Windows Sandbox aktiv** (Nutzer: Feature + Neustart; App-Update auf 0.8.107.0 mit
  `wsb.exe` durch einmaliges Öffnen). **Live-Pilot bestanden:** alle 8 synthetischen Fälle,
  Abbruch und Strg+C auf `0ba4b53`
  ([LIVE_RESULTS_20261031.md](docs/evidence/wsb-pilot-20261030/LIVE_RESULTS_20261031.md)).
- **Live gefundene und behobene Fehler:** residenter Broker galt als laufende Sandbox
  (`b170783`); `LogonCommand` läuft unter `wsb start` nie → Runner per `wsb exec -r System`
  (`c4fd604`, `952c057`); **`<VGpu>` falsch geschrieben, vGPU war an** → `<vGPU>` + striktes
  Audit (`cedb961`); Grenzprüfung verlangt Gast ohne Hardware-Grafik (`0ba4b53`).
- **Sicherheitsbericht:** [SECURITY_REPORT_20261031.md](docs/evidence/wsb-pilot-20261030/SECURITY_REPORT_20261031.md)
  – Grenze ausreichend, Ausführung der 24 Antworten aber erst nach (1) externem Review
  WSB7-EXT und (2) neuem, geprüftem Ausführungstreiber, dann nur mit Nutzerfreigabe.
- **Codex ausgesetzt** (Nutzeranweisung 31.10.2026): keine automatischen Codex-Aufrufe.
  Reviews als ZIP für **externe ChatGPT-Reviews**. Offen: **WSB7-EXT**, Paket unter
  `C:\Users\Darts\Projects\AIDO-Reviews\WSB7-EXT_20261031\` (am 31.10. dorthin verschoben); Auftrag
  [review-request-WSB7-EXT.md](docs/evidence/wsb-pilot-20261030/review-request-WSB7-EXT.md).
  Ergebnisdatei `REVIEW_RESULT_WSB7-EXT.md` legt der Nutzer in denselben Ordner.
- **Tests** (Host Windows 11, `.venv` Python 3.13.16, Bash, Arbeitsbaum mit Code `0ba4b53`):
  `tests/test_wsb_sandbox.py` 79 passed/2 skipped; Suite A 896 passed/32 skipped/214
  deselected; Ruff, Format (`src tests`), `git diff --check` grün. Suite B nicht ausgeführt
  (nur `src/aido/sandbox/wsb*.py` geändert). Kein Sandbox-Lauf von A.
- Pilot-Wurzel `%LOCALAPPDATA%\AIDO-WSB-Pilot` (Werkzeuge, Läufe, Berichte, Diagnose); 233
  `.pyc` aus dem Host-Selbsttest vom 30.10. entfernt, Digest = Manifest.
- Kein Ollama-Aufruf, kein Zugriff auf 192.168.178.41/DevShare, keine gespeicherte
  Worker-Antwort ausgeführt, keine Windows-Einstellung geändert, nichts installiert.

## Nächste Schritte

1. Nutzer: ZIP WSB7-EXT in neuem ChatGPT-Chat prüfen lassen, Ergebnis in den Reviewordner.
2. Claude: Ergebnis einlesen, Befunde beheben, ggf. neues Paket (WSB8-EXT).
3. Danach Ausführungstreiber für die 24 Antworten (offline mit Fakes testen, eigenes externes
   Review) – erst dann Nutzerfreigabe zur Ausführung einholen.

---

# Aktueller Arbeitsstand: Windows-Sandbox-Pilot und Reviews (30.10.2026, abends)

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht), abgezweigt von `f012ca7`.
`main` unverändert; keine Pushes, keine Branch-Löschungen, keine Änderung an der stabilen
Installation oder an Nutzerdaten. Wiederaufnahme: `docs/ollama/RESUME_20261030.md` (oberster
Abschnitt).

- **Ollama/RTX-PC:** in dieser Sitzung kein Modellaufruf, kein Zugriff auf 192.168.178.41
  oder DevShare. Keine Hintergrundprozesse oder geplanten Aufgaben hinterlassen.
- **Windows Sandbox:** auf diesem Rechner **nicht installiert** (Admin + Neustart nötig, vom
  Nutzer freizugeben). Backend `src/aido/sandbox/wsb.py`, Gast `wsb_guest.py`, Pilot
  `wsb_pilot.py`, Doku `docs/WINDOWS_SANDBOX_PILOT.md`. Offline-Werkzeuge unter
  `%LOCALAPPDATA%\AIDO-WSB-Pilot\tools` (Python 3.13.16, pytest 9.1.1). Live-Pilot noch
  **nicht** gelaufen.
- **Sicherheitsreviews Sandbox (Codex, frisch je Runde):** WSB1 (6 high/4 medium) → WSB2 →
  WSB3 → WSB4 → WSB5 (2 high, Unterbrechungs-Randfälle) → behoben in `bcdb728`; **WSB6
  APPROVED** (`bcdb728`, nur synthetischer Pilot; reale Systemprüfungen ausstehend).
- **Reviewer-Bewertung:** Stichwortprüfung = Vorfilter; Strukturtor `structural_ok` + beide
  validierten blinden Inhaltsbewertungen (≥ 70, Abweichung < 25) entscheiden. Codex
  L11–L14 behoben, **L15 APPROVED** (`64bde50`): L1-Umfang freigegeben; die 4-Aufruf-Messung
  R-E2 v2 ist reviewseitig frei, braucht aber Nutzerfreigabe und ein RTX-Zeitfenster.
- **Worker-Stufe 2:** W5/W6 behoben; W7 (`c3aa3a7`) 2 medium zur DB-Prüfung von W2-M5 →
  bewusst nicht weiter nachgebessert, als bekannte Grenze dokumentiert
  (`benchmarks/ollama/suites/worker-v2/README.md`). **Nutzerentscheidung offen.**
- **Tests** (Host Windows 11, `.venv` Python 3.13.16, sauberer Worktree `C:\Users\Darts\aosa`,
  Bash, keine AIDO-Instanz): A auf `c3aa3a7` 859 passed/32 skipped; A auf `64bde50`
  883 passed/32 skipped; B auf `64bde50` 214 passed (keine AIDO-Instanz aktiv); A auf
  `932ed71` (Endstand Code) 890 passed/32 skipped. `tests/test_wsb_sandbox.py` auf
  `bcdb728` 73 passed/2 skipped (Symlink-Rechte fehlen). Ruff, Format (`src tests`),
  `git diff --check f012ca7..HEAD` grün. Kein Sandbox-Lauf von A.
  Hinweis: Im PowerShell-Hintergrundlauf scheiterte `test_cli.py::test_python_module_entry_point`
  an der Konsolenkodierung (stdout `None`); per Bash und einzeln grün – Umgebungs-, kein
  Codeproblem.
- Die Worker-v2-Aufgabendateien sind teils nicht `ruff format`-konform (vorbestehend,
  eingefrorene Fixtures, außerhalb `src tests`) – bewusst unverändert.

---

# Aktueller Arbeitsstand: lokale Worker und Reviewer (30.10.2026, 17:30)

Branch `feat/ollama-local-workers-reviewers-20261030` (lokal) auf `ee0f7c2`, enthält den
Codex-Branch `codex/sandbox-reviewer-v2-20261030` (Merge `3af122e`). `main` unverändert.
Wiederaufnahme ohne erneute Analyse: `docs/ollama/RESUME_20261030.md`.

- **Sandbox:** Codex CLI 0.166.0 startet AIDOs Profil weiterhin nicht. Vergleich und
  Empfehlung (Windows Sandbox) in `docs/ollama/SANDBOX_DECISION_20261030.md` – Nutzerentscheidung
  offen; nichts installiert, keine gespeicherte Worker-Antwort ausgeführt.
- **Beratende lokale Mehrfach-Reviews** (`src/aido/engine/advisory*.py`, GUI, API): Codex L1/L2,
  alle Produktbefunde behoben. Tests: `tests/test_advisory_reviews.py`, `tests/test_advisory_api.py`.
- **R-E2 v2** (`benchmarks/ollama/suites/reviewer-order-v2`): Aufgabe von Codex, unabhängig
  geprüft; Bewertung in L1–L10 verschärft, L11 ausstehend (Codex-Limit). Messung (4 Aufrufe)
  noch nicht erfolgt.
- **Worker-Stufe 2** (`benchmarks/ollama/suites/worker-v2`, 18 Aufgaben, Ziel/Detail): W1–W4,
  Befunde behoben, W5 ausstehend.
- Tests (Host Windows 11, Python 3.13.16, Worktree `aot7`, keine AIDO-Instanz): `4eea56e` A 794 passed/30 skipped; `3dfa19a`
  A 755 passed/30 skipped, B 214 passed; Ruff/Format/diff-check an `4eea56e`+ grün; `src/`
  seit `3dfa19a` unverändert. Kein Sandbox-Lauf von A.

---

# Separater Codex-Auftrag: Sandbox und Reviewer-v2 (30.10.2026)

Eigener Branch `codex/sandbox-reviewer-v2-20261030`, Worktree `.worktrees/codex-sbv2`,
Basis `ee0f7c2`. Commits `c36d3f5` (Sandboxbericht), `5a82405` (getestete Kandidaten).
Auf `5a82405`: 103 passed/1 skipped, Ruff/Format/Diff grün; nur gezielte Benchmarktests in
der direkten Entwicklungsumgebung, kein AIDO-Sandbox- oder vollständiger A/B-Nachweis.
Codex 0.166.0 scheitert weiterhin am engen AIDO-Profil. Keine gespeicherten Antworten oder
neuen Modellaufrufe. Aktive/historische Suite unverändert; zwei v2-Kandidaten vorbereitet.
Unabhängige Reviewfreigabe offen für `ee0f7c2..5a82405`; Claude integriert später kontrolliert.
Vollständige Übergabe/Dateien/Tests/Grenzen/Nutzerentscheidungen:
`docs/CODEX_SANDBOX_REVIEWER_V2_HANDOFF_2026-10-30.md`. Abschlussdoku als Nachfolgecommit.
Dieser Eintrag ersetzt nicht Claudes parallelen Runtime-Arbeitsstand.

---

# Vorheriger Arbeitsstand: Ollama-Integration und einmalige GPU-Benchmarks (29.10.2026)

Branch `feat/ollama-integration-20261029` (nur lokal) auf `prep/ollama-phase2-20261029`
@ `8b1fdf5`. Code-Endstand `e2f08c0`, danach nur Dokumentation. Vollständiger Stand,
Befehle und Wiederaufnahme: `docs/ollama/IMPLEMENTATION_STATUS.md`.

- Ollama ist dritter Anbieter für Planer, Worker (strukturierte Edits, von AIDO geprüft und
  geschrieben) und Reviewer (standardmäßig beratend; bindend nur nach Nachweis und
  projektbezogener Aktivierung). Wartezustand `waiting_provider`, GUI/CLI, Benchmark-Harness
  Protokoll 2.0 (Einmal-Regel, A/B disjunkt, GPU-Gate, adaptive Stufen).
- Live-Kampagne `live-20261029b` abgeschlossen: 105 einmalige Aufrufe, Rohdaten nur auf der
  Netzfreigabe (nicht in Git).
- Tests (Host, Windows 11, Python 3.13.16, eigener Worktree, keine AIDO-Instanz) zuletzt
  vollständig grün auf jedem Code-Stand (A ~650 passed/30 skipped, B 213 passed); Werte je SHA
  in der Statusdatei. Kein Sandbox-Lauf von A (Sandbox mit Codex CLI 0.165.0 blockiert).
- Unabhängige Codex-Reviews: 14 Runden, alle CHANGES_REQUESTED, alle Befunde behoben; ab
  Runde 9 nur noch Zugangsdatenentfernung vor dem Senden. **Nutzerentscheidung 29.10.2026:**
  Zugangsdatenschutz als dokumentierte Best-Effort-Sicherung akzeptiert, weitere Runden
  eingestellt (Runde 15 abgebrochen). **Keine formale unabhängige Freigabe.**

main/origin unverändert; keine Pushes, Tags, Releases, Branch-Löschungen, Eingriffe in die
stabile Installation oder Benutzerdaten.

Alle folgenden Abschnitte sind historisch.

---

# Aktueller Arbeitsstand: Qualitätsphase 1 und Ollama-Vorbereitung (29.10.2026)

Branch `refactor/quality-phase1-20261029` von `f0bfadf55bac873c8082b76d92a0b924f2d00d9b`.
Commits: `507d118` Fix begrenzte Adapterfehler + Duplikate/Totcode, `02a790a`
Fähigkeitstabelle, `2df2dd8` Orchestrator-Aufteilung, `eedcbb8` Store-Aufteilung, `8f50834`
Doku, `8d3e779` Prompt-Fix, `1d54fde`/`030bc5f`/`0211b98` Korrekturen aus Codex-Reviews 1–3,
danach Abschlussdokumentation. Code-Endstand `630ac33`.

Tests (Host, Windows 11, Python 3.13.16, getrennter Arbeitsbaum, keine AIDO-Instanz):
`f0bfadf` A 508 passed/28 skipped, B 211 passed (Ausgang); `630ac33` A 527 passed, 28 skipped,
B 211 passed; Ruff/Format/diff-check sauber. Kein Sandbox-Lauf
von A, keine echten Modell-/GitHub-Aufrufe. Neue Regressionstests schlagen auf dem jeweiligen
Vorstand fehl. Kein Test entfernt, abgeschwächt oder neu markiert; keine Migration.

Unabhängige Reviews (Codex CLI 0.165, read-only, getrennter Arbeitsbaum): 1 `8f50834`
CHANGES_REQUESTED (2 medium, 2 low), 2 `1d54fde` CHANGES_REQUESTED (1 medium, 1 low),
3 `030bc5f` CHANGES_REQUESTED (1 medium, 1 low), 4 `0211b98` APPROVED (1 low),
5 `0cd2267` CHANGES_REQUESTED (1 medium), 6 `630ac33` APPROVED.
Berichte: `docs/evidence/quality-20261029/`.

Branch `prep/ollama-phase2-20261029` (`4c5b44b` auf `0211b98`, Merge `3a45100` des
Phase-1-Endstands, Korrekturen bis `25fafcf`): Ollama-Vorbereitung, 51 Werkzeug-/
Aufgabentests in `tests/test_ollama_benchmark.py` (ohne Netzwerk; 50 passed, 1 skipped).
Suite auf `06b5947`: A 577 passed/29 skipped, B 211 passed. Codex-Reviews 1–4
CHANGES_REQUESTED (Werkzeug-Härtung, alle behoben), Runde 5 APPROVED. Offen: AIDOs
Sandbox-Verifikation scheitert hier mit Codex CLI 0.165.0 (sicheres Verweigern).
Keine Implementierung, keine Messung.

main/origin unverändert `fa22d4b`; keine Pushes, Tags, Releases, Branch-Löschungen,
Eingriffe in die stabile Installation oder Benutzerdaten.

Alle folgenden Einträge sind historische Nachweise, keine aktuellen Arbeitsaufträge.

---

# Historischer Arbeitsstand: Git-Bereinigung abgeschlossen (29.10.2026)

Nach ausdrücklicher Freigabe main von 6db5973 auf exakt
`fa22d4be89d30c7c707658027b2d55105a87f775` fast-forwardet und normal gepusht.
Lokales main, origin/main und direkt abgefragtes GitHub-main identisch. Anschließend
alle zehn genehmigten lokalen und fünf entfernten Branches gelöscht; keine
Auslassung/Fehloperation, lokal ausschließlich `branch -d`, kein Force-Push/Prune.

Aktiver Branch bleibt `docs/git-closeout-20261029`. Basis dieses nachfolgenden
lokalen Dokumentationsabschlusses ist fa22d4b; genaue eigene Commit-SHA mit
`git rev-parse HEAD`. Ausführungsnachweis und aktuelle Übergabe ausschließlich hier
lokal committet, keine weitere main-Änderung/-Veröffentlichung autorisiert oder ausgeführt.
Vollständige Einzelresultate/SHAs, Inventare und Schreibprotokoll:
`docs/evidence/git-cleanup-execution-20261029/README.md` und `docs/GIT_CLOSEOUT.md`.

Verbleibend zehn lokale Branches: main, dieser Dokumentationsbranch, vier `aido/*`,
drei WIP-Archive und die main-Backupref. Auf GitHub nur main. Zwei externe Taskworktrees
einschließlich HEAD/Branch/Registrierung unverändert, lesende Git-Statusprüfungen sauber.
Alle 103 zuvor referenzierten Commits nach Bereinigung weiter erreichbar; Menge
identisch. Nicht genehmigte Referenzen exakt erhalten. Alle drei bestehenden Bundles
erneut verify/hashgleich; 49 zuvor vorhandene direkte `.agent-output/`-Dateien mit
unverändertem SHA256, einschließlich Manifesten/Reviews/Testbelegen. fsck sauber.
Keine Altdateien/Worktrees/Sicherungen gelöscht. Keine Tags/Releases/Installation.

Prüfkontext Windows 11/Python 3.13.16, bestehende venv: Ruff **All checks passed**,
Format **97 files already formatted**, `git diff --check` bestanden.
Produkt/Test/pyproject-Bestand unverändert zu b413274 und fa22d4b; keine zusätzliche
Produkttestsuite oder neue unabhängige Codeprüfung. Historische 719 passed/28 skipped
und unabhängige 149 passed bleiben umfangsgebunden. Kein neuer Sandbox-/Live-Modellnachweis.

Keine offene genehmigte Git-Aufgabe. Optionaler späterer main-Abgleich dieses lokalen
Ausführungsnachweises braucht neue Zustimmung; er blockiert die Codeanalyse nicht.
Claude zuerst aktuelle lokale Übergabe lesen, dann eigenen Entwicklungsbranch von
**main bei fa22d4b** erstellen. Nächste Aufgaben: Codequalität/Architektur analysieren,
gezielt verbessern und unabhängig prüfen, veraltete Dokumentation abgleichen. Ollama
erst anschließend mit separat geklärten Anforderungen. Heute keine Umsetzung.
Releasekandidat 0.2.0 bleibt unveröffentlicht; exakte finale Release-Gates und Offline-
Launcher-/Installationseinführung sind weiterhin gesonderte Entscheidungen.

Alle folgenden Einträge sind historische Nachweise, keine aktuellen Arbeitsaufträge.

---

# Historischer Arbeitsstand: Git-Abschluss zur Freigabe vorbereitet (29.10.2026)

Arbeitsbranch `docs/git-closeout-20261029`, unveränderte Basis
`321694eb966cb265a90a305c541c3e6b49ec2080` (Dokumentationscommit nach main).
Neuer reiner Dokumentationsabschluss: feste SHA mit `git rev-parse HEAD` bestimmen;
kein Produkt-/Test-/Konfigdiff. main, origin/main und live GitHub-main unverändert
`6db597361683cd842f5f8c13821f75a3bc056b42`. Bestehende Branchspitzen unangetastet.

Vollständiger Bericht, alle lokalen/Remote-Branches mit langen SHAs und
konkrete Löschliste: `docs/GIT_CLOSEOUT.md`. Maschinenlesbare Vor-Commitinventare:
`docs/evidence/git-closeout-20261029/`. 20 lokale Branches einschließlich des neuen,
sechs GitHub-Branches, keine PRs/Tags/Releases/Stashes. Zwei externe Taskworktrees
sauber; beide bleiben wie alle `aido/*`-, Archiv- und Backuprefs erhalten.

321694e vollständig geprüft: ausschließlich drei Dokumentationsdateien, korrekt.
Der neue Abschluss erhält diesen Commit und berichtigt unmittelbar betroffene
Git-/Release-/Übergabestände. Der historische unabhängige IR-1-Bericht ist jetzt
zusätzlich bytegleich unter `docs/evidence/ir1/independent-review-6db5973.md` versioniert.
Sein APPROVED gilt für exakt 6db5973 und den benannten begrenzten Umfang.

Prüfungen Windows 11, vorhandene Python-3.13.16-venv: Ruff **All checks passed**,
Format **97 files already formatted**, Diffprüfung nach Korrektur einer zusätzlichen
Leerzeile bestanden. Beide alten Bundles verify/hashgleich; fsck Exit 0 ohne Meldungen.
JUnit selbst ausgewertet: historische Vollsuite **719 passed, 28 skipped** (beide
Hostauswahlen), unabhängiger Nachlauf **149 passed**. Code/Testbestand zu b413274
identisch; keine erneute Produkttestsuite oder neue unabhängige Codeprüfung in dieser
Dokumentationssitzung. Kein neuer Sandbox-, Live-Modell- oder Produkt-GitHub-Test.

Nach Commit ergänzendes `.agent-output/git-closeout-20261029.bundle` samt Manifest
erstellen und verifizieren; feste Abschluss-SHA und Hash dort/finalem Sitzungsbericht.
Die zwei alten Bundles unverändert erhalten. Alte Temp-/Review-/Smokeordner teilweise
nicht lesbar; ausschließlich Vorschläge, nichts entfernt und keine Rechte geändert.

Einziger nächster Schritt: gebündelte Nutzerentscheidung über Dokumentations-FF
von 6db5973 auf die feste neue Abschluss-SHA samt normalem main-Push, neun bereits
integrierte lokale Branches plus bedingt den alten Dokumentationsbranch sowie fünf
Remote-Entwicklungsbranches. Exakte Liste L1–L10/R1–R5 im Bericht. Ohne diese
Freigabe keine Ausführung. Der aktuelle Arbeitsbranch bleibt erhalten.

Releasekandidat weiterhin 0.2.0, kein Tag/Release. Finale Tag-Gates und Offline-
Einführung des neuen Launchers bleiben separat. Stabile Installation weiterhin
dev-8e9fd38017/0.1.0/Schema 5, ausschließlich Metadaten gelesen. Keine Benutzerdaten geöffnet.
Danach Claude: zuerst Codequalitätsanalyse und abgeleitete unabhängig geprüfte
Verbesserungen; Ollama als zweite Phase erst nach gesonderter Anforderungsklärung.
In dieser Sitzung keine Umsetzung oder technische Vorentscheidung dazu.

Alle folgenden Einträge sind historische Nachweise, keine aktuellen Arbeitsaufträge.

---

# Historischer Arbeitsstand: main-Konsolidierung abgeschlossen (29.10.2026)

Nach ausdrücklicher Nutzerfreigabe wurden lokales `main` und GitHub-`main` von
`7f876b345ed52bf40d21e22df2c29cad9d489224` per Fast-Forward auf exakt
`6db597361683cd842f5f8c13821f75a3bc056b42` aktualisiert. Normaler Push erfolgreich;
lokales `main`, `origin/main` und direkte GitHub-Abfrage bestätigen dieselbe SHA.
Alle bisherigen Entwicklungs-/Sicherungsrefs und beide Git-Bundles unverändert,
vollständige Historie erhalten, Arbeitsbaum nach Integration sauber.

Unabhängige IR-1-Nachprüfung: **APPROVED** für exakt 6db5973, ursprüngliche
NULL-Reproduktion sicher blockiert, 149 relevante Tests einschließlich aller 40
neuen Fälle bestanden. Ruff/Format/Diff sauber. Die vollständigen Hostnachweise
auf Codecommit b413274 bleiben gültig: **719 passed, 28 skipped**; seitdem nur
Dokumentation. Kein neuer Sandbox-/Live-GitHub-/Live-Modellnachweis der Produktpfade.

Diese Übergabe liegt ausschließlich auf `docs/main-integration-handoff-20261029`,
ausgehend von 6db5973; keine zusätzliche Änderung an main. Dauerhafter
Integrationsnachweis: `docs/evidence/consolidation-20261029/README.md`.
Der unabhängige Reviewbericht und eigene Prüfprotokolle liegen lokal unter
`.agent-output/`. Der separate Dokumentationscommit ist mit `git log -1` feststellbar.

Keine Branches/Sicherungen gelöscht, keine Tags/Releases, keine Aktualisierung
der stabilen Installation, keine Sicherheitsänderung oder neue Funktion.
Keine offene Störung der main-Integration. Branchbereinigung, erster Release und
stabile Offline-Einführung bleiben separate Entscheidungen. Ein späterer Rückweg
nach veröffentlichtem main wäre additiv zu planen, ohne History-Umschreibung.

Alle folgenden Einträge sind historische Nachweise, keine aktuellen Arbeitsaufträge.

---

# Historischer Arbeitsstand: gezielte Sicherheitskorrektur IR-1 (29.10.2026)

Branch `fix/ir1-integration-gate`, ab unverändertem Kandidaten
`4890dbedbc0409c01061b29ba69ccc6c76f8d906`. Code/Testcommit:
`b4132741671d7e96d5eb9f0b81d4c2fb650283c2`; nachfolgender Abschluss nur Dokumentation.
Lokaler und GitHub-Abschluss verwenden dieselbe eingefrorene Gate-Policy wie die
reguläre Freigabe; auch frühere noch nicht übernommene Runs werden geprüft.
Altfreigaben ohne vollständige Coverage werden sicher verweigert. Kein neuer
Wiederaufnahmeablauf für Altruns. Details: `docs/evidence/ir1/README.md`.

40 neue Regressionstests bestanden (Host, Windows 11, Python 3.13.16, Fake-Agenten,
temporäre Repos); echte v4→v5-Migration mit synthetischem Altbestand geprüft.
Vollständige Suite auf b413274: A **508 passed, 28 skipped**, B **211 passed**,
zusammen **719 passed, 28 skipped**, keine Fehler. Beide Auswahlen Host; vor B
alle AIDO-Instanzen als gestoppt geprüft. JUnit bestätigt vollständige disjunkte
Abdeckung aller bisherigen 707 Fälle plus 40 neue Fälle. Ruff/Format und
`git diff --check` bestanden. Eigene Testordner entfernt, keine Testprozesse übrig.
Kein neuer Sandbox-/Live-GitHub-/Live-Modellnachweis. Kein unabhängiger Review
dieser Korrektur: separate Codex-Sitzung muss `4890dbe..HEAD` prüfen.

main und origin/main bleiben `7f876b345ed52bf40d21e22df2c29cad9d489224`, Kandidat
bleibt 4890dbe. Keine Merges/Pushes/Branch-Löschungen/Tags/Releases und keine
Änderung der stabilen Installation oder realer Benutzerdaten. Nächster Schritt:
unabhängige Nachprüfung; keine main-/Release-Freigabe durch diese Eigenprüfung.

Alle folgenden Einträge sind historische Nachweise, keine aktuellen Arbeitsaufträge.

---

# Historischer Arbeitsstand: Git-/Release-Vorbereitung (28.10.2026)

**Vorbereitung abgeschlossen; ausdrückliche Freigabe für main ausstehend.**
Aktiver Branch `prep/main-release-20261028`; genaue Abschluss-SHA: `git log -1`.
main lokal/remote bleibt `7f876b3`. Keine Branches gelöscht, nichts gepusht,
kein Tag/Release, stabile Installation unverändert.

Zentrale direkte Projektanweisungen: `AGENTS.md`; Claude importiert `@AGENTS.md`.
Migration separat gesichert (`2fe55ae`). Vorbereitung enthält die gesamte Entwicklung
8421063 plus freigegebenen Selbstentwicklungscommit 807fa8b (erhaltender Merge 1bbc247)
und Versionskennzeichnung 0.2.0 (a807d24). Release-Gates auf a807d24: **679 passed,
28 skipped** (A 488, B 191, beide Host), Ruff/Format bestanden. Wheel-Bau und
nicht editierbarer Paket-/Versions-Smoke bestanden; kein neuer Gesamtreview.
Abschlusscommit danach ausschließlich Dokumentation.

Vollständige Branch-/Commitliste, wiedergefundene WIP-Archive, Test-/Reviewumfänge,
Backupnachweise und konkreter Fast-Forward-Vorschlag: `docs/GIT_CONSOLIDATION.md`.
Noch nötige Release-/Offline-Einführungsentscheidungen: `docs/RELEASE_PREPARATION.md`.
Ollama nur vorgemerkt: `docs/FUTURE_DEVELOPMENT.md`. Ohne separate Zustimmung keine
main-Änderung, Branch-Löschung, Veröffentlichung oder Änderung der stabilen Installation.

Die folgenden Abschnitte sind historische Nachweise und keine neuen Arbeitsaufträge.

---

# Historischer Arbeitsstand: Update-Koordination (28.10.2026)

Neuer Branch `fix/update-write-coordination` auf verifiziertem `49af1fb`. Die beiden
Major-Risiken werden durch gemeinsame OS-Operationssperren, eine dauerhafte Datenbarriere
und Generationserkennung behoben. Technische Begründung, Testarten, Einführungsvoraussetzungen
und Reviewstatus: `docs/evidence/phase5/coordination/README.md` (ab Repositorywurzel).
Produktstand `3bef448` unabhängig freigegeben (R2: APPROVED; A/B/F1/F2 FIXED).
`e357032` ergänzt ausschließlich einen unabhängig geprüften Datumstest-Fix und Nachweise.
Abschließende vollständige Suite auf `e357032`: **674 passed, 28 skipped**, 601,24 s.
Bereit für separate Git-Konsolidierung; danach ausschließlich Dokumentationsabschluss.
Keine Änderung an main, kein Merge/Push/Release und keine Git-Bereinigung.

Die nachfolgenden Abschnitte dokumentieren den historischen Abschlussstand vor dieser Korrektur.

---

# Implementation checkpoint – 2026-10-27 (phase 5 close-out)

- Branch: `fix/phase5-closeout` (from `feat/phase5-routing-updater` @ `10fc9e3`), pushed; not
  merged anywhere. `main` (`7f876b3`) and `aido/integration/20261026-183155-33b2` (`807fa8b`)
  untouched. Only open phase-5 problems were worked on; no new features.
- Updater fixes: per-start launch token (a late survivor of an interrupted switch ends before port
  and database), one launcher per installation (`launcher.lock`), health address of a schema
  rollback read by the target version's own `load_config()` (no guessing; undeterminable ->
  nothing switched), no server start while a confirmed data restore or a recorded switch cannot be
  withdrawn/confirmed (exit 3), strict reads for every install.json decision and read-modify-write,
  work barrier on the target until the launcher confirms the switch, no update/rollback while a
  switch is unconfirmed (from reviewing `d829b99`).
  While a rollback could still erase new data, the web API refuses every write (409).
- Reviews (Codex gpt-6.1-sol, high): C1 -> C2 -> C3 (updater), overall review -> re-check 1 ->
  re-check 2. The originally open items (late server start, YAML address, unreviewed `d829b99`)
  are FIXED. Final verdict CHANGES_REQUESTED: 2 major edge cases remain (write request admitted
  before the protective state with a delayed body; a separately started `aido scheduler` ignores
  the update lock), no critical; they need a cross-process lock (architecture change, not started).
  Reports: `docs/evidence/phase5/reviews/closeout-*.md`.
- Evidence on the final code `0e27be2`: full suite 656 passed, 28 skipped (POSIX-only), ruff/format
  clean; GUI updater E2E passed; real-process launch-token check; environment B 8/8 green.

# Implementation checkpoint – 2026-10-26 night (expansion phase 5)

- Branch: `feat/phase5-routing-updater` (from `feat/phase4-github-selfdev` @ `4cc49d1`), pushed.
  `main` untouched. Details and evidence: `docs/evidence/phase5/README.md`.
- Built: project rules for agents (`agents/rules.py`), honest review coverage
  (`engine/review_context.py`, gate), provider-bound model/effort routing with learned rules
  (`engine/routing.py`, `engine/learning.py`, `storage/routing.py`, schema version 5), planner
  panel, per-test watchdog/failure log, stable installation + one-click updater (`updater/`,
  `docs/UPDATER.md`), `{aido_python}` test command placeholder.
- Real tests: Codex/Claude instruction-file canaries; updater E2E through the GUI (two releases,
  broken release with migration rolled back, schema rollback with confirmation); first real
  self-development run (stable AIDO on port 8780 developed AIDO: planner -> worker -> sandbox
  tests + checks -> Codex review approved -> `aido/integration/20261026-183155-33b2` = `807fa8b`).
- Reviews (Codex gpt-6.1-sol, high): R1-R3 rules+coverage APPROVED, R4-R6 routing APPROVED,
  R7-R9 updater not approved after two rounds; final overall review not approved after two rounds (open: late server start, YAML address parsing):
  `docs/evidence/phase5/reviews/final-overall.md`.

# Implementation checkpoint – 2026-10-26 evening (real GitHub test, self-development analysis)

- Branch: `feat/phase4-github-selfdev` (from `feat/phase3-autonomy` @ `133b1cc`); `main` untouched
  (local and `origin/main` = `7f876b3`); `feat/phase3-autonomy` and `feat/autonomous-orchestrator`
  unchanged.
- Tests: host `pytest` 557 passed, 28 skipped; sandbox environment A at real checkout depth 372
  passed, 28 skipped, 184 deselected (6:04 min); environment B on the host 185 passed (one
  unidentified failure in 1 of 6 runs, open); `ruff check .`, `ruff format --check src tests` clean.

## Real GitHub integration test

Private throw-away repository `marlow-rischmueller/aido-github-demo`, separate AIDO instance
(`AIDO_HOME`, port 8765), driven through the GUI (Edge/Playwright), real Claude worker (sonnet/medium)
and Codex reviewer (gpt-6.1-sol/high) with the subscription logins. Verified live: register, task,
worker, sandboxed tests + mandatory check, review, push, PR with evidence, merge refusals for
failing/pending GitHub commit statuses, real merge (GitHub `main` = exactly the verified commit,
PR `MERGED`), local completion, missing Git login, missing gh login, network failure, base moved
on GitHub, foreign commit on the remote integration branch (GitHub itself reported `CLEAN`),
automatic push/PR and the refused automatic merge. 8 defects found and fixed (G1-G8, GUI card never
showed the GitHub state, PR evidence gaps incl. commits inherited from an unmerged earlier run).
Details, not tested parts and the demo repository's final state:
`docs/evidence/phase4-github-live/README.md`.

## Self-development: root causes of the sandbox test problems

Reproduced in small targeted runs (`docs/SELF_DEVELOPMENT.md`): U1 loopback blocked → Windows
`socket.socketpair()` (asyncio self-pipe) hangs forever → every TestClient/uvicorn test hangs; U2 the
first such test (`test_engine_api.py`, after ~34 % of the tests) blocked the old 90-minute run; U3
`fatal: '$GIT_DIR' too big` in deep checkouts + two unbounded test loops (also without sandbox);
U4 child `python -m aido` imported the main folder's editable install (wrong code on the host,
"No module named aido" in the sandbox); U5 Git's local transport needs MSYS2 `sh.exe`, which cannot
start in the sandbox (0xC0000142); U6 the sandbox replaces TMP/TEMP (only TMPDIR arrives).
Remedy (tests only): fail-fast loopback guard, markers `loopback`/`git_transport` with two
documented environments, `own_sources_env()`, `Env.tick_until()`, `--basetemp=.pytest-tmp`.
Also verified: AIDO's Claude worker does not load the repository's `CLAUDE.md`; the Codex
reviewer gets at most 60 KB per changed file (`scheduler.py` 92 KB, `storage/engine.py` 68 KB are
always cut).

## Independent review (Codex gpt-6.1-sol, high)

| Review | Range | Result | Fixed in |
|---|---|---|---|
| P4-R1 | `133b1cc..211e8c9` | CHANGES_REQUESTED: 1 major (doc suggested another port as protection for environment B), 5 minor (per-task isolation in PR body, Markdown/HTML injection via titles, GUI merge button compared with the moved local tip, stuck "loading" state, missing evidence section); no merge bypass found; 115k tokens | `1e5f334` |
| P4-R2 | `211e8c9..1e5f334` | targeted re-check: all 6 FIXED; 1 new minor (evidence intro called host runs sandbox runs); 46k tokens | next commit (wording, verified by reading) |

# Implementation checkpoint – 2026-10-26 (expansion phase 3)

- Branch: `feat/phase3-autonomy` (from `feat/autonomous-orchestrator` @ `599a189`), not pushed yet
  at the time of writing; `main` untouched (local and `origin/main` = `7f876b3`).
- Environment: Windows 11 Pro 26200, Python 3.13, Claude Code (Pro login), codex-cli 0.164.0
  (ChatGPT Plus login), gh 2.102.1 (keyring login). No API keys. WSL/Windows Sandbox/Docker not
  installed (user decision: evaluated, installation postponed).
- Tests on the host: `pytest` → 551 passed, 28 skipped (POSIX-only), including the Edge/Playwright
  GUI test; `ruff check .` and `ruff format --check src tests` clean.

## Phase 0 – Windows isolation

Comparison and recommendation (WSL2 distribution without drive mounts/interop, non-sudo user) in
`docs/SANDBOX_EVALUATION_2026-10-26.md`. User postponed it; nothing installed, no Windows security
setting changed. Existing isolation unchanged; Codex worker stays refused for isolated projects.

## What was built (all without extra model calls unless stated)

| # | Feature | Where | Tests |
|---|---|---|---|
| 1 | Precautionary pause per provider/window (default 90 %), resume after reset + 2 min, restart-safe, run bounds re-checked after the wait, planning requests saved and resumed; Codex usage via `codex app-server account/rateLimits/read` | `engine/quota.py`, `agents/codex_quota.py`, scheduler `_quota_precaution`, `planning.resume_due` | `tests/test_quota.py` |
| 2 | Mandatory extra checks + reviewer-requested checks (`requested_checks` in the review schema) run by AIDO on the exact SHA; gate requires them; consolidated corrections; output summaries | scheduler `_test_step/_review_checks/_gate`, `engine/testrun.py` | `tests/test_checks.py` |
| 3 | Optional GitHub: status, push (own branches, displayed repo only, never force), one PR per run with evidence, merge as atomic fast-forward push of the verified commit after checks; opt-in automation | `engine/github.py`, `git/repo.py remote_run` | `tests/test_github.py` (local bare repo + fake gh) |
| 4 | Efficiency figures (rates with sample size, tokens normalized per CLI, history from events) in run reports | `engine/metrics.py`, `agents/transcript.token_totals` | `tests/test_quality.py` |
| 5 | Task quality hints (too large, vague, short, duplicates) in previews; one confirmation before real runs; planner/worker guidance for small tasks and targeted reading | `engine/quality.py`, `backlog.preview`, `scheduler.quality_report` | `tests/test_quality.py` |
| 6 | Verified checkpoints, loss-free restore of the latest finished run (backup ref, CAS, one transaction, intent-based recovery), undo of a local completion, stale-lock healing of AIDO worktrees | `engine/checkpoints.py`, scheduler `recover` | `tests/test_checkpoints.py` |
| 7 | Night/day/24 h/7 d reports and project handoff (Markdown, JSON, importable open tasks), scrubbed | `engine/handoff.py` | `tests/test_handoff.py` |
| 8 | Self-development readiness: pytest tests the checkout's sources; sandboxed tests get temp/home in the checkout | `pyproject.toml`, `engine/testrun.py`, `docs/SELF_DEVELOPMENT.md` | see below |

GUI (German): settings for thresholds/checks/GitHub, quota card with "Codex-Stand jetzt abfragen",
topbar usage chips, waiting plan view, quality confirmation at run start, checkpoint card, GitHub
card with push/PR/merge, report downloads.

## Live evidence (real agents, subscription logins, throw-away demo repo)

`docs/evidence/phase3-live/`: run `20261026-022409-278b` – sandbox isolation, Claude worker
(sonnet/medium) implemented `subtrahiere`, AIDO ran `python-unittest` (2 tests OK) and the
mandatory check `py-compile` on the exact commit `9c08b2b`, Codex reviewer (gpt-6.1-sol/high,
without shell) approved, fast-forward into the integration branch, report + handoff generated.
Real usage numbers read before the run: Codex 5 h 46 %, week 21 % (`codex app-server`); Claude
5 h 75 %, week 54 % (rate_limit_event). Tokens: 47,509 input (74 % cache), 1,463 output.
Also live: `codex app-server` usage read (no model call) and `gh pr list`/`ls-remote` field check on
the AIDO repository (read-only).

**Only simulated (tests):** reaching 89/90/95 % and a real reset, Codex limits, interruption during
review/correction/planning, restarts, reviewer-requested checks (the live reviewer requested none),
GitHub push/PR/merge (local bare repository + fake `gh`; no real PR was created), restore and undo.
A real limit has not occurred naturally in this phase.

## Independent reviews (Codex gpt-6.1-sol, high, ChatGPT Plus login)

| Review | Commit | Scope | Result | Fixed in |
|---|---|---|---|---|
| R1 | `6cc3f9d` | quota pause | 3 major (run bounds after wait, planning not resumed, cached Codex usage) | `aee9428`, confirmed by R2 |
| R2 | `aee9428` | checks + R1 re-check | R1 fixed; 3 major (removed allowlist entry dropped a check, plan cancel race, failed check lost after crash) | `1b5aad8`, confirmed by R3 |
| R3 | `1b5aad8` | GitHub + R2 re-check | R2 fixed; 2 major (base movement during merge, undisclosed push URL), 1 minor | `84d984a`; one gap (all push URLs) fixed `0f48c1e`, confirmed by R6 |
| R4 | `84d984a` | quality + metrics | 5 major, 2 minor (size lost after import, cache accounting, fake zero tokens, retries/blocked history, numbered lists, exact duplicates) | `0f48c1e`, all confirmed by R6 |
| R5 | `84d984a` | checkpoints + reports + R3 re-check | 6 major, 3 minor (push URLs, scrubbing, undo race, restore crash consistency, checked-out branch, mutable history, heal ownership, JSON import, GUI button) | `0f48c1e`; R6: 7 of 9 fixed |
| R6 | `0f48c1e` | targeted re-check of R4/R5 | 14/16 fixed; 2 major (quoted JSON secrets, stale backup as restore proof), 2 minor (historical rounds, `.aido-tmp` collision) | `0872027` (2nd correction round, verified by tests; covered by the final review) |

Token use reported by Codex per review: 94k, 113k, 127k, 79k, 117k, 97k.

**Final overall review** (`gpt-6.1-sol`, high): attempt 1 on `f4b91d3` aborted by Codex with
"Selected model is at capacity" after 147k tokens - no result, not counted as approval (AIDO now
classifies this message as a technical retry, `agents/limits.py`). Attempt 2 (181k tokens):
CHANGES_REQUESTED, 5 major (continuation over an externally changed integration branch, force
removal of dirty task worktrees, `insteadOf` redirect to another repository, unscrubbed PR body,
unbounded task-setup retries); requirements: sandbox honestly deferred, GitHub partial (not
validated against GitHub), self-development correctly "not ready". Fixed in `7c75f3d`; targeted
re-check (58k tokens): 4 FIXED, 2 NOT FIXED (ignored files still lost on cleanup, filesystem setup
errors unbounded) → fixed in `b844df9` with regression tests (second correction round; no further
review run, so these two fixes are verified by tests only).

## Self-development (feature 8)

See `docs/SELF_DEVELOPMENT.md`. Sandboxed run of AIDO's own suite: timed out after 90 min at about 32 % with 2 failures (likely TestClient needing loopback, which the sandbox blocks) – **not proven**; AIDO-develops-AIDO is therefore not yet safe as a routine.

## Known limitations / open points

- Stronger Windows isolation not installed (decision pending); agent CLIs run with the user's
  rights; Codex worker refused for isolated projects.
- Claude usage is known only from the last call (no zero-cost query); Codex usage is exact.
- GitHub flows are tested with a local bare repository and a fake `gh`, not against GitHub.
- Restore is limited to the latest finished run; merged commits are undone only by new changes.
- Quality heuristics warn; contradictions between tasks are not detected automatically.
- Improvement of overall efficiency by the new measures is not yet measured over many runs.

## Next step

Decide on WSL2 isolation (`docs/SANDBOX_EVALUATION_2026-10-26.md`), then a first real run on one
of your projects with GitHub PR creation enabled manually.
