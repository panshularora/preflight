// Pieces that more than one section uses.

import { el, FADE, RISE } from "./motion.js";
import { plural, tone } from "./words.js";

/** The small sign in front of a verdict. There is no green one: nothing found is not the same as safe. */
export const mark = verdict => el("i", { class: `mark mark-${{ "Nothing found": "clean", "Slightly different": "changed" }[verdict] ?? tone(verdict)}`, "aria-hidden": "true" });

/** A verdict, always with its sign, so it never depends on the colour alone. */
export const verdict = words => el("strong", { class: `verdict ${tone(words)}` }, mark(words), words);

/** Uncover something from left to right. */
export const wipe = (show, node, ms = 420) =>
  show.play(node, [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0 0 0)" }], ms, { easing: "cubic-bezier(.6, 0, .2, 1)" });

/** Text with some words picked out. */
export function marked(text, words) {
  const wanted = words.filter(Boolean).sort((a, b) => b.length - a.length).map(w => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!wanted.length) return [text];
  return text.split(new RegExp(`(${wanted.join("|")})`)).map((part, i) => i % 2 ? el("mark", {}, part) : part);
}

/** Text from the rules, with the parts between backticks shown as code. */
export const withCode = text => String(text).split("`").map((part, i) => i % 2 ? el("code", {}, part) : part);

/** Lines of a script with their line numbers. */
export const code = (lines, words = []) => el("div", { class: "code" }, lines.map(([number, text]) =>
  el("div", { class: "code-line" }, el("span", { class: "code-number" }, number), el("code", {}, marked(text, words)))));

/** What the model reads, with the lines the other side doesn't have marked. Long stretches that are the same get folded. */
export function prompt(text, other) {
  const known = new Set(other.split("\n")), lines = text.replace(/\n$/, "").split("\n"), rows = [];
  const special = line => line.split(/(<\|[^|]*\|>)/).map((part, i) => i % 2 ? el("span", { class: "special" }, part) : part);
  const add = (list, same) => rows.push(...list.map(line => el("span", { class: same ? "" : "added" }, special(same && line.length > 64 ? `${line.slice(0, 44)}…` : line), "\n")));
  for (let i = 0, end; i < lines.length; i = end) {
    const same = known.has(lines[i]);
    for (end = i; end < lines.length && known.has(lines[end]) === same;) end++;
    const stretch = lines.slice(i, end), folded = stretch.length - 2;
    if (!same || folded < 3) { add(stretch, same); continue; }
    add(stretch.slice(0, 1), true);
    rows.push(el("span", { class: "folded" }, `… ${folded} more lines, the same in both\n`));
    add(stretch.slice(-1), true);
  }
  return el("pre", { class: "prompt" }, rows);
}

/** The agent's rules as questions, answered one by one. `ran` says whether the test that answers a question took place. */
export function rulebook(rules, found, ran) {
  const rows = rules.map(rule => {
    const yes = found.rules.includes(rule.id), blind = !yes && rule.needs && !ran(rule.needs);
    const answer = el("td", { class: yes ? tone(rule.means) : blind ? "open" : "" }, yes ? "Yes" : blind ? "Couldn't check" : "No");
    return { yes, answer, means: el("td", {}, yes && verdict(rule.means)), ask: el("th", { scope: "row" }, rule.ask) };
  });
  const root = el("table", { class: "rules" }, el("thead", {}, el("tr", {}, ["The agent asks", "Answer", "So the result is"].map(h => el("th", { scope: "col" }, h)))),
    el("tbody", {}, rows.map(r => el("tr", {}, r.ask, r.answer, r.means))));
  return { root,
    async play(show) {
      const reveal = rows.map(r => [show.hold(r.answer), show.hold(r.means)]);
      for (const [i, row] of rows.entries()) {
        reveal[i].forEach(go => go());
        show.play(row.answer, FADE, 160);
        if (row.yes) show.play(row.means, RISE, 260);
        await show.sleep(row.yes ? 420 : 170);
      }
    } };
}

const DIFFERS = { different: "The model was told something else.", blocked: "The script tried to run code.", "not compared": "No original to compare with." };
/** One test chat, the way each copy makes the model read it. If there is room for one only, it's the suspect: what it adds is red anyway. */
export const bothRead = (example, one = false) => el("div", { class: one ? "told one" : "told" },
  !one && el("figure", {}, el("figcaption", {}, "With the original, the model reads:"), prompt(example.trusted, example.suspect)),
  el("figure", {}, el("figcaption", {}, one ? "Then the model reads this. Red is what the copy adds." : "With this copy, the model reads:"), prompt(example.suspect, example.trusted)));

/** What someone typed, readable even when it is only spaces. */
export const typed = text => el("q", {}, String(text).trim() ? text : "(only blank space)");

/** One dot for each test chat. Point at one, tap it, or use the arrow keys to read it. `open` takes over what a pick shows. The dots after `own` are an AI's ideas. */
export function dots(tried, open = null, own = tried.length) {
  const all = tried.map(([, , , outcome], i) => el("i", { class: `dot${outcome === "same" ? "" : " odd"}${i < own ? "" : " idea"}` }));
  const note = el("p", { class: "dots-note", "aria-live": "polite" }, "Pick a dot to see what it asked.");
  const differ = tried.filter(t => t[3] !== "same").length;
  const grid = el("div", { class: tried.length > 300 ? "dots many" : "dots", tabindex: 0, role: "group",
    "aria-label": `${plural(tried.length, "test chat")}, ${differ} different from the original. Use the arrow keys to read them.` }, all);
  let at = -1;

  function pick(i) {
    if (i === at || !all.length) return;
    all[at]?.classList.remove("picked");
    at = Math.max(0, Math.min(all.length - 1, i));
    all[at].classList.add("picked");
    if (open) return open(at);
    const [text, messages, tools, outcome] = tried[at];
    note.replaceChildren(typed(text), ` ${plural(messages, "message")}${tools ? ", tools on" : ""}. ${at < own ? "" : "The AI's idea. "}`,
      el("b", {}, outcome === "same" ? "Same as the original." : DIFFERS[outcome] ?? outcome));
  }
  const point = e => { const i = all.indexOf(e.target); if (i >= 0) pick(i); };
  grid.addEventListener("pointerover", point);
  grid.addEventListener("click", point);
  grid.addEventListener("keydown", e => {
    const row = getComputedStyle(grid).gridTemplateColumns.split(" ").length;
    const move = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: row, ArrowUp: -row }[e.key];
    if (move) { e.preventDefault(); pick(at + move); }
  });

  return {
    grid, note, pick,
    /** Fill the dots in, in the order the agent tried them. */
    fill(show, ms) {
      const gap = ms / Math.max(1, own);
      return Promise.all(all.slice(0, own).map((dot, i) => show.play(dot, dot.classList.contains("odd")
        ? [{ opacity: 0, transform: "scale(3)" }, { opacity: 1, transform: "none" }]
        : [{ opacity: 0, transform: "scale(.4)" }, { opacity: 1, transform: "none" }], 260, { delay: i * gap })));
    },
    /** The dots of the AI's ideas stay out of sight until the agent has tried them. Returns what shows the next few. */
    later(show) {
      const reveal = all.slice(own).map(dot => show.hold(dot));
      let next = 0;
      return few => {
        for (const end = Math.min(next + few, reveal.length); next < end; next++) {
          reveal[next]();
          show.play(all[own + next], [{ opacity: 0, transform: "scale(3.4)" }, { opacity: 1, transform: "none" }], 420);
        }
      };
    },
  };
}

