// Git: where the code is, what is integrated, what is in the base branch, safe clean-up.

import { api, post } from "./api.js";
import { button, chip, clear, confirmDialog, el, emptyState, help, short, toast } from "./dom.js";
import { state } from "./state.js";

let root = null;
const STATUS_TONE = { ready: "warning", merged: "success", open: "progress", empty: "neutral", diverged: "error", missing: "neutral" };

export function render(view) {
  root = { body: el("div") };
  clear(view, el("div", { class: "toolbar" }, el("h1", { text: "Git" })), root.body);
  return refresh();
}

export function leave() {
  root = null;
}

export async function refresh() {
  if (!root || !state.projectId) return;
  const data = await api(`/api/projects/${state.projectId}/git`);
  if (!root) return;
  const runs = data.runs.map((run) => el("tr", {},
    el("td", { text: run.run_id }),
    el("td", {}, el("code", { text: run.integration_branch }), el("div", { class: "muted small", text: run.integration_head ? short(run.integration_head) : "–" })),
    el("td", { text: run.integrated_tasks.join(", ") || "–" }),
    el("td", {}, chip(run.label, STATUS_TONE[run.status] || "neutral")),
    el("td", {}, run.status === "ready" ? button(`In ${run.base_branch} übernehmen`, () => finalize(run), "primary small") : null,
      run.finalizations.map((f) => el("div", { class: "muted small", text: `${f.target_branch}: ${{ done: "übernommen", skipped: "nicht übernommen", failed: "fehlgeschlagen" }[f.status] || f.status}` })))));
  const cleanable = data.branches.filter((b) => b.cleanable);
  const checks = new Map();
  const branchRows = data.branches.map((branch) => {
    const box = el("input", { type: "checkbox", disabled: !branch.cleanable || undefined, checked: branch.cleanable || undefined, "aria-label": `${branch.branch} auswählen` });
    if (branch.cleanable) checks.set(branch.branch, box);
    return el("tr", {}, el("td", {}, box), el("td", {}, el("code", { text: branch.branch })), el("td", { text: branch.kind === "task" ? "Aufgabe" : "Integration" }),
      el("td", {}, chip(branch.cleanable ? "aufräumbar" : "behalten", branch.cleanable ? "success" : "neutral")), el("td", { class: "small", text: branch.reason }));
  });
  clear(root.body,
    el("section", { class: "card" }, el("h2", { text: "Stand" }),
      el("p", {}, `Basis-Branch: `, el("code", { text: data.base_branch || "?" }), ` @ ${short(data.base_head)} · ausgecheckt im Projektordner: `,
        el("code", { text: data.checked_out || "(keiner)" }), data.worktree_dirty ? chip("ungespeicherte Änderungen", "warning") : null),
      help("AIDO entwickelt jede Aufgabe auf einem eigenen Branch (aido/task/…). Nach bestandenen Tests und unabhängigem Review wird der geprüfte Commit in den Integrationsbranch des Runs übernommen (aido/integration/…), auf dem die nächsten Aufgaben aufbauen. Der Basis-Branch (z. B. main) bleibt unverändert, bis Sie die Übernahme bestätigen oder sie in den Einstellungen ausdrücklich automatisch erlauben. Übernommen wird nur als Fast-Forward: der neue Stand ist exakt der getestete und geprüfte Commit.")),
    el("section", { class: "card" }, el("h2", { text: "Runs und Integrationsstände" }),
      data.runs.length ? el("table", { class: "table" }, el("thead", {}, el("tr", {}, ...["Run", "Integrationsbranch", "Aufgaben", "Status", "Abschluss"].map((h) => el("th", { text: h })))), el("tbody", {}, ...runs)) : emptyState("Noch keine Runs.")),
    el("section", { class: "card" }, el("h2", { text: "Branches aufräumen" }),
      el("p", { class: "muted small", text: "Gelöscht werden nur AIDO-eigene Branches, deren Commits vollständig im Basis- oder einem Integrationsbranch enthalten sind. Nicht integrierte Versuche, laufende Aufgaben und alles außerhalb von aido/* bleiben unberührt. Prüfnachweise bleiben in AIDO gespeichert." }),
      data.branches.length ? el("table", { class: "table" }, el("thead", {}, el("tr", {}, ...["", "Branch", "Art", "Empfehlung", "Grund"].map((h) => el("th", { text: h })))), el("tbody", {}, ...branchRows)) : emptyState("Keine AIDO-Branches vorhanden."),
      cleanable.length ? button(`Ausgewählte löschen`, () => cleanup(checks), "danger") : null));
}

async function finalize(run) {
  const ok = await confirmDialog({
    title: `In ${run.base_branch} übernehmen?`,
    body: [`${run.base_branch} wird per Fast-Forward auf ${short(run.integration_head)} gesetzt (${run.integrated_tasks.join(", ")}). Das ist genau der getestete und unabhängig geprüfte Stand.`,
      `Ist ${run.base_branch} im Projektordner ausgecheckt, werden dort die Dateien aktualisiert. Bei ungespeicherten Änderungen bricht AIDO ab, ohne etwas zu verändern. Gepusht wird nichts.`],
    confirm: `In ${run.base_branch} übernehmen`,
  });
  if (!ok) return;
  try {
    const result = await post(`/api/runs/${run.run_id}/finalize`, { confirm: true });
    toast(`${result.target_branch} zeigt jetzt auf ${short(result.to_sha)} (${result.method}).`, "success");
    await refresh();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function cleanup(checks) {
  const branches = [...checks].filter(([, box]) => box.checked).map(([name]) => name);
  if (!branches.length) return;
  const ok = await confirmDialog({ title: `${branches.length} Branch(es) löschen?`, body: ["Nur lokale AIDO-Branches, deren Inhalt anderswo enthalten ist. Nichts wird gepusht oder auf GitHub gelöscht."], confirm: "Löschen", danger: true });
  if (!ok) return;
  try {
    const result = await post(`/api/projects/${state.projectId}/git/cleanup`, { branches, confirm: true });
    const deleted = result.results.filter((r) => r.deleted).length;
    toast(`${deleted} Branch(es) gelöscht.`, "success");
    await refresh();
  } catch (error) {
    toast(error.message, "error");
  }
}
