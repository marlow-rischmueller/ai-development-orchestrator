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
sichere objektive Bewertung der 47 gespeicherten Antworten – [STRATEGIC_PRIORITY_2026-11-03.md](STRATEGIC_PRIORITY_2026-11-03.md).
Dartssoftware in separater Session; `CustomDartSoftware` unverändert.

Branch `feat/windows-sandbox-pilot-20261030` (lokal). **Code `1c20fd2`**, danach nur Doku.
`main` = `fa22d4b` unverändert. Nachweis: [WSB19_RECORD.md](evidence/wsb-pilot-20261030/wsb19/WSB19_RECORD.md),
Bewertung + Einrichtungsplan [VHDX_OUTPUT_VOLUME.md](evidence/wsb-pilot-20261030/wsb19/VHDX_OUTPUT_VOLUME.md),
Live-Plan [WSB19_LIVE_PLAN.md](evidence/wsb-pilot-20261030/wsb19/WSB19_LIVE_PLAN.md).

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
geprüfter Ausführungsweg für die vorhandenen Modellantworten – [STRATEGIC_PRIORITY_2026-11-03.md](STRATEGIC_PRIORITY_2026-11-03.md).
Die Dartssoftware wird in einer **separaten Claude-Code-Session** entwickelt; diese AIDO-Session
ändert nichts an `CustomDartSoftware`.

Branch `feat/windows-sandbox-pilot-20261030` (lokal). **Code `bb0cde9`**, danach nur Doku.
`main` = `fa22d4b` unverändert. Nachweis: [WSB18_RECORD.md](evidence/wsb-pilot-20261030/wsb18/WSB18_RECORD.md),
Live-Plan [WSB18_LIVE_PLAN.md](evidence/wsb-pilot-20261030/wsb18/WSB18_LIVE_PLAN.md).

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
[STRATEGIC_PRIORITY_2026-11-03.md](STRATEGIC_PRIORITY_2026-11-03.md). Alles andere zurückgestellt.

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). **Code `c8190be`**, danach nur
Doku. `main` = `fa22d4b` unverändert; keine Pushes, Merges, Branch-Löschungen.
Nachweise: [WSB17_RECORD.md](evidence/wsb-pilot-20261030/wsb17/WSB17_RECORD.md),
[MEASUREMENTS_20261103.md](ollama/MEASUREMENTS_20261103.md),
[LOCAL_MODEL_ASSESSMENT_20261103.md](ollama/LOCAL_MODEL_ASSESSMENT_20261103.md).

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
[STRATEGIC_PRIORITY_2026-11-03.md](STRATEGIC_PRIORITY_2026-11-03.md).

Branch `feat/windows-sandbox-pilot-20261030` (lokal, nicht gepusht). **Code `8b4b5b4`**, danach
nur Doku. `main` = `fa22d4b` unverändert; keine Pushes, Merges, Branch-Löschungen.
Gesamtnachweis: [WSB13_RECORD.md](evidence/wsb-pilot-20261030/wsb13/WSB13_RECORD.md).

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
  Vorbereitung + Startprozedur: [CAMPAIGN_PREP_20261103.md](ollama/CAMPAIGN_PREP_20261103.md).
- **Tests** (Windows 11, `.venv` 3.13.16): Suite A `3722f5a` 1222/33/214, `0b4ced5`
  1268/33/214, `8b4b5b4` 1288/33/214 (12:16 min) (passed/skipped/deselected; Lauf auf `02038e6`
  zugunsten des Endstands abgebrochen); WSB-/Treiber-/Kampagnendateien 470 passed/3 skipped; Ruff/Format/`git diff --check` sauber;
  Gegenproben: 12/18, 6/8, 13/13 neue Tests scheitern am jeweiligen Vorstand. Suite B nicht
  ausgeführt (keine `loopback`/`git_transport`-Tests berührt).
- **Freigaben nötig:** (1) Live-Plan [WSB13_LIVE_PLAN.md](evidence/wsb-pilot-20261030/wsb13/WSB13_LIVE_PLAN.md)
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
Gesamtnachweis: [WSB10_RECORD.md](evidence/wsb-pilot-20261030/wsb10/WSB10_RECORD.md).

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
  (Auftrag [review-request-WSB10-EXT.md](evidence/wsb-pilot-20261030/wsb10/review-request-WSB10-EXT.md)).
