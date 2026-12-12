"""Tests for edit-recovery/scripts/apply_edit.py on synthetic files (run: python -I tools/edit-recovery-skill/test_apply_edit.py)."""
import os, subprocess, sys, tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "skills" / "edit-recovery" / "scripts" / "apply_edit.py"
SRC = 'def greet(name):\n    """Say hello."""\n    msg = f"hello `{name}`"\n    return msg\n\n\ndef bye():\n    return "bye"\n'


def run(case, old, new, src=SRC, target="pkg/mod.py"):
    with tempfile.TemporaryDirectory() as ws:
        p = Path(ws, target); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(src, encoding="utf-8", newline="\n")
        Path(ws, "old.txt").write_text(old + "\n", encoding="utf-8", newline="\n")     # a here-document adds one newline
        Path(ws, "new.txt").write_text(new + "\n", encoding="utf-8", newline="\n")
        r = subprocess.run([sys.executable, "-I", str(SCRIPT), target, str(Path(ws, "old.txt")), str(Path(ws, "new.txt"))],
                           capture_output=True, text=True, cwd=ws)
        result = r.stdout.splitlines()[0]
        return case, result, p.read_bytes().decode("utf-8")


cases = [
    run("exact, backticks in code", '    msg = f"hello `{name}`"', '    msg = f"hi `{name}`!"'),
    run("whitespace-flexible, re-indented", 'msg = f"hello `{name}`"\nreturn msg', 'msg = f"hi `{name}`"\nreturn msg.upper()'),
    run("ambiguous", "return", "return None"),
    run("not found", "    msg = 1", "    msg = 2"),
    run("syntax error reverted", "    return msg", "    return msg +"),
    run("path outside workspace refused", "x", "y", target="../escape.py"),
    run("old text over the size limit refused", "x" * (5 * 1024 * 1024 + 1), "y"),
]
expect = {"exact, backticks in code": ("APPLIED (exact)", 'msg = f"hi `{name}`!"'),
          "whitespace-flexible, re-indented": ("APPLIED (whitespace-flexible)", "    return msg.upper()"),
          "ambiguous": ("AMBIGUOUS", None), "not found": ("NOT FOUND", None),
          "syntax error reverted": ("REVERTED", None), "path outside workspace refused": ("REFUSED", None),
          "old text over the size limit refused": ("REFUSED", None)}
def symlink_case():
    with tempfile.TemporaryDirectory() as ws, tempfile.TemporaryDirectory() as outside:
        Path(outside, "secret.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
        try:
            os.symlink(Path(outside, "secret.py"), Path(ws, "link.py"))
        except OSError:
            return None
        Path(ws, "old.txt").write_text("x = 1\n", encoding="utf-8", newline="\n"); Path(ws, "new.txt").write_text("x = 2\n", encoding="utf-8", newline="\n")
        r = subprocess.run([sys.executable, "-I", str(SCRIPT), "link.py", str(Path(ws, "old.txt")), str(Path(ws, "new.txt"))], capture_output=True, text=True, cwd=ws)
        return r.stdout.splitlines()[0], Path(outside, "secret.py").read_text(encoding="utf-8")
sl = symlink_case()
ok = 0
if sl is None:
    print("SKIP  symlink to a file outside the workspace (this system cannot create links)")
else:
    good = "REFUSED" in sl[0] and sl[1] == "x = 1\n"; ok += good; cases_extra = 1
    print(f"{'PASS' if good else 'FAIL'}  {'symlink to a file outside refused':36s} {sl[0]}")
for case, result, after in cases:
    want, text = expect[case]
    good = want in result and (text in after if text else after == SRC)
    ok += good
    print(f"{'PASS' if good else 'FAIL'}  {case:36s} {result}")
total = len(cases) + (sl is not None)
print(f"{ok} of {total} passed")
sys.exit(0 if ok == total else 1)
