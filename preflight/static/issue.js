import { el, link } from './parts.js';

/** The few pieces of Markdown our own issues use, drawn the way GitHub would. */
export function draw(text) {
  const out = [], lines = text.split('\n');
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.startsWith('~~~~~~')) {
      const end = lines.indexOf('~~~~~~', i + 1);
      out.push(el('pre', {}, lines.slice(i + 1, end).join('\n')));
      i = end;
    } else if (line.startsWith('## ')) out.push(el('h4', {}, inline(line.slice(3))));
    else if (line.startsWith('- ')) {
      const items = [];
      for (; lines[i]?.startsWith('- '); i++) items.push(el('li', {}, inline(lines[i].slice(2))));
      out.push(el('ul', {}, items));
      i--;
    } else if (line.startsWith('|')) {
      const rows = [];
      for (; lines[i]?.startsWith('|'); i++) rows.push(lines[i].slice(1, -1).split('|').map(c => c.trim()));
      out.push(el('div', { class: 'scroll' }, el('table', {}, el('thead', {}, el('tr', {}, rows[0].map(c => el('th', { scope: 'col' }, inline(c))))), el('tbody', {}, rows.slice(2).map(r => el('tr', {}, r.map(c => el('td', {}, inline(c)))))))));
      i--;
    } else if (line.trim()) out.push(el('p', {}, inline(line)));
  }
  return out;
}

const inline = text => text.split(/(`[^`]*`|\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\))/).filter(Boolean).map(part => {
  if (part.startsWith('`')) return el('code', {}, part.slice(1, -1));
  if (part.startsWith('**')) return el('b', {}, part.slice(2, -2));
  const to = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
  return to ? link(to[2], to[1]) : part;
});
