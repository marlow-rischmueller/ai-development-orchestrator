# Claude-Subagent-Prüfung (Sonnet) von `02038e6..d048898` – Zusammenfassung

**Art:** interner Claude-Subagent mit getrenntem Kontext, ohne Codeänderungen. **Kein
Codex-Review und keine externe Sicherheitsfreigabe.** Umfang: `export_campaign`, `summary`,
CLI `answers export|summary`, Oplock-Probe (WSB16-1). Tests des Subagenten: 81 passed
(`test_wsb_answer_driver.py`, `test_wsb13.py`, `test_ollama_worker_v2_campaign.py`).

| Id | Schwere | Befund | Behandlung |
|---|---|---|---|
| SUB-1 | medium | `summary` zählte eine nach `--retry-unscored` erneut bewertete Antwort doppelt | behoben: letzter Endzustand je Schlüssel nach dem letzten Start |
| SUB-2 | low | fehlendes/nicht-boolesches `passed` wurde als Fehlschlag gezählt | behoben: nur boolesch, sonst unbewertet |
| SUB-3 | low | fehlerhafte Journalzeilen (`key` fehlt/unhashbar) lösten Ausnahmen aus | behoben: werden übergangen |
| SUB-4 | low | Export: Teilmengen bei Namenskonflikt, Nicht-Objekt-JSON, ungültige/leere Manifeste | behoben: jede Zeile und das Gesamtmanifest mit `load_manifest` geprüft, vor dem Schreiben auf vorhandene Dateien geprüft, leerer Export abgelehnt, CLI meldet sauber |
| SUB-5 | low | `io_stalled` zählt bei der Oplock-Probe als „sicher“, auch wenn die Blockade eine andere Ursache hätte | dokumentiert, nicht geändert: Aussage der Probe ist „Host bleibt handlungsfähig und stoppt“, nicht „Oplock nachgewiesen“; Gastprotokoll `oplock.json` nach dem Lauf manuell sichten |

WSB16-1 wurde für den Pfad `completed` als geschlossen bewertet; die ctypes-Strukturen der
Probe (OVERLAPPED x64, FSCTL 0x00090008, ERROR_IO_PENDING 997) als plausibel.
