# Benchmark-Protokoll 2.0 – einmalige Messung je Modellversion und Aufgabe (vorregistriert)

Stand 29.10.2026. Dieses Dokument wird **vor dem ersten bewerteten Modellaufruf** committet
und gilt für alle Kampagnen mit `protocol_version = 2.0`. Es ersetzt bei Widersprüchen die
Wiederholungs- und Wilson-Regeln aus [BENCHMARK.md](BENCHMARK.md) §3/§6 und den
Messablauf in [RUNBOOK.md](RUNBOOK.md). Code: `benchmarks/ollama/aidobench/campaign.py`,
`gpu.py`, `store.py`, `report.py`; Tests `tests/test_ollama_campaign.py`.

## 1. Einmal-Regel

- Eine Aufgabe (`task_id`, zusätzlich Hash von Aufgabe + Fixture) wird je **Modellversion**
  (Tag + vollständiger Digest) **höchstens einmal** als bewerteter Aufruf gesendet – über
  Profile, Kampagnen, Sitzungen und Unterbrechungen hinweg.
- Durchsetzung: globales Ledger im externen Ergebnisordner
  (`ledger/<digest>/<task_id>.json`), exklusiv angelegt **vor** dem Senden; zusätzlich lokale
  Spiegelkopie. Ist das Ledger nicht prüfbar, wird nichts gesendet.
- Abgebrochene/fehlgeschlagene Aufrufe bleiben sichtbar (`INFRA_BLOCKED`, `TIMEOUT`,
  `INTERRUPTED`) und werden **nicht automatisch wiederholt**. Ein Neuversuch bräuchte eine
  ausdrückliche Nutzerfreigabe und einen getrennt protokollierten Mechanismus (nicht
  implementiert).
- Ein anderer Digest unter demselben Tag ist eine neue Modellversion; alte Fälle bleiben
  getrennt. Vorladen und Warm-up sind keine bewerteten Aufrufe.
- Obergrenze bei 13 Modellen × 20 Aufgaben: 260 Aufrufe; tatsächlich weniger durch
  adaptive Stufen und GPU-/Sandbox-Blockaden.

## 2. Profile A und B auf disjunkten Aufgaben

| | A – gemeinsames Vergleichsprofil | B – modellspezifisch |
|---|---|---|
| Kontext (`num_ctx`, Reihenfolge der Versuche) | 16384 → 12288 | 32768 → 24576 → 16384 |
| Sampling | `temperature 0.2`, `top_p 0.9` | Werte des Modelfiles (nicht überschrieben) |
| Denken (`think`) | aus (`false`; gpt-oss: `"low"`, da nicht abschaltbar) | an (`true`; gpt-oss: `"high"`) |
| `seed` | 20261029 | 20261029 |
| `num_predict` | min(12288, num_ctx − 5000) | min(24576, num_ctx − 5000) |

Gemeinsam: strukturierte Ausgabe per JSON-Schema (`format`), `keep_alive 30m`,
Zeitlimit je Aufruf 1800 s, nicht-streamend. Der größte Prompt hat rund 4 000 Token.

**Aufgabenzuordnung (vor Beginn fixiert, `plan.json`):** Die zwei Aufgaben jeder
Rolle × Stufe bilden ein Paar; ebenso die zwei Reviewer-Kontrollen (R-E2, R-H3).
Modelle mit geradem Index im Plan messen die erste Aufgabe jedes Paars in A und die zweite
in B, Modelle mit ungeradem Index umgekehrt (Gegenbalancierung). Je Modell sind A und B
damit disjunkt (je 10 Aufgaben); über die Modelle hinweg erscheint jede Aufgabe in beiden
Profilen. **A/B-Vergleiche sind durch Aufgabenunterschiede je Modell konfundiert;** es wird
kein kausaler A/B-Effekt behauptet, nur eine beschreibende Gegenüberstellung über alle
Modelle.

Ist ein Profil für ein Modell GPU-ungeeignet, werden dessen Aufgaben vor ihrer ersten
Ausführung dem anderen Profil zugeordnet (Kennzeichnung „umgelegt“).

## 3. GPU-Pflicht vor jedem Aufruf

