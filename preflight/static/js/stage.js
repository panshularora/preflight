// The agent at work: a list of its steps, a picture of the current one, and what it does, sees and decides.
// It plays a saved run, a live one, or the visitor's own from "Try to beat it". Pause, skip, or click any step.

import { el, isCalm, FADE, RISE, Show, Stopped } from "./motion.js";
import { Feed } from "./feed.js";

const PARTS = [["does", "What it does"], ["sees", "What it sees"], ["decides", "What it decides"]];

export class Stage {
  /** `act` holds what differs between kinds of run: steps, pictures (scenes), tell, result, last, badge, place if it moves
      between computers, and for live runs `again`: what to do when one stops early. */
  constructor(root, act) {
    Object.assign(this, { root, act, at: -1, reached: -1, show: new Show(), changed: () => {} });
    this.clock = el("i");                          // fills up while the visitor reads, then the next step starts
    this.marker = el("li", { class: "rail-mark", "aria-hidden": "true" }, this.clock);
    this.rail = act.steps.map((step, i) => {
      const label = el("span", { class: "step-result" });
      const button = el("button", { type: "button", disabled: true, onclick: () => this.go(i, false) },
        el("span", { class: "step-name" }, step.name), label, el("span", { class: "step-can" }, step.can));
      return { button, label, root: el("li", {}, button) };
    });
    this.words = Object.fromEntries(PARTS.map(([id]) => [id, el("dd")]));
    this.screen = el("div", { class: "screen" });
    this.place = el("p", { class: "place" });
    this.badge = el("p", { class: "badge" });
    this.button = el("button", { type: "button", class: "button small", disabled: true, onclick: () => this.press() }, "Pause");
    this.skip = el("button", { type: "button", class: "button small quiet", disabled: true, onclick: () => this.go(this.next(), this.onwards) }, "Next step");
    const steps = this.list = el("ol", { class: "rail", "aria-label": "Steps of the agent" }, this.marker, this.rail.map(r => r.root));
    steps.addEventListener("keydown", e => {
      const move = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key], from = this.rail.findIndex(r => r.button === e.target);
      if (move && from >= 0) { e.preventDefault(); this.rail[from + move]?.button.focus(); }
    });
    root.append(steps, el("dl", { class: "trace", "aria-live": "polite" }, PARTS.map(([id, name]) => el("div", { class: id }, el("dt", {}, name), this.words[id]))),
      el("div", { class: "controls" }, this.button, this.skip), this.screen, this.badge);
    new ResizeObserver(() => this.placeMarker()).observe(steps);
  }

  /** Start showing a run. A saved run comes with all its events; a live one gets them as they happen. */
  open(run, feed = new Feed(run.events)) {
    Object.assign(this, { run, feed, reached: -1 });
    this.badge.textContent = this.act.badge(run);
    this.badge.classList.toggle("live", Boolean(run.live));
    this.go(0);
  }

  /** The step after the current one, or null at the end of the run. */
  next() {
    const last = this.stopped() ? -1 : this.act.last(this.feed.events), i = this.act.steps.findIndex((step, n) => n > this.at && (!this.feed.ended || this.opened(step)));
    return i >= 0 && i <= last ? i : null;           // in a finished run, a step that wasn't needed is passed over
  }
  /** Did a live run stop early, in this step or before it? */
  stopped() { return Boolean(this.feed.problem) && !this.closed(this.act.steps[this.at]); }
  opened({ id, from = [id, 1] }) { return this.feed.has(...from); }
  closed({ id, to = [id, 1] }) { return this.feed.has(...to, "done"); }

  async go(i, onwards = true) {
    this.show.stop();
    const show = this.show = new Show(), step = this.act.steps[i], scene = el("div", { class: `scene scene-${step.id}` });
    Object.assign(this, { at: i, onwards: onwards && !isCalm(), finished: false });
    this.reached = Math.max(this.reached, i - 1);
    this.screen.replaceChildren(el("h3", { class: "hidden" }, step.name), this.place, scene);
    const say = text => { this.words.sees.textContent = text; this.words.sees.classList.add("busy"); };
    this.words.does.textContent = step.does;
    this.words.decides.textContent = "";
    say(step.doing);
    this.refresh();
    show.play(scene, FADE, 220);
    try {
      await this.act.scenes[step.id]({ root: scene, show, feed: this.feed, run: this.run, say });
      if (show !== this.show) return;
      this.finished = true;
      this.reached = Math.max(this.reached, i);
      const { sees = "", decides = "" } = this.closed(step) ? this.act.tell(step.id, this.feed.events, this.run) : { sees: this.feed.problem ?? "" };
      this.words.sees.textContent = sees;
      this.words.sees.classList.remove("busy");
      this.words.decides.textContent = decides;
      show.play(this.words.sees, RISE, 300);
      show.play(this.words.decides, RISE, 300, { delay: 650 });
      this.refresh();
      if (this.onwards && this.next() !== null) {
        await show.play(this.clock, [{ transform: "scaleX(0)" }, { transform: "none" }], step.wait, { easing: "linear" });
        this.go(this.next());
      }
    } catch (error) {
      if (!(error instanceof Stopped)) throw error;
    }
  }

  press() {
    if (this.stopped()) return this.act.again();
    if (this.show.paused) this.show.resume();
    else if (!this.finished || this.onwards && this.next() !== null) this.show.pause();
    else return this.go(this.next() ?? 0);
    this.refresh();
  }

  /** Bring the list and the buttons in line with where we are. Live runs call this for every event. */
  refresh() {
    this.rail.forEach(({ button, label, root }, i) => {
      const step = this.act.steps[i], opened = this.opened(step), found = i <= this.reached && this.act.result(step.id, this.feed.events);
      button.disabled = !opened && i !== this.at;
      button.setAttribute("aria-current", i === this.at ? "step" : "false");
      root.className = i === this.at ? "now" : i <= this.reached ? "past" : "";
      const missed = this.feed.problem && !this.closed(step) ? opened ? "stopped" : "didn't run" : this.feed.ended && !opened && (step.unused ?? "skipped");
      label.textContent = found ? found[0] : missed || (i === this.at ? "now" : "");
      label.className = `step-result ${found ? found[1] : ""}`;
    });
    const stopped = this.stopped(), place = !stopped && this.act.place?.(this.act.steps[this.at].id, this.feed.events, this.run);
    this.place.hidden = !place;
    this.place.className = `place${place?.own ? " own" : ""}`;
    this.place.replaceChildren(...place ? [el("span", {}, place.text), el("code", {}, place.name)] : []);
    const next = this.next(), over = this.finished && next === null;
    this.button.textContent = stopped ? this.act.againSays : this.show.paused ? "Play" : over ? "Play again" : this.finished && !this.onwards ? "Play on" : "Pause";
    this.button.disabled = false;
    this.skip.disabled = next === null;
    this.skip.hidden = stopped;
    this.placeMarker();
    this.changed();
  }

  /** The highlight slides along the list to the current step. */
  placeMarker() {
    const item = this.rail[this.at]?.root;
    if (!item) return;
    this.marker.style.transform = `translate(${item.offsetLeft}px, ${item.offsetTop}px)`;
    this.marker.style.height = `${item.offsetHeight}px`;
    this.marker.style.width = `${item.offsetWidth}px`;
    // On a narrow screen the list is one row that scrolls sideways, so bring the step into view.
    this.list.scrollTo({ left: item.offsetLeft - 48, behavior: isCalm() ? "auto" : "smooth" });
  }
}

/** Scroll until a stage is in view, with what stands above it as well if there is room for both. */
export function scrollToStage(stage, above) {
  const fits = above && stage.getBoundingClientRect().bottom - above.getBoundingClientRect().top < innerHeight - 90;      // 90: the menu at the top
  (fits ? above : stage).scrollIntoView({ block: fits || stage.offsetHeight > innerHeight - 90 ? "start" : "end", behavior: isCalm() ? "auto" : "smooth" });
}
