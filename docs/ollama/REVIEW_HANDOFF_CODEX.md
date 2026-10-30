# Blinde Bewertung der Ollama-Benchmarkantworten – Codex-Sitzungen

Für **neue** Codex-CLI-Aufrufe ohne Kenntnis der Entwicklungs- oder Benchmark-Chats. Seit
30.10.2026 wird über eine **Bewertungsrunde** bewertet: die Startdatei liegt im (nicht
versionierten) Ergebnisordner unter `evaluation-rounds/<runde>/codex/REVIEW_START_CODEX.md`
(aktuelle Runde: `blind-20261030`) und enthält den fertigen PowerShell-Aufruf je Block.

Ablauf je Block (Codex läuft schreibgeschützt; der Nutzer startet ihn):

1. Block aus `BLOCKS.md` wählen (zuerst `KALIBRIERUNG`, dann Blöcke mit offenen Codes laut
   `codex/FORTSCHRITT.md`).
2. `codex exec --sandbox read-only --skip-git-repo-check -C <Rundenordner> -o <Ausgabe>` mit
   der Startdatei und `BLOCK: <Block>` in der ersten Zeile (vollständiger Befehl in der
   Startdatei). Die Ausgabe liegt außerhalb des Rundenordners
   (`private/evaluation-rounds/<runde>/codex-ausgaben/`), weil sie Bewertungen enthält.
3. `python -m aidobench evalround ingest --id <runde> --evaluator codex --file <Ausgabe>`
   übernimmt gültige Bewertungen nach `codex/bewertungen/` (nie überschreibend), meldet
   ungültige und zeigt die offenen Codes. Ein abgebrochener Block wird einfach erneut
   aufgerufen.

Regeln für Codex (verbindlich ist die Startdatei): nur `packages/`, `kalibrierung/`,
`RUBRIK.md`, `BEWERTERAUFTRAG.md`, `BLOCKS.md`, `blocks.json` und `codex/` lesen; `claude/` und
alles außerhalb des Rundenordners nicht öffnen; nichts ausführen; keine bezahlten APIs.

Nach beiden Bewertungen: `evalround collect --id <runde>` legt die Bewertungen in den
Kampagnenordnern ab; danach `campaign export` (nur GPU-Kampagnen) →
`aido ollama import-assessments`. Die Kampagnen-Startdateien `campaigns/<kampagne>/REVIEW_START_*.md`
sind überholt und nicht zu verwenden.
