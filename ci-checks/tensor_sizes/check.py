"""Run the RUN lines of the new tests with the fix, then with each part of it broken."""
import os, re, subprocess, sys
from pathlib import Path
B = "tests/backend/fail/"
T = {"product": B + "a_matrix_product_with_different_inner_sizes_stops_the_program.vx",
     "into": B + "matmul_into_a_tensor_that_is_too_small_stops_the_program.vx",
     "sum": B + "a_sum_of_two_tensors_with_different_sizes_stops_the_program.vx",
     "copy": B + "a_copy_into_a_smaller_tensor_stops_the_program.vx",
     "region": B + "a_matrix_product_in_a_placed_region_checks_its_sizes.vx",
     "dprintf": B + "a_size_check_stops_a_program_that_defines_its_own_dprintf.vx",
     "compare": "tests/backend/pass/tensors_of_different_shapes_are_not_equal.vx",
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
            cmd = re.sub(r"\bnot vxc\b", "! vxc", line.replace("%s", path))
            first, rest = cmd.split(" 2>&1 | ", 1)
            stops = first.startswith("! ")
            p = subprocess.run(["timeout", "300", "bash", "-c", first.removeprefix("! ") + " 2>&1"], capture_output=True, text=True, env=env)
            f = subprocess.run(["bash", "-c", rest], input=p.stdout, capture_output=True, text=True, env=env)
            if f.returncode or (p.returncode != 0) != stops:
                bad.add(name)
                print(f"  fails: {name}: {line[:70]} exit={p.returncode}", flush=True)
                print((p.stdout[-2500:] + "\n" + f.stderr[:1500]) if show else "    " + f.stderr[:260].replace("\n", "\n    "), flush=True)
    return bad
def programs(title):
    print("== programs of the issue, " + title, flush=True)
    for f in sorted(Path("ci-checks/tensor_sizes/issue2").glob("*.vx")):
        for flag in ("-O0", "-O2"):
            p = subprocess.run(["timeout", "300", "vxc", flag, str(f)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, errors="replace")
            print(f"  {f.stem} {flag} exit={p.returncode}: {p.stdout[:700]}", flush=True)
BASE = "0ee10abfe77820ba2fd6d19ca5b64bd5520f89d7"
def git(*a):
    subprocess.run(["git", *a], check=True)
build()
programs("with the fix")
print("== with the fix", flush=True)
bad = failing(True)
if bad:
    sys.exit(f"the tests fail with the fix: {sorted(bad)}")
L, D, R = "src/dialect/VxLowering.cpp", "src/dialect/VxDialect.cpp", "src/driver.rs"
CASES = [
 ("only matrix products", L, "      if (op.hasPureBufferSemantics() &&\n          op->getParentOfType<gpu::GPUModuleOp>() == nullptr)\n", "      if (isa<linalg::MatmulOp>(op) && op.hasPureBufferSemantics() &&\n          op->getParentOfType<gpu::GPUModuleOp>() == nullptr)\n", {"sum", "copy"}),
 ("the product message for each op", L, "isa<linalg::MatmulOp>(op) &&\n                                  op.isDpsInput(first.operand)", "op.isDpsInput(first.operand)", {"sum"}),
 ("no pass in the pipeline", R, '        passes.push("vx-check-tensor-sizes".to_string());\n', "", {"product", "into", "sum", "copy", "region", "dprintf"}),
 ("only the inner sizes of a product", L, "    if (sameValue(x, y))\n      return;\n", "    if (sameValue(x, y) || !isa<linalg::MatmulOp>(op) || !op.isDpsInput(second.operand))\n      return;\n", {"into", "sum", "copy", "pass"}),
 ("a check of sizes that are always equal", L, "    if (sameValue(x, y))\n      return;\n", "", {"pass"}),
 ("no plain assert in a kernel", L, "    if (op->getParentOfType<vx::KernelOp>()) {\n      Value ok", "    if (false) {\n      Value ok", {"region", "pass"}),
 ("no inlining", D, "return isa<CheckSameSizeOp>(op);", "return false;", {"pass"}),
 ("compare without its rows", "stdlib/std/tensor.vx", "self.extent(0) != other.extent(0) || ", "", {"compare"}),
 ("compare without its columns", "stdlib/std/tensor.vx", " || self.extent(1) != other.extent(1)", "", {"compare"}),
 ("dprintf of the program ignored", L, 'module.lookupSymbol("dprintf") != nullptr', "false", {"dprintf"}),
]
git("fetch", "-q", "--depth", "1", "https://github.com/vx-lang/Vx", BASE)
git("checkout", BASE, "--", "src", "include", "stdlib")
build(); programs("on main " + BASE)
git("checkout", "HEAD", "--", "src", "include", "stdlib")
wrong = []
for what, path, old, new, expected in CASES:
    good = Path(path).read_text()
    assert good.count(old) == 1, what
    Path(path).write_text(good.replace(old, new))
    print("== " + what, flush=True)
    build(); got = failing(False)
    Path(path).write_text(good)
    print(f"  expected {sorted(expected)}, got {sorted(got)}", flush=True)
    if got != expected:
        wrong.append(what)
sys.exit(f"unexpected result for: {wrong}" if wrong else 0)
