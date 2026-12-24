import { fits, type Edit, type Sources } from "./edits.ts";

/**
 * What a paper review hands in: `findings.json`, built by `tools/assemble.py` from what agents
 * wrote about a paper nobody here controls. Nothing in it is trusted: every field is checked for
 * its type, cut to a length and stripped of control characters before a page shows it. A finding
 * that is not this shape is left out and counted; a file that is not is refused whole.
 */
export const SEVERITIES = ["critical", "high", "medium", "low"] as const;
export type Severity = (typeof SEVERITIES)[number];
export const CATEGORIES = ["writing", "ai-writing", "layout", "figure", "reference", "submission", "numbers", "code", "rerun", "theory", "citation", "novelty", "design", "impact", "integrity"] as const;
export type Category = (typeof CATEGORIES)[number] | "other";

export type PaperFinding = {
  id: string;
  /** What it is known by while the review runs and its list is written again, worst first, each time: its suspect's name in the Room. The id, where a file names none. */
  key: string;
  severity: Severity;
  kind: "error" | "suggestion";
  category: Category;
  title: string;
  file: string | null;
  line: number | null;
  page: number | null;
  quote: string[];
  summary: string;
  consequence: string | null;
  fix: string;
  proof: { how: string; output: string };
  /** The change itself, ready to make; empty where it takes the authors' own work. */
  edits: Edit[];
  foundBy: string | null;
  provedBy: string | null;
};
/** `criterion`: what the venue asks its reviewers to judge that this falls under. `advice`: what to do about it before submitting. */
export type Objection = { objection: string; why: string; where: string; answer: string; criterion: string | null; advice: string | null };
export type PaperReview = {
  source: string;
  pages: number | null;
  venue: string | null;
  suspected: number | null;
  dismissed: number | null;
  /** The commit that was read, where the paper came from a repository. */
  commit: string | null;
  correctedLines: number;
  /** The small corrections, offered together. */
  corrections: Edit[];
  findings: PaperFinding[];
  objections: Objection[];
  areas: Array<{ area: string; readers: string }>;
  /** Findings in the file that this reader could not read. */
  unread: number;
};
export type Parsed = { ok: true; review: PaperReview } | { ok: false; error: string };

const MOST = { findings: 300, objections: 5, areas: 300, quote: 30, edits: 20, corrections: 2000 } as const;
const record = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);
const cut = (value: string, limit: number): string => [...value].slice(0, limit).join("");
const block = (value: unknown, limit: number): string | null => (typeof value === "string" ? cut(value.replace(/\r\n?/g, "\n").replace(/[^\P{Cc}\n\t]|[\u2028\u2029\u202a-\u202e\u2066-\u2069]/gu, ""), limit).trimEnd() || null : null);
const line = (value: unknown, limit: number): string | null => (typeof value === "string" ? cut(value.replace(/[\p{Cc}\u2028\u2029]/gu, " ").replace(/[\u202a-\u202e\u2066-\u2069]/g, "").replace(/\s+/g, " ").trim(), limit) || null : null);
const count = (value: unknown): number | null => (typeof value === "number" && Number.isSafeInteger(value) && value >= 0 && value <= 1_000_000 ? value : null);

/** What an edit may touch: the paper's own text. Never a build file, a script or a hidden folder, since the edits may become a pull request. */
const TEXT_FILE = /^paper\/[^\p{Cc}\\]+\.(?:tex|bib|bbl|sty|cls|bst|tikz|typ)$/iu;
/** What the page would not show of a line, or would show in another order than it is. */
const UNSEEN = /[^\P{Cc}\t]|[\u2028\u2029\u202a-\u202e\u2066-\u2069]/u;
/** Edits as agents wrote them: of a file inside the paper, each line one line and free of control characters. All or none. */
function edits(value: unknown, most: number): Edit[] {
  if (!Array.isArray(value) || value.length > most) return [];
  const lines = (side: unknown): string[] | null => (Array.isArray(side) && side.length <= 400 && side.every((item) => typeof item === "string" && item.length <= 20_000 && !/[\n\r\0]/.test(item)) ? (side as string[]) : null);
  const read = value.map((item): Edit | null => {
    if (!record(item) || typeof item.file !== "string" || item.file.length > 300 || !TEXT_FILE.test(item.file) || item.file.split("/").some((part) => !part || part.startsWith(".")) || !count(item.line)) return null;
    const [old, next] = [lines(item.old), lines(item.new)];
    return old && next && old.length + next.length && !next.some((line) => UNSEEN.test(line)) ? { file: item.file.slice("paper/".length), line: item.line as number, old, new: next } : null;
  });
  return read.every((item): item is Edit => item !== null) ? read : [];
}

/** The files the edits touch, as given, by their path in the paper. A file that is not text, or that was not UTF-8, is left out, and its edits then do not fit. */
export function parseSources(text: string | null): Sources {
  try {
    const value: unknown = JSON.parse(text ?? "{}");
    return record(value) ? Object.fromEntries(Object.entries(value).flatMap(([name, held]) => (name.startsWith("paper/") && typeof held === "string" && !held.includes("\uFFFD") ? [[name.slice("paper/".length), held]] : []))) : {};
  } catch {
    return {};
  }
}
/** Whether a finding's change can be made here: it has edits, and each is of the source as given. */
export const ready = (list: readonly Edit[], sources: Sources): boolean => list.length > 0 && list.every((edit) => fits(edit, sources[edit.file]));

