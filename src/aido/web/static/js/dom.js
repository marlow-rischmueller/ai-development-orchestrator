// DOM helpers. Everything from the server is inserted with textContent, never parsed as
// HTML: project names, task text, agent output and findings are untrusted.

export function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  if (attrs) {
    for (const [key, value] of Object.entries(attrs)) {
      if (value === undefined || value === null || value === false) continue;
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = String(value);
      else if (key === "on") {
        for (const [event, handler] of Object.entries(value)) node.addEventListener(event, handler);
      } else if (key === "dataset") Object.assign(node.dataset, value);
      else if (value === true) node.setAttribute(key, "");
      else node.setAttribute(key, String(value));
    }
  }
  append(node, children);
  return node;
}

function append(node, children) {
  for (const child of children.flat()) {
    if (child === undefined || child === null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
}

export function clear(node, ...children) {
  node.replaceChildren();
  append(node, children);
  return node;
}

export function button(label, handler, cls = "", attrs = {}) {
  return el("button", { type: "button", class: cls, on: { click: handler }, ...attrs }, label);
}

export function chip(text, tone = "neutral", title) {
  return el("span", { class: `chip chip-${tone}`, title }, text);
}

export function short(sha) {
  return sha ? String(sha).slice(0, 10) : "–";
}

const berlinTime = new Intl.DateTimeFormat("de-DE", {
  timeZone: "Europe/Berlin", hour: "2-digit", minute: "2-digit",
});
const berlinDateTime = new Intl.DateTimeFormat("de-DE", {
  timeZone: "Europe/Berlin", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit",
});

export function time(iso) {
  return iso ? berlinTime.format(new Date(iso)) : "–";
}

export function dateTime(iso) {
  return iso ? berlinDateTime.format(new Date(iso)) : "–";
}

export function duration(seconds) {
  if (seconds === null || seconds === undefined) return "–";
  if (seconds < 60) return `${Math.round(seconds)} s`;
  const minutes = Math.floor(seconds / 60);
  return minutes < 60 ? `${minutes} min ${Math.round(seconds % 60)} s` :
    `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

export function number(value) {
  return new Intl.NumberFormat("de-DE").format(value || 0);
}

// --- toasts -------------------------------------------------------------------------

export function toast(text, tone = "info") {
  const area = document.getElementById("toasts");
  const node = el("div", { class: `toast toast-${tone}`, role: tone === "error" ? "alert" : "status" }, text);
  area.append(node);
  setTimeout(() => node.classList.add("fade"), tone === "error" ? 9000 : 4500);
  setTimeout(() => node.remove(), tone === "error" ? 10000 : 5500);
}

// --- dialogs (no browser confirm(): it blocks the page and cannot explain consequences) ---

export function confirmDialog({ title, body, confirm = "Bestätigen", danger = false, input }) {
  return new Promise((resolve) => {
    const dialog = document.getElementById("dialog");
    const field = input ? el("textarea", { rows: 4, maxlength: 4000, placeholder: input }) : null;
    const ok = button(confirm, () => close(true), danger ? "danger" : "primary");
    const cancel = button("Abbrechen", () => close(false), "ghost");
    function close(result) {
      dialog.close();
      resolve(result ? (field ? field.value.trim() || null : true) : (field ? null : false));
    }
    clear(
      dialog,
      el("h2", { text: title }),
      ...(Array.isArray(body) ? body : [body]).map((p) => (p instanceof Node ? p : el("p", { text: p }))),
      field,
      el("div", { class: "dialog-actions" }, cancel, ok),
    );
    dialog.addEventListener("cancel", () => resolve(field ? null : false), { once: true });
    dialog.showModal();
    (field || ok).focus();
  });
}

export function emptyState(text, action) {
  return el("div", { class: "empty" }, el("p", { text }), action || null);
}

export function section(title, ...children) {
  return el("section", { class: "card" }, el("h2", { text: title }), ...children);
}

export function kv(entries) {
  const list = el("dl", { class: "kv" });
  for (const [key, value] of entries) {
    list.append(el("dt", { text: key }), el("dd", {}, value instanceof Node ? value : String(value ?? "–")));
  }
  return list;
}

export function help(text) {
  return el("details", { class: "help" }, el("summary", { text: "Erklärung" }), el("p", { text }));
}