- **Entwurf** Ausführungstreiber (nur Planung): [WSB_ANSWER_DRIVER_DESIGN_2026-11-02.md](WSB_ANSWER_DRIVER_DESIGN_2026-11-02.md).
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

Branch `codex/sandbox-reviewer-v2-20261030`, Basis `ee0f7c2`, eigener Worktree
`.worktrees/codex-sbv2`. Berichtscommit `c36d3f5`, getesteter Codecommit `5a82405`:
103 passed/1 skipped (gezielte Benchmarkregression in direkter Entwicklungsumgebung),
Ruff/Format/Diff grün. Keine vollständigen A/B-Gates, keine unabhängige Reviewfreigabe.
Codex 0.166.0 zeigt weiter den `:root`-Lesefehler; 24 gespeicherte Worker-Antworten bleiben
unausgeführt. Neue positive/negative Reviewer-v2-Kandidaten separat vorbereitet, aktive
Suite und Historie unverändert. Claude prüft `ee0f7c2..5a82405` und integriert später;
Nutzer entscheidet die neue Isolation. Keine neuen Modellmessungen oder Produktdatenänderung.
Vollständige aktuelle Übergabe: [Codex-Handoff](CODEX_SANDBOX_REVIEWER_V2_HANDOFF_2026-10-30.md).
Dieser Eintrag betrifft nur den separaten Auftrag, nicht Claudes parallelen Runtime-Stand.

---

# Vorherige Übergabe: Ollama-Bewertungsrunde ausgewertet (30.10.2026)

- Branch `feat/ollama-integration-20261029`, Code unverändert `c257f77` (nur Doku-Commit
  danach); `main` unverändert; nichts gepusht.
- Blinde Bewertungsrunde `blind-20261030` vollständig: Claude 154/154 offiziell übernommen
  (ingest → `already_present`, keine Datei geändert), Codex 154/154 (6 Korrekturen, Audit
  nachgeprüft), `evalround collect` 300/0 Konflikte.
- Gesamtauswertung aller 13 Modelle und ZIP im Ergebnisordner (`auswertung-20261030/`,
  `AIDO_Ollama_Gesamtauswertung_20261030.zip`); Zusammenfassung in
  `docs/ollama/IMPLEMENTATION_STATUS.md` („Auswertung `blind-20261030`“).
- AIDO-Export vorbereitet (130 gültige Einträge), **nicht** in die Nutzerdaten importiert.
- Offen (Nutzer): Import-Freigabe, Sandbox für Worker, Suite-Korrektur `R-E2-control-docs`,
  Freigabe der Integration.

---

# Übergabe: Ollama-Integration (29.10.2026, abends) – historisch

**Zuerst lesen:** lokaler Auftrag `docs/AIDO_Ollama_Claude_Auftrag_LAN_2026-10-29.md` (nicht in
Git), dann `docs/ollama/IMPLEMENTATION_STATUS.md` (Abschnitte „Kurzstand“ und
„Wiederaufnahme“).

- Branch `feat/ollama-integration-20261029`, Code-Endstand `e2f08c0`; main unverändert.
- Implementiert und mit Fake-Servern getestet: Ollama für alle drei Rollen, Gate
  (lokale Reviews beratend), Warten auf den Server, GUI/CLI, Benchmark-Harness.
- Live-Benchmark abgeschlossen (105 Aufrufe); Übersicht `docs/ollama/LIVE_BENCHMARK_STATUS.md`,
  laufender Stand `AKTUELLER_STAND.md` im Ergebnisordner der Netzfreigabe.
- Codex-Reviews 1–14 CHANGES_REQUESTED, Befunde behoben; Zugangsdatenschutz auf
  Nutzerentscheidung als dokumentierte Best-Effort-Sicherung akzeptiert, **keine formale
  Freigabe**.
- Offen (Nutzer): GPU-Nachweis gemma4:31b/12b/e4b, Sandbox-Lösung für Worker-Tests,
  ggf. Hybridmessung nemotron, blinde Bewertungen (Startdateien im Kampagnenordner),
  Übernahme nach main nur mit ausdrücklicher Freigabe.

Alle folgenden Übergaben sind historisch.

---

# Aktuelle Übergabe: Qualitätsphase 1 abgeschlossen, Ollama-Phase vorbereitet (29.10.2026)

**Zwei Branches, beide nur lokal, nichts nach main.**

