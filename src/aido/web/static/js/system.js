// System & Hilfe: first-start checklist, checks, configuration, power, quota, projects, glossary.

import { api, post } from "./api.js";
import { button, chip, clear, dateTime, el, kv, toast } from "./dom.js";
import { emitRefresh, remember, state } from "./state.js";
import { stopUpdatePolling, updateCard } from "./update.js";

let root = null;

const GLOSSARY = [
  ["Orchestrator", "Der Teil von AIDO, der die Arbeit steuert: wählt die nächste bereite Aufgabe, startet Worker und Reviewer, wertet Tests und Reviews aus und übernimmt geprüfte Ergebnisse. Er arbeitet regelbasiert und verbraucht kein KI-Kontingent."],
  ["Worker", "Der Agent, der eine Aufgabe umsetzt (Code und Tests). Er arbeitet in einem eigenen Arbeitsverzeichnis auf einem eigenen Branch."],
  ["Reviewer", "Der Agent, der den fertigen Commit unabhängig und nur lesend prüft. Seine Freigabe gilt nur für genau diesen Commit."],
  ["Planer", "Optionaler Agent, der aus einer Beschreibung einen Aufgabenplan vorschlägt. Nichts wird ohne Ihre Bestätigung angelegt."],
  ["Modell und Effort", "Das Modell ist die KI-Variante (z. B. sonnet, opus, gpt-6.1-sol), Effort die Denktiefe. Höherer Effort ist gründlicher, verbraucht aber mehr Kontingent; ein gründlicher erster Versuch spart oft teure Korrekturen."],
  ["Qualitätssperre (Gate)", "Eine Aufgabe gilt erst als fertig, wenn für denselben Commit die Tests bestanden und der Reviewer ihn freigegeben hat. Ein altes Review gilt nie für einen neuen Commit."],
  ["Korrekturrunde", "Findet der Review oder ein Test Probleme, sammelt AIDO alle Punkte zu einem Auftrag. Nach höchstens 2 (einstellbar 0–3) Runden entscheiden Sie."],
  ["Branches", "aido/task/… gehört einer Aufgabe, aido/integration/… sammelt alle geprüften Aufgaben eines Runs. Der Basis-Branch (z. B. main) ändert sich nur, wenn Sie es bestätigen oder ausdrücklich automatisch erlauben."],
  ["Pull Request (PR)", "Eine Anfrage auf GitHub, Änderungen zu übernehmen. AIDO erstellt in dieser Version keine PRs und pusht nichts; das interne Review ersetzt keine GitHub-Freigabe."],
  ["Übernahme-Modi", "„Nur Integrationsbranch“: Sie entscheiden über die Übernahme. „Automatisch in Zielbranch“: am Run-Ende per Fast-Forward, für main nur mit zusätzlicher Erlaubnis."],
  ["Sandbox", "Isolierte Ausführung von Projektcode: kein Netzwerk, keine persönlichen Dateien, Schreiben nur im Arbeitsverzeichnis. AIDO weist das vor jedem Run mit Proben nach."],
  ["Kosten und Kontingent", "AIDO nutzt nur Ihre Claude-Pro- und ChatGPT-Plus-Anmeldungen. Keine API-Schlüssel, keine Zusatzkosten. Claude meldet seine Kontingentfenster selbst; Codex nicht – das wird als „nicht verfügbar“ angezeigt."],
];

export function render(view) {
  root = { body: el("div") };
  clear(view, el("div", { class: "toolbar" }, el("h1", { text: "System & Hilfe" })), root.body);
  return load();
}

export function leave() {
  root = null;
  stopUpdatePolling();
}

export async function refresh() {}

async function load() {
  const [doctor, config, power, quota, sandbox, scheduler, projects] = await Promise.all([
    api("/api/doctor"), api("/api/config"), api("/api/power"), api(quotaUrl("/api/quota")), api("/api/sandbox"),
    api("/api/scheduler"), api("/api/projects"),
  ]);
  const ollama = await api("/api/ollama/status").catch(() => null);
  let settings = null;
  let tasks = [];
  if (state.projectId) {
    [settings, { tasks }] = await Promise.all([
      api(`/api/projects/${state.projectId}/settings`).catch(() => null),
      api(`/api/projects/${state.projectId}/tasks`).catch(() => ({ tasks: [] })),
    ]);
  }
  if (!root) return;
  clear(root.body,
    checklist({ doctor, config, sandbox, projects, settings, tasks }),
    updateCard(),
    projectCard(projects),
    el("div", { class: "grid-2" }, doctorCard(doctor), statusCard({ config, power, quota, scheduler })),
    ollamaCard(ollama),
    glossaryCard());
}

