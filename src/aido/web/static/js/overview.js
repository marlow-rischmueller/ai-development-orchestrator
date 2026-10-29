// Übersicht: what needs me, what is happening now, who works on what, what happened.

import { api, post } from "./api.js";
import { button, chip, clear, confirmDialog, dateTime, el, emptyState, number, short, time, toast } from "./dom.js";
import { remember, state, technical } from "./state.js";
import { openTask } from "./task.js";

let root = null;
let timelineRunId = "";
let lastEventId = 0;
const TONE_ICON = { success: "✓", progress: "●", warning: "!", error: "✕", info: "·" };

export function render(view) {
  root = {
    summary: el("div"),
    attention: el("section", { class: "card attention", "aria-labelledby": "att-h" }),
    hero: el("section", { class: "card hero" }),
    lanes: el("section", { class: "card" }),
    timeline: el("section", { class: "card" }),
  };
  timelineRunId = "";
  lastEventId = 0;
  clear(view, root.summary, root.attention, root.hero, el("div", { class: "grid-2" }, root.lanes, root.timeline));
  return refresh();
}

export async function refresh() {
  if (!root) return;
  if (!state.projectId) {
    clear(root.hero, emptyState("Noch kein Projekt ausgewählt. Unter „System & Hilfe“ ein Git-Projekt registrieren."));
    return;
  }
  const overview = await api(`/api/projects/${state.projectId}/overview`);
  if (!root) return;
  state.overview = overview;
  renderAttention(overview);
  renderHero(overview);
  renderLanes(overview);
  await renderTimeline(overview);
  if (root) await renderSummary(overview);
}

export function leave() {
  root = null;
}

// --- attention ----------------------------------------------------------------------

function renderAttention(overview) {
  const items = overview.attention;
  const head = el("h2", { id: "att-h", text: "Meine Aufmerksamkeit erforderlich" });
  if (!items.length) {
    root.attention.className = "card attention calm";
    clear(root.attention, head, el("p", { class: "calm-text", text: "Nichts zu tun – AIDO arbeitet selbstständig bzw. wartet auf einen Start." }));
    return;
  }
  root.attention.className = "card attention urgent";
  const list = el("div", { class: "attention-list" });
  for (const item of items) list.append(attentionItem(item));
  clear(root.attention, head, list);
}

function attentionItem(item) {
  const actions = el("div", { class: "actions" });
  for (const action of item.actions) {
    if (action.action === "info") {
      actions.append(el("p", { class: "muted small", text: `${action.label}: ${action.explain}` }));
      continue;
    }
    actions.append(button(action.label, () => perform(item, action), action === item.actions[0] ? "primary" : "ghost", { title: action.explain || undefined }));
  }
  const findings = (item.findings || []).length
    ? el("details", {}, el("summary", { text: `${item.findings.length} offene Beanstandung(en) ansehen` }),
      el("ul", {}, ...item.findings.map((f) => el("li", { text: `[${f.severity}] ${f.file || ""}${f.line ? ":" + f.line : ""} ${f.title} – ${f.explanation || ""}` }))))
    : null;
  return el(
    "article",
    { class: `attention-item ${item.severity}` },
    el("h3", { text: item.title }),
    el("p", {}, el("strong", { text: "Grund: " }), item.reason || "–"),
    el("p", {}, el("strong", { text: "Wenn Sie nichts tun: " }), item.consequence || "–"),
    findings,
    actions,
  );
}

