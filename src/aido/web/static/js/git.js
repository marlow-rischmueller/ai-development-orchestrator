// Git: where the code is, what is integrated, what is in the base branch, safe clean-up.

import { api, post } from "./api.js";
import { button, chip, clear, confirmDialog, el, emptyState, help, short, toast } from "./dom.js";
import { state } from "./state.js";

let root = null;
// Last GitHub answer of the selected project. The view is rebuilt on every poll, so the card is
// drawn from here; GitHub itself is only asked again on request (each query is a network call).
let github = null;
const STATUS_TONE = { ready: "warning", merged: "success", open: "progress", empty: "neutral", diverged: "error", missing: "neutral" };

export function render(view) {
  root = { body: el("div") };
  clear(view, el("div", { class: "toolbar" }, el("h1", { text: "Git" })), root.body);
  return refresh();
}

export function leave() {
  root = null;
}

export async function refresh() {
  if (!root || !state.projectId) return;
  const [data, points] = await Promise.all([
    api(`/api/projects/${state.projectId}/git`),
    api(`/api/projects/${state.projectId}/checkpoints`),
  ]);
  if (!root) return;
  const runs = data.runs.map((run) => el("tr", {},
    el("td", { text: run.run_id }),
    el("td", {}, el("code", { text: run.integration_branch }), el("div", { class: "muted small", text: run.integration_head ? short(run.integration_head) : "–" })),
    el("td", { text: run.integrated_tasks.join(", ") || "–" }),
    el("td", {}, chip(run.label, STATUS_TONE[run.status] || "neutral")),
    el("td", {}, run.status === "ready" ? button(`In ${run.base_branch} übernehmen`, () => finalize(run), "primary small") : null,
      run.finalizations.map((f) => el("div", { class: "muted small", text: `${f.target_branch}: ${{ done: "übernommen", skipped: "nicht übernommen", failed: "fehlgeschlagen" }[f.status] || f.status}` })))));
  const cleanable = data.branches.filter((b) => b.cleanable);
  const checks = new Map();
  const branchRows = data.branches.map((branch) => {
    const box = el("input", { type: "checkbox", disabled: !branch.cleanable || undefined, checked: branch.cleanable || undefined, "aria-label": `${branch.branch} auswählen` });
    if (branch.cleanable) checks.set(branch.branch, box);
    return el("tr", {}, el("td", {}, box), el("td", {}, el("code", { text: branch.branch })), el("td", { text: branch.kind === "task" ? "Aufgabe" : "Integration" }),
      el("td", {}, chip(branch.cleanable ? "aufräumbar" : "behalten", branch.cleanable ? "success" : "neutral")), el("td", { class: "small", text: branch.reason }));
  });
  clear(root.body,
    el("section", { class: "card" }, el("h2", { text: "Stand" }),
      el("p", {}, `Basis-Branch: `, el("code", { text: data.base_branch || "?" }), ` @ ${short(data.base_head)} · ausgecheckt im Projektordner: `,
        el("code", { text: data.checked_out || "(keiner)" }), data.worktree_dirty ? chip("ungespeicherte Änderungen", "warning") : null),
      help("AIDO entwickelt jede Aufgabe auf einem eigenen Branch (aido/task/…). Nach bestandenen Tests und unabhängigem Review wird der geprüfte Commit in den Integrationsbranch des Runs übernommen (aido/integration/…), auf dem die nächsten Aufgaben aufbauen. Der Basis-Branch (z. B. main) bleibt unverändert, bis Sie die Übernahme bestätigen oder sie in den Einstellungen ausdrücklich automatisch erlauben. Übernommen wird nur als Fast-Forward: der neue Stand ist exakt der getestete und geprüfte Commit.")),
    el("section", { class: "card" }, el("h2", { text: "Runs und Integrationsstände" }),
      data.runs.length ? el("table", { class: "table" }, el("thead", {}, el("tr", {}, ...["Run", "Integrationsbranch", "Aufgaben", "Status", "Abschluss"].map((h) => el("th", { text: h })))), el("tbody", {}, ...runs)) : emptyState("Noch keine Runs.")),
    checkpointCard(points),
    githubCard(),
    el("section", { class: "card" }, el("h2", { text: "Branches aufräumen" }),
      el("p", { class: "muted small", text: "Gelöscht werden nur AIDO-eigene Branches, deren Commits vollständig im Basis- oder einem Integrationsbranch enthalten sind. Nicht integrierte Versuche, laufende Aufgaben und alles außerhalb von aido/* bleiben unberührt. Prüfnachweise bleiben in AIDO gespeichert." }),
      data.branches.length ? el("table", { class: "table" }, el("thead", {}, el("tr", {}, ...["", "Branch", "Art", "Empfehlung", "Grund"].map((h) => el("th", { text: h })))), el("tbody", {}, ...branchRows)) : emptyState("Keine AIDO-Branches vorhanden."),
      cleanable.length ? button(`Ausgewählte löschen`, () => cleanup(checks), "danger") : null));
}

