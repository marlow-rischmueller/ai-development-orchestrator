# Dokumentverzeichnis

Stand 29.10.2026. Trennt **aktuelle** Dokumente (beschreiben den heutigen Code und gelten)
von **historischen** Aufträgen und Nachweisen (bleiben unverändert erhalten, beschreiben
einen früheren Stand oder einen damaligen Auftrag). Umfang und Priorität bestimmt die
verbindliche Spezifikation (unten). Was tatsächlich umgesetzt ist, zeigen Code und Tests;
weicht ein aktuelles Dokument davon ab, ist das Dokument zu korrigieren – eine fehlende
Umsetzung hebt aber keine Anforderung der Spezifikation auf.

## Aktuell – zuerst lesen

| Dokument | Inhalt |
|---|---|
| [`../AGENTS.md`](../AGENTS.md) | Regeln für direkte Entwicklungssitzungen (über `CLAUDE.md` importiert) |
| [`SESSION_HANDOFF.md`](SESSION_HANDOFF.md) | aktueller Übergabestand oben, darunter historische Übergaben |
| [`../IMPLEMENTATION_CHECKPOINT.md`](../IMPLEMENTATION_CHECKPOINT.md) | Branch/SHA, Tests, Reviews je Sitzung (oberster Eintrag aktuell) |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | Komponenten, Zustandsautomat, Invarianten, Git-Strategie |
| [`SECURITY.md`](SECURITY.md) | Sicherheitsgrenzen 1–21 |
| [`UPDATER.md`](UPDATER.md) | stabile Installation, Updates, Grenzen |
| [`SELF_DEVELOPMENT.md`](SELF_DEVELOPMENT.md) | AIDO entwickelt AIDO, Testumgebungen A/B |
| [`WINDOWS_ANLEITUNG.md`](WINDOWS_ANLEITUNG.md) | Bedienung unter Windows |
| [`QUALITY_PHASE_2026-10-29.md`](QUALITY_PHASE_2026-10-29.md) | Qualitätsphase 1: Befunde, Änderungen, Tests, Review |
| `ollama/README.md` (Branch `prep/ollama-phase2-20261029`) | vorbereitete Ollama-Phase (Architektur, Plan, Benchmark) – **nicht implementiert** |
| [`RELEASE_PREPARATION.md`](RELEASE_PREPARATION.md), [`RELEASE_NOTES_v0.2.0_DRAFT.md`](RELEASE_NOTES_v0.2.0_DRAFT.md) | erster, noch unveröffentlichter Release |
| [`DEVELOPMENT_PLAN.md`](DEVELOPMENT_PLAN.md) | Phasenübersicht |
| [`FUTURE_DEVELOPMENT.md`](FUTURE_DEVELOPMENT.md) | Vormerkungen vor der Ollama-Vorbereitung |

## Verbindliche Spezifikation

[`AIDO_Produktauftrag_und_technische_Spezifikation_2026-10-25.md`](AIDO_Produktauftrag_und_technische_Spezifikation_2026-10-25.md)
(Umfang und Priorität; Vorrang vor `tasks/TASK-00X.md`).

## Historisch – Aufträge und Anforderungen früherer Phasen

Nicht als offene Aufgabenliste lesen; umgesetzte Stände stehen im Checkpoint.

- `AIDO_Anforderungen_Ausbauphase_2026-10-25.md`, `AIDO_Kurzauftrag_Ausbauphase_2026-10-25.md`
- `AIDO_Anforderungspaket_Ausbauphase_3_2026-10-26.md`, `AIDO_Startnachricht_Ausbauphase_3_2026-10-26.md`
- `AIDO_Ausbauphase_5_Selbstentwicklung_Modellwahl_Updater_2026-10-26.md`
- `PRODUCT_REQUIREMENTS.md`, `ACCEPTANCE_CRITERIA.md`, `WEB_DASHBOARD.md` (MVP v0.1)
- `AGENT_INSTRUCTIONS.md` (Einführung von `AGENTS.md`, 28.10.2026)
- `SANDBOX_EVALUATION_2026-10-26.md` (Entscheidung zu stärkerer Isolation offen)
- `GIT_CONSOLIDATION.md`, `GIT_CLOSEOUT.md` (Git-Konsolidierung und -Bereinigung 28./29.10.2026)
- `../tasks/TASK-00*.md`, `../Claude_Code_Startauftrag_AIDO.md` (Erstaufträge)

## Nachweise (`evidence/`)

Unveränderliche Test-, Review- und Git-Nachweise je Sitzung (`phase3-live`, `phase4-github-live`,
`phase5`, `ir1`, `consolidation-*`, `git-closeout-*`, `git-cleanup-execution-*`, `live-run-*`,
`expansion-live`, `quality-20261029`). Alte Reviewberichte werden nicht umgeschrieben;
ein Review gilt nur für die darin genannte SHA bzw. den genannten Bereich.
