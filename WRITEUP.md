# One missing token: why Gemma 4 31B's edit calls fail, and why resending them never works

*Work in progress, first written 11 December 2026, updated 12 December 2026. Team 4DEVA. Counted from our own agent traces of Gemma 4 31B (`gemma-4-31b-it-qat-w4a16-ct`) in the competition harness on 34 public tasks. Most numbers come from seven runs; the source of every number is listed under [Update, 12 December 2026](#update-12-december-2026).*

## In short
- 194 of our 949 `edit_file` and `write_file` calls were rejected with *"mandatory input parameters are not present"*.
- 190 of the 194 are exactly what one missing closing `<|"|>` token produces. We replayed every recorded call through the model's own chat template and vLLM 0.19.1's own Gemma 4 parser: the parser reads complete calls correctly (755 of 755), and putting the one token back gives 187 of the 190 broken calls all their parameters again.
- In the recorded text, a quote character stands where the closing token belongs. The tokenizer writes it with the comma as one piece, most often `` `, `` (id 8347), in place of `<|"|>` (token 52) followed by `,`.
- Once a call breaks, the chat template writes it back into the next prompt in a form the parser reads as the same broken call (184 of 194). When the next call was the same call, it was rejected again (116 of 116).
- A recovery skill that a submission can carry passes the package's own submission checks.

## The runs
| Agent | Runs | Task runs | Edit or write calls | Rejected for a missing parameter |
|---|---|---|---|---|
| v3 | run 18 | 34 | 97 | 38 |
| Budget-Fit | runs 19, 29, 31 | 102 | 458 | 83 |
| v4 | runs 20, 30, 32 | 102 | 394 | 73 |
| all | 7 runs | 238 | 949 | 194 |

Budget-Fit is W. E. Henao's public agent, [Gemma 4 Agent: Budget-Fit Single Agent](https://www.kaggle.com/code/verracodeguacas/gemma-4-agent-budget-fit-single-agent) (Apache 2.0); v4 is a modified version of it.

## What a rejected call looks like
Gemma 4 writes a call as `<|tool_call>call:edit_file{filepath:<|"|>…<|"|>,new_string:<|"|>…<|"|>,old_string:<|"|>…<|"|>}<tool_call|>`. `<|"|>` is one special token that opens and closes every string.

In 190 of the 194 rejected calls, the harness received a `new_string` that ends with the next parameter's name (``…`,old_string:``) and no `old_string`. In 95 of the 194, a line of the code also arrives as an extra parameter name.

| Character just before the swallowed parameter name | Calls |
|---|---|
| backtick | 143 |
| double quote | 28 |
| other | 19 |

## Replay through the exact template and parser
Inputs, checked by SHA-256:

| Input | Source | SHA-256 (first 12) |
|---|---|---|
| chat template | the competition model's `chat_template.jinja` | 94899c0f917d |
| tokenizer | the competition model's `tokenizer.json` | cc8d3a0ce364 |
| parser | vLLM v0.19.1 `tool_parsers/gemma4_tool_parser.py`, installed from the hosts' wheelhouse | 682b2152b76c |

| Test | Result |
|---|---|
| complete calls: written by the template, read back by the parser, unchanged | 755 of 755 |
| rejected calls: a raw text one closing `<|"|>` short of well-formed gives exactly the recorded arguments | 190 of 194 |
| the same calls with the token put back: the parser returns all parameters | 187 of 190 |
| rejected calls: written back into the next prompt by the template, read as the same broken call | 184 of 194 |

The parser takes a string up to the next `<|"|>`. When the closing one is missing, the next one it finds opens `old_string`, so `old_string` disappears and the text after it is read as new parameter names. The parser does not detect the missing token; the harness then reports a missing parameter.

## The model's own text
Across all 33 of our notebook runs (13 of them hold such replies; one is a 12B run), sixty replies were never read as tool calls (in 47 of them the character after `call` is a space or a comma instead of a colon), so the harness kept them as the model wrote them.

| Raw replies | Count |
|---|---|
| all | 60 |
| `edit_file` calls once only the character after `call` is corrected | 37 |
| of those, a parameter missing, strings opened with `<|"|>` | 4 |
| of those, a parameter missing, plain quotes and no `<|"|>` | 1 |

Of the five 31B replies missing a parameter (runs 26, 28, 33), one has a quote and a comma where the closing `<|"|>` belongs, two open their strings as Python literals without `<|"|>`, one opens a string with `<|"|>` and never closes it, and one uses plain quotes only. In the first (run 28, task `rich_3278`), the text ends `"""` and then `,old_string:`. The tokenizer writes that as one piece, `""",` (id 138272); a closed string ends `<|"|>` `,` `old` `_` `string` `:`.

## The loop
| Measure | Value |
|---|---|
| next tool call is the same rejected call (7 runs) | 116 |
| of those, rejected again | 116 |
| next tool call is an edit call, and it is complete (7 runs) | 33 of 161 |
| longest run of the same rejected call | 22 calls |

The worst case, Budget-Fit run 31 on `fastapi_5624`:

| Measure | Value |
|---|---|
| tool calls | 37 calls |
| rejected edit calls | 31 calls |
| the same rejected call in a row | 22 calls |
| time spent generating rejected calls | 389 s of 461 s |
| tool calls counted by the harness | 6 calls |
| result | stopped at the 8-minute cap, unsolved |
| the same task with v4 | solved in 3 of 3 runs |

The harness counted 6 calls: 37 minus the 31 rejected ones, so the call limit did not stop the loop; the clock did.

Within the same task, runs with a rejected edit solved less often on 9 tasks and more often on 1 (nine single-agent runs, sign test p = 0.021; the test was chosen after the runs).

## A recovery a submission can carry
The package accepts skills: a `SKILL.md` and standard-library scripts run through `run_skill_script`. Our skill `edit-recovery`:
- tells the agent what the rejection means and not to resend the same call;
- has it write the old and new text to `/tmp` with one `run_command` and quoted here-documents (no `run_command` call was rejected for a missing parameter in our 27 coded runs: 0 of 11,730);
- applies the edit with `scripts/apply_edit.py`, called with three plain paths only: exact match first, then line by line ignoring indentation; only a unique match is applied; a `.py` file that no longer parses is restored.

| Check | Result |
|---|---|
| script tests (exact, flexible, ambiguous, not found, syntax error, path outside the workspace, symlink out of the workspace, size limit) | 8 of 8 passed |
| the recovery calls through the template and parser | unchanged |
| `adk_submission.validate_directory` with the competition's own limits | passed |
| `adk_submission.discover_declared_models` | `gemma-4-31b-it-qat-w4a16-ct` |

Whether the skill raises the score is not measured yet.

## Next
1. **The 31B's raw output under controlled conditions.** The E4B and 12B part is done (see the update below); the 31B part needs GPUs that hold its weights.
2. **Tuning.** The target is one token choice: token 52 where the model wrote a quote-and-comma piece. Of the 187 calls with their parameters back, 89 had their text already split into fake parameter names, so at most 98 are clean training pairs. Jason Krijgsman's adapter removed this slip without a Kaggle gain.

## Code and data
All in this folder:
- `runtime/skills/edit-recovery/`: the skill for a submission (Apache 2.0).
- `runtime/replay/gemma4_replay.py`: the diagnosis. It runs on CPU, reads any attached notebook output or dataset that holds harness traces, cleans it in memory, and writes counts only.
- `notebooks/diagnosis-replay.ipynb`: the diagnosis notebook, run on Kaggle.
- `results/`: every number in this report, as counts (CC BY 4.0).

Our recorded calls contain repository code from the competition's tasks, so they are not published.

## Update, 12 December 2026

I wrote this report from my first analysis of the traces and published it quickly. I then checked every number against its source and ran further evaluations, which produced a Colab notebook and its outputs. The sources did not change: the same traces, and the same chat template, tokenizer and parser (SHA-256 above).

### Where each number comes from

| Number | Runs counted |
|---|---|
| 949 edit or write calls | the seven runs |
| 194 rejected calls | the seven runs |
| 190 of 194 | the seven runs |
| 187 of 190 | the seven runs |
| 184 of 194 | the seven runs |
| 755 of 755 | the seven runs |
| 143 backtick | the seven runs |
| 28 double quote | the seven runs |
| 19 other | the seven runs |
| 95 code-line parameter names | the seven runs |
| 116 of 116 | the seven runs |
| 33 of 161 | the seven runs |
| 22 in a row | run 31 |
| 60 raw replies | all 33 notebook runs |
| 47 with a space or comma after `call` | all 33 notebook runs |
| 37 `edit_file` calls | all 33 notebook runs |
| 4 missing a parameter, strings opened with `<|"|>` | all 33 notebook runs |
| 1 missing a parameter, plain quotes | all 33 notebook runs |
| 0 of 11,730 `run_command` calls | the 27 notebook runs with an agent |
| 9 tasks against 1 | nine single-agent runs |

The seven runs are 18, 19, 20, 29, 30, 31 and 32. The nine single-agent runs are the seven plus runs 23 and 27.

### What changed in this report

| Item | First version | Now |
|---|---|---|
| calls one missing token reproduces | 190 of 190 | 190 of 194 |
| what putting the token back restores | a complete call | all parameters |
| calls whose text was already split into fake parameter names | not reported | 89 of 187 |
| calls with a code line as a parameter name | 93 | 95 |
| most common break piece | `",` (id 827) | `` `, `` (id 8347) |
| break piece in the run-28 reply | `",` (id 827) | `""",` (id 138272) |
| runs behind the 60 raw replies | the seven runs | all 33 notebook runs |
| what "116 of 116" counts | every identical resend | the next call being the same call |
| clean training pairs | 187 | at most 98 |

### The evaluations that followed

Gemma 4 E4B and 12B on one L4 (Colab), prompted with states built from the seven runs' traces, with raw token ids saved:

| Model | Broken edit calls | Opening `<|"|>` missing | Closing `<|"|>` replaced by a quote-and-comma piece | Other |
|---|---|---|---|---|
| E4B | 221 | 205 | 16 | 0 |
| 12B | 56 | 0 | 53 | 3 |

Every distinct 31B string that has another parameter after it, by its last character:

| Last character | Closed with `<|"|>` | Broke |
|---|---|---|
| backtick | 0 | 126 |
| double quote | 38 | 45 |
| letter or digit | 1,488 | 1 |
| closing bracket | 396 | 0 |

The token replay is a public Kaggle notebook that runs on CPU from the run notebooks' outputs: [gemma4-deva-token-replay](https://www.kaggle.com/code/habanwer/gemma4-deva-token-replay). With Kaggle API credentials added as notebook secrets, it reads all 33 runs at the versions listed in it; without them, it reads the 27 runs Kaggle attaches, at their latest version. The Colab notebook is not published.
