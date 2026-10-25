// AIDO dashboard. All server data is rendered with textContent, never parsed as
// HTML, because project names, paths, task text, agent output and findings are untrusted.
"use strict";

const STATUS_LABELS = { ok: "OK", warning: "warning", missing: "missing", error: "error" };
const POLL_MS = 3000;
const state = { projectId: "", runId: "", lastEventId: 0, settingsVersion: 0, run: null };
const berlin = new Intl.DateTimeFormat("de-DE", {
  timeZone: "Europe/Berlin", dateStyle: "short", timeStyle: "medium",
});

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = String(text);
  if (className) node.className = className;
  return node;
}

function pill(status, label) {
  const known = Object.hasOwn(STATUS_LABELS, status);
  return el("span", label || (known ? STATUS_LABELS[status] : "unknown"),
    "pill pill-" + (known ? status : "unknown"));
}

function statePill(value) {
  return el("span", value || "unknown", "pill state-" + String(value || "unknown"));
}

function when(iso) {
  if (!iso) return "–";
  const date = new Date(iso);
  return iso + " (Berlin " + berlin.format(date) + ")";
}

function short(sha) {
  return sha ? String(sha).slice(0, 12) : "–";
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { Accept: "application/json", ...(options.headers || {}) },
  });
  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (!response.ok) {
    let detail = "request failed";
    if (body && typeof body.detail === "string") detail = body.detail;
    else if (body && Array.isArray(body.detail)) {
      detail = body.detail.map((d) => (d.loc || []).slice(-1).join(".") + ": " + d.msg).join("; ");
    }
    throw new Error(detail + " (HTTP " + response.status + ")");
  }
  return body;
}

function postJson(path, payload, method = "POST") {
  return api(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload === undefined ? {} : payload),
  });
}

function showMessage(id, text, ok) {
  const node = document.getElementById(id);
  node.className = "message " + (ok ? "ok" : "error");
  node.textContent = text;
}

// --- system -------------------------------------------------------------------

async function loadHealth() {
  try {
    const health = await api("/api/health");
    document.getElementById("aido-version").textContent = health.version;
  } catch {
    document.getElementById("aido-version").textContent = "(server unreachable)";
  }
}

async function loadDoctor() {
  const button = document.getElementById("refresh-doctor");
  const summary = document.getElementById("status-summary");
  const status = document.getElementById("system-status");
  const body = document.getElementById("checks-body");
  button.disabled = true;
  summary.textContent = "Running checks…";
  try {
    const doctor = await api("/api/doctor");
    body.replaceChildren(
      ...doctor.checks.map((check) => {
        const row = el("tr");
        row.append(el("td", check.name + (check.required ? "" : " (optional)")));
        const statusCell = el("td");
        statusCell.append(pill(check.status));
        row.append(statusCell, el("td", check.version || "–"));
        const details = [check.detail, check.path].filter(Boolean).join(" · ");
        row.append(el("td", details || "–", "muted"));
        return row;
      }),
    );
    const messages = {
      ok: "All checks passed.",
      warning: "Usable, with warnings for optional tools.",
      error: "Required checks failed.",
    };
    summary.textContent = messages[doctor.result] || "Unknown result.";
    status.replaceWith(Object.assign(pill(doctor.result), { id: "system-status" }));
  } catch (error) {
    summary.textContent = "Checks could not be loaded: " + error.message;
    status.replaceWith(Object.assign(pill("error"), { id: "system-status" }));
  } finally {
    button.disabled = false;
  }
}

async function loadConfig() {
  const list = document.getElementById("config-list");
  try {
    const config = await api("/api/config");
    const entries = [
      ["Server address", config.host + ":" + config.port],
      ["Real agent calls", config.allow_real_agent_calls ? "enabled" : "disabled"],
      ["Config file", config.config_file + (config.config_file_found ? "" : " (not found, defaults)")],
      ["Data directory", config.data_dir],
      ["Database", config.database_file],
      ["Schema version", config.schema_version],
    ];
    list.replaceChildren(...entries.flatMap(([key, value]) => [el("dt", key), el("dd", value)]));
  } catch (error) {
    list.replaceChildren(el("dt", "Error"), el("dd", error.message));
  }
}

