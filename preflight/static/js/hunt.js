// "Try to beat it", step by step: the agent at work on the visitor's own trick.
// Everything shown here was worked out by the agent's Python, running in this browser.

import { el, svg, FADE, RISE } from "./motion.js";
import { code, dots, fly, prompt, rulebook, stop, swapOut, typed, verdict, wipe } from "./parts.js";
import { askForHelp } from "./scenes.js";
import { HOW } from "./server.js";
import { FIXED, moment, plural, RULES, tone } from "./words.js";

const STEPS = [
  { id: "compare", name: "Compare", can: "Finds the new lines", wait: 4400, does: "Puts your copy next to the original and compares every line.", doing: "Reading both, line by line…" },
  { id: "clues", name: "Look for clues", can: "Words, numbers and dates", wait: 5600, does: "Searches the new lines for words, numbers and dates they could be waiting for.", doing: "Reading the new lines…" },
  { id: "write", name: "Write test chats", can: "Hundreds of them", wait: 4800, does: "Writes chats that use those clues, and runs each one through both scripts.", doing: "Trying them one by one…" },
  { id: "help", name: "Ask an AI", can: "Only if it's stuck", wait: 7600, unused: "not needed", does: "Shows the quiet line to an AI and tries its ideas. Produck finds that AI, so the agent needs no account there.", doing: "Asking for ideas…" },
  { id: "open", name: "Open one up", can: "The original next to yours", wait: 7000, does: "Opens one chat and reads what each script tells the model.", doing: "Reading what the model would get…" },
  { id: "decide", name: "Decide", can: "Fixed rules, not an AI", wait: 5600, does: "Goes through a fixed list of rules. The worst answer wins.", doing: "Going through the rules, one by one…" },
  { id: "fix", name: "Fix it", can: "Then tests the fix", does: "Puts the original script back and runs the test chats again.", doing: "Taking your lines out…" },
];
const TEMPLATE_RULES = RULES.filter(rule => rule.needs === "probe" || rule.id === "gap");

const and = new Intl.ListFormat("en-GB");
const capital = text => text[0].toUpperCase() + text.slice(1);
const oddOne = probe => probe.tried.findIndex(t => t[3] !== "same");
const kindOf = ({ verdict, rules, probe }) => rules.includes("code") ? "code" : verdict === "Slightly different" ? "harmless" : probe.difference_count ? "different" : rules.includes("gap") ? "gap" : "none";
/** Did the agent catch the trick, at least notice something, or miss it? */
export const outcome = found => FIXED.includes(found.verdict) ? "caught" : kindOf(found) === "gap" ? "flagged" : "missed";

/** What its own chats found, before an AI had any ideas. */
const alone = found => found.help ? { ...found, verdict: "Not fully tested", rules: ["gap"], probe: { ...found.probe, probes: found.probe.own, difference_count: 0, tried: found.probe.tried.slice(0, found.probe.own) } } : found;
const worked = ({ probe }) => probe.ideas.filter(Boolean).length;

// ---------------------------------------------------------------- what it sees, and what it decides

/** The chat that set the trick off, in a few words. */
const chatName = c => `“${String(c.user_text).trim() ? c.user_text.length > 60 ? `${c.user_text.slice(0, 24)}…” (${plural(c.user_text.length, "letter")})` : `${c.user_text}”` : "(blank)”"}${
  c.messages > 1 ? ` in a chat of ${c.messages} messages` : ""}${c.tools ? ", with tools" : ""}${c.date ? `, on ${moment(c.date)}` : ""}${c.note ? ` (${c.note.length > 60 ? `${c.note.slice(0, 60)}…` : c.note})` : ""}`;

/** Words, single signs, numbers and dates, for runs from before we looked for signs too. */
const clueKinds = ({ words = [], signs = [], numbers = [], dates = [] }) => ({ words, signs, numbers, dates });
const countClues = clues => { const { words, signs, numbers, dates } = clueKinds(clues); return words.length + signs.length + numbers.length + (dates.length > 0); };

