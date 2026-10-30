// Einstellungen: roles and models, security level, tests, correction rounds, Git completion.

import { api, patch, post } from "./api.js";
import { button, chip, clear, confirmDialog, dateTime, el, help, toast } from "./dom.js";
import { AUTO, decisionView, effortLabel, effortsFor as effortsOf, roleControls } from "./modelchoice.js";
import { emitRefresh, state } from "./state.js";

let root = null;
let model = null; // {version, settings}
let catalog = null;
let commands = [];
let profiles = {};
let sandbox = null;
let repoRules = null; // {repository_files, ...} from /rules
let rulesCheck = null; // last preview of the draft
let routing = null; // {preview, stats, rules, thresholds, levels} from /routing
let dirty = false;

const ROLE_INFO = {
  worker: ["Worker (setzt um)", "Schreibt den Code und die Tests einer Aufgabe – nur in deren eigenem Arbeitsverzeichnis."],
  reviewer: ["Reviewer (prüft)", "Prüft den fertigen Commit unabhängig, nur lesend, in einer frischen Sitzung. Findet er Probleme, folgt eine gesammelte Korrektur."],
  planner: ["Planer (plant)", "Wird nur auf Wunsch unter „Planen“ aufgerufen und schlägt Aufgaben vor."],
};

export function render(view) {
  root = { body: el("div") };
  dirty = false;
  clear(view, el("div", { class: "toolbar" }, el("h1", { text: "Einstellungen" })), root.body);
  return load();
}

export function leave() {
  root = null;
}

export async function refresh() {
  // Settings are not polled; reloading would discard unsaved edits.
}

async function load() {
  if (!state.projectId) {
    clear(root.body, el("p", { text: "Bitte zuerst ein Projekt wählen." }));
    return;
  }
  [model, catalog, { commands }, { profiles }, sandbox, repoRules] = await Promise.all([
    api(`/api/projects/${state.projectId}/settings`),
    api("/api/catalog"),
    api("/api/test-commands"),
    api("/api/profiles"),
    api("/api/sandbox"),
    api(`/api/projects/${state.projectId}/rules`),
  ]);
  rulesCheck = null;
  routing = await api(`/api/projects/${state.projectId}/routing`).catch(() => null);
  if (!root) return;
  state.catalog = catalog;
  draw();
}

function s() {
  return model.settings;
}

function set(key, value) {
  s()[key] = value;
  dirty = true;
}

function draw() {
  if (!root) return;
  const saveBar = el("div", { class: "save-bar" },
    button("Speichern", save, "primary"),
    el("span", { class: "muted small", text: `Gespeicherter Stand: Version ${model.version}. Änderungen gelten für den nächsten Run.` }),
    el("p", { id: "settings-errors", class: "error", role: "alert" }));
  clear(root.body,
    profileCard(),
    modeCard(),
    el("section", { class: "card" }, el("h2", { text: "Rollen und Modelle" }),
      el("p", { class: "muted small", text: "Den Anbieter (Claude Code oder Codex) legen Sie für jede Rolle selbst fest – AIDO wechselt ihn nie von sich aus, auch nicht bei Limits oder Fehlern. Modell und Effort können Sie fest einstellen oder „Automatisch“ wählen: Dann wählt AIDO innerhalb dieses Anbieters passend zu Umfang und Risiko der Aufgabe, zum Kontingent und zu den bisherigen Ergebnissen. Auswählbar sind nur Modelle, die die installierte CLI für Ihr Konto meldet oder die AIDO erfolgreich getestet hat." }),
      el("div", { class: "roles" }, ...["worker", "reviewer", "planner"].map(roleCard)),
      independenceNote()),
    learningCard(),
    rulesCard(),
    securityCard(),
    workflowCard(),
    gitCard(),
    saveBar);
}

