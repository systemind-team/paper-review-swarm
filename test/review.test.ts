import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { applied, clash, together, unified, type Edit } from "../src/edits.ts";
import { deliveryProblem, parsePaperFindings } from "../src/findings.ts";
import { paperGoal, prepareCommand } from "../src/goal.ts";
import { seatsOf } from "../src/local.ts";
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
  assert.match(goal, /--branch v1 https:\/\/github\.com\/systemind-team\/paper-review-swarm/);
  assert.doesNotMatch(paperGoal({ source: { kind: "files", name: "a.zip" }, placed: true }), /git clone/);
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

test("the team always has a seat that proves what another raised", () => {
  assert.throws(() => seatsOf(["codex"]));
  assert.throws(() => seatsOf(["codex", "codex; id"]));
  assert.deepEqual(seatsOf(["codex", "claude-code", "codex"]).map((seat) => [seat.name, seat.proves]), [["codex-1", false], ["claude-code-1", false], ["codex-2", true]]);
});

test("the local script writes a folder a run can start in", () => {
  const at = mkdtempSync(join(tmpdir(), "prs-"));
  writeFileSync(join(at, "my paper.tex"), "\\documentclass{article}");
  const out = join(at, "out");
  const said = execFileSync("node", [fileURLToPath(new URL("../scripts/local-review.ts", import.meta.url)), join(at, "my paper.tex"), "--agent", "codex", "--agent", "claude-code", "--out", out], { encoding: "utf8" });
  assert.match(said, /--agent codex \\\n\s+--agent claude-code/);
  for (const name of ["TASK.md", "inputs/my paper.tex", "kit/tools/prepare.py", "kit/tools/assemble.py", ".review/check.mjs", ".review/findings.mts"]) assert.ok(existsSync(join(out, name)), name);
  assert.match(readFileSync(join(out, "TASK.md"), "utf8"), /prepare\.py --inputs/);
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

test("edits that touch one line are not made together, and an edit of other words than the file's is not made", () => {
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
  for (const wrong of [{ file: "paper/../x" }, { file: "/etc/x.tex" }, { file: "paper/s/../../x.tex" }, { file: "paper/.github/workflows/a.md" }, { file: "paper/Makefile" }, { line: 0 }, { new: ["a\nb"] }, { old: [], new: [] }, { new: "b" }]) assert.deepEqual(read([edit, { ...edit, ...wrong }]), [], JSON.stringify(wrong));
  assert.deepEqual(read(undefined), []);
});

test("a goal with a venue asks for that venue's own criteria", () => {
  const goal = (venue: string | null) => paperGoal({ source: { kind: "files", name: "a.zip" }, venue });
  assert.match(goal("ICLR 2027"), /## Review it for ICLR 2027/);
  assert.doesNotMatch(goal(null), /venue\.md/);
});
