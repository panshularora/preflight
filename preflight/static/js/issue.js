// The issue the way GitHub shows it. The text is partly written by strangers' models, so it is built piece by piece
// as text. It never becomes HTML, and only links to GitHub and to OSV's list of security problems can be clicked.

import { el } from "./motion.js";

const PIECES = /`([^`]*)`|\*\*(.+?)\*\*|\[([^\]]+)\]\((https:\/\/(?:github\.com|osv\.dev)\/[\w./-]+)\)/g;

function line(text) {
  const out = [];
  let at = 0;
  for (const m of text.matchAll(PIECES)) {
    out.push(text.slice(at, m.index), m[1] !== undefined ? el("code", {}, m[1]) : m[2] !== undefined ? el("b", {}, line(m[2])) : el("a", { href: m[4] }, m[3]));
    at = m.index + m[0].length;
  }
  return [...out, text.slice(at)];
}

const cells = row => row.replace(/^\||\|$/g, "").split("|").map(c => c.trim());

/** The few kinds of Markdown our own issue uses: headings, a table, lists, boxed text and paragraphs. */
export function markdown(text) {
  const lines = String(text).split("\n"), out = [];
  for (let i = 0; i < lines.length; i++) {
    if (lines[i].startsWith("~~~~~~")) {
      const end = lines.indexOf("~~~~~~", i + 1);
      out.push(el("pre", {}, lines.slice(i + 1, end).join("\n")));
      i = end;
    } else if (lines[i].startsWith("|")) {
      const from = i;
      while (lines[i + 1]?.startsWith("|")) i++;
      const [head, , ...rows] = lines.slice(from, i + 1).map(cells);
      out.push(el("div", { class: "issue-table" }, el("table", {}, el("thead", {}, el("tr", {}, head.map(c => el("th", { scope: "col" }, line(c))))),
        el("tbody", {}, rows.map(r => el("tr", {}, r.map(c => el("td", {}, line(c)))))))));
    } else if (lines[i].startsWith("- ")) {
      const from = i;
      while (lines[i + 1]?.startsWith("- ")) i++;
      out.push(el("ul", {}, lines.slice(from, i + 1).map(l => el("li", {}, line(l.slice(2))))));
    } else if (lines[i].startsWith("## ")) out.push(el("h4", {}, line(lines[i].slice(3))));
    else if (lines[i]) out.push(el("p", {}, line(lines[i])));
  }
  return out;
}

/** The whole issue as one sheet of paper. */
export const issue = ({ title, body }, name = "The issue") => el("article", { class: "issue", tabindex: 0, "aria-label": name },
  el("h3", { class: "issue-title" }, title), el("div", { class: "issue-body" }, markdown(body)));
