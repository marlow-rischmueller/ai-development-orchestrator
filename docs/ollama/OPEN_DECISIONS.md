# Offene Produktentscheidungen (vor der Implementierung zu klären)

Jeweils mit **Vorschlag**; nichts davon ist entschieden.

| # | Frage | Vorschlag | Warum |
|---|---|---|---|
| D1 | Endpunkt des Ollama-PCs (IP/Name, Port) und ob DHCP-Reservierung vorhanden ist | feste IP per Router-Reservierung, Port 11434, Eintrag nur in `config.yaml` | stabile Adresse ohne DNS-Abhängigkeit; API nicht umkonfigurierbar |
| D2 | Netzschutz am Ollama-PC | Firewall nur für die IP des AIDO-PCs; kein TLS-Proxy in Stufe 1 | Ollama hat keine Authentifizierung; Proxy = zusätzlicher Betrieb |
| D3 | Dürfen Reviews eines lokalen Modells Aufgaben **freigeben**? | Projektschalter, Standard **aus**; bis zur Freigabe zählt ein Ollama-Review nur als Zusatzinformation, die Freigabe kommt von Claude/Codex | Gate-Sicherheit; Messungen müssen Eignung erst zeigen |
| D4 | Messprofil: einheitliche Parameter oder Herstellerempfehlungen je Modell? | einheitliches Profil „standard“ (num_ctx 32k, T 0,2) als Vergleichsbasis, Herstellerprofil optional zusätzlich | Fairness vs. Bestleistung |
| D5 | Erste Ausbaustufe | Reviewer + Planer (Inline-Material, kein neues Risiko), danach Worker W1 | geringstes Risiko, sofort nutzbar |
| D6 | Klartext im Heimnetz akzeptabel? | ja für Stufe 1, sichtbar gekennzeichnet | Heimnetz, keine Fremdgeräte vorausgesetzt |
| D7 | Werkzeugschleife W2 bauen? | erst nach W1-Messungen entscheiden | Aufwand/Risiko nur bei belegtem Nutzen |
| D8 | Verhalten bei ausgeschaltetem Ollama-PC während eines Runs | begrenzte Wiederholung (bestehend), danach Aufgabe blockiert mit klarer Meldung; optional Zustand „wartet auf Ollama“ (max. 2 h) | kein endloses Warten, kein stiller Anbieterwechsel |
| D9 | Benchmarks aus der GUI starten? | nein in Stufe 1 (CLI); GUI zeigt Ergebnisse | Messung ist seltener, bewusster Vorgang |
| D10 | Referenzlauf mit Claude/Codex als Obergrenze? | optional, nach Freigabe (Abo-Kontingent) | Einordnung „wie weit weg von den Cloud-Agenten“ |
| D11 | Automatische Modellwahl für Ollama | `auto` nur unter „geeigneten“ Modellen der Rolle/Stufe, sonst `needs_user`; manuelle Wahl immer möglich | Nutzerkontrolle bleibt |
| D12 | Werden Benchmark-Rohdaten im Repository versioniert? | ja, je Lauf eigener Branch/Commit; große Läufe ggf. gepackt | Nachvollziehbarkeit, nichts überschreiben |
| D13 | Kontextauswahl für Worker W1: aus `relevant_files` des Plans oder zusätzlich automatische Auswahl? | `relevant_files` + Dateien, die im Diff/Fehler genannt sind, im Budget; sonst Rückfrage | bewährt im Planer-Format |
| D14 | Abweichende Bewertungen Claude/Codex: wer entscheidet? | Nutzer sieht beide; gemittelt zählt, markiert | kein automatisches „Überstimmen“ |
