"""Time the type_check phase of vxc on generated programs.

Six shapes of program, each at several sizes N:
  both          N variables and N assignments (the program of the issue)
  many_assigns  1 variable and N assignments
  let_chain     N lets of the form `let v_i = v_(i-1) + 1;`
  field_assigns N assignments to one field of a struct
  many_ifs      N `if`s, each with one assignment
  lets_then_ifs 2000 lets, then N `if`s, each with one assignment

Usage: python3 run.py <out dir> <label>=<path to vxc> [<label>=<path to vxc> ...]

With more than one vxc, each round runs them in the opposite order of the
round before. The script writes these files into <out dir>:
  runs.csv     one row for each run
  summary.csv  the median, fastest and slowest run of each case
  env.txt      the machine, the OS, each vxc and the commands
  programs/    the generated programs
"""

import datetime
import os
import platform
import statistics
import subprocess
import sys
from pathlib import Path

SHAPES = ["both", "many_assigns", "field_assigns", "let_chain", "many_ifs", "lets_then_ifs", "ten_assigns_in_ifs"]


def sizes(shape):
    return [125, 250, 500, 1000] if shape.endswith("ifs") else [500, 1000, 2000, 4000, 8000]



ROUNDS = 5


def program(shape, n):
    if shape == "field_assigns":
        lines = ["struct Counter {", "  n: i64,", "  cap: i64,", "}", "fn main() -> i32 {"]
        lines += ["  let v0 : i64 = 0;", "  let mut c = Counter { n: 0, cap: 8 };"]
        lines += ["  c.n = c.n + v0;"] * n
        lines += ["  print(c.n);", "  return 0;", "}"]
        return "\n".join(lines) + "\n"
    if shape.endswith("ifs"):
        lines = ["fn count(p: i64) -> i64 {", "  let mut t : i64 = 0;"]
        for i in range(2000 if shape == "lets_then_ifs" else 0):
            lines.append(f"  let v{i} : i64 = p;")
        for i in range(n):
            lines += [f"  if p > {i} {{"]
            lines += ["    t = p;"] * (10 if shape == "ten_assigns_in_ifs" else 1) + ["  }"]
        lines += ["  return t;", "}", "fn main() -> i32 {", "  print(count(3));"]
        lines += ["  return 0;", "}"]
        return "\n".join(lines) + "\n"
    if shape == "let_chain":
        lines = ["fn main() -> i32 {", "  let v0 : i64 = 0;"]
        for i in range(1, n):
            lines.append(f"  let v{i} : i64 = v{i - 1} + 1;")
        lines += [f"  print(v{n - 1});", "  return 0;", "}"]
        return "\n".join(lines) + "\n"
    n_vars = 1 if shape == "many_assigns" else n
    n_assigns = 1 if shape == "many_vars" else n
    lines = ["fn main() -> i32 {"]
    for i in range(n_vars):
        lines.append(f"  let v{i} : i64 = {i};")
    lines.append("  let mut t : i64 = 0;")
    for i in range(n_assigns):
        lines.append(f"  t = t + v{i % n_vars};")
    lines.append("  print(t);")
    lines.append("  return 0;")
    lines.append("}")
    return "\n".join(lines) + "\n"


def command(vxc, path):
    return [vxc, "-j", "1", "--emit-mlir", str(path)]


def type_check_ms(vxc, path):
    env = dict(os.environ, VX_PIPELINE_PHASES="1")
    result = subprocess.run(
        command(vxc, path),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    if result.returncode != 0:
        sys.exit(f"vxc failed on {path}:\n{result.stderr[-2000:]}")
    for line in result.stderr.splitlines():
        parts = line.split(",")
        # phase,<name>,<ms>[,<peak MB>]
        if len(parts) >= 3 and parts[0] == "phase" and parts[1] == "type_check":
            return float(parts[2])
    sys.exit(f"no type_check phase in the output for {path}:\n{result.stderr[-2000:]}")


def output_of(args):
    try:
        return subprocess.run(args, capture_output=True, text=True).stdout.strip()
    except OSError as e:
        return f"({e})"


def write_env(out, compilers):
    cpu = "unknown"
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        for line in cpuinfo.read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    os_name = platform.platform()
    os_release = Path("/etc/os-release")
    if os_release.exists():
        for line in os_release.read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                os_name = line.split("=", 1)[1].strip('"') + " / " + platform.release()
    lines = [
        f"date: {datetime.datetime.now(datetime.timezone.utc).isoformat()}",
        f"cpu: {cpu}",
        f"cores: {os.cpu_count()}",
        f"os: {os_name}",
        f"python: {platform.python_version()}",
        f"rounds: {ROUNDS}",
        "measure: the type_check phase that VX_PIPELINE_PHASES=1 prints",
        "build: cargo build --release --bin vxc; the generated programs use the default -O level",
    ]
    for label, vxc in compilers:
        lines.append(f"vxc {label}: {output_of([vxc, '--version'])}")
        lines.append(f"command {label}: VX_PIPELINE_PHASES=1 {' '.join(command(vxc, '<program>'))}")
    (out / "env.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines), flush=True)


def main():
    out = Path(sys.argv[1])
    compilers = [arg.split("=", 1) for arg in sys.argv[2:]]
    if not compilers or any(len(c) != 2 for c in compilers):
        sys.exit("usage: run.py <out dir> <label>=<path to vxc> [...]")
    (out / "programs").mkdir(parents=True, exist_ok=True)
    write_env(out, compilers)

    rows = []
    with open(out / "runs.csv", "w") as runs:
        runs.write("shape,n,round,vxc,type_check_ms\n")
        for shape in SHAPES:
            for n in sizes(shape):
                path = out / "programs" / f"{shape}_{n}.vx"
                path.write_text(program(shape, n))
                for r in range(ROUNDS):
                    order = compilers if r % 2 == 0 else list(reversed(compilers))
                    for label, vxc in order:
                        ms = type_check_ms(vxc, path)
                        rows.append((shape, n, label, ms))
                        runs.write(f"{shape},{n},{r + 1},{label},{ms:.3f}\n")
                        runs.flush()

    with open(out / "summary.csv", "w") as summary:
        header = "shape,n,vxc,median_ms,min_ms,max_ms"
        summary.write(header + "\n")
        print(header)
        for shape in SHAPES:
            for n in sizes(shape):
                for label, _ in compilers:
                    times = [ms for s, k, lab, ms in rows if (s, k, lab) == (shape, n, label)]
                    line = (
                        f"{shape},{n},{label},{statistics.median(times):.1f},"
                        f"{min(times):.1f},{max(times):.1f}"
                    )
                    summary.write(line + "\n")
                    print(line, flush=True)


main()