1. `refactor/quality-phase1-20261029` – Qualitätsphase 1, Basis `f0bfadf` (= main `fa22d4b`
   + Git-Abschlussnachweis). Code-Endstand `630ac33`, danach nur Dokumentation (Abschluss-SHA
   mit `git rev-parse refactor/quality-phase1-20261029`). Bericht:
   [QUALITY_PHASE_2026-10-29.md](QUALITY_PHASE_2026-10-29.md), Nachweise
   `docs/evidence/quality-20261029/`.
2. `prep/ollama-phase2-20261029` – Ollama-Vorbereitung, enthält den Phase-1-Endstand
   (Merge `3a45100`): `docs/ollama/` (Architektur, Plan, Benchmark, Runbook, offene
   Entscheidungen) und `benchmarks/ollama/` (20 Aufgaben, Fixture, Werkzeug `aidobench`).
   **Keine Produktimplementierung, keine Modellaufrufe, keine Messergebnisse.** Endstand
   `25fafcf` + Abschlussdoku; Suite auf `06b5947` A 577 passed/29 skipped, B 211 passed;
   fünf Codex-Reviews, Runde 5 APPROVED (`docs/evidence/ollama-prep-20261029/`).
   **Offener Befund:** AIDOs Sandbox-Verifikation scheitert hier mit Codex CLI 0.165.0
   („elevated Windows sandbox requires effective `:root` read access“) – isolierte Runs und
   die Benchmark-Bewertung werden dadurch (sicher) verweigert; vor dem Messtag klären.

Phase 1 behebt unbegrenzte Agenten-Neustarts nach unerwarteten Adapterfehlern, sichert den
Scheduler bei Lease-Verlust ab, führt eine Fähigkeitstabelle je Anbieter ein, teilt
`scheduler.py`/`storage/engine.py` in Module < 40 KB (API unverändert) und korrigiert
Prompts für Agenten ohne Dateizugriff. Tests auf `630ac33`: A **527 passed, 28 skipped**,
B **211 passed**; Ruff/Format/diff-check sauber. Unabhängige
Codex-Reviews 1–5: alle Befunde behoben bzw. einer begründet abgelehnt; Review 4 (`0211b98`)
und Review 6 (`630ac33`, Endstand): **APPROVED**.

Keine Änderung an main, origin, Tags, Releases, stabiler Installation oder Benutzerdaten.
Testarbeitsbäume `C:\Users\Darts\aq1t` und `C:\Users\Darts\aq1r` (detached, sauber)
können nach Durchsicht mit `git worktree remove` entfernt werden – nicht automatisch erfolgt.

Nächste Schritte (Nutzerentscheidungen): Branches prüfen; Übernahme nach main nur nach
ausdrücklicher Freigabe (Fast-Forward-fähig: Phase 2 enthält Phase 1). Offene
Ollama-Entscheidungen D1–D14 in `docs/ollama/OPEN_DECISIONS.md` (Branch 2) klären; danach
Implementierung nach `IMPLEMENTATION_PLAN.md` (P1–P3 zuerst), Messung nach `RUNBOOK.md`.
Restrisiken: `QUALITY_PHASE_2026-10-29.md` §7.

Alle folgenden Übergaben sind historisch.

---

# Historische Übergabe: Git-Bereinigung erfolgreich abgeschlossen (29.10.2026)

**Gemeinsame Basis ist main bei `fa22d4be89d30c7c707658027b2d55105a87f775`.**
Nach ausdrücklicher Freigabe von 6db5973 per Fast-Forward aktualisiert und normal
gepusht; origin/main und direkte GitHub-Abfrage bestätigen exakt dieselbe SHA.
Alle zehn genehmigten lokalen und fünf GitHub-Entwicklungsbranches gelöscht,
keine ausgelassene oder fehlgeschlagene Löschung. Keine weiteren refs bereinigt.

Aktueller Worktree auf dem erhaltenen `docs/git-closeout-20261029`; dieser
nachfolgende Dokumentationsabschluss basiert auf fa22d4b, eigene SHA mit
`git rev-parse HEAD`. Ausführungsnachweis/aktuelle Übergabe werden ausschließlich
lokal hier committet. main bleibt fa22d4b, kein weiterer Push. Deshalb enthält
main noch die historische Vorbereitung; vor neuem Branch diese lokale Übergabe lesen.
Eine spätere Übernahme des Ausführungsnachweises wäre separat freizugeben und ist
keine Voraussetzung für die nächste Entwicklungsphase.

