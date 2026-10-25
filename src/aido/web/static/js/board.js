// Board: tasks moving through Geplant → Bereit → In Arbeit → Prüfung → Erledigt (or Blockiert).
// Only safe moves are possible by drag and drop; running tasks belong to the orchestrator.

import { api, patch, post } from "./api.js";
import { button, chip, clear, el, emptyState, short, toast } from "./dom.js";
import { state } from "./state.js";
import { openTask } from "./task.js";

let root = null;
let dragged = null;
const DROP_TARGETS = { planned: true, ready: true, cancelled: true };

export function render(view) {
  root = { board: el("div", { class: "board" }), note: el("p", { class: "muted small" }), cancelled: el("div") };
  const add = button("+ Aufgabe anlegen", () => showAddForm(view), "primary");
  clear(view, el("div", { class: "toolbar" }, el("h1", { text: "Board" }), add,
    el("span", { class: "muted small", text: "Karte anklicken für Details · Ziehen: Geplant ↔ Bereit (Sperren/Freigeben), Blockiert → Bereit (neu einplanen), auf „Abbrechen“ ziehen." })),
  root.note, root.board, root.cancelled);
  return refresh();
}

export function leave() {
  root = null;
}

export async function refresh() {
  if (!root) return;
  if (!state.projectId) {
    clear(root.board, emptyState("Bitte zuerst ein Projekt wählen."));
    return;
  }
  const data = await api(`/api/projects/${state.projectId}/board`);
  if (!root) return;
  root.note.textContent = data.parallel_note;
  const columns = data.columns.map((column) => {
    const cards = data.cards.filter((c) => c.column === column.id);
    const body = el("div", { class: "column-body" }, ...cards.map(card));
    if (!cards.length) body.append(el("p", { class: "muted small empty-col", text: "–" }));
    const col = el("section", { class: `column col-${column.id}`, "aria-label": column.label },
      el("header", {}, el("h2", {}, column.label, el("span", { class: "count", text: ` ${cards.length}` })), el("p", { class: "muted small", text: column.hint })),
      body);
    makeDropTarget(col, column.id);
    return col;
  });
  const trash = el("section", { class: "column col-cancel" }, el("header", {}, el("h2", { text: "Abbrechen" }), el("p", { class: "muted small", text: "Karte hierher ziehen" })));
  makeDropTarget(trash, "cancelled");
  clear(root.board, ...columns, trash);
  const cancelled = data.cards.filter((c) => c.column === "cancelled");
  clear(root.cancelled, cancelled.length
    ? el("details", {}, el("summary", { text: `${cancelled.length} abgebrochene Aufgabe(n)` }), el("div", { class: "cancelled-list" }, ...cancelled.map(card)))
    : null);
}

function card(task) {
  const node = el("article", {
    class: `task-card ${task.column}`,
    tabindex: 0,
    draggable: ["planned", "ready", "blocked"].includes(task.column) ? "true" : "false",
    dataset: { id: task.id, column: task.column },
    "aria-label": `${task.key} ${task.title}, ${task.stage}`,
    on: {
      click: () => openTask(task.id),
      keydown: (event) => { if (event.key === "Enter") openTask(task.id); },
      dragstart: (event) => { dragged = task; event.dataTransfer.setData("text/plain", task.id); },
      dragend: () => { dragged = null; },
    },
  },
  el("header", {}, el("span", { class: "key", text: task.key }), el("span", { class: "prio muted small", title: "Priorität (kleiner = früher)", text: `P${task.priority}` })),
  el("p", { class: "title", text: task.title }),
  el("p", { class: "stage small", text: task.stage }));
  const chips = el("div", { class: "chips" });
  if (task.rounds) chips.append(chip(`Korrektur ${task.rounds}`, "warning"));
  if (task.blocks.length && task.column !== "done") chips.append(chip(`${task.blocks.join(", ")} wartet darauf`, "neutral", "Diese Aufgaben starten erst, wenn diese hier erledigt ist"));
  if (task.question) chips.append(chip("Rückfrage", "error"));
  if (task.integrated_sha) chips.append(chip(`✓ ${short(task.integrated_sha)}`, "success", "Im Integrationsstand"));
  if (chips.children.length) node.append(chips);
  if (task.column === "blocked" && task.reason) node.append(el("p", { class: "reason small", text: task.reason }));
  if (["planned", "ready"].includes(task.column)) {
    node.append(el("div", { class: "card-actions" },
      button("▲", (event) => { event.stopPropagation(); bump(task, -10); }, "tiny", { title: "Früher (Priorität -10)", "aria-label": "Früher" }),
      button("▼", (event) => { event.stopPropagation(); bump(task, 10); }, "tiny", { title: "Später (Priorität +10)", "aria-label": "Später" })));
  }
  return node;
}