async function loadScheduler() {
  const node = document.getElementById("scheduler-status");
  try {
    const info = await api("/api/scheduler");
    let label = "scheduler: not running";
    let cls = "pill pill-warning";
    if (info.holds_lease) {
      label = "scheduler: active";
      cls = "pill pill-ok";
    } else if (info.lease_owner) {
      label = "scheduler: other process";
      cls = "pill pill-ok";
    }
    node.textContent = label;
    node.className = cls;
    node.title = info.last_error ? "last error: " + info.last_error : "";
  } catch {
    node.textContent = "scheduler: unknown";
    node.className = "pill pill-unknown";
  }
}

// --- projects -----------------------------------------------------------------

async function loadProjects() {
  const container = document.getElementById("projects-list");
  const select = document.getElementById("project-select");
  try {
    const data = await api("/api/projects");
    select.replaceChildren(el("option", "(none)"));
    select.firstChild.value = "";
    for (const project of data.projects) {
      const option = el("option", project.name);
      option.value = project.id;
      select.append(option);
    }
    if (!state.projectId && data.projects.length) state.projectId = data.projects[0].id;
    select.value = state.projectId;
    if (data.projects.length === 0) {
      container.replaceChildren(el("p", "No projects registered yet.", "empty"));
      return;
    }
    const list = el("ul", null, "project-list");
    for (const project of data.projects) {
      const item = el("li");
      item.append(el("strong", project.name), el("span", project.local_path, "path"));
      list.append(item);
    }
    container.replaceChildren(list);
  } catch (error) {
    container.replaceChildren(el("p", "Projects could not be loaded: " + error.message, "message error"));
  }
}

async function registerProject(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const message = document.getElementById("project-message");
  const submit = form.querySelector("button[type=submit]");
  const path = form.elements.path.value;
  const name = form.elements.name.value.trim();
  submit.disabled = true;
  message.className = "message";
  message.textContent = "Validating…";
  try {
    const project = await postJson("/api/projects", name ? { path, name } : { path });
    message.className = "message ok";
    message.textContent = "Registered " + project.name + ".";
    form.reset();
    state.projectId = project.id;
    await loadProjects();
    await selectProject();
  } catch (error) {
    message.className = "message error";
    message.textContent = error.message;
  } finally {
    submit.disabled = false;
  }
}

// --- settings -----------------------------------------------------------------

async function loadSettings() {
  if (!state.projectId) return;
  const form = document.getElementById("settings-form");
  const [data, commands] = await Promise.all([
    api("/api/projects/" + state.projectId + "/settings"),
    api("/api/test-commands"),
  ]);
  state.settingsVersion = data.version;
  const select = form.elements.test_command_id;
  select.replaceChildren(el("option", "(none – runs cannot start)"));
  select.firstChild.value = "";
  for (const command of commands.commands) {
    const option = el("option", command.id + ": " + command.argv.join(" "));
    option.value = command.id;
    select.append(option);
  }
  for (const [key, value] of Object.entries(data.settings)) {
    const field = form.elements[key];
    if (!field) continue;
    if (field.type === "checkbox") field.checked = Boolean(value);
    else field.value = value === null ? "" : String(value);
  }
}

async function saveSettings(event) {
  event.preventDefault();
  if (!state.projectId) return;
  const form = event.currentTarget;
  const numbers = ["max_correction_rounds", "max_technical_retries", "worker_timeout_minutes",
    "reviewer_timeout_minutes", "test_timeout_minutes"];
  const settings = {
    agent_mode: form.elements.agent_mode.value,
    base_branch: form.elements.base_branch.value.trim(),
    test_command_id: form.elements.test_command_id.value || null,
    trusted_local_code: form.elements.trusted_local_code.checked,
    worker_model: form.elements.worker_model.value.trim(),
    worker_effort: form.elements.worker_effort.value,
    reviewer_model: form.elements.reviewer_model.value.trim(),
    reviewer_effort: form.elements.reviewer_effort.value,
  };
  for (const name of numbers) settings[name] = Number(form.elements[name].value);
  try {
    const data = await postJson("/api/projects/" + state.projectId + "/settings",
      { version: state.settingsVersion, settings }, "PATCH");
    state.settingsVersion = data.version;
    showMessage("settings-message", "Saved (settings version " + data.version + ").", true);
  } catch (error) {
    showMessage("settings-message", error.message, false);
  }
}

