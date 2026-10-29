# Übergabe an die nächste Claude-Sitzung: gemma4-Nachmessung und Hybrid-Kurztest

> **Erledigt (30.10.2026):** Auftrag A (Kampagne live-20261030a) und Auftrag B (Profil H, Kampagne hybrid-20261030a) sind ausgeführt; Ergebnisse und nächste Schritte in IMPLEMENTATION_STATUS.md und HYBRID_SHORT_TEST.md. Diese Datei ist historisch.

Stand 29.10.2026, abends. Diese Datei enthält bewusst keine LAN-Adressen oder Freigabepfade;
die stehen nur in der lokalen Konfiguration `%LOCALAPPDATA%\AIDO\ollama-bench\aidobench.local.json`.

## 0. Zuerst lesen und prüfen

1. `AGENTS.md`, dann der lokale Auftrag `docs/AIDO_Ollama_Claude_Auftrag_LAN_2026-10-29.md`
   (nicht in Git), dann `docs/ollama/IMPLEMENTATION_STATUS.md`, `docs/ollama/RUNBOOK.md`,
   `docs/ollama/BENCHMARK_PROTOCOL.md`.
2. Git: Branch `feat/ollama-integration-20261029`, Code-Endstand `e2f08c0` (A 654 passed/30
   skipped, B 213 passed). main nicht ändern, nichts pushen.
3. Ollama-API prüfen (`/api/version`, `/api/ps` leer?), Ergebnisordner schreibbar (aus
   **PowerShell** – die Bash-Umgebung sieht den UNC-Pfad nicht).
4. Kein Benchmark-Läufer aktiv (`Get-CimInstance Win32_Process | ? CommandLine -match aidobench`).

## 1. Befund GPU-Nachweis gemma4 (Nutzer, 29.10.2026, `server.log` + `gemma4-gpu-nachweis.txt` im AIDO-Ordner der Freigabe)

Ollama 0.40.12 startet gemma4 über `llama-server` und lädt je ein kleines Hilfsmodell
(gemma4-assistant, spekulatives Dekodieren) mit; die `/api/ps`-Größe ist deshalb zu klein.
Maßgeblich sind die Hauptmodell-Zeilen im Log:

| Modell | num_ctx | Schichten GPU | Ergebnis |
|---|---|---|---|
| gemma4:31b-it-q4_K_M (`17ba34c06c80…`) | 16384 | 61/61 | voll GPU (Karte 24,0/24,6 GB belegt) |
| gemma4:31b-it-q4_K_M | 32768 | 59/61 | **hybrid** |
| gemma4:12b-it-q4_K_M (`6114515d63c1…`) | 16384, 32768 | 49/49 | voll GPU |
| gemma4:e4b-it-q4_K_M (`dc35e8d9c606…`) | 16384, 32768 | 43/43 | voll GPU (Per-Layer-Einbettungen bauartbedingt im RAM) |

## 2. Auftrag A – gemma4 nachmessen (vom Nutzer freigegeben)

1. Volle Digests aus `campaigns/live-20261029b/plan.json` (Ergebnisordner) lesen und in die
   lokale Konfiguration eintragen:
   `"gpu_attestations": {"<digest 31b>": [16384], "<digest 12b>": [16384, 32768], "<digest e4b>": [16384, 32768]}`
   (UTF-8 **ohne BOM**; PowerShell `Out-File` schreibt BOM).
2. Eingefrorene Harness auf `e2f08c0`: Worktree `C:\Users\Darts\aobw` per
   `git -C C:\Users\Darts\aobw checkout --detach e2f08c0`.
3. Neue Kampagne (neue Harness ⇒ neue ID), gleiche Modellreihenfolge wie bisher (sonst ändert
   sich die A/B-Zuordnung):
   `campaign init --id live-20261030a --config <cfg> --models "<13 Tags in Planreihenfolge aus plan.json>" --include-new`
   Dann `campaign run` per `Start-Process` (RUNBOOK §4.3). Das globale Ledger überspringt alle
   bereits gemessenen Aufgaben; es laufen nur die gemma4-Modelle (31b in B automatisch mit 16k –
   im Bericht als Profilbedingung ausweisen). Erwartung grob 30–60 min.
4. Statusdatei: `%LOCALAPPDATA%\AIDO\ollama-bench\update-status.ps1 -Campaign live-20261030a`
   per `Start-Process` (vorher Worktree `C:\Users\Darts\aost` auf `e2f08c0` setzen).
5. Nach Ende: Audit (Residenz vor jedem Aufruf, Stufenregel; Skript-Idee siehe Verlauf in
   `IMPLEMENTATION_STATUS.md`), `campaign status --public docs/ollama/LIVE_BENCHMARK_STATUS.md`,
   `campaign blind`, `campaign handoff`, `campaign export`. Ergebnisse in
   `IMPLEMENTATION_STATUS.md` eintragen, committen.

## 3. Auftrag B – Hybrid-Kurztest (vom Nutzer am 29.10.2026 ausdrücklich freigegeben)

Ziel: Modelle, die nur hybrid (CPU+GPU) laufen, **getrennt ausgewiesen** mit **je einer
einfachen Aufgabe** messen; danach dem Nutzer berichten (Dauer, Token/s, Ladezeit, GPU-Anteil,
objektives Ergebnis) **mit Empfehlung**, ob weitere Hybrid-Tests sinnvoll sind (Kriterium vor
allem die Bearbeitungsdauer der einfachen Aufgabe; zum Vergleich die GPU-Modelle in
`LIVE_BENCHMARK_STATUS.md`).

- Kandidaten: `nemotron-cascade-2:30b-a3b-q4_K_M` (hybrid bei 12k–32k, ~91 % GPU) und
  `gemma4:31b` bei 32k. **Achtung Einmal-Regel:** für gemma4:31b sind nach Auftrag A alle
  einfachen Aufgaben bereits gemessen – dort gibt es keine ungemessene einfache Aufgabe mehr.
  Dem Nutzer das sagen; nicht wiederholen (ggf. neue Aufgabe nur nach Rückfrage).
- Die Harness kennt bisher **keinen** Hybridmodus (GPU-Gate verweigert HYBRID). Nötig: ein
  eigenes Profil `H` (z. B. num_ctx 16384, Sampling wie A), das HYBRID akzeptiert und den
  GPU-Anteil aus `/api/ps` in `metrics.json` festhält, beschränkt auf ausgewählte Modelle und
  Aufgaben (`--models`, `--tasks`), plus Kennzeichnung „hybrid“ in Plan, Fällen, Bericht und
  Export (nie mit GPU-Profilen vermischen). Mit Fake-Server-Tests absichern, eigene Kampagne
  (z. B. `hybrid-20261030a`). Das Ledger gilt profilübergreifend: die gewählte Aufgabe ist danach
  für diese Modellversion verbraucht.
- Aufgabenwahl: eine einfache Aufgabe mit objektiver Prüfung ohne Sandbox (Planer oder
  Reviewer, z. B. `P-E1-csv-export`); Worker nicht (Sandbox blockiert).

## 4. Grenzen, die gelten bleiben

Keine bezahlten APIs, keine Cloud-Modelle, keine Änderung an main/Firewall/Windows-Sicherheit,
keine Rohdaten in Git, keine Wiederholung gemessener Aufgaben, Sandbox weiterhin blockiert
(Worker-Tests nur `PENDING_SANDBOX`). Codex-Review-Runden für den Zugangsdatenschutz sind auf
Nutzerentscheidung eingestellt (Best-Effort, dokumentiert).