async function perform(item, action) {
  const [scope, verb] = action.action.split(":");
  try {
    if (scope === "open") {
      location.hash = verb === "settings" ? "#einstellungen" : `#${verb}`;
      return;
    }
    if (scope === "sandbox") {
      const result = await post("/api/sandbox/verify");
      toast(result.ok ? "Sandbox nachgewiesen: " + result.summary : "Weiterhin nicht isoliert: " + result.summary, result.ok ? "success" : "error");
    } else if (scope === "run") {
      const runId = item.run_id || state.overview?.run?.id;
      if (verb === "finalize") {
        const base = state.overview?.run?.base_branch || "main";
        const ok = await confirmDialog({
          title: `Geprüfte Änderungen in ${base} übernehmen?`,
          body: [
            `${base} wird per Fast-Forward auf den Stand gebracht, der getestet und unabhängig geprüft wurde. Es wird nichts zusammengemischt, was niemand geprüft hat.`,
            `Ist ${base} in Ihrem Projektordner ausgecheckt, werden die Dateien dort aktualisiert. Ungespeicherte Änderungen verhindern die Übernahme.`,
          ],
          confirm: `In ${base} übernehmen`,
        });
        if (!ok) return;
        const result = await post(`/api/runs/${runId}/finalize`, { confirm: true });
        toast(`${result.target_branch} zeigt jetzt auf ${short(result.to_sha)}.`, "success");
      } else {
        await post(`/api/runs/${runId}/${verb}`);
        toast(verb === "resume" ? "Run wird fortgesetzt." : "Run geschlossen.", "success");
      }
    } else if (scope === "task") {
      await taskAction(item, verb);
    }
    await refresh();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function taskAction(item, verb) {
  if (verb === "answer") {
    const text = await confirmDialog({ title: `Antwort an den Worker (${item.task})`, body: [item.reason], input: "Ihre Antwort …", confirm: "Antworten und neu starten" });
    if (!text) return;
    await post(`/api/tasks/${item.task_id}/answer`, { text });
    toast(`${item.task} wird mit Ihrer Antwort neu eingeplant. Ein neuer Run startet sie.`, "success");
  } else if (verb === "message_requeue") {
    const text = await confirmDialog({ title: `Hinweis für den neuen Versuch (${item.task})`, body: ["Der Hinweis geht mit in den nächsten Agentenlauf dieser Aufgabe."], input: "z. B. „Bitte die vorhandene Hilfsfunktion X verwenden“", confirm: "Speichern und neu einplanen" });
    if (!text) return;
    await post(`/api/tasks/${item.task_id}/messages`, { text });
    await post(`/api/tasks/${item.task_id}/requeue`);
    toast(`${item.task} ist wieder eingeplant.`, "success");
  } else if (verb === "requeue") {
    await post(`/api/tasks/${item.task_id}/requeue`);
    toast(`${item.task} ist wieder eingeplant.`, "success");
  } else if (verb === "cancel") {
    const ok = await confirmDialog({ title: `${item.task} abbrechen?`, body: [item.consequence], confirm: "Abbrechen", danger: true });
    if (!ok) return;
    await post(`/api/tasks/${item.task_id}/cancel`);
  }
}

// --- run hero -----------------------------------------------------------------------

function nowSentence(overview) {
  const run = overview.run;
  if (!run) return "Noch kein Run. Legen Sie Aufgaben an (Board oder „Planen & Importieren“) und starten Sie einen Run.";
  if (run.finished_at) return `Letzter Run ${run.state_label}: ${run.reason_de || "–"}`;
  const task = overview.active_task;
  const working = overview.lanes.find((l) => l.state === "arbeitet");
  const name = working ? working.who.split(" · ")[0] : "";
  switch (run.state) {
    case "waiting_limit":
      if ((run.reason_de || "").startsWith("vorsorgliche Pause")) {
        return `Vorsorgliche Pause – ${run.reason_de.replace(/^vorsorgliche Pause: /, "")}. Keine neuen Agentenaufrufe; danach geht es selbstständig weiter.`;
      }
      return `Nutzungslimit erreicht – AIDO wartet bis ${dateTime(run.resume_at)} und macht dann selbstständig weiter.`;
    case "waiting_provider":
      return `Ollama-Server nicht erreichbar – AIDO prüft um ${dateTime(run.resume_at)} erneut und macht dann am gespeicherten Stand weiter (kein Anbieterwechsel).`;
    case "waiting_window":
      return `Außerhalb des Zeitfensters – Start um ${dateTime(run.resume_at)}.`;
    case "paused":
      return "Pausiert – mit „Fortsetzen“ geht es am gespeicherten Stand weiter.";
    case "stopped":
      return "Gestoppt – der unterbrochene Schritt wird beim Fortsetzen wiederholt.";
    case "needs_user":
      return "Wartet auf Sie – siehe „Meine Aufmerksamkeit erforderlich“.";
    default:
      break;
  }
  if (!task) return "Der Orchestrator wählt die nächste bereite Aufgabe.";
  const label = `${task.key} „${task.title}“`;
  if (working?.role === "worker") {
    return task.status === "correcting"
      ? `${name} korrigiert ${label} – Runde ${task.rounds} von ${run.max_correction_rounds}.`
      : `${name} setzt ${label} um.`;
  }
  if (working?.role === "reviewer") return `${name} prüft ${label} unabhängig.`;
  return {
    testing: `Die Tests für ${label} laufen.`,
    reviewing: `Das Review von ${label} wird vorbereitet.`,
    changes_requested: `Für ${label} wird ein Korrekturauftrag gesammelt.`,
    approved: `${label} ist freigegeben und wird übernommen.`,
    integrating: `${label} wird in den Integrationsstand übernommen.`,
    integrated: `${label} ist integriert.`,
  }[task.status] || `${label}: ${task.status}`;
}

function renderHero(overview) {
  const run = overview.run;
  const done = overview.counts.done || 0;
  const total = overview.total_tasks || 0;
  const percent = total ? Math.round((done / total) * 100) : 0;
  const open = run && !run.finished_at;
  const head = el("div", { class: "hero-head" },
    el("div", {}, el("p", { class: "eyebrow", text: run ? `Run ${run.id}` : "Kein Run" }),
      el("p", { class: "now", text: nowSentence(overview) })),
    run ? chip(run.state_label, toneOf(run.state)) : null);
  const progress = el("div", { class: "progress", role: "progressbar", "aria-valuemin": 0, "aria-valuemax": total, "aria-valuenow": done, "aria-label": "Fortschritt" },
    el("div", { class: "bar" }));
  progress.firstChild.style.width = `${percent}%`;
  const counts = el("p", { class: "muted small", text: `${done} von ${total} Aufgaben erledigt · ${overview.counts.working || 0} in Arbeit · ${overview.counts.checking || 0} in Prüfung · ${overview.counts.ready || 0} bereit · ${overview.counts.planned || 0} geplant · ${overview.counts.blocked || 0} blockiert` });
  const git = run ? gitLine(run) : null;
  clear(root.hero, head, progress, counts, git, open ? controls(run) : startForm(overview));
}

function toneOf(runState) {
  return { running: "progress", completed: "success", waiting_limit: "warning", waiting_window: "warning", waiting_provider: "warning", paused: "warning", stopped: "warning", needs_user: "error", cancelled: "neutral" }[runState] || "neutral";
}

function gitLine(run) {
  const git = run.git || {};
  const parts = [
    el("span", { text: `Basis ${run.base_branch} (von AIDO unverändert, außer Sie übernehmen) · ` }),
    el("span", { text: `Integrationsstand ${run.integration_branch} @ ${short(run.integration_sha)}` }),
  ];
  if (git.label) parts.push(el("span", { text: ` · ${git.label}` }));
  return el("p", { class: "git-line small" }, ...parts);
}

function controls(run) {
  const can = {
    pause: ["running", "waiting_limit", "waiting_window", "waiting_provider"].includes(run.state),
    resume: ["paused", "stopped", "needs_user", "waiting_limit", "waiting_window", "waiting_provider"].includes(run.state),
    after: run.state === "running",
    stop: run.state !== "stopped",
    close: !(run.state === "running" && run.active_task_id),
  };
  const make = (label, action, enabled, explain, cls = "") =>
    el("div", { class: "control" }, button(label, () => runAction(run, action), cls, { disabled: !enabled || undefined }), el("span", { class: "muted small", text: explain }));
  return el("div", { class: "controls" },
    make("Pausieren", "pause", can.pause, "nach dem laufenden Schritt"),
    make("Fortsetzen", "resume", can.resume, "am gespeicherten Stand", "primary"),
    make("Nach aktueller Aufgabe stoppen", "stop-after-current", can.after, "laufende Aufgabe wird fertig"),
    make("Sofort stoppen", "stop", can.stop, "bricht den Agenten ab, Schritt wird wiederholt", "danger"),
    make("Run schließen", "close", can.close, "beendet den Run endgültig"));
}

async function runAction(run, action) {
  if (action === "stop") {
    const ok = await confirmDialog({ title: "Sofort stoppen?", body: ["Der laufende Agent oder Testlauf wird abgebrochen. Beim Fortsetzen wird genau dieser Schritt wiederholt – bereits integrierte Arbeit bleibt erhalten."], confirm: "Sofort stoppen", danger: true });
    if (!ok) return;
  }
  if (action === "close") {
    const ok = await confirmDialog({ title: "Run schließen?", body: ["Eine nicht fertige Aufgabe wird blockiert (ihr Branch bleibt erhalten) und kann neu eingeplant werden. Integrierte Arbeit bleibt im Integrationsstand."], confirm: "Run schließen", danger: true });
    if (!ok) return;
  }
  try {
    await post(`/api/runs/${run.id}/${action}`);
    toast({ pause: "Pause angefordert.", resume: "Run wird fortgesetzt.", "stop-after-current": "Stopp nach der aktuellen Aufgabe angefordert.", stop: "Stopp angefordert.", close: "Run geschlossen." }[action], "success");
    await refresh();
  } catch (error) {
    toast(error.message, "error");
  }
}

function startForm(overview) {
  const form = el("form", { class: "start-form", autocomplete: "off" });
  const field = (label, input, hint) => el("label", {}, label, input, hint ? el("span", { class: "muted small", text: hint }) : null);
  const windowStart = el("input", { type: "time", name: "window_start" });
  const windowEnd = el("input", { type: "time", name: "window_end" });
  const maxTasks = el("input", { type: "number", name: "max_tasks", min: 1, max: 100, placeholder: "alle" });
  const maxMinutes = el("input", { type: "number", name: "max_duration_minutes", min: 1, placeholder: "unbegrenzt" });
  const mode = overview.settings;
  const summary = el("p", { class: "small muted", text: `Modus: ${mode.agent_mode === "real" ? "echte Agenten (Abo-Anmeldungen)" : "Mock (kein Kontingent)"} · Sicherheit: ${mode.isolation === "sandbox" ? "Sandbox" : "ohne Isolation"} · Übernahme: ${mode.merge_mode === "target" ? "automatisch in " + (mode.target_branch || "Basis-Branch") : "nur Integrationsbranch"}` });
  form.append(
    el("h3", { text: "Neuen Run starten" }),
    summary,
    el("div", { class: "row" },
      field("Zeitfenster von (Berlin)", windowStart),
      field("bis", windowEnd, "leer = jederzeit"),
      field("Max. Aufgaben", maxTasks),
      field("Max. Minuten", maxMinutes)),
    el("div", { class: "row" }, el("button", { type: "submit", class: "primary" }, "Run starten"),
      el("span", { class: "muted small", text: "AIDO arbeitet danach selbstständig alle bereiten Aufgaben ab und meldet sich nur, wenn Sie gebraucht werden." })),
  );
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const limits = {};
    if (windowStart.value && windowEnd.value) Object.assign(limits, { window_start: windowStart.value, window_end: windowEnd.value });
    if (maxTasks.value) limits.max_tasks = Number(maxTasks.value);
    if (maxMinutes.value) limits.max_duration_minutes = Number(maxMinutes.value);
    try {
      let run;
      try {
        run = await post(`/api/projects/${state.projectId}/runs`, { limits });
      } catch (error) {
        if (!error.body?.quality) throw error;
        const ok = await confirmDialog({
          title: "Aufgaben vor dem Start prüfen?",
          body: [...error.body.quality.map((t) => `${t.key} „${t.title}“: ${t.issues.map((i) => i.message).join(" ")}`),
            "Sie können die Aufgaben im Board bearbeiten (kleiner schneiden, Kriterien ergänzen) oder trotzdem starten."],
          confirm: "Trotzdem starten",
        });
        if (!ok) return;
        run = await post(`/api/projects/${state.projectId}/runs`, { limits, accept_quality_warnings: true });
      }
      toast(`Run ${run.id} gestartet.`, "success");
      await refresh();
    } catch (error) {
      toast(error.message, "error");
    }
  });
  return form;
}

