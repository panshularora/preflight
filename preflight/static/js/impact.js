// How many people rely on files uploaded by someone else. One square for each of the 100 most
// downloaded GGUF models. The numbers come from reuploads.json.

import { el, Show, whenSeen } from "./motion.js";
import { day } from "./words.js";

const millions = n => `${Math.round(n / 1e6).toLocaleString("en")} million`;

export function showReach(root, reach) {
  const groups = [["other", reach.by_someone_else, "Uploaded by someone else"], ["maker", reach.by_the_maker, "By its maker"], ["unknown", reach.not_stated, "Doesn't say"]];
  const count = el("b", {}, reach.by_someone_else), grid = root.querySelector(".waffle");
  const squares = groups.flatMap(([name, n]) => Array.from({ length: n }, () => el("i", { class: name })));
  root.querySelector(".reach-say").append(count, ` of the ${reach.repos} most downloaded models in this format were not uploaded by the people who made them.`);
  root.querySelector(".reach-more").textContent = `Those ${reach.by_someone_else} were downloaded ${millions(reach.downloads_by_someone_else)} times in 30 days. Most are fine. But you can't tell by looking.`;
  root.querySelector(".waffle-key").append(...groups.map(([name, n, words]) => el("li", { class: name }, words, " ", el("b", {}, n))));
  root.querySelector(".reach-source").textContent = `Counted on ${day(reach.when)} from Hugging Face's public data, which lists ${reach.all_gguf_models.toLocaleString("en")} GGUF models.`;
  grid.setAttribute("aria-label", groups.map(([, n, words]) => `${words}: ${n}`).join(". "));
  grid.append(...squares);

  const show = new Show(), appear = show.hold(grid);
  whenSeen(grid, () => {
    appear();
    squares.forEach((square, i) => show.play(square, [{ opacity: 0, transform: "scale(.5)" }, { opacity: 1, transform: "none" }], 260, { delay: i * 12 }));
    show.count(reach.by_someone_else, reach.by_someone_else * 12, n => { count.textContent = n; });
  }, .3);
}
