# One missing token: diagnosing and recovering Gemma 4's broken edit calls

Shehab Anwer · The Adimension · 4DEVA

[GitHub](https://github.com/The-Adimension) · [Kaggle](https://www.kaggle.com/habanwer) · [Hugging Face](https://huggingface.co/ShehabAnwer) · [LinkedIn](https://www.linkedin.com/company/theadimension/) · [X](https://x.com/theadimension) · [Bluesky](https://bsky.app/profile/theadimension.bsky.social)

*Work in progress, 11 December 2026. Model tuning is next; this note will be updated when it is done.*

In my competition runs, Gemma 4 31B had 194 of its 949 edit and write calls rejected with *"mandatory input parameters are not present"*. I wanted to know whether the model or the server's parser was at fault, and whether an agent could get out of it.

## The answer: one token
Gemma 4 opens and closes every string in a tool call with one special token, `<|"|>`. I replayed every recorded call through the model's own chat template and vLLM 0.19.1's own Gemma 4 parser, the scorer's version, checked by their SHA-256 hashes.

| Test | Result |
|---|---|
| complete calls, written by the template and read back by the parser | 755 of 755 unchanged |
| rejected calls exactly reproduced by one missing closing `<|"|>` | 190 of 190 |
| the same calls with that token put back | 187 of 190 complete |

So the parser reads good calls correctly. A rejected call is what one missing token produces: the string runs on, swallows the next parameter's name, and `old_string` never arrives.

The model's own text shows it too. Sixty replies were never read as tool calls, so the harness kept them exactly as written. In four of them, a quote character stands where the closing token belongs; in one more, plain quotes replace the token throughout. The tokenizer makes the break one token, `",`, where a closed string has `<|"|>` and then `,`.

## Why resending fails
After a rejection the model usually sends the same call again. The chat template writes the broken call back into the next prompt in a form the parser reads as the same broken call, 184 of 194 times. Every identical resend in my runs was rejected again: 116 of 116.

The worst case ran 22 identical calls in a row, until the 8-minute limit. The harness counted only 6 of that task's 37 calls, so the call limit never stepped in.

## A way out a submission can carry
The competition accepts skills. I wrote `edit-recovery`:
- it explains the rejection to the agent;
- it has the agent write the old and new text to `/tmp` with one `run_command`. In my runs, 0 of 11,730 `run_command` calls were rejected for a missing parameter;
- it applies the edit with a standard-library script called with three plain paths, so no code passes through a call argument.

It passes its 8 tests and the competition package's own submission checks. Whether it raises the score is not measured yet.

## What's next
1. Record the model's raw output under controlled conditions: the same edit request with and without backticks, and after a rejected call. This needs vLLM on bf16 GPUs; on two T4s, vLLM 0.19.1 could not start Gemma 4 E2B.
2. Tuning aimed at one token at one known place. My record already gives 187 recovered calls and 755 complete ones as training pairs.

## Code and data
- Everything in one place: [Gemma-4-31B-Token-Agent on GitHub](https://github.com/The-Adimension/Gemma-4-31B-Token-Agent): the skill, the replay module, the notebooks and the counts.
- The replay notebook runs on CPU. Attach your own run's outputs and it finds the trace files, cleans them in memory, and writes counts only.
- Task statements, repository code and model replies are not published.

The questions, experiments and decisions are mine. I used Claude Code to write code, process the data and help draft this text. This is an independent entry, not a Google or Kaggle publication. Code: Apache 2.0. Text and counts: CC BY 4.0.