// --- lanes --------------------------------------------------------------------------

function renderLanes(overview) {
  const grid = el("div", { class: "lanes" });
  for (const lane of overview.lanes) {
    const active = lane.state === "arbeitet" || lane.state === "plant";
    const card = el("article", { class: `lane ${active ? "active" : ""} lane-${lane.role}` },
      el("header", {}, el("strong", { text: lane.label }), chip(lane.state, active ? "progress" : lane.state.startsWith("wartet") ? "warning" : "neutral")),
      el("p", { class: "small", text: lane.who }),
      el("p", { class: "muted small", text: lane.detail || "" }),
      lane.note ? el("p", { class: "warn small", text: lane.note }) : null);
    if (lane.call_id) {
      card.append(button("Live-Ausgabe öffnen", () => { state.openCall = lane.call_id; location.hash = "#agenten"; }, "small"));
    }
    grid.append(card);
  }
  const usage = overview.usage;
  const usageLine = usage && usage.reported_calls
    ? el("p", { class: "muted small", text: `Dieser Run: ${usage.calls} Agentenaufrufe, ${number(usage.input_tokens)} Eingabe- und ${number(usage.output_tokens)} Ausgabe-Tokens (laut CLI)` + (usage.per_completed_task ? ` · je erledigter Aufgabe ≈ ${number(usage.per_completed_task.tokens)} Tokens` : "") })
    : null;
  clear(root.lanes, el("h2", { text: "Orchestrator und Agenten" }), grid, usageLine);
}

