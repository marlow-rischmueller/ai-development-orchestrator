// Agenten: every worker/reviewer/planner session with a terminal-like live view.

import { api, post } from "./api.js";
import { button, chip, clear, dateTime, duration, el, emptyState, number, toast } from "./dom.js";
import { state, technical } from "./state.js";

let root = null;
let current = null; // {id, kind: "call"|"plan", offset, finished, harness}
let following = true;
const KIND = {
  text: ["Agent", "text"], tool: ["Werkzeug", "tool"], tool_result: ["Ergebnis", "result"],
  thinking: ["Überlegung", "thinking"], user: ["Eingabe", "user"], result: ["Abschluss", "done"],
  error: ["Fehler", "error"], info: ["Info", "info"],
};
const ROLE = { worker: "Worker", reviewer: "Reviewer", planner: "Planer" };
const STATUS = { running: ["läuft", "progress"], done: ["fertig", "success"], failed: ["fehlgeschlagen", "error"], cancelled: ["abgebrochen", "warning"], interrupted: ["unterbrochen", "warning"] };

export function render(view) {
  root = { list: el("div", { class: "session-list" }), session: el("div", { class: "session" }) };
  clear(view, el("div", { class: "toolbar" }, el("h1", { text: "Agenten" }),
    el("span", { class: "muted small", text: "Alle Sitzungen der letzten Runs. Die Ausgabe wird live nachgeladen; Zugangsdaten werden geschwärzt." })),
  el("div", { class: "agents-layout" }, root.list, root.session));
  current = null;
  return refresh();
}

export function leave() {
  root = null;
  current = null;
}

export async function refresh() {
  if (!root || !state.projectId) return;
  const data = await api(`/api/projects/${state.projectId}/agent-calls`);
  if (!root) return;
  renderList(data);
  if (!current && state.openCall) {
    const call = data.calls.find((c) => c.id === state.openCall);
    state.openCall = null;
    if (call) openSession(call);
  } else if (!current && data.calls.length) {
    const running = data.calls.find((c) => c.status === "running");
    openSession(running || data.calls[0]);
  } else if (current) {
    const call = data.calls.find((c) => c.id === current.id);
    if (call) current.meta = call;
    await pollOutput();
  }
}

function renderList(data) {
  const items = [];
  for (const call of data.calls) {
    const [label, tone] = STATUS[call.status] || [call.status, "neutral"];
    items.push(el("button", {
      type: "button",
      class: `session-item ${current?.id === call.id ? "selected" : ""}`,
      on: { click: () => openSession(call) },
    },
    el("span", { class: "si-head" }, el("strong", { text: `${ROLE[call.role] || call.role} · ${call.task}` }), chip(label, tone)),
    el("span", { class: "small", text: `${call.harness_label} ${call.model || ""} ${call.effort ? "· " + call.effort : ""}` }),
    el("span", { class: "muted small", text: `${dateTime(call.started_at)} · ${duration(call.duration_seconds)}${call.kind === "correct" ? " · Korrektur" : ""}` })));
  }
  for (const plan of data.plans) {
    items.push(el("button", { type: "button", class: `session-item ${current?.id === plan.id ? "selected" : ""}`, on: { click: () => openPlan(plan) } },
      el("span", { class: "si-head" }, el("strong", { text: `Planer · Plan ${plan.id}` }), chip(plan.status, plan.status === "running" ? "progress" : "neutral")),
      el("span", { class: "small", text: `${plan.harness_label} ${plan.model || ""}` }),
      el("span", { class: "muted small", text: dateTime(plan.created_at) })));
  }
  clear(root.list, items.length ? items : emptyState("Noch keine Agentensitzungen. Sie erscheinen, sobald ein Run oder eine Planung läuft."));
}

function openSession(call) {
  current = { id: call.id, kind: "call", offset: 0, finished: false, meta: call, harness: call.harness };
  following = true;
  renderSession();
  return pollOutput();
}

function openPlan(plan) {
  current = { id: plan.id, kind: "plan", offset: 0, finished: false, meta: { ...plan, role: "planner", task: "Planung" }, harness: plan.harness };
  following = true;
  renderSession();
  return pollOutput();
}

