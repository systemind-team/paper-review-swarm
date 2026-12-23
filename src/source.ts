/**
 * What a paper review reads. A person pastes an arXiv address or a GitHub repository, or attaches
 * files (a LaTeX zip, an Overleaf download, a PDF). Everything here ends up in a goal and on
 * agents' command lines, so each part is held to the characters arXiv and GitHub themselves allow.
 */
export type Repo = { owner: string; name: string; ref: string | null };
export type PaperSource =
  | { kind: "arxiv"; id: string }
  | { kind: "github"; repo: Repo }
  | { kind: "files"; name: string };

const ARXIV = /^(?:(?:https?:\/\/)?(?:www\.|export\.)?(?:arxiv\.org\/(?:abs|pdf|html|e-print|src)|alphaxiv\.org\/(?:abs|pdf|overview))\/|arxiv:\s*)?(\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?\/\d{7})(v\d{1,2})?(?:\.pdf)?\/?(?:[?#].*)?$/i;
const OWNER = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$/;
const NAME = /^[A-Za-z0-9._-]{1,100}$/;
const REF = /^[A-Za-z0-9][A-Za-z0-9._/-]{0,119}$/;

export function parseArxiv(input: string): string | null {
  const match = ARXIV.exec(input.trim());
  return match ? `${match[1]}${(match[2] ?? "").toLowerCase()}` : null;
}

export function parseGithub(input: string): Repo | null {
  const text = input.trim();
  if (!text || text.length > 300 || /\s/.test(text)) return null;
  const path = text.replace(/^https?:\/\//i, "").replace(/^(?:www\.)?github\.com\//i, "").split(/[?#]/)[0]!.replace(/\/+$/, "");
  const [owner, raw, kind, ...rest] = path.split("/");
  const name = (raw ?? "").replace(/\.git$/i, "");
  if (!owner || !OWNER.test(owner) || !NAME.test(name) || name === "." || name === "..") return null;
  if (kind === undefined) return { owner, name, ref: null };
  const ref = rest.join("/");
  if ((kind !== "tree" && kind !== "commit") || !REF.test(ref) || ref.includes("..") || ref.includes("//")) return null;
  return { owner, name, ref };
}

/** What a pasted address names: an arXiv paper first, since `cs/0112017` also reads as owner/name. */
export function parseSource(input: string): PaperSource | null {
  const id = parseArxiv(input);
  if (id) return { kind: "arxiv", id };
  const repo = parseGithub(input);
  return repo ? { kind: "github", repo } : null;
}

export const slugOf = (repo: Pick<Repo, "owner" | "name">): string => `${repo.owner}/${repo.name}`;
export const sourceName = (source: PaperSource): string => (source.kind === "arxiv" ? `arXiv:${source.id}` : source.kind === "github" ? slugOf(source.repo) : source.name);

/** A venue as a goal and a command line may carry it: its name and year, plain characters only. */
export function parseVenue(input: string): string | null {
  const venue = input.replace(/\s+/g, " ").trim();
  return /^[A-Za-z0-9][A-Za-z0-9 .,&+()/-]{1,59}$/.test(venue) ? venue : null;
}