function checklist({ doctor, config, sandbox, projects, settings, tasks }) {
  const s = settings?.settings;
  const steps = [
    ["Systemprüfung", doctor.result !== "error", doctor.result === "error" ? "Erforderliche Programme fehlen (siehe unten)." : "Python, Git und die Agenten-CLIs gefunden."],
    ["Projekt registriert", projects.projects.length > 0, projects.projects.length ? `${projects.projects.length} Projekt(e)` : "Unten ein Git-Projekt registrieren."],
    ["Echte Agenten erlaubt", !s || s.agent_mode === "mock" || config.allow_real_agent_calls, s?.agent_mode === "real" && !config.allow_real_agent_calls ? "In config.yaml allow_real_agent_calls: true setzen und neu starten." : "Mock-Modus braucht nichts; echte Agenten nutzen Ihre Abo-Anmeldungen."],
    ["Testbefehl gewählt", Boolean(s?.test_command_id), s?.test_command_id ? s.test_command_id : "Unter Einstellungen einen Testbefehl wählen."],
    ["Sicherheit", s ? (s.isolation === "none" ? s.trusted_local_code : Boolean(sandbox.latest?.ok)) : false,
      !s ? "–" : s.isolation === "none" ? "Ohne Isolation (nur vertrauenswürdige Projekte)." : sandbox.latest ? sandbox.latest.summary : "Wird beim ersten Run-Start geprüft (oder unter Einstellungen jetzt)."],
    ["Aufgaben vorhanden", tasks.length > 0, tasks.length ? `${tasks.length} Aufgabe(n)` : "Im Board anlegen, importieren oder planen lassen."],
  ];
  return el("section", { class: "card" }, el("h2", { text: "Erste Schritte" }),
    el("ol", { class: "checklist" }, ...steps.map(([label, ok, detail]) => el("li", { class: ok ? "done" : "todo" },
      chip(ok ? "erledigt" : "offen", ok ? "success" : "warning"), el("strong", { text: ` ${label}` }), el("span", { class: "muted small", text: ` – ${detail}` })))),
    el("p", { class: "muted small", text: "Danach: Übersicht → „Run starten“. AIDO arbeitet die Aufgaben selbstständig ab und meldet sich unter „Meine Aufmerksamkeit erforderlich“, wenn Sie gebraucht werden." }));
}

function projectCard(projects) {
  const path = el("input", { type: "text", required: true, maxlength: 4096, placeholder: "C:\\Users\\Sie\\code\\mein-projekt" });
  const name = el("input", { type: "text", maxlength: 100, placeholder: "optional" });
  const form = el("form", { class: "row wrap", autocomplete: "off" },
    el("label", { class: "grow" }, "Ordner eines Git-Projekts (Hauptverzeichnis)", path), el("label", {}, "Anzeigename", name),
    el("button", { type: "submit", class: "primary" }, "Registrieren"));
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      const project = await post("/api/projects", name.value.trim() ? { path: path.value, name: name.value.trim() } : { path: path.value });
      state.projectId = project.id;
      remember();
      toast(`${project.name} registriert. AIDO verändert das Repository nur auf eigenen aido/*-Branches.`, "success");
      emitRefresh();
      location.hash = "#einstellungen";
    } catch (error) {
      toast(error.message, "error");
    }
  });
  return el("section", { class: "card" }, el("h2", { text: "Projekte" }),
    projects.projects.length ? el("ul", { class: "plain" }, ...projects.projects.map((p) => el("li", {}, el("strong", { text: p.name }), el("span", { class: "muted small mono", text: ` ${p.local_path}` })))) : el("p", { class: "muted", text: "Noch kein Projekt." }),
    form);
}

