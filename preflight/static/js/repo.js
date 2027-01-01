// "Now your repo": one whole check, step by step. It plays a recorded check, or follows one as it happens.
// Everything shown comes from the events that preflight/check.py writes.

import { Feed } from "./feed.js";
import { advice, difference, holes, nameOf, placeOf, report } from "./findings.js";
import { issue } from "./issue.js";
import { el, FADE, RISE, whenSeen } from "./motion.js";
import { mark, marked, stop, wipe } from "./parts.js";
import { HOW, post } from "./server.js";
import { scrollToStage, Stage } from "./stage.js";
import { cut, day, FIXED, list, plural } from "./words.js";

const STEPS = [
  { id: "read", name: "Read the project", can: "Only its setup files", wait: 5200, does: "Asks for the files that say what this project downloads. It has no login, so Produck finds someone who can get them.", doing: "Asking for the setup files…" },
  { id: "find", name: "Find the AI in it", can: "Models and programs", wait: 5400, from: ["read", 1, "done"], to: ["read", 1], does: "Looks for every line that downloads an AI model, or names the version of an AI program.", doing: "Reading every line…" },
  { id: "models", name: "Test the models", can: "Against the originals", wait: 6800, does: "Finds the exact file this project would download, sends test chats through the script inside, and compares with the original.", doing: "Finding the first model…" },
  { id: "software", name: "Check the programs", can: "For known security holes", wait: 6200, does: "Looks up the security holes each version is known for. Then it looks up the update as well, before it recommends it.", doing: "Looking up the first one…" },
  { id: "write", name: "Write one issue", can: "With the proof in it", wait: 6200, does: "Puts everything into one GitHub issue: what it found, where, and what it couldn't check.", doing: "Writing the issue…" },
  { id: "ask", name: "Ask first", can: "Only a yes posts it", does: "Shows the issue to the person who asked, and waits.", doing: "Waiting for an answer…" },
];
const DOING = { find: "finding the exact file", original: "getting the original to compare it with", look: "opening the file", compare: "sending test chats through both", ideas: "asking an AI for ideas" };

const done = (events, step) => events.find(e => e.step === step && e.state === "done")?.data;
const asked = events => events.filter(e => e.step === "produck").map(e => e.data);
const SERVICES = { github: "GitHub", osv: "OSV", firecrawl: "Firecrawl", exa: "Exa" };
const bad = models => list(models).filter(m => FIXED.includes(m.verdict));
const known = software => list(software).reduce((n, s) => n + s.problems.length, 0);
const and = new Intl.ListFormat("en-GB");

/** Who was asked for the project's files, and who couldn't help. */
function readers(events) {
  const until = events.findIndex(e => e.step === "read" && e.state === "done"), calls = asked(until < 0 ? events : events.slice(0, until)).filter(c => c.tool === "execute");
  const names = ok => [...new Set(calls.filter(c => c.ok === ok).map(c => SERVICES[c.service]))], failed = names(false);
  return { failed, helped: names(true).filter(n => !failed.includes(n)), why: calls.find(c => !c.ok)?.why ?? "" };
}

/** The sentences next to the picture: what the agent sees in a step, and what it decides. */
function tell(step, events) {
  const d = done(events, step === "find" ? "read" : step);
  if (!d) return {};
  switch (step) {
    case "read": {
      const { failed, helped } = readers(events);
      return { sees: `${plural(d.files.length, "setup file")}. That is all it needs to read.`,
        decides: failed.length && helped.length ? `${and.format(failed)} couldn't help, so ${and.format(helped)} read the public page instead.` : "Now it knows what this project brings in." };
    }
    case "find": return { sees: `${plural(d.models.length, "AI model")} and ${plural(d.software.length, "AI program")}.`, decides: d.models.length + d.software.length ? "It checks every single one." : "So there is nothing to check in here." };
    case "models": return { sees: d.models.length ? d.models.map(m => `${nameOf(m.repo)}: ${m.verdict.toLowerCase()}.`).join(" ") : "This project downloads no AI model.",
      decides: bad(d.models).length ? `${plural(bad(d.models).length, "model")} ${bad(d.models).length === 1 ? "isn't" : "aren't"} the same as the original. That goes in the issue.` : "Nothing to warn about here." };
    case "software": return { sees: d.software.length ? d.software.map(s => `${s.name} ${s.version}: ${s.problems.length || (s.read.length ? "none" : "couldn't check")}.`).join(" ") : "This project names no AI program.",
      decides: known(d.software) ? "For each one, it found the update that closes them." : "Nothing to warn about here." };
    case "write": return d.issue ? { sees: "Everything that needs fixing, with the proof for each.", decides: "One issue, not one for every problem. It isn't posted yet." } : { sees: "Nothing the owner needs to know.", decides: "So there is no issue." };
    default: return { draft: { sees: "No answer yet.", decides: "So it posts nothing." }, same: { sees: "This is the same as last time.", decides: "So it doesn't ask again." } }[d.state] ?? { sees: "Nothing to post.", decides: "It is done." };
  }
}