Vollständige [Ausführung, gelöschte/verbliebene Branches, SHAs und Rohbelege](evidence/git-cleanup-execution-20261029/README.md).
Einstieg mit aktueller Einordnung: [GIT_CLOSEOUT.md](GIT_CLOSEOUT.md).
Zehn lokale Branches verbleiben: main, Dokumentationsbranch, vier `aido/*`, drei
WIP-Archive und main-Backup. GitHub ausschließlich main; keine Tags/Releases.
Alle AIDO-Worktrees/Zuordnungen unverändert, beide externen Git-Statusabfragen sauber.

Abschlussaudit vor diesem Dokumentationscommit: alle 103 vorher erreichbaren Commits
weiter erreichbar, exakt dieselbe Menge, nur genehmigte refs geändert. Drei vorhandene
Bundles verify/hashgleich, alle 49 direkten lokalen Nachweisdateien unverändert,
fsck sauber. Keine Alt-/Tempdateien, Reviews, Testnachweise oder Sicherungen entfernt.
Produkt-/Test-/pyproject-Diff zu b413274 leer. Keine Produkttestsuite wiederholt,
keine neue unabhängige Codefreigabe für Dokumentationsnachfolger. IR-1-APPROVED bleibt
auf 6db5973 begrenzt, historische 719 passed/28 skipped sowie unabhängige 149 passed.
Ruff **All checks passed**, Format **97 files already formatted**, Diffprüfung
bestanden; keine realen Modellaufrufe.

Keine ausstehende genehmigte Git-Operation und kein Integrations-/Pushblocker.
Claude nach neuem Entwicklungsauftrag: sauberen Stand/refs kurz prüfen und neuen
Branch von **main** erstellen. Zuerst Codequalität und Architektur umfassend analysieren,
danach gezielte Verbesserungen entwickeln, testen und unabhängig prüfen lassen;
veraltete/widersprüchliche Dokumentation abgleichen. Historische Erstaufträge nicht
erneut als offene Implementierungsliste behandeln. Ohne zwischenzeitliche Refabweichung
ist keine erneute vollständige Git-Historienanalyse erforderlich.

Ollama erst als anschließende, separat zu konkretisierende Phase. RTX-3090-Ti-PC im
Heimnetz, spätere Planer-/Worker-/Reviewerrollen und reproduzierbare Qualitäts-/
Performancevergleiche bleiben Vormerkungen. Heute kein Refactoring, keine Architektur-
vereinfachung und keine Ollama-Implementierung oder technische Vorentscheidung.
0.2.0 bleibt erster unveröffentlichter Releasekandidat. Finale Release-Gates und
die Offline-Einführung von Code/Launcher in die weiterhin alte stabile Installation
benötigen eigene Entscheidungen; heute kein Eingriff.

Alle folgenden Übergaben sind historisch; ihre erledigten Freigabepunkte gelten nicht mehr.

---

# Historische Übergabe: Git-Abschluss vorbereitet, Freigabe ausstehend (29.10.2026)

Gemeinsame Entwicklungsbasis: main = origin/main = live GitHub-main =
`6db597361683cd842f5f8c13821f75a3bc056b42`. Unabhängiges IR-1-APPROVED gilt exakt
für diese SHA, mit begrenztem Reviewumfang. Der Bericht ist jetzt zusätzlich unter
`docs/evidence/ir1/independent-review-6db5973.md` bytegleich versioniert.
Historische Hostnachweise erneut aus JUnit bestätigt: **719 passed, 28 skipped**;
unabhängiger gezielter Nachlauf **149 passed**. Keine neue Produkttestsuite,
Sandbox-/Live-Modellprüfung oder unabhängige Codefreigabe dieser Dokumentationssitzung.

Aktiver lokaler Branch `docs/git-closeout-20261029`, ab
`321694eb966cb265a90a305c541c3e6b49ec2080`; neue Abschluss-SHA mit `git rev-parse HEAD`.
321694e ist ausschließlich Dokumentation und bleibt unveränderter Vorfahr.
Neue Änderungen nur unmittelbar betroffene Git-/Release-/Übergabedokumente und
Inventare; Produktcode und Tests identisch zu b413274. Ruff bestanden, Format
97 Dateien sauber, Diffprüfung bestanden. Beide vorhandenen Bundles/hashgleich
verifiziert, fsck sauber. Ergänzendes Bundle/Manifest nach Abschlusscommit lokal
unter `.agent-output/git-closeout-20261029*` erstellen und vor Refänderungen prüfen.

