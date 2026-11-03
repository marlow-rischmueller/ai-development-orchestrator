# Lokale Coding-Modelle – Zwischenbewertung und Empfehlung (03.11.2026)

**Vertrauensstufe:** Inhaltsurteil eines einzigen blinden Bewerters (Claude Sonnet, read-only,
keine Ausführung), n = 6 bzw. 17 Aufgaben je Modell, keine Signifikanz. **Objektive Tests
(Sandbox) stehen noch aus** – das Sandbox-Gate wartet auf das unabhängige Review WSB17-EXT.
Die Codex-Hälfte der Blindbewertung entfiel (Codex-Limit). Rohdaten und Einzelurteile liegen
privat unter `%LOCALAPPDATA%\AIDO\benchmark-eval\` bzw. im Ergebnisordner (nicht in Git).

## 1. Ergebnisse (worker-v2, Profil W, 32k, think off)

Klassen: **A** = vermutlich sofort lauffähig, **B** = mit kleiner Korrektur (≤ 15 min)
brauchbar, **C** = Nacharbeit teurer als direkte Umsetzung. Punkte 0–100 nach RUBRICS.md.

| Modell | Aufgaben | A | B | C | ⌀ Punkte | Laufzeit je Aufgabe |
|---|---|---|---|---|---|---|
| `qwen3.8:27b` | 17 (6 Runde 1 + 11 Runde 2) | 7 | 7 | 3 | 62 | 10–44 s (≈ 100 Tok/s) |
| `qwen3-coder:30b` | 6 (Runde 1) | 0 | 3 | 3 | 33 | 9–39 s (≈ 145 Tok/s) |

`qwen3.8:27b` nach Stufe: leicht 4A/2B (⌀ 79) · mittel 1A/3B/1C (⌀ 49) · schwer 2A/2B/2C (⌀ 57).
Direkter Vergleich Runde 1 (gleiche 6 Aufgaben, gegengewichtete Fassungen): `qwen3.8` besser
in 6/6 Aufgaben (⌀ 73 gegen 33).

Wiederkehrende Fehlerbilder (aus den Befunden):
- vom Modell **selbst geschriebene Tests sind oft falsch** und scheitern (≈ ein Drittel der Fälle);
- `replace_text`-Edits, deren Ankertext nicht exakt passt, werden nicht angewendet → Teile der
  Lösung (z. B. Persistenz/Migration) fehlen;
- Nebenläufigkeit/Atomarität (Claim-Cap, Resume nach Absturz) meist falsch;
- Stil: Restkommentare mit „Gedankengang“, überlange Zeilen, ungenutzte Importe.

Reviewer-v2 (Stichwort-Vorfilter, nur 2 Aufgaben): `qwen3.8:27b` 2/2, `gemma4:31b` 1/2.

## 2. Wirtschaftliche Einordnung (vorläufig)

- **`qwen3.8:27b` ist der einzige sinnvolle Kandidat** für Worker-Aufgaben; `qwen3-coder:30b`
  ist trotz höherer Geschwindigkeit inhaltlich deutlich schwächer (Stopp nach Runde 1 gemäß
  adaptiver Regel; Wiederaufnahme nur, falls die objektiven Sandbox-Tests das Bild drehen).
- **Lohnend:** leichte, klar spezifizierte Änderungen an 1–2 Dateien (Validierung, Fehlerfälle,
  kleine Bugfixes, reine Funktionen): ≈ 2/3 sofort brauchbar, Rest mit Minuten-Korrektur.
  Eine Generierung kostet 10–30 s lokale GPU-Zeit und kein Claude-/Codex-Kontingent; das
  Review durch Claude/Codex bleibt nötig, ist aber kleiner als eine Eigenimplementierung.
- **Grenzwertig:** mittlere Aufgaben mit Schemaänderung/Migration oder mehreren Schichten –
  nur mit sehr detaillierter Vorgabe und vorgegebenen Tests.
- **Nicht lohnend:** Nebenläufigkeit, Atomarität, Crash-Recovery, Sicherheitslogik (Pfade,
  Archive) – hier ist die Nachbearbeitung oft teurer als die direkte Umsetzung durch Claude/Codex.

## 3. Empfohlener Arbeitsablauf für die Zielanwendung

1. Claude/Codex zerlegt in kleine Aufgaben **und schreibt die Akzeptanztests selbst**
   (das Modell soll keine Tests liefern, nur Code).
2. Vorgabe in der Detailfassung (genaue Funktionen/Dateien), ganze Zieldateien mitgeben;
   Antwortformat bevorzugt `write_file` statt `replace_text` (vermeidet nicht angewendete Edits).
3. `qwen3.8:27b` generiert (Profil W); Tests nur in der Sandbox über den geprüften Treiber.
4. Claude/Codex prüft Diff + Testergebnis; höchstens eine Korrekturrunde, sonst selbst umsetzen.
5. Aufwand je Fall in `effort-log.jsonl` (CAMPAIGN_PREP §5) festhalten, um die tatsächliche
   Kontingentersparnis zu messen.

## 4. Kontingentverbrauch dieser Sitzung (soweit bekannt)

- Codex: 1 vollständige Review-Runde (WSB16-CODEX, ≈ 12 min) + 1 abgebrochene (65 494 Token
  laut CLI) → Limit bis 04.11.2026 17:56.
- Claude-Subagenten (Sonnet, mittlerer Aufwand): Zielanwendungs-Analyse ≈ 78 k Token,
  zwei Blindbewertungen ≈ 119 k + 105 k Token, eine interne Sicherheitsprüfung.
- Hauptsitzung: Verbrauch nicht messbar (unbekannt).
- Lokale GPU: 27 Worker- + 4 Reviewer-Aufrufe, zusammen ≈ 15 min Generierungszeit.

## 5. Offene Punkte

- Objektive Sandbox-Tests der 23 neuen und 24 alten Antworten (Gate: WSB17-EXT).
- Zweite unabhängige Blindbewertung (Codex) ab 04.11.2026 möglich.
- Verbleibendes Worker-Budget laut Nutzer: 13 von 36 Aufrufen (nicht verbraucht).
- `W2-M5-event-feed` gesperrt (W7-Befunde ungeklärt).
- Harness-Lücke: `campaign blind` unterstützt worker-v2-Fassungen nicht (Fehler
  „choose a variant“) – Blindpakete wurden deshalb lokal per Hilfsskript gebaut.
