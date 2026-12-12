# 4DEVA edit-call runtime pack

Code only, no data. Two parts:

| Folder | What it is | Where it runs |
|---|---|---|
| `skills/edit-recovery/` | ADK skill for a submission: `SKILL.md` and `scripts/apply_edit.py` (standard library only) | inside a competition submission |
| `replay/gemma4_replay.py` | diagnosis of Gemma 4 `edit_file`/`write_file` failures from harness traces | any Kaggle notebook, CPU only |
| `tests/test_apply_edit.py` | eight tests of `apply_edit.py` on synthetic files | anywhere with Python 3 |

## edit-recovery skill (submission)
Copy `skills/edit-recovery/` into your submission and add it to `agent.yaml`:
```yaml
skills:
  - skills/edit-recovery
```
When `edit_file` is rejected with *"mandatory input parameters are not present"*, the skill has the agent write the old and new text to `/tmp` with one `run_command` (quoted here-documents) and apply it with
`run_skill_script(skill_name="edit-recovery", file_path="scripts/apply_edit.py", args=["pkg/module.py", "/tmp/old.txt", "/tmp/new.txt"])`.
The script matches exactly first, then line by line ignoring indentation, and applies only a unique match. It leaves a `.py` file unchanged if the edit would break its syntax.

Safety: the target must resolve, symlinks followed, to a regular file inside the workspace root; files over 5 MB are refused; the file is replaced atomically and keeps its permissions. Settings, all optional: `EDIT_RECOVERY_ROOT` (default `/workspace`, else the current folder), `EDIT_RECOVERY_MAX_BYTES`, `EDIT_RECOVERY_MAX_DIFF`.

Checked with the competition package (`adk_submission` 0.2.13): `validate_directory` with the competition's own `SubmissionLimits` passed on a bundle holding this skill.

## Replay (diagnosis)
Attach to a CPU notebook: the hosts' wheelhouse (`metric/gemma-4-developer-agent-wheelhouse`), the model you ran (for example `google/gemma-4/Other/gemma-4-31b-it-qat-w4a16-ct/2`; only its template and tokenizer are read), this dataset, and any notebook output or dataset holding harness trace files (`trace_<task>.json`).
```python
import sys; sys.path.insert(0, '/kaggle/input/<path to this dataset>/replay')
import gemma4_replay as R
R.install_wheelhouse()          # vLLM 0.19.1 and the harness packages: local wheels only, no index
ctx = R.load_package()          # vLLM's Gemma4ToolParser + the model's chat template and tokenizer
print(R.verify(ctx))            # SHA-256 against the files our 31B runs recorded
report = R.run(ctx, R.discover())
R.write(report, '/kaggle/working')   # replay_counts.csv and summary.json: counts only
```
Paths are found, not fixed: the wheelhouse by its `swegemma-*.whl`, the model by its `chat_template.jinja`. If more than one candidate is attached, the call stops and lists them; pass the one to use (`install_wheelhouse(path)`, `load_package(path)`). The input root is `REPLAY_INPUT_ROOT` (default `/kaggle/input`); trace files over `REPLAY_MAX_TRACE_BYTES` (default 200 MB) or not in the harness's format are skipped.

Each trace is cleaned in memory: only the call order, the `edit_file`/`write_file` arguments and reply text still holding `<|tool_call>` are kept. Nothing from an input is written out; examples are shown masked (`⟨n chars⟩`).

| Measure | Meaning |
|---|---|
| raw replies | replies the server's parser did not read as tool calls, kept as the model wrote them |
| T2 | complete calls written by the chat template and read back by the parser, unchanged |
| T3 | broken calls written back into the next prompt and read as the same broken call |
| T4 | broken calls exactly reproduced by a raw text one closing `<|"|>` short of well formed |
| T5 | broken calls that become complete when that token is put back |

## Licence
Apache License 2.0 (`LICENSE`). Team 4DEVA.