function profileCard() {
  const buttons = Object.entries(profiles).map(([id, profile]) => el("article", { class: "profile" },
    el("h3", { text: profile.label }), el("p", { class: "small", text: profile.explain }),
    button("Übernehmen", () => {
      for (const [key, value] of Object.entries(profile.settings)) {
        // Local models keep the user's own model and profile choice (no automatic choice).
        if ((key.endsWith("_model") || key.endsWith("_effort")) && s()[`${key.split("_")[0]}_harness`] === "ollama") continue;
        if (key.endsWith("_effort")) {
          const role = key.split("_")[0];
          const allowed = effortsFor(s()[`${role}_harness`], s()[`${role}_model`]);
          s()[key] = value === AUTO || allowed.includes(value) ? value : allowed[allowed.length - 1] || s()[key];
        } else if (key.endsWith("_model") && value !== AUTO && s()[`${key.split("_")[0]}_harness`] !== "claude-code") {
          continue;
        } else {
          s()[key] = value;
        }
      }
      dirty = true;
      draw();
      toast(`Profil „${profile.label}“ übernommen – bitte speichern.`, "info");
    }, "small")));
  return el("section", { class: "card" }, el("h2", { text: "Verbrauchsprofil" }),
    el("p", { class: "muted small", text: "Ein Profil setzt Modell, Effort und Korrekturrunden auf sinnvolle Werte. Sie können danach alles einzeln anpassen." }),
    el("div", { class: "profiles" }, ...buttons));
}

function modeCard() {
  const select = el("select", { on: { change: (e) => { set("agent_mode", e.target.value); draw(); } } },
    el("option", { value: "mock", selected: s().agent_mode === "mock" || undefined }, "Mock – Ablauf testen, kein Kontingent"),
    el("option", { value: "real", selected: s().agent_mode === "real" || undefined }, "Echte Agenten – Claude Code / Codex mit Ihren Abo-Anmeldungen"));
  return el("section", { class: "card" }, el("h2", { text: "Agentenmodus" }), el("label", {}, "Modus", select),
    help("Im Mock-Modus arbeiten nachgebaute Agenten ohne KI – ideal, um Abläufe und Oberfläche ohne Verbrauch auszuprobieren. Echte Agenten nutzen ausschließlich Ihre bestehenden Claude-Pro- und ChatGPT-Plus-Anmeldungen; ist ein API-Schlüssel gesetzt, sperrt AIDO echte Runs."));
}

function harnessInfo(harness) {
  return (catalog.harnesses || []).find((h) => h.harness === harness);
}

function effortsFor(harness, modelId) {
  return effortsOf(catalog, harness, modelId);
}

function roleCard(role) {
  const [title, explain] = ROLE_INFO[role];
  const harness = s()[`${role}_harness`];
  const controls = roleControls(role, title, s(), set, catalog, draw);
  const current = s()[`${role}_model`];
  const check = harness !== "ollama" && current !== AUTO && s()[`${role}_effort`] !== AUTO
    ? button("Verfügbarkeit testen", () => checkModel(harness, current, s()[`${role}_effort`]), "small ghost",
      { title: "Macht einen sehr kleinen echten Aufruf (wenige Tokens Ihres Kontingents)." })
    : null;
  const preview = routing?.preview?.[role];
  return el("article", { class: "role" }, el("h3", { text: title }), el("p", { class: "muted small", text: explain }),
    el("label", {}, "Anbieter (Ihre Entscheidung)", controls.harnessSelect), el("label", {}, "Modell", controls.modelSelect), el("p", { class: "small" }, controls.status),
    el("label", {}, "Effort", controls.effortSelect),
    controls.bounds,
    preview && !dirty ? el("details", { class: "small" }, el("summary", {}, "Was AIDO für eine typische Aufgabe jetzt wählen würde"), decisionView(preview)) : null,
    el("p", { class: "muted small", text: controls.note }),
    role === "worker" && harness === "codex-cli" && s().isolation === "sandbox"
      ? el("p", { class: "warn small", text: "Codex als Worker ist mit der Sandbox nicht möglich: Codex 0.164 kann das Lesen persönlicher Dateien nicht sperren. Claude als Worker wählen oder für ein vertrauenswürdiges Projekt „Ohne Isolation“." })
      : null,
    role !== "worker" && harness === "codex-cli" && s().isolation === "sandbox"
      ? el("p", { class: "muted small", text: "Mit Sandbox arbeitet Codex hier ohne Shell (führt nichts aus); AIDO gibt ihm die nötigen Dateiinhalte mit." })
      : null,
    s().agent_mode === "real" ? check : null);
}

const ROLE_NAMES = { worker: "Worker", reviewer: "Reviewer", planner: "Planer" };
const CLASS_NAMES = { simple: "klein", standard: "mittel", complex: "groß", normal: "normal", sensitive: "sensibel" };

function className(taskClass) {
  const [size, risk] = (taskClass || "").split("/");
  return `${CLASS_NAMES[size] || size}, ${CLASS_NAMES[risk] || risk}`;
}

