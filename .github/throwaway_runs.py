"""Run the RUN lines of the new fixtures, then compile each program many times and count results."""
import collections, json, re, subprocess
FAIL = "tests/frontend/fail/transfer_link_bandwidth_is_positive.vx"
PASS = "tests/frontend/pass/two_topologies_pick_faster_edge_rate.vx"
EQUAL = "tests/frontend/pass/equal_routes_give_the_same_code.vx"
def sh(cmd):
    p = subprocess.run(["bash", "-c", 'export PATH="$PWD/target/release:$PATH"; ' + cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    return p.returncode, p.stdout
for f in [FAIL, PASS, EQUAL, "tests/frontend/fail/memory_bandwidth_is_positive.vx"]:
    for line in re.findall(r"^// RUN: (.*)$", open(f).read(), re.M):
        rc, out = sh(line.replace("%s", f))
        print("PASS" if rc == 0 else "FAIL", "| fixture |", f.split("/")[-1])
        if rc: print("\n".join("      " + x[:240] for x in out.splitlines()[:8]))
rc, out = sh(f"vxc {FAIL}"); print("zero rate: rc", rc, "|", " / ".join(out.splitlines()[:3]))
for name, cmd, pat in [
    ("costs", f"vxc {PASS} --action emit-mlir -o /dev/null --diagnostics-json 2>/dev/null", r'"derived_cost": (\d+)'),
    ("route", f"vxc {EQUAL} --action emit-mlir 2>&1", r' space = "(\w+)"'),
    ("route -j 2", f"vxc {EQUAL} -j 2 --action emit-mlir 2>&1", r' space = "(\w+)"')]:
    seen = collections.Counter(" ".join(re.findall(pat, sh(cmd)[1])) for _ in range(20))
    print("20 runs |", name, "|", dict(seen))