// --- tasks --------------------------------------------------------------------

async function loadTasks() {
  const container = document.getElementById("tasks-list");
  if (!state.projectId) {
    container.replaceChildren(el("p", "Select or register a project.", "empty"));
    return;
  }
  const data = await api("/api/projects/" + state.projectId + "/tasks");
  if (data.tasks.length === 0) {
    container.replaceChildren(el("p", "No tasks yet. Add at least three for an autonomous run.", "empty"));
    return;
  }
  const table = el("table", null, "tasks");
  const head = el("tr");
  for (const title of ["Key", "Title", "Status", "Prio", "Depends", "Rounds", "Head", "Note", ""]) {
    head.append(el("th", title));
  }
  table.append(el("thead"), el("tbody"));
  table.firstChild.append(head);
  for (const task of data.tasks) {
    const row = el("tr");
    row.append(el("td", task.key), el("td", task.title));
    const status = el("td");
    status.append(statePill(task.ready ? "ready" : task.status));
    if (task.locked) status.append(el("span", " locked", "muted small"));
    row.append(status, el("td", task.priority), el("td", task.depends_on.join(", ") || "–"));
    row.append(el("td", task.correction_rounds), el("td", short(task.head_sha), "mono"));
    row.append(el("td", task.status_reason || "", "muted small"));
    const actions = el("td");
    if (task.status === "blocked" || task.status === "cancelled") {
      actions.append(actionButton("Re-queue", () => taskAction(task.id, "requeue")));
    }
    if (task.status === "queued" || task.status === "blocked") {
      actions.append(actionButton("Cancel", () => taskAction(task.id, "cancel")));
    }
    if (task.status === "queued") {
      actions.append(actionButton(task.locked ? "Unlock" : "Lock",
        () => patchTask(task.id, { locked: !task.locked })));
    }
    row.append(actions);
    table.lastChild.append(row);
  }
  container.replaceChildren(table);
}

function actionButton(label, handler) {
  const button = el("button", label, "small-button");
  button.type = "button";
  button.addEventListener("click", handler);
  return button;
}

async function taskAction(taskId, action) {
  try {
    await postJson("/api/tasks/" + taskId + "/" + action);
    await loadTasks();
  } catch (error) {
    showMessage("task-message", error.message, false);
  }
}

async function patchTask(taskId, payload) {
  try {
    await postJson("/api/tasks/" + taskId, payload, "PATCH");
    await loadTasks();
  } catch (error) {
    showMessage("task-message", error.message, false);
  }
}

async function addTask(event) {
  event.preventDefault();
  if (!state.projectId) return showMessage("task-message", "Select a project first.", false);
  const form = event.currentTarget;
  const payload = {
    title: form.elements.title.value.trim(),
    description: form.elements.description.value,
    acceptance: form.elements.acceptance.value,
    priority: Number(form.elements.priority.value || 100),
    depends_on: form.elements.depends_on.value.split(",").map((s) => s.trim()).filter(Boolean),
  };
  try {
    const task = await postJson("/api/projects/" + state.projectId + "/tasks", payload);
    showMessage("task-message", "Added " + task.key + ".", true);
    form.reset();
    form.elements.priority.value = "100";
    await loadTasks();
  } catch (error) {
    showMessage("task-message", error.message, false);
  }
}

async function importTasks(event) {
  event.preventDefault();
  if (!state.projectId) return showMessage("task-message", "Select a project first.", false);
  const form = event.currentTarget;
  try {
    const result = await postJson("/api/projects/" + state.projectId + "/tasks/import",
      { format: form.elements.format.value, content: form.elements.content.value });
    showMessage("task-message", "Imported " + result.created.join(", ") + ".", true);
    form.reset();
    await loadTasks();
  } catch (error) {
    showMessage("task-message", error.message, false);
  }
}

// --- runs ---------------------------------------------------------------------