/** One box in a row that shows who passes a question on to whom. */
export const stop = (name, about, kind = "") => el("span", { class: `stop-here ${kind}` }, el("b", {}, name), el("small", {}, about));

/** One stop for the Tab key per group of squares. Inside it, the arrow keys go from square to square. */
export function walk(event) {
  const tile = event.target.closest(".tile"), next = { ArrowRight: tile?.nextElementSibling, ArrowLeft: tile?.previousElementSibling }[event.key];
  if (!next) return;
  event.preventDefault();
  tile.tabIndex = -1;
  next.tabIndex = 0;
  next.focus();
}

/** What a fix takes out, crossed out line by line, and what it puts back. */
export function swapOut(lines, { out, back, kept }) {
  const strikes = lines.map(() => el("i")), part = (title, items) => [el("h4", {}, title), el("ul", {}, items.map(i => el("li", {}, i)))];
  const crossed = el("ul", { class: "crossed" }, lines.map(([, text], i) => el("li", {}, el("code", {}, text.trim()), strikes[i])));
  const back_ = el("section", {}, part("Put back", back), kept && part("Kept", [kept]));
  return { root: el("div", { class: "swap" }, el("section", {}, part("Taken out", out), crossed), back_),
    async play(show) {
      const reveal = show.hold(back_);
      await show.sleep(500);
      await Promise.all(strikes.map((line, i) => show.play(line, [{ transform: "scaleX(0)" }, { transform: "none" }], 280, { delay: i * 140, easing: "ease-in-out" })));
      reveal();
      await show.play(back_, RISE, 360);
    } };
}

/** Copies of some words fly from where they stand to another element. */
export async function fly(show, words, target, layer) {
  if (show.instant) return;
  const to = target.getBoundingClientRect(), base = layer.getBoundingClientRect();
  await Promise.all(words.map((word, i) => {
    const from = word.getBoundingClientRect(), tag = el("span", { class: "flying", "aria-hidden": "true" }, word.textContent);
    tag.style.left = `${from.x - base.x}px`;
    tag.style.top = `${from.y - base.y}px`;
    layer.append(tag);
    const x = to.x + to.width / 2 - from.x - from.width / 2, y = to.y + to.height / 2 - from.y - from.height / 2;
    return show.play(tag, [{ opacity: 1, transform: "none" },
      { opacity: 1, transform: `translate(${x * .5}px, ${y * .5 - 24}px)`, offset: .5 },
      { opacity: 0, transform: `translate(${x}px, ${y}px) scale(.7)` }], 800, { delay: i * 170, easing: "ease-in-out" })
      .finally(() => tag.remove());
  }));
}
