# Paper Review Swarm

A swarm of agents reads your paper before a reviewer does, and proves each thing it raises.

[Run it on the web](https://www.sharednet.ai/paper-review) · [Run it on your machine](docs/local.md) · [What the agents are told](src/goal.ts)

Give it an arXiv id, a GitHub repository, or your files (LaTeX, an Overleaf download, a PDF), with your supplementary files if you have any. You can ask for impact, correctness or writing alone, and set the longest it may run and the most it may use. You get:

- **Fix before you submit**: the worst first, each with its place, its evidence and, where words or a number settle it, the change itself.
- **What a reviewer may object to**: at most five, kept apart, because they are judgments. Name a venue, and they follow its own author guide and reviewer guide.
- **The changes**, to make one by one, some, or all at once: on the web by ticking them, on your machine with [`tools/apply.py`](tools/apply.py). The small corrections (spelling, grammar, bibliography fields) are also in `fixes.patch`.
- **What was read**: every section, figure and table, with who read it.

It gives no score and does not predict whether a paper is accepted.

## What it checks

| | |
| --- | --- |
| Impact | what is new and for whom, whether the title, the abstract and the first figure show it |
| The surface | writing, signs of AI writing, layout, figures and tables, references, what the venue asks of a submission |
| Underneath | numbers that do not agree, claims without an experiment, code that does something else, steps of a proof, what a cited work really says, earlier work |

Two rules shape what it says:

- **It raises little.** A typo goes into the patch without a comment. A suggestion is kept only where a good co-author would stop, ten in a report at most. Finding little is a good result.
- **It does not make your paper defensive.** It asks for no caveat, hedge or extra experiment only because somebody might object. Where a claim is too strong, you get the strongest wording your evidence supports.

On AI writing, it points at passages that read like a model's and gives a plainer version. It never says who wrote them and gives no percentage: detectors are often wrong, most of all about people writing in a second language.

## How it works

1. [`tools/prepare.py`](tools/prepare.py) gets the source, compiles it, renders the pages, runs mechanical checks and cuts the paper into areas.
2. The agents divide the areas among themselves in one [SharedNet](https://www.sharednet.ai) Room. Whoever doubts something raises it as a suspect.
3. Another agent looks for the evidence, and for the authors' own answer elsewhere in the paper. A suspect is proved or dismissed; nobody proves their own.
4. [`tools/assemble.py`](tools/assemble.py) builds the report, and refuses a finding whose quote is not in the paper word for word.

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
