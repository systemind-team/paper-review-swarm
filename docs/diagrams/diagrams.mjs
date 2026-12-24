/**
 * Draws the README's flowchart, how a review works, in a light and a dark SVG (the README shows one or
 * the other with <picture>). In the look of Deep Bug Swarm's.
 * Node and nothing else:
 *
 *   node docs/diagrams/diagrams.mjs
 */
import { writeFileSync } from "node:fs";

const THEMES = {
  light: { text: "#1f2328", soft: "#59636e", faint: "#818b98", frame: "#e1e4e8", box: "#aab2bb", line: "#8c959f", accent: "#2a78d6" },
  dark: { text: "#f0f6fc", soft: "#9198a1", faint: "#768390", frame: "#262c36", box: "#4d5561", line: "#6e7681", accent: "#4493f0" },
};
const escape = (text) => String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

/** A box: a title (in code type where `mono`) and up to two lines under it. `kind` is step, result (the delivery) or aside (a run that ends early). */
function box(c, { x, y, w, h, title, mono, lines = [], kind = "step" }) {
  const stroke = kind === "result" ? c.accent : c.box;
  const dash = kind === "aside" ? ` stroke-dasharray="4 3"` : "";
  const out = [`<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="none" stroke="${stroke}" stroke-width="${kind === "result" ? 1.5 : 1}"${dash}/>`];
  const block = lines.length ? 33 + 17 * (lines.length - 1) : 13;
  const first = y + (h - block) / 2 + 10;
  out.push(`<text x="${x + 14}" y="${first}" class="${kind === "aside" ? "t a" : mono ? "t m" : "t"}">${escape(title)}</text>`);
  lines.forEach((line, index) => out.push(`<text x="${x + 14}" y="${first + 20 + index * 17}" class="${line.mono ? "d m" : "d"}">${escape(line.text ?? line)}</text>`));
  return out.join("\n");
}

/** A line through `points`, with an arrowhead at its end. */
function arrow(c, points, { dashed = false, label, at } = {}) {
  const out = [`<polyline points="${points.map((p) => p.join(",")).join(" ")}" fill="none" stroke="${c.line}" stroke-width="1"${dashed ? ` stroke-dasharray="4 3"` : ""}/>`];
  const [x1, y1] = points[points.length - 2];
  const [x2, y2] = points[points.length - 1];
  const angle = Math.atan2(y2 - y1, x2 - x1);
  const head = (spread) => [x2 - 7 * Math.cos(angle + spread), y2 - 7 * Math.sin(angle + spread)].map((n) => n.toFixed(1)).join(",");
  out.push(`<polygon points="${x2},${y2} ${head(0.45)} ${head(-0.45)}" fill="${c.line}"/>`);
  if (label) out.push(`<text x="${at[0]}" y="${at[1]}" class="l"${at[2] ? ` text-anchor="${at[2]}"` : ""}>${escape(label)}</text>`);
  return out.join("\n");
}

function frame(c, { y, h, title }) {
  return `<rect x="0.5" y="${y + 0.5}" width="899" height="${h}" fill="none" stroke="${c.frame}" stroke-width="1"/>\n<text x="16" y="${y + 24}" class="f">${escape(title)}</text>`;
}

function page(c, width, height, title, description, body) {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="img" aria-labelledby="title desc">
<title id="title">${escape(title)}</title>
<desc id="desc">${escape(description)}</desc>
<style>
text { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans", Helvetica, Arial, sans-serif; }
.m { font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace; }
.t { font-size: 14px; font-weight: 600; fill: ${c.text}; }
.t.m { font-size: 13px; }
.t.a { font-weight: 500; fill: ${c.soft}; }
.d { font-size: 12.5px; fill: ${c.soft}; }
.d.m { font-size: 12px; }
.f { font-size: 13px; font-weight: 600; fill: ${c.soft}; }
.l { font-size: 12px; fill: ${c.faint}; }
</style>
${body}
</svg>
`;
}

// How a review works: three frames, four steps each, and where a doubt ends early.
const W = 190;
const GAP = 36;
const H = 80;
const col = (index) => 16 + index * (W + GAP);
function review(c) {
  const out = [];
  const row = (y, steps) => {
    steps.forEach((step, index) => {
      out.push(box(c, { x: col(index), y, w: W, h: H, ...step }));
      if (index < steps.length - 1) out.push(arrow(c, [[col(index) + W, y + H / 2], [col(index + 1), y + H / 2]], step.next ? { label: step.next, at: [col(index) + W + GAP / 2, y + H / 2 - 7, "middle"] } : {}));
    });
  };

  out.push(frame(c, { y: 0, h: 134, title: "1 · Read all of it" }));
  row(38, [
    { title: "Your paper", lines: ["arXiv, GitHub, Overleaf", "or a PDF; any supplement"] },
    { title: "prepare.py", mono: true, lines: ["compiles it, renders the", "pages, runs the checks"] },
    { title: "Agents read", lines: ["claim a section, a table,", "a figure; take the next"] },
    { title: "Suspects", lines: ["what is wrong, at", "which line"] },
  ]);
  out.push(arrow(c, [[450, 135], [450, 172]]));

  out.push(frame(c, { y: 172, h: 216, title: "2 · Prove each suspect" }));
  row(210, [
    { title: "Another agent", lines: ["takes the authors' side", "and looks for the answer"], next: "none" },
    { title: "Evidence", lines: ["a script, a record, the", "cited paper's own words"] },
    { title: "The change", lines: ["the new words or number,", "in your own voice"] },
    { title: "assemble.py", mono: true, lines: ["refuses a quote that is", "not in the paper"] },
  ]);
  const x = col(0) + W / 2;
  out.push(arrow(c, [[x, 210 + H], [x, 210 + H + 34]], { dashed: true, label: "the paper answers it", at: [x + 10, 210 + H + 21] }));
  out.push(box(c, { x: col(0), y: 210 + H + 34, w: W, h: 50, kind: "aside", title: "Dismissed, reason given" }));
  out.push(arrow(c, [[450, 389], [450, 428]]));

  out.push(frame(c, { y: 428, h: 134, title: "3 · Change what you choose" }));
  row(466, [
    { title: "report.md", mono: true, kind: "result", lines: [{ text: "findings.json", mono: true }, "the worst first"] },
    { title: "You tick", lines: ["one change, some,", "or all of them"] },
    { title: "The diff", lines: ["what each would do to", "your source, line by line"] },
    { title: "Your paper, changed", kind: "result", lines: ["a download, or a pull", "request on GitHub"] },
  ]);
  return page(c, 900, 564, "How a review works",
    "Read all of it: your paper from arXiv, GitHub, Overleaf or a PDF; prepare.py compiles it, renders the pages and runs the checks; agents claim a section, a table or a figure, read it and take the next; they raise suspects with the line. Prove each suspect: another agent takes the authors' side and looks for the answer in the paper, and a suspect the paper answers is dismissed with the reason; the others get evidence, a script, a record or the cited paper's own words, then the change itself; assemble.py refuses a quote that is not in the paper. Change what you choose: report.md and findings.json, the worst first; you tick one change, some or all; you see each diff; you download the changed paper or open a pull request.",
    out.join("\n"));
}

for (const [theme, c] of Object.entries(THEMES)) writeFileSync(new URL(`review-${theme}.svg`, import.meta.url), review(c));
console.log("Wrote review-light.svg and review-dark.svg.");