async function loadRun() {
  const details = document.getElementById("run-details");
  const statePillNode = document.getElementById("run-state");
  if (!state.projectId) return;
  const runs = await api("/api/projects/" + state.projectId + "/runs");
  const latest = runs.runs[0];
  if (!latest) {
    state.run = null;
    statePillNode.replaceWith(Object.assign(statePill("no run"), { id: "run-state" }));
    details.replaceChildren(el("dt", "Status"), el("dd", "No run yet. Configure the project, add tasks, then start a run."));
    updateControls();
    return;
  }
  if (latest.id !== state.runId) {
    state.runId = latest.id;
    state.lastEventId = 0;
    document.getElementById("events").replaceChildren();
  }
  const run = await api("/api/runs/" + latest.id);
  state.run = run;
  statePillNode.replaceWith(Object.assign(statePill(run.state), { id: "run-state" }));
  const active = run.active_task
    ? run.active_task.key + " – " + run.active_task.title + " (" + run.active_task.status +
      ", attempt " + run.active_task.attempt + ")"
    : "–";
  const calls = run.running_calls.map((c) => c.role + " " + c.harness + " (" + (c.model || "default") +
    ") since " + c.started_at).join("; ");
  const entries = [
    ["Run", run.id + (run.finished_at ? " (finished " + when(run.finished_at) + ")" : "")],
    ["State", run.state + (run.control !== "none" ? " – requested: " + run.control : "")],
    ["Reason", run.state_reason || "–"],
    ["Mode", run.agent_mode],
    ["Active task", active],
    ["Running process", calls || "none"],
    ["Resume at", run.resume_at ? when(run.resume_at) : "–"],
    ["Base", run.base_branch + " @ " + short(run.base_sha) + " (unchanged)"],
    ["Integration", run.integration_branch + " @ " + short(run.integration_sha)],
    ["Completed tasks", run.tasks_completed],
    ["Started", when(run.started_at)],
    ["Next step", run.checkpoint ? run.checkpoint.next_action : "–"],
    ["Quota", "unknown (not measured)"],
  ];
  details.replaceChildren(...entries.flatMap(([k, v]) => [el("dt", k), el("dd", v)]));
  document.getElementById("report-download").href = "/api/runs/" + run.id + "/report?format=md";
  updateControls();
}

function updateControls() {
  const run = state.run;
  const open = run && !run.finished_at;
  const set = (id, enabled) => { document.getElementById(id).disabled = !enabled; };
  set("run-pause", open && ["running", "waiting_limit", "waiting_window"].includes(run.state));
  set("run-resume", open && ["paused", "stopped", "needs_user", "waiting_limit", "waiting_window"].includes(run.state));
  set("run-stop-after", open && run.state === "running");
  set("run-stop", open && run.state !== "stopped");
  set("run-close", open && !(run.state === "running" && run.active_task));
  document.querySelector("#run-form button[type=submit]").disabled = Boolean(open) || !state.projectId;
}

async function runAction(action) {
  if (!state.runId) return;
  if (action === "stop" && !window.confirm("Stop now? The running agent process is cancelled; the step is repeated on resume.")) return;
  if (action === "close" && !window.confirm("Close the run? An unfinished task becomes blocked (its branch is kept).")) return;
  try {
    await postJson("/api/runs/" + state.runId + "/" + action);
    showMessage("run-message", action + " requested.", true);
    await loadRun();
  } catch (error) {
    showMessage("run-message", error.message, false);
  }
}

async function startRun(event) {
  event.preventDefault();
  if (!state.projectId) return;
  const form = event.currentTarget;
  const limits = {};
  if (form.elements.window_start.value && form.elements.window_end.value) {
    limits.window_start = form.elements.window_start.value;
    limits.window_end = form.elements.window_end.value;
  }
  if (form.elements.max_tasks.value) limits.max_tasks = Number(form.elements.max_tasks.value);
  if (form.elements.max_duration_minutes.value) {
    limits.max_duration_minutes = Number(form.elements.max_duration_minutes.value);
  }
  try {
    const run = await postJson("/api/projects/" + state.projectId + "/runs", { limits });
    showMessage("run-message", "Run " + run.id + " started on " + run.integration_branch + ".", true);
    await loadRun();
  } catch (error) {
    showMessage("run-message", error.message, false);
  }
}

