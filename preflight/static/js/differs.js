// The exact difference between what two scripts tell a model: which lines differ, and which characters in them.
// Nothing in here touches the page, so the tests can run it without a browser.

/** The steps from one list to another: what both have, what only the old one has, and what only the new one has. */
export function compare(old, fresh) {
  const length = Array.from({ length: old.length + 1 }, () => new Uint16Array(fresh.length + 1)), steps = [];
  for (let i = old.length - 1; i >= 0; i--) for (let j = fresh.length - 1; j >= 0; j--)
    length[i][j] = old[i] === fresh[j] ? length[i + 1][j + 1] + 1 : Math.max(length[i + 1][j], length[i][j + 1]);
  for (let i = 0, j = 0; i < old.length || j < fresh.length;) {
    if (i < old.length && j < fresh.length && old[i] === fresh[j]) { steps.push(["both", old[i++]]); j++; }
    else if (j < fresh.length && (i >= old.length || length[i][j + 1] >= length[i + 1][j])) steps.push(["new", fresh[j++]]);
    else steps.push(["old", old[i++]]);
  }
  return steps;
}

const pieces = line => line.match(/\s+|\w+|[^\w\s]/g) ?? [];

/** One line the way one side says it, as [text, does only this side say it]. Neighbours of the same kind are joined. */
function side(steps, name) {
  const out = [];
  for (const [whose, text] of steps) {
    if (whose !== "both" && whose !== name) continue;
    const own = whose === name, last = out.at(-1);
    if (last && last[1] === own) last[0] += text; else out.push([text, own]);
  }
  return out;
}

/** Every line that differs, as a pair: the way the original says it, and the way the copy does. Null where one of them has no such line. */
export function changedLines(original, copy) {
  const pairs = [];
  let old = [], fresh = [];
  const close = () => {
    for (let i = 0; i < Math.max(old.length, fresh.length); i++) {
      const [a, b] = [old[i], fresh[i]];
      if (a === undefined) pairs.push([null, [[b, true]]]);
      else if (b === undefined) pairs.push([[[a, true]], null]);
      else { const steps = compare(pieces(a), pieces(b)); pairs.push([side(steps, "old"), side(steps, "new")]); }
    }
    old = []; fresh = [];
  };
  for (const [whose, line] of compare(original.split("\n"), copy.split("\n"))) {
    if (whose === "both") close(); else (whose === "old" ? old : fresh).push(line);
  }
  close();
  return pairs;
}
