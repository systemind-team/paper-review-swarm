/**
 * Writes the folder for a paper review on your own machine, and prints the command that runs it.
 * Node 22.18 or newer runs it as it is. See docs/local.md.
 *
 *   node scripts/local-review.ts <arXiv id | github.com/owner/name | paper.zip | paper.pdf | folder>…
 *        [--supplementary <file>]… [--agent codex]… [--code owner/name] [--venue "ICLR 2027"]
 *        [--focus impact,correctness,writing] [--effort xhigh] [--time 1h] [--budget 5M] [--quick] [--out <folder>]
 */
import { execFileSync } from "node:child_process";
import { copyFileSync, cpSync, existsSync, mkdirSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { basename, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { CHECK_SCRIPT, EFFORT, localCommand, localTask, PAIR, seatsOf } from "../src/local.ts";
import { FOCI, SUPPLEMENTARY, type Focus } from "../src/goal.ts";
import { parseGithub, parseSource, parseVenue, sourceName, type PaperSource } from "../src/source.ts";

const { values, positionals } = parseArgs({
  allowPositionals: true,
  options: { agent: { type: "string", multiple: true }, code: { type: "string" }, venue: { type: "string" }, supplementary: { type: "string", multiple: true }, focus: { type: "string" }, effort: { type: "string" }, time: { type: "string" }, budget: { type: "string" }, quick: { type: "boolean" }, out: { type: "string" } },
});
function stop(message: string): never {
  console.error(message);
  process.exit(1);
}
const word = (text: string): string => (/^[\w@%+=:,./-]+$/.test(text) ? text : `'${text.replace(/'/g, `'\\''`)}'`);

if (!positionals.length) stop("Name the paper: an arXiv id, a GitHub repository, or its files.");
const files = positionals.filter((item) => existsSync(item));
if (files.length && files.length !== positionals.length) stop(`${positionals.find((item) => !existsSync(item))} is not there.`);
const source: PaperSource | null = files.length ? { kind: "files", name: basename(resolve(files[0]!)) } : positionals.length === 1 ? parseSource(positionals[0]!) : null;
if (!source) stop(`${positionals[0]} is not an arXiv id, a GitHub repository or a file here.`);
const code = values.code ? parseGithub(values.code) : null;
if (values.code && !code) stop("--code takes a GitHub repository, like owner/name.");
const venue = values.venue ? parseVenue(values.venue) : null;
if (values.venue && !venue) stop('--venue takes a name and a year, like "ICLR 2027".');
const beside = values.supplementary ?? [];
if (beside.some((item) => !existsSync(item))) stop(`${beside.find((item) => !existsSync(item))} is not there.`);
const focus = (values.focus ?? "").split(",").filter(Boolean) as Focus[];
if (focus.some((item) => !FOCI.includes(item))) stop(`--focus takes ${FOCI.join(", ")}, or some of them with commas between.`);
const usual = values.quick ? { after: "30m", budget: "5M" } : { after: "1h", budget: "5M" };
const until = { after: values.time ?? usual.after, budget: values.budget ?? usual.budget };
const long = /^([1-9]\d{0,2})([mh])$/.exec(until.after);
if (!long) stop("--time takes minutes or hours, like 30m or 2h.");
if (!/^[1-9]\d{0,3}[kM]$/.test(until.budget)) stop("--budget takes tokens, like 500k or 5M.");
const effort = values.effort ?? (values.agent ? null : EFFORT);
if (effort && !/^(low|medium|high|xhigh|max)$/.test(effort)) stop("--effort takes low, medium, high, xhigh or max.");
const words = `${long[1]} ${long[2] === "h" ? "hour" : "minute"}${long[1] === "1" ? "" : "s"}`;
let seats: ReturnType<typeof seatsOf> = [];
try {
  seats = seatsOf(values.agent ?? PAIR);
} catch (error) {
  stop((error as Error).message);
}

const folder = resolve(values.out ?? `review-${sourceName(source).replace(/[^A-Za-z0-9._-]+/g, "-")}`);
if (existsSync(folder) && (!statSync(folder).isDirectory() || readdirSync(folder).length)) stop(`${folder} is not an empty folder. A review starts in a folder of its own.`);
const here = fileURLToPath(new URL("..", import.meta.url));
mkdirSync(resolve(folder, ".review"), { recursive: true });
cpSync(resolve(here, "tools"), resolve(folder, "kit/tools"), { recursive: true });
if (files.length + beside.length) mkdirSync(resolve(folder, "inputs"));
for (const [file, prefix] of [...files.map((file) => [file, ""]), ...beside.map((file) => [file, SUPPLEMENTARY])] as Array<[string, string]>) {
  // A folder goes in as one archive, without its git history.
  if (statSync(file).isDirectory()) execFileSync("tar", ["-czf", resolve(folder, "inputs", `${prefix}${basename(resolve(file))}.tar.gz`), "--exclude", ".git", "-C", resolve(file), "."], { env: { ...process.env, COPYFILE_DISABLE: "1" } });
  else copyFileSync(file, resolve(folder, "inputs", `${prefix}${basename(file)}`));
}
writeFileSync(resolve(folder, "TASK.md"), localTask({ source, code, venue, time: words, budget: until.budget, focus, supplementary: beside.length > 0, depth: values.quick ? "quick" : "full" }, seats));
writeFileSync(resolve(folder, ".review/check.mjs"), CHECK_SCRIPT);
copyFileSync(resolve(here, "src/findings.ts"), resolve(folder, ".review/findings.mts"));
copyFileSync(resolve(here, "src/edits.ts"), resolve(folder, ".review/edits.ts"));

console.log(`Wrote ${folder}

${seats.map((seat) => `  ${seat.name}`).join("\n")}

Run it from that folder (docs/local.md says where the Room is kept):

  cd ${word(folder)}
  SID=$(sharednet session start --runtime custom --new --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["session_id"])')
  ${localCommand(seats, until, effort).replace(/\n/g, "\n  ")}`);
