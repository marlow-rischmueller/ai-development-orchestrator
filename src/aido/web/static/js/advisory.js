// Advisory local reviews of a task: every reviewer, the merged findings, conflicts, and the
// user's decision when serious findings meet a commit the binding gate would pass.

import { post } from "./api.js";
import { button, chip, el, short, toast } from "./dom.js";

const STATUS = {
  approved: ["alle beratenden Prüfer ohne Einwand", "success"],
  objections: ["alle beratenden Prüfer haben Einwände", "warning"],
  conflict: ["Widerspruch zwischen den Prüfern", "warning"],
  incomplete: ["unvollständig – nicht alle Prüfungen vollständig", "neutral"],
  pending: ["läuft", "progress"],
  not_configured: ["nicht eingerichtet", "neutral"],
};
const SLOT = { done: "fertig", failed: "fehlgeschlagen", pending: "ausstehend", running: "läuft" };
const CHOICE = { "claude-code": "Claude Code", "codex-cli": "Codex CLI", continue: "ohne Zusatzprüfung fortgesetzt" };
const MODE = {
  off: "nur anzeigen",
  ask: "bei Einwänden nachfragen",
  "claude-code": "bei Einwänden automatisch Claude Code fragen (Ihre Freigabe)",
  "codex-cli": "bei Einwänden automatisch Codex CLI fragen (Ihre Freigabe)",
};

export function advisoryBox(task, advisory, onDecided) {
  if (!advisory) return null;
  const box = el("div", { class: "block advisory" },
    el("h3", { text: "Beratende lokale Prüfungen" }),
    el("p", { class: "small muted", text: "Zusätzliche Meinungen lokaler Modelle, jede in eigenem, frischem Kontext. Sie geben nichts frei: verbindlich bleibt die reguläre Prüfung (Tests + Review). " +
      `Modelle: ${advisory.models.join(", ") || "–"} · Profil ${advisory.profile} · ${MODE[advisory.escalation_mode] || advisory.escalation_mode}` }));
  const current = advisory.current;
  if (!current) {
    box.append(el("p", { class: "muted small", text: "Noch kein Commit zu prüfen." }));
    return box;
  }
  const [label, tone] = STATUS[current.status] || [current.status, "neutral"];
  const cov = current.coverage;
  box.append(el("p", {}, chip(label, tone),
    el("span", { class: "small", text: ` Commit ` }), el("code", { text: short(current.sha) }),
    el("span", { class: "small", text: ` · ${cov.reviewed} von ${cov.slots} Prüfungen liegen vor, ${cov.complete} mit vollständigem Kontext` +
      (cov.failed ? `, ${cov.failed} fehlgeschlagen` : "") + ` · ${current.independent_models} unabhängige(s) Modell(e)` })));
  for (const note of current.notes) box.append(el("p", { class: "small warn", text: note }));
  if (advisory.offer_pending) box.append(decision(task, current, onDecided));
  if (current.findings.length) {
    box.append(el("h4", { text: "Zusammengeführte Befunde" }),
      el("ul", { class: "small" }, ...current.findings.map((f) => el("li", {},
        chip(f.severity, f.blocking ? "warning" : "neutral"), f.security ? chip("sicherheitsrelevant", "error") : null,
        el("span", { text: ` ${f.file || ""}${f.line ? ":" + f.line : ""} ${f.title} – ` }),
        el("span", { class: "muted", text: agreement(f) }),
        el("details", {}, el("summary", { text: "Begründung und Varianten" }),
          el("p", { text: f.explanation }),
          el("ul", {}, ...f.variants.map((v) => el("li", { text: `Prüfer ${v.slot}: [${v.severity}] ${v.title}${v.line ? " (Zeile " + v.line + ")" : ""}` }))))))));
  }
  box.append(el("h4", { text: "Einzelne Prüfer" }), el("ul", { class: "small plain" }, ...current.slots.map((s) => el("li", {},
    chip(s.verdict === "approved" ? "freigegeben" : s.verdict ? "Änderungen nötig" : SLOT[s.status] || s.status,
      s.verdict === "approved" ? "success" : s.verdict ? "warning" : s.status === "failed" ? "error" : "neutral"),
    el("span", { text: ` Prüfer ${s.slot}: ${s.model}` + (s.model_version !== s.model ? ` (${s.model_version})` : "") +
      (s.verdict && !s.complete ? " · Kontext unvollständig" : "") + (s.error ? ` · ${s.error}` : "") }),
    s.summary ? el("details", {}, el("summary", { text: "Zusammenfassung" }), el("p", { text: s.summary })) : null))));
  for (const e of advisory.escalations) {
    box.append(el("p", { class: "small" }, chip(e.verdict === "approved" ? "Zusatzprüfung: kein Einwand" : "Zusatzprüfung: Änderungen nötig", e.verdict === "approved" ? "success" : "warning"),
      el("span", { text: ` ${CHOICE[e.harness] || e.harness} · Commit ` }), el("code", { text: short(e.sha) }),
      e.current ? null : el("span", { class: "muted", text: " (älterer Stand)" }),
      el("span", { class: "muted", text: ` – ${e.summary}` })));
  }
  for (const d of advisory.decisions) {
    box.append(el("p", { class: "small muted", text: `Ihre Entscheidung ${d.number}: ${CHOICE[d.choice] || d.choice}` }));
  }
  if (advisory.outdated.length) {
    box.append(el("p", { class: "small muted", text: "Ältere Stände (nicht mehr gültig, nur zur Nachverfolgung): " +
      advisory.outdated.map((o) => `${short(o.sha)} (${o.reviews} Prüfungen)`).join(", ") }));
  }
  return box;
}

function agreement(f) {
  const same = f.reported_by > f.independent_reporters ? " – teils dasselbe Modell, keine unabhängige Bestätigung" : "";
  if (f.reported_by === 1) return `nur von Prüfer ${f.slots[0]} gemeldet (von ${f.of}); bleibt offen, keine Mehrheitsentscheidung`;
  return `von ${f.reported_by} von ${f.of} Prüfern gemeldet (Prüfer ${f.slots.join(", ")})${same}`;
}

function decision(task, current, onDecided) {
  const send = async (choice) => {
    try {
      await post(`/api/tasks/${task.id}/advisory-decision`, { sha: current.sha, choice });
      toast(choice === "continue" ? "Lauf wird ohne Zusatzprüfung fortgesetzt." : `Zusatzprüfung durch ${CHOICE[choice]} angefordert.`, "success");
      onDecided();
    } catch (error) {
      toast(error.message, "error");
    }
  };
  return el("div", { class: "warn-box" },
    el("p", { text: `Die verbindliche Prüfung würde diesen Commit freigeben, aber beratende Prüfer melden ${current.open_blocking} schwerwiegende(n) Einwand/Einwände` +
      (current.security_findings ? `, davon ${current.security_findings} sicherheitsrelevant` : "") + ". Der Lauf wartet auf Ihre Entscheidung." }),
    el("p", { class: "small muted", text: "Eine Zusatzprüfung ist ein weiterer Aufruf bei Claude oder Codex (Ihr Abo-Kontingent). Bestätigt sie einen Fehler, geht die Aufgabe in eine Korrekturrunde." }),
    el("div", { class: "actions" },
      button("Von Claude prüfen lassen", () => send("claude-code")),
      button("Von Codex prüfen lassen", () => send("codex-cli")),
      button("Ohne Zusatzprüfung fortsetzen", () => send("continue"), "ghost")));
}
