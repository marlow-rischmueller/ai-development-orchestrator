// Provider / model / effort controls for one role (settings and planner panel).
// The provider is always the user's choice; "Automatisch" lets AIDO choose model and/or effort
// only inside that provider (see aido/engine/routing.py).

import { chip, el } from "./dom.js";

export const AUTO = "auto";
const LABELS = { "claude-code": "Claude Code", "codex-cli": "Codex CLI", ollama: "Ollama (lokal)" };
// Local models: no automatic choice (recommendations only), the effort is a profile.
const MANUAL_ONLY = new Set(["ollama"]);
const FALLBACK_EFFORTS = {
  "codex-cli": ["minimal", "low", "medium", "high", "xhigh", "max", "ultra"],
  "claude-code": ["low", "medium", "high", "xhigh", "max"],
  ollama: ["standard", "long", "reasoning"],
};

export function effortLabel(effort) {
  return { auto: "automatisch", minimal: "minimal", low: "niedrig (low)", medium: "mittel (medium)", high: "hoch (high)", xhigh: "sehr hoch (xhigh)", max: "maximal (max)", ultra: "ultra (delegiert, teuer)", standard: "Profil Standard (16k Kontext, ohne Denken)", long: "Profil Lang (32k Kontext, ohne Denken)", reasoning: "Profil Denken (32k Kontext, Modell-Sampling)" }[effort] || effort;
}

function harnessInfo(catalog, harness) {
  return (catalog?.harnesses || []).find((h) => h.harness === harness);
}

export function modelsFor(catalog, harness) {
  return harnessInfo(catalog, harness)?.models || [];
}

export function effortsFor(catalog, harness, modelId) {
  if (modelId === AUTO) {
    const all = new Set();
    for (const m of modelsFor(catalog, harness)) for (const e of m.efforts) all.add(e);
    return all.size ? FALLBACK_EFFORTS[harness].filter((e) => all.has(e)) : FALLBACK_EFFORTS[harness];
  }
  const option = modelsFor(catalog, harness).find((m) => m.id === modelId);
  return option ? option.efforts : FALLBACK_EFFORTS[harness];
}

// Plain-language description of a routing decision (aido.engine.routing.Decision.to_json()).
export function decisionText(d) {
  if (!d) return "";
  if (d.error) return d.error;
  const how = { manual: "fest eingestellt", auto: "automatisch gewählt", mixed: "teilweise automatisch", task: "Ausnahme dieser Aufgabe" }[d.selection] || d.selection;
  return `${LABELS[d.harness] || d.harness} (Ihre Anbieterwahl) · ${d.model} · Effort ${d.effort} · ${how}` + (d.level_label ? ` · Stufe ${d.level}: ${d.level_label}` : "");
}

export function decisionView(d) {
  if (!d) return null;
  return el("div", { class: "small routing" },
    el("p", { class: d.error ? "error" : "", text: decisionText(d) }),
    (d.reasons || []).length ? el("ul", { class: "muted" }, ...d.reasons.map((r) => el("li", { text: r }))) : null);
}

