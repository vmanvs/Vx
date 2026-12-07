"""Time and peak memory of the type_check phase. Usage: run.py <out dir> base=<vxc> fix=<vxc>"""
import os, platform, statistics, subprocess, sys
from pathlib import Path

def main_with(body):
    return f"fn main() -> i32 {{\n{body}\n  return 0;\n}}\n"

def nested(n):
    return "1 + (" * (n - 1) + "1" + ")" * (n - 1)

def chain(n):
    links = " else ".join(f"if x == {i} {{ _y = {i}; }}" for i in range(n))
    return main_with(f"  let x = 7;\n  let mut _y = 0;\n  {links} else {{ _y = -1; }}")

SHAPES = {
    "empty": (lambda n: main_with(""), [0]),
    "sum": (lambda n: main_with(f"  let _x : i64 = {' + '.join(['1'] * n)};"), [250, 500, 1000, 2000, 4000]),
    "nested_sum": (lambda n: main_with(f"  let _x = {nested(n)};"), [500, 1000, 2000]),
    "sum_of_a_variable": (lambda n: f"fn f(v : i64) -> i64 {{\n  let x : i64 = {' + '.join(['v'] * n)};\n  return x;\n}}\n" + main_with("  f(1);"), [500, 1000, 2000]),
    "returned_sum": (lambda n: f"fn f(v : i64) -> i64 {{\n  return {' + '.join(['v'] * n)};\n}}\n" + main_with("  f(1);"), [500, 1000, 2000]),
    "else_if": (chain, [125, 250, 500]),
}
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
compilers = [a.split("=", 1) for a in sys.argv[2:]]
cpu = next(l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name"))
info = [cpu, f"{os.cpu_count()} cores", platform.platform()]
info += [f"{l}: " + subprocess.run([v, "--version"], capture_output=True, text=True).stdout.strip() for l, v in compilers]
print("\n".join(info), flush=True); (out / "env.txt").write_text("\n".join(info) + "\n")
runs = open(out / "runs.csv", "w"); runs.write("shape,n,round,vxc,type_check_ms,type_check_peak_mib,whole_peak_mib\n")
print("shape,n,vxc,median_ms,min_ms,max_ms,type_check_peak_mib,whole_peak_mib")
for shape, (make, sizes) in SHAPES.items():
    for n in sizes:
        path = out / f"{shape}_{n}.vx"; path.write_text(make(n))
        rows = {}
        for r in range(5):
            for label, vxc in compilers if r % 2 == 0 else compilers[::-1]:
                if label == "base" and n == 4000: continue
                p = subprocess.run([vxc, "-j", "1", "--emit-mlir", str(path)], env=dict(os.environ, VX_PIPELINE_PHASES="1"),
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
                phases = {l.split(",")[1]: l.split(",")[2:] for l in p.stderr.splitlines() if l.startswith("phase,")}
                if p.returncode or "type_check" not in phases:
                    print(f"{shape},{n},{label},FAILED {p.returncode}: {p.stderr[-300:]!r}", flush=True); continue
                ms, peak = map(float, phases["type_check"])
                whole = max(float(v[1]) for v in phases.values())
                rows.setdefault(label, []).append((ms, peak, whole))
                runs.write(f"{shape},{n},{r+1},{label},{ms},{peak},{whole}\n")
        for label, rs in sorted(rows.items()):
            ms, pk, wh = zip(*rs)
            print(f"{shape},{n},{label},{statistics.median(ms):.1f},{min(ms):.1f},{max(ms):.1f},{statistics.median(pk):.0f},{statistics.median(wh):.0f}", flush=True)