**Zuerst [GIT_CLOSEOUT.md](GIT_CLOSEOUT.md) lesen.** Dieser Bericht enthält vollständige
Klassifikation aller 20 lokalen und sechs GitHub-Branches, exakte SHAs,
Vorfahren-/Inhaltsvergleiche, Worktree-/Backupzuordnung, Tempdateivorschläge und
Wiederherstellungswege. Rohinventare: `docs/evidence/git-closeout-20261029/`.
Keine PRs/Tags/Releases. Keine Branches/Nachweise/Worktrees entfernt und kein Push.
Alle `aido/*`-, Archiv- und Backuprefs bleiben erhalten; die stabile Installation
wurde nicht aktualisiert. Zwei zugehörige externe Taskworktrees sind sauber.

Ausstehend: **eine gebündelte Entscheidung**, Dokumentationsabschluss von 6db5973
auf die feste neue Abschluss-SHA per Fast-Forward übernehmen und normal pushen;
lokale L1–L9 und nach Integration L10 sowie GitHub R1–R5 löschen. Die vollständigen
Listen im Bericht sind die verbindliche Vorlage. Keine implizite Zustimmung durch
diese Übergabe. Vor jeder Ausführung alle SHAs/Status/PRs/Worktrees neu vergleichen.
Aktuellen Abschlussbranch behalten. Release/Tag und stabile Offline-Einführung sind
eigene Entscheidungen; `docs/RELEASE_PREPARATION.md` ist aktualisiert, 0.2.0 bleibt vorgesehen.

Nach genehmigtem Abschluss und neuem Auftrag kann Claude von sauberem main einen
neuen Entwicklungsbranch erstellen. Zuerst gesamte Codebasis auf Architektur,
Komplexität, Duplikate, ungenutzten Code, Modulgröße, Testqualität und veraltete
Dokumentation untersuchen; Verbesserungen aus Befunden ableiten und unabhängig
prüfen lassen. Alte Erstaufträge/Branchstände sind keine aktuelle Aufgabenliste.
Git-Historie nur bei zwischenzeitlicher Abweichung erneut vertieft untersuchen.

Zweite getrennte Phase: Ollama-Modelle auf Desktop-PC mit RTX 3090 Ti im Heimnetz,
später für Planer/Worker/Reviewer, mit reproduzierbaren Tests, vollständigen Artefakten,
unabhängigen Qualitäts-/Performancevergleichen und unverbindlichen Empfehlungen.
Anforderungen vor diesem Auftrag mit dem Nutzer klären. Heute keine Implementierung,
Modell-/Schnittstellenwahl oder Änderung von Netz-/Sicherheitsgrenzen.

Alle folgenden Übergaben sind historisch; der aktuelle Freigabepunkt steht oben.

---

# Historische Übergabe: main erfolgreich konsolidiert (29.10.2026)

Die ausdrücklich genehmigte Integration ist abgeschlossen: lokales `main`,
`origin/main` und direkt abgefragtes GitHub-`main` stehen auf exakt
`6db597361683cd842f5f8c13821f75a3bc056b42`. Ausgang war
`7f876b345ed52bf40d21e22df2c29cad9d489224`. Ausschließlich Fast-Forward,
anschließend normaler Push; keine neue Merge-SHA, kein Rebase oder Force-Push.
Alle bisherigen Entwicklungsbranches, Sicherungsrefs und Git-Bundles erhalten;
vollständige Commit-Historie und sauberer Arbeitsbaum nach Integration bestätigt.

Unabhängige IR-1-Nachprüfung auf 6db5973: **APPROVED**, 149 relevante Tests
bestanden, einschließlich der 40 neuen Fälle. Originalprobe und unabhängige
lokale/Fake-GitHub-Gegenproben blockieren unvollständige Nachweise; gültige
geerbte und automatische Übernahmen bestehen. Ruff/Format/Diff sauber.
Dokumentierte vollständige Host-Suite auf b413274 weiterhin gültig:
**719 passed, 28 skipped**. Keine neue Produktvalidierung in AIDOs Sandbox
oder mit Live-Agenten/GitHub-Mergepfaden; der tatsächliche normale main-Push
dieser Sitzung wurde dagegen direkt bei GitHub verifiziert.