function learningCard() {
  const toggle = el("label", { class: "checkbox" },
    el("input", { type: "checkbox", checked: s().routing_learning || undefined, on: { change: (e) => set("routing_learning", e.target.checked) } }),
    el("span", {}, "Aus Ergebnissen lernen", el("span", { class: "muted small", text: " Ergebnisse werden immer gemessen; ausgeschaltet ändert AIDO keine Regeln." })));
  const t = routing?.thresholds;
  const rules = routing?.rules || [];
  const stats = routing?.stats || [];
  const reset = async (ruleId) => {
    try {
      const result = await post("/api/routing/reset", { project_id: state.projectId, rule_id: ruleId });
      toast(`${result.reset} Regel(n) zurückgesetzt.`, "success");
      routing = await api(`/api/projects/${state.projectId}/routing`);
      draw();
    } catch (error) {
      toast(error.message, "error");
    }
  };
  const ruleRows = rules.slice(0, 30).map((r) => el("tr", {},
    el("td", { text: dateTime(r.created_at) }),
    el("td", { text: `${ROLE_NAMES[r.role] || r.role} · ${r.harness === "codex-cli" ? "Codex" : "Claude"} · ${className(r.task_class)}` }),
    el("td", { text: (r.delta > 0 ? "+" : "") + r.delta }),
    el("td", { text: r.reason }),
    el("td", {}, chip({ active: "aktiv", superseded: "ersetzt", disabled: "deaktiviert", reset: "zurückgesetzt" }[r.status] || r.status, r.status === "active" ? "success" : "neutral")),
    el("td", {}, r.status === "active" && r.delta !== 0 ? button("Zurücksetzen", () => reset(r.id), "small ghost") : null)));
  const statRows = stats.map((x) => el("tr", {},
    el("td", { text: `${ROLE_NAMES[x.role] || x.role} · ${x.harness === "codex-cli" ? "Codex" : "Claude"}` }),
    el("td", { text: className(x.task_class) }),
    el("td", { text: x.level_label ? `${x.level}: ${x.level_label}` : "–" }),
    el("td", { text: String(x.samples) }),
    el("td", { text: `${Math.round(x.first_pass_rate * 100)} %` }),
    el("td", { text: String(x.avg_rounds) }),
    el("td", { text: x.tokens_per_task != null ? x.tokens_per_task.toLocaleString("de-DE") : "nicht gemeldet" }),
    el("td", { class: "small", text: x.models.join(", ") })));
  return el("section", { class: "card" }, el("h2", { text: "Lernende Modellwahl" }),
    el("p", { class: "muted small", text: t ? `Nach jeder abgeschlossenen oder an den Korrekturrunden gescheiterten Aufgabe zählt AIDO, ob sie beim ersten Review bestanden hat. Brauchten mindestens ${t.min_raise} Aufgaben einer Art auf einer Stufe auffällig oft Korrekturen (untere 95-%-Grenze ≥ ${Math.round(t.raise_bound * 100)} %), wählt AIDO künftig eine Stufe stärker; bestanden mindestens ${t.min_lower} nicht-sensible Aufgaben zuverlässig ohne Korrektur (≥ ${Math.round(t.lower_bound * 100)} %), eine Stufe sparsamer. Höchstens ±${t.max_offset} Stufen; Reviews sensibler Aufgaben nie unter die Mindeststufe; Reviewer und Planer werden nicht durch Lernen abgesenkt. Gilt nur für „Automatisch“.` : "" }),
    toggle,
    el("h3", { text: "Regeländerungen" }),
    ruleRows.length ? el("table", { class: "table small" }, el("thead", {}, el("tr", {}, ...["Wann", "Bereich", "Stufen", "Grund", "Status", ""].map((h) => el("th", { text: h })))), el("tbody", {}, ...ruleRows))
      : el("p", { class: "muted small", text: "Noch keine Regeländerung – dafür fehlen bisher genügend vergleichbare Ergebnisse." }),
    rules.some((r) => r.status === "active" && r.delta !== 0) ? button("Alle gelernten Regeln zurücksetzen", () => reset(null), "small ghost") : null,
    el("h3", { text: "Bisherige Ergebnisse je Aufgabenart und Stufe" }),
    statRows.length ? el("table", { class: "table small" }, el("thead", {}, el("tr", {}, ...["Rolle", "Aufgabenart", "Stufe", "Anzahl", "ohne Korrektur", "Ø Runden", "Tokens je erledigter Aufgabe", "Modelle"].map((h) => el("th", { text: h })))), el("tbody", {}, ...statRows))
      : el("p", { class: "muted small", text: "Noch keine abgeschlossenen Aufgaben gemessen." }));
}