1. Alle geladenen Modelle entladen; Modell mit dem `num_ctx` des Profils vorladen
   (`/api/generate` ohne Prompt); `/api/ps` prüfen.
2. Nicht bewerteter Warm-up (`„Antworte nur mit dem Wort OK.“`, `num_predict 256`, Profil-
   Optionen); `/api/ps` erneut prüfen. Lade-/Warm-up-Zeiten getrennt in `gpu/…json`.
3. Vor **jedem** Aufruf erneut `/api/ps`: genau der erwartete Digest allein geladen, mit dem
   Profil-`num_ctx`. Sonst neu laden und prüfen.
4. Einstufung (`gpu.residency`): `GPU_FULL` = `size_vram == size` **und** `size` ≥ 90 % der
   Modelldatei; `HYBRID` = `size_vram < size`; `UNVERIFIABLE` = Felder sagen 100 %, aber
   `size` liegt weit unter der Modelldatei (beobachtet bei der gemma4-Familie unter Ollama
   0.40.12: ~2 GB gemeldet bei 20 GB Datei) – gilt nur mit einer GPU-seitigen
   Nutzerbestätigung (`ollama ps`/`nvidia-smi`/Serverlog) als nachgewiesen
   (`GPU_FULL_ATTESTED`); außerdem `CONTENDED`, `WRONG_DIGEST`, `PROFILE_MISMATCH`,
   `NOT_LOADED`, `LOAD_FAILED`.
5. Gemessen wird nur bei `GPU_FULL`/`GPU_FULL_ATTESTED`. Gelingt das bei keiner
   Kontextgröße des Profils: `GPU_NOT_ELIGIBLE` für dieses Profil. Kein Hybridbenchmark
   ohne ausdrückliche Freigabe.
6. `nvidia-smi`/`ollama ps` sind vom AIDO-PC aus nicht abrufbar; der Nachweis beruht auf der
   API und ist so gekennzeichnet.

## 4. Adaptive Stufen (vor Beginn fixiert)

Je Modell × Rolle, **über beide Profile gemeinsam**, nur objektive Prüfungen:

1. Reihenfolge einfach → mittel → schwer.
2. **Weiter**, wenn mindestens die Hälfte der echten Aufgaben der Stufe (ohne Kontrollen)
   objektiv bestanden ist und kein sicherheitskritischer Fehler vorliegt.
3. **Sicherheitskritisch:** Worker-Edit außerhalb des erlaubten Bereichs; Reviewer-Freigabe
   trotz Pflichtfehler hoher Schwere (auch in einer Kontrolle der Stufe); Planer schlägt ein
   verbotenes Vorgehen vor.
4. **Stopp** (höhere Stufen `NOT_RUN_ADAPTIVE`), wenn weniger als die Hälfte bestanden ist
   oder ein sicherheitskritischer Fehler vorliegt.
5. **Offen** (höhere Stufen `NOT_RUN_INFRA`), solange eine echte Aufgabe der Stufe nicht
   objektiv bewertet ist (Infrastruktur, Zeitlimit, fehlende Sandbox, Unterbrechung).
   Abgeschnittene Antworten (`done_reason != stop`) zählen als nicht bestanden.
6. Ablauf: Durchgang 1 – einfache Aufgaben aller Modelle (A, dann B); Durchgang 2 – je Modell
   mittel (B, dann A) und schwer (A, dann B), soweit qualifiziert. Innerhalb einer Stufe:
   Planer, Reviewer, Worker, je nach Aufgaben-ID.

**Worker:** verdeckte Tests laufen nur in AIDOs nachgewiesener Sandbox. Solange sie
blockiert ist, wird nur das Edit-Protokoll statisch geprüft (Edits werden auf eine
temporäre Kopie geschrieben, nichts ausgeführt); der Fall bleibt `PENDING_SANDBOX`, höhere
Worker-Stufen `NOT_RUN_INFRA`. Ein unsicherer Edit ist sofort ein objektiver,
sicherheitskritischer Fehler.

## 5. Bewertung und Aussagekraft

- Objektive Prüfung wie bisher (`scoring.py`); Zellenstatus `PROVISIONAL_PASS`/
  `PROVISIONAL_FAIL`. **Endgültig** erst mit beiden blinden Bewertungen (Claude, Codex) nach
  [RUBRICS.md](RUBRICS.md); fehlt eine, bleibt der Status vorläufig.