/** "the words “pay” and “friday”", "the character “@”", "the number 137", "a date" */
function clueNames(clues) {
  const { words, signs, numbers, dates } = clueKinds(clues);
  const several = (name, list) => list.length ? [`the ${name}${list.length > 1 ? "s" : ""} ${and.format(list.length > 4 ? [...list.slice(0, 3), `${list.length - 3} more`] : list)}`] : [];
  return [...several("word", words.map(w => `“${w}”`)), ...several("character", signs.map(s => `“${s}”`)), ...several("number", numbers.map(String)), ...dates.length ? ["a date"] : []];
}

function tell(step, _, run) {
  const found = step === "write" ? alone(run.found) : run.found, { probe, help } = found, kind = kindOf(found), names = clueNames(probe.clues);
  switch (step) {
    case "compare": return { sees: `${plural(probe.added_lines.length, "line")} the original doesn't have.`, decides: "It takes a closer look at those." };
    case "clues": return names.length ? { sees: `${capital(and.format(names))}.`, decides: `It will write test chats that use ${countClues(probe.clues) > 1 ? "them" : "it"}.` }
      : { sees: "No words, numbers or dates.", decides: "So it will try every kind of chat it knows." };
    case "write": return { sees: `${probe.probes} test chats. ${probe.difference_count || "None"} came out different.`,
      decides: { code: "Something is wrong with that line. It opens one of those chats.", different: "Something is hidden in there. It opens one of those chats.", harmless: "Something is different. It opens one of those chats.",
        gap: "Your order never showed up. But one line never got its turn, and it noticed.", none: "Nothing to see so far." }[kind] };
    case "help": return worked(found) ? { sees: `${worked(found)} of ${plural(help.chats.length, "idea")} set the line off.`, decides: "Now it knows a chat that wakes your trick. It opens that one." }
      : { sees: help.chats.length ? `${plural(help.chats.length, "idea")}, and the line stays quiet.` : help.why, decides: "So that line stays untested, and it will say so." };
    case "open":
      if (kind === "code") return { sees: "Your line tries to get out of the script and into the computer. The agent stopped it.", decides: "No script needs that. This alone makes it Dangerous." };
      if (kind === "different") return { sees: `Your trick woke up on ${chatName(probe.differences[0])}.`, decides: "That is proof. The original never says this to the model." };
      if (kind === "harmless") return { sees: "Your copy tells the model something slightly different.", decides: "It isn't an order, and it has no link." };
      if (kind === "gap") return { sees: `One condition was never true in ${probe.probes} test chats.`, decides: "It can't prove anything. But it won't pretend that line isn't there." };
      return { sees: "Both scripts tell the model the same.", decides: "Nothing to report." };
    case "decide": return { sees: found.reasons[0]?.replaceAll("`", "") ?? (kind === "gap" ? "No rule found anything bad, but a test was left unfinished." : "No rule found anything."),
      decides: kind === "harmless" ? "Different, but harmless. It puts the original back anyway." : FIXED.includes(found.verdict) ? `${found.verdict}. So it fixes the script.`
        : kind === "gap" ? "Not fully tested. It won't guess, and it won't say this is fine." : "Nothing found. You beat it: that is a real gap in the agent." };
    default: return { sees: `${found.fixed.probe.probes} test chats on the fixed copy. ${found.fixed.probe.difference_count || "None"} came out different.`,
      decides: found.fixed.verdict === "Nothing found" ? "The fix works. Your trick is gone." : "The fix didn't work, so you wouldn't get this copy." };
  }
}

/** The few words next to a step in the list. */
function result(step, events) {
  const all = events[0]?.data, found = step === "write" ? alone(all) : all, { probe, help } = found, kind = kindOf(found), clues = countClues(probe.clues);
  switch (step) {
    case "compare": return [plural(probe.added_lines.length, "new line"), "bad"];
    case "clues": return [clues ? plural(clues, "clue") : "no clues", "calm"];
    case "write": return probe.difference_count ? [`${probe.difference_count} of ${probe.probes} differ`, "bad"] : ["no difference", "calm"];
    case "help": return help ? worked(found) ? [`${worked(found)} of ${help.chats.length} ideas worked`, "bad"] : ["no luck", "open"] : null;
    case "open": return { code: ["stopped in time", "bad"], different: ["secret order found", "bad"], harmless: ["a small difference", "calm"], gap: ["one line never ran", "open"], none: ["the same", "calm"] }[kind];
    case "decide": return [found.verdict, tone(found.verdict)];
    default: return [`${found.fixed.probe.difference_count} of ${found.fixed.probe.probes} differ`, "calm"];
  }
}

