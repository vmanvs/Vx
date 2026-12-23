import os
import shutil
import subprocess
import sys

SRC = "src/hir/check/program_graph.rs"
FIXTURE_NO_EDGES = "tests/frontend/pass/program_graph_has_no_edges_for_code_it_cannot_follow.vx"
FIXTURE_MAY = "tests/frontend/pass/program_graph_marks_may_only_for_an_uncertain_producer.vx"

def find_filecheck():
    fc = shutil.which("FileCheck")
    if fc:
        return fc
    for root in [os.environ.get("LLVM_PREFIX", "") + "/bin", "/usr/lib/llvm-22/bin", "/usr/lib/llvm-21/bin", "/usr/lib/llvm-20/bin"]:
        if os.path.isdir(root):
            for name in sorted(os.listdir(root)):
                if name.startswith("FileCheck"):
                    return os.path.join(root, name)
    raise RuntimeError("FileCheck not found")

FILECHECK = find_filecheck()

def build():
    subprocess.run(["cargo", "build", "--release", "--bin", "vxc"], check=True)

def run_fixture(fixture):
    vxc = subprocess.run(
        ["./target/release/vxc", fixture, "--action", "emit-mlir", "-o", "/dev/null", "--diagnostics-json"],
        capture_output=True, text=True, check=True,
    )
    fc = subprocess.run(
        [FILECHECK, fixture],
        input=vxc.stdout, capture_output=True, text=True,
    )
    return fc.returncode, fc.stderr

SABOTAGES = [
    (
        "1. shared borrow treated as owned in placed_local_of",
        "Type::Borrow { is_mut: false, .. } => RefKind::Shared,",
        "Type::Borrow { is_mut: false, .. } => RefKind::None,",
        FIXTURE_NO_EDGES,
        '"edges": null',
    ),
    (
        "2. shared borrow omitted from ref_return_reason",
        'RefKind::Shared => Some("a call returns a `&` reference to a placed tensor"),',
        "RefKind::Shared => None,",
        FIXTURE_NO_EDGES,
        '"edges": null',
    ),
    (
        "3. call() skips self.refuse(reason) on returned reference",
        "                    // A returned reference names a caller buffer, not a fresh one.\n                    self.refuse(reason);",
        "                    // A returned reference names a caller buffer, not a fresh one.\n                    let _ = reason;",
        FIXTURE_NO_EDGES,
        "a call returns a `&` reference to a placed tensor",
    ),
    (
        "4. mut borrow omitted from ref_return_reason",
        'RefKind::Mut => Some("a call returns a `&mut` reference to a placed tensor"),',
        "RefKind::Mut => None,",
        FIXTURE_NO_EDGES,
        '"edges": null',
    ),
    (
        "5. is_mut_ref treats shared borrow as mut borrow",
        "self.ref_kind == RefKind::Mut",
        "self.ref_kind != RefKind::None",
        FIXTURE_MAY,
        '"may": false',
    ),
]

with open(SRC, "r", encoding="utf-8") as f:
    orig = f.read()

try:
    print("=== Control run ===")
    build()
    for fx in (FIXTURE_NO_EDGES, FIXTURE_MAY):
        rc, err = run_fixture(fx)
        if rc != 0:
            print(f"CONTROL FAILED on {fx}:\n{err}")
            sys.exit(1)
    print("Control passed.")

    for name, old, new, fixture, expected_snippet in SABOTAGES:
        print(f"=== Sabotage: {name} ===")
        count = orig.count(old)
        if count != 1:
            print(f"ERROR: target snippet matched {count} times (expected 1)")
            sys.exit(1)
        with open(SRC, "w", encoding="utf-8") as f:
            f.write(orig.replace(old, new, 1))
        build()
        rc, err = run_fixture(fixture)
        if rc == 0:
            print(f"SABOTAGE SURVIVED: {name} still passed {fixture}!")
            sys.exit(1)
        first_err = "\n".join(err.splitlines()[:12])
        print(first_err)
        if expected_snippet not in err:
            print(f"WARNING: expected '{expected_snippet}' in FileCheck error")
            sys.exit(1)
        print(f"CAUGHT: {name}")
finally:
    with open(SRC, "w", encoding="utf-8") as f:
        f.write(orig)

print(f"\nALL {len(SABOTAGES)}/{len(SABOTAGES)} SABOTAGES CAUGHT!")