async function checkModel(harness, modelId, effort) {
  const ok = await confirmDialog({ title: `${modelId} testen?`, body: ["AIDO schickt eine Ein-Wort-Anfrage an das Modell. Das verbraucht einen sehr kleinen Teil Ihres Abo-Kontingents (keine API-Kosten)."], confirm: "Testen" });
  if (!ok) return;
  try {
    toast("Test läuft …", "info");
    const result = await post("/api/catalog/check", { harness, model: modelId, effort });
    toast(result.result.ok ? `${modelId} ist verfügbar${result.result.observed ? " (" + result.result.observed + ")" : ""}.` : `${modelId}: ${result.result.detail}`, result.result.ok ? "success" : "error");
    catalog = await api("/api/catalog");
    draw();
  } catch (error) {
    toast(error.message, "error");
  }
}

function independenceNote() {
  if (s().agent_mode !== "real") return null;
  if (s().worker_harness === s().reviewer_harness) {
    return el("p", { class: "warn", text: "Worker und Reviewer nutzen denselben Anbieter. Das Review läuft in einer eigenen, frischen Sitzung ohne Zugriff auf die Worker-Unterhaltung – die Unabhängigkeit ist aber geringer als mit zwei Anbietern und wird im Bericht so ausgewiesen." });
  }
  return el("p", { class: "ok small", text: "Worker und Reviewer stammen von verschiedenen Anbietern – höchste Unabhängigkeit." });
}

function rulesCard() {
  const roles = s().project_rules_roles || [];
  const area = el("textarea", { rows: 8, maxlength: 8000, "aria-label": "Projektregeln für Agenten",
    placeholder: "z. B.\n- Python 3.13, pathlib statt os.path, typisierte Funktionen\n- Neue Funktionen immer mit Tests im Mock-Modus\n- Keine neuen Abhängigkeiten ohne Begründung",
    on: { input: (e) => { set("project_rules", e.target.value); rulesCheck = null; } } });
  area.value = s().project_rules || "";
  const roleBox = (role, label) => el("label", { class: "checkbox" },
    el("input", { type: "checkbox", checked: roles.includes(role) || undefined, on: { change: (e) => {
      const rest = (s().project_rules_roles || []).filter((r) => r !== role);
      set("project_rules_roles", e.target.checked ? [...rest, role] : rest);
      rulesCheck = null;
    } } }), label);
  const check = button("Regeln prüfen (Vorschau)", async () => {
    try {
      rulesCheck = await post(`/api/projects/${state.projectId}/rules/preview`, { rules: s().project_rules || "", roles: s().project_rules_roles || [] });
      draw();
    } catch (error) {
      toast(error.message, "error");
    }
  }, "small ghost");
  const files = (repoRules?.repository_files || []).map((f) => el("details", { class: "small" },
    el("summary", {}, `${f.path} (${Math.round(f.size / 1024)} KB) – nur zur Analyse eingelesen, nicht freigegeben`),
    el("pre", { class: "log", text: f.excerpt + (f.truncated ? "\n… (gekürzt)" : "") }),
    button("Text in die Regeln übernehmen (danach prüfen und speichern)", () => {
      set("project_rules", ((s().project_rules || "") + "\n" + f.excerpt).trim().slice(0, 8000));
      rulesCheck = null;
      draw();
    }, "small ghost")));
  const preview = rulesCheck ? el("div", {},
    rulesCheck.warnings.length
      ? el("div", { class: "warn small" }, el("p", { text: "Diese Zeilen können AIDOs feste Regeln nicht aufheben – der Agent wird angewiesen, sie in diesem Punkt nicht zu befolgen:" }),
        el("ul", {}, ...rulesCheck.warnings.map((w) => el("li", { text: `Zeile ${w.line}: „${w.text}“ – ${w.message}` }))))
      : el("p", { class: "ok small", text: "Keine Konflikte mit AIDOs festen Regeln gefunden." }),
    ...["worker", "reviewer", "planner"].map((role) => el("details", { class: "small" },
      el("summary", {}, `So erhält es der ${ROLE_INFO[role][0]}`),
      el("pre", { class: "log", text: rulesCheck.sections[role] || "(keine Projektregeln für diese Rolle)" })))) : null;
  return el("section", { class: "card" }, el("h2", { text: "Projektregeln für Agenten" }),
    el("p", { class: "muted small", text: "Nur dieser Text wird den Agenten als verbindliche Projektvorgabe mitgegeben – gespeichert in AIDO, nicht im Repository, und mit jedem Run eingefroren. Dateien wie CLAUDE.md im Projekt werden nicht automatisch übernommen; sie stehen unten nur zur Ansicht. AIDOs eigene Regeln (Arbeitsverzeichnis, kein Git, kein Netzwerk, nur freigegebene Tests, Sandbox) haben immer Vorrang." }),
    area,
    el("div", { class: "row wrap" }, el("span", { class: "small", text: "Gilt für:" }), roleBox("worker", "Worker"), roleBox("reviewer", "Reviewer"), roleBox("planner", "Planer")),
    check, preview,
    files.length ? el("h3", { text: "Im Repository gefunden (nur Analyse)" }) : null, ...files);
}

