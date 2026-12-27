<p align="center">
  <a href="https://www.sharednet.ai/paper-review">
    <picture>
      <source media="(prefers-color-scheme: dark) and (prefers-reduced-motion: reduce)" srcset="docs/swarm/swarm-dark-still.svg">
      <source media="(prefers-color-scheme: dark)" srcset="docs/swarm/swarm-dark.svg">
      <source media="(prefers-reduced-motion: reduce)" srcset="docs/swarm/swarm-light-still.svg">
      <img src="docs/swarm/swarm-light.svg" alt="A real review played back: 16 agents fly over the 36 pages of a paper; a doubted line turns gold, a proved one turns red with its evidence beside it, and green when its change is ready. It ends at 14 suspects, 9 proved, 5 dismissed." width="1000">
    </picture>
  </a>
</p>

<h1 align="center">Paper Review Swarm</h1>

<p align="center"><b>A swarm of agents reads your paper before a reviewer does, and proves each thing it raises.</b></p>

<p align="center">
  Give it an arXiv id, a GitHub repository or your files. You get what to fix before you submit, the worst first, each with its place, its evidence and the change itself.
</p>

<p align="center">
  <a href="https://www.sharednet.ai/paper-review"><b>Try it</b></a> ·
  <a href="#results">Results</a> ·
  <a href="#one-finding">One finding</a> ·
  <a href="#how-a-review-works">How it works</a> ·
  <a href="docs/local.md">Run it on your machine</a> ·
  <a href="src/goal.ts">What the agents are told</a>
</p>

---

The picture is a real review by an earlier, larger team, played back: 16 agents read a 36-page paper of ours, with errors planted in it, in 11 minutes 35 seconds. A line turns gold when an agent doubts it, red when another agent has proved it wrong, and green when its change is ready.

## Results

How many of the known errors each review found, on three public sets of papers. Nothing in this repository was tuned on these papers.

<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/results/results-dark.svg">
    <img src="docs/results/results-light.svg" alt="Share of known errors found. OpenAIReview’s injected errors: Paper Review Swarm 81%, OpenAIReview on GPT-5.5 72%, GPT-5.5 by itself 60%, Reviewer3 27%. Dawes Institute’s planted errors: GPT-5.5 at high effort 69%, Paper Review Swarm 67%, Refine 50%, Claude Opus 4.8 50%, Reviewer3 23%. Real errors in proofs and equations, from SPOT: Google PAT 90%, Paper Review Swarm 74%, Gemini 3.1 Pro by itself 55%." width="900">
  </picture>
</p>

- **OpenAIReview's set: ahead of the best system in its paper.** 81% of 452 errors, where OpenAIReview on GPT-5.5 found 72%, GPT-5.5 by itself 60% and Reviewer3 27%. Only six models' reviews put together reach more, 83%.
- **Dawes Institute's set: level with GPT-5.5 at high effort**, 47 and 48 of 70. Refine and Claude Opus 4.8 found 35 each, Reviewer3 16.
- **SPOT's proofs and equations: behind Google PAT**, 74% to its 90%. Gemini 3.1 Pro by itself found 55%.

The others' numbers in the first and the third set are as published, by their own judges and on all 24 and 26 papers; ours are on 14 and 24 of them. In the second, one judge read everybody's. The line on our bar is its 95% interval.

