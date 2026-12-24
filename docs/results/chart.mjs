/**
 * Draws results.json as results-light.svg and results-dark.svg: a row for each planted error, a column
 * for each review, filled where that review found it. Node and nothing else:
 *
 *   node docs/results/chart.mjs
 */
import { readFileSync, writeFileSync } from "node:fs";

const { reviews, errors } = JSON.parse(readFileSync(new URL("results.json", import.meta.url), "utf8"));
for (const error of errors) if (error.found.length !== reviews.length || error.found.some((one) => one !== 0 && one !== 1)) throw new Error(`${error.what}: one 0 or 1 for each review`);
const THEMES = {
  light: { text: "#1f2328", soft: "#59636e", faint: "#818b98", rule: "#e1e4e8", hole: "#c3c8ce", hit: "#2a78d6" },
  dark: { text: "#f0f6fc", soft: "#9198a1", faint: "#768390", rule: "#262c36", hole: "#4d5561", hit: "#4493f0" },
};
const xml = (text) => String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const [TOP, ROW, CELL, STEP, GAP, LEFT] = [92, 27, 18, 40, 20, 440];
// Reviews of one size stand together.
const groups = [];
reviews.forEach((review, index) => { if (groups.at(-1)?.agents === review.agents) groups.at(-1).last = index; else groups.push({ agents: review.agents, first: index, last: index }); });
const column = (index) => LEFT + index * STEP + groups.findIndex((group) => index <= group.last) * GAP;
const total = (index) => errors.reduce((sum, error) => sum + error.found[index], 0);
const height = TOP + errors.length * ROW + 52;

for (const [theme, c] of Object.entries(THEMES)) {
  const out = [`<text x="0" y="18" class="h">${errors.length} errors planted in one paper, and what each review found</text>`, `<text x="0" y="40" class="d">Each column is one review</text>`];
  for (const group of groups) {
    const [a, b] = [column(group.first), column(group.last) + CELL], single = group.first === group.last;
    out.push(`<text x="${(a + b) / 2}" y="${TOP - 24}" class="t" text-anchor="middle">${group.agents}${single ? "" : " agents"}</text>`, `<path d="M${a} ${TOP - 14}H${b}" stroke="${c.faint}"/>`);
  }
  errors.forEach((error, index) => {
    const y = TOP + index * ROW, same = errors[index - 1]?.kind === error.kind;
    if (!same && index) out.push(`<path d="M0 ${y - 0.5}H900" stroke="${c.rule}"/>`);
    if (!same) out.push(`<text x="0" y="${y + 18}" class="d">${xml(error.kind)}</text>`);
    out.push(`<text x="100" y="${y + 18}" class="t">${xml(error.what)}</text>`);
    error.found.forEach((found, at) => out.push(found ? `<rect x="${column(at)}" y="${y + 4.5}" width="${CELL}" height="${CELL}" fill="${c.hit}"/>` : `<rect x="${column(at) + 0.5}" y="${y + 5}" width="${CELL - 1}" height="${CELL - 1}" fill="none" stroke="${c.hole}"/>`));
  });
  const y = TOP + errors.length * ROW;
  out.push(`<path d="M0 ${y + 3.5}H900" stroke="${c.faint}"/>`, `<text x="100" y="${y + 27}" class="t b">Found, of ${errors.length}</text>`);
  reviews.forEach((_, at) => out.push(`<text x="${column(at) + CELL / 2}" y="${y + 27}" class="t b" text-anchor="middle">${total(at)}</text>`));
  writeFileSync(new URL(`results-${theme}.svg`, import.meta.url), `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 ${height - 14}" width="900" height="${height - 14}" role="img" aria-labelledby="title desc">
<title id="title">${errors.length} errors planted in one paper, and what each review found</title>
<desc id="desc">${reviews.map((review, at) => `${review.agents} agents: ${total(at)} of ${errors.length}`).join("; ")}.</desc>
<style>
text { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans", Helvetica, Arial, sans-serif; font-variant-numeric: tabular-nums; }
.h { font-size: 17px; font-weight: 600; fill: ${c.text}; } .t { font-size: 14px; fill: ${c.text}; } .b { font-weight: 700; } .d { font-size: 13px; fill: ${c.soft}; }
</style>
${out.join("\n")}
</svg>
`);
}
console.log(reviews.map((review, at) => `${review.agents} agents ${total(at)}/${errors.length}`).join(", "));
