/**
 * What a paper review hands in: `findings.json`, built by `tools/assemble.py` from what agents
 * wrote about a paper nobody here controls. Nothing in it is trusted: every field is checked for
 * its type, cut to a length and stripped of control characters before a page shows it. A finding
 * that is not this shape is left out and counted; a file that is not is refused whole.
 */
export const SEVERITIES = ["critical", "high", "medium", "low"] as const;
export type Severity = (typeof SEVERITIES)[number];
export const CATEGORIES = ["writing", "ai-writing", "layout", "figure", "reference", "submission", "numbers", "code", "rerun", "theory", "citation", "novelty", "design", "integrity"] as const;
export type Category = (typeof CATEGORIES)[number] | "other";

export type PaperFinding = {
  id: string;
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
  foundBy: string | null;
  provedBy: string | null;
};
export type Objection = { objection: string; why: string; where: string; answer: string };
export type PaperReview = {
  source: string;
  pages: number | null;
  venue: string | null;
  suspected: number | null;
  dismissed: number | null;
  correctedLines: number;
  findings: PaperFinding[];
  objections: Objection[];
  areas: Array<{ area: string; readers: string }>;
  /** Findings in the file that this reader could not read. */
  unread: number;
};
export type Parsed = { ok: true; review: PaperReview } | { ok: false; error: string };

const MOST = { findings: 300, objections: 5, areas: 300, quote: 30 } as const;
const record = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);
const cut = (value: string, limit: number): string => [...value].slice(0, limit).join("");
const block = (value: unknown, limit: number): string | null => (typeof value === "string" ? cut(value.replace(/\r\n?/g, "\n").replace(/[^\P{Cc}\n\t]|[\u2028\u2029\u202a-\u202e\u2066-\u2069]/gu, ""), limit).trimEnd() || null : null);
const line = (value: unknown, limit: number): string | null => (typeof value === "string" ? cut(value.replace(/[\p{Cc}\u2028\u2029]/gu, " ").replace(/[\u202a-\u202e\u2066-\u2069]/g, "").replace(/\s+/g, " ").trim(), limit) || null : null);
const count = (value: unknown): number | null => (typeof value === "number" && Number.isSafeInteger(value) && value >= 0 && value <= 1_000_000 ? value : null);

function finding(value: unknown): PaperFinding | null {
  if (!record(value) || typeof value.id !== "string" || !/^F-\d{2,3}$/.test(value.id) || !record(value.proof)) return null;
  const severity = SEVERITIES.find((item) => item === value.severity);
  const title = line(value.title, 200);
  const summary = block(value.summary, 1500);
  const fix = block(value.fix, 2500);
  const how = block(value.proof.how, 1200);
  const output = block(value.proof.output, 6000);
  if (!severity || !title || !summary || !fix || !how || !output) return null;
  return {
    id: value.id,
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
      correctedLines: count(value.corrected_lines) ?? 0,
      findings,
      objections: (Array.isArray(value.objections) ? value.objections : []).slice(0, MOST.objections).flatMap((item) => {
        if (!record(item)) return [];
        const [objection, why, where, answer] = [line(item.objection, 1000), line(item.why, 1000), line(item.where, 200), line(item.answer, 1000)];
        return objection && why && where && answer ? [{ objection, why, where, answer }] : [];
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
