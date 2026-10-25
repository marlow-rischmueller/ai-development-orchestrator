// Shared UI state. The server is the source of truth; this only remembers what the
// user is looking at.

const stored = (() => {
  try {
    return JSON.parse(localStorage.getItem("aido-ui") || "{}");
  } catch {
    return {};
  }
})();

export const state = {
  projectId: stored.projectId || "",
  projects: [],
  mode: stored.mode === "technical" ? "technical" : "simple",
  tab: "uebersicht",
  overview: null,
  catalog: null,
  openCall: null,
  openTask: null,
  lastSeenRunEnd: stored.lastSeenRunEnd || "",
};

export function remember() {
  try {
    localStorage.setItem(
      "aido-ui",
      JSON.stringify({
        projectId: state.projectId,
        mode: state.mode,
        lastSeenRunEnd: state.lastSeenRunEnd,
      }),
    );
  } catch {
    // private window or blocked storage: the UI still works, it just forgets.
  }
}

export const technical = () => state.mode === "technical";

const listeners = new Set();
export function onRefresh(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
export function emitRefresh() {
  for (const fn of listeners) fn();
}