Aktueller separater lokaler Dokumentationsbranch:
`docs/main-integration-handoff-20261029`, Basis 6db5973. Seine Änderungen dürfen
nicht als bereits nach main übernommen gelten. Integrationsnachweis einschließlich
Sicherungsprüfung und technischer Durchführung:
`docs/evidence/consolidation-20261029/README.md`.

Nächste Schritte bedürfen eigener Entscheidungen: Dokumentationsbranch übernehmen,
Branches bereinigen, erstes offizielles Release veröffentlichen und die stabile
Installation offline aktualisieren. Nichts davon ist mit der main-Freigabe
automatisch genehmigt. Keine offene Störung oder ausstehender main-Push.

Alle folgenden Übergaben sind historisch; ihre früheren Freigabevorbehalte für
die jetzt abgeschlossene main-Integration sind überholt.

---

# Historische Übergabe: IR-1-Nachprüfung (29.10.2026)

Gezielter Fix auf `fix/ir1-integration-gate` ab
`4890dbedbc0409c01061b29ba69ccc6c76f8d906`. Code/Testcommit:
`b4132741671d7e96d5eb9f0b81d4c2fb650283c2`; nachfolgende Änderungen nur Nachweise.
Erst `AGENTS.md`, aktuellen Checkpoint und `docs/evidence/ir1/README.md` lesen.

Die reguläre Gate-Policy gilt nun auch beim lokalen und GitHub-basierten Abschluss,
mit exakter integrierter SHA, eingefrorenen Einstellungen und Prüfung geerbter Runs.
40 neue Regressionstests grün. Vollständige Suite auf b413274: A **508 passed,
28 skipped**, B **211 passed**; insgesamt **719 passed, 28 skipped**, keine Fehler.
Host, Windows 11/Python 3.13.16, vor B keine AIDO-Instanzen. JUnit-Inventare
disjunkt und vollständig (707 bisherige + 40 neue Fälle), Ruff/Format/Diff sauber.
Die Migrationstests verwenden echte Migrationen mit synthetischen temporären Daten;
GitHub ist durch lokalen Git-Transport und FakeGh simuliert. Kein neuer Sandboxnachweis.

**Keine unabhängige Freigabe.** Nächste getrennte Codex-Sitzung: finalen HEAD mit
`git rev-parse HEAD` feststellen und `4890dbe..HEAD` prüfen; Schwerpunkt gemeinsame
Gate-Policy, alte/geerbte Runs, Pflichtprüfungen, SHA-/Einstellungsbindung und neue
Transportmarker. Eigenprüfung und Dokumentationsnachfolger ersetzen diesen Review nicht.

main und origin/main unverändert `7f876b345ed52bf40d21e22df2c29cad9d489224`, ursprünglicher
Kandidat unverändert 4890dbe. Keine Merges, Pushes, Branch-Löschungen, Veröffentlichungen
oder Eingriffe in stabile Installation/Benutzerdaten. Weiterhin keine Zustimmung für
main oder Release; nach unabhängigem Review wäre dafür separat konkret vorzubereiten.

Alle folgenden Übergaben sind historisch; insbesondere deren damaliger main-Freigabepunkt
ist keine Freigabe des korrigierten Kandidaten.

---

# Historische Übergabe: Git-/Release-Vorbereitung (28.10.2026)

**Am ausdrücklichen main-Freigabepunkt angehalten.** Erst `AGENTS.md`,
`docs/GIT_CONSOLIDATION.md`, `docs/RELEASE_PREPARATION.md` und den aktuellen Eintrag
in `IMPLEMENTATION_CHECKPOINT.md` lesen. Der Vorbereitungsbranch heißt
`prep/main-release-20261028`; seine genaue Spitze zeigt `git log -1`.

main lokal/remote weiterhin `7f876b3`; alle ursprünglichen Branchspitzen unverändert.
Keine PRs/Releases/Tags auf GitHub bei Live-Abfrage. 807fa8b in der Vorbereitung
konfliktfrei mit Historie integriert; abgebrochener erster Versuch bleibt eigenständig.
Drei wiedergefundene WIP-Sicherungen über `archive/recovered-wip-20261028-*` erhalten.
Zwei bestehende externe Taskworktrees sauber und unverändert, nicht entfernt.

