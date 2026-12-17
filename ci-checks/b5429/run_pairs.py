"""Run each probe pair with rustc and with one vxc. Print the error codes of each."""
import pathlib, re, subprocess, sys, tempfile

pairs, vxc, label = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
codes = lambda s: ",".join(sorted(set(re.findall(r"E\d{4}", s)))) or "accepts"
with tempfile.TemporaryDirectory() as tmp:
    for vx in sorted(pairs.glob("*.vx")):
        rs = vx.with_suffix(".rs")
        r = subprocess.run(["rustc", "--edition", "2021", "--emit=metadata", "--crate-type", "bin",
                            "-o", f"{tmp}/{vx.stem}.rmeta", str(rs)], capture_output=True, text=True)
        v = subprocess.run([vxc, "--action", "print-ast", str(vx)], capture_output=True, text=True,
                           timeout=300)
        rust = codes(r.stderr) if r.returncode else "accepts"
        vxr = codes(v.stderr + v.stdout) if v.returncode else "accepts"
        print(f"RESULT\t{label}\t{vx.stem}\trust={rust}\tvx={vxr}")
        if v.returncode:
            first = [l for l in (v.stderr + v.stdout).splitlines() if re.search(r"E\d{4}", l)][:2]
            for l in first:
                print(f"  {l}")
