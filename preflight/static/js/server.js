// Talking to Preflight's own server, and where to read how to set it up.

const HOME = "https://github.com/panshularora/preflight";
export const HOW = `${HOME}/blob/main/CONNECT.md`;

/** Ask the server to do something. Its own words come back when it refuses. */
export async function post(url, body) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) }), answer = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(answer.detail ?? "Preflight didn't answer. Is it still running?");
  return answer;
}