function renderSession() {
  const meta = current.meta;
  const [label, tone] = STATUS[meta.status] || [meta.status, "neutral"];
  const usage = meta.usage ? `${number((meta.usage.input_tokens || 0) + (meta.usage.cached_input_tokens || 0))} Eingabe- / ${number(meta.usage.output_tokens)} Ausgabe-Tokens (laut CLI)` : "Tokens: nicht gemeldet";
  const terminal = el("div", { class: "terminal", role: "log", "aria-live": "polite", tabindex: 0 });
  terminal.addEventListener("scroll", () => {
    following = terminal.scrollTop + terminal.clientHeight >= terminal.scrollHeight - 30;
  });
  const parts = [
    el("header", { class: "session-head" },
      el("div", {}, el("h2", { text: `${ROLE[meta.role] || meta.role} · ${meta.task}` }),
        el("p", { class: "small", text: `${meta.harness_label} · Modell ${meta.model || "Standard"}${meta.observed_model ? " (gemeldet: " + meta.observed_model + ")" : ""} · Effort ${meta.effort || "–"}` }),
        el("p", { class: "muted small", text: `${usage} · Dauer ${duration(meta.duration_seconds)}` })),
      chip(label, tone)),
    meta.error ? el("p", { class: "error small", text: meta.error }) : null,
    terminal,
  ];
  if (current.kind === "call") {
    parts.push(messageBox(meta));
    parts.push(el("p", { class: "small" }, el("a", { href: `/api/agent-calls/${meta.id}/log`, download: "" }, "Protokoll herunterladen (geschwärzt)")));
  }
  clear(root.session, ...parts);
  current.terminal = terminal;
}

function messageBox(meta) {
  const running = meta.status === "running";
  const liveCapable = meta.role === "worker" && meta.harness === "claude-code";
  const explain = running && liveCapable
    ? "Live: Die Nachricht wird in die laufende Claude-Sitzung übergeben und im aktuellen Arbeitsschritt berücksichtigt."
    : running
      ? `Nicht live möglich (${meta.harness_label} ${meta.role === "reviewer" ? "als Reviewer" : ""} nimmt während des Laufs keine Eingaben an). Die Nachricht wird beim nächsten Agentenlauf dieser Aufgabe mitgegeben.`
      : "Diese Sitzung ist beendet. Eine Nachricht wird beim nächsten Agentenlauf dieser Aufgabe mitgegeben, falls noch einer folgt.";
  const text = el("textarea", { rows: 2, maxlength: 4000, placeholder: "Nachricht an den Agenten dieser Aufgabe …" });
  const send = button("Senden", async () => {
    if (!text.value.trim()) return;
    try {
      const result = await post(`/api/tasks/${meta.task_id}/messages`, { text: text.value.trim() });
      text.value = "";
      toast(result.explain, "success");
    } catch (error) {
      toast(error.message, "error");
    }
  }, "primary");
  return el("div", { class: "message-box" }, el("p", { class: "muted small", text: explain }), el("div", { class: "row" }, text, send));
}

async function pollOutput() {
  if (!current || current.finished) return;
  const path = current.kind === "call" ? `/api/agent-calls/${current.id}/output` : `/api/plans/${current.id}/output`;
  const session = current;
  const data = await api(`${path}?after=${session.offset}`);
  if (!root || current !== session) return;
  current.offset = data.offset;
  const terminal = current.terminal;
  if (!terminal) return;
  if (!data.available && data.finished) {
    if (!terminal.children.length) terminal.append(el("p", { class: "muted", text: "Für diese Sitzung gibt es keine Live-Ausgabe (z. B. Mock-Agent oder ältere Version)." }));
    current.finished = true;
    return;
  }
  for (const entry of data.entries) {
    if (entry.kind === "thinking" && !technical()) continue;
    const [label, cls] = KIND[entry.kind] || [entry.kind, "info"];
    const line = el("div", { class: `t-line t-${cls}` }, el("span", { class: "t-label", text: label }), el("span", { class: "t-text", text: entry.text }));
    if (entry.detail && (technical() || entry.kind === "error")) {
      line.append(el("details", {}, el("summary", { text: "Details" }), el("pre", { text: entry.detail })));
    }
    terminal.append(line);
  }
  if (following) terminal.scrollTop = terminal.scrollHeight;
  if (data.finished) current.finished = true;
}

export async function fastPoll() {
  if (root && current && !current.finished) {
    try {
      await pollOutput();
    } catch {
      // the regular refresh reports connection problems
    }
  }
}
