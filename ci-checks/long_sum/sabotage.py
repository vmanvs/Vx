"""Make the test process large, then run the memory test: as it is, without the shell, and without the fix."""
import re, subprocess, sys
from pathlib import Path
raw = Path("src/hir/check/raw.rs"); test = Path("tests/integration_test/memory_of_a_long_sum.rs")
good, t = raw.read_text(), test.read_text()
START = 'fn a_sum_of_1000_terms_type_checks_in_little_memory() {\n'
big = t.replace(START, START + "    drop(std::hint::black_box(vec![1u8; 1 << 30]));\n")
direct = re.sub(r'Command::new\("sh"\)\s*\.args\(\["-c".*\]\)\s*\.arg\(env!\("CARGO_BIN_EXE_vxc"\)\)', 'Command::new(env!("CARGO_BIN_EXE_vxc"))', big)
FOLD = ("Expr::BinaryOp(b) => {\n                self.fold_raw_extent_in_place(&mut b.lhs);\n"
        "                self.fold_raw_extent_in_place(&mut b.rhs);")
old = good.replace(FOLD, FOLD.replace("{\n", "{\n                let copy = b.clone();\n", 1) + "\n                drop(std::hint::black_box(copy));")
assert big != t and direct != big and old != good
wrong = []
for case, src, tst, passes in [("large test process", good, big, True), ("large test process, no shell", good, direct, False),
                               ("large test process, a copy at each +", old, big, False)]:
    raw.write_text(src); test.write_text(tst)
    run = subprocess.run(["cargo", "test", "-p", "vxc", "--test", "integration_test", "--", "memory_of_a_long_sum"], capture_output=True, text=True)
    used = re.findall(r"the type check used .*", run.stdout)
    ok = "test result: ok. 1 passed" in run.stdout
    print(f"== {case}: passed={ok} {used}", flush=True)
    if ok != passes or (not passes and not used):
        wrong.append(case); print(run.stdout[-1500:], run.stderr[-1500:])
raw.write_text(good); test.write_text(t)
sys.exit(f"unexpected result for: {wrong}" if wrong else 0)
