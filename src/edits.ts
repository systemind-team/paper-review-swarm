/**
 * The changes a review proposes, as edits an author accepts one by one, some, or all. An edit
 * replaces the lines `old`, starting at `line` of the file as given, with `new`; with no `old` it
 * inserts before that line. Every edit is of the source as given, so any choice of them applies.
 */
export type Edit = { file: string; line: number; old: string[]; new: string[] };
/** The files the edits touch, as the authors gave them (`deliverables/source.json`). */
export type Sources = Record<string, string>;

type Span = { from: number; to: number; text: string };
const sizeOf = (lines: readonly string[]): number => lines.reduce((sum, line) => sum + line.length + 1, 0);
/** What an edit really changes, in characters from the start of its first line: from the first that differs to the last. LaTeX often holds a paragraph in one line, and two findings may each change their own words of it. */
export function spanOf(edit: Edit): Span {
  const [old, next] = [edit.old, edit.new].map((lines) => lines.map((line) => `${line}\n`).join("")) as [string, string];
  const most = Math.min(old.length, next.length);
  let head = 0;
  while (head < most && old[head] === next[head]) head += 1;
  let tail = 0;
  while (tail < most - head && old[old.length - 1 - tail] === next[next.length - 1 - tail]) tail += 1;
  return { from: head, to: old.length - tail, text: next.slice(head, next.length - tail) };
}

/** Two edits that cannot both be made: they change a character in common, or insert at one place. Both are of the file as given. */
export function clash(a: Edit, b: Edit): boolean {
  if (a.file !== b.file) return false;
  if (a.line > b.line) return clash(b, a);
  if (b.line - a.line > a.old.length) return false;
  const start = sizeOf(a.old.slice(0, b.line - a.line));
  const [one, two] = [spanOf(a), spanOf(b)];
  const [from, to] = [two.from + start, two.to + start];
  if (one.from === one.to && from === to) return one.from === from;
  return one.from < to && from < one.to;
}

/** The edits that can be made together, in the order given: one that clashes with an earlier one is left out. */
export function together(edits: readonly Edit[]): Edit[] {
  const kept: Edit[] = [];
  for (const edit of edits) if (!kept.some((held) => clash(held, edit))) kept.push(edit);
  return kept;
}

/** Whether the edit's lines are what the file says there. */
export function fits(edit: Edit, source: string | undefined): boolean {
  if (source === undefined || !Number.isInteger(edit.line) || edit.line < 1) return false;
  const lines = source.split("\n");
  return edit.line + edit.old.length - 1 <= lines.length && edit.old.every((line, index) => lines[edit.line - 1 + index] === line);
}

const inOrder = (edits: readonly Edit[]): Edit[] => [...edits].sort((a, b) => a.line - b.line || a.old.length - b.old.length);

/** Edits of one file that do not clash, as edits that share no line: those that touch one line become one edit of it. */
function joined(edits: readonly Edit[]): Edit[] {
  const groups: Edit[][] = [];
  let end = 0;
  for (const edit of inOrder(edits)) {
    if (groups.length && edit.line < end) groups.at(-1)!.push(edit);
    else groups.push([edit]);
    end = Math.max(end, edit.line + edit.old.length);
  }
  return groups.map((group) => {
    if (group.length === 1) return group[0]!;
    const { file, line } = group[0]!;
    const old: string[] = [];
    for (const edit of group) edit.old.forEach((held, index) => { old[edit.line - line + index] = held; });
    let text = old.map((held) => `${held}\n`).join("");
    const spans = group.map((edit) => { const span = spanOf(edit); const start = sizeOf(old.slice(0, edit.line - line)); return { from: span.from + start, to: span.to + start, text: span.text }; });
    for (const span of spans.sort((a, b) => b.from - a.from || b.to - a.to)) text = text.slice(0, span.from) + span.text + text.slice(span.to);
    return { file, line, old, new: text ? text.slice(0, -1).split("\n") : [] };
  });
}

/** Every touched file with the edits made. Edits that do not fit or that clash are left out. */
export function applied(sources: Sources, edits: readonly Edit[]): Sources {
  const out: Sources = {};
  const made = together(edits.filter((edit) => fits(edit, sources[edit.file])));
  for (const file of new Set(made.map((edit) => edit.file))) {
    const lines = sources[file]!.split("\n");
    for (const edit of joined(made.filter((item) => item.file === file)).reverse()) lines.splice(edit.line - 1, edit.old.length, ...edit.new);
    out[file] = lines.join("\n");
  }
  return out;
}

const CONTEXT = 3;
/** The edits as one unified diff, which `git apply` takes. */
export function unified(sources: Sources, edits: readonly Edit[]): string {
  const made = together(edits.filter((edit) => fits(edit, sources[edit.file])));
  const out: string[] = [];
  for (const file of [...new Set(made.map((edit) => edit.file))].sort()) {
    const all = sources[file]!.split("\n");
    // A last empty piece is the file's final newline, not a line of it.
    const ends = all.at(-1) === "";
    const lines = ends ? all.slice(0, -1) : all;
    out.push(`diff --git a/${file} b/${file}`, `--- a/${file}`, `+++ b/${file}`);
    const mine = joined(made.filter((edit) => edit.file === file));
    let shift = 0;
    for (let at = 0; at < mine.length;) {
      let last = at;
      while (last + 1 < mine.length && mine[last + 1]!.line - (mine[last]!.line + mine[last]!.old.length) <= 2 * CONTEXT) last += 1;
      const group = mine.slice(at, last + 1);
      const from = Math.max(1, group[0]!.line - CONTEXT);
      const until = Math.min(lines.length, group.at(-1)!.line + group.at(-1)!.old.length - 1 + CONTEXT);
      const body: string[] = [];
      const keep = (number: number) => { body.push(` ${lines[number - 1]}`); if (number === lines.length && !ends) body.push("\\ No newline at end of file"); };
      let next = from;
      for (const edit of group) {
        for (; next < edit.line; next += 1) keep(next);
        body.push(...edit.old.map((line) => `-${line}`));
        next += edit.old.length;
        const reaches = !ends && edit.old.length > 0 && next > lines.length;
        if (reaches) body.push("\\ No newline at end of file");
        body.push(...edit.new.map((line) => `+${line}`));
        if (reaches && edit.new.length) body.push("\\ No newline at end of file");
      }
      for (; next <= until; next += 1) keep(next);
      const olds = body.filter((line) => line[0] === " " || line[0] === "-").length;
      const news = body.filter((line) => line[0] === " " || line[0] === "+").length;
      out.push(`@@ -${olds ? from : from - 1},${olds} +${news ? from + shift : from + shift - 1},${news} @@`, ...body);
      shift += news - olds;
      at = last + 1;
    }
  }
  return out.length ? `${out.join("\n")}\n` : "";
}
