import os, subprocess
from pathlib import Path
env = dict(os.environ, PATH=os.path.abspath("target/debug") + ":" + os.environ["PATH"])
T = "tests/optimizations/pass/fill_fill_compare_fuse_into_one_loop.vx"
P = "vx-expand-narrow-floats,vx-libc-externs-to-llvm,vx-check-tensor-allocs,convert-vx-to-standard,vx-remove-unseen-drop-scopes,vx-check-integer-division,vx-check-tensor-sizes,vx-inline,canonicalize,cse"
def show(what, *a):
    p = subprocess.run(["vxc", T, *a], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    o = p.stdout
    i = o.find("func.func @same_after_fill")
    j = o.find("func.func", i + 10)
    print("==", what, p.returncode, flush=True)
    print(o[i:j][:7000] if i >= 0 else o[:3000], flush=True)
def both(what):
    subprocess.run(["cargo", "build", "--workspace", "-q"], check=True)
    show(what + ": after cse", "--action", "emit-mlir", "-X", "mlir=--pass-pipeline=builtin.module(" + P + ")")
    show(what + ": -O2", "-O2", "--emit-mlir")
both("as it is")
f = Path("stdlib/std/tensor.vx")
good = f.read_text()
g = "    if self.extent(0) != other.extent(0) || self.extent(1) != other.extent(1) {\n      return false;\n    }\n"
assert good.count(g) == 1
f.write_text(good.replace(g, ""))
both("no if in compare")
f.write_text(good)
d = Path("include/VxDialect.td")
good = d.read_text()
c = Path("src/dialect/VxDialect.cpp")
gc = c.read_text()
assert gc.count("  if (!same)\n") == 1
f2 = f.read_text()
f.write_text(f2.replace(g, ""))
c.write_text(gc.replace("  if (!same)\n", "  if (!same || true)\n"))
both("no if in compare, and no rule that deletes a check")
c.write_text(gc)
f.write_text(f2)
