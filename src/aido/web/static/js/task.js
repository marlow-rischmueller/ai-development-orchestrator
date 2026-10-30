// Task drawer: details, editing, messages to the agent, history of commits/tests/reviews.

import { advisoryBox } from "./advisory.js";
import { api, patch, post, put } from "./api.js";
import { button, chip, clear, confirmDialog, dateTime, duration, el, kv, short, time, toast } from "./dom.js";
import { AUTO, decisionText, effortLabel, effortsFor, modelsFor } from "./modelchoice.js";
import { emitRefresh, state, technical } from "./state.js";

const MESSAGE_STATUS = {
  pending: ["wartet auf Zustellung", "warning"],
  delivered_live: ["live in die laufende Sitzung übergeben", "success"],
  delivered_with_call: ["mit dem nächsten Agentenlauf übergeben", "success"],
  undelivered: ["nicht zugestellt – Aufgabe ohne weiteren Agentenlauf abgeschlossen", "neutral"],
};

export async function openTask(taskId) {
  state.openTask = taskId;
  const drawer = document.getElementById("drawer");
  drawer.hidden = false;
  clear(drawer, el("p", { class: "muted", text: "Lade …" }));
  try {
    const [data, routing, settings, catalog] = await Promise.all([
      api(`/api/tasks/${taskId}`),
      api(`/api/tasks/${taskId}/routing`).catch(() => ({ routing: {} })),
      state.projectId ? api(`/api/projects/${state.projectId}/settings`).catch(() => null) : null,
      state.catalog ? state.catalog : api("/api/catalog").catch(() => null),
    ]);
    data.routing = routing.routing || {};
    data.settings = settings?.settings || null;
    data.catalog = catalog;
    renderDrawer(drawer, data);
  } catch (error) {
    clear(drawer, closeButton(), el("p", { class: "error", text: error.message }));
  }
}

export function closeTask() {
  state.openTask = null;
  document.getElementById("drawer").hidden = true;
}

function closeButton() {
  return button("Schließen ✕", closeTask, "ghost drawer-close", { "aria-label": "Details schließen" });
}

function renderDrawer(drawer, data) {
  const task = data.task;
  const editable = ["queued", "blocked", "cancelled"].includes(task.status);
  const header = el("header", { class: "drawer-head" },
    el("div", {}, el("p", { class: "eyebrow", text: task.key }), el("h2", { text: task.title })),
    closeButton());
  const status = el("p", {}, chip(statusLabel(task), task.status === "blocked" ? "error" : task.status === "completed" ? "success" : "progress"),
    task.depends_on.length ? el("span", { class: "muted small", text: ` hängt ab von ${task.depends_on.join(", ")}` }) : null);
  const reason = task.reason_de ? el("p", { class: task.status === "blocked" ? "error" : "muted", text: task.reason_de }) : null;
  clear(drawer, header, status, reason, editor(task, editable), routingBox(task, data, editable), actions(task), messages(task, data.messages),
    advisoryBox(task, data.advisory, () => { openTask(task.id); emitRefresh(); }), history(data), technical() ? el("details", {}, el("summary", { text: "Technische Daten" }), kv([
      ["Branch", task.branch || "–"], ["Basis", task.base_sha || "–"], ["Kopf", task.head_sha || "–"],
      ["Integriert", task.integrated_sha || "–"], ["Versuch", task.attempt], ["Technische Wiederholungen", task.technical_retries],
    ])) : null);
}

function statusLabel(task) {
  if (task.status === "queued") return task.locked ? "gesperrt" : task.ready ? "bereit" : "wartet auf Abhängigkeiten";
  return {
    implementing: "in Umsetzung", testing: "Tests laufen", reviewing: "im Review", changes_requested: "Korrektur nötig",
    correcting: "in Korrektur", approved: "freigegeben", integrating: "wird übernommen", integrated: "integriert",
    completed: "erledigt", blocked: "blockiert", cancelled: "abgebrochen",
  }[task.status] || task.status;
}