function checkpointCard(points) {
  const last = points.last_verified;
  const runs = points.runs.filter((r) => r.checkpoints.length > 1);
  return el("section", { class: "card" }, el("h2", { text: "Geprüfte Checkpoints" }),
    el("p", {}, last ? `Letzter geprüfter Stand: ${last.label} (${short(last.sha)}, Run ${last.run_id}) – Tests ${Object.entries(last.tests).map(([k, v]) => `${k}: ${v}`).join(", ")}, Review ${last.review}.` : "Noch kein geprüfter Stand."),
    help("Ein Checkpoint ist ein Commit, den AIDO selbst getestet und unabhängig geprüft hat. Zurücksetzen geht nur für den zuletzt beendeten Run; der bisherige Stand bleibt als Sicherung erhalten, und die betroffenen Aufgaben kommen zurück in die Warteschlange. Basis-Branch und Arbeitskopie bleiben unverändert."),
    ...runs.map((run) => {
      // Restorable are points after the last one already contained in the base branch.
      const lastInBase = run.checkpoints.reduce((at, p, i) => (p.in_base ? i : at), -1);
      return el("details", {}, el("summary", { text: `Run ${run.run_id} (${run.checkpoints.length - 1} geprüfte Aufgabe(n))` }),
      el("ol", { class: "small" }, ...run.checkpoints.map((p, index) => el("li", {},
        `${p.label} `, el("code", { text: short(p.sha) }),
        p.current ? chip("aktuell", "progress") : null,
        p.in_base ? chip("im Basis-Branch", "success") : null,
        p.kind === "task" && !p.verified ? chip("Nachweis unvollständig", "error") : null,
        run.restorable && !p.current && index >= lastInBase ? button("Hierher zurücksetzen", () => restore(run, p), "ghost small") : null))),
      run.finalizations.some((f) => f.status === "done") ? button("Letzte Übernahme rückgängig machen", () => undoFinalize(run), "ghost small") : null);
    }));
}

