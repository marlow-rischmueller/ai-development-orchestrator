# Korrektur WSB9-2 (02.11.2026): `01-check-pre-run.json` ist kein gültiges JSON

Befund des externen Reviews WSB9-EXT (auf `768de8a`, LOW, Nachweishygiene).

## Was falsch ist

- `01-check-pre-run.json` (unverändert erhalten, sha256
  `bd8acec9dc70c0469fac7deb5b15e0f67b9b0af450b502b3437e82b5935485b4`, eingecheckt in `d543d98`)
  trägt die Endung `.json`, lässt sich aber **nicht** parsen: In Zeile 4 (`wsb_cli`) und Zeile 7
  (`pilot_root`) stehen Windows-Pfade mit **unmaskierten** Backslashes (`"C:\Users\…"`;
  `json.loads` → `Invalid \escape: line 4 column 17`).
- Die Datei ist **keine Rohausgabe** von `wsb_pilot check`. Sie wurde in der Session vom
  01.11.2026 von Hand zusammengestellt: Das Feld `captured` nennt nur `13:3x UTC`, das Feld
  `note` der echten `check`-Ausgabe fehlt, und `supplementary_pre_run` enthält manuell
  gesammelte Beobachtungen (Prozessliste, Canary-Zählung, Digests, offline gerenderte
  Konfiguration). `wsb_pilot check` selbst gibt gültiges JSON aus (`json.dumps`).
- Bisherige Beschreibung in [LIVE_DIAGNOSE_20261101.md](../LIVE_DIAGNOSE_20261101.md) („Rohdaten“)
  war für diese Datei zu stark.

## Korrigierte Darstellung (Transkription, kein Originalnachweis)

[01-check-pre-run.TRANSCRIPTION-WSB9-2.json](01-check-pre-run.TRANSCRIPTION-WSB9-2.json), sha256
`516b9d09f7476fe6b5ff77723a9f92587abae0091c0ec99930cff94e0aa2b8a3`:

- Einzige Änderung: jeder Backslash in den Zeilen 4 und 7 verdoppelt (JSON-Maskierung). Kein
  Wert, keine Reihenfolge, kein Feld ergänzt oder entfernt.
- Prüfung (Skript in der Session, nicht eingecheckt): Original ungültig; Transkription parst;
  Rückwandlung `\\` → `\` ergibt **byte-identisch** das Original.
- Inhaltlich bleibt es dieselbe **handschriftliche Mitschrift** wie das Original: nicht
  unabhängig authentifiziert, keine Prozessausgabe.

## Andere Vorprüfungsdateien

Alle übrigen `*.json` unter `docs/evidence/wsb-pilot-20261030/` parsen (geprüft 02.11.2026).
`live-20261101-allowlist/01-check-pre-run.json` und `live-20261101-full/01-check-pre-run.json`
sind ebenfalls Mitschriften: das Feld `check` entspricht der `check`-Ausgabe, `supplementary`
ist manuell ergänzt; das Feld `precheck_excerpt` der Allowlist-Datei ist ein **abgeschnittener**
Auszug (endet mitten im JSON). Für künftige Läufe: `check` per Umleitung direkt in eine Datei,
manuelle Beobachtungen getrennt und als solche gekennzeichnet (siehe WSB9-Live-Plan).
