// Every single move of a run, with its time: in plain words, or exactly as the agent recorded it.

import { el } from "./motion.js";
import { move, stepOf } from "./words.js";

const recorded = event => { const text = JSON.stringify(event); return text.length > 700 ? `${text.slice(0, 700)}…` : text; };

export function startLog(root, stage) {
  const list = root.querySelector(".log-list"), count = root.querySelector(".log-count"), whole = root.querySelector(".log-whole");
  let feed = null, at = -1;

  const row = event => el("li", { "data-step": stepOf(event) }, el("button", { type: "button", onclick: () => stage.go(stepOf(event), false) },
    el("time", {}, `${Number(event.t ?? 0).toFixed(1)} s`), el("span", { class: "log-words" }, move(event)), el("code", {}, recorded(event))));

  stage.changed = () => {
    if (feed !== stage.feed) {
      feed = stage.feed;
      at = -1;
      list.replaceChildren();
      whole.href = `static/data/runs/${stage.run.id}.json`;
    }
    const fresh = feed.events.slice(list.childElementCount).map(row);
    list.append(...fresh);
    count.textContent = feed.events.length;
    if (fresh.length || at !== stage.at) for (const item of list.children) item.classList.toggle("now", Number(item.dataset.step) === stage.at);
    if (at !== stage.at) {
      const first = list.querySelector(".now");
      if (first) list.scrollTo({ top: first.offsetTop - 12 });
    }
    at = stage.at;
  };
  for (const choice of root.querySelectorAll("input[name=log]")) choice.addEventListener("change", () => list.classList.toggle("raw", choice.value === "raw"));
}