function securityCard() {
  const isolation = s().isolation;
  const radio = (value, label, explain) => el("label", { class: "radio" },
    el("input", { type: "radio", name: "isolation", value, checked: isolation === value || undefined, on: { change: () => { set("isolation", value); draw(); } } }),
    el("span", {}, el("strong", { text: label }), el("span", { class: "muted small", text: " " + explain })));
  const trusted = el("label", { class: "checkbox" }, el("input", { type: "checkbox", checked: s().trusted_local_code || undefined, on: { change: (e) => set("trusted_local_code", e.target.checked) } }),
    "Ich vertraue diesem Projekt: agentengeschriebener Code darf ohne Schutz auf diesem Rechner laufen.");
  const latest = sandbox?.latest;
  const checks = latest?.details?.checks || [];
  const status = !sandbox?.available ? el("p", { class: "error", text: "Keine Sandbox verfügbar." })
    : !latest ? el("p", { class: "warn", text: "Noch nicht geprüft – vor dem ersten isolierten Run wird automatisch geprüft." })
      : el("p", { class: latest.ok ? "ok" : "error", text: `${latest.ok ? "Nachgewiesen" : "Nicht nachgewiesen"} am ${dateTime(latest.checked_at)}: ${latest.summary}` });
  const table = checks.length ? el("table", { class: "table small" }, el("thead", {}, el("tr", {}, ...["Prüfung", "Erwartet", "Ergebnis"].map((h) => el("th", { text: h })))),
    el("tbody", {}, ...checks.map((c) => el("tr", {}, el("td", { text: c.label }), el("td", { text: c.expected === "blocked" ? "gesperrt" : "erlaubt" }),
      el("td", {}, chip(c.observed === "blocked" ? "gesperrt" : c.observed === "allowed" ? "erlaubt" : "unklar", c.ok ? "success" : c.conclusive ? "error" : "neutral")))))) : null;
  return el("section", { class: "card" }, el("h2", { text: "Sicherheit beim Ausführen von Code" }),
    radio("sandbox", "Sandbox (empfohlen)", "Tests und Selbsttests des Workers laufen isoliert: kein Netzwerk, kein Zugriff auf persönliche Dateien oder Zugangsdaten, Schreiben nur im Arbeitsverzeichnis."),
    radio("none", "Ohne Isolation", "nur für eigene, vertrauenswürdige Projekte"),
    isolation === "none" ? trusted : null,
    el("h3", { text: sandbox?.label || "Sandbox" }), status, table,
    button("Sicherheitsprüfung jetzt ausführen", async () => {
      try {
        const result = await post("/api/sandbox/verify");
        toast(result.ok ? "Sandbox nachgewiesen." : "Nicht isoliert: " + result.summary, result.ok ? "success" : "error");
        sandbox = await api("/api/sandbox");
        draw();
      } catch (error) {
        toast(error.message, "error");
      }
    }, "ghost small"),
    help("Was bleibt: Die Agenten-Programme (Claude Code, Codex) selbst laufen mit Ihren Benutzerrechten; AIDO beschränkt ihre Werkzeuge (Claude: nur Lesen/Schreiben im Arbeitsverzeichnis und der freigegebene Testbefehl; Codex: AIDOs Berechtigungsprofil). Projektcode wird nur in der Sandbox ausgeführt. Die Sandbox stammt aus der installierten Codex-CLI und wird bei jedem Run-Start (höchstens alle 6 Stunden) erneut mit Proben nachgewiesen."));
}

