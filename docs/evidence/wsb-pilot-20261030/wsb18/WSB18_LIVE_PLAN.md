# WSB18 – begrenzter Live-Plan (vorbereitet, NICHT ausgeführt)

Nur vertrauenswürdiger Code, keine Modellantwort. Ausführung erst nach unabhängigem Review des
korrigierten Stands und nur im genehmigten Umfang. Unverändert: 4096 MB, Netz/vGPU aus, drei
auditierte Freigaben, eine Sandbox zur Zeit, Halt bei jedem unklaren Stopp; nach jedem Schritt
`stopped`, `client_ended`, `cleanup_complete` = true, `io_stalled` = false und `wsb list` leer.
Ausführung aus einem **detached Worktree auf dem geprüften SHA**, `PYTHONPATH` auf dessen `src`
und `benchmarks/ollama`, Interpreter mit `-X pycache_prefix=%TEMP%\aido-pyc-<sha>` (Pflicht, SUB18-M1); vorher `answers release --root %LOCALAPPDATA%\AIDO-WSB-Pilot` und
Release-Block ins Manifest. Rohausgaben (stdout/stderr, Berichte, Journale, `runs\<id>\`)
werden unverändert gesichert und dem nächsten Reviewpaket beigelegt.

| # | Zweck | Starts | Inhalt | nötig für die 47 Antworten? |
|---|---|---|---|---|
| L0 | Bestand | 0 | `wsb_pilot check`, Werkzeug-Digest = Manifest = Release-Block | ja |
| L1 | Regression des geänderten Lebenszyklus (Mutex, `pre_read`, Speicher-Untergrenze) | 5 | `pass-probes`, `fail`, `host-timeout`, `output-flood`, `forged-valid` | ja |
| L2 | Abbruch + Strg+C | 2 | `wsb9-live-plan/wsb_cancel_live.py` | ja (Stoppnachweis auf neuem SHA) |
| L3 | Referenz-Probelauf mit Release-Block | 6 | 3 Suite-Referenzen über `answers run --execute` | ja |
| L4 | Machbarkeit Variante B (WSB18-3) | 1 | Gast schreibt eine bekannte Zeile auf stdout; prüfen, ob `wsb exec` sie an den Host weitergibt (Pipe, Obergrenze 4 KiB) | nur wenn Variante B gewählt wird |
| L5 | WSB18-4 über zwei Windows-Konten | 0–1 | zweites Konto startet `answers run`, während das erste den Mutex hält → muss verweigern | nur wenn ein zweites Konto existiert (derzeit nicht) |
| L6 | WSB13-2 echter blockierter nativer Aufruf | – | keine bekannte Gast-Technik (Oplock nicht verfügbar; Sperren/Sharing führen zu Fehlern statt Blockade) | **nein, nicht durchführbar** → Restgrenze offenlegen oder durch Variante B entfallen lassen |

Summe ohne optionale Schritte: 13 Starts (L1–L3). Bei Variante A zusätzlich: einmalig VHDX
anlegen/einbinden (Administrator, Nutzerfreigabe) und L1 `output-flood` auf dem Volume
wiederholen (erwartet: Schreibfehler des Gastes bei voller Platte, Lauf endet geordnet).