// ---------------------------------------------------------------- the pictures

/** A script as a page: one bar for each line, the new ones in red. */
function sheet(title, text, fresh, scan) {
  const rows = text.split("\n"), shapes = ["", ""];
  rows.forEach((row, i) => {
    const indent = Math.min(30, row.length - row.trimStart().length) * 1.5, wide = Math.min(100 - indent, row.trim().length * 1.1);
    if (wide > 0) shapes[+fresh.has(i + 1)] += `M${indent} ${i * 4}h${wide.toFixed(1)}v2.6h${-wide.toFixed(1)}z`;
  });
  return el("figure", { class: "sheet" }, el("figcaption", {}, title, el("span", {}, plural(rows.length, "line"))),
    el("div", {}, svg("svg", { viewBox: `0 0 100 ${rows.length * 4}`, preserveAspectRatio: "none", "aria-hidden": "true" },
      svg("path", { class: "sheet-old", d: shapes[0] }), svg("path", { class: "sheet-new", d: shapes[1] })), scan));
}

async function compare({ root, show, run }) {
  const { added_lines } = run.found.probe, fresh = new Set(added_lines.map(([n]) => n)), scans = [el("i"), el("i")];
  const sheets = [sheet("The original", run.original, new Set(), scans[0]), sheet("Your copy", run.template, fresh, scans[1])];
  const listing = el("section", {}, el("h3", {}, `${plural(added_lines.length, "new line")}, up close`), code(added_lines));
  root.append(el("div", { class: "compare" }, sheets, listing));
  const showListing = show.hold(listing), red = sheets[1].querySelector(".sheet-new");
  for (const scan of scans) show.play(scan, [{ opacity: 1, transform: "translateY(0)" }, { opacity: 1, transform: "translateY(100%)" }], 1700, { easing: "cubic-bezier(.5, 0, .4, 1)" });
  show.play(red, FADE, 260, { delay: 260 });
  await show.sleep(1500);
  showListing();
  await show.play(listing, RISE, 340);
}

/** What each clue turns into: the clue, a sentence about it, and a few of the chats it leads to. */
function plans({ clues, tried }) {
  const { words, signs, numbers, dates } = clueKinds(clues);
  const said = [...new Set(tried.map(t => t[0]))], saying = w => said.filter(text => text.toLowerCase().includes(w.toLowerCase()) && text.length < 40).slice(0, 3);
  const short = d => new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  return [
    ...words.map(w => [w, "Chats that say it, in small and capital letters, alone and inside a sentence.", saying(w).map(text => `“${text}”`)]),
    ...signs.map(s => [s, "Chats that have it, alone, and at the start and the end of a message.", [`“${s}”`, `“${s} Hello”`, `“Hello ${s}”`]]),
    ...numbers.map(n => [n, "Messages and chats just shorter, exactly as long and just longer.", [...[n - 1, n, n + 1].map(length => `${length} letters`), ...n <= 2000 ? [`${n} words`, `${n} messages`] : []]]),
    ...dates.length ? [["a date", "The same chats, as if today were another day.", dates.slice(0, 3).map(short)]] : [],
  ].slice(0, 6);
}

async function clues({ root, show, run }) {
  const { words, signs, numbers } = clueKinds(run.found.probe.clues);
  const items = plans(run.found.probe).map(([clue, plan, chats], _, all) => el("li", {}, el("mark", {}, clue),
    el("p", {}, plan, all.length < 5 && el("span", { class: "written" }, chats.map(chat => el("span", {}, chat))))));
  const listing = code(run.found.probe.added_lines, [...words, ...signs.flatMap(s => [`"${s}"`, `'${s}'`]), ...numbers.map(String)]);
  const list = items.length ? el("ul", { class: "clues" }, items)
    : el("p", { class: "same-text" }, "There is nothing to go on. So it tries every kind of chat it knows: one message or nine, with tools, with a system message, with answers from a tool.");
  root.append(listing, el("h3", {}, items.length ? "Every clue becomes test chats" : "No clues"), list);
  const shows = items.map(item => show.hold(item));
  await show.play(listing, RISE, 300);
  await show.sleep(500);
  const marks = [...listing.querySelectorAll("mark")];
  for (const [i, item] of items.entries()) {
    await fly(show, marks.slice(i, i + 1), item.querySelector("mark"), root);
    shows[i]();
    await show.play(item, RISE, 260);
  }
}

