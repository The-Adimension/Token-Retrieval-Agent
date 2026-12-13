# Gemma 4 31B Token Agent

### One missing token broke one in five of my agent's file edits. Here is how I traced it, tested it, and gave the agent a way out.

Shehab Anwer · The Adimension · 4DEVA

[GitHub](https://github.com/The-Adimension) · [Kaggle](https://www.kaggle.com/habanwer) · [Hugging Face](https://huggingface.co/ShehabAnwer) · [LinkedIn](https://www.linkedin.com/company/theadimension/) · [X](https://x.com/theadimension) · [Bluesky](https://bsky.app/profile/theadimension.bsky.social)

*Work in progress, first posted 11 December 2026.*

---

My coding agent finished 11th of 7,142 and won a gold medal in [Google's Gemma 4 Developer Agent Competition](https://www.kaggle.com/competitions/gemma-4-developer-agent). Afterwards I went back to its logs. One error kept coming back:

> `Invoking edit_file() failed as the following mandatory input parameters are not present: old_string`

In the seven notebook runs I analysed (Gemma 4 31B on Kaggle's 4 × L4, 34 tasks, runs 18, 19, 20, 29, 30, 31 and 32), it came back **194 times in 949 edit calls**. The model wrote the edits; one argument never arrived.

| Runs | Kaggle notebook | Versions |
|---|---|---|
| 18 | [gemma4-deva-l3-s34-v3](https://www.kaggle.com/code/habanwer/gemma4-deva-l3-s34-v3) | 1 |
| 19, 29, 31 | [gemma4-deva-l3-s34-bfng](https://www.kaggle.com/code/habanwer/gemma4-deva-l3-s34-bfng) | 1, 2, 3 |
| 20, 30, 32 | [gemma4-deva-l3-s34-v4](https://www.kaggle.com/code/habanwer/gemma4-deva-l3-s34-v4) | 1, 2, 3 |

## The suspect: one token

A Gemma 4 tool call is plain text. Every string inside it opens and closes with the same special token, `<|"|>`. On its way to the file, a call passes from the model, through the vLLM server's parser, to the harness:

![A tool call passes from model to server to harness to tool, and can fail at the server or at the harness](figures/call_path.png)

When the closing `<|"|>` is missing, the string never ends. It swallows the next parameter's name, and `old_string` never arrives:

![Two edit calls side by side: one with every closing token, one where a backtick stands where the closing token should be](figures/broken_call.png)

## The replay

Was it the model or the parser? I replayed every recorded call through the model's own chat template and **vLLM 0.19.1's own Gemma 4 parser**, the version in the competition hosts' wheelhouse, both checked by SHA-256 against what my runs recorded. The harness stores parsed arguments, not the model's raw output, so the replay works from those.

| Question | Answer |
|---|---|
| Does a correct call survive the template and the parser unchanged? | Yes: 755 of 755 |
| Is a rejected call what one missing closing `<|"|>` produces? | Yes: 190 of 194 |
| With that one token put back, are all parameters there again? | Yes: 187 of 190 |

Putting the token back restores the parameters, not always the text: in 89 of those 187, the parser had already split the swallowed text into fake parameter names.

## The model's own text

Sixty replies across all my runs (33 notebooks, one of them with Gemma 4 12B) were never read as tool calls, so the harness kept their text. Five are 31B edit calls missing a parameter once the character after `call` is corrected:

| What the text shows | Replies |
|---|---|
| a quote and a comma where the closing `<|"|>` belongs | 1 |
| strings opened as Python literals, without `<|"|>` | 2 |
| a string opened with `<|"|>` and never closed | 1 |
| no `<|"|>` at all, plain quotes | 1 |

In the first, the text ends `"""` and then `,old_string:`. The tokenizer writes that as one piece, `""",` (id 138272), where a closed string has `<|"|>` (id 52) and then `,`.

Across all distinct breaks in my 31B runs, the piece in that place is most often `` `, `` (id 8347): 101 of 176. These are the tokenizer's split of the recorded text. For Gemma 4 E4B and 12B, where I saved the token ids, that split matched the emitted piece in 69 of 69 breaks.

**Mostly one token choice at one place; the raw replies also show a second form, strings opened as Python literals.**

## Why the agent could not escape

After a rejection, the next call was the very same call in 116 of 191 cases, and what the model sees in its next prompt is that same broken call: the chat template writes it back, and the parser reads that text as the same broken call. That happened for 184 of 194 rejected calls. **All 116 identical resends were rejected again** (across all my 31B runs: 402 of 403).

The worst case: 22 identical calls in a row, until the 8-minute limit ran out.

![Timeline of 37 tool calls: six normal ones, then 31 rejected edits until the time limit](figures/repeat_loop.png)

The harness counted only 6 of those 37 calls, so the call limit never stepped in. Only the clock stopped it.

## The way out

The competition lets a submission carry **skills**. `edit-recovery` is one:
1. It tells the agent what the rejection means, and not to resend.
2. The agent writes the old and new text to `/tmp` with one `run_command`. None of 11,730 `run_command` calls in my runs was rejected for a missing parameter.
3. A small standard-library script applies the edit. It is called with three plain paths, so no code passes through a fragile call argument.

```yaml
# agent.yaml
skills:
  - skills/edit-recovery
```

It passes 8 of 8 tests and the competition package's own submission checks. **Whether it raises the score is not measured.** Jason Krijgsman's writeup reports a similar fallback (a Python heredoc after a refusal) that did not move his Kaggle score beyond the noise.

## Try it on your own runs

The diagnosis runs on a CPU. On Kaggle, attach:
- the hosts' wheelhouse;
- the model you ran (only its template and tokenizer are read);
- this repository's `runtime/` folder;
- any notebook output that holds harness traces (`trace_<task>.json`).

Then:

```python
import sys; sys.path.insert(0, '<path to runtime>/replay')
import gemma4_replay as R
R.install_wheelhouse()           # vLLM 0.19.1 and the harness packages, offline
ctx = R.load_package()           # the parser and the model's own template and tokenizer
print(R.verify(ctx))             # SHA-256 against the files my runs used
report = R.run(ctx, R.discover())
R.write(report, '/kaggle/working')   # counts only; examples are masked
```

It finds every trace file and cleans each one in memory. It writes counts only, and shows examples as structure (`⟨n chars⟩`).

## What's inside

| Path | What |
|---|---|
| [`runtime/skills/edit-recovery/`](runtime/skills/edit-recovery/) | the skill for a submission |
| [`runtime/replay/gemma4_replay.py`](runtime/replay/gemma4_replay.py) | the diagnosis module |
| [`runtime/tests/`](runtime/tests/) | 8 tests of the skill's script |
| [`notebooks/diagnosis-replay.ipynb`](notebooks/diagnosis-replay.ipynb) | the diagnosis notebook, as run on Kaggle |
| [`gemma4-deva-token-replay`](https://www.kaggle.com/code/habanwer/gemma4-deva-token-replay) | the token replay, a public Kaggle notebook on CPU |
| [`results/`](results/) | counts behind the replay and loop tables |
| [`WRITEUP.md`](WRITEUP.md) | the full report, every table |

## Reported before me

- **Pilkwang Kim**, [Gemma 4 Developer Agent, Part 2](https://pilkwangkim.github.io/posts/Gemma-4-Developer-Agent-Part-2-Measuring-an-Agent-While-Its-Evaluator-Moved/), 23 October: an `edit_file` call fails when a backtick closes `new_string`, and `old_string` is absorbed into it (vLLM 0.19.1).
- **joe_qrq**, [discussion 756051](https://www.kaggle.com/competitions/gemma-4-developer-agent/discussion/756051): 51 consecutive `edit_file` calls without `old_string`, 38 of them byte-identical.
- **Kai**, [discussion 764648](https://www.kaggle.com/competitions/gemma-4-developer-agent/discussion/764648): 30–44% of `edit_file` calls failed in local runs; calls with backtick-wrapped values failed 93% of the time against 11% without; in 77 of 97 failed calls the code held no backtick; broken calls do not count against the 28-call budget, and some tasks repeated one broken call 65–71 times; a one-line prompt rule cut wrapped calls from 4.5% to 1.2% without a score gain.
- **Jason Krijgsman**, [writeup, 3 December](https://www.kaggle.com/competitions/gemma-4-developer-agent/writeups/26000-graded-attempts-how-gemma-4-fails-and-a-l): Gemma closes `new_string` with a backtick or a plain quote; 171 of 413 edit calls refused in his replay; the next edit failed again 159 of 165 times; an adapter removed all 301 slips in 774 attempts; neither the adapter nor a prompt fallback moved his Kaggle score beyond the noise.
- **vLLM [issue 71392](https://github.com/vllm-project/vllm/issues/71392)**, 2 December: the same model on vLLM 0.19.1, a backtick closer swallowing the next argument, attributed to the parser.

Kai and the vLLM issue place the fault in the parser. The replay here finds the parser reading well-formed calls correctly, with the closing token absent from the text it receives.

## What I don't know yet

- **The 31B's own token ids at a break.** My 31B runs stored parsed arguments only. In those runs, the character just before the break was a backtick 143 times, a double quote 28 times and something else 19 times.
- **Why** the model writes a quote where the delimiter belongs, and whether tuning changes the score: Krijgsman's adapter removed the slips without a Kaggle gain.
- **How far this goes.** These are 34 tasks from two repositories, in my own notebooks rather than on Kaggle's scorer.
- **Other tools.** The same fusion reaches `read_file`: in 113 of 231 failed reads across 27 runs, the other arguments were fused into the file path, and such a call passes the argument check ([Calls report](https://github.com/The-Adimension/4DEVA-Gemma-4-Developer-Agent/blob/main/full_reports/Calls/WRITEUP.md)). The replay here covers edit and write calls only.

## Not published

Task statements, repository code, test names and model replies are not published. My recorded calls contain code from the competition's public tasks, so the diagnosis notebook reads them from a private dataset. Anyone can attach their own run outputs instead.

## Licences and credit

- **Code** (`runtime/`, `notebooks/`): Apache 2.0, see [`LICENSE`](LICENSE).
- **Text, figures and counts**: CC BY 4.0, see [`LICENSE-CC-BY-4.0.txt`](LICENSE-CC-BY-4.0.txt).
- **Budget-Fit** (runs 19, 29, 31) is W. E. Henao's public agent, [Gemma 4 Agent: Budget-Fit Single Agent](https://www.kaggle.com/code/verracodeguacas/gemma-4-agent-budget-fit-single-agent) (Apache 2.0); v4 is a modified version of it.
- **The main project:** [4DEVA-Gemma-4-Developer-Agent](https://github.com/The-Adimension/4DEVA-Gemma-4-Developer-Agent).

The questions, experiments and decisions are mine. I used Claude Code to write code, process the data and help draft the text. This is an independent competition entry, not a Google or Kaggle publication.

```bibtex
@software{anwer_gemma4_token_agent_2026,
  author    = {Anwer, Shehab},
  title     = {Gemma 4 31B Token Agent: one missing token in Gemma 4's edit calls, diagnosed and recovered},
  year      = {2026},
  publisher = {The Adimension},
  url       = {https://github.com/The-Adimension/Token-Retrieval-Agent}
}
```