async function loadEvents() {
  if (!state.runId) return;
  const data = await api("/api/runs/" + state.runId + "/events?after=" + state.lastEventId);
  const list = document.getElementById("events");
  for (const event of data.events) {
    state.lastEventId = Math.max(state.lastEventId, event.id);
    const item = el("li");
    item.append(el("time", event.at ? berlin.format(new Date(event.at)) : "", "muted small"));
    item.append(el("span", event.type, "event-type"));
    item.append(el("span", event.message));
    list.prepend(item);
  }
  while (list.children.length > 300) list.lastChild.remove();
}

async function loadReviews() {
  const container = document.getElementById("reviews-list");
  if (!state.runId) {
    container.replaceChildren(el("p", "No run yet.", "empty"));
    return;
  }
  const data = await api("/api/runs/" + state.runId + "/reviews");
  if (data.reviews.length === 0 && data.tests.length === 0) {
    container.replaceChildren(el("p", "No reviews or test runs yet.", "empty"));
    return;
  }
  const list = el("div");
  for (const test of data.tests) {
    const line = el("p", null, "review-line");
    line.append(el("strong", test.task + " test "), statePill(test.status),
      el("span", " " + test.command_id + " on " + short(test.sha) + " (exit " + test.exit_code + ")", "mono"));
    list.append(line);
  }
  for (const review of data.reviews) {
    const box = el("div", null, "review");
    const title = el("p");
    title.append(el("strong", review.task + " attempt " + review.attempt + ": "), statePill(review.verdict),
      el("span", " by " + review.reviewer + " (requested " + (review.requested_model || "default") +
        ", observed " + (review.observed_model || "unknown") + ") on commit ", "muted"),
      el("code", review.sha));
    box.append(title, el("p", review.summary, "small"));
    if (review.findings.length) {
      const findings = el("ul");
      for (const f of review.findings) {
        const where = (f.file || "") + (f.line ? ":" + f.line : "");
        findings.append(el("li", "[" + f.severity + "] " + where + " " + f.title + " – " + f.explanation));
      }
      box.append(findings);
    }
    list.append(box);
  }
  container.replaceChildren(list);
}

async function showReport() {
  if (!state.runId) return;
  const view = document.getElementById("report-view");
  const response = await fetch("/api/runs/" + state.runId + "/report?format=md");
  view.textContent = await response.text();
  view.hidden = false;
}

// --- wiring ---------------------------------------------------------------------

async function selectProject() {
  state.projectId = document.getElementById("project-select").value;
  state.runId = "";
  state.lastEventId = 0;
  document.getElementById("events").replaceChildren();
  document.getElementById("report-view").hidden = true;
  await refresh();
  try {
    await loadSettings();
  } catch (error) {
    showMessage("settings-message", error.message, false);
  }
}

async function refresh() {
  try {
    await loadRun();
    await Promise.all([loadTasks(), loadEvents(), loadReviews(), loadScheduler()]);
  } catch (error) {
    showMessage("run-message", "Refresh failed: " + error.message, false);
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  document.getElementById("refresh-doctor").addEventListener("click", loadDoctor);
  document.getElementById("project-form").addEventListener("submit", registerProject);
  document.getElementById("project-select").addEventListener("change", selectProject);
  document.getElementById("settings-form").addEventListener("submit", saveSettings);
  document.getElementById("task-form").addEventListener("submit", addTask);
  document.getElementById("import-form").addEventListener("submit", importTasks);
  document.getElementById("run-form").addEventListener("submit", startRun);
  document.getElementById("run-pause").addEventListener("click", () => runAction("pause"));
  document.getElementById("run-resume").addEventListener("click", () => runAction("resume"));
  document.getElementById("run-stop-after").addEventListener("click", () => runAction("stop-after-current"));
  document.getElementById("run-stop").addEventListener("click", () => runAction("stop"));
  document.getElementById("run-close").addEventListener("click", () => runAction("close"));
  document.getElementById("report-load").addEventListener("click", showReport);
  loadHealth();
  loadConfig();
  loadDoctor();
  await loadProjects();
  await selectProject();
  setInterval(refresh, POLL_MS);
});
