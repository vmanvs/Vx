"""Run each RUN line of three tests, then give FileCheck the output in three forms."""
import os, re, subprocess, sys
from pathlib import Path

env = dict(os.environ, PATH=os.path.abspath("target/release") + ":" + os.environ["PATH"])
NAMES = ["a_false_assert_stops_the_program_when_its_branch_runs",
         "element_atomic_index_outside_the_tensor", "element_atomic_load_with_release"]
bad = lines = 0
for name in NAMES:
    for side, folder, unrelated in (("branch", "tests/backend/fail", "pass"),
                                    ("main", "ci-checks/main", "FAIL")):
        path = Path(folder) / f"{name}.vx"
        text = path.read_text()
        phrase = re.search(r'println!\("(.*?) \{\}"', text).group(1)
        for run in re.findall(r"^// RUN: (.*)$", text, re.M):
            lines += 1
            prog, fc = run.replace("%s", str(path)).split(" | ", 1)
            prog = re.sub(r"^not ", "", prog).replace(" 2>&1", "")
            p = subprocess.run(["timeout", "300", "bash", "-c", prog], capture_output=True,
                               text=True, env=env, errors="replace")
            got = [f"exit {p.returncode}"]
            ok = p.returncode not in (0, 124)
            for label, out, want in (
                ("real output", p.stdout + p.stderr, "pass"),
                ("program went on", p.stdout + phrase + " 1\n" + p.stderr, "FAIL"),
                ("unrelated message", p.stdout + p.stderr + "\nnote: stopped after an error\n", unrelated)):
                r = subprocess.run(["bash", "-c", fc + " --dump-input=never"], input=out,
                                   capture_output=True, text=True, env=env)
                res = "pass" if r.returncode == 0 else "FAIL"
                why = re.search(r"error: (.*)", r.stderr)
                got.append(f"{label}: {res}" + (f" ({why.group(1)})" if why else ""))
                ok &= res == want
            bad += not ok
            print(f"RESULT {'ok' if ok else 'WRONG'} {side} {prog}: " + " | ".join(got))
print(f"RESULT total: {lines} RUN lines, {bad} wrong")
sys.exit(bool(bad) or lines != 8)
