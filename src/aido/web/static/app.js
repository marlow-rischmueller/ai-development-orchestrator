// AIDO dashboard. All server data is rendered with textContent, never parsed as
// HTML, because project names, paths and tool output are untrusted.
"use strict";

const STATUS_LABELS = { ok: "OK", warning: "warning", missing: "missing", error: "error" };

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = String(text);
  if (className) node.className = className;
  return node;
}

function pill(status) {
  const known = Object.hasOwn(STATUS_LABELS, status);
  return el("span", known ? STATUS_LABELS[status] : "unknown", "pill pill-" + (known ? status : "unknown"));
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
    const detail = body && typeof body.detail === "string" ? body.detail : "request failed";
    throw new Error(detail + " (HTTP " + response.status + ")");
  }
  return body;
}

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

async function loadProjects() {
  const container = document.getElementById("projects-list");
  try {
    const data = await api("/api/projects");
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
    const project = await api("/api/projects", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(name ? { path, name } : { path }),
    });
    message.className = "message ok";
    message.textContent = "Registered " + project.name + ".";
    form.reset();
    await loadProjects();
  } catch (error) {
    message.className = "message error";
    message.textContent = error.message;
  } finally {
    submit.disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("refresh-doctor").addEventListener("click", loadDoctor);
  document.getElementById("project-form").addEventListener("submit", registerProject);
  loadHealth();
  loadConfig();
  loadProjects();
  loadDoctor();
});
