// Berichte: readable end-of-run reports, downloadable as Markdown.

import { api } from "./api.js";
import { chip, clear, dateTime, el, emptyState, number, short } from "./dom.js";
import { state, technical } from "./state.js";

let root = null;
let selected = "";

export function render(view) {
  root = { list: el("div", { class: "run-list" }), report: el("div", { class: "report" }) };
  clear(view, el("div", { class: "toolbar" }, el("h1", { text: "Berichte" })), el("div", { class: "reports-layout" }, root.list, root.report));
  selected = state.reportRun || "";
  state.reportRun = "";
  return refresh(true);
}

export function leave() {
  root = null;
}

export async function refresh(force = false) {
  if (!root || !state.projectId) return;
  const data = await api(`/api/projects/${state.projectId}/runs`);
  if (!root) return;
  if (!data.runs.length) {
    clear(root.list, emptyState("Noch keine Runs."));
    clear(root.report);
    return;
  }
  if (!selected) selected = data.runs[0].id;
  clear(root.list, ...data.runs.map((run) => el("button", {
    type: "button", class: `session-item ${run.id === selected ? "selected" : ""}`,
    on: { click: () => { selected = run.id; refresh(true); } },
  }, el("span", { class: "si-head" }, el("strong", { text: run.id }), chip(run.state_label, run.finished_at ? "neutral" : "progress")),
  el("span", { class: "muted small", text: `${dateTime(run.started_at)} · ${run.tasks_completed} erledigt` }))));
  if (force) await showReport(selected);
}

async function showReport(runId) {
  const report = await api(`/api/runs/${runId}/report`);
  if (!root) return;
  const section = (title, ...children) => el("section", { class: "card" }, el("h2", { text: title }), ...children);
  const tasks = report.tasks.map((task) => el("article", { class: `report-task ${task.status}` },
    el("h3", {}, `${task.key}: ${task.title} `, chip(task.status_label, task.status === "completed" ? "success" : task.status === "blocked" ? "error" : "neutral")),
    el("p", { class: "small", text: `Korrekturrunden: ${task.correction_rounds} · Abhängig von: ${task.depends_on.join(", ") || "–"}${task.usage.reported ? ` · ${number(task.usage.input_tokens + task.usage.cached_input_tokens)} Eingabe- / ${number(task.usage.output_tokens)} Ausgabe-Tokens` : ""}` }),
    task.reason_de ? el("p", { class: "warn small", text: task.reason_de }) : null,
    task.worker_summary ? el("details", {}, el("summary", { text: "Was der Worker gemacht hat" }), el("p", { class: "pre small", text: task.worker_summary })) : null,
    task.files.length ? el("p", { class: "small", text: "Geänderte Dateien: " + task.files.join(", ") }) : null,
    el("ul", { class: "small plain" },
      ...task.tests.map((t) => el("li", {}, chip(t.status === "passed" ? "Tests bestanden" : `Tests ${t.status}`, t.status === "passed" ? "success" : "error"), ` ${t.command_id} auf `, el("code", { text: short(t.sha) }))),
      ...task.reviews.map((r) => el("li", {}, chip(r.verdict === "approved" ? "freigegeben" : "Änderungen nötig", r.verdict === "approved" ? "success" : "warning"),
        ` ${r.reviewer} (${r.requested_model}) auf `, el("code", { text: short(r.sha) }), ` – ${r.summary.slice(0, 300)}`,
        r.findings.length ? el("ul", {}, ...r.findings.map((f) => el("li", { text: `[${f.severity}] ${f.file}${f.line ? ":" + f.line : ""} ${f.title}` }))) : null)))));
  const git = report.git || {};
  clear(root.report,
    el("div", { class: "toolbar" }, el("h2", { text: `Run ${report.run_id}` }),
      el("a", { class: "button", href: `/api/runs/${report.run_id}/report?format=md`, download: "" }, "Als Markdown herunterladen")),
    section("Was ist passiert?", el("ul", {}, ...report.summary.map((line) => el("li", { text: line })))),
    section("Was Sie jetzt tun können", el("ul", {}, ...report.next_steps.map((line) => el("li", { text: line })))),
    section("Aufgaben", ...tasks),
    section("Git-Stand", el("ul", {},
      el("li", { text: `Basis ${report.base_branch}: zu Beginn ${short(report.base_sha)}${git.base_head ? ", jetzt " + short(git.base_head) : ""}` }),
      el("li", { text: `Integration ${report.integration_branch} @ ${short(report.integration_sha)}` }),
      git.label ? el("li", { text: git.label }) : null,
      ...report.finalizations.map((f) => el("li", { text: `Übernahme in ${f.target_branch}: ${f.status} – ${f.detail}` })))),
    report.problems.length ? section("Probleme und wie sie gelöst wurden", el("ul", {}, ...report.problems.map((p) => el("li", { text: `${dateTime(p.at)}: ${p.text}` })))) : null,
    section("Verbrauch", el("p", { text: report.usage.reported
      ? `${number(report.usage.input_tokens + report.usage.cached_input_tokens)} Eingabe-Tokens (davon ${number(report.usage.cached_input_tokens)} aus dem Cache), ${number(report.usage.output_tokens)} Ausgabe-Tokens; ${report.counts.worker_calls} Worker- und ${report.counts.review_calls} Review-Aufrufe, ${report.counts.test_runs} Testläufe.`
      : "Nicht verfügbar – die CLIs haben keine Tokenzahlen gemeldet." }), el("p", { class: "muted small", text: report.cost_note })),
    technical() ? section("Technischer Anhang", el("ol", { class: "mono small" }, ...report.events.map((e) => el("li", { text: `${e.at} ${e.type} ${e.message}` })))) : null);
}