/** The few words next to a step in the list, and their colour. */
function result(step, events) {
  const d = done(events, step === "find" ? "read" : step);
  if (!d) return null;
  switch (step) {
    case "read": return [plural(d.files.length, "file"), "calm"];
    case "find": return [`${plural(d.models.length, "model")}, ${plural(d.software.length, "program")}`, "calm"];
    case "models": return bad(d.models).length ? [`${bad(d.models).length} of ${d.models.length} ${bad(d.models).length === 1 ? "differs" : "differ"}`, "bad"] : [d.models.length ? "nothing found" : "no models", "calm"];
    case "software": return known(d.software) ? [plural(known(d.software), "known hole"), "bad"] : [d.software.length ? "none known" : "no programs", "calm"];
    case "write": return [d.issue ? "one issue" : "nothing to say", "calm"];
    default: return [{ draft: "waiting for a yes", same: "already asked" }[d.state] ?? "nothing to post", d.state === "draft" ? "open" : "calm"];
  }
}

// ---------------------------------------------------------------- the pictures

async function read({ root, show, feed, run }) {
  const d = await feed.done("read");
  if (!d) return;
  const { failed, helped } = readers(feed.events);
  const here = d.commit === false || !failed.length && !helped.length;           // a folder on this computer: nobody had to be asked
  const ways = el("div", { class: "ways" }, failed.map(n => stop(n, "couldn't help", "stop-off")), helped.map(n => stop(n, failed.length ? "stepped in" : "read the files", "stop-on")));
  const files = el("ul", { class: "files" }, d.files.map(f => el("li", {}, el("code", {}, f))));
  root.append(el("div", { class: "through" }, stop("The agent", "has no login"), here ? stop("This computer", "the folder is right here", "stop-on") : [stop("Produck", "finds who can help"), ways]), el("h3", {}, run.repo), files);
  const reveal = [...ways.children].map(w => show.hold(w));
  for (const [i, way] of [...ways.children].entries()) { await show.sleep(360); reveal[i](); await show.play(way, RISE, 320); }
  await Promise.all([...files.children].map((f, i) => show.play(f, RISE, 260, { delay: 120 + i * 90 })));
  await show.sleep(400);
}

async function find({ root, show, feed }) {
  const d = await feed.done("read");
  if (!d) return;
  const words = [...d.models.map(m => m.repo), ...d.software.map(s => s.version)];
  const rows = d.lines.map(l => el("li", {}, el("span", { class: "aside" }, `${l.file}, line ${l.line}`), el("code", {}, marked(l.text, words))));
  root.append(el("h3", {}, rows.length ? "These lines bring in AI" : "No line in here brings in AI"), el("ul", { class: "found" }, rows));
  const reveal = rows.map(r => show.hold(r));
  for (const [i, row] of rows.entries()) { reveal[i](); show.play(row, RISE, 300); await show.sleep(Math.max(90, 300 - 20 * rows.length)); }
  await show.sleep(500);
}

async function models({ root, show, feed, say }) {
  const found = (await feed.done("read"))?.models;
  if (!found?.length) { root.append(el("p", { class: "same-text" }, "This project downloads no AI model that it knows.")); return feed.done("models"); }
  const rows = found.map(m => {
    const now = el("span", { class: "model-now" }, "waiting"), end = el("span", { class: "model-end" });
    return { now, end, root: el("li", {}, el("b", {}, nameOf(m.repo)), el("span", { class: "aside" }, placeOf(m.at)), now, end) };
  });
  root.append(el("ul", { class: "models" }, rows.map(r => r.root)));
  for await (const { state, data } of feed.of("models")) {
    const row = rows[data.model];
    if (state !== "note" || !row) continue;
    row.root.classList.toggle("busy", data.at !== "end");
    if (data.at === "end") {
      row.now.textContent = data.why ?? `${plural(data.chats, "test chat")}, ${data.different || "none"} different${data.again ? ". Same file as last time" : ""}`;
      row.end.replaceChildren(mark(data.verdict), data.verdict);
      show.play(row.end, FADE, 260);
      await show.sleep(340);
      continue;
    }
    row.now.textContent = `${DOING[data.at] ?? data.at}${data.size ? ` (${(data.size / 1e9).toFixed(1)} GB, it only needs the start)` : ""}`;
    say(`${nameOf(found[data.model].repo)}: ${DOING[data.at] ?? data.at}…`);
    await show.sleep(240);
  }
  const first = bad((await feed.done("models"))?.models).find(m => m.example);
  if (first) {
    const proof = difference(first.example);
    root.append(el("h3", {}, `What ${nameOf(first.repo)} does differently`), proof);
    await show.play(proof, RISE, 360);
  }
  await show.sleep(300);
}

