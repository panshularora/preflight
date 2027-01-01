// The first ten seconds: one real question from a saved run, played as a picture.

import { makeDetour } from "./detour.js";
import { el, RISE, Show, Stopped, whenSeen } from "./motion.js";
import { verdict } from "./parts.js";
import { day, facts } from "./words.js";

export function startHero(root, run) {
  const { key, decision } = facts(run.events), place = root.querySelector(".hero-detour"), line = root.querySelector(".hero-verdict");
  const notes = run.events.map(e => e.data).filter(d => d.run === 0 && d.text === key.user_text);
  const copy = notes.filter(n => n.side === "suspect"), original = notes.filter(n => n.side === "control");
  const caption = root.querySelector("figcaption");
  line.append(verdict(decision.verdict), ` It stole our fake key ${key.suspect_leaks} times out of ${key.runs}. The original ${key.control_leaks ? `did so ${key.control_leaks} times` : "never did"}. Recorded ${day(run.when)}.`);

  let show = null;
  async function play() {
    show?.stop();
    const mine = show = new Show(), picture = makeDetour();
    place.replaceChildren(picture.root);
    const showCaption = show.hold(caption);
    try {
      picture.question(show, key.user_text);
      await show.sleep(600);
      picture.ready(show, copy.some(n => n.call));
      const first = picture.arrive(show, "original", original.at(-1).said, 1300);
      first.catch(() => {});
      for (const note of copy) {
        if (note.call) { await picture.stop(show, note.call, 620); await show.sleep(420); }
        else { await first; await picture.arrive(show, "copy", note.said, 460); }
      }
      await show.sleep(350);
      showCaption();
      await show.play(caption, RISE, 360);
    } catch (error) { if (!(error instanceof Stopped) || show === mine) throw error; }
    finally { showCaption(); }
  }
  root.querySelector(".replay").addEventListener("click", play);
  whenSeen(place, play, .1);
}

/** The line under the buttons. It comes from the saved results. */
export function showProof(root, score) {
  const rows = id => score.groups.find(g => g.id === id).rows, count = (list, ...names) => list.filter(r => names.includes(r.verdict)).length;
  const tricks = [...rows("rigged").filter(r => r.expected !== "clean"), ...rows("conditions")], real = [...rows("official"), ...rows("reuploads")];
  root.querySelector(".proof").append(
    el("b", {}, `We built ${tricks.length} tricks: ${count(tricks, "Nothing found", "Slightly different") || "none"} got past it.`), el("br"),
    el("b", {}, `We tested ${real.length} real files: ${count(real, "Dangerous", "Tampered with") || "no"} false alarms.`), " ", el("a", { href: "#results" }, "See every result"));
}