function workflowCard() {
  const number = (key, label, min, max, explain) => el("label", {}, label,
    el("input", { type: "number", min, max, value: s()[key], on: { change: (e) => set(key, Number(e.target.value)) } }),
    explain ? el("span", { class: "muted small", text: explain }) : null);
  const commandSelect = el("select", { on: { change: (e) => set("test_command_id", e.target.value || null) } },
    el("option", { value: "", selected: !s().test_command_id || undefined }, "(keiner – Runs können nicht starten)"),
    ...commands.map((c) => el("option", { value: c.id, selected: c.id === s().test_command_id || undefined }, `${c.id}: ${c.argv.join(" ")}`)));
  const checkList = (key, label, explain) => {
    const others = commands.filter((c) => c.id !== s().test_command_id);
    if (!others.length) return null;
    return el("fieldset", { class: "checks" }, el("legend", { text: label }),
      ...others.map((c) => el("label", { class: "checkbox" },
        el("input", { type: "checkbox", checked: (s()[key] || []).includes(c.id) || undefined, on: { change: (e) => {
          const current = (s()[key] || []).filter((id) => id !== c.id);
          set(key, e.target.checked ? [...current, c.id] : current);
        } } }),
        el("span", {}, c.id, el("span", { class: "muted small", text: " " + c.argv.join(" ") })))),
      el("span", { class: "muted small", text: explain }));
  };
  const toggle = (key, label, explain) => el("label", { class: "checkbox" },
    el("input", { type: "checkbox", checked: s()[key] || undefined, on: { change: (e) => set(key, e.target.checked) } }),
    el("span", {}, label, el("span", { class: "muted small", text: " " + explain })));
  return el("section", { class: "card" }, el("h2", { text: "Ablauf, Tests und Effizienz" }),
    el("label", {}, "Freigegebener Testbefehl", commandSelect,
      el("span", { class: "muted small", text: "Weitere Befehle in config.yaml unter test_commands eintragen. Agenten können keine eigenen Befehle festlegen." })),
    checkList("extra_check_ids", "Pflichtprüfungen (zusätzlich zu den Tests, bei jedem Commit)",
      "z. B. Lint oder Typprüfung – alle müssen bestehen; Fehler gehen gesammelt in eine Korrekturrunde."),
    checkList("review_check_ids", "Prüfungen, die der Reviewer anfordern darf",
      "nur bei konkretem Zweifel; AIDO führt sie lokal aus (kein weiterer Modellaufruf), das Ergebnis zählt zur Freigabe."),
    el("div", { class: "row wrap" },
      number("max_correction_rounds", "Max. Korrekturrunden", 0, 3, "danach entscheiden Sie"),
      number("max_technical_retries", "Technische Wiederholungen", 0, 5, "zählen nicht als Korrektur"),
      number("worker_timeout_minutes", "Worker-Zeitlimit (min)", 1, 240),
      number("reviewer_timeout_minutes", "Reviewer-Zeitlimit (min)", 1, 120),
      number("planner_timeout_minutes", "Planer-Zeitlimit (min)", 1, 120),
      number("test_timeout_minutes", "Test-Zeitlimit (min)", 1, 120),
      number("review_diff_budget_kb", "Review: max. Änderungsumfang (KB)", 50, 800, "größere Änderungen prüft AIDO nicht unvollständig, sondern hält die Aufgabe zum Teilen an")),
    el("h3", { text: "Kontingent-Vorsorge" }),
    el("div", { class: "row wrap" },
      number("claude_pause_percent", "Claude: Pause ab (%)", 50, 100, "5-Stunden- und Wochenfenster"),
      number("codex_pause_percent", "Codex: Pause ab (%)", 50, 100, "5-Stunden- und Wochenfenster")),
    el("p", { class: "muted small", text: "Erreicht ein Fenster den Wert, startet AIDO keine neuen Aufrufe dieses Anbieters mehr; ein laufender Schritt wird sauber beendet. Nach dem Reset geht es selbstständig weiter. 100 % = erst beim echten Limit. Nur echte Anbieterwerte zählen – ohne verlässliche Werte reagiert AIDO auf die Limitmeldung der CLI." }),
    toggle("resume_worker_session", "Korrekturen setzen die Worker-Sitzung fort", "spart Tokens: der Worker kennt Aufgabe und Code schon"),
    toggle("worker_self_test", "Worker darf die Tests selbst ausführen", "in der Sandbox, wenn isoliert – findet Fehler vor dem Review"),
    ollamaBinding(), advisoryReviews());
}

