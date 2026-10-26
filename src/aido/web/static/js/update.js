// Aktualisierung: installed and available version, one-click update and rollback.
// What happens behind the button is explained in docs/UPDATER.md; this card only shows it.

import { api, post } from "./api.js";
import { button, chip, clear, confirmDialog, dateTime, el, kv, toast } from "./dom.js";

let box = null;
let timer = null;

export function updateCard() {
  box = el("section", { class: "card", id: "update-card" }, el("h2", { text: "Aktualisierung" }), el("p", { class: "muted", text: "Lade …" }));
  load();
  return box;
}

export function stopUpdatePolling() {
  if (timer) clearTimeout(timer);
  timer = null;
  box = null;
}

async function load() {
  if (!box) return;
  let status;
  try {
    status = await api("/api/update");
  } catch {
    // The server restarts during a switch: wait for it and reload the page.
    return waitForRestart();
  }
  draw(status);
  const phase = status.state?.phase;
  if (phase === "preparing" || phase === "restarting") {
    timer = setTimeout(phase === "restarting" ? waitForRestart : load, 1500);
  }
}

async function waitForRestart(started = Date.now()) {
  if (!box) return;
  clear(box, el("h2", { text: "Aktualisierung" }), el("p", { class: "progress", text: "AIDO startet neu … die Seite lädt danach selbst neu." }));
  try {
    const health = await api("/api/health");
    const status = await api("/api/update");
    if (status.state?.phase === "done" || Date.now() - started > 180000) {
      toast(resultText(status.state), status.state?.result === "succeeded" ? "success" : "error");
      setTimeout(() => location.reload(), 800);
      return;
    }
    void health;
  } catch {
    // not up yet - but do not wait forever
    if (Date.now() - started > 300000) {
      clear(box, el("h2", { text: "Aktualisierung" }),
        el("p", { class: "error", text: "AIDO antwortet seit 5 Minuten nicht. Bitte das Fenster „AIDO starten“ ansehen; der Launcher kehrt bei einem Fehler selbst zur vorherigen Version zurück. Details: update-state.json im Installationsordner." }));
      return;
    }
  }
  timer = setTimeout(() => waitForRestart(started), 2000);
}

function resultText(state) {
  if (!state || !state.result) return "Neustart abgeschlossen.";
  return {
    succeeded: `Aktualisierung auf ${state.to_version} erfolgreich.`,
    rolled_back: `Aktualisierung auf ${state.to_version} fehlgeschlagen – AIDO läuft wieder mit ${state.from_version}, Daten aus der Sicherung wiederhergestellt.`,
    failed: `Aktualisierung fehlgeschlagen: ${state.reason || "siehe Protokoll"}`,
  }[state.result] || state.result;
}

