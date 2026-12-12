---
name: edit-recovery
description: Recover from a rejected edit_file call ("mandatory input parameters are not present"). Explains the cause (a string left without its closing <|"|>) and applies the same edit from two files written with run_command, so the code never has to pass through a broken call again.
---
# edit-recovery

## When to use it
`edit_file` (or `write_file`) answered:
`Invoking edit_file() failed as the following mandatory input parameters are not present: old_string`

## What went wrong
Every string in a tool call must end with the `<|"|>` token. In the rejected call, `new_string` did not end with it: a backtick or a quote was written instead, so the next parameter's name was read as part of `new_string` and `old_string` was lost.

**Do not send the same call again.** Sending it again is rejected again, every time.

## How to recover
1. Write the exact text to replace, and the replacement, to two files in `/tmp` with one `run_command`. Use quoted here-documents so nothing inside is changed:
```
cat > /tmp/old.txt <<'EOF_OLD'
<the exact lines to replace, copied from read_file>
EOF_OLD
cat > /tmp/new.txt <<'EOF_NEW'
<the new lines>
EOF_NEW
```
2. Apply the edit:
`run_skill_script(skill_name="edit-recovery", file_path="scripts/apply_edit.py", args=["pkg/module.py", "/tmp/old.txt", "/tmp/new.txt"])`

Keep `args` to these three plain paths: never put code inside `args`.

## Reading the result
- `RESULT: APPLIED (exact)` or `RESULT: APPLIED (whitespace-flexible)`, then the diff: the edit is in the file.
- `RESULT: NOT FOUND`: the old text is not in the file. Read the file again and copy the lines exactly.
- `RESULT: AMBIGUOUS (n matches)`: include more surrounding lines in `/tmp/old.txt`.
- `RESULT: REVERTED (syntax error ...)`: the new text broke the file's syntax, so the file was left unchanged. Fix `/tmp/new.txt` and run step 2 again.

Files in `/tmp` are not part of the patch. Call `submit_patch` as usual when done.
