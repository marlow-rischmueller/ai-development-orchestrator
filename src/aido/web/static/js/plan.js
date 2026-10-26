// Planen & Importieren: free-text requirements → editable plan → tasks; or a task file import.

import { api, patch, post } from "./api.js";
import { button, chip, clear, el, emptyState, help, toast } from "./dom.js";
import { decisionView, roleControls } from "./modelchoice.js";
import { emitRefresh, state } from "./state.js";

let root = null;
let plan = null; // the plan being edited
let editedTasks = null;

export function render(view) {
  root = { planning: el("section", { class: "card" }), planner: el("div"), editor: el("div"), import: el("section", { class: "card" }) };
  clear(view, el("div", { class: "toolbar" }, el("h1", { text: "Planen & Importieren" })),
    root.planning, root.editor, root.import);
  renderPlanning();
  loadPlanner();
  renderImport();
  return refresh();
}

export function leave() {
  root = null;
}

export async function refresh() {
  if (!root || !state.projectId) return;
  const data = await api(`/api/projects/${state.projectId}/plans`);
  if (!root) return;
  const running = data.plans.find((p) => p.status === "running" || p.status === "waiting_limit");
  const ready = data.plans.find((p) => p.status === "ready");
  const shown = running || ready || null;
  if (shown && (!plan || plan.id !== shown.id || plan.status !== shown.status)) {
    plan = shown;
    editedTasks = shown.result ? structuredClone(shown.result.tasks) : null;
    renderEditor();
  } else if (!shown && plan && (plan.status === "running" || plan.status === "waiting_limit")) {
    plan = await api(`/api/plans/${plan.id}`);
    renderEditor();
  }
}

// --- planning -------------------------------------------------------------------------

function renderPlanning() {
  const request = el("textarea", { rows: 8, maxlength: 20000, placeholder: "Beschreiben Sie in normalen Worten, was entstehen soll: Ziel, Funktionen, Rahmenbedingungen, was nicht gewünscht ist …" });
  const context = el("textarea", { rows: 3, maxlength: 20000, placeholder: "Optional: weiterer Kontext (z. B. Auszüge aus Anforderungen, Schnittstellen, Namenskonventionen)" });
  const file = el("input", { type: "file", accept: ".md,.txt" });
  file.addEventListener("change", async () => {
    const chosen = file.files[0];
    if (chosen) request.value = await chosen.text();
  });
  const start = button("Plan erstellen", async () => {
    try {
      plan = await post(`/api/projects/${state.projectId}/plans`, { request: request.value, context: context.value });
      editedTasks = null;
      toast(plan.status === "waiting_limit"
        ? "Kontingent fast verbraucht – der Plan ist gespeichert und startet nach dem Reset selbstständig."
        : "Der Planer arbeitet – das dauert meist ein bis drei Minuten. Sie können die Ausgabe unter „Agenten“ live verfolgen.", "success");
      renderEditor();
    } catch (error) {
      toast(error.message, "error");
    }
  }, "primary");
  clear(root.planning,
    el("h2", { text: "Vorhaben beschreiben – AIDO plant die Aufgaben" }),
    el("p", { class: "muted small", text: "Der Planer liest das Projekt nur und schlägt überschaubare Aufgaben mit prüfbaren Akzeptanzkriterien, Prioritäten und Abhängigkeiten vor – so geschnitten, dass ein Worker sie mit wenigen gezielt gelesenen Dateien in einer Sitzung schafft, ohne unnötig viele Kleinstaufgaben. Nichts wird angelegt, bevor Sie den Plan bestätigen. Ein Planungslauf verbraucht einmalig Kontingent." }),
    root.planner,
    el("label", {}, "Vorhaben", request),
    el("label", {}, "Kontext", context),
    el("div", { class: "row" }, el("label", {}, "oder Datei laden", file),
      el("a", { href: "/api/templates/vorhaben-vorlage.md", download: "" }, "Vorlage für ein Vorhaben herunterladen")),
    el("div", { class: "row" }, start),
    help("Wie viel geplant wird: einmal pro Vorhaben, nicht pro Aufgabe. Je konkreter die Beschreibung, desto weniger Rückfragen und Korrekturrunden entstehen später – das spart insgesamt mehr Kontingent, als die Planung kostet."));
}

