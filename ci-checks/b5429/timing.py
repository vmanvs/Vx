"""Time vxc --action print-ast on blocks of N reads of x, with and without a live `r = &x`."""
import pathlib, subprocess, sys, tempfile, time

vxc, label = sys.argv[1], sys.argv[2]
def program(n, borrow):
    lines = ["fn main() -> i32 {", "  let x = 1i64;", "  let r = &x;" if borrow else "", "  let mut s = 0i64;"]
    lines += ["  s = s + x;"] * n
    lines += ['  println!("{} {}", s, *r);' if borrow else '  println!("{}", s);', "  return 0;", "}"]
    return "\n".join(lines) + "\n"
with tempfile.TemporaryDirectory() as tmp:
    for n in [500, 1000, 2000, 4000, 8000]:
        row = []
        for borrow in [False, True]:
            f = pathlib.Path(tmp, f"t{n}{borrow}.vx")
            f.write_text(program(n, borrow))
            best = None
            for _ in range(3):
                t = time.perf_counter()
                p = subprocess.run([vxc, "--action", "print-ast", str(f)], capture_output=True, timeout=600)
                d = time.perf_counter() - t
                assert p.returncode == 0, p.stderr.decode()[:500]
                best = d if best is None else min(best, d)
            row.append(best)
        print(f"TIMING\t{label}\tN={n}\tno_borrow={row[0]:.2f}s\tlive_borrow={row[1]:.2f}s")
