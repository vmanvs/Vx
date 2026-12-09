"""For each fail test with a CHECK-NOT after a CHECK, ask whether the CHECK-NOT can see a line
that the program prints with println! if the program goes on past the failure.

vxc prints the program's standard output first and its standard error after it (src/jit.rs).
A: stdout + stderr, the real output, must pass FileCheck.
B: stdout + forbidden line + stderr, the order vxc gives if the program goes on.
C: stdout + stderr + forbidden line, the order a terminal gives (control).
"""
import os, re, subprocess
from pathlib import Path
env = dict(os.environ, PATH=os.path.abspath("target/debug") + ":" + os.environ["PATH"])
def filecheck(path, text):
    r = subprocess.run(["FileCheck", path], input=text, capture_output=True, text=True, env=env)
    if r.returncode == 0:
        return "pass"
    m = re.search(r":(\d+):\d+: error: (CHECK[-A-Z]*)", r.stderr)
    return f"FAIL at line {m.group(1)} ({m.group(2)})" if m else "FAIL"
rows = []
for f in sorted(Path("tests/backend/fail").glob("*.vx")):
    s = f.read_text(errors="replace")
    lines = s.splitlines()
    seen, forbidden = False, None
    for l in lines:
        m = re.match(r"^// (CHECK(?:-NEXT|-NOT)?):\s?(.*)$", l)
        if not m:
            continue
        if m.group(1) in ("CHECK", "CHECK-NEXT"):
            seen = True
        elif seen:
            forbidden = re.sub(r"\{\{.*?\}\}", "", m.group(2)).strip()
            break
    if not forbidden:
        continue
    run = re.findall(r"^// RUN: (.*)$", s, re.M)[0]
    cmd = run.replace("%s", str(f)).split(" | ")[0].replace(" 2>&1", "")
    cmd = re.sub(r"^not ", "", cmd)
    p = subprocess.run(["timeout", "300", "bash", "-c", cmd], capture_output=True, text=True, env=env, errors="replace")
    out, err = p.stdout, p.stderr
    sep = "" if out.endswith("\n") or not out else "\n"
    a = filecheck(str(f), out + err)
    b = filecheck(str(f), out + sep + forbidden + "\n" + err)
    c = filecheck(str(f), out + err + ("" if err.endswith("\n") else "\n") + forbidden + "\n")
    rows.append((f.name, forbidden, a, b, c))
    print(f"{f.name}\n    forbidden: {forbidden!r}\n    A real: {a}   B went on: {b}   C control: {c}", flush=True)
dead = [r for r in rows if r[2] == "pass" and r[3] == "pass" and r[4] != "pass"]
print(f"\n{len(rows)} tests. A passes in {sum(r[2] == 'pass' for r in rows)}.")
print(f"B passes and C fails (the CHECK-NOT and every other check miss the line): {len(dead)}")
for r in dead:
    print("    " + r[0])
caught = [r for r in rows if r[2] == "pass" and r[3] != "pass"]
print(f"B fails (some check sees the line): {len(caught)}")
for r in caught:
    print(f"    {r[0]}: {r[3]}")