async function software({ root, show, feed }) {
  const d = await feed.done("software");
  if (!d) return;
  if (!d.software.length) return root.append(el("p", { class: "same-text" }, "This project names no version of an AI program that it knows."));
  const sorted = [...d.software].sort((a, b) => b.problems.length - a.problems.length), rows = sorted.map(s => {
    const map = s.problems.length > 0 && holes(s, { compact: true });
    return { map, root: el("li", {}, el("div", {}, el("b", {}, `${s.name} ${s.version}`), el("span", { class: "aside" }, placeOf(s.at))),
      map ? el("div", {}, map.root, el("p", { class: "aside" }, advice(s))) : el("p", { class: "aside" }, s.read.length ? "No known security hole." : "It couldn't read any list for this one.")) };
  });
  const reveal = rows.map(r => show.hold(r.root));
  root.append(el("ul", { class: "programs" }, rows.map(r => r.root)));
  for (const [i, row] of rows.entries()) {
    reveal[i]();
    show.play(row.root, FADE, 260);
    if (row.map) await row.map.play(show, 260 + 12 * sorted[i].problems.length);
    await show.sleep(180);
  }
  await show.sleep(300);
}

async function write({ root, show, feed }) {
  const d = await feed.done("write");
  if (!d) return;
  if (!d.issue) return root.append(el("p", { class: "same-text" }, "There is nothing to fix, so there is no issue."));
  const paper = issue(d.issue);
  root.append(paper);
  await wipe(show, paper, 900);
}

async function ask({ root, show, feed }) {
  const d = await feed.done("ask"), draft = await feed.done("write");
  if (!d) return;
  const said = el("p", { class: "owner-said" }, el("span", {}, "The answer"), el("b", {}, draft?.issue ? "Not yet" : "Nothing to answer"));
  root.append(el("p", { class: "asked" }, draft?.issue ? "“Can I post this on GitHub?”" : "It has no question."), said, el("p", { class: "aside" }, draft?.issue ? "It never posts on its own. You read the issue first, and only your yes puts it on GitHub." : "It only asks when there is something to post."));
  await show.sleep(500);
  await show.play(said, RISE, 320);
}

export const REPO = { steps: STEPS, tell, result, scenes: { read, find, models, software, write, ask }, last: () => STEPS.length - 1, again: null, againSays: "Play the recorded check",
  badge: run => run.live ? "Live. This is happening now." : `A real check, recorded on ${day(run.at)}. It took ${run.seconds} seconds.` };

// ---------------------------------------------------------------- the services, with a switch for each

const HELPERS = { github: "Reads projects and posts the issue", osv: "Knows the security holes", firecrawl: "Reads public web pages", exa: "An AI with ideas for test chats" };

/** One card for each service: what it is for, what it did in this check, and a switch to take it away. */
function services(root, flip) {
  const cards = Object.entries(HELPERS).map(([id, about]) => {
    const box = el("input", { type: "checkbox", role: "switch", checked: true, onchange: () => { flip(id, box.checked); draw(id); } }), state = el("b", {}, "not asked yet");
    return { id, box, state, calls: [], root: el("li", {}, el("label", {}, box, el("i", { "aria-hidden": "true" }), el("span", {}, el("strong", {}, SERVICES[id]), el("small", {}, about))), state) };
  });
  const of = id => cards.find(c => c.id === id);
  function draw(id) {
    const { box, state, calls, root: card } = of(id), last = calls.at(-1), answered = calls.filter(c => c.ok).reduce((n, c) => n + c.calls, 0);
    state.textContent = !box.checked ? "switched off" : !last ? "not asked yet" : answered ? `answered ${plural(answered, "question")}` : last.why.replace(/\.$/, "").toLowerCase().replace("produck", "Produck");
    card.className = !box.checked ? "off" : last && !answered ? "failed" : last ? "used" : "";
  }
  root.querySelector("ul").append(...cards.map(c => c.root));
  return { off: () => cards.filter(c => !c.box.checked).map(c => c.id),
    clear() { cards.forEach(c => { c.calls = []; draw(c.id); }); },
    note(call) { const card = of(call.service); if (card) { card.calls.push(call); draw(call.service); } } };
}

// ---------------------------------------------------------------- the whole section

const link = (href, words) => el("a", { href }, words);