function editor(task, editable) {
  const form = el("form", { class: "stack", autocomplete: "off" });
  const title = el("input", { type: "text", value: task.title, maxlength: 200, required: true, disabled: !editable || undefined });
  const description = el("textarea", { rows: 6, maxlength: 20000, disabled: !editable || undefined });
  description.value = task.description;
  const acceptance = el("textarea", { rows: 4, maxlength: 20000, disabled: !editable || undefined });
  acceptance.value = task.acceptance;
  const priority = el("input", { type: "number", min: 0, max: 10000, value: task.priority });
  const deps = el("input", { type: "text", value: task.depends_on.join(", "), maxlength: 500, disabled: !editable || undefined, placeholder: "z. B. T1, T2" });
  form.append(
    el("label", {}, "Titel", title),
    el("label", {}, "Beschreibung", description),
    el("label", {}, "Akzeptanzkriterien (prüfbar formulieren – spart Korrekturrunden)", acceptance),
    el("div", { class: "row" }, el("label", {}, "Priorität (kleiner = früher)", priority), el("label", { class: "grow" }, "Abhängig von", deps)),
    el("div", { class: "row" }, el("button", { type: "submit", class: "primary" }, "Speichern"),
      editable ? null : el("span", { class: "muted small", text: "Während der Bearbeitung durch einen Agenten ist nur die Priorität änderbar." })),
  );
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = { priority: Number(priority.value) };
    if (editable) {
      Object.assign(payload, {
        title: title.value.trim(), description: description.value, acceptance: acceptance.value,
        depends_on: deps.value.split(",").map((s) => s.trim()).filter(Boolean),
      });
    }
    try {
      await patch(`/api/tasks/${task.id}`, payload);
      toast("Gespeichert.", "success");
      emitRefresh();
      openTask(task.id);
    } catch (error) {
      toast(error.message, "error");
    }
  });
  return el("details", { open: editable || undefined, class: "block" }, el("summary", { text: "Inhalt" }), form);
}

function actions(task) {
  const row = el("div", { class: "actions" });
  const act = async (path, message) => {
    try {
      await post(`/api/tasks/${task.id}/${path}`);
      toast(message, "success");
      emitRefresh();
      openTask(task.id);
    } catch (error) {
      toast(error.message, "error");
    }
  };
  if (["blocked", "cancelled"].includes(task.status)) {
    row.append(button("Neu einplanen", () => act("requeue", `${task.key} ist wieder eingeplant.`), "primary"));
  }
  if (["queued", "blocked"].includes(task.status)) {
    row.append(button("Abbrechen", async () => {
      if (await confirmDialog({ title: `${task.key} abbrechen?`, body: ["Abhängige Aufgaben warten dann dauerhaft. Sie können die Aufgabe später neu einplanen."], confirm: "Abbrechen", danger: true })) act("cancel", `${task.key} abgebrochen.`);
    }, "danger"));
  }
  if (task.status === "queued") {
    row.append(button(task.locked ? "Freigeben" : "Sperren (nicht automatisch starten)", async () => {
      try {
        await patch(`/api/tasks/${task.id}`, { locked: !task.locked });
        emitRefresh();
        openTask(task.id);
      } catch (error) {
        toast(error.message, "error");
      }
    }, "ghost"));
  }
  return row.children.length ? row : null;
}

function messages(task, list) {
  const box = el("div", { class: "block" });
  const text = el("textarea", { rows: 3, maxlength: 4000, placeholder: "Hinweis, Ergänzung oder Antwort an den Agenten …" });
  const finished = ["completed", "cancelled", "integrated"].includes(task.status);
  const send = button("Senden", async () => {
    if (!text.value.trim()) return;
    try {
      const result = await post(`/api/tasks/${task.id}/messages`, { text: text.value.trim() });
      toast(result.explain, "success");
      openTask(task.id);
    } catch (error) {
      toast(error.message, "error");
    }
  }, "primary", { disabled: finished || undefined });
  box.append(el("h3", { text: "Nachricht an den Agenten" }),
    el("p", { class: "muted small", text: finished
      ? "Die Aufgabe ist abgeschlossen; es folgt kein Agentenlauf mehr."
      : "Läuft gerade Claude als Worker, kommt die Nachricht live in der laufenden Sitzung an. Sonst wird sie beim nächsten Agentenlauf dieser Aufgabe mitgegeben – AIDO zeigt an, was passiert ist." }),
    text, send);
  if (list.length) {
    const ul = el("ul", { class: "messages" });
    for (const message of list) {
      const [label, tone] = MESSAGE_STATUS[message.status] || [message.status, "neutral"];
      ul.append(el("li", {}, el("p", { text: message.text }), el("p", { class: "small" }, chip(label, tone), el("span", { class: "muted", text: ` ${dateTime(message.created_at)}` }))));
    }
    box.append(ul);
  }
  return box;
}

