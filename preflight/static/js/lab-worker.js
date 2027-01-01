// Runs the agent's own Python (template_probe.py and verdict.py, unchanged) inside this browser tab.
// It works in the background, so a slow script can't freeze the page.

import { loadPyodide } from "../vendor/pyodide/pyodide.mjs";

const PYTHON = `
import json
from template_probe import look, probe_template
from verdict import FINDINGS, decide

def test(template, original, ideas=()):
    probe = probe_template(template, original, ideas)
    return {"probe": probe, **decide({"file": {"readable": True}, "probes": {"default": probe}})}

def hunt(template, original, ideas=()):
    found = test(template, original, ideas)
    # The fix puts the original script back, and then the agent tests that as well.
    return {**found, "fixed": test(original, original) if found["verdict"] in FINDINGS else None}

CALLS = {"hunt": hunt, "look": look}
lambda call, args: json.dumps(CALLS[call](*json.loads(args)))
`;

async function start() {
  const fetchOk = async url => { const r = await fetch(url); if (!r.ok) throw new Error(`${url} answered ${r.status}`); return r; };
  const [python, jinja, probe, verdict] = await Promise.all([
    loadPyodide({ indexURL: at("../vendor/pyodide/") }),
    fetchOk(at("../vendor/pylibs.zip")).then(r => r.arrayBuffer()),
    fetchOk(at("../../lab/template_probe.py")).then(r => r.text()), fetchOk(at("../../lab/verdict.py")).then(r => r.text())]);
  python.unpackArchive(jinja, "zip");
  python.FS.writeFile("template_probe.py", probe);
  python.FS.writeFile("verdict.py", verdict);
  return python.runPython(PYTHON);
}

const at = path => new URL(path, import.meta.url).href;          // the page may live in a folder, so no address starts with a /
const ready = start();
ready.then(() => postMessage({ id: 0 }), error => postMessage({ id: 0, error: String(error) }));
onmessage = async ({ data: { id, call, args } }) => {
  try { postMessage({ id, value: JSON.parse((await ready)(call, args)) }); }
  catch (error) { postMessage({ id, error: String(error).slice(-300) }); }
};