/** The issue under the report: to read, and with the two answers if this check can post it. */
function draft({ issue: text, can_post, live, id, repo }) {
  if (!text) return null;
  const said = el("p", { class: "answer-said", role: "status" }), buttons = el("p", { class: "actions" });
  const answer = async word => {
    buttons.querySelectorAll("button").forEach(b => { b.disabled = true; });
    said.textContent = word === "yes" ? "Posting it…" : "";
    try { const { url } = await post(`api/answer/${id}/${word}`); buttons.remove(); said.replaceChildren(...url ? ["Posted. ", link(url, "Read it on GitHub")] : ["Fine, it posts nothing."]); }
    catch (error) { said.textContent = error.message; buttons.querySelectorAll("button").forEach(b => { b.disabled = false; }); }
  };
  if (live && can_post) buttons.append(el("button", { type: "button", class: "button", onclick: () => answer("yes") }, `Yes, post it to ${repo}`), el("button", { type: "button", class: "button quiet", onclick: () => answer("no") }, "No, don't post it"));
  return el("section", { class: "draft" }, el("h3", {}, "The issue it wrote"), el("p", { class: "aside" }, live && can_post ? "Read it first. Nothing is posted without your yes."
    : live ? ["It can't post this one, because GitHub isn't connected in Produck. ", link(HOW, "Here is how to connect it"), "."] : "In this recording nobody said yes, so it was never posted."), issue(text), buttons, said);
}

/** The finished check as one object, put together from its events. */
function outcome(events, more) {
  const d = step => done(events, step), { models: tested } = d("models") ?? {}, { software: looked } = d("software") ?? {}, end = d("write");
  return end && { models: tested, software: looked, gaps: end.gaps, issue: end.issue, can_post: end.can_post, id: d("ask")?.id, ...more };
}

export async function startRepo(root, about, example) {
  const place = root.querySelector(".stage"), form = root.querySelector(".ask-repo"), sheet = root.querySelector(".report"), box = form.elements.repo, button = form.querySelector("button[type=submit]"), problem = root.querySelector(".ask-problem"), strip = root.querySelector(".services");
  const canCheck = about.key && !about.recorded, recorded = { ...example, events: example.events.map(e => ({ round: 1, ...e })) };
  let running = null;

  const showReport = (events, more) => { const all = outcome(events, more); sheet.replaceChildren(...all ? [report(all), draft(all)].filter(Boolean) : []); };
  const replay = () => { stage.open(recorded); showReport(recorded.events, { repo: recorded.repo }); };
  const stage = new Stage(place, { ...REPO, again: replay });

  if (!canCheck) {
    form.replaceWith(el("p", { class: "recorded" }, about.recorded ? ["This page plays back a real check. To check a project of your own, ", link(HOW, "run Preflight on your computer"), ". It takes about five minutes to set up."]
      : ["To check a project of your own, save your Produck key first. ", link(HOW, "Here is how"), ". Until then, this plays back a real check."]));
  } else {
    strip.hidden = false;
    strip.querySelector(".services-about").textContent = "Switch one off, before a check or in the middle of it. The agent looks for another way, and when there is none, it says so.";
    const helpers = services(strip, (id, on) => { if (running) post(`api/check/${running}/${id}/${on ? "on" : "off"}`).catch(() => {}); });
    root.querySelector(".ask-ideas").append(el("span", {}, "Or try"), ...["panshularora/preflight", "ollama/ollama"].map(repo => el("button", { type: "button", onclick: () => { box.value = repo; form.requestSubmit(); } }, repo)));
    form.addEventListener("submit", async e => {
      e.preventDefault();
      problem.textContent = "";
      button.disabled = true;
      try {
        const { id, repo } = await post("api/check", { repo: box.value, off: helpers.off() });
        running = id;
        helpers.clear();
        sheet.replaceChildren();
        follow(id, repo, helpers);
      } catch (error) { problem.textContent = error.message; button.disabled = false; }
    });
  }

  /** Listen to a check while it runs. */
  function follow(id, repo, helpers) {
    const feed = new Feed([], false), source = new EventSource(`api/check/${id}`);
    const finish = why => {
      source.close();
      running = null;
      button.disabled = false;
      feed.end(why);
      if (stage.feed === feed) { stage.badge.textContent = why ? "This check stopped early." : "Live check, finished a moment ago."; stage.refresh(); }
      if (!why) showReport(feed.events, { repo, live: true });
    };
    source.onmessage = e => {
      const event = { round: 1, ...JSON.parse(e.data) };
      if (event.step === "produck") helpers.note(event.data);
      feed.push(event);
      if (stage.feed === feed) stage.refresh();
    };
    source.addEventListener("end", e => finish(JSON.parse(e.data).error));
    source.onerror = () => finish("The connection to Preflight was lost. Is it still running?");
    stage.open({ repo, live: true }, feed);
    scrollToStage(place, form);
  }

  showReport(recorded.events, { repo: recorded.repo });
  whenSeen(place, () => { if (!stage.run) stage.open(recorded); }, .3);
}