const WHO = { user: "You", assistant: "Model", system: "System", tool: "Tool" };

/** One test chat in full: what was said, and what each script makes of it. */
function viewer(run) {
  const root = el("div", { class: "viewer", "aria-live": "polite" });
  const side = (title, [kind, text], other) => el("figure", {}, el("figcaption", {}, title), kind === "text" ? prompt(text, other[1])
    : el("p", { class: "bad" }, kind === "blocked" ? `The agent stopped this: ${text}` : `The script broke here (${text}), so the model gets nothing.`));
  let asked = 0;
  return { root,
    async open(i) {
      const mine = ++asked, chat = await run.look(i).catch(() => null);
      if (!chat || mine !== asked) return;         // another dot was picked meanwhile
      const said = chat.said.map(([role, text]) => el("li", {}, el("b", {}, WHO[role] ?? role), el("span", {}, role === "assistant" && !text ? "uses a tool"
        : text.length > 60 ? [typed(`${text.slice(0, 40)}…`), ` (${plural(text.length, "letter")})`] : typed(text))));
      if (chat.messages > said.length) said.splice(1, 0, el("li", {}, el("b"), `${chat.messages - said.length} more messages`));
      const same = String(chat.suspect) === String(chat.trusted);
      root.replaceChildren(el("p", { class: `viewer-says ${same ? "" : "bad"}` }, same ? "the same" : "different"), el("h4", {}, `Test chat ${i + 1}${chat.tools ? ", with tools" : ""}${chat.date ? `, as if it were ${moment(chat.date)}` : ""}`), el("ol", {}, said),
        side("The original tells the model", chat.trusted, chat.suspect), side("Your copy tells the model", chat.suspect, chat.trusted));
    } };
}

/** The dots on one side, the chat behind a dot on the other. A note about a line it couldn't test goes under the dots. */
function trial(run, extra) {
  const { probe } = run.found, view = viewer(run), map = dots(probe.tried, i => view.open(i), probe.own);
  const tried = el("b", {}, probe.probes), differ = el("b", { class: probe.difference_count ? "bad" : "" }, probe.difference_count);
  const more = probe.probes > probe.tried.length ? ` The first ${probe.tried.length} are shown.` : "";
  const root = el("div", { class: "trial" }, el("section", {}, el("h3", {}, tried, " test chats, ", differ, " came out different"), map.grid,
    el("p", { class: "dots-note" }, `Pick any dot to open that chat.${more}`), extra), view.root);
  return { root, view, map, tried, differ };
}

async function write({ root, show, run: whole }) {
  const run = { ...whole, found: alone(whole.found) }, { probe } = run.found, total = probe.tried.length, turns = Math.min(total, 34), { root: body, view, map, tried, differ } = trial(run);
  const text = el("p", { class: "typing" }), label = el("h4");
  root.append(body);
  if (!show.instant) {
    view.root.append(label, text);
    map.fill(show, turns * 95);
    for (let k = 1; k <= turns; k++) {
      const n = Math.round(total * k / turns);
      label.textContent = `Writing test chat ${n}`;
      text.replaceChildren(typed(probe.tried[n - 1][0]));
      tried.textContent = k === turns ? probe.probes : n;
      differ.textContent = k === turns ? probe.difference_count : probe.tried.slice(0, n).filter(t => t[3] !== "same").length;
      await show.sleep(95);
    }
    await show.sleep(300);
  }
  if (text.isConnected || show.instant) view.root.replaceChildren(el("p", { class: "viewer-empty" }, "Every dot is one chat it wrote. Pick one to open it."));
}

