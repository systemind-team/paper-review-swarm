import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { applied, clash, together, unified, type Edit } from "../src/edits.ts";
import { deliveryProblem, parsePaperFindings } from "../src/findings.ts";
import { paperGoal, prepareCommand } from "../src/goal.ts";
import { localCommand, seatsOf } from "../src/local.ts";
import { parseArxiv, parseGithub, parseSource, parseVenue } from "../src/source.ts";

test("an arXiv paper is read from every address people paste", () => {
  for (const text of ["2610.00980", "arXiv:2610.00980", "https://arxiv.org/abs/2610.00980", "arxiv.org/pdf/2610.00980.pdf", "https://www.alphaxiv.org/abs/2610.00980?x=1"]) assert.equal(parseArxiv(text), "2610.00980", text);
  assert.equal(parseArxiv("https://arxiv.org/abs/2610.00980v2"), "2610.00980v2");
  assert.deepEqual(parseSource("cs/0112017"), { kind: "arxiv", id: "cs/0112017" });
});

test("nothing that a shell would read gets into the command", () => {
  for (const text of ["2610.00980; rm -rf /", "$(id)", "owner/name`id`", "https://evil.example/owner/name", "../..", "owner/name/tree/a..b", "--upload-pack=x/y"]) assert.equal(parseSource(text), null, text);
  for (const text of ['ICLR" 2027', "$(id)", "a`b`", "x\\y"]) assert.equal(parseVenue(text), null, text);
  assert.equal(parseVenue(" ICLR  2027 "), "ICLR 2027");
  assert.equal(prepareCommand({ source: { kind: "github", repo: parseGithub("github.com/a/b/tree/main")! }, code: parseGithub("c/d"), venue: "ICLR 2027" }), 'python3 kit/tools/prepare.py --github a/b --ref main --code c/d --venue "ICLR 2027"');
});

test("the goal fits what a start takes, with room for what the service adds", () => {
  const goal = paperGoal({ source: { kind: "arxiv", id: "2610.00980" }, code: parseGithub("a/b"), venue: "ICLR 2027", time: "2 hours" });
  assert.ok(Buffer.byteLength(goal) < 24_000);
  const most = paperGoal({ source: { kind: "files", name: "a.zip" }, code: parseGithub("a/b"), venue: "ICLR 2027", time: "2 hours", budget: "10M", focus: ["impact", "correctness"], supplementary: true });
  assert.ok(Buffer.byteLength(most) < 26_000);
  assert.match(goal, /--branch v1 https:\/\/github\.com\/systemind-team\/paper-review-swarm/);
  assert.doesNotMatch(paperGoal({ source: { kind: "files", name: "a.zip" }, placed: true }), /git clone/);
});

