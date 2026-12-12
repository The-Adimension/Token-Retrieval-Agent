"""Apply one replacement to a file from two text files (standard library only).

Usage: apply_edit.py TARGET OLD_FILE NEW_FILE

TARGET is relative to the workspace root (or an absolute path inside it). The root is $EDIT_RECOVERY_ROOT if set, else
/workspace when it exists (the harness's working directory), else the current directory.
OLD_FILE and NEW_FILE are usually written by a quoted here-document, which adds one trailing newline; exactly one
trailing newline is removed from each before matching.
Matching: exact first; if no exact match, line by line with leading and trailing whitespace ignored, re-indenting the new
text to the matched block's indentation. The edit is applied only when exactly one match exists. A .py file is checked
with ast.parse after the edit and left unchanged if it would no longer parse. Prints a RESULT line and the diff.

Safety: the target must resolve (symlinks followed) to a regular file inside the root; files over MAX_BYTES are refused;
the file is replaced atomically and keeps its permissions.
"""
from __future__ import annotations

import ast
import difflib
import os
import stat
import sys
import tempfile

MAX_DIFF = int(os.environ.get("EDIT_RECOVERY_MAX_DIFF", "4000"))
MAX_BYTES = int(os.environ.get("EDIT_RECOVERY_MAX_BYTES", str(5 * 1024 * 1024)))


def workspace_root() -> str:
    root = os.environ.get("EDIT_RECOVERY_ROOT")
    if not root:
        root = "/workspace" if os.path.isdir("/workspace") else os.getcwd()
    return os.path.realpath(root)


def read_limited(path: str) -> str:
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    if os.path.getsize(path) > MAX_BYTES:
        raise ValueError(f"{path} is larger than {MAX_BYTES} bytes")
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def strip_heredoc_newline(text: str) -> str:
    if text.endswith("\r\n"):
        return text[:-2]
    return text[:-1] if text.endswith("\n") else text


def flexible_spans(src_lines: list[str], old_lines: list[str]) -> list[int]:
    want = [l.strip() for l in old_lines]
    n = len(want)
    return [i for i in range(len(src_lines) - n + 1) if [l.strip() for l in src_lines[i:i + n]] == want]


def indent_of(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def resolve_target(target: str, root: str) -> str | None:
    """The real path of TARGET if it is a regular file inside root, else None."""
    path = os.path.realpath(target if os.path.isabs(target) else os.path.join(root, target))
    try:
        inside = os.path.commonpath([root, path]) == root
    except ValueError:  # different drives
        inside = False
    return path if inside else None


def atomic_write(path: str, text: str) -> None:
    mode = stat.S_IMODE(os.stat(path).st_mode)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".edit-recovery-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("RESULT: USAGE apply_edit.py TARGET OLD_FILE NEW_FILE")
        return 2
    target, old_file, new_file = argv
    root = workspace_root()
    path = resolve_target(target, root)
    if path is None:
        print("RESULT: REFUSED (path leaves the workspace)")
        return 2
    if not os.path.isfile(path):
        print(f"RESULT: NOT FOUND (no file {target})")
        return 1
    try:
        src = read_limited(path)
        old = strip_heredoc_newline(read_limited(old_file))
        new = strip_heredoc_newline(read_limited(new_file))
    except (OSError, ValueError, UnicodeDecodeError) as e:
        print(f"RESULT: REFUSED ({type(e).__name__}: {e})")
        return 2
    if not old.strip():
        print("RESULT: REFUSED (old text is empty)")
        return 1
    mode = "exact"
    n = src.count(old)
    if n == 1:
        out = src.replace(old, new, 1)
    elif n > 1:
        print(f"RESULT: AMBIGUOUS ({n} matches)")
        return 1
    else:
        mode = "whitespace-flexible"
        lines = src.split("\n")
        old_lines = old.split("\n")
        spans = flexible_spans(lines, old_lines)
        if not spans:
            print("RESULT: NOT FOUND (old text is not in the file)")
            return 1
        if len(spans) > 1:
            print(f"RESULT: AMBIGUOUS ({len(spans)} matches)")
            return 1
        i = spans[0]
        base = indent_of(lines[i])
        new_lines = new.split("\n")
        new_base = indent_of(next((l for l in new_lines if l.strip()), ""))
        moved = [base + l[len(new_base):] if l.startswith(new_base) else l for l in new_lines]
        out = "\n".join(lines[:i] + moved + lines[i + len(old_lines):])
    if path.endswith(".py"):
        try:
            ast.parse(out)
        except SyntaxError as e:
            print(f"RESULT: REVERTED (syntax error at line {e.lineno}: {e.msg}); the file is unchanged")
            return 1
    atomic_write(path, out)
    shown = os.path.relpath(path, root)
    diff = "".join(difflib.unified_diff(src.splitlines(True), out.splitlines(True), f"a/{shown}", f"b/{shown}"))
    print(f"RESULT: APPLIED ({mode})")
    print(diff[:MAX_DIFF] + ("\n... diff truncated" if len(diff) > MAX_DIFF else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
