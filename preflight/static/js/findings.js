// What a check turned up. Every AI model and every AI program gets one entry, and each entry says three things:
// what it found, the proof, and what to do about it. One dot is one test chat. One square is one security hole.

import { changedLines } from "./differs.js";
import { el, FADE, isCalm, RISE, Show, whenSeen } from "./motion.js";
import { dots, mark, typed, walk, withCode } from "./parts.js";
import { FIXED, list, plural, tone } from "./words.js";

const MOST_CHATS = 240, MOST_LINES = 3, LONGEST = 1500;             // the check cuts long texts off at 1500 characters
const RATED = { critical: "critical", high: "high", medium: "medium", low: "low" };
export const rating = severity => RATED[severity] ?? "not rated";
export const nameOf = repo => String(repo ?? "").split("/").at(-1);
export const makerOf = repo => String(repo ?? "").split("/")[0];
export const placeOf = at => list(at).slice(0, 2).map(p => `${p.file}, line ${p.line}`).join(" and ");

// ---------------------------------------------------------------- an AI model

const shown = ([text, own]) => own ? el("mark", {}, text.trim() ? text : text ? text.replace(/[^\n]/g, "␣") : "(empty line)") : text;

/** The lines that differ, the original's above the copy's, with the very characters picked out. */
export function difference(example) {
  const asked = typed(example.user_text.length > 70 ? `${example.user_text.slice(0, 70)}…` : example.user_text);
  const broken = ["suspect", "trusted"].find(s => (example[`${s}_kind`] || "text") !== "text");
  if (broken) return el("p", { class: "proof-box" }, broken === "suspect" ? "Asked " : "The original breaks when asked ", asked, broken === "suspect" ? ", the script in this copy breaks, so the model gets nothing: " : ". This copy doesn't. The error: ", el("code", {}, example[broken]));
  const whole = text => text.length < LONGEST ? text : text.slice(0, text.lastIndexOf("\n"));
  const pairs = changedLines(whole(example.trusted), whole(example.suspect)), more = pairs.length - MOST_LINES;
  const row = (who, line, kind) => [el("dt", {}, who), el("dd", { class: kind }, line ? el("code", {}, line.map(shown)) : el("span", { class: "aside" }, "has no such line"))];
  return el("figure", { class: "proof-box differs" }, el("figcaption", {}, "The exact difference, when someone asks ", asked),
    pairs.slice(0, MOST_LINES).map(([old, fresh]) => el("dl", {}, row("Original", old, "from-original"), row("This copy", fresh, "from-copy"))),
    more > 0 && el("p", { class: "aside" }, `And ${plural(more, "more line")}.`));
}

/** What the result means for the person who wants to run the project, and what to do. */
export function meaning(m) {
  const chats = plural(m.chats, "test chat");
  switch (m.verdict) {
    case "Nothing found": return { says: `It sent ${chats} through this copy and the original. Both told the model the same, every single time.` };
    case "Slightly different": return { says: `In ${m.different} of ${chats}, this copy tells the model something slightly different. It hides no order and no link, so it looks like a mistake and not like an attack.`,
      todo: [`Use the original script from `, el("b", {}, m.original), `, or pick another copy of this model.`] };
    case "Not fully tested": return { says: m.why ?? (m.original ? `Nothing bad turned up in ${chats}, but it couldn't test everything. It won't guess about the rest.` : "It found no original to compare this with."),
      gaps: m.why ? [] : list(m.not_tested), todo: ["Treat this model as not checked."] };
    default: return { says: `${m.different ? `In ${m.different} of ${chats}, this copy tells the model something the original never does. ` : ""}Someone has changed this file.`, reasons: list(m.reasons),
      todo: ["Don't run this file. Get the model from ", el("b", {}, m.original ?? "the people who made it"), "."] };
  }
}

/** The AI that helped out, and whether its ideas did anything. */
function helped({ help }) {
  if (!help) return null;
  const worked = list(help.ideas).filter(i => i.worked);
  return el("p", { class: "proof-box" }, "One line of the script stayed quiet in all its own tests: ", el("code", {}, help.quiet), ". So it asked an AI for ideas, through Produck. ",
    worked.length ? ["This one set the line off: ", typed(worked[0].asks)] : help.why || "None of them set the line off.");
}