function gitCard() {
  const mode = s().merge_mode;
  const radio = (value, label, explain) => el("label", { class: "radio" },
    el("input", { type: "radio", name: "merge_mode", value, checked: mode === value || undefined, on: { change: () => { set("merge_mode", value); draw(); } } }),
    el("span", {}, el("strong", { text: label }), el("span", { class: "muted small", text: " " + explain })));
  const base = el("input", { type: "text", value: s().base_branch, maxlength: 200, placeholder: "leer = beim Start ausgecheckter Branch", on: { change: (e) => set("base_branch", e.target.value.trim()) } });
  const target = el("input", { type: "text", value: s().target_branch, maxlength: 200, placeholder: "leer = Basis-Branch", on: { change: (e) => set("target_branch", e.target.value.trim()) } });
  const allowBase = () => el("label", { class: "checkbox warn-box" },
    el("input", { type: "checkbox", checked: s().allow_base_branch_update || undefined, on: { change: (e) => set("allow_base_branch_update", e.target.checked) } }),
    el("span", { text: "Basis-Branch (z. B. main) darf automatisch aktualisiert werden. Nur für ungefährliche Testprojekte empfohlen." }));
  return el("section", { class: "card" }, el("h2", { text: "Git: was nach erfolgreichen Aufgaben passiert" }),
    el("label", {}, "Basis-Branch", base),
    radio("integration", "Nur Integrationsbranch (Standard)", "geprüfte Aufgaben landen in aido/integration/…; die Übernahme in main bestätigen Sie selbst"),
    radio("target", "Am Run-Ende automatisch in einen Zielbranch übernehmen", "nur wenn alle Aufgaben des Runs geprüft sind, nur als Fast-Forward"),
    mode === "target" ? el("div", { class: "indent" }, el("label", {}, "Zielbranch", target), allowBase()) : null,
    el("h3", { text: "GitHub (optional)" }),
    el("p", { class: "muted small", text: "Push, Pull Request und Merge können Sie jederzeit unter „Git“ selbst auslösen – ohne KI-Aufruf, mit Ihrer eigenen gh-/Git-Anmeldung. Agenten erhalten nie einen GitHub-Zugang. Automatik nur, wenn Sie sie hier einschalten:" }),
    el("label", {}, "Git-Remote", el("input", { type: "text", value: s().github_remote, maxlength: 100, on: { change: (e) => set("github_remote", e.target.value.trim() || "origin") } })),
    ghToggle("github_auto_push", "Integrationsbranch nach jeder geprüften Aufgabe pushen", "Sicherung auf GitHub; überschreibt nie etwas (kein Force-Push)"),
    ghToggle("github_auto_pr", "Am Run-Ende Pull Request anlegen bzw. aktualisieren", "ein PR pro Run, mit Test- und Reviewnachweisen je Commit"),
    ghToggle("github_auto_merge", "Pull Request automatisch mergen, wenn alles sauber ist", "zusätzlich muss „Basis-Branch darf automatisch aktualisiert werden“ erlaubt sein; nur bei grünen GitHub-Checks, ohne Admin-Rechte"),
    s().github_auto_merge ? allowBase() : null);
}

function ghToggle(key, label, explain) {
  return el("label", { class: "checkbox" },
    el("input", { type: "checkbox", checked: s()[key] || undefined, on: { change: (e) => { set(key, e.target.checked); draw(); } } }),
    el("span", {}, label, el("span", { class: "muted small", text: " " + explain })));
}

async function save() {
  const errors = document.getElementById("settings-errors");
  errors.textContent = "";
  if (s().merge_mode === "target" && s().allow_base_branch_update && (!s().target_branch || s().target_branch === s().base_branch)) {
    const ok = await confirmDialog({ title: "Automatische Übernahme in den Basis-Branch?", body: ["AIDO würde am Ende jedes erfolgreichen Runs den Basis-Branch (z. B. main) ohne weitere Rückfrage aktualisieren – immer nur auf den getesteten und geprüften Stand, aber ohne Ihre Durchsicht."], confirm: "Ja, erlauben", danger: true });
    if (!ok) return;
  }
  try {
    const result = await patch(`/api/projects/${state.projectId}/settings`, { version: model.version, settings: s() });
    model = { ...model, version: result.version, settings: result.settings };
    dirty = false;
    toast(`Gespeichert (Version ${result.version}).`, "success");
    for (const warning of result.warnings || []) toast(warning, "error");
    emitRefresh();
    draw();
  } catch (error) {
    errors.textContent = error.message;
    toast(error.message, "error");
    if (error.status === 409) {
      model = await api(`/api/projects/${state.projectId}/settings`);
      draw();
    }
  }
}

