// AIDO dashboard entry point. All server data is rendered with textContent, never parsed as
// HTML, because project names, paths, task text, agent output and findings are untrusted.

import * as agents from "./js/agents.js";
import { api } from "./js/api.js";
import * as board from "./js/board.js";
import { chip, clear, dateTime, el, toast } from "./js/dom.js";
import * as git from "./js/git.js";
import * as overview from "./js/overview.js";
import * as plan from "./js/plan.js";
import * as reports from "./js/reports.js";
import * as settings from "./js/settings.js";
import { onRefresh, remember, state } from "./js/state.js";
import * as system from "./js/system.js";
import { closeTask, openTask } from "./js/task.js";

const VIEWS = {
  uebersicht: overview, board, agenten: agents, planen: plan, berichte: reports, git,
  einstellungen: settings, system,
};
const POLL_MS = 3000;
let currentView = null;
let failures = 0;

async function loadProjects() {
  const select = document.getElementById("project-select");
  const data = await api("/api/projects");
  state.projects = data.projects;
  clear(select, el("option", { value: "" }, data.projects.length ? "(Projekt wählen)" : "(kein Projekt registriert)"),
    ...data.projects.map((p) => el("option", { value: p.id }, p.name)));
  if (!data.projects.some((p) => p.id === state.projectId)) state.projectId = data.projects[0]?.id || "";
  select.value = state.projectId;
  remember();
}

async function show(tab) {
  if (!VIEWS[tab]) tab = "uebersicht";
  if (currentView === VIEWS.einstellungen && settings.hasUnsavedChanges() && tab !== "einstellungen") {
    toast("Hinweis: ungespeicherte Einstellungen wurden verworfen.", "info");
  }
  currentView?.leave?.();
  state.tab = tab;
  for (const link of document.querySelectorAll(".tabs a")) {
    const active = link.dataset.tab === tab;
    link.classList.toggle("active", active);
    if (active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  currentView = VIEWS[tab];
  const view = document.getElementById("view");
  clear(view, el("p", { class: "muted", text: "Lade …" }));
  try {
    await currentView.render(view);
  } catch (error) {
    clear(view, el("section", { class: "card" }, el("h2", { text: "Diese Ansicht konnte nicht geladen werden" }), el("p", { class: "error", text: error.message })));
  }
}

async function statusChips() {
  const area = document.getElementById("status-chips");
  try {
    const [scheduler, sandbox, quota] = await Promise.all([api("/api/scheduler"), api("/api/sandbox"), api(state.projectId ? `/api/quota?project_id=${encodeURIComponent(state.projectId)}` : "/api/quota")]);
    const chips = [];
    chips.push(scheduler.holds_lease || scheduler.lease_owner
      ? chip("Scheduler aktiv", "success", "Offene Runs laufen automatisch weiter")
      : chip("Scheduler aus", "warning", "Runs laufen nur mit 'aido serve' oder 'aido scheduler'"));
    const latest = sandbox.latest;
    chips.push(!sandbox.available ? chip("keine Sandbox", "error")
      : latest?.ok ? chip("Sandbox nachgewiesen", "success", latest.summary)
        : latest ? chip("Sandbox nicht nachgewiesen", "error", latest.summary) : chip("Sandbox ungeprüft", "neutral"));
    for (const [key, label] of [["claude-code", "Claude"], ["codex-cli", "Codex"]]) {
      const q = quota[key];
      const windows = Object.values(q.snapshot?.windows || {}).filter((w) => typeof w.utilization === "number");
      if (!windows.length) continue;
      const pct = Math.round(Math.max(...windows.map((w) => w.utilization)) * 100);
      const tone = q.pause ? "error" : pct >= q.threshold - 15 ? "warning" : "neutral";
      chips.push(chip(q.pause ? `${label}: Pause bis ${dateTime(q.pause.resume_at)}` : `${label}: ${pct} %`, tone, q.note));
    }
    clear(area, ...chips);
    failures = 0;
  } catch (error) {
    failures += 1;
    clear(area, chip("Server nicht erreichbar", "error", error.message));
  }
}

async function tick() {
  await statusChips();
  if (failures) return;
  try {
    await currentView?.refresh?.();
  } catch (error) {
    if (error.status !== 404) toast(error.message, "error");
  }
}

function applyMode(mode) {
  state.mode = mode;
  remember();
  document.body.classList.toggle("technical", mode === "technical");
  for (const [id, value] of [["mode-simple", "simple"], ["mode-technical", "technical"]]) {
    const node = document.getElementById(id);
    node.classList.toggle("active", mode === value);
    node.setAttribute("aria-pressed", String(mode === value));
  }
}

function setMode(mode) {
  applyMode(mode);
  show(state.tab);
}

document.addEventListener("DOMContentLoaded", async () => {
  try {
    const health = await api("/api/health");
    document.getElementById("aido-version").textContent = health.version;
  } catch {
    document.getElementById("aido-version").textContent = "(Server nicht erreichbar)";
  }
  try {
    await loadProjects();
  } catch (error) {
    toast(error.message, "error");
  }
  document.getElementById("project-select").addEventListener("change", (event) => {
    state.projectId = event.target.value;
    remember();
    closeTask();
    show(state.tab);
  });
  document.getElementById("mode-simple").addEventListener("click", () => setMode("simple"));
  document.getElementById("mode-technical").addEventListener("click", () => setMode("technical"));
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") closeTask(); });
  window.addEventListener("hashchange", () => show(location.hash.slice(1)));
  onRefresh(async () => {
    await loadProjects().catch(() => {});
    await currentView?.refresh?.();
    if (state.openTask) openTask(state.openTask);
  });
  applyMode(state.mode);
  await show(state.projects.length ? location.hash.slice(1) || "uebersicht" : "system");
  statusChips();
  setInterval(tick, POLL_MS);
  setInterval(() => agents.fastPoll(), 1200);
});