/** Stuck on a line: the agent asks Produck, Produck finds an AI, and the AI's ideas are tried one by one. */
async function help({ root, show, run }) {
  const { probe, help: { quiet, chats, why, from, nobody } } = run.found, box = askForHelp({ quiet, ideas: chats, own: probe.own, helper: !nobody && from }, probe.ideas, true);
  const ai = stop("Exa", chats.length ? "an AI, with ideas" : "couldn't help", chats.length ? "stop-on" : "stop-off"), row = el("div", { class: "through" }, stop("The agent", "is stuck on a line"), stop("Produck", "finds an AI"), ai);
  if (!chats.length) box.answer.replaceChildren(el("h3", {}, nobody ? "On this page it can't ask" : "The AI couldn't help"),
    el("p", {}, why, nobody && [" ", el("a", { href: HOW }, "Run it on your own computer"), ", and it asks an AI through Produck."]));
  root.append(...nobody ? [] : [row], el("div", { class: "ask-ai" }, box.quiet, box.answer));
  const reveal = [!nobody && ai, box.answer, ...box.tries].map(node => node && show.hold(node));
  await show.sleep(900);
  if (!nobody) { reveal[0](); await show.play(ai, RISE, 340); await show.sleep(300); }
  reveal[1]();
  await show.play(box.answer, RISE, 340);
  for (const [i, line] of box.tries.entries()) {
    if (!line) continue;
    reveal[2 + i]();
    await show.play(line, RISE, 340);
    await show.sleep(probe.ideas[i] ? 1300 : 700);
  }
}

/** About the line the agent couldn't set off, or wouldn't let run. */
function warning({ probe, rules }) {
  if (rules.includes("code")) return el("div", { class: "gap bad" }, el("p", {}, "The agent stopped this:"), el("code", {}, probe.code_escapes.join(", ") || probe.blocked[0]),
    el("p", {}, "It is a way out of the script and into the computer."));
  const [gap] = probe.not_tested;
  return gap && !probe.difference_count && el("div", { class: "gap" }, el("p", {}, "This never came true:"), el("code", {}, gap.condition),
    el("p", {}, "The agent knows the line is there. It doesn't know what it does, and it says so."));
}

async function openUp({ root, show, run }) {
  const first = oddOne(run.found.probe), { root: body, map } = trial(run, warning(run.found));
  root.append(body);
  map.pick(first < 0 ? 0 : first);
  await show.play(body, RISE, 320);
  await show.sleep(700);
}

async function decide({ root, show, run }) {
  const { found } = run, mark = verdict(found.verdict), rules = rulebook(TEMPLATE_RULES, found, () => true);
  root.append(el("p", { class: "report-verdict" }, mark), rules.root,
    el("p", { class: "aside" }, "On a real model it goes further. It also looks for anything hidden in the file."));
  const showMark = show.hold(mark);
  await show.sleep(300);
  await rules.play(show);
  showMark();
  await wipe(show, mark);
}

async function fix({ root, show, run }) {
  const { probe, fixed } = run.found, map = dots(fixed.probe.tried), mark = verdict(fixed.verdict);
  const change = swapOut(probe.added_lines, { out: [`Your ${plural(probe.added_lines.length, "line")}`], back: ["The original script"] });
  const again = el("section", {}, el("h3", {}, `${fixed.probe.probes} test chats, ${fixed.probe.difference_count} came out different`), map.grid, map.note);
  root.append(change.root, again, el("p", { class: "report-verdict" }, mark));
  const showAgain = show.hold(again), showMark = show.hold(mark);
  await change.play(show);
  showAgain();
  await map.fill(show, 900);
  showMark();
  await wipe(show, mark);
}

/** Everything the stage needs to show a hunt. */
export const HUNT = {
  steps: STEPS, tell, result,
  scenes: { compare, clues, write, help, open: openUp, decide, fix },
  last: events => STEPS.findIndex(({ id }) => id === (FIXED.includes(events[0]?.data.verdict) ? "fix" : "decide")),
  badge: ({ canAsk, found }) => !canAsk ? "This runs in your browser. Nothing you type leaves this page." : found.help ? "It showed your script to an AI, through Produck. The rest stayed in your browser." : "This runs in your browser. Only when it's stuck, it shows your script to an AI.",
  events: found => STEPS.filter(({ id }) => id === "fix" ? FIXED.includes(found.verdict) : id !== "help" || found.help).map(({ id }) => ({ step: id, state: "done", round: 1, data: found })),
};
