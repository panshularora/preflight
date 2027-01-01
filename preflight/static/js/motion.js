// Small helpers: making elements, and playing animations that can be paused, skipped or stopped.
// Rule used everywhere: the page always holds the final picture, and animations only play towards it.

const SVG = "http://www.w3.org/2000/svg";
const calm = matchMedia("(prefers-reduced-motion: reduce)");
export const isCalm = () => calm.matches;

function fill(node, attributes, children) {
  for (const [name, value] of Object.entries(attributes)) {
    if (value === false || value == null) continue;
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value === true ? "" : value);
  }
  // Text goes in as text nodes, never as HTML: much of it comes from the model under test.
  node.append(...children.flat(3).filter(c => c != null && c !== false));
  return node;
}
export const el = (tag, attributes = {}, ...children) => fill(document.createElement(tag), attributes, children);
export const svg = (tag, attributes = {}, ...children) => fill(document.createElementNS(SVG, tag), attributes, children);

export const RISE = [{ opacity: 0, transform: "translateY(14px)" }, { opacity: 1, transform: "none" }];
export const FADE = [{ opacity: 0 }, { opacity: 1 }];

export class Stopped extends Error {}

/** A group of animations that start, pause and stop together. With reduced motion it skips to the end. */
export class Show {
  constructor(instant = calm.matches) {
    this.instant = instant;
    this.running = new Set();
    this.paused = this.stopped = false;
  }

  add(animation) {
    this.running.add(animation);
    if (this.paused) animation.pause();
    const done = animation.finished.catch(() => {}).then(() => {
      this.running.delete(animation);
      if (this.stopped) throw new Stopped();
    });
    done.catch(() => {});             // not every caller waits for the end
    return done;
  }

  play(node, frames, ms, options = {}) {
    if (this.stopped) return this.refuse();
    if (this.instant) return Promise.resolve();
    return this.add(node.animate(frames, { duration: ms, easing: "cubic-bezier(.2, .8, .2, 1)", fill: "backwards", ...options }));
  }

  /** Waiting is an empty animation, so it pauses and stops along with everything else. */
  sleep(ms) {
    if (this.stopped) return this.refuse();
    if (this.instant) return Promise.resolve();
    const timer = new Animation(new KeyframeEffect(null, null, ms));
    timer.play();
    return this.add(timer);
  }

  /** Keep something out of sight until the function this returns is called. */
  hold(node) {
    if (this.instant || this.stopped) return () => {};
    const hidden = node.animate([{ opacity: 0 }, { opacity: 0 }], { duration: 1, fill: "forwards" });
    return () => hidden.cancel();
  }

  /** Count a number up in small steps, or down. */
  async count(to, ms, write, from = 0) {
    const steps = Math.min(Math.abs(to - from), 24);
    for (let i = 1; i <= steps && !this.instant; i++) {
      write(Math.round(from + (to - from) * i / steps));
      await this.sleep(ms / steps);
    }
    write(to);
  }

  refuse() { const no = Promise.reject(new Stopped()); no.catch(() => {}); return no; }
  pause() { this.paused = true; this.running.forEach(a => a.pause()); }
  resume() { this.paused = false; this.running.forEach(a => a.play()); }
  stop() { this.stopped = true; this.running.forEach(a => a.cancel()); this.running.clear(); }
}

/** Run something once, the first time enough of an element is on screen. */
export function whenSeen(node, run, share = .35) {
  const watcher = new IntersectionObserver(entries => {
    if (entries.some(e => e.isIntersecting)) { watcher.disconnect(); run(); }
  }, { threshold: share });
  watcher.observe(node);
}
