"""For each changed fail test, run each RUN line, then give FileCheck the output in three orders.

vxc prints the program's standard output first and its standard error after it (src/jit.rs).
A: stdout + stderr, the real output. It must pass.
B: stdout + forbidden line + stderr, the order vxc gives if the program goes on. It must fail.
C: stdout + stderr + forbidden line, the order a terminal gives. It must fail.
The copy of each test from main runs the same three, as the control: B passes there.
"""
import os, re, subprocess, sys
from pathlib import Path

env = dict(os.environ, PATH=os.path.abspath("target/release") + ":" + os.environ["PATH"])
OLD = Path("ci-checks/check_not/old")


def filecheck(cmd, text):
    r = subprocess.run(["bash", "-c", cmd + " --dump-input=never"], input=text,
                       capture_output=True, text=True, env=env)
    if r.returncode == 0:
        return "pass"
    m = re.search(r"error: (.*)", r.stderr)
    return "FAIL: " + (m.group(1).strip() if m else r.stderr.strip()[:120])


def orders(run, path, line):
    """The exit code, the FileCheck command, and the output of `run` in the three orders."""
    prog, fc = run.replace("%s", str(path)).split(" | ", 1)
    prog = re.sub(r"^not ", "", prog).replace(" 2>&1", "")
    p = subprocess.run(["timeout", "300", "bash", "-c", prog], capture_output=True, text=True,
                       env=env, errors="replace")
    out, err = p.stdout, p.stderr
    sep = "" if out.endswith("\n") or not out else "\n"
    return prog, p.returncode, fc, {
        "A real": out + err,
        "B went on": out + sep + line + err,
        "C control": out + err + ("" if err.endswith("\n") else "\n") + line,
    }


def runs(path):
    return re.findall(r"^// RUN: (.*)$", path.read_text(), re.M)


bad = 0
for name in sys.argv[1:]:
    new = Path("tests/backend/fail") / name
    old = OLD / name
    forbidden = re.search(r'--implicit-check-not="([^"]*)"', new.read_text()).group(1)
    line = forbidden + " 1\n"
    print(f"## {name}\n   forbidden: {forbidden!r}")
    for new_run, old_run in zip(runs(new), runs(old)):
        prog, code, fc, new_out = orders(new_run, new, line)
        _, old_code, old_fc, old_out = orders(old_run, old, line)
        print(f"   RUN: {prog}\n     exit code {code} (main: {old_code})")
        for label in new_out:
            got = filecheck(fc, new_out[label])
            was = filecheck(old_fc, old_out[label])
            want = "pass" if label == "A real" else "FAIL"
            ok = got.startswith(want) and code != 0
            bad += not ok
            print(f"     {label:10} new: {got:60.60} | main: {was:.60}  {'ok' if ok else 'WRONG'}")
print(f"\nRESULT: {bad} wrong")
sys.exit(1 if bad else 0)
