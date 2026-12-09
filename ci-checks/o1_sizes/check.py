"""Run the RUN lines of the tests for #4876 with the fix, then with one part broken at a time."""
import os, re, subprocess, sys
from pathlib import Path
T = {"never": "tests/backend/pass/a_product_of_known_different_sizes_compiles_when_it_never_runs.vx",
     "stops": "tests/backend/fail/a_product_of_known_different_sizes_stops_the_program.vx",
     "product": "tests/backend/fail/a_matrix_product_with_different_inner_sizes_stops_the_program.vx",
     "into": "tests/backend/fail/matmul_into_a_tensor_that_is_too_small_stops_the_program.vx",
     "pass": "tests/optimizations/pass/check_tensor_sizes_pass.mlr"}
env = dict(os.environ, PATH=os.path.abspath("target/debug") + ":" + os.environ["PATH"])
def build():
    r = subprocess.run(["cargo", "build", "--workspace"], capture_output=True, text=True)
    if r.returncode:
        sys.exit("build failed\n" + r.stderr[-6000:])
def failing(show):
    bad = set()
    for name, path in T.items():
        for line in re.findall(r"^// RUN: (.*)$", Path(path).read_text(), re.M):
            cmd = re.sub(r"^not ", "! ", line.replace("%s", path))
            first, rest = cmd.replace(" 2>&1 | ", " | ").split(" | ", 1)
            stops = first.startswith("! ")
            p = subprocess.run(["timeout", "300", "bash", "-c", first.removeprefix("! ") + " 2>&1"], capture_output=True, text=True, env=env, errors="replace")
            f = subprocess.run(["bash", "-c", rest], input=p.stdout, capture_output=True, text=True, env=env)
            wrong_exit = (p.returncode != 0) != stops
            if f.returncode or wrong_exit:
                bad.add(name)
                print(f"  fails: {name}: {line[:70]}", flush=True)
                print(f"    exit={p.returncode}, expected {'non-zero' if stops else 'zero'}: {'WRONG' if wrong_exit else 'ok'}", flush=True)
                print(f"    FileCheck: {'failed' if f.returncode else 'passed'}", flush=True)
                if f.returncode:
                    print("    " + f.stderr[:(1200 if name in show else 300)].replace("\n", "\n    "), flush=True)
                if name in show:
                    print("    program output: " + p.stdout[-600:].replace("\n", "\n    "), flush=True)
    return bad
build()
print("== with the fix", flush=True)
bad = failing(set(T))
if bad:
    sys.exit(f"the tests fail with the fix: {sorted(bad)}")
D = "src/dialect/VxDialect.cpp"
CASES = [
 ("the hook does nothing",
  "PatternRewriter &rewriter) {\n", "PatternRewriter &rewriter) {\n  return failure();\n", {"never", "stops"}),
 ("the hook erases after a check of two equal sizes too",
  "*first == *second", "false", {"never"}),
 ("the hook erases the check too",
  "    rewriter.eraseOp(unreachedOp);\n", "    rewriter.eraseOp(unreachedOp);\n  rewriter.eraseOp(op);\n", {"stops"}),
]
wrong = []
for what, old, new, expected in CASES:
    good = Path(D).read_text()
    assert good.count(old) == 1, what
    Path(D).write_text(good.replace(old, new))
    print("== broken: " + what, flush=True)
    build(); got = failing(expected)
    Path(D).write_text(good)
    print(f"  expected {sorted(expected)}, got {sorted(got)}", flush=True)
    if got != expected:
        wrong.append(what)
sys.exit(f"unexpected result for: {wrong}" if wrong else 0)