function draw(s) {
  if (!box) return;
  const state = s.state || {};
  const running = ["preparing", "restarting"].includes(state.phase);
  const children = [el("h2", { text: "Aktualisierung" })];
  children.push(kv([
    ["Installiert", `AIDO ${s.installed}${s.launched ? ` (${s.launched})` : ""}`],
    ["Quelle", s.source ? `${s.source} · Freigabe-Branch ${s.branch}` : "–"],
    ["Zuletzt geprüft", s.checked_at ? dateTime(s.checked_at) : "noch nicht"],
    ["Vorherige Version", s.previous || "–"],
  ]));
  if (!s.managed) {
    children.push(el("p", { class: "warn", text: s.managed_problem }));
    clear(box, ...children);
    return;
  }
  if (s.available) {
    const a = s.available;
    children.push(el("div", { class: "ok-box" },
      el("p", {}, chip("Update verfügbar", "success"), el("strong", { text: ` AIDO ${a.version} (${a.tag})` })),
      a.notes ? el("pre", { class: "log small", text: a.notes }) : null,
      a.changes?.length ? el("details", { class: "small" }, el("summary", {}, `${a.changes.length} Änderung(en) seit Ihrer Version`), el("ul", {}, ...a.changes.map((c) => el("li", { text: c })))) : null,
      el("p", { class: "muted small", text: "Freigegeben heißt: annotiertes Tag im Freigabe-Branch, bestandene Release-Gates (Tests A und B, Lint) für genau diesen Commit, passende Versionsnummer." }),
      button(`Auf ${a.version} aktualisieren`, () => install(a, s), "primary", { disabled: running || s.blockers.length > 0 || undefined })));
  } else if (s.checked_at) {
    children.push(el("p", { class: "ok", text: "Kein neueres freigegebenes Update vorhanden." }));
  }
  const rejected = (s.releases || []).filter((r) => !r.trusted && !r.problems.includes("nicht neuer als die installierte Version"));
  if (rejected.length) {
    children.push(el("details", { class: "small" }, el("summary", {}, `${rejected.length} Version(en) in der Quelle nicht angeboten`),
      el("ul", {}, ...rejected.map((r) => el("li", { text: `${r.tag}: ${r.problems.join("; ")}` })))));
  }
  if (s.blockers.length) children.push(el("p", { class: "warn small", text: s.blockers.join(" ") }));
  if (s.launcher_restart_needed) children.push(el("p", { class: "warn small", text: "Der AIDO-Starter wurde aktualisiert. Bitte AIDO einmal schließen und mit „AIDO starten“ neu öffnen, damit seine Verbesserungen für das nächste Update gelten." }));
  if (state.phase) {
    children.push(el("h3", { text: state.phase === "done" ? `Letzter Vorgang: ${resultText(state)}` : "Läuft …" }),
      el("ul", { class: "small plain" }, ...(state.log || []).slice(-12).map((line) => el("li", { text: line }))));
  }
  children.push(el("div", { class: "row" },
    button("Nach Updates suchen", check, "ghost", { disabled: running || undefined }),
    s.previous ? button(`Zurück zu ${s.previous}`, () => rollback(s), "ghost", { disabled: running || s.blockers.length > 0 || undefined }) : null));
  clear(box, ...children);
}

async function check() {
  try {
    toast("Prüfe die Update-Quelle …", "info");
    draw(await post("/api/update/check"));
  } catch (error) {
    toast(error.message, "error");
  }
}

async function install(release, status) {
  const ok = await confirmDialog({
    title: `AIDO auf ${release.version} aktualisieren?`,
    body: [
      "AIDO lädt die Version aus der Git-Quelle, richtet sie in einem eigenen Ordner mit eigener Python-Umgebung ein (Abhängigkeiten laut pyproject.toml werden dabei von PyPI geladen) und testet sie, während die jetzige Version weiterläuft.",
      "Danach startet AIDO neu: vorher wird die Datenbank gesichert. Antwortet die neue Version nicht korrekt, kehrt AIDO automatisch zur jetzigen Version und zur Sicherung zurück.",
      `Projekte, Aufgaben, Einstellungen und Zugangsdaten bleiben in ${status.root ? "den AIDO-Datenordnern" : "Ihren Datenordnern"} und werden nicht verändert – außer durch die Datenbank-Migration der neuen Version.`,
    ],
    confirm: "Jetzt aktualisieren",
  });
  if (!ok) return;
  try {
    draw(await post("/api/update/install", { tag: release.tag, confirm: true }));
    timer = setTimeout(load, 1500);
  } catch (error) {
    toast(error.message, "error");
  }
}

async function rollback(status) {
  const info = status.previous_info || {};
  const needsRestore = info.schema != null && status.current_info?.schema != null && info.schema < status.current_info.schema;
  const ok = await confirmDialog({
    title: `Zurück zu ${status.previous}?`,
    body: [
      `AIDO startet wieder mit ${status.previous}.`,
      needsRestore
        ? "Diese Version kennt das neuere Datenbankformat nicht: Die Daten werden auf die Sicherung vor dem Update zurückgesetzt. Änderungen seitdem (neue Aufgaben, Ergebnisse) gehen verloren."
        : "Die Datenbank bleibt, wie sie ist (gleiches Format).",
    ],
    confirm: "Zurückkehren",
    danger: needsRestore,
  });
  if (!ok) return;
  try {
    draw(await post("/api/update/rollback", { confirm: true, confirm_restore: needsRestore }));
    timer = setTimeout(load, 1500);
  } catch (error) {
    toast(error.message, "error");
  }
}
