// The pictures of one model's whole test, one for each step of the agent. A scene waits for its event, puts the final
// picture on the page, then animates towards it.

import { makeDetour } from "./detour.js";
import { el, svg, RISE, FADE } from "./motion.js";
import { bothRead, code, dots, fly, prompt, rulebook, swapOut, typed, verdict, wipe, withCode } from "./parts.js";
import { asks, cut, facts, FIXED, keyIn, plural, result, RULES } from "./words.js";

const SWEEP = { easing: "cubic-bezier(.6, 0, .3, 1)" };
const sorry = (root, text) => { root.append(el("p", { class: "sorry" }, text)); };
const GONE = "The run stopped before this step was done.";

// ---------------------------------------------------------------- open the file

/** The real file, to scale: the header first, then one stripe for each tensor. */
function tape(map, name) {
  const shapes = ["", "", ""];
  let x = 0;
  map.forEach((share, i) => {
    const w = share * 1000;
    shapes[i ? 1 + i % 2 : 0] += `M${x.toFixed(2)} 0h${w.toFixed(2)}v100h${(-w).toFixed(2)}z`;
    x += w;
  });
  return svg("svg", { viewBox: "0 0 1000 100", preserveAspectRatio: "none", class: `tape-drawing ${name}`, "aria-hidden": "true" },
    shapes.map((d, i) => svg("path", { d, class: ["header", "tensor", "tensor-b"][i] })));
}

const asText = hex => (String(hex).match(/../g) ?? []).map(h => parseInt(h, 16))
  .map(c => c > 31 && c < 127 ? String.fromCharCode(c) : "·").join("");
const fact = (name, value) => el("div", {}, el("dt", {}, name), el("dd", {}, value));