function doctorCard(doctor) {
  const tone = { ok: "success", warning: "warning", missing: "warning", error: "error" };
  return el("section", { class: "card" }, el("h2", { text: "Systemprüfung" }),
    el("table", { class: "table small" }, el("tbody", {}, ...doctor.checks.map((c) => el("tr", {},
      el("td", { text: c.name + (c.required ? "" : " (optional)") }), el("td", {}, chip(c.status, tone[c.status] || "neutral")),
      el("td", { text: c.version || "–" }), el("td", { class: "muted", text: c.detail || "" }))))),
    el("p", { class: "muted small", text: "Es werden nur Versionsabfragen ausgeführt, keine Modellaufrufe." }),
    button("Erneut prüfen", () => load(), "ghost small"));
}

function statusCard({ config, power, quota, scheduler }) {
  return el("section", { class: "card" }, el("h2", { text: "Konfiguration und Zustand" }),
    kv([
      ["Server", `${config.host}:${config.port} (nur lokal)`],
      ["Echte Agentenaufrufe", config.allow_real_agent_calls ? "erlaubt" : "aus"],
      ["Konfigurationsdatei", config.config_file + (config.config_file_found ? "" : " (nicht vorhanden – Standardwerte)")],
      ["Datenverzeichnis", config.data_dir],
      ["Scheduler", scheduler.holds_lease ? "aktiv in diesem Prozess" : scheduler.lease_owner ? "aktiv in anderem Prozess" : "läuft nicht"],
      ["Wach halten", scheduler.keep_awake ? "aktiv (Run läuft)" : "bei aktivem Run"],
      ["Energiesparen", power.supported ? (power.warning || "Rechner geht im Netzbetrieb nicht automatisch schlafen.") : power.note],
    ]),
    quotaBlock(quota));
}

const WINDOW_LABELS = { five_hour: "5-Stunden-Fenster", seven_day: "Wochenfenster" };

function quotaUrl(path) {
  return state.projectId ? `${path}?project_id=${encodeURIComponent(state.projectId)}` : path;
}

function quotaBlock(quota) {
  const box = el("div", {});
  const render = (data) => clear(box, el("h3", { text: "Kontingent" }),
    ...[["claude-code", "Claude"], ["codex-cli", "Codex"]].map(([key, label]) => {
      const q = data[key];
      const windows = Object.entries(q.snapshot?.windows || {}).map(([name, w]) => el("li", {
        text: `${WINDOW_LABELS[name] || name}: ${typeof w.utilization === "number" ? Math.round(w.utilization * 100) + " % genutzt" : "nicht verfügbar"}, Reset ${dateTime(w.resets_at)}`,
      }));
      const pause = q.pause ? el("p", { class: "small warning", text: `Vorsorgliche Pause aktiv: ${WINDOW_LABELS[q.pause.window] || q.pause.window} ≥ ${q.threshold} % – neue Aufrufe ab ${dateTime(q.pause.resume_at)}.` }) : null;
      return el("div", {}, el("p", { class: "small", text: `${label}: ${q.note} · Pause ab ${q.threshold} %` }),
        windows.length ? el("ul", { class: "small" }, ...windows) : null, pause);
    }),
    button("Codex-Stand jetzt abfragen", async () => {
      try {
        render(await post(quotaUrl("/api/quota/refresh"), {}));
      } catch (err) {
        toast(err.message, "error");
      }
    }, "ghost small"),
    el("p", { class: "muted small", text: "Werte stammen ausschließlich von den CLIs selbst; die Abfrage bei Codex verbraucht kein Kontingent. Claude meldet seinen Stand nur bei einem echten Aufruf." }));
  render(quota);
  return box;
}

function glossaryCard() {
  return el("section", { class: "card" }, el("h2", { text: "Begriffe kurz erklärt" }),
    el("dl", { class: "glossary" }, ...GLOSSARY.flatMap(([term, text]) => [el("dt", { text: term }), el("dd", { text })])));
}

// Local models (Ollama): server, inventory, GPU residency as reported, imported assessments.
const ROLE_DE = { planner: "Planer", worker: "Worker", reviewer: "Reviewer" };
const STAGE_DE = { easy: "einfach", medium: "mittel", hard: "schwer" };