async function restore(run, point) {
  let preview;
  try {
    preview = await post(`/api/runs/${run.run_id}/restore/preview`, { sha: point.sha });
  } catch (error) {
    toast(error.message, "error");
    return;
  }
  const ok = await confirmDialog({ title: "Auf diesen Checkpoint zurücksetzen?", body: preview.explain, confirm: "Zurücksetzen", danger: true });
  if (!ok) return;
  try {
    const result = await post(`/api/runs/${run.run_id}/restore`, { sha: point.sha, expected_head: preview.from_sha, confirm: true });
    toast(`Zurückgesetzt; neu eingeplant: ${result.requeued.join(", ")}. Sicherung: ${result.backup}`, "success");
    await refresh();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function undoFinalize(run) {
  const ok = await confirmDialog({
    title: "Übernahme rückgängig machen?",
    body: ["Der Zielbranch (z. B. main) wird auf den Stand vor der Übernahme zurückgesetzt – nur wenn er noch genau auf dem übernommenen Stand steht. Ist er ausgecheckt, bleiben Ihre lokalen Änderungen erhalten oder AIDO bricht ab. Bereits gepushte Stände auf GitHub bleiben unverändert."],
    confirm: "Rückgängig machen",
    danger: true,
  });
  if (!ok) return;
  try {
    const result = await post(`/api/runs/${run.run_id}/finalize/undo`, { confirm: true });
    toast(`${result.target_branch} steht wieder auf ${short(result.to_sha)}.`, "success");
    await refresh();
  } catch (error) {
    toast(error.message, "error");
  }
}

const RELATION_TONE = { aktuell: "success", "lokal neuer – Push möglich": "warning", "nicht auf GitHub": "neutral", "GitHub neuer – lokal mit git pull aktualisieren": "warning", "GitHub hat Commits, die lokal fehlen": "warning" };

function githubCard() {
  const parts = [el("h2", { text: "GitHub" })];
  const cached = github && github.projectId === state.projectId ? github : null;
  if (!cached || cached.loading) {
    parts.push(el("p", { class: "muted small", text: "Optional. Alle Aktionen laufen ohne KI-Aufruf mit Ihrer eigenen gh-/Git-Anmeldung; AIDO pusht nie mit Force und löscht nichts auf GitHub." }),
      cached ? el("p", { text: "GitHub wird abgefragt …" }) : button("GitHub-Stand abfragen", loadGitHub, "ghost small"));
    return el("section", { class: "card", id: "github-card" }, ...parts);
  }
  const { gh, latest } = cached;
  if (!gh.configured || gh.reachable === false) {
    parts.push(el("p", { class: "warning", text: gh.problem || "Nicht verbunden." }),
      el("p", { class: "muted small", text: "Lokal funktioniert alles weiter wie bisher." }),
      button("Erneut abfragen", loadGitHub, "ghost small"));
    return el("section", { class: "card", id: "github-card" }, ...parts);
  }
  parts.push(el("p", {}, "Repository: ", el("code", { text: gh.repository }), ` (Remote „${gh.remote}“)`, gh.gh_available ? null : chip("gh fehlt – PR/Merge nicht möglich", "warning")),
    el("table", { class: "table small" }, el("thead", {}, el("tr", {}, ...["Branch", "Lokal", "GitHub", "Stand", ""].map((h) => el("th", { text: h })))),
      el("tbody", {}, ...gh.branches.map((b) => el("tr", {},
        el("td", {}, el("code", { text: b.branch })), el("td", { text: short(b.local) }), el("td", { text: short(b.remote) }),
        el("td", {}, chip(b.relation, RELATION_TONE[b.relation] || "error")),
        el("td", {}, b.relation === "lokal neuer – Push möglich" || b.relation === "nicht auf GitHub" ? button("Pushen", () => push(b, gh), "ghost small") : null))))));
  if (latest && gh.gh_available) {
    const pr = gh.pull_request;
    parts.push(el("h3", { text: `Pull Request für Run ${latest.run_id}` }));
    if (pr && pr.error) parts.push(el("p", { class: "warning", text: pr.error }));
    if (pr && pr.number) {
      parts.push(el("p", {}, el("a", { href: pr.url, target: "_blank", rel: "noopener" }, `#${pr.number}`), ` · ${pr.state} · Ziel ${pr.base} · Stand ${short(pr.head)} · Checks: ${{ ok: "grün", none: "keine", pending: "laufen", failed: "fehlgeschlagen" }[pr.checks] || pr.checks} · mergebar: ${pr.mergeable || "?"}/${pr.merge_state || "?"}`));
    }
    if (pr && pr.state === "MERGED") {
      parts.push(el("p", { class: "ok small", text: `Gemergt – ${pr.base} auf GitHub enthält den geprüften Stand.` }));
    } else {
      const prButton = button(pr && pr.number && pr.state === "OPEN" ? "PR aktualisieren" : "PR anlegen", () => createPr(latest, gh), "ghost small");
      // Only the commit AIDO tested and reviewed may be merged; a PR showing anything else
      // (e.g. a foreign commit pushed on GitHub) gets an explanation instead of the button.
      const verified = pr && pr.state === "OPEN" && pr.head === latest.verified_head && latest.integration_head === latest.verified_head;
      const mergeButton = verified ? button(`In ${pr.base} mergen`, () => merge(latest, pr, gh), "primary small") : null;
      if (pr && pr.state === "OPEN" && !verified) {
        parts.push(el("p", { class: "warning", text: `Der Pull Request zeigt auf ${short(pr.head)}, geprüft ist ${short(latest.verified_head)}${latest.integration_head !== latest.verified_head ? ` (lokaler Branch steht auf ${short(latest.integration_head)})` : ""}. AIDO mergt nur den geprüften Stand – bitte die fremden Commits prüfen.` }));
      }
      parts.push(el("div", { class: "row" }, prButton, mergeButton));
    }
  }
  parts.push(el("p", { class: "muted small", text: `Abgefragt um ${cached.at.toLocaleTimeString("de-DE")}.` }), button("Neu laden", loadGitHub, "ghost small"));
  return el("section", { class: "card", id: "github-card" }, ...parts);
}

async function loadGitHub() {
  const projectId = state.projectId;
  github = { projectId, loading: true };
  try {
    await refresh();
    const data = await api(`/api/projects/${projectId}/git`);
    const latest = data.runs.find((r) => !["open", "missing", "empty"].includes(r.status)) || null;
    const gh = await api(`/api/projects/${projectId}/github${latest ? `?run_id=${latest.run_id}` : ""}`);
    github = { projectId, gh, latest, at: new Date() };
  } catch (error) {
    // Never leave the card in "wird abgefragt …": without an answer the button returns.
    github = null;
    toast(error.message, "error");
  }
  await refresh().catch(() => {});
}

async function push(branch, gh) {
  const ok = await confirmDialog({
    title: `${branch.branch} pushen?`,
    body: [`Ziel: ${gh.repository} (Remote „${gh.remote}“), Branch ${branch.branch} auf ${short(branch.local)}.`, "Nur wenn GitHub den Stand als Fortsetzung annimmt – AIDO überschreibt nie fremde Commits."],
    confirm: "Pushen",
  });
  if (!ok) return;
  try {
    await post(`/api/projects/${state.projectId}/github/push`, { branch: branch.branch, confirm: true });
    toast("Gepusht.", "success");
    await loadGitHub();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function createPr(run, gh) {
  const ok = await confirmDialog({
    title: "Pull Request anlegen/aktualisieren?",
    body: [`${gh.repository}: ${run.integration_branch} → ${run.base_branch}. Der Integrationsbranch wird dafür gepusht; die PR-Beschreibung listet Tests und Reviews je Commit.`],
    confirm: "Ausführen",
  });
  if (!ok) return;
  try {
    const result = await post(`/api/runs/${run.run_id}/github/pr`, { confirm: true });
    toast(`Pull Request ${result.action === "created" ? "angelegt" : "aktualisiert"}.`, "success");
    await loadGitHub();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function merge(run, pr, gh) {
  const ok = await confirmDialog({
    title: `PR #${pr.number} in ${pr.base} mergen?`,
    body: [`${gh.repository}: ${run.integration_branch} → ${pr.base} auf genau ${short(pr.head)}.`,
      "AIDO prüft vorher erneut: alle Aufgaben getestet und freigegeben, GitHub-Checks grün, keine Änderungswünsche, Ziel unverändert. Danach ändert sich main auf GitHub; Ihr lokales main aktualisieren Sie mit „git pull“."],
    confirm: "Mergen",
    danger: true,
  });
  if (!ok) return;
  try {
    await post(`/api/runs/${run.run_id}/github/merge`, { confirm: true, expected_sha: pr.head });
    toast("Gemergt.", "success");
    await loadGitHub();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function finalize(run) {
  const ok = await confirmDialog({
    title: `In ${run.base_branch} übernehmen?`,
    body: [`${run.base_branch} wird per Fast-Forward auf ${short(run.integration_head)} gesetzt (${run.integrated_tasks.join(", ")}). Das ist genau der getestete und unabhängig geprüfte Stand.`,
      `Ist ${run.base_branch} im Projektordner ausgecheckt, werden dort die Dateien aktualisiert. Bei ungespeicherten Änderungen bricht AIDO ab, ohne etwas zu verändern. Gepusht wird nichts.`],
    confirm: `In ${run.base_branch} übernehmen`,
  });
  if (!ok) return;
  try {
    const result = await post(`/api/runs/${run.run_id}/finalize`, { confirm: true });
    toast(`${result.target_branch} zeigt jetzt auf ${short(result.to_sha)} (${result.method}).`, "success");
    await refresh();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function cleanup(checks) {
  const branches = [...checks].filter(([, box]) => box.checked).map(([name]) => name);
  if (!branches.length) return;
  const ok = await confirmDialog({ title: `${branches.length} Branch(es) löschen?`, body: ["Nur lokale AIDO-Branches, deren Inhalt anderswo enthalten ist. Nichts wird gepusht oder auf GitHub gelöscht."], confirm: "Löschen", danger: true });
  if (!ok) return;
  try {
    const result = await post(`/api/projects/${state.projectId}/git/cleanup`, { branches, confirm: true });
    const deleted = result.results.filter((r) => r.deleted).length;
    toast(`${deleted} Branch(es) gelöscht.`, "success");
    await refresh();
  } catch (error) {
    toast(error.message, "error");
  }
}
