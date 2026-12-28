"""Run the RUN lines of the two fixtures, show what the compiler says, and check their format."""
import re, subprocess
FILES = ["tests/frontend/fail/across_loops_with_a_run_time_size_whose_passes_race.vx",
         "tests/optimizations/pass/across_loops_with_two_tensors_or_two_block_loops_get_launch_checks.vx",
         "tests/optimizations/pass/across_loops_get_a_launch_check_only_when_an_index_may_wrap.vx",
         "tests/frontend/fail/across_loops_whose_passes_race.vx"]
def sh(cmd):
    p = subprocess.run(["bash", "-c", 'export PATH="$PWD/target/release:$PATH"; ' + cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    return p.returncode, p.stdout
for f in FILES:
    for line in re.findall(r"^// RUN: (.*)$", open(f).read(), re.M):
        rc, out = sh(line.split(" # flat")[0].replace("%s", f))
        print("PASS" if rc == 0 else "FAIL", "| fixture |", f.split("/")[-1], "|", line[-40:])
        if rc: print("\n".join("      " + x[:260] for x in out.splitlines()[:7]))
for f in FILES[:2]:
    rc, out = sh(f"vxc {f} --host default --machine fleet/h100-sxm.vx --action emit-mlir 2>&1")
    print("== rc", rc, f.split("/")[-1])
    for x in re.findall(r"Error\[.*|the end of the .across. loop[^\"]*?wraps", out): print("   ", re.sub(r"at \S*/", "at ", x)[:190])
rc, out = sh("vx-format --check " + " ".join(FILES[:2])); print("vx-format: rc", rc, "|", out.strip()[:400])