async function bump(task, delta) {
  try {
    await patch(`/api/tasks/${task.id}`, { priority: Math.max(0, task.priority + delta) });
    await refresh();
  } catch (error) {
    toast(error.message, "error");
  }
}

function makeDropTarget(node, column) {
  if (!DROP_TARGETS[column]) return;
  node.addEventListener("dragover", (event) => {
    if (dragged && allowed(dragged, column)) {
      event.preventDefault();
      node.classList.add("drop");
    }
  });
  node.addEventListener("dragleave", () => node.classList.remove("drop"));
  node.addEventListener("drop", async (event) => {
    event.preventDefault();
    node.classList.remove("drop");
    if (!dragged || !allowed(dragged, column)) return;
    try {
      await post(`/api/tasks/${dragged.id}/move`, { column });
      toast({ planned: "Gesperrt – startet nicht automatisch.", ready: "Freigegeben bzw. neu eingeplant.", cancelled: "Abgebrochen." }[column], "success");
      await refresh();
    } catch (error) {
      toast(error.message, "error");
    }
  });
}

function allowed(task, column) {
  if (column === "cancelled") return ["planned", "ready", "blocked"].includes(task.column);
  if (column === "planned") return task.column === "ready";
  if (column === "ready") return task.column === "blocked" || (task.column === "planned" && task.locked);
  return false;
}

function showAddForm(view) {
  const form = el("form", { class: "card stack add-task", autocomplete: "off" });
  const title = el("input", { type: "text", required: true, maxlength: 200, placeholder: "z. B. CSV-Export für Kontakte" });
  const description = el("textarea", { rows: 4, maxlength: 20000, placeholder: "Was soll entstehen? Welche Dateien/Funktionen sind betroffen?" });
  const acceptance = el("textarea", { rows: 3, maxlength: 20000, placeholder: "- export('x.csv') schreibt alle Kontakte\n- leere Liste ergibt nur die Kopfzeile\n- Unit-Tests vorhanden" });
  const priority = el("input", { type: "number", value: 100, min: 0, max: 10000 });
  const deps = el("input", { type: "text", maxlength: 500, placeholder: "z. B. T1, T2" });
  form.append(el("h2", { text: "Neue Aufgabe" }),
    el("label", {}, "Titel", title), el("label", {}, "Beschreibung", description),
    el("label", {}, "Akzeptanzkriterien", acceptance),
    el("div", { class: "row" }, el("label", {}, "Priorität", priority), el("label", { class: "grow" }, "Abhängig von", deps)),
    el("div", { class: "row" }, el("button", { type: "submit", class: "primary" }, "Anlegen"), button("Abbrechen", () => form.remove(), "ghost")));
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      const task = await post(`/api/projects/${state.projectId}/tasks`, {
        title: title.value.trim(), description: description.value, acceptance: acceptance.value,
        priority: Number(priority.value || 100), depends_on: deps.value.split(",").map((s) => s.trim()).filter(Boolean),
      });
      toast(`${task.key} angelegt.`, "success");
      form.remove();
      await refresh();
    } catch (error) {
      toast(error.message, "error");
    }
  });
  view.insertBefore(form, view.children[1]);
  title.focus();
}
