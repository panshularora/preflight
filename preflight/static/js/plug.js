// "One plug for everything it needs": the real calls of a recorded check, played back. The agent says what it needs,
// Produck finds who can do that, and when somebody can't, the next one is asked.

import { el, FADE, Show, Stopped, whenSeen } from "./motion.js";
import { plural } from "./words.js";

const SERVICES = [["github", "GitHub", "Projects and releases"], ["firecrawl", "Firecrawl", "Any public web page"], ["osv", "OSV", "Known security holes"], ["exa", "Exa", "An AI to ask for ideas"]];
const MOST = 9;

/** The calls worth showing: everything that failed and what came right after it, then something new for each service. */
function pick(calls) {
  const seen = new Set(), failed = calls.findIndex(c => !c.ok), chosen = calls.filter((c, i) => {
    const kind = `${c.service}${c.ok}${c.job.split(":")[0]}`, fresh = !seen.has(kind);
    seen.add(kind);
    return fresh || i === failed + 1;
  });
  return chosen.slice(0, MOST);
}

export function startPlug(root, example) {
  const calls = example.events.filter(e => e.step === "produck").map(e => e.data), says = root.querySelector(".plug-says"), hub = root.querySelector(".plug-hub");
  const first = root.querySelector(".plug-wire i"), rows = Object.fromEntries(SERVICES.map(([id, name, about]) => {
    const all = calls.filter(c => c.service === id), answered = all.filter(c => c.ok).reduce((n, c) => n + c.calls, 0), dot = el("i"), state = el("b", {}, answered ? `answered ${answered}` : "wasn't needed");
    return [id, { dot, state, answered, root: el("li", { class: answered ? "used" : "" }, el("span", { class: "plug-wire" }, dot), el("div", {}, el("h3", {}, name), el("p", {}, about), state)) }];
  }));
  root.querySelector(".plug-list").append(...Object.values(rows).map(r => r.root));
  const total = calls.filter(c => c.tool === "execute").reduce((n, c) => n + c.calls, 0);
  const end = () => { says.textContent = `“${plural(total, "question")}, and not one password.”`; };
  end();

  const travel = (show, dot, back) => show.play(dot, [{ opacity: 1, left: back ? "100%" : "0%" }, { opacity: 1, left: back ? "0%" : "100%" }], 420, { easing: "cubic-bezier(.5, 0, .3, 1)" });
  let show = null;
  async function play() {
    show?.stop();
    const mine = show = new Show(), counts = {};
    if (show.instant) return;
    for (const row of Object.values(rows)) { row.state.textContent = ""; row.root.className = ""; }
    try {
      for (const call of pick(calls)) {
        const row = rows[call.service], words = call.tool === "search" ? `Who can help me with these ${call.calls} jobs?` : `${call.job.replace(/^Look up known problems: /, "What is wrong with ").replace(/: /, " of ")}${/known problems/.test(call.job) ? "?" : ", please."}`;
        says.textContent = `“${words}”`;
        show.play(says, FADE, 220);
        await travel(show, first);
        hub.classList.add("busy");
        if (!row) {
          await Promise.all(Object.values(rows).map(r => travel(show, r.dot)));
          for (const r of Object.values(rows)) r.state.textContent = "can help";
          await show.sleep(700);
          hub.classList.remove("busy");
          continue;
        }
        await travel(show, row.dot);
        counts[call.service] = (counts[call.service] ?? 0) + (call.ok ? call.calls : 0);
        row.root.className = call.ok ? "used" : "failed";
        row.state.textContent = call.ok ? `answered in ${call.seconds} s` : "can't help right now";
        show.play(row.state, FADE, 200);
        if (!call.ok) { says.textContent = "“Then who else can?”"; show.play(says, FADE, 220); await show.sleep(900); }
        hub.classList.remove("busy");
        await show.sleep(520);
      }
    } catch (error) { if (!(error instanceof Stopped)) throw error; if (show !== mine) return; }
    for (const row of Object.values(rows)) { row.state.textContent = row.answered ? `answered ${row.answered}` : "wasn't needed"; row.root.className = row.answered ? "used" : ""; }
    hub.classList.remove("busy");
    end();
  }
  root.querySelector(".plug-play").addEventListener("click", play);
  whenSeen(root.querySelector(".plug"), play, .4);
}