function history(data) {
  const box = el("div", { class: "block" }, el("h3", { text: "Verlauf dieser Aufgabe" }));
  const binding = data.reviews.filter((r) => !r.advisory);
  if (binding.length) {
    for (const review of binding) {
      const approved = review.verdict === "approved";
      box.append(el("article", { class: `review ${approved ? "ok" : "bad"}` },
        el("p", {}, chip(approved ? "freigegeben" : "Änderungen nötig", approved ? "success" : "warning"),
          el("span", { text: ` ${review.harness_label} (${review.model || "Standard"}${review.observed_model && review.observed_model !== review.model ? ", gemeldet: " + review.observed_model : ""}) · Versuch ${review.attempt} · Commit ` }),
          el("code", { text: short(review.sha) }), review.independence === "same-provider" ? chip("gleicher Anbieter", "warning", "Worker und Reviewer nutzen dieselbe CLI; das Review läuft aber in einer eigenen, frischen Sitzung.") : null),
        el("p", { class: "small", text: review.summary }),
        coverageLine(review),
        review.findings.length ? el("ul", { class: "small" }, ...review.findings.map((f) => el("li", { text: `[${f.severity}] ${f.file || ""}${f.line ? ":" + f.line : ""} ${f.title} – ${f.explanation}` }))) : null));
    }
  }
  if (data.tests.length) {
    box.append(el("ul", { class: "small plain" }, ...data.tests.map((t) => el("li", {},
      chip(t.status === "passed" ? "Tests bestanden" : `Tests ${t.status}`, t.status === "passed" ? "success" : "error"),
      el("span", { text: ` ${t.command_id} auf ` }), el("code", { text: short(t.sha) }), el("span", { class: "muted", text: ` ${time(t.finished_at)}` })))));
  }
  if (data.calls.length) {
    const reported = data.calls.map((c) => tokens(c.usage));
    const total = reported.every((t) => t !== null) ? reported.reduce((a, b) => a + b, 0) : null;
    box.append(el("p", { class: "small", text: `Korrekturrunden: ${data.task.correction_rounds} · Tokens aller Agentenläufe: ${total === null ? "nicht vollständig gemeldet" : total.toLocaleString("de-DE")}` }));
    box.append(el("h3", { text: "Agentenläufe" }), el("ul", { class: "small plain" }, ...data.calls.map((c) => el("li", {},
      el("span", { text: `${roleLabel(c.role)} ${c.harness_label} · ${c.model || "?"}/${c.effort || "?"} · ${c.status} · ${duration(c.duration_seconds)} · ${tokenText(c.usage)} ` }),
      button("Ausgabe", () => { state.openCall = c.id; location.hash = "#agenten"; }, "small"),
      c.routing ? el("details", { class: "small" }, el("summary", {}, "Warum dieses Modell?"),
        el("p", { text: decisionText(c.routing) }),
        el("ul", { class: "muted" }, ...(c.routing.reasons || []).map((r) => el("li", { text: r })))) : null))));
  }
  if (!data.reviews.length && !data.tests.length && !data.calls.length) {
    box.append(el("p", { class: "muted", text: "Noch nicht bearbeitet." }));
  }
  return box;
}

function roleLabel(role) {
  if (role === "worker") return "Worker";
  if (role === "advisory-escalation") return "Zusatzprüfung";
  if (role.startsWith("advisory-")) return `Beratender Prüfer ${role.slice(9)}`;
  return "Reviewer";
}

