# How the results were measured

Measured on 2026-12-27 with the text and tools of this repository. "Paper Review Swarm" in the chart is the site's Ultra-performance team, which `scripts/local-review.ts` also starts by default. The line on its bar is the 95% interval, from drawing whole papers again 20,000 times. Every number is in [results.json](results.json).

| Set | What it is | Our papers | The others' numbers |
| --- | --- | --- | --- |
| [OpenAIReview](https://arxiv.org/abs/2606.19749) | errors injected into recent arXiv papers | the 14 of its 24-paper table whose text it releases: 34 rows, 452 errors | as published, on all 24 papers |
| [Dawes Institute](https://github.com/Dawes-Institute/ai-peer-review-benchmark) | errors planted by hand in psychology papers, ten in each | seven of ten; we used the other three while building | the reviews it stores, judged again by the judge of ours |
| [SPOT](https://arxiv.org/abs/2505.11855), the part [Google PAT](https://arxiv.org/abs/2606.28277) reports | real errors in mathematics and computer science papers that led to a correction or a retraction | 24 of 26 papers, 27 of 29 errors | as published, on all 26 papers |

The 48 papers in the table of teams are those 24 and 24 that their authors withdrew from arXiv for an error, from [WithdrarXiv](https://arxiv.org/abs/2412.03775).

## What to keep in mind

- **The judges differ.** Each set's own rules and prompt decide what counts as found. OpenAIReview's judge was Gemini 3 Flash, ours for its set is gpt-6-luna. PAT does not name its grader; ours is SPOT's own prompt on gpt-6.2-sol. On the Dawes set everybody has the same judge, gpt-6.2-sol, and since that is also the model of our performance team, gpt-6-luna judged them all a second time: 39 of 70 for us, 38 for GPT-5.5, 34 for Refine, 30 for Claude Opus 4.8, 15 for Reviewer3. Only our lead over Reviewer3 is beyond chance with both.
- **Newer models may have seen the answers.** The Dawes errors have been public since August 2026.
- **The models differ too.** Ours are newer than those the others were measured with. This compares what you can use, not one way of working with another on the same model.
- **Each paper was reviewed once**, with web search off. Earlier versions were scored on the same papers, and of those we looked at the totals only.
- **Ultra-fast**, sixteen agents for half an hour, was not measured.
- **"Not so"** is what another model said of twelve findings a paper, with the paper before it and without knowing whose they were.
- OpenAIReview's highest number is 83.3%, for the reviews of six models put together.
