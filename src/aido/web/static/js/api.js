// Small fetch wrapper: JSON in and out, German error messages from the server.

export class ApiError extends Error {
  constructor(message, status, body) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

function explain(status, body) {
  if (body && typeof body.detail === "string") return body.detail;
  if (body && Array.isArray(body.detail)) {
    return body.detail.map((d) => `${(d.loc || []).slice(-1).join(".")}: ${d.msg}`).join("; ");
  }
  if (status === 503) return "Die AIDO-Datenbank ist nicht erreichbar – siehe Server-Protokoll.";
  if (status >= 500) return "Interner Fehler im AIDO-Server – siehe Server-Protokoll.";
  if (status === 404) return "Nicht gefunden.";
  if (status === 0) return "Der AIDO-Server antwortet nicht. Läuft 'aido serve' noch?";
  return "Die Anfrage war nicht erfolgreich.";
}

export async function api(path, options = {}) {
  let response;
  try {
    response = await fetch(path, {
      ...options,
      headers: { Accept: "application/json", ...(options.headers || {}) },
    });
  } catch {
    throw new ApiError(explain(0), 0, null);
  }
  let body = null;
  const type = response.headers.get("content-type") || "";
  if (type.includes("json")) {
    try {
      body = await response.json();
    } catch {
      body = null;
    }
  } else {
    body = await response.text();
  }
  if (!response.ok) throw new ApiError(explain(response.status, body), response.status, body);
  return body;
}

export function post(path, payload, method = "POST") {
  return api(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload === undefined ? {} : payload),
  });
}

export const patch = (path, payload) => post(path, payload, "PATCH");
export const put = (path, payload) => post(path, payload, "PUT");