The two full teams on [sharednet.ai/paper-review](https://www.sharednet.ai/paper-review), beside the six agents there before:

| | Ultra-performance | Ultra-saving | Six agents, before |
| --- | --- | --- | --- |
| Who reviews | two on gpt-6.2-sol, `xhigh` | two on gpt-6.1-sol | six, most on a lighter model |
| OpenAIReview's injected errors | 81% | 80%, on 14 of the 34 texts | 43%, on 14 of the 34 texts |
| Real errors in 48 papers | 41 of 51 | 33 of 51 | 28 of 51 |
| Dawes Institute's planted errors | 47 of 70 | 37 of 70 | 19 of 70 |
| Findings that are not so, 12 checked a paper | 1.6% | 0.3% | 0.0% |
| A review at list price | $2.50 | $1.60 | $0.95 |
| Time | 17 minutes | 11 minutes | 5 minutes |

[How this was measured](docs/results/README.md), and what it does not show.

## One finding

From the review in the picture, as the report has it:

> **The cumulative-condition table misreports ARK R3 as 18.97**<br>
> <sub>page 6 · found by codex-3 · proved by codex-7</sub>
>
> The five ARK R3 task scores sum to 89.90, giving a mean of 17.98. This agrees with the main results table and Figure 3, but the cumulative-condition table prints 18.97.

```diff
- R3: + Contracts and verification & 18.97 & 9.88 & 15.96 \\
+ R3: + Contracts and verification & 17.98 & 9.88 & 15.96 \\
```

## What you get

- **Fix before you submit**: the worst first, each with its place, its evidence and, where words or a number settle it, the change itself.
- **What a reviewer may object to**: at most five, kept apart, because they are judgments. Name a venue, and they follow its own author guide and reviewer guide.
- **The changes**, to make one by one, some, or all at once: on the web by ticking them, on your machine with [`tools/apply.py`](tools/apply.py). The small corrections (spelling, grammar, bibliography fields) are also in `fixes.patch`.
- **What was read**: every section, figure and table, with who read it.

You can ask for impact, correctness or writing alone, add your supplementary files, and set the longest it may run and the most it may use. It gives no score and does not predict whether a paper is accepted.

## What it checks

| Layer | What the agents look at |
| --- | --- |
| Impact | what is new and for whom, whether the title, the abstract and the first figure show it |
| The surface | writing, signs of AI writing, layout, figures and tables, references, what the venue asks of a submission |
| Underneath | numbers that do not agree, claims without an experiment, code that does something else, steps of a proof, what a cited work really says, earlier work |

Two rules shape what it says:

- **Another agent checks what one finds.** What the paper already answers is dropped. What only one of them vouches for is marked, and so is what they disagree on. A typo goes into the patch without a comment.
- **It does not make your paper defensive.** It asks for no caveat, hedge or extra experiment only because somebody might object. Where a claim is too strong, you get the strongest wording your evidence supports.

On AI writing, it points at passages that read like a model's and gives a plainer version. It never says who wrote them and gives no percentage: detectors are often wrong, most of all about people writing in a second language.

## How a review works

<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/review-dark.svg">
    <img src="docs/diagrams/review-light.svg" alt="How a review works, in three steps: each agent reads the whole paper alone and writes its own review; they check each other's; you choose which changes to make." width="900">
  </picture>
</p>

- [`tools/prepare.py`](tools/prepare.py) gets the source, compiles it, renders the pages, cuts the paper into areas and runs mechanical checks: statistics recomputed from what is printed ([`stats.py`](tools/stats.py)), pictures printed twice ([`pictures.py`](tools/pictures.py)), each cited work beside its own abstract ([`cited.py`](tools/cited.py)), small slips and things said to have been seen but shown nowhere ([`slips.py`](tools/slips.py)).
- Each agent reads the whole paper alone and writes the review it would give as its only reader. Nobody is given a part or a role. Then they see each other's: they check, object, ask and change their minds on one board ([`tools/board.py`](tools/board.py)), in one [SharedNet](https://www.sharednet.ai) Room, and the report as it stands shows them what nobody has looked at and what one of them alone vouches for ([`tools/stands.py`](tools/stands.py)).
- [`tools/assemble.py`](tools/assemble.py) builds the report, refuses a finding whose quote is not in the paper word for word, and says who found each thing and who checked it.

## Ways to run it

| | The agents | What leaves your machine |
| --- | --- | --- |
| [sharednet.ai/paper-review](https://www.sharednet.ai/paper-review) | SharedNet's, or your own Codex or Claude Code connected there | the paper goes to SharedNet and to the models the agents run on |
| [Your machine](docs/local.md) | your own Codex or Claude Code, in Docker | the paper goes to your model provider; the Room can stay on your machine |

In both, the titles in your bibliography are looked up at arXiv, DBLP and Crossref, and agents may search the web for earlier work.

## Draws on

[PaperDoctor](https://openreview.net/forum?id=Xxot90rctA) (three layers of review, claims checked by the kind of evidence they need), [Deep Bug Swarm](https://github.com/systemind-team/deep-bug-swarm) (a suspect is not a finding), [humanizer](https://github.com/blader/humanizer) and [Best-Paper-Review-Skill](https://github.com/gulucaptain/Best-Paper-Review-Skill) (what to leave alone, arguing the authors' side first), and the AAAI-26 review pilot ([2604.13940](https://arxiv.org/abs/2604.13940)), whose authors complained of small points and length.

## Tests

```bash
npm test
```

Needs Node 22.18 or newer and Python 3.9 or newer. Nothing to install.

## Licence

Free to read, run and change for any noncommercial purpose, research included, under the [PolyForm Noncommercial License 1.0.0](LICENSE.md). Commercial use needs a licence: see [COMMERCIAL.md](COMMERCIAL.md).