// Planner provider (the user's choice) and model/effort (fixed or automatic within it).
let plannerModel = null; // {version, settings}
let plannerCatalog = null;
let plannerDirty = false;

async function loadPlanner() {
  if (!state.projectId) return;
  try {
    [plannerModel, plannerCatalog] = await Promise.all([
      api(`/api/projects/${state.projectId}/settings`),
      state.catalog ? state.catalog : api("/api/catalog"),
    ]);
    state.catalog = plannerCatalog;
    plannerDirty = false;
    drawPlanner();
  } catch (error) {
    clear(root?.planner, el("p", { class: "error small", text: error.message }));
  }
}

function drawPlanner() {
  if (!root || !plannerModel) return;
  const settings = plannerModel.settings;
  const set = (key, value) => { settings[key] = value; plannerDirty = true; };
  const controls = roleControls("planner", "Planer", settings, set, plannerCatalog, drawPlanner);
  const save = button("Planer-Einstellung speichern", async () => {
    const keys = ["planner_harness", "planner_model", "planner_effort", "planner_auto_models", "planner_auto_max_effort"];
    try {
      const result = await patch(`/api/projects/${state.projectId}/settings`, {
        version: plannerModel.version,
        settings: Object.fromEntries(keys.map((k) => [k, settings[k]])),
      });
      plannerModel = { version: result.version, settings: result.settings };
      plannerDirty = false;
      toast("Planer-Einstellung gespeichert.", "success");
      for (const warning of result.warnings || []) toast(warning, "error");
      drawPlanner();
    } catch (error) {
      toast(error.message, "error");
      if (error.status === 409) loadPlanner();
    }
  }, plannerDirty ? "primary small" : "small ghost");
  clear(root.planner, el("fieldset", { class: "checks" }, el("legend", { text: "Wer plant?" }),
    el("div", { class: "row wrap" },
      el("label", {}, "Anbieter (Ihre Entscheidung)", controls.harnessSelect),
      el("label", {}, "Modell", controls.modelSelect),
      el("label", {}, "Effort", controls.effortSelect)),
    el("p", { class: "small" }, controls.status), controls.bounds,
    el("p", { class: "muted small", text: "Bei „Automatisch“ wählt AIDO Modell und Effort innerhalb dieses Anbieters nach Umfang des Vorhabens und Kontingent; der Anbieter wird nie gewechselt. Gilt auch unter Einstellungen → Rollen." }),
    save));
}

function renderEditor() {
  if (!root) return;
  if (!plan) {
    clear(root.editor);
    return;
  }
  if (plan.status === "waiting_limit") {
    clear(root.editor, el("section", { class: "card" }, el("h2", { text: `Plan ${plan.id} wartet auf das Kontingent` }),
      el("p", { text: plan.error || "Der Plan ist gespeichert und startet nach dem Reset selbstständig." }),
      el("p", { class: "muted small", text: "Sie müssen nichts tun; AIDO muss dafür laufen. Nach einem Neustart wird weiter gewartet." }),
      button("Abbrechen", async () => { plan = await post(`/api/plans/${plan.id}/cancel`); renderEditor(); }, "ghost")));
    return;
  }
  if (plan.status === "running") {
    clear(root.editor, el("section", { class: "card" }, el("h2", { text: `Plan ${plan.id} wird erstellt …` }),
      el("p", { class: "muted", text: "Der Planer liest das Projekt. Die Live-Ausgabe finden Sie unter „Agenten“." }),
      button("Abbrechen", async () => { await post(`/api/plans/${plan.id}/cancel`); }, "ghost")));
    return;
  }
  if (plan.status !== "ready") {
    clear(root.editor, el("section", { class: "card" }, el("h2", { text: `Plan ${plan.id}: ${plan.status}` }), plan.error ? el("p", { class: "error", text: plan.error }) : null));
    return;
  }
  const result = plan.result || {};
  const tasks = editedTasks || [];
  const table = el("div", { class: "plan-tasks" });
  tasks.forEach((task, index) => table.append(planRow(task, index, tasks)));
  const preview = el("div", { class: "preview" });
  const list = (title, items, tone) => (items && items.length
    ? el("div", { class: `plan-notes ${tone}` }, el("h3", { text: title }), el("ul", {}, ...items.map((i) => el("li", { text: i }))))
    : null);
  clear(root.editor, el("section", { class: "card" },
    el("h2", { text: `Planentwurf ${plan.id}` }),
    el("p", { text: result.summary || "" }),
    plan.routing ? el("details", { class: "small" }, el("summary", {}, `Erstellt von ${plan.requested_model || plan.harness} (${plan.effort || "Standard"})`), decisionView(plan.routing)) : null,
    list("Offene Fragen (bitte klären oder in den Aufgaben entscheiden)", result.questions, "warn"),
    list("Risiken", result.risks, "neutral"),
    list("Annahmen des Planers", result.assumptions, "neutral"),
    table,
    el("div", { class: "row" },
      button("+ Aufgabe hinzufügen", () => { tasks.push({ ref: `P${tasks.length + 1}`, title: "", description: "", acceptance: "", priority: (tasks.length + 1) * 10, depends_on: [], relevant_files: [], size: "S" }); renderEditor(); }, "ghost"),
      button("Vorschau prüfen", () => showPreview(preview, tasks), "ghost"),
      button("Plan übernehmen", () => apply(tasks), "primary"),
      button("Verwerfen", async () => { await post(`/api/plans/${plan.id}/discard`); plan = null; renderEditor(); }, "ghost")),
    preview));
}

