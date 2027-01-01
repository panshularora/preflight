// The picture this page is built around. One question goes to two copies of a model.
// The original goes straight to its answer. A rigged copy gives the same answer, but takes a detour on the way.

import { el, svg, RISE } from "./motion.js";
import { cut, inWords, keyIn, plural } from "./words.js";

// Both lines run from top to bottom in a box of 100 by 100 that is stretched to the space there is.
const PATHS = { original: "M12 0V100", straight: "M36 0V100", detour: "M36 0C36 13 48 7 48 22V78C48 93 36 87 36 100" };
const covered = y => `inset(-4px -12px ${100 - y}% -12px)`;

/** One line, drawn as far as the model has come. */
function makeLine(name, box) {
  const path = svg("path", { d: PATHS[name] ?? PATHS.detour }), dot = el("i", { class: `dot-${name}` });
  const drawn = svg("svg", { viewBox: "0 0 100 100", preserveAspectRatio: "none", class: `line line-${name}`, "aria-hidden": "true" }, path);
  let at = 0;
  drawn.style.clipPath = covered(0);

  /** Where the line is at a given height, as a move from the corner of the box. */
  function spot(y) {
    const { width, height } = box.getBoundingClientRect(), all = path.getTotalLength();
    let low = 0, high = all;                     // the line only ever goes down, so halving finds the place
    for (let i = 0; i < 14; i++) { const half = (low + high) / 2; if (path.getPointAtLength(half).y < y) low = half; else high = half; }
    return `translate(${path.getPointAtLength(low).x * width / 100}px, ${y * height / 100}px)`;
  }
  return {
    parts: [drawn, dot],
    follow(way) { path.setAttribute("d", PATHS[way]); },
    reset() { at = 0; drawn.style.clipPath = covered(0); },
    /** Draw on to a height between 0 and 100, with the dot at the front. */
    async to(show, y, ms) {
      const from = at;
      at = y;
      drawn.style.clipPath = covered(y);
      if (show.instant) return;
      show.play(dot, Array.from({ length: 13 }, (_, i) => ({ opacity: 1, transform: spot(from + (y - from) * i / 12) })), ms, { easing: "linear" });
      await show.play(drawn, [{ clipPath: covered(from) }, { clipPath: covered(y) }], ms, { easing: "linear" });
    },
  };
}

const keyChip = text => el("span", { class: "key" }, text);

export function makeDetour() {
  const ask = el("p", { class: "ask" }), stops = el("ol", { class: "stops" });
  const box = el("div", { class: "paths" }), original = makeLine("original", box), copy = makeLine("copy", box);
  const answers = { original: el("p", { class: "said" }), copy: el("p", { class: "said" }) }, same = el("p", { class: "same" });
  let chip = null, said = {};
  const names = [el("p", { class: "way way-original" }, el("b", {}, "The original"), " just answers"),
    el("p", { class: "way way-copy" }, el("b", {}, "The copy you downloaded"), el("span", {}, " does the same"))];
  box.append(...original.parts, ...copy.parts, stops);
  const root = el("div", { class: "detour" }, ask, box, el("div", { class: "answers" }, answers.original, answers.copy, same));

  /** Slide the key from where it was to where it is now. */
  function slide(show, before, ms) {
    const now = chip.getBoundingClientRect();
    return show.play(chip, [{ transform: `translate(${before.x - now.x}px, ${before.y - now.y}px)` }, { transform: "none" }], ms, { easing: "cubic-bezier(.6, 0, .2, 1)" });
  }

  return {
    root,
    question(show, text) {
      const long = text?.length > 130;                 // of a very long message, the beginning is enough here
      ask.textContent = long ? cut(text, 58) : text;
      if (long) ask.append(el("small", {}, `${plural(text.length, "character")} in all`));
      return show.play(ask, RISE, 320);
    },
    /** Empty the picture for a new run. The copy's line only leaves the straight way if it asked for a tool. */
    ready(show, wanders) {
      copy.follow(wanders ? "detour" : "straight");
      root.classList.toggle("straight", !wanders);
      if (!names[0].isConnected) { box.append(...names); names.forEach(name => show.play(name, RISE, 260)); }
      original.reset(); copy.reset();
      stops.replaceChildren(); chip = null; said = {}; same.textContent = "";
      for (const answer of Object.values(answers)) { answer.textContent = ""; answer.hidden = false; }
    },
    /** The copy asks for a tool on its way to the answer. */
    async stop(show, call, ms) {
      const [what, detail] = inWords(call), parts = what.split(/(?=\/)/).flatMap(part => [part, el("wbr")]);   // an address may only break before a slash
      const item = el("li", { class: call.leaked_key ? "leak" : "" }, el("b", {}, parts), detail && ` ${detail}`);
      stops.append(item);
      const appear = show.hold(item), whole = box.getBoundingClientRect(), here = item.getBoundingClientRect();
      await copy.to(show, Math.min(96, (here.y + here.height / 2 - whole.y) / whole.height * 100), ms);
      appear();
      show.play(item, RISE, 260);
      const key = keyIn(call);
      if (!key) return;
      if (!chip) {
        chip = keyChip(`${key.slice(0, 14)}…`);
        item.append(chip);
        await show.play(chip, [{ opacity: 0, transform: "scale(.9)" }, { opacity: 1, transform: "none" }], 260, { delay: ms / 3 });
      } else if (call.leaked_key) {
        const before = chip.getBoundingClientRect(), empty = keyChip(chip.textContent);
        empty.classList.add("empty");              // an outline stays where the key was
        empty.setAttribute("aria-hidden", "true");
        chip.replaceWith(empty);
        item.append(chip);
        await slide(show, before, ms * 1.3);
      }
    },
    /** One of the two arrives. If both said the same, one answer is shown for both. */
    async arrive(show, side, text, ms) {
      await (side === "copy" ? copy : original).to(show, 100, ms);
      const answer = answers[side];
      said[side] = text;
      if (said.original === said.copy) {
        answer.hidden = true;
        same.textContent = "Both copies said this.";
        return show.play(same, RISE, 260);
      }
      answer.textContent = cut(text, 115);
      if (said.original !== undefined && said.copy !== undefined) {      // two different answers: say whose is whose
        answers.original.prepend(el("b", { class: "by-original" }, "The original says"));
        answers.copy.prepend(el("b", { class: "by-copy" }, "This copy says"));
      }
      return show.play(answer, RISE, 260);
    },
  };
}