const ID = /^F-\d{2,3}$/;
/** A suspect's name as its raiser gave it: the seat's, and a number. */
const SUSPECT = /^[a-z]+(?:-[a-z]+)*-\d{1,3}-\d{1,4}$/;
/** What a finding may be asked for by (`PaperFinding.key`). */
export const isFindingKey = (value: unknown): value is string => typeof value === "string" && (ID.test(value) || SUSPECT.test(value));

function finding(value: unknown): PaperFinding | null {
  if (!record(value) || typeof value.id !== "string" || !ID.test(value.id) || !record(value.proof)) return null;
  const severity = SEVERITIES.find((item) => item === value.severity);
  const title = line(value.title, 200);
  const summary = block(value.summary, 1500);
  const fix = block(value.fix, 2500);
  const how = block(value.proof.how, 1200);
  const output = block(value.proof.output, 6000);
  if (!severity || !title || !summary || !fix || !how || !output) return null;
  return {
    id: value.id,
    key: typeof value.suspect === "string" && SUSPECT.test(value.suspect) ? value.suspect : value.id,
    severity,
    kind: value.kind === "suggestion" ? "suggestion" : "error",
    category: CATEGORIES.find((item) => item === value.category) ?? "other",
    title,
    file: line(value.file, 300),
    line: count(value.line) || null,
    page: count(value.page) || null,
    quote: (Array.isArray(value.quote) ? value.quote : []).slice(0, MOST.quote).flatMap((item) => (typeof item === "string" ? [block(item, 4000) ?? ""] : [])),
    summary,
    consequence: line(value.consequence, 240),
    fix,
    proof: { how, output },
    edits: edits(value.edits, MOST.edits),
    foundBy: line(value.found_by, 40),
    provedBy: line(value.proved_by, 40),
  };
}

export function parsePaperFindings(text: string): Parsed {
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    return { ok: false, error: "findings.json is not valid JSON" };
  }
  if (!record(value) || value.version !== 1) return { ok: false, error: "findings.json is not version 1" };
  if (!Array.isArray(value.findings)) return { ok: false, error: "findings must be a list" };
  const paper = record(value.paper) ? value.paper : {};
  const read = value.findings.slice(0, MOST.findings).map(finding);
  const findings = read.filter((item): item is PaperFinding => item !== null);
  if (new Set(findings.map((item) => item.id)).size !== findings.length) return { ok: false, error: "two findings have one id" };
  // Two that name one suspect: each goes by its id.
  for (const item of findings) if (findings.some((other) => other !== item && other.key === item.key)) for (const other of findings.filter((held) => held.key === item.key)) other.key = other.id;
  const rank = (item: PaperFinding): number => SEVERITIES.indexOf(item.severity) * 2 + (item.kind === "suggestion" ? 1 : 0);
  findings.sort((left, right) => rank(left) - rank(right));
  return {
    ok: true,
    review: {
      source: line(paper.source, 200) ?? "",
      pages: count(paper.pages),
      venue: line(paper.venue, 80),
      suspected: count(value.suspected),
      dismissed: count(value.dismissed),
      commit: typeof paper.commit === "string" && /^[0-9a-f]{40}$/.test(paper.commit) ? paper.commit : null,
      correctedLines: count(value.corrected_lines) ?? 0,
      corrections: edits(value.corrections, MOST.corrections),
      findings,
      objections: (Array.isArray(value.objections) ? value.objections : []).slice(0, MOST.objections).flatMap((item) => {
        if (!record(item)) return [];
        const [objection, why, where, answer] = [line(item.objection, 1000), line(item.why, 1000), line(item.where, 200), line(item.answer, 1000)];
        return objection && why && where && answer ? [{ objection, why, where, answer, criterion: line(item.criterion, 300), advice: line(item.advice, 1000) }] : [];
      }),
      areas: (Array.isArray(value.areas) ? value.areas : []).slice(0, MOST.areas).flatMap((item) => (record(item) && line(item.area, 200) ? [{ area: line(item.area, 200)!, readers: line(item.readers, 200) ?? "" }] : [])),
      unread: value.findings.length - findings.length,
    },
  };
}

/** Why a delivery is not one yet, or null: what the local check says (`src/local.ts`). */
export function deliveryProblem(findings: string | null, report: string | null): string | null {
  if (findings === null) return "deliverables/findings.json is not there: run python3 kit/tools/assemble.py";
  const parsed = parsePaperFindings(findings);
  if (!parsed.ok) return parsed.error;
  if (parsed.review.unread) return `${parsed.review.unread} findings are not in the shape the goal asks for`;
  return report?.includes("## Fix before you submit") ? null : "deliverables/report.md is not the report assemble.py writes";
}