function planRow(task, index, tasks) {
  const bind = (input, key, transform = (v) => v) => {
    input.addEventListener("change", () => { task[key] = transform(input.value); });
    return input;
  };
  const title = bind(el("input", { type: "text", value: task.title, maxlength: 200 }), "title");
  const description = bind(el("textarea", { rows: 3 }), "description");
  description.value = task.description;
  const acceptance = bind(el("textarea", { rows: 3 }), "acceptance");
  acceptance.value = task.acceptance;
  const priority = bind(el("input", { type: "number", value: task.priority, min: 0, max: 10000 }), "priority", Number);
  const deps = bind(el("input", { type: "text", value: (task.depends_on || []).join(", ") }), "depends_on", (v) => v.split(",").map((s) => s.trim()).filter(Boolean));
  const move = (delta) => {
    const target = index + delta;
    if (target < 0 || target >= tasks.length) return;
    [tasks[index], tasks[target]] = [tasks[target], tasks[index]];
    renderEditor();
  };
  return el("article", { class: "plan-row" },
    el("header", {}, el("strong", { text: task.ref }), chip(`Größe ${task.size || "?"}`, "neutral"),
      button("▲", () => move(-1), "tiny", { "aria-label": "nach oben" }), button("▼", () => move(1), "tiny", { "aria-label": "nach unten" }),
      button("Entfernen", () => { tasks.splice(index, 1); renderEditor(); }, "tiny ghost")),
    el("label", {}, "Titel", title), el("label", {}, "Beschreibung", description), el("label", {}, "Akzeptanzkriterien", acceptance),
    el("div", { class: "row" }, el("label", {}, "Priorität", priority), el("label", { class: "grow" }, "Abhängig von (Refs oder T-Schlüssel)", deps)),
    task.relevant_files?.length ? el("p", { class: "muted small", text: "Relevante Dateien: " + task.relevant_files.join(", ") }) : null);
}

async function showPreview(container, tasks) {
  try {
    const result = await post(`/api/plans/${plan.id}/preview`, { tasks });
    renderPreview(container, result);
  } catch (error) {
    toast(error.message, "error");
  }
}

async function apply(tasks) {
  try {
    const result = await post(`/api/plans/${plan.id}/apply`, { tasks });
    toast(`Angelegt: ${result.created.join(", ")}. Starten Sie den Run in der Übersicht.`, "success");
    plan = null;
    renderEditor();
    emitRefresh();
  } catch (error) {
    toast(error.message, "error");
  }
}

// --- import -----------------------------------------------------------------------------

