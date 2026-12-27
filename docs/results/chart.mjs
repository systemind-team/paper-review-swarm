/**
 * Draws results.json as results-light.svg and results-dark.svg: a bar for each review, ours in blue with
 * its 95% interval, the others in grey. Node and nothing else:
 *
 *   node docs/results/chart.mjs
 */
import { readFileSync, writeFileSync } from "node:fs";

const { sets } = JSON.parse(readFileSync(new URL("results.json", import.meta.url), "utf8"));
const THEMES = {
  light: { text: "#1f2328", soft: "#59636e", rule: "#d1d9e0", ours: "#2a78d6", other: "#8c959f", range: "#0b3a75" },
  dark: { text: "#f0f6fc", soft: "#9198a1", rule: "#3d444d", ours: "#4493f0", other: "#656c76", range: "#cfe4ff" },
};
const xml = (text) => String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const [HEAD, ROW, BAR, SPACE, LEFT, FULL] = [58, 30, 16, 30, 230, 600];
const at = (percent) => LEFT + (percent / 100) * FULL;
const height = sets.reduce((sum, set) => sum + HEAD + set.reviews.length * ROW, 0) + (sets.length - 1) * SPACE;

for (const [theme, c] of Object.entries(THEMES)) {
  const out = [];
  let y = 0;
  for (const set of sets) {
    const top = y + HEAD, end = top + set.reviews.length * ROW;
    out.push(`<text x="0" y="${y + 17}" class="h">${xml(set.name)}</text>`, `<text x="0" y="${y + 38}" class="d">${xml(set.what)}</text>`);
    set.reviews.forEach(({ who, found, from, to, ours }, index) => {
      const middle = top + index * ROW + ROW / 2;
      out.push(`<text x="0" y="${middle + 5}" class="t${ours ? " b" : ""}">${xml(who)}</text>`, `<rect x="${LEFT}" y="${middle - BAR / 2}" width="${((found / 100) * FULL).toFixed(1)}" height="${BAR}" fill="${ours ? c.ours : c.other}"/>`);
      if (from !== undefined) out.push(`<path d="M${at(from).toFixed(1)} ${middle}H${at(to).toFixed(1)}M${at(from).toFixed(1)} ${middle - 4}v8M${at(to).toFixed(1)} ${middle - 4}v8" fill="none" stroke="${c.range}" stroke-width="1.5"/>`);
      out.push(`<text x="${(at(Math.max(found, to ?? 0)) + 9).toFixed(1)}" y="${middle + 5}" class="t${ours ? " b" : ""}">${Math.round(found)}%</text>`);
    });
    out.push(`<path d="M${LEFT - 0.5} ${top}V${end}" stroke="${c.rule}"/>`);
    y = end + SPACE;
  }
  writeFileSync(new URL(`results-${theme}.svg`, import.meta.url), `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 ${height}" width="900" height="${height}" role="img" aria-labelledby="title desc">
<title id="title">The share of known errors each review found, on ${sets.length} public sets of papers</title>
<desc id="desc">${xml(sets.map((set) => `${set.name}: ${set.reviews.map(({ who, found }) => `${who} ${Math.round(found)}%`).join(", ")}`).join(". "))}.</desc>
<style>
text { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans", Helvetica, Arial, sans-serif; font-variant-numeric: tabular-nums; }
.h { font-size: 17px; font-weight: 600; fill: ${c.text}; } .t { font-size: 14px; fill: ${c.text}; } .b { font-weight: 700; } .d { font-size: 13px; fill: ${c.soft}; }
</style>
${out.join("\n")}
</svg>
`);
}
console.log(sets.map((set) => `${set.name}: ${set.reviews.map(({ who, found }) => `${who} ${Math.round(found)}%`).join(", ")}`).join("\n"));
