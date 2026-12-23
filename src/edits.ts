/**
 * The changes a review proposes, as edits an author accepts one by one, some, or all. An edit
 * replaces the lines `old`, starting at `line` of the file as given, with `new`; with no `old` it
 * inserts before that line. Every edit is of the source as given, so any choice of them applies.
 */
export type Edit = { file: string; line: number; old: string[]; new: string[] };
/** The files the edits touch, as the authors gave them (`deliverables/source.json`). */
export type Sources = Record<string, string>;

/** Two edits that cannot both be made: they replace a line in common, or insert at one place. */
export function clash(a: Edit, b: Edit): boolean {
  if (a.file !== b.file) return false;
  if (!a.old.length && !b.old.length) return a.line === b.line;
  const inside = (point: Edit, span: Edit) => point.line > span.line && point.line < span.line + span.old.length;
  if (!a.old.length) return inside(a, b);
  if (!b.old.length) return inside(b, a);
  return a.line < b.line + b.old.length && b.line < a.line + a.old.length;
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

/** Every touched file with the edits made. Edits that do not fit or that clash are left out. */
export function applied(sources: Sources, edits: readonly Edit[]): Sources {
  const out: Sources = {};
  const made = together(edits.filter((edit) => fits(edit, sources[edit.file])));
  for (const file of new Set(made.map((edit) => edit.file))) {
    const lines = sources[file]!.split("\n");
    for (const edit of inOrder(made.filter((item) => item.file === file)).reverse()) lines.splice(edit.line - 1, edit.old.length, ...edit.new);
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
    const mine = inOrder(made.filter((edit) => edit.file === file));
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
