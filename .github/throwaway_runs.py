"""Run the RUN lines of the new fixtures, and check their format."""
import re, subprocess
FILES = ["tests/frontend/pass/transfer_edge_latency_adds_to_cost.vx",
         "tests/frontend/fail/transfer_latency_needs_a_cost_in_time.vx",
         "tests/frontend/fail/transfer_latency_needs_a_bandwidth_in_seconds.vx"]
def sh(cmd):
    p = subprocess.run(["bash", "-c", 'export PATH="$PWD/target/release:$PATH"; ' + cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    return p.returncode, p.stdout
for f in FILES:
    for line in re.findall(r"^// RUN: (.*)$", open(f).read(), re.M):
        rc, out = sh(line.replace("%s", f))
        print("PASS" if rc == 0 else "FAIL", "| fixture |", f.split("/")[-1], "|", line[-30:])
        if rc: print("\n".join("      " + x[:260] for x in out.splitlines()[:7]))
rc, out = sh("vx-format --check " + " ".join(FILES)); print("vx-format: rc", rc, "|", out.strip()[:400])
for f in FILES[1:]:
    for mode in ["", "-j 2"]:
        rc, out = sh(f"vxc {f} {mode} 2>&1"); print(f"== {f.split('/')[-1]} {mode} rc {rc}"); print("\n".join("   " + x[:330] for x in out.splitlines()[:8]))
rc, out = sh(f"vxc {FILES[0]} --action emit-mlir -o /dev/null --diagnostics-json 2>/dev/null")
print("costs:", re.findall(r'"derived_cost": (\w+)', out))