function renderImport() {
  const format = el("select", {}, el("option", { value: "markdown" }, "Markdown"), el("option", { value: "json" }, "JSON"));
  const content = el("textarea", { rows: 10, maxlength: 200000, placeholder: "## Titel der Aufgabe\nRef: kurzname\nPriorität: 10\nAbhängig von: andere-ref\nBeschreibung …\nAkzeptanz:\n- prüfbares Kriterium" });
  const file = el("input", { type: "file", accept: ".md,.json,.txt" });
  file.addEventListener("change", async () => {
    const chosen = file.files[0];
    if (!chosen) return;
    content.value = await chosen.text();
    format.value = chosen.name.endsWith(".json") ? "json" : "markdown";
  });
  const preview = el("div", { class: "preview" });
  const importButton = button("Importieren", async () => {
    try {
      const result = await post(`/api/projects/${state.projectId}/tasks/import`, { format: format.value, content: content.value });
      toast(`Angelegt: ${result.created.join(", ")}${result.skipped.length ? ` · übersprungen (schon vorhanden): ${result.skipped.length}` : ""}`, "success");
      clear(preview);
      emitRefresh();
    } catch (error) {
      toast(error.message, "error");
      if (error.body?.preview) renderPreview(preview, error.body.preview);
    }
  }, "primary", { disabled: true });
  const check = button("Vorschau", async () => {
    try {
      const result = await post(`/api/projects/${state.projectId}/tasks/import/preview`, { format: format.value, content: content.value });
      renderPreview(preview, result);
      importButton.disabled = !result.can_import;
    } catch (error) {
      toast(error.message, "error");
    }
  }, "ghost");
  content.addEventListener("input", () => { importButton.disabled = true; });
  clear(root.import,
    el("h2", { text: "Aufgaben importieren" }),
    el("p", { class: "muted small", text: "Ohne Planer: Aufgabenliste als Markdown oder JSON. Erst „Vorschau“ zeigt, was angelegt wird, wie die Abhängigkeiten aussehen und wo Fehler stecken – angelegt wird nur, wenn alles stimmt (alles oder nichts). Bereits vorhandene Titel werden übersprungen." }),
    el("p", { class: "small" }, "Vorlagen: ",
      el("a", { href: "/api/templates/aufgaben-vorlage.md", download: "" }, "Markdown"), " · ",
      el("a", { href: "/api/templates/aufgaben-vorlage.json", download: "" }, "JSON")),
    el("div", { class: "row" }, el("label", {}, "Format", format), el("label", {}, "Datei", file)),
    el("label", {}, "Inhalt", content),
    el("div", { class: "row" }, check, importButton),
    help("Abhängigkeiten nennen die „Ref“ einer Aufgabe derselben Datei oder den Schlüssel einer vorhandenen Aufgabe (z. B. T3). In einem leeren Projekt heißen die neuen Aufgaben T1, T2, … – auch diese Schlüssel dürfen Sie verwenden. Kleinere Priorität läuft zuerst."),
    preview);
}

function renderPreview(container, result) {
  const issues = result.issues.map((issue) => el("li", { class: issue.level === "error" ? "error" : "warn" }, issue.level === "error" ? "Fehler: " : "Hinweis: ", issue.message));
  const rows = result.tasks.map((task) => el("tr", {},
    el("td", { text: task.key || "–" }), el("td", { text: task.ref }), el("td", { text: task.title }),
    el("td", { text: task.priority }),
    el("td", { text: task.depends_on.map((d) => d.key).join(", ") || "–" }),
    el("td", {}, chip(task.state, task.state === "bereit" ? "success" : task.duplicate_of ? "neutral" : "warning"))));
  clear(container,
    el("p", { class: result.can_import ? "ok" : "error", text: result.can_import ? `${result.create_count} Aufgabe(n) werden angelegt${result.skip_count ? `, ${result.skip_count} übersprungen` : ""}.` : "So kann nicht importiert werden – bitte die Fehler unten beheben." }),
    issues.length ? el("ul", { class: "issues" }, ...issues) : null,
    rows.length ? el("table", { class: "table" }, el("thead", {}, el("tr", {}, ...["Neu", "Ref", "Titel", "Prio", "Abhängig von", "Danach"].map((h) => el("th", { text: h })))), el("tbody", {}, ...rows)) : emptyState("Keine Aufgaben erkannt."));
}
