# Produktentscheidungen (Stand 29.10.2026)

Die Vorschläge der Vorbereitung wurden durch den Nutzerauftrag vom 29.10.2026 (lokal
abgelegt, nicht versioniert) entschieden bzw. ersetzt. Umsetzung: siehe
[IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

| # | Frage | Entscheidung |
|---|---|---|
| D1 | Endpunkt | vom Nutzer genannt; nur in `config.yaml` bzw. lokaler Benchmark-Konfiguration, nie versioniert |
| D2 | Netzschutz | Firewall am Ollama-PC nur für den AIDO-PC (Nutzeraufgabe, AIDO ändert keine Regeln); keine Portfreigabe |
| D3 | Lokale Reviews als Freigabe | Standard **beratend**; bindend nur nach Eignungsnachweis (PASS mit objektiv + Claude + Codex) **und** projektbezogener Aktivierung der exakten Modellversion |
| D4 | Messprofil | beide: A gemeinsames Vergleichsprofil, B modellspezifisch – auf **disjunkten** Aufgaben je Modell |
| D5 | Erste Ausbaustufe | alle drei Rollen (Abschlusskriterium des Auftrags) |
| D6 | Klartext im Heimnetz | erlaubt nur für private/Loopback-Adressen, in der GUI gekennzeichnet |
| D7 | Werkzeugschleife W2 | nicht gebaut; erst nach Worker-Messungen (Sandbox derzeit blockiert) |
| D8 | Ollama-PC aus | persistenter Zustand `waiting_provider` mit Backoff, konfigurierbare Höchstdauer (0 = unbegrenzt), kein Anbieterwechsel |
| D9 | Benchmark aus der GUI | nein, CLI; GUI zeigt Server, Inventar, Eignung |
| D10 | Referenzlauf Claude/Codex | nicht durchgeführt (Kontingent); weiterhin optional nach Freigabe |
| D11 | Automatische Modellwahl | keine `auto`-Wahl für Ollama; Empfehlungen nur als Anzeige |
| D12 | Rohdaten im Repository | **nein** – nur lokal/Netzfreigabe; im Repository nur datenarme Übersichten |
| D13 | Worker-Kontext | im Aufgabentext genannte Dateien zuerst, dann kleinste Dateien im Budget des Profils; Dateiliste immer; Rückfrage möglich |
| D14 | Abweichende Bewertungen | ≥ 25 Punkte → `NEEDS_HUMAN_REVIEW`, beide Urteile bleiben erhalten, kein Mittelwert als Entscheidung |

## Entscheidungen vom 30.10.2026 (Entwicklungsphase lokale Worker und Reviewer)

| # | Frage | Entscheidung |
|---|---|---|
| D15 | Hauptplanung | bleibt bei Claude/Codex (Gesamtplanung, Architektur, Zerlegung, Abhängigkeiten, Akzeptanzkriterien, Sicherheitsanforderungen); lokale Modelle für geeignete Umsetzungen und Zusatzreviews |
| D16 | Mehrere lokale Reviewer | beratend; Standard `gemma4:31b-it-q4_K_M` + `qwen3.8:27b`, getrennte Kontexte; keine Mehrheitsentscheidung über Befunde; Zusatzprüfung durch Claude/Codex nur nach Nutzerentscheidung oder gespeicherter Freigabe ([ADVISORY_REVIEWS.md](ADVISORY_REVIEWS.md)) |
| D17 | Worker-Kandidaten | `qwen3-coder:30b`, `qwen3.8:27b` – vertiefte Stufe `worker-v2`, Ziel- vs. Detailfassung ([LOCAL_WORKER_TASKS.md](LOCAL_WORKER_TASKS.md)) |
| D18 | R-E2 | historische Aufgabe unverändert; neue Fassung `reviewer-order-v2` mit neuen Ids, Messung von gemma4:31b und qwen3.8:27b nach unabhängiger Prüfung |
| D19 | Sichere Worker-Testumgebung | **offen – Nutzerentscheidung** ([SANDBOX_DECISION_20261030.md](SANDBOX_DECISION_20261030.md)); bis dahin keine Worker-Messung, keine Ausführung der 24 gespeicherten Antworten |
