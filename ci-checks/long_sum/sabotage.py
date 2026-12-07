"""Break the fold in one way at a time. A test must fail each time."""
import re, subprocess, sys
from pathlib import Path
path = Path("src/hir/check/raw.rs"); good = path.read_text()
CASES = {f"no fold of {x}": good.replace(f"self.fold_raw_extent_in_place(&mut {x});", "", 1)
         for x in ["b.lhs", "b.rhs", "r.lhs", "r.rhs", "l.lhs", "l.rhs"]}
CASES["no fold of u.expr"] = good.replace("Expr::UnaryOp(u) => self.fold_raw_extent_in_place(&mut u.expr),", "")
OLD = ("Expr::BinaryOp(b) => {\n                let copy = b.clone();\n"
       "                self.fold_raw_extent_in_place(&mut b.lhs);\n                self.fold_raw_extent_in_place(&mut b.rhs);\n"
       "                drop(std::hint::black_box(copy));")
CASES["a copy at each +"] = good.replace("Expr::BinaryOp(b) => {\n                self.fold_raw_extent_in_place(&mut b.lhs);\n"
       "                self.fold_raw_extent_in_place(&mut b.rhs);", OLD)
missed = []
for case, text in CASES.items():
    assert text != good, case
    path.write_text(text)
    args = ["--test", "integration_test", "--", "memory_of_a_long_sum"] if "copy" in case else ["--lib", "--", "check::raw::tests"]
    run = subprocess.run(["cargo", "test", "-p", "vxc", *args], capture_output=True, text=True)
    failed = re.findall(r"^test (\S+) \.\.\. FAILED", run.stdout, re.M)
    print(f"== {case}: {failed} {re.findall(r'panicked at .*', run.stdout)} {re.findall(r'the type check used .*', run.stdout)}", flush=True)
    if not failed:
        missed.append(case); print(run.stdout[-1500:], run.stderr[-1500:])
path.write_text(good)
sys.exit(f"no test failed for: {missed}" if missed else 0)