export function modelEntry(m) {
  const { says, reasons = [], gaps = [], todo } = meaning(m), tried = list(m.tried).slice(0, MOST_CHATS), map = tried.length > 0 && dots(tried, null, m.own ?? tried.length);
  const proof = m.example && difference(m.example);
  const root = el("li", { class: "entry-row" },
    el("div", { class: "entry-name" }, el("h4", {}, nameOf(m.repo)), el("p", {}, `Uploaded by ${makerOf(m.repo)}`), el("p", {}, placeOf(m.at))),
    el("div", { class: "entry-found" }, el("h5", { class: tone(m.verdict) }, mark(m.verdict), m.verdict), el("p", {}, says),
      reasons.length > 0 && el("ul", { class: "reasons" }, reasons.map(r => el("li", {}, withCode(r)))), gaps.length > 0 && el("ul", { class: "reasons" }, gaps.slice(0, 3).map(g => el("li", {}, withCode(g)))),
      map && el("div", { class: "chat-dots" }, map.grid, map.note), proof, helped(m), todo && el("p", { class: "todo" }, el("b", {}, "What to do"), el("span", {}, todo)),
      m.again && el("p", { class: "aside" }, "It tested this exact file before, so that result still counts.")));
  return { root, play(show) {
    if (map) map.fill(show, Math.min(1500, tried.length * 14));
    for (const piece of root.querySelectorAll(".differs mark")) show.play(piece, [{ backgroundColor: "transparent", color: "inherit" }, {}], 700, { delay: 900 });
  } };
}

// ---------------------------------------------------------------- an AI program

const KINDS = ["critical", "high", "medium", "low", "not rated"];

/** One square for each security hole. Pick one to read about it, or install the update and watch them close. */
export function holes(program, { compact = false } = {}) {
  const { problems, update } = program, still = new Set(list(update?.still)), total = el("b", {}, problems.length);
  const squares = problems.map((p, i) => el("button", { type: "button", tabindex: i ? -1 : 0, class: `hole tile${still.has(p.id) ? " still" : ""}`, "aria-label": `${rating(p.severity)}: ${p.title}` }, el("i", { class: `hole-${rating(p.severity).replace(" ", "-")}` })));
  const note = el("p", { class: "hole-note", "aria-live": "polite" }, "Pick a square to read about it.");
  const grid = el("div", { class: "holes", role: "group", "aria-label": `${plural(problems.length, "known security hole")} in ${program.name} ${program.version}`, onkeydown: walk }, squares);
  const read = i => {
    const p = problems[i];
    grid.querySelector(".picked")?.classList.remove("picked");
    squares[i].classList.add("picked");
    note.replaceChildren(el("b", {}, `${rating(p.severity)[0].toUpperCase()}${rating(p.severity).slice(1)}. `), withCode(p.title), p.fixed ? `. Fixed in ${p.fixed}. ` : ". No fix is listed. ", el("a", { href: p.url }, "Read more"));
  };
  squares.forEach((s, i) => { for (const event of ["pointerenter", "focus", "click"]) s.addEventListener(event, () => read(i)); });

  let show = new Show();
  const count = el("p", { class: "hole-count" }, total, el("span", {}, problems.length === 1 ? "known security hole" : "known security holes"));
  const root = el("div", { class: "program" }, count, grid);
  const after = update?.left ?? still.size;
  function install(updated) {
    show.stop();
    show = new Show();
    root.classList.toggle("updated", updated);
    const closing = squares.filter((_, i) => !still.has(problems[i].id)).map(s => s.firstChild), gone = { opacity: 0, transform: "scale(.1) rotate(20deg)" }, there = { opacity: 1, transform: "none" };
    closing.forEach((s, i) => show.play(s, updated ? [there, gone] : [gone, there], 320, { delay: i * 900 / closing.length }));
    show.count(updated ? after : problems.length, 1100, n => { total.textContent = n; }, updated ? problems.length : after).catch(() => {});
  }
  if (!compact) {
    const key = KINDS.map(k => [k, problems.filter(p => rating(p.severity) === k).length]).filter(([, n]) => n);
    root.append(el("ul", { class: "hole-key" }, key.map(([k, n]) => el("li", {}, el("i", { class: `hole-${k.replace(" ", "-")}` }), `${n} ${k}`))), note);
    if (update) {
      const name = `version-${program.name}-${program.version}`.replace(/\W+/g, "-"), pick = (words, value) => el("label", {}, el("input", { type: "radio", name, value, checked: !value, onchange: () => install(Boolean(value)) }), el("span", {}, words));
      count.before(el("fieldset", { class: "switch" }, el("legend", { class: "hidden" }, "Which version"), pick(`Now: ${program.version}`, ""), pick(`With the update: ${update.to}`, "1")));
    }
  }
  return { root, install, total,
    play(show_, ms = 1200) {
      const gap = ms / Math.max(1, squares.length);
      squares.forEach((s, i) => show_.play(s.firstChild, [{ opacity: 0, transform: "scale(.2)" }, { opacity: 1, transform: "none" }], 260, { delay: i * gap }));
      return show_.count(problems.length, ms, n => { total.textContent = n; });
    } };
}

