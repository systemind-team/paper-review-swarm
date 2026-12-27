import { paperGoal, type GoalInput } from "./goal.ts";

/**
 * A review on the person's own machine (`docs/local.md`, `scripts/local-review.ts`): the same goal,
 * on their own Codex or Claude Code. What SharedNet adds in a hosted run, a judge, is a check here,
 * run when somebody says DONE.
 */
export type Seat = { name: string; driver: "codex" | "claude-code"; model: string | null };

export function seatsOf(agents: readonly string[]): Seat[] {
  if (agents.length < 2) throw new Error("A review needs at least two agents: one finds something, another sees that it is so.");
  const counts = new Map<string, number>();
  return agents.map((raw) => {
    const match = /^(codex|claude-code)(?::([A-Za-z0-9._/-][A-Za-z0-9._/:-]{0,99}))?$/.exec(raw.trim());
    if (!match) throw new Error(`--agent ${raw}: write codex, claude-code, codex:<model> or claude-code:<model>.`);
    const driver = match[1] as Seat["driver"];
    counts.set(driver, (counts.get(driver) ?? 0) + 1);
    return { name: `${driver}-${counts.get(driver)}`, driver, model: match[2] ?? null };
  });
}

export function localTask(input: GoalInput, seats: readonly Seat[]): string {
  return `${paperGoal({ ...input, placed: true }).trimEnd()}

You are ${seats.length} agents. When you have all said DONE, \`${CHECK}\` is run; if it fails, \`runner\` says why in the Room.
`;
}

/** Who reviews when nobody is named: the two the README's results were measured on, thinking as deep as they did there. */
export const PAIR = ["codex:gpt-6.2-sol", "codex:gpt-6.2-sol"];
export const EFFORT = "xhigh";
const DEPTH: Record<Seat["driver"], string> = { codex: "--reasoning-effort", "claude-code": "--claude-effort" };

/** Each says DONE for itself; `@name` reaches one agent and nothing is pushed on the others; who rests is woken by its name; whoever is about to post first hears what was said to them. */
export const TOGETHER = ["--first-turn alone", "--said-by all", "--message-routing mentions-only", "--mention-gate"];
/** The end waits for what `assemble.py --final` asks of the review: every line that stands is written out, and every finding is right. */
export const CHECK = "python3 kit/tools/assemble.py --final && node .review/check.mjs";
export function localCommand(seats: readonly Seat[], until: { after: string; budget: string }, effort: string | null = null): string {
  return ['sharednet goal run TASK.md --session "$SID"', ...seats.map((seat) => `--agent ${seat.driver}${seat.model ? `:${seat.model}` : ""}`), `--until 'check: ${CHECK}'`, "--until 'said: /^DONE$/'", ...TOGETHER, ...(effort ? Object.entries(DEPTH).filter(([driver]) => seats.some((seat) => seat.driver === driver)).map(([, flag]) => `${flag} ${effort}`) : []), `--until 'after: ${until.after}'`, `--until 'budget: ${until.budget} tokens'`, "--check-every 1d"].join(" \\\n  ");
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
