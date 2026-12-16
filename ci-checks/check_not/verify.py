"""For each changed fail test, run each RUN line once, then give FileCheck the output in three orders.

vxc prints the program's standard output first and its standard error after it (src/jit.rs).
A: stdout + stderr, the real output. It must pass.
B: stdout + forbidden line + stderr, the order vxc gives if the program goes on. It must fail.
C: stdout + stderr + forbidden line, the order a terminal gives. It must fail.
The old copy of each test (from main) runs the same three, as the control: B passes there.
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


def runs(path):
    text = path.read_text()
    return re.findall(r"^// RUN: (.*)$", text, re.M)


bad = 0
for name in sys.argv[1:]:
    new = Path("tests/backend/fail") / name
    old = OLD / name
    forbidden = re.search(r'--implicit-check-not="([^"]*)"', new.read_text()).group(1)
    print(f"## {name}\n   forbidden: {forbidden!r}")
    for new_run, old_run in zip(runs(new), runs(old)):
        prog, fc = new_run.replace("%s", str(new)).split(" | ", 1)
        old_fc = old_run.replace("%s", str(old)).split(" | ", 1)[1]
        prog = re.sub(r"^not ", "", prog).replace(" 2>&1", "")
        p = subprocess.run(["timeout", "300", "bash", "-c", prog], capture_output=True,
                           text=True, env=env, errors="replace")
        out, err = p.stdout, p.stderr
        sep = "" if out.endswith("\n") or not out else "\n"
        line = forbidden + " 1\n"
        orders = {
            "A real": out + err,
            "B went on": out + sep + line + err,
            "C control": out + err + ("" if err.endswith("\n") else "\n") + line,
        }
        print(f"   RUN: {prog}\n     exit code {p.returncode}")
        for label, text in orders.items():
            got = filecheck(fc, text)
            was = filecheck(old_fc, text)
            want = "pass" if label == "A real" else "FAIL"
            ok = got.startswith(want) and p.returncode != 0
            bad += not ok
            print(f"     {label:10} new: {got:60.60} | main: {was:.60}  {'ok' if ok else 'WRONG'}")
print(f"\nRESULT: {bad} wrong")
sys.exit(1 if bad else 0)
