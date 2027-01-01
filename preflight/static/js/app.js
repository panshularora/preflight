// Puts the page together. Each section starts on its own, so one that fails doesn't stop the others.
// Every address is relative: the same page runs from a server and from a folder on the web.

import { showProof, startHero } from "./hero.js";
import { showReach } from "./impact.js";
import { startLab } from "./lab.js";
import { startLens } from "./lens.js";
import { startLog } from "./log.js";
import { el, whenSeen } from "./motion.js";
import { startPlug } from "./plug.js";
import { startRepo } from "./repo.js";
import { RUN } from "./scenes.js";
import { showScore } from "./score.js";
import { scrollToStage, Stage } from "./stage.js";
import { day, place as placeOf, result, STEPS, tell, tone } from "./words.js";

const $ = selector => document.querySelector(selector);
const saved = {};
const get = url => saved[url] ??= fetch(url).then(r => { if (!r.ok) throw new Error(`${url} answered ${r.status}`); return r.json(); });
const getRun = id => get(`static/data/runs/${id}.json`).then(run => ({ id, ...run }));

async function section(root, start) {
  try { await start(root); }
  catch (error) {
    console.error(error);
    root.append(el("p", { class: "sorry page" }, "This part didn't load. Reload the page to try again."));
  }
}

/** One model, tested from start to end. Three recorded runs to choose from. */
async function startStage(root) {
  const runs = await get("static/data/runs/index.json"), place = root.querySelector(".stage"), choices = root.querySelector(".choices"), show = () => scrollToStage(place, choices);
  const stage = new Stage(place, { ...RUN, steps: STEPS, tell, result, place: placeOf, badge: run => `A real run, recorded on ${day(run.when)}. It took ${run.seconds} seconds.` });
  startLog(root.querySelector(".log"), stage);
  let chosen = runs[0].id;

  async function choose(id) {
    chosen = id;
    choices.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", b.dataset.run === id));
    const run = await getRun(id);
    if (chosen === id) stage.open(run);          // unless another one was picked meanwhile
  }
  choices.append(...runs.map(run => el("button", { type: "button", class: "choice", "data-run": run.id, "aria-pressed": "false", onclick: () => choose(run.id) },
    el("b", {}, run.title), el("span", {}, run.about), el("em", { class: tone(run.verdict) }, run.verdict))));

  // "Show me" buttons anywhere on the page jump to that step. Unless they name a run, it's the rigged one.
  for (const button of document.querySelectorAll("button[data-step]")) button.addEventListener("click", async () => {
    const wanted = button.dataset.run ?? "rigged-demo";
    if (chosen !== wanted || !stage.run) await choose(wanted);
    stage.go(STEPS.findIndex(s => s.id === button.dataset.step), false);
    show();
  });
  for (const link of document.querySelectorAll(".to-stage")) link.addEventListener("click", e => { e.preventDefault(); show(); });
  whenSeen(place, () => { if (!stage.run) choose(chosen); }, .3);
}

/** Mark the section being read in the menu. */
function followAlong(nav) {
  const links = new Map([...nav.querySelectorAll("a")].map(a => [document.querySelector(a.hash), a]));
  const watcher = new IntersectionObserver(entries => entries.forEach(e => links.get(e.target).setAttribute("aria-current", e.isIntersecting)),
    { rootMargin: "-45% 0px -54% 0px" });
  links.forEach((_, part) => watcher.observe(part));
}

section($(".hero"), async root => startHero(root, await getRun("rigged-demo")));
section($(".pitch"), async root => showProof(root, await get("static/data/score.json")));
section($("#trick"), async root => startLens(root, await get("static/data/demo.json")));
section($("#impact"), async root => showReach(root, await get("static/data/reuploads.json")));
section($("#watch"), startStage);
section($("#repo"), async root => startRepo(root, await get("api/about"), await get("api/example")));
section($("#results"), async root => showScore(root, await get("static/data/score.json")));
section($("#lab"), async root => {
  const about = await get("api/about");
  startLab(root, await get("static/data/demo.json"), about.key && !about.public, await get("static/data/ideas.json"));
});
section($("#produck"), async root => startPlug(root, await get("api/example")));
followAlong($(".nav nav"));
