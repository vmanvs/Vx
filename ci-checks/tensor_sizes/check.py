"""Run the RUN lines of the size-check tests with the change, then with one part broken at a time."""
import os, re, subprocess, sys
from pathlib import Path
B = "tests/backend/fail/"
T = {"product": B + "a_matrix_product_with_different_inner_sizes_stops_the_program.vx",
     "into": B + "matmul_into_a_tensor_that_is_too_small_stops_the_program.vx",
     "sum": B + "a_sum_of_two_tensors_with_different_sizes_stops_the_program.vx",
     "sum1d": B + "sum_of_tensors_of_two_lengths.vx",
     "copy": B + "a_copy_into_a_smaller_tensor_stops_the_program.vx",
     "region": B + "a_matrix_product_in_a_placed_region_checks_its_sizes.vx",
     "dprintf": B + "a_size_check_stops_a_program_that_defines_its_own_dprintf.vx",
     "compare": "tests/backend/pass/tensors_of_different_shapes_are_not_equal.vx",
     "fuse": "tests/optimizations/pass/fill_fill_compare_fuse_into_one_loop.vx",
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
                    print("    " + f.stderr[:(1500 if name in show else 400)].replace("\n", "\n    "), flush=True)
                if name in show:
                    print("    program output: " + p.stdout[-800:].replace("\n", "\n    "), flush=True)
    return bad
build()
print("== with the change", flush=True)
bad = failing(set(T))
if bad:
    sys.exit(f"the tests fail with the change: {sorted(bad)}")
L, R = "src/dialect/VxLowering.cpp", "src/driver.rs"
ALL_STOP = {"product", "into", "sum", "sum1d", "copy", "region", "dprintf"}
CASES = [
 ("only matrix products get a check", L,
  "      if (op.hasPureBufferSemantics() &&\n          op->getParentOfType<gpu::GPUModuleOp>() == nullptr)\n",
  "      if (isa<linalg::MatmulOp>(op) && op.hasPureBufferSemantics() &&\n          op->getParentOfType<gpu::GPUModuleOp>() == nullptr)\n",
  {"sum", "sum1d", "copy"}, {"sum1d"}),
 ("the matrix product message for each op", L,
  "isa<linalg::MatmulOp>(op) &&\n                                  op.isDpsInput(first.operand)",
  "op.isDpsInput(first.operand)", {"sum", "sum1d"}, {"sum1d"}),
 ("no size-check pass in the pipeline", R,
  '        passes.push("vx-check-tensor-sizes".to_string());\n', "", ALL_STOP, {"sum1d"}),
 ("the message is printed, but the program goes on", L,
  "      stop(b, loc);\n      b.setInsertionPointToEnd(before);\n",
  "      cf::BranchOp::create(b, loc, after);\n      b.setInsertionPointToEnd(before);\n",
  None, {"sum1d", "sum"}),
]
wrong = []
for what, path, old, new, expected, show in CASES:
    good = Path(path).read_text()
    assert good.count(old) == 1, what
    Path(path).write_text(good.replace(old, new))
    print("== broken: " + what, flush=True)
    build(); got = failing(show)
    Path(path).write_text(good)
    print(f"  expected {sorted(expected) if expected else 'not fixed'}, got {sorted(got)}", flush=True)
    if expected is not None and got != expected:
        wrong.append(what)
sys.exit(f"unexpected result for: {wrong}" if wrong else 0)