test("a review asked for less says so to the team, and one asked for everything reads as it always has", () => {
  const paper = { source: parseSource("2610.00980")!, time: "1 hour" };
  assert.equal(paperGoal({ ...paper, focus: ["writing", "impact", "correctness"] }), paperGoal(paper));
  assert.equal(paperGoal({ ...paper, focus: [] }), paperGoal(paper));
  // Impact is asked for in its own words: nothing wrong is needed for it, and only then.
  assert.match(paperGoal({ ...paper, focus: ["impact"] }), /Impact is what a reader takes away/);
  const goal = paperGoal({ ...paper, budget: "5M", focus: ["correctness"] });
  assert.doesNotMatch(goal, /Impact is what a reader takes away/);
  assert.match(goal, /--arxiv 2610\.00980 --focus correctness\n/);
  assert.match(goal, /Only this: whether what the paper says is right[^\n]*Correct no small errors\. Write no likely objections\./);
  assert.match(goal, /1 hour from the Room's opening and 5M tokens between its seats/);
  assert.doesNotMatch(goal, /supplementary/i);
  assert.match(paperGoal({ ...paper, supplementary: true }), /Supplementary: the attached files named `supplementary-…`/);
  // The brief and the tools refuse a change to a supplementary file, so the judge asks for none.
  assert.match(paperGoal({ ...paper, supplementary: true }), /names a source `file` of the paper and whose change there is words, a settled number, a bibliography entry or LaTeX has `edits` \(what changes in `supplementary\/` is said in `fix` alone\)/);
});

const good = { id: "F-01", severity: "high", kind: "error", category: "numbers", title: "A\u202e title", file: "paper/a.tex", line: 3, page: 1, quote: ["x"], summary: "s", consequence: "c", fix: "f", proof: { how: "h", output: "o" }, found_by: "codex-1", proved_by: "codex-2" };
test("a finding that cannot be read is left out and counted; the rest still show, worst first", () => {
  const parsed = parsePaperFindings(JSON.stringify({ version: 1, findings: [{ ...good, id: "F-02", severity: "low" }, good, { ...good, id: "F-03", proof: null }] }));
  assert.ok(parsed.ok);
  assert.deepEqual(parsed.review.findings.map((item) => item.id), ["F-01", "F-02"]);
  assert.equal(parsed.review.unread, 1);
  assert.equal(parsed.review.findings[0]!.title, "A title");
  assert.equal(parsePaperFindings("{").ok, false);
  assert.match(deliveryProblem(JSON.stringify({ version: 1, findings: [{}] }), "")!, /1 findings/);
});

test("what nobody could settle is read as a question", () => {
  const parsed = parsePaperFindings(JSON.stringify({ version: 1, findings: [good], questions: [{ question: "q", needs: "n" }, { question: "q" }] }));
  assert.ok(parsed.ok);
  assert.deepEqual(parsed.review.questions, [{ question: "q", needs: "n" }]);
});

test("the claims are read with the findings that say why one does not hold", () => {
  const claim = { claim: "c", where: "abstract", verdict: "fails", because: "b", findings: ["codex-1-1", "gone"] };
  const parsed = parsePaperFindings(JSON.stringify({ version: 1, findings: [{ ...good, suspect: "codex-1-1" }], claims: [claim, { ...claim, verdict: "maybe" }, { ...claim, verdict: "holds", findings: undefined }], areas: [{ area: "Method", readers: "codex-1", checked: "Table 1 with the text" }] }));
  assert.ok(parsed.ok);
  assert.deepEqual(parsed.review.claims.map((item) => [item.verdict, item.findings]), [["fails", [parsed.review.findings[0]!.key]], ["holds", []]]);
  assert.equal(parsed.review.areas[0]!.checked, "Table 1 with the text");
  // A review from before claims were asked for has none, and is read as it was.
  const before = parsePaperFindings(JSON.stringify({ version: 1, findings: [good] }));
  assert.ok(before.ok && before.review.claims.length === 0);
});

test("a team is two reviewers or more, and nobody has a part of their own", () => {
  assert.throws(() => seatsOf(["codex"]));
  assert.throws(() => seatsOf(["codex", "codex; id"]));
  assert.deepEqual(seatsOf(["codex", "claude-code", "codex"]).map((seat) => seat.name), ["codex-1", "claude-code-1", "codex-2"]);
  assert.doesNotMatch(paperGoal({ source: { kind: "files", name: "a.zip" }, time: "1 hour" }), /CLAIM|SUSPECT|PROVED|take\.py|suspects\.md/);
});

test("the local script writes a folder a run can start in", () => {
  const at = mkdtempSync(join(tmpdir(), "prs-"));
  writeFileSync(join(at, "my paper.tex"), "\\documentclass{article}");
  writeFileSync(join(at, "data.csv"), "1,2");
  const out = join(at, "out");
  const said = execFileSync("node", [fileURLToPath(new URL("../scripts/local-review.ts", import.meta.url)), join(at, "my paper.tex"), "--supplementary", join(at, "data.csv"), "--focus", "correctness", "--time", "1h", "--budget", "5M", "--agent", "codex", "--agent", "claude-code", "--out", out], { encoding: "utf8" });
  assert.match(said, /--agent codex \\\n\s+--agent claude-code/);
  assert.match(said, /'after: 1h'[^]*'budget: 5M tokens'/);
  for (const flag of ["--first-turn alone", "--said-by all", "--message-routing mentions-only", "--mention-gate"]) assert.ok(said.includes(flag), flag);
  for (const name of ["TASK.md", "inputs/my paper.tex", "inputs/supplementary-data.csv", "kit/tools/prepare.py", "kit/tools/assemble.py", ".review/check.mjs", ".review/findings.mts"]) assert.ok(existsSync(join(out, name)), name);
  assert.match(readFileSync(join(out, "TASK.md"), "utf8"), /prepare\.py --inputs --focus correctness/);
  const deep = localCommand(seatsOf(["claude-code", "claude-code"]), { after: "1h", budget: "5M" }, "high");
  assert.ok(deep.includes("--claude-effort high") && !deep.includes("--reasoning-effort"));
  // Agents of one's own think as they do by themselves; where nobody is named it is the two that were measured.
  assert.ok(!said.includes("--reasoning-effort"));
  const usual = execFileSync("node", [fileURLToPath(new URL("../scripts/local-review.ts", import.meta.url)), join(at, "my paper.tex"), "--out", join(at, "usual")], { encoding: "utf8" });
  assert.equal(usual.match(/--agent codex:gpt-6\.2-sol/g)?.length, 2);
  for (const part of ["--reasoning-effort xhigh", "'after: 1h'", "'budget: 5M tokens'"]) assert.ok(usual.includes(part), part);
});

test("any choice of edits gives the same file as applying its diff with git", () => {
  let seed = 7;
  const random = (most: number) => { seed = (seed * 48271) % 2147483647; return seed % most; };
  const at = mkdtempSync(join(tmpdir(), "prs-"));
  execFileSync("git", ["init", "-q"], { cwd: at });
  for (let round = 0; round < 60; round += 1) {
    const count = 1 + random(24);
    const lines = Array.from({ length: count }, (_, index) => `line ${index + 1}`);
    const before = lines.join("\n") + (random(3) ? "\n" : "");
    const edits: Edit[] = Array.from({ length: 1 + random(5) }, (_, index) => {
      const line = 1 + random(count);
      const old = lines.slice(line - 1, line - 1 + random(3));
      const next = Array.from({ length: random(3) }, (_, extra) => `new ${index}.${extra}`);
      return { file: "a b.tex", line, old, new: old.length + next.length ? next : ["new"] };
    });
    const after = applied({ "a b.tex": before }, edits)["a b.tex"]!;
    writeFileSync(join(at, "a b.tex"), before);
    writeFileSync(join(at, "p.patch"), unified({ "a b.tex": before }, edits));
    execFileSync("git", ["apply", "p.patch"], { cwd: at });
    // Taking every line out leaves nothing, with or without a last newline.
    assert.equal(readFileSync(join(at, "a b.tex"), "utf8").trimEnd(), after.trimEnd(), `round ${round}: ${JSON.stringify(edits)}`);
  }
});

test("the tool on the authors' own machine makes the same file as the page", () => {
  let seed = 11;
  const random = (most: number) => { seed = (seed * 48271) % 2147483647; return seed % most; };
  const words = (count: number) => Array.from({ length: count }, () => ["a", "b", "aa", "ab", "é"][random(5)]).join(" ");
  const at = mkdtempSync(join(tmpdir(), "prs-"));
  const [sources, all]: [Record<string, string>, Edit[]] = [{}, []];
  for (let round = 0; round < 80; round += 1) {
    const file = `f${round}.tex`;
    const lines = Array.from({ length: 1 + random(4) }, () => words(1 + random(6)));
    sources[file] = lines.join("\n") + (random(2) ? "\n" : "");
    const edits = Array.from({ length: 1 + random(5) }, (): Edit => {
      const line = 1 + random(lines.length);
      const old = lines.slice(line - 1, line - 1 + random(3));
      // Most edits change a few words of a line, as a finding does.
      const next = old.length && random(4) ? old.map((held) => held.split(" ").map((word) => (random(4) ? word : words(random(3)))).join(" ")) : Array.from({ length: random(3) }, () => words(2));
      return { file, line, old, new: old.length + next.length ? next : ["new"] };
    });
    all.push(...together(edits));
  }
  mkdirSync(join(at, "paper"));
  for (const [file, text] of Object.entries(sources)) writeFileSync(join(at, "paper", file), text);
  writeFileSync(join(at, "findings.json"), JSON.stringify({ findings: [{ id: "F-01", edits: all.map((edit) => ({ ...edit, file: `paper/${edit.file}` })) }] }));
  execFileSync("python3", [fileURLToPath(new URL("../tools/apply.py", import.meta.url)), at, join(at, "paper")]);
  const after = applied(sources, all);
  assert.ok(all.length > 120);
  for (const [file, text] of Object.entries(sources)) assert.equal(readFileSync(join(at, "paper", file), "utf8"), after[file] ?? text, file);
  rmSync(at, { recursive: true });
});

test("two findings change their own words of one line, in any choice, and git takes the diff", () => {
  const line = "We gain 3.1 points on on all hosts, a pivotal tapestry, as in the table.";
  const source = { "a.tex": `one\n${line}\nlast` };
  const edit = (from: string, to: string): Edit => ({ file: "a.tex", line: 2, old: [line], new: [line.replace(from, to)] });
  const [number, twice, flourish] = [edit("3.1", "1.3"), edit("on on", "on"), edit(", a pivotal tapestry,", ",")];
  const below: Edit = { file: "a.tex", line: 2, old: [line, "last"], new: [line, "end"] };
  assert.equal(applied(source, [number!, twice!, flourish!, below])["a.tex"], "one\nWe gain 1.3 points on all hosts, as in the table.\nend");
  assert.equal(applied(source, [flourish!])["a.tex"], `one\n${line.replace(", a pivotal tapestry,", ",")}\nlast`);
  assert.ok(clash(number!, edit("gain 3.1 points", "lose")));
  const at = mkdtempSync(join(tmpdir(), "edits-"));
  writeFileSync(join(at, "a.tex"), source["a.tex"]);
  writeFileSync(join(at, "p.patch"), unified(source, [below, flourish!, number!, twice!]));
  execFileSync("git", ["apply", "p.patch"], { cwd: at });
  assert.equal(readFileSync(join(at, "a.tex"), "utf8"), "one\nWe gain 1.3 points on all hosts, as in the table.\nend");
  rmSync(at, { recursive: true });
});

test("edits of the same words are not made together, and an edit of other words than the file's is not made", () => {
  const edit = (line: number, old: string[]): Edit => ({ file: "a.tex", line, old, new: ["x"] });
  assert.ok(clash(edit(1, ["a", "b"]), edit(2, ["b"])));
  assert.ok(!clash(edit(1, ["a"]), edit(2, ["b"])));
  assert.equal(together([edit(1, ["a", "b"]), edit(2, ["b"]), edit(3, ["c"])]).length, 2);
  assert.deepEqual(applied({ "a.tex": "a\nb\n" }, [edit(1, ["other"])]), {});
});

test("a finding's edits stay inside the paper, or it has none", () => {
  const read = (edits: unknown) => { const parsed = parsePaperFindings(JSON.stringify({ version: 1, findings: [{ ...good, edits }] })); assert.ok(parsed.ok); return parsed.review.findings[0]!.edits; };
  const edit = { file: "paper/s/a.tex", line: 2, old: ["a"], new: ["b"] };
  assert.deepEqual(read([edit]), [{ ...edit, file: "s/a.tex" }]);
  for (const wrong of [{ file: "paper/../x" }, { file: "/etc/x.tex" }, { file: "paper/s/../../x.tex" }, { file: "paper/.github/workflows/a.md" }, { file: "paper/Makefile" }, { line: 0 }, { file: "paper/requirements.txt" }, { file: "paper/CLAUDE.md" }, { new: ["a\nb"] }, { new: ["a \u202e b"] }, { old: [], new: [] }, { new: "b" }]) assert.deepEqual(read([edit, { ...edit, ...wrong }]), [], JSON.stringify(wrong));
  assert.deepEqual(read(undefined), []);
});

test("whoever judges a review sees only its files, so no criterion is about anything else", () => {
  for (const supplementary of [false, true]) {
    const criteria = paperGoal({ source: { kind: "files", name: "a.zip" }, supplementary }).split("\n").filter((line) => line.startsWith("- [ ] "));
    assert.equal(criteria.length, 7);
    for (const line of criteria) assert.doesNotMatch(line, /`(?!deliverables\/|supplementary\/)[\w-]+\/|\bboard\b/);
  }
});

test("a goal with a venue asks for that venue's own criteria", () => {
  const goal = (venue: string | null) => paperGoal({ source: { kind: "files", name: "a.zip" }, venue });
  assert.match(goal("ICLR 2027"), /## The venue\n\nWhat ICLR 2027 asks/);
  assert.doesNotMatch(goal(null), /venue\.md/);
});
