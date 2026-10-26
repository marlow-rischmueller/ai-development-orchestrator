// Task drawer: details, editing, messages to the agent, history of commits/tests/reviews.

import { api, patch, post } from "./api.js";
import { button, chip, clear, confirmDialog, dateTime, duration, el, kv, short, time, toast } from "./dom.js";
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
    const data = await api(`/api/tasks/${taskId}`);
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
  clear(drawer, header, status, reason, editor(task, editable), actions(task), messages(task, data.messages),
    history(data), technical() ? el("details", {}, el("summary", { text: "Technische Daten" }), kv([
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
  if (data.reviews.length) {
    for (const review of data.reviews) {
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
    box.append(el("h3", { text: "Agentenläufe" }), el("ul", { class: "small plain" }, ...data.calls.map((c) => el("li", {},
      el("span", { text: `${c.role === "worker" ? "Worker" : "Reviewer"} ${c.harness_label} · ${c.status} · ${duration(c.duration_seconds)} ` }),
      button("Ausgabe", () => { state.openCall = c.id; location.hash = "#agenten"; }, "small")))));
  }
  if (!data.reviews.length && !data.tests.length && !data.calls.length) {
    box.append(el("p", { class: "muted", text: "Noch nicht bearbeitet." }));
  }
  return box;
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
  return el("p", { class: review.fully_covered ? "muted small" : "warn small", text: "Prüfumfang: " + parts.join(" · ") + (review.fully_covered ? "" : " – zählt nicht als Freigabe") });
}