// --- timeline -----------------------------------------------------------------------

async function renderTimeline(overview) {
  const runId = overview.run?.id || "";
  if (runId !== timelineRunId) {
    timelineRunId = runId;
    lastEventId = 0;
    clear(root.timeline, el("h2", { text: "Verlauf" }), el("ol", { class: "timeline" }));
  }
  if (!runId) {
    clear(root.timeline, el("h2", { text: "Verlauf" }), emptyState("Noch keine Ereignisse."));
    return;
  }
  const data = await api(`/api/projects/${state.projectId}/timeline?run_id=${runId}&after=${lastEventId}`);
  if (!root) return;
  const list = root.timeline.querySelector("ol") || root.timeline.appendChild(el("ol", { class: "timeline" }));
  for (const event of data.events) {
    lastEventId = Math.max(lastEventId, event.id);
    if (!technical() && ["task_updated", "settings_changed", "task_created"].includes(event.type)) continue;
    list.prepend(timelineItem(event));
  }
  while (list.children.length > 400) list.lastChild.remove();
}

export function timelineItem(event) {
  const item = el("li", { class: `tl tl-${event.tone}` },
    el("span", { class: "tl-icon", "aria-hidden": "true", text: TONE_ICON[event.tone] || "·" }),
    el("time", { class: "muted small", datetime: event.at, text: time(event.at) }),
    el("div", { class: "tl-body" },
      el("span", { class: "tl-title" }, event.title, event.phase === "started" ? chip("begonnen", "progress", "Dieser Schritt hat begonnen; das Ergebnis folgt als eigener Eintrag.") : null),
      event.summary && !technical() ? el("details", {}, el("summary", { text: "Zusammenfassung des Agenten" }), el("p", { class: "small pre", text: event.summary })) : null,
      technical() ? el("details", { class: "tech" }, el("summary", { text: `${event.type}${event.task ? " · " + event.task : ""}` }),
        el("p", { class: "mono small", text: event.message }),
        el("pre", { class: "mono small", text: JSON.stringify(event.payload, null, 1) })) : null));
  if (event.task_id) item.addEventListener("dblclick", () => openTask(event.task_id));
  return item;
}

// --- end of run summary ---------------------------------------------------------------

async function renderSummary(overview) {
  const run = overview.run;
  if (!run || !run.finished_at || state.lastSeenRunEnd === run.finished_at) {
    clear(root.summary);
    return;
  }
  if (root.summary.dataset.run === run.id) return;
  const report = await api(`/api/runs/${run.id}/report`);
  if (!root) return;
  root.summary.dataset.run = run.id;
  clear(root.summary, el("section", { class: "card report-banner" },
    el("h2", { text: `Run beendet – was ist passiert?` }),
    el("ul", {}, ...report.summary.map((line) => el("li", { text: line }))),
    el("h3", { text: "Was Sie jetzt tun können" }),
    el("ul", {}, ...report.next_steps.map((line) => el("li", { text: line }))),
    el("div", { class: "actions" },
      button("Vollständigen Bericht öffnen", () => { location.hash = `#berichte`; state.reportRun = run.id; }, "primary"),
      button("Ausblenden", () => { state.lastSeenRunEnd = run.finished_at; remember(); clear(root.summary); }, "ghost"))));
}
