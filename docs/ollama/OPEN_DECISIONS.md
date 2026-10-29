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
