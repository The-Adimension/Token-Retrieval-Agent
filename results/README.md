# 4DEVA edit-call results

Counts only, from team 4DEVA's own runs of Gemma 4 31B (`gemma-4-31b-it-qat-w4a16-ct`) in the competition harness on 34 public tasks: v3 (run 18), Budget-Fit (runs 19, 29, 31) and v4 (runs 20, 30, 32). No code, no task text. The diagnosis code is in the companion dataset `habanwer/4deva-edit-call-runtime`.

| File | Rows | Contents |
|---|---|---|
| `edit_calls_by_agent.csv` | agent (3) | edit and write calls, those rejected for a missing or unknown parameter, the character just before a swallowed parameter name, and what the next edit call was after a rejected one |
| `replay_tests.csv` | test (8) | every recorded call replayed through the model's own chat template and vLLM 0.19.1's own Gemma 4 parser (T2-T5), and the replies the parser did not read |
| `loop_nine_runs.csv` | measure (9) | identical resends of rejected calls and the within-task comparison, over nine single-agent 31B runs |
| `recovery_skill_checks.csv` | check (5) | tests of the edit-recovery skill and the competition package's own submission checks |
| `inputs_and_tokens.csv` | item (10) | SHA-256 of the chat template, tokenizer and parser used, the token ids at the break, and package versions |

A call is counted as rejected when its parsed arguments lack a required parameter or hold an unknown one, which the harness answers with "mandatory input parameters are not present". Each value carries its unit in its cell.

Licence: CC BY 4.0 (`LICENSE-CC-BY-4.0.txt`). Team 4DEVA.