Neue Commits: 2fe55ae (gemeinsame Anweisungen), 1bbc247 (Selbstentwicklungsmerge),
a807d24 (Versionsquelle 0.2.0/Inventar), nachfolgender reiner Dokumentationsabschluss.
Release-Vorprüfung auf a807d24 erfolgreich: A **488 passed, 28 skipped**, B **191 passed**,
Ruff und Format sauber (Host, keine realen Modelle). Wheel 0.2.0 gebaut; Import aus dem
entpackten Paket und CLI-Smoke mit vorhandenen Abhängigkeiten erfolgreich. Kein neuer unabhängiger
Gesamtreview und kein neuer Sandbox-A-Lauf. Bestehende Reviews bleiben umfangsgebunden.

Nach Freigabe Kandidaten-SHA und lokale/remote main-SHA erneut prüfen, nur Fast-Forward
und gegebenenfalls separat genehmigten normalen main-Push durchführen. Branch-Löschungen,
offizielles Tag/Release und Offline-Einführung der alten stabilen Installation bleiben
getrennte Entscheidungen. Lokales vollständiges Git-Bundle/Manifest unter `.agent-output/`;
kein Backup der Benutzerdaten. Vor Veröffentlichung Gates auf exakter finaler SHA erneut.
Ollama ist nur unter `docs/FUTURE_DEVELOPMENT.md` dokumentiert, nicht implementiert.

Die folgenden Abschnitte beschreiben historische Sitzungen, keine aktuellen Blocker/Aufträge.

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

# Session handoff – expansion phase 5 close-out (2026-10-27)

Read first, then `CLAUDE.md`, `IMPLEMENTATION_CHECKPOINT.md`, `docs/evidence/phase5/README.md`,
`docs/UPDATER.md`, `docs/SELF_DEVELOPMENT.md`, `docs/ARCHITECTURE.md` (phase 5 section),
`docs/SECURITY.md` (items 17-20). Requirements:
`docs/AIDO_Ausbauphase_5_Selbstentwicklung_Modellwahl_Updater_2026-10-26.md`.

## Git state

- Close-out branch `fix/phase5-closeout` (from `feat/phase5-routing-updater` @ `10fc9e3`), pushed;
  not merged anywhere. `feat/phase5-routing-updater` unchanged at `10fc9e3`. `main` untouched.
- Self-development result: `aido/integration/20261026-183155-33b2` (`807fa8b`, German timeline
  titles for `routing_rule_changed`/`review_incomplete`), created by the stable AIDO - kept
  unchanged; the user decides about taking it over.

## Local setups outside the repository

- Stable AIDO: `C:\Users\Darts\AIDO-stable` (launcher, `versions/dev-8e9fd38017`), data
  `C:\Users\Darts\AIDO-stable-home` (port 8780, real agents allowed, test commands with
  `{aido_python}`). Started with `AIDO_HOME=<data> python launcher.py`; currently stopped. Its
  launcher predates the launch token and launcher lock (see `docs/UPDATER.md`, limits).
- Updater E2E sandbox: `C:\aidoupd` (throw-away).

## Deliberate decisions – do not redo without new evidence

- Provider per role is the user's; automatic choice only of model/effort; no AI router.
- Learning only from real runs with automatic choices; reviewers/planner are not lowered by learning.
- A review approval needs AIDO's complete coverage record and the reviewer's explicit statement.
- Updater: side-by-side versions + stdlib launcher; trust = annotated v-tag on main with a
  release-gate record; no killing by stored pid; a server runs only with the launch token
  recorded in install.json; one launcher per installation; when in doubt about install.json the
  launcher starts nothing (exit 3) rather than risking a later restore over new work.
- Shell pitfall: never put backslashes into Bash heredoc Python edits; use script files or Edit.
- Never run the suite with a long `--basetemp` (Windows path length breaks environment B).

## Open points

- Overall review not approved: two major edge cases (in-flight write request before the
  protective state; standalone `aido scheduler` ignores the update lock). Next step if wanted: a
  cross-process data-protection lock in the data folder checked by every writer (web API,
  CLI scheduler) and set/cleared with the launcher's switch - then one targeted re-review.
- See "Offen / bekannte Einschränkungen" in `docs/evidence/phase5/README.md`.
- Release tags for AIDO do not exist yet (`aido release-gates --tag` is a user decision), as is the
  merge into `main` (via a reviewed PR) and taking over the self-development integration branch.