// Controls for `role` on a settings object; `set(key, value)` stores, `redraw()` re-renders.
export function roleControls(role, title, settings, set, catalog, redraw) {
  const harness = settings[`${role}_harness`];
  const harnessSelect = el("select", { "aria-label": `${title}: Anbieter`, on: { change: (e) => {
    set(`${role}_harness`, e.target.value);
    // A provider change keeps "automatisch"; fixed values must exist at the new provider.
    if (settings[`${role}_model`] !== AUTO || MANUAL_ONLY.has(e.target.value)) {
      const first = modelsFor(catalog, e.target.value).find((m) => m.runnable) || modelsFor(catalog, e.target.value)[0];
      if (first) set(`${role}_model`, first.id);
    }
    const efforts = effortsFor(catalog, e.target.value, settings[`${role}_model`]);
    if ((settings[`${role}_effort`] !== AUTO || MANUAL_ONLY.has(e.target.value)) && !efforts.includes(settings[`${role}_effort`])) set(`${role}_effort`, efforts.includes("high") ? "high" : efforts[0]);
    set(`${role}_auto_models`, []);
    set(`${role}_auto_max_effort`, "");
    redraw();
  } } });
  for (const id of ["claude-code", "codex-cli", "ollama"]) {
    const info = harnessInfo(catalog, id);
    if (id === "ollama" && !info && harness !== id) continue; // no local server configured
    const missing = info && !info.installed;
    const why = id === "ollama" ? "nicht erreichbar/konfiguriert" : "nicht installiert";
    harnessSelect.append(el("option", { value: id, selected: harness === id || undefined, disabled: (missing && harness !== id) || undefined }, missing ? `${LABELS[id]} (${why})` : LABELS[id]));
  }
  const manualOnly = MANUAL_ONLY.has(harness);
  const models = modelsFor(catalog, harness);
  const current = settings[`${role}_model`];
  const modelSelect = el("select", { "aria-label": `${title}: Modell`, on: { change: (e) => {
    set(`${role}_model`, e.target.value);
    const efforts = effortsFor(catalog, harness, e.target.value);
    if (settings[`${role}_effort`] !== AUTO && !efforts.includes(settings[`${role}_effort`])) set(`${role}_effort`, efforts.includes("high") ? "high" : efforts[efforts.length - 1]);
    redraw();
  } } },
  manualOnly ? null : el("option", { value: AUTO, selected: current === AUTO || undefined }, `Automatisch – AIDO wählt innerhalb ${LABELS[harness]}`));
  if (current !== AUTO && !models.some((m) => m.id === current)) modelSelect.append(el("option", { value: current, selected: true }, `${current} (unbekannt – bitte wählen)`));
  for (const option of models) {
    modelSelect.append(el("option", { value: option.id, selected: option.id === current || undefined },
      `${option.label}${option.runnable ? "" : " – " + option.status_label}`));
  }
  const effortSelect = el("select", { "aria-label": `${title}: Effort`, on: { change: (e) => { set(`${role}_effort`, e.target.value); redraw(); } } },
    manualOnly ? null : el("option", { value: AUTO, selected: settings[`${role}_effort`] === AUTO || undefined }, "Automatisch"));
  for (const effort of effortsFor(catalog, harness, current)) {
    effortSelect.append(el("option", { value: effort, selected: effort === settings[`${role}_effort`] || undefined }, effortLabel(effort)));
  }
  const selected = models.find((m) => m.id === current);
  const status = current === AUTO
    ? chip(`${models.filter((m) => m.runnable).length} Modell(e) verfügbar`, "neutral", "AIDO wählt nur unter Modellen, die die CLI für Ihr Konto meldet oder die erfolgreich getestet wurden.")
    : selected
      ? chip(selected.status_label, selected.runnable ? (selected.status === "verified" ? "success" : "neutral") : selected.status === "failed" ? "error" : "warning", selected.source + (selected.note ? " · " + selected.note : ""))
      : chip("unbekanntes Modell", "error");
  const auto = current === AUTO || settings[`${role}_effort`] === AUTO;
  const bounds = auto ? autoBounds(role, settings, set, models, harness, catalog) : null;
  return { harnessSelect, modelSelect, effortSelect, status, bounds, note: harnessInfo(catalog, harness)?.note || "" };
}

function autoBounds(role, settings, set, models, harness, catalog) {
  const allowed = settings[`${role}_auto_models`] || [];
  const runnable = models.filter((m) => m.runnable);
  const boxes = runnable.map((m) => el("label", { class: "checkbox" },
    el("input", { type: "checkbox", checked: (!allowed.length || allowed.includes(m.id)) || undefined, on: { change: (e) => {
      // Read the current value: several changes in a row must not overwrite each other.
      const now = settings[`${role}_auto_models`] || [];
      const base = now.length ? now : runnable.map((x) => x.id);
      const next = e.target.checked ? [...new Set([...base, m.id])] : base.filter((id) => id !== m.id);
      if (!next.length) {
        e.target.checked = true; // an empty list would mean "all models" again
        return;
      }
      set(`${role}_auto_models`, next.length === runnable.length ? [] : next);
    } } }), m.label));
  const maxSelect = el("select", { "aria-label": "Höchster automatischer Effort", on: { change: (e) => set(`${role}_auto_max_effort`, e.target.value) } },
    el("option", { value: "", selected: !settings[`${role}_auto_max_effort`] || undefined }, "keine Grenze (höchstens xhigh)"),
    ...effortsFor(catalog, harness, AUTO).filter((e) => !["max", "ultra"].includes(e)).map((e) => el("option", { value: e, selected: settings[`${role}_auto_max_effort`] === e || undefined }, effortLabel(e))));
  return el("details", { class: "small" }, el("summary", {}, "Grenzen der Automatik"),
    el("p", { class: "muted", text: "Die Automatik wählt nur unter den angehakten Modellen und nie über dem höchsten Effort. max/ultra wählt sie nie selbst." }),
    ...boxes, el("label", {}, "Höchster Effort", maxSelect));
}
