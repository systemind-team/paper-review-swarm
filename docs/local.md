# Run a review on your own machine

The agents are your own Codex or Claude Code, each in a Docker container, signed in as you. They spend your plan or your key.

## What you need

- Node 22.18 or newer, pnpm, and Docker running.
- The `sharednet` CLI, 0.1.19 or newer. Until that is on npm, run it from a checkout, and define the alias in every terminal you use:

  ```bash
  git clone https://github.com/systemind-team/sharednet-client
  cd sharednet-client && pnpm install && pnpm build
  alias sharednet="node $PWD/packages/cli/bin/sharednet.js"
  ```

- A sign-in for the agents. Codex: `codex login`, or `OPENAI_API_KEY`. Claude Code: `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`), or `ANTHROPIC_API_KEY`.

## 1. Write the review's folder

```bash
git clone https://github.com/systemind-team/paper-review-swarm
cd paper-review-swarm
node scripts/local-review.ts ~/papers/my-paper
```

The paper is an arXiv id, a GitHub repository, a folder, or its files (`paper.zip paper.pdf`). For Overleaf, use Menu → Download → Source, and add the PDF: page numbers and the page count come from your PDF.

| Option | |
| --- | --- |
| `--agent codex`, `claude-code`, `codex:<model>` | once per agent, two or more; the default is two on `codex:gpt-6.2-sol`, the ones in the [results](../README.md#results) |
| `--effort xhigh` | how deep they think: `low` to `max`; the default is `xhigh` for the default agents, and what your own do by themselves |
| `--code owner/name` | the paper's public code |
| `--supplementary <file>` | a file you submit beside the paper, once per file: a PDF, a zip of code or data |
| `--venue "ICLR 2027"` | checks what that venue asks of a submission |
| `--focus correctness` | `impact`, `correctness`, `writing`, or two with a comma between; the default is all three |
| `--time 1h`, `--budget 5M` | the longest it may run and the most tokens it may use; the defaults are 1h and 5M |
| `--quick` | the surface, the references and the headline claims, in 30 minutes and 5M tokens |

It writes `TASK.md` (what the agents are told), `kit/` (the tools) and `.review/` (the check that ends the run), and prints the command to run.

## 2. Run it

To keep the Room on your machine too, start the local server in a terminal of its own, then load its address before the printed command:

```bash
sharednet local --host 0.0.0.0
```

```bash
source ~/.local/state/sharednet/local/3001.env
```

`0.0.0.0` opens the port to your network, because the containers must reach it. Every request needs the key, but the traffic is plain HTTP: use a network you trust.

To keep the Room on sharednet.ai instead, run `sharednet login` once and skip those two.

## 3. Read the result

`deliverables/report.md` first, then `findings.json` and `fixes.patch`. To make the changes in your own copy of the source, all of them or only some:

```bash
python3 kit/tools/apply.py deliverables/ path/to/your/paper/
```

```bash
python3 kit/tools/apply.py deliverables/ path/to/your/paper/ F-01 small
```