function coverageLine(review) {
  // What the reviewer actually had in front of it, and whether it said that was enough.
  const cov = review.coverage;
  if (!cov && review.context_complete === null) return null;
  const parts = [];
  if (cov) {
    const files = cov.files || [];
    const excerpts = files.filter((f) => f.mode === "excerpt");
    const own = files.filter((f) => f.mode === "diff-only" && f.reason.includes("selbst"));
    const diffOnly = files.filter((f) => f.mode === "diff-only" && !f.reason.includes("selbst"));
    const full = files.filter((f) => f.mode === "full");
    if ((cov.omitted_diffs || []).length) parts.push(`Diffs fehlen: ${cov.omitted_diffs.join(", ")}`);
    if ((cov.unreviewable || []).length) parts.push(`nicht prüfbar: ${cov.unreviewable.join(", ")}`);
    if (cov.complete) parts.push("alle Änderungen als Diff gezeigt");
    if (full.length) parts.push(`${full.length} Datei(en) vollständig`);
    if (excerpts.length) parts.push(`${excerpts.length} große Datei(en) als Ausschnitte (${excerpts.map((f) => f.path + " Z. " + f.ranges.map((r) => r.join("-")).join(", ")).join("; ")})`);
    if (diffOnly.length) parts.push(`${diffOnly.length} Datei(en) nur als Diff (${diffOnly.map((f) => f.path).join(", ")})`);
    if (own.length) parts.push("Reviewer liest die Dateien selbst");
    if ((cov.reload_sections || []).length) parts.push(`nachgeladen: ${cov.reload_sections.join(", ")}`);
  }
  if (review.context_complete === false) parts.push(`Reviewer: Kontext unvollständig (${review.missing_context.join(", ") || "ohne Angabe"})`);
  else if (review.context_complete === true) parts.push("Reviewer: Kontext ausreichend");
  const doubtful = review.verdict === "approved" && !review.fully_covered;
  return el("p", { class: doubtful ? "warn small" : "muted small", text: "Prüfumfang: " + parts.join(" · ") + (doubtful ? " – zählt nicht als Freigabe" : "") });
}

function routingBox(task, data, editable) {
  // Per-task exception of model/effort; the provider stays the project's (the user's) choice.
  if (!data.settings) return null;
  const draft = JSON.parse(JSON.stringify(data.routing || {}));
  const rows = ["worker", "reviewer"].map((role) => {
    const harness = data.settings[`${role}_harness`];
    const current = draft[role] || null;
    const model = el("select", { "aria-label": `${role} Modell für diese Aufgabe`, disabled: !editable || undefined },
      el("option", { value: "", selected: !current || undefined }, `Projekteinstellung (${data.settings[`${role}_model`]})`),
      el("option", { value: AUTO, selected: current?.model === AUTO || undefined }, "Automatisch"),
      ...modelsFor(data.catalog, harness).filter((m) => m.runnable).map((m) => el("option", { value: m.id, selected: current?.model === m.id || undefined }, m.label)));
    const effort = el("select", { "aria-label": `${role} Effort für diese Aufgabe`, disabled: !editable || undefined },
      el("option", { value: AUTO, selected: !current || current.effort === AUTO || undefined }, "Automatisch"),
      ...effortsFor(data.catalog, harness, current?.model || AUTO).map((e) => el("option", { value: e, selected: current?.effort === e || undefined }, effortLabel(e))));
    return { role, model, effort, harness };
  });
  const save = button("Ausnahme speichern", async () => {
    const payload = {};
    for (const row of rows) {
      if (row.model.value) payload[row.role] = { model: row.model.value, effort: row.effort.value };
    }
    try {
      await put(`/api/tasks/${task.id}/routing`, payload);
      toast("Modellwahl für diese Aufgabe gespeichert.", "success");
    } catch (error) {
      toast(error.message, "error");
    }
  }, "small ghost");
  const label = { worker: "Worker", reviewer: "Reviewer" };
  const provider = { "claude-code": "Claude Code", "codex-cli": "Codex CLI" };
  return el("details", { class: "small" }, el("summary", {}, "Modell und Effort für diese Aufgabe" + (Object.keys(draft).length ? " (Ausnahme gesetzt)" : "")),
    el("p", { class: "muted", text: "Ausnahmen gelten nur für diese Aufgabe und haben Vorrang vor der Projekteinstellung. Der Anbieter bleibt der in den Einstellungen gewählte." }),
    ...rows.map((r) => el("div", { class: "row wrap" }, el("strong", { text: `${label[r.role]} (${provider[r.harness]})` }), el("label", {}, "Modell", r.model), el("label", {}, "Effort", r.effort))),
    editable ? save : el("p", { class: "muted", text: "Änderbar, solange die Aufgabe wartet oder blockiert ist." }));
}

function tokens(usage) {
  // Same normalisation as aido.agents.transcript.token_totals: Codex input includes the cache.
  if (!usage || (usage.input_tokens === undefined && usage.output_tokens === undefined)) return null;
  const cached = usage.source === "codex-cli" ? 0 : (usage.cached_input_tokens || 0) + (usage.cache_write_tokens || 0);
  return (usage.input_tokens || 0) + cached + (usage.output_tokens || 0);
}

function tokenText(usage) {
  const n = tokens(usage);
  return n === null ? "Tokens nicht gemeldet" : `${n.toLocaleString("de-DE")} Tokens`;
}