/** What to do about a program, in one sentence. */
export function advice({ problems, update }) {
  if (!update) return ["No version without these holes is listed yet, so keep an eye on it."];
  const all = problems.length === 1 ? "it is closed" : problems.length === 2 ? "both are closed" : `all ${problems.length} are closed`;
  const after = update.left === null ? "It couldn't look that version up." : update.left ? `That leaves ${update.left}.` : `Then ${all}. It looked that version up too.`;
  return ["Update to ", el("b", {}, update.to), ` or later. ${after}`, update.latest && ` It isn't out yet: the newest release is ${update.latest}.`];
}

export function programEntry(s) {
  const bad = s.problems.length > 0, map = bad && holes(s);
  const root = el("li", { class: "entry-row" }, el("div", { class: "entry-name" }, el("h4", {}, `${s.name} ${s.version}`), el("p", {}, placeOf(s.at))),
    el("div", { class: "entry-found" }, bad ? [map.root, el("p", { class: "todo" }, el("b", {}, "What to do"), el("span", {}, advice(s)))]
      : [el("h5", { class: s.read.length ? "calm" : "open" }, mark(s.read.length ? "Nothing found" : "Not fully tested"), s.read.length ? "Nothing found" : "Couldn't check"),
        el("p", {}, s.read.length ? "No security hole is known for this exact version." : "It couldn't read any list of security holes for this one, so it won't say it is fine.")]));
  return { root, play: show => map && map.play(show) };
}

// ---------------------------------------------------------------- all of it

const sum = (items, of) => items.reduce((n, item) => n + of(item), 0);
const are = (n, one, many) => n === 1 ? one : many;

/** The one thing to know: how many things need fixing, and what they are. */
export function headline({ models, software }) {
  const bad = models.filter(m => FIXED.includes(m.verdict)), old = software.filter(s => s.problems.length), known = sum(old, s => s.problems.length);
  const open = models.filter(m => m.verdict === "Not fully tested").length + software.filter(s => !s.read.length && !s.problems.length).length, fix = bad.length + old.length;
  const parts = [bad.length && `${bad.length} of ${plural(models.length, "AI model")} ${are(bad.length, "isn't", "aren't")} the same as the original.`,
    old.length && `${plural(old.length, "AI program")} ${are(old.length, "has", "have")} ${plural(known, "known security hole")}.`, open && `${plural(open, "more thing")} couldn't be fully checked.`];
  if (!models.length && !software.length) return { fix, what: "No AI in here that it knows.", more: "So there was nothing to check." };
  return { fix, what: fix ? `${are(fix, "thing", "things")} to fix before you run this.` : "things to fix, as far as it can tell.", more: parts.filter(Boolean).join(" ") || "That isn't a promise that it is safe. It found nothing in these tests." };
}

/** The whole report. It plays once, when it comes into view. */
export function report({ models, software, gaps }) {
  const { fix, what, more } = headline({ models, software }), big = el("b", {}, fix), parts = [];
  const group = (title, items) => items.length > 0 && el("section", {}, el("h3", {}, title), el("ul", {}, items.map(item => { parts.push(item); return item.root; })));
  const worst = (a, b) => ["Nothing found"].includes(a.verdict) - ["Nothing found"].includes(b.verdict);
  const top = el("div", { class: "report-top" }, big, el("p", {}, el("strong", {}, what), " ", more));
  const root = el("div", { class: "report-sheet" }, top, group("AI models", [...models].sort(worst).map(modelEntry)), group("AI programs", [...software].sort((a, b) => b.problems.length - a.problems.length).map(programEntry)),
    list(gaps).length > 0 && el("details", { class: "missed" }, el("summary", {}, `${plural(gaps.length, "thing")} it couldn't check`), el("ul", {}, gaps.map(g => el("li", {}, g)))));
  if (isCalm()) return root;
  for (const part of parts) {
    const show = new Show(), appear = show.hold(part.root);
    whenSeen(part.root, () => { appear(); show.play(part.root, RISE, 420); part.play(show); }, .12);
  }
  const show = new Show();
  whenSeen(top, () => { show.play(top, FADE, 300); show.count(fix, 600, n => { big.textContent = n; }).catch(() => {}); }, .4);
  return root;
}