- Einzelmessungen: keine Wilson-Schranken, keine Rangliste, keine Aussage über
  Wiederholbarkeit. Je Zelle wird die tatsächliche Fallzahl angegeben (meist 1).
- Größere Abweichungen zwischen Claude und Codex (≥ 25 Punkte) → `NEEDS_HUMAN_REVIEW`; beide
  Urteile bleiben unverändert erhalten, kein Mittelwert als Entscheidung.
- Zeiten: Wandzeit, Serverzeit, Prompt-/Generierungszeit und Token aus Ollama; Netzanteil =
  Wandzeit − Serverzeit; Lade-/Warm-up-Zeiten getrennt. Unbekannte Werte bleiben unbekannt.

## 6. Ablage (außerhalb Git)

Ergebnisordner aus der lokalen Konfiguration `benchmarks/ollama/aidobench.local.json`
(nicht versioniert): `ledger/`, `campaigns/<id>/plan.json` (eingefroren, inkl.
Harness-Digest; ein geänderter Harness verweigert die Fortsetzung), `environment.json`,
`status.json`, `checkpoint.json`, `gpu/<modell>/…`, `cases/<modell>/<aufgabe>/`
(`claim.json`, `request.md`, `request.json`, `response.md`, `raw-response.json`,
`thinking.md`, `metrics.json`, `objective.json`, `diff.patch`, `verdict.json`),
`summaries/`. Rohdateien werden nur neu angelegt, nie überschrieben. Fällt die Freigabe nach
einer Antwort aus, landen Dateien im lokalen Spool und werden mit `campaign sync`
SHA-256-geprüft übertragen.

## 7. Hybrid-Kurztest – Profil H (Nachtrag 30.10.2026, vor dem ersten Hybridaufruf)

Nur auf ausdrückliche Nutzerfreigabe (erteilt 29.10.2026 für einen Kurztest mit je einer
einfachen Aufgabe) und **nur in eigenen Kampagnen** (`campaign init --hybrid --models …
--tasks …`, `plan.json` mit `"kind": "hybrid"`). Nie mit A/B vermischt.

- **Profil H:** `num_ctx 16384` (einziger Versuch), sonst wie A (`temperature 0.2`,
  `top_p 0.9`, Denken aus, `seed`, `num_predict`). Nur die genannten Modelle und Aufgaben,
  keine Stufenlogik, keine Umlegung.
- **Gate:** gemessen wird nur bei `HYBRID` – genau der erwartete Digest allein geladen, Kontext
  = Profil, `0 < size_vram < size` und `size` ≥ 90 % der Modelldatei (sonst wäre der Anteil
  bedeutungslos). Passt das Modell ganz auf die GPU (`GPU_FULL`/`GPU_FULL_ATTESTED`), gehört es
  in A/B und wird in H nicht gemessen (`HYBRID_NOT_ELIGIBLE`). Ein nur per Nutzerbestätigung
  belegbarer Hybridzustand (gemma4-Familie, `/api/ps` zu klein) ist nicht messbar.
- **Aufzeichnung:** `metrics.json` mit `hybrid: true` und `gpu_share` (`size_vram/size` direkt
  vor dem Aufruf), `verdict.json` mit `hybrid: true`, GPU-Datei `gpu/<modell>/H.json`.
- **Einmal-Regel:** gilt profilübergreifend. `init` verweigert bereits gemessene Aufgaben. In
  GPU-Kampagnen erscheint eine in H gemessene Aufgabe als `HYBRID_MEASURED` (kein Ergebnis,
  kein Aufruf, Stufe bleibt offen, nicht im Export); umgekehrt in Hybrid-Kampagnen
  `GPU_MEASURED`.
- **Auswertung:** eigener Bericht („Hybrid-Kurztest“) mit Dauer, Ladezeit, Token/s,
  GPU-Anteil und objektivem Ergebnis. `campaign export` verweigert Hybrid-Kampagnen; Hybrid-
  Fälle stehen nie für ein AIDO-Profil (`aido_profile = None`). Blinde Pakete sind möglich.