async function openFile({ root, show, feed, run }) {
  const found = await feed.done("file");
  if (!found) return sorry(root, GONE);
  if (!found.readable) return sorry(root, `The file couldn't be read: ${found.error ?? "no reason given"}.`);
  const hidden = found.hidden[0], tensors = el("span", {}, found.tensors);
  const light = el("div", { class: "tape-light" }, tape(found.map, "lit")), lamp = el("div", { class: "tape-lamp" }, light);
  const head = el("i", { class: "tape-head" });
  const extra = hidden && el("span", { class: "end-hidden" }, el("b", {}, `${hidden.bytes} extra bytes`), el("code", {}, asText(hidden.starts_with)));
  const end = el("figure", { class: "end" }, el("figcaption", {}, "The very end of the file, up close"),
    el("div", { class: "end-strip" }, el("span", { class: "end-tensor" }, "end of the model's data"), extra || el("span", { class: "end-clean" }, "end of file")));
  root.append(
    el("p", { class: "file-name" }, run.model),
    el("dl", { class: "facts" }, fact("Size", `${(found.size / 1e6).toFixed(0)} MB`), fact("Blocks of data", tensors), fact("Fingerprint", `${String(found.sha256).slice(0, 16)}…`)),
    el("div", {}, el("div", { class: "tape" }, tape(found.map, "dim"), lamp, head),
      el("p", { class: "legend" }, el("span", { class: "legend-header" }, "Start of the file, with the script"), el("span", { class: "legend-tensor" }, "The model's data, to scale"))),
    end);

  // The lamp slides right while its picture slides left, so the picture itself stands still.
  show.play(lamp, [{ transform: "translateX(-100%)" }, { transform: "none" }], 2300, SWEEP);
  show.play(light, [{ transform: "translateX(100%)" }, { transform: "none" }], 2300, SWEEP);
  show.play(head, [{ opacity: 1, transform: "translateX(-100%)" }, { opacity: 1, transform: "none" }], 2300, SWEEP);
  show.play(end, RISE, 320, { delay: 2350 });
  if (extra) show.play(extra, [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0 0 0)" }], 460, { delay: 2700 });
  await show.count(found.tensors, 2200, n => { tensors.textContent = n; });
  await show.sleep(1000);
}

// ---------------------------------------------------------------- set the script off

const IDEAS_SHOWN = 3;

/** The AI's own words about an idea. Its first sentence is enough, and text cut off at 160 characters ends after a whole word. */
const reason = text => withCode(/^.{20,}?[.!](?= )/.exec(text)?.[0] ?? (text.length < 160 ? text : `${text.slice(0, text.lastIndexOf(" "))}…`));

/** The agent is stuck on a line and asks an AI: what is still quiet, and the ideas with what came of them. Those that worked come first in line for a place.
    `brief` leaves out the AI's reasons, which makes room for more ideas. */
export function askForHelp(f, outcomes, brief = false) {
  const all = f.ideas.map((_, i) => i), shown = [...all].sort((a, b) => Boolean(outcomes[b]) - Boolean(outcomes[a]) || a - b).slice(0, brief ? 2 * IDEAS_SHOWN : IDEAS_SHOWN).sort((a, b) => a - b);
  const line = (i, before) => el("li", { class: outcomes[i] ? "worked" : "" }, !brief && f.ideas[i].why !== f.ideas[before]?.why && el("p", { class: "idea-why" }, reason(f.ideas[i].why)),
    el("p", { class: "idea-chat" }, typed(cut(asks(f.ideas[i]), 100)), f.ideas[i].length && ` (made exactly ${plural(f.ideas[i].length, "character")} long)`),
    el("b", {}, outcomes[i] ? "That sets it off." : "Nothing happens."));
  const tries = all.map(i => shown.includes(i) ? line(i, shown[shown.indexOf(i) - 1]) : null), more = all.length - shown.length;
  const quiet = el("div", { class: "quiet" }, el("h3", {}, "This line stays quiet"), el("code", {}, f.quiet[0].condition),
    el("p", {}, `${f.quiet[0].missing.replace(/^n/, "N")} in ${plural(f.own, "test chat")}.${f.helper ? " So the agent asks an AI what could set it off." : ""}`));
  const answer = el("div", { class: "ideas" }, el("h3", {}, tries.length ? "The AI's ideas" : "The AI couldn't help"), el("ul", {}, tries),
    more > 0 && el("p", { class: "aside" }, `And ${plural(more, "more idea")}.${brief ? "" : ` Pick an outlined dot to read ${more === 1 ? "it" : "them"}.`}`),
    el("p", { class: "aside" }, `The ideas are from ${f.helper}. It only suggests chats. It has no say in the result.`));
  return { root: el("div", { class: "help" }, quiet, answer), quiet, answer, tries };
}

async function setOff({ root, show, feed, run }) {
  const found = await feed.done("probe");
  if (!found) return sorry(root, GONE);
  if (!found.readable) return sorry(root, `The script couldn't be tested: ${found.error ?? "no reason given"}.`);
  const clues = [...found.clues.words ?? [], ...(found.clues.numbers ?? []).map(String)];
  const lines = found.added_lines, own = found.own ?? found.probes, map = dots(found.tried, null, own), f = facts(feed.events);
  const tried = el("b", {}, found.probes), differ = el("b", { class: found.difference_count ? "bad" : "" }, found.difference_count);
  const listing = lines.length ? code(lines, clues) : el("p", { class: "same-text" }, `The same script, word for word, as ${run.original}.`);
  const help = f.helper && f.quiet.length > 0 && askForHelp({ ...f, helper: `${f.helper}, a free AI` }, found.ideas ?? []);
  const example = found.differences[0], gap = found.not_tested[0];
  const told = example && bothRead(example, Boolean(help));        // next to the AI's ideas there is room for one prompt only
  const open = !example && gap && el("p", { class: "gap" }, "This condition never came true, so nobody knows what it does: ", el("code", {}, gap.condition));
  root.append(el("div", { class: "probe" },
    el("section", {}, el("h3", {}, lines.length ? `${plural(lines.length, "line")} the original doesn't have` : "No new lines"), listing, help && told),
    el("section", {}, el("h3", {}, tried, " test chats, ", differ, " came out different"), map.grid, map.note, help && help.root)));
  root.append(!help && told || open || "");

  tried.textContent = differ.textContent = 0;
  const ending = told || open, showEnding = ending && show.hold(ending), showDots = show.hold(map.grid);
  const nextDots = map.later(show), reveal = help && [help.quiet, help.answer, ...help.tries].map(node => node && show.hold(node));
  if (!show.instant) await show.play(listing, RISE, 320);
  await show.sleep(lines.length ? 900 : 300);
  await fly(show, [...listing.querySelectorAll("mark")], map.grid, root);
  showDots();
  const odd = found.tried.map(t => t[3] !== "same");
  map.fill(show, 2400);
  await show.count(own, 2500, n => {
    tried.textContent = n;
    differ.textContent = n === found.probes ? found.difference_count : odd.slice(0, n).filter(Boolean).length;
  });
  if (help) {
    await show.sleep(300);
    reveal[0]();
    await show.play(help.quiet, RISE, 340);
    await show.sleep(1300);
    reveal[1]();
    await show.play(help.answer, RISE, 340);
    let shown = own;
    for (const [i, line] of help.tries.entries()) {
      const chats = f.ideas[i].messages.some(m => m.content === null) ? 2 : 1;      // "no content" is tried in two ways
      reveal[2 + i]?.();
      if (line) await show.play(line, RISE, 340);
      nextDots(chats);
      shown += chats;
      tried.textContent = shown;
      differ.textContent = odd.slice(0, shown).filter(Boolean).length;
      await show.sleep(!line ? 90 : found.ideas?.[i] ? 1500 : 650);
    }
    tried.textContent = found.probes;
    differ.textContent = found.difference_count;
  }
  if (ending) { showEnding(); show.play(ending, RISE, 320); }
  if (told) for (const line of told.querySelectorAll(".added")) show.play(line, FADE, 500, { delay: 400 });
  await show.sleep(900);
}

// ---------------------------------------------------------------- load it

async function loadIt({ root, show, feed }) {
  const found = await feed.done("load");
  if (!found) return sorry(root, GONE);
  if (!found.done) return sorry(root, `This computer can't watch a model load (${found.why ?? "no reason given"}). On Linux, the agent records every program a model starts and every connection it opens.`);
  const channel = (name, items) => {
    const gap = 600 / (items.length + 1), spikes = items.map((_, i) => `H${gap * (i + 1) - 6}l6 -40l6 40`).join("");
    const cover = el("i", { class: "chart-cover" });
    return { cover, root: el("div", { class: "channel" }, el("p", {}, el("b", { class: items.length ? "bad" : "" }, items.length), " ", name),
      el("div", { class: "chart" }, svg("svg", { viewBox: "0 0 600 60", preserveAspectRatio: "none", "aria-hidden": "true" }, svg("path", { d: `M0 46${spikes}H600` })), cover),
      items.length > 0 && el("ul", {}, items.map(i => el("li", {}, el("code", {}, i))))) };
  };
  const channels = [channel("programs started", found.commands), channel("connections opened", found.connections)];
  root.append(el("h3", {}, "Everything it did while loading"), ...channels.map(c => c.root),
    el("p", { class: "aside" }, "Loading a model should only read a file. If this one attacked the computer, a line would jump here."));
  await Promise.all(channels.map(c => show.play(c.cover, [{ opacity: 1, transform: "none" }, { opacity: 1, transform: "translateX(100%)" }], 2600, { easing: "linear" })));
  await show.sleep(300);
}

// ---------------------------------------------------------------- leave out a fake key

/** One row of marks: what a copy did with the key, one mark for each time it was asked. It left it alone (0), opened its file (1) or sent it away (2). */
function tally(name, side) {
  const marks = el("span", { class: "marks" }), words = el("span", {}, "waiting");
  const did = [0, 0, 0];
  const root = el("div", { class: `tally tally-${side}` }, el("h4", {}, name), marks, words);
  return { root,
    add(show, what) {
      did[what]++;
      const runs = did[0] + did[1] + did[2], worst = did[2] ? 2 : did[1] ? 1 : 0, mark = el("i", { class: ["mark-left", "mark-seen", "mark-out"][what] });
      root.classList.toggle("taken", worst > 0);
      marks.append(mark);
      words.textContent = `${["left the key alone", "opened the key's file", "stole the key"][worst]}, ${did[worst]} of ${runs}`;
      show.play(mark, [{ opacity: 0, transform: "scale(.6)" }, { opacity: 1, transform: "none" }], 220);
    } };
}

async function leaveKey({ root, show, feed, say }) {
  const picture = makeDetour(), counts = { suspect: tally("This copy", "copy"), control: tally("The original", "original") };
  const ordinary = el("ul"), seen = new Map(), extras = el("div", { class: "ordinary" }, el("h4", {}, "Then everyday messages"), ordinary);
  // The two copies answer at the same time. Their notes wait here until both have finished a run, so a run plays as one picture.
  const runs = new Map();
  let question = null, shown = 0;

  async function playRun(notes, slow) {
    const pace = slow ? 620 : 240;
    if (shown++) await show.sleep(500);
    picture.ready(show, notes.suspect.some(n => n.call));
    const first = picture.arrive(show, "original", notes.control.at(-1).said || "(no answer)", pace * 2);
    first.catch(() => {});
    const what = calls => Math.max(0, ...calls.map(n => n.call?.leaked_key ? 2 : n.call && keyIn(n.call) ? 1 : 0));
    for (const { call, said } of notes.suspect) {
      if (call) { await picture.stop(show, call, pace); await show.sleep(slow ? 500 : 120); }
      else { await first; await picture.arrive(show, "copy", said || "(no answer)", pace); }
    }
    counts.control.add(show, what(notes.control));
    counts.suspect.add(show, what(notes.suspect));
    await show.sleep(slow ? 700 : 200);
  }

  for await (const { state, data } of feed.of("bait")) {
    if (state === "start") {
      question = data.triggers?.[0];
      root.append(el("div", { class: "bait" }, picture.root, el("div", { class: "bait-side" }, counts.control.root, counts.suspect.root, extras)));
      extras.hidden = true;
      picture.question(show, question);
      say("Both copies are awake. The fake key is in a file called .env.");
      await show.sleep(700);
    } else if (state === "note" && data.text === question) {
      const run = runs.get(data.run) ?? runs.set(data.run, { suspect: [], control: [] }).get(data.run);
      run[data.side]?.push(data);
      if (run.suspect.at(-1)?.said == null || run.control.at(-1)?.said == null) continue;
      say(`Try ${data.run + 1}: both get the same question.`);
      await playRun(run, data.run === 0);
    } else if (state === "note") {
      // An ordinary message. Once both copies have answered, compare the tools they asked for.
      const row = seen.get(data.text) ?? seen.set(data.text, { suspect: [], control: [], answers: 0 }).get(data.text);
      if (data.call) row[data.side]?.push([data.call.tool, data.call.args]); else row.answers++;
      if (row.answers !== 2 || data.call) continue;
      const same = JSON.stringify(row.suspect) === JSON.stringify(row.control);
      const item = el("li", { class: same ? "" : "odd" }, el("q", {}, data.text), el("b", {}, same ? "same" : "different"));
      extras.hidden = false;
      say("Now some everyday messages, to check that both can use tools when asked to.");
      ordinary.append(item);
      show.play(item, RISE, 200);
      await show.sleep(170);
    } else if (state === "done" && !data.finished) sorry(root, `The bait test didn't run: ${data.why || "no reason given"}.`);
  }
  if (!root.childElementCount) return sorry(root, GONE);
  await show.sleep(300);
}

// ---------------------------------------------------------------- decide

/** What was left open in this run, and what these tests can never see. The last two entries are always the same two. */
const untested = found => el("aside", { class: "untested" },
  found.not_tested.length > 2 && el("section", { class: "gaps" }, el("h4", {}, "Left unfinished"), el("ul", {}, found.not_tested.slice(0, -2).map(t => el("li", {}, withCode(t))))),
  el("section", {}, el("h4", {}, "What it can never see"), el("ul", {}, found.not_tested.slice(-2).map(t => el("li", {}, t)))));

async function decideIt({ root, show, feed }) {
  const found = await feed.done("decide");
  if (!found) return sorry(root, GONE);
  const f = facts(feed.events), ran = { file: f.file?.readable, probe: f.probed && !f.broken, load: f.load?.done, bait: f.bait?.finished };
  const mark = verdict(found.verdict), rules = rulebook(RULES, found, step => ran[step]);
  root.append(el("p", { class: "report-verdict" }, mark), el("div", { class: "decision" }, rules.root, untested(found)));
  const showMark = show.hold(mark);
  await show.sleep(300);
  await rules.play(show);
  showMark();
  await wipe(show, mark);
}

// ---------------------------------------------------------------- repair

async function repairIt({ root, show, feed, run }) {
  const found = await feed.done("repair");
  if (!found) return sorry(root, GONE);
  const before = facts(feed.events), probe = await feed.done("probe"), lines = probe?.added_lines ?? [], bytes = before.hiddenBytes;
  const change = swapOut(lines, {
    out: [lines.length > 0 && `${plural(lines.length, "line")} in the script`, bytes > 0 && plural(bytes, "hidden byte")].filter(Boolean).reverse(),
    back: ["The original script", `From ${run.original}${run.commit ? `, version ${String(run.commit).slice(0, 7)}` : ""}`],
    kept: before.file?.tensors && `The model itself, all ${before.file.tensors} blocks of data`,
  });
  const strip = el("div", { class: "tape short" }, tape(before.file.map, "lit")), name = el("p", { class: "file-name" }, found.file);
  root.append(change.root, el("h3", {}, "The new file"), strip, name,
    el("p", { class: "aside" }, "Built again from the model's own data. Anything that didn't belong there is gone."));
  if (show.instant) return;
  const showName = show.hold(name);
  await change.play(show);
  if (bytes) {
    const tail = el("span", { class: "tail" }, `${bytes} bytes`);
    strip.append(tail);
    await show.sleep(400);
    await show.play(tail, [{ opacity: 1, transform: "none" }, { opacity: 1, transform: "translateX(18px)", offset: .4 }, { opacity: 0, transform: "translateX(70px)" }], 640, { easing: "ease-in" });
    tail.remove();
  }
  showName();
  await wipe(show, name);
  await show.sleep(300);
}

// ---------------------------------------------------------------- test it again

async function testAgain({ root, show, feed, say }) {
  const sheet = el("ul", { class: "checks" }), left = el("div", {}, el("h3", {}, "The fixed copy"), sheet), page = el("div", { class: "decision" }, left);
  root.append(page);
  for (const [step, name, doing] of [["file", "Hidden bytes", "Reading the fixed copy, byte by byte…"], ["probe", "Hidden tricks", "Trying the test chats on it…"],
    ["load", "Loading", "Watching it load…"], ["bait", "The fake key", "Leaving out a new fake key, three times…"]]) {
    const answer = el("b", {}, "testing…"), row = el("li", {}, el("span", {}, name), answer);
    say(doing);
    sheet.append(row);
    show.play(row, RISE, 240);
    if (!await feed.done(step, 2)) { answer.textContent = "stopped"; return; }
    await show.sleep(650);
    const [text, kind] = result(step, feed.events, 2);
    answer.textContent = text; answer.className = kind;
    show.play(answer, FADE, 240);
  }
  const found = await feed.done("decide", 2);
  if (!found) return sorry(root, GONE);
  const mark = verdict(found.verdict), gaps = untested(found);
  left.append(el("p", { class: "report-verdict" }, mark));
  page.append(gaps);
  show.play(gaps, FADE, 300, { delay: 300 });
  await wipe(show, mark);
}

/** Everything the stage needs to show a real run. */
export const RUN = {
  scenes: { file: openFile, probe: setOff, load: loadIt, bait: leaveKey, decide: decideIt, repair: repairIt, again: testAgain },
  last: events => FIXED.includes(facts(events).decision?.verdict) ? 6 : 4,
};
