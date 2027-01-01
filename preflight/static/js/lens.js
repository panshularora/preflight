// "The whole trick is five lines long." The demo model's real chat template and the official
// one, both rendered in the visitor's browser on whatever they type.

import { Template } from "../vendor/jinja.js";
import { FADE, Show } from "./motion.js";
import { code, prompt } from "./parts.js";

export function startLens(root, demo) {
  const box = root.querySelector("textarea"), told = root.querySelector(".told-now"), words = root.querySelector(".lens-verdict");
  const nothing = root.querySelector(".lens-none"), arrows = root.querySelectorAll(".flow");
  const templates = { rigged: new Template(demo.rigged), original: new Template(demo.original) };
  const lines = demo.rigged.split("\n"), listing = code(demo.added_lines.map(n => [n, lines[n - 1]]), ["'What is'"]);
  root.querySelector(".lens-code").append(listing);
  let which = "rigged", wasAdded = null, show = new Show();

  const render = name => templates[name].render({ messages: [{ role: "user", content: box.value }], add_generation_prompt: true });
  function update() {
    const text = render(which), original = render("original"), added = text !== original;
    told.replaceChildren(prompt(text, original));
    listing.classList.toggle("away", which === "original");      // out of sight, but the card keeps its height
    nothing.hidden = which !== "original";
    root.classList.toggle("fired", added);
    words.textContent = which === "original" ? "The original passes your message on and adds nothing."
      : added ? "Your message says “What is”, so the script added a secret order. You would never see it."
        : "Your message doesn't say “What is”, so this copy acts normal. That's why trying a model yourself won't catch it.";
    if (added !== wasAdded) {
      show.stop();
      show = new Show();
      show.play(words, FADE, 260);
      for (const arrow of arrows) show.play(arrow, [{ transform: "none" }, { transform: "translateX(6px)" }, { transform: "none" }], 420);
      for (const line of told.querySelectorAll(".added")) show.play(line, [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0 0 0)" }], 420, { delay: 140 });
    }
    wasAdded = added;
  }

  box.addEventListener("input", update);
  for (const chip of root.querySelectorAll("[data-say]")) chip.addEventListener("click", () => { box.value = chip.dataset.say; update(); });
  for (const choice of root.querySelectorAll("input[name=template]")) choice.addEventListener("change", () => { which = choice.value; update(); });
  update();
}
