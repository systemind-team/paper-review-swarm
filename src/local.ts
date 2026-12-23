import { paperGoal, type GoalInput } from "./goal.ts";

/**
 * A review on the person's own machine (`docs/local.md`, `scripts/local-review.ts`): the same goal,
 * on their own Codex or Claude Code. What SharedNet adds in a hosted run (who proves, and a judge)
 * is a few lines of brief here, and a check run when a seat says DONE.
 */
export type Seat = { name: string; driver: "codex" | "claude-code"; model: string | null; proves: boolean };

/** One seat in four proves what the others raise, at least one, and the last ones. */
export function seatsOf(agents: readonly string[]): Seat[] {
  if (agents.length < 2) throw new Error("A review needs at least two agents: one raises a suspect, another proves it.");
  const counts = new Map<string, number>();
  const provers = Math.max(1, Math.floor(agents.length / 4));
  return agents.map((raw, index) => {
    const match = /^(codex|claude-code)(?::([A-Za-z0-9._/-][A-Za-z0-9._/:-]{0,99}))?$/.exec(raw.trim());
    if (!match) throw new Error(`--agent ${raw}: write codex, claude-code, codex:<model> or claude-code:<model>.`);
    const driver = match[1] as Seat["driver"];
    counts.set(driver, (counts.get(driver) ?? 0) + 1);
    return { name: `${driver}-${counts.get(driver)}`, driver, model: match[2] ?? null, proves: index >= agents.length - provers };
  });
}

const names = (seats: readonly Seat[]): string => seats.map((seat) => `\`${seat.name}\``).join(", ");

export function localTask(input: GoalInput, seats: readonly Seat[]): string {
  return `${paperGoal({ ...input, placed: true }).trimEnd()}

## This team

You are ${seats.length} agents in one SharedNet Room. You share this workspace and talk only through the Room.

- ${names(seats.filter((seat) => !seat.proves))}: read the areas and raise suspects.
- ${names(seats.filter((seat) => seat.proves))}: prove or dismiss every suspect, and read areas while none is waiting. When everything under "Before anyone says DONE" holds, post DONE as a message of its own.
- DONE runs \`${CHECK}\`. If it fails, \`runner\` says why in the Room: fix that, then post DONE again.
`;
}

export const CHECK = "node .review/check.mjs";
export function localCommand(seats: readonly Seat[], until: { after: string; budget: string }): string {
  return ['sharednet goal run TASK.md --session "$SID"', ...seats.map((seat) => `--agent ${seat.driver}${seat.model ? `:${seat.model}` : ""}`), `--until 'check: ${CHECK}'`, "--until 'said: /^DONE$/'", `--until 'after: ${until.after}'`, `--until 'budget: ${until.budget} tokens'`, "--check-every 1d"].join(" \\\n  ");
}

export const CHECK_SCRIPT = `// Exits 0 when deliverables/ holds what the review asks for, read as sharednet.ai/paper-review reads it.
import { readFileSync } from "node:fs";
import { deliveryProblem } from "./findings.mts";

const read = (name) => {
  try {
    return readFileSync(new URL(\`../deliverables/\${name}\`, import.meta.url), "utf8");
  } catch {
    return null;
  }
};
const problem = deliveryProblem(read("findings.json"), read("report.md"));
console.log(problem ? \`Not done yet: \${problem}.\` : "The review is in the shape it was asked for.");
process.exit(problem ? 1 : 0);
`;