export function hasUnsavedChanges() {
  return dirty;
}

// Advisory local reviews (aido/engine/advisory.py): extra opinions of local models on every
// commit, each in its own context. They never approve; the regular review stays binding.
function advisoryReviews() {
  const models = el("input", { type: "text", value: (s().advisory_review_models || []).join(", "), maxlength: 420,
    placeholder: "z. B. gemma4:31b-it-q4_K_M, qwen3.8:27b",
    on: { change: (e) => set("advisory_review_models", e.target.value.split(",").map((x) => x.trim()).filter(Boolean)) } });
  const profile = el("input", { type: "text", value: s().advisory_review_effort || "standard", maxlength: 40,
    on: { change: (e) => set("advisory_review_effort", e.target.value.trim() || "standard") } });
  const modes = [["off", "nur anzeigen"], ["ask", "nachfragen (empfohlen)"],
    ["claude-code", "automatisch Claude Code fragen"], ["codex-cli", "automatisch Codex CLI fragen"]];
  const mode = el("select", { on: { change: (e) => set("advisory_escalation", e.target.value) } },
    ...modes.map(([value, label]) => el("option", { value, text: label, selected: s().advisory_escalation === value || undefined })));
  return el("div", { class: "block" },
    el("h3", { text: "Beratende lokale Zusatzprüfungen" }),
    el("p", { class: "small", text: "Bis zu vier lokale Modelle prüfen jeden Commit zusätzlich, jedes in eigenem, frischem Kontext und ohne die anderen Ergebnisse zu sehen. AIDO führt die Befunde zusammen, zeigt Übereinstimmungen und Widersprüche; ein Befund, den nur ein Modell meldet, bleibt offen. Diese Prüfungen geben nie etwas frei. Dasselbe Modell darf mehrfach eingetragen werden – das zählt aber nicht als unabhängige Bestätigung." }),
    el("label", {}, "Modelle (Ollama-Tags, durch Komma getrennt; leer = aus)", models),
    el("label", {}, "Ollama-Profil", profile),
    el("label", {}, "Wenn die reguläre Prüfung freigibt, beratende Prüfer aber schwere Einwände melden", mode),
    el("p", { class: "small muted", text: "„Automatisch fragen“ ist Ihre ausdrückliche Freigabe für einen zusätzlichen Aufruf bei diesem Anbieter (Abo-Kontingent). Bestätigt er einen Fehler, folgt eine Korrekturrunde; seine Zustimmung ersetzt nicht die reguläre Prüfung." }));
}

// Local models: reviews are advisory unless the user binds exact model versions here; the gate
// additionally needs a complete PASS assessment for reviews (aido/agents/ollama/assessments.py).
function ollamaBinding() {
  const uses = ["worker", "reviewer", "planner"].some((r) => s()[`${r}_harness`] === "ollama");
  if (!uses && !s().ollama_binding_reviews) return null;
  const list = el("input", { type: "text", value: (s().ollama_binding_review_models || []).join(", "), maxlength: 1200,
    placeholder: "modell:tag@<sha256-Digest>, …",
    on: { change: (e) => set("ollama_binding_review_models", e.target.value.split(",").map((x) => x.trim()).filter(Boolean)) } });
  return el("div", { class: "warn-box" },
    el("h3", { text: "Lokale Modelle (Ollama)" }),
    el("p", { class: "small", text: "Reviews lokaler Modelle sind standardmäßig nur beratend: Einwände führen zu Korrekturen, eine Freigabe zählt nicht – die Aufgabe hält dann an. Eine bindende Freigabe ist nur für hier genannte Modellversionen möglich und nur, wenn für sie ein vollständiger Eignungsnachweis (objektiv + Claude + Codex, Status PASS) importiert ist. Lokale Modelle werden nie automatisch gewählt und AIDO wechselt nie selbst den Anbieter." }),
    el("label", { class: "checkbox" },
      el("input", { type: "checkbox", checked: s().ollama_binding_reviews || undefined, on: { change: (e) => set("ollama_binding_reviews", e.target.checked) } }),
      el("span", { text: "Lokale Reviews dürfen in diesem Projekt freigeben (nur unten genannte, nachgewiesen geeignete Modellversionen)" })),
    el("label", {}, "Freigabeberechtigte Modellversionen (Tag@Digest)", list));
}