function ollamaCard(data) {
  if (!data || !data.server || !data.server.configured) {
    return el("section", { class: "card" }, el("h2", { text: "Lokale Modelle (Ollama)" }),
      el("p", { class: "muted", text: "Nicht konfiguriert. Endpunkt nur in config.yaml (ollama.endpoint) – siehe docs/ollama/RUNBOOK.md." }));
  }
  const srv = data.server;
  const head = el("div", { class: "row wrap" },
    chip(srv.reachable ? "erreichbar" : "nicht erreichbar", srv.reachable ? "success" : "error", srv.error || ""),
    el("span", { class: "small", text: `${srv.endpoint} · Version ${srv.version || "unbekannt"}${srv.response_ms != null ? ` · ${srv.response_ms} ms` : ""}` }),
    button("Verbindung prüfen", async () => { await api("/api/ollama/status?fresh=true"); load(); }, "small ghost"));
  const warn = srv.plain_http ? el("p", { class: "small warn-box", text: "Unverschlüsselt (HTTP) im Heimnetz: Projektcode geht im Klartext zum Ollama-PC. Firewall des Ollama-PCs auf diesen Rechner beschränken, keine Portfreigabe im Router." }) : null;
  const models = el("table", { class: "small" },
    el("tr", {}, ...["Modell", "Größe", "Quant.", "Digest", "Fähigkeiten", "Kontext"].map((h) => el("th", { text: h }))),
    ...(srv.models || []).map((m) => el("tr", {},
      el("td", { text: m.name + (m.cloud ? " (Cloud – nicht wählbar)" : "") }), el("td", { text: m.parameters || "?" }),
      el("td", { text: m.quantization || "?" }), el("td", { text: (m.digest || "").slice(0, 12) }),
      el("td", { text: (m.capabilities || []).join(", ") }), el("td", { text: m.context_length ?? "unbekannt" }))));
  const loaded = (srv.loaded || []).length
    ? el("ul", { class: "small" }, ...srv.loaded.map((m) => el("li", { text: `${m.name} · Kontext ${m.context_length ?? "?"} · ${m.residency} · bis ${dateTime(m.expires_at)}` })))
    : el("p", { class: "muted small", text: "Kein Modell geladen." });
  const rows = data.assessments || [];
  const assessed = rows.length
    ? el("table", { class: "small" },
      el("tr", {}, ...["Modellversion", "Rolle", "Stufe", "Profil", "Status", "Fälle", "Bewertungen", "Median s"].map((h) => el("th", { text: h }))),
      ...rows.map((a) => el("tr", {},
        el("td", { text: a.model_version.replace(/@(.{12}).*$/, "@$1…") }), el("td", { text: ROLE_DE[a.role] || a.role }),
        el("td", { text: STAGE_DE[a.difficulty] || a.difficulty }), el("td", { text: a.profile || "?" }),
        el("td", {}, chip(a.status, a.status === "PASS" ? "success" : a.status === "FAIL" ? "error" : "warning", a.confidence || "")),
        el("td", { text: String(a.cases) }),
        el("td", { text: Object.entries(a.evaluations || {}).filter(([, v]) => v).map(([k]) => k).join(", ") || "keine" }),
        el("td", { text: a.median_wall_seconds ?? "unbekannt" }))))
    : el("p", { class: "muted small", text: "Noch keine Eignungsnachweise importiert (aido ollama import-assessments). Ohne Nachweis gibt es nur manuelle Wahl und keine bindenden lokalen Reviews." });
  return el("section", { class: "card" }, el("h2", { text: "Lokale Modelle (Ollama)" }), head, warn,
    el("h3", { text: "Installierte Modelle" }), models,
    el("h3", { text: "Geladen (GPU laut Server)" }), loaded,
    el("h3", { text: "Eignung aus Benchmarks (Einzelmessungen – Konfidenz beachten)" }), assessed,
    el("p", { class: "muted small", text: `Profile: ${Object.entries(data.profiles || {}).map(([k, v]) => `${k} = ${v.num_ctx} Kontext${v.think ? ", Denken an" : ""}`).join(" · ")}. Wartezeit bei ausgeschaltetem Server: ${data.max_wait_minutes ? data.max_wait_minutes + " min" : "unbegrenzt"}, danach Rückfrage.` }));
}
