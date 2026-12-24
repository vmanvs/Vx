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
VXC = "./target/debug/vxc"

def build():
    subprocess.run(["cargo", "build", "--bin", "vxc"], check=True)

def emit_json(fixture):
    p = subprocess.run(
        [VXC, fixture, "--action", "emit-mlir", "-o", "/dev/null", "--diagnostics-json"],
        capture_output=True, text=True, check=True,
    )
    return p.stdout

def run_filecheck(check_file, content):
    fc = subprocess.run(
        [FILECHECK, check_file],
        input=content, capture_output=True, text=True,
    )
    return fc.returncode, fc.stderr

def find_check_line(fixture, fn_name, needle):
    with open(fixture, "r", encoding="utf-8") as f:
        lines = f.readlines()
    in_fn = False
    for idx, line in enumerate(lines, 1):
        if f'// CHECK: "function": "{fn_name}"' in line:
            in_fn = True
            continue
        if in_fn and line.startswith("// CHECK: "):
            break
        if in_fn and needle in line:
            return idx
    raise RuntimeError(f"Could not find {needle!r} in {fn_name} of {fixture}")

def extract_fn_check_block(fixture, fn_name):
    with open(fixture, "r", encoding="utf-8") as f:
        lines = f.readlines()
    out = []
    in_fn = False
    for line in lines:
        if f'// CHECK: "function": "{fn_name}"' in line:
            in_fn = True
        elif in_fn and (line.startswith("// CHECK: ") or not line.startswith("// CHECK")):
            break
        if in_fn:
            out.append(line)
    assert out, f"No CHECK block for {fn_name}"
    path = f"/tmp/check_{fn_name}.txt"
    with open(path, "w", encoding="utf-8") as f:
        f.write('// CHECK: "program_graph": [\n')
        f.writelines(out)
    return path

def assert_fails_at_line(fixture, fn_name, needle, content, extra_substr=None):
    expected_line = find_check_line(fixture, fn_name, needle)
    rc, err = run_filecheck(fixture, content)
    if rc == 0:
        raise AssertionError(f"Expected {fixture} to fail at line {expected_line} ({fn_name}), but it passed!")
    loc = f"{fixture}:{expected_line}:"
    if loc not in err:
        raise AssertionError(f"Expected failure at {loc} ({fn_name}), got:\n{err[:800]}")
    if extra_substr and extra_substr not in err:
        raise AssertionError(f"Expected {extra_substr!r} in FileCheck error, got:\n{err[:800]}")
    print(f"  OK: {fixture}:{expected_line} ({fn_name}) failed as expected")

def assert_fn_block(fixture, fn_name, content, should_pass, expected_needle=None):
    path = extract_fn_check_block(fixture, fn_name)
    rc, err = run_filecheck(path, content)
    if should_pass and rc != 0:
        raise AssertionError(f"Expected isolated block {fn_name} to PASS, got:\n{err[:800]}")
    if not should_pass:
        if rc == 0:
            raise AssertionError(f"Expected isolated block {fn_name} to FAIL, but it passed!")
        if expected_needle and expected_needle not in err:
            raise AssertionError(f"Expected {expected_needle!r} in isolated {fn_name} failure, got:\n{err[:800]}")
    state = "PASSED" if should_pass else "FAILED"
    print(f"  OK: isolated {fn_name} {state} as expected")

with open(SRC, "r", encoding="utf-8") as f:
    orig = f.read()

def apply_and_build(old, new):
    count = orig.count(old)
    if count != 1:
        raise RuntimeError(f"Target matched {count} times (expected 1): {old!r}")
    with open(SRC, "w", encoding="utf-8") as f:
        f.write(orig.replace(old, new, 1))
    build()

try:
    print("=== Control run ===")
    build()
    for fx in (FIXTURE_NO_EDGES, FIXTURE_MAY):
        out = emit_json(fx)
        rc, err = run_filecheck(fx, out)
        if rc != 0:
            raise AssertionError(f"CONTROL FAILED on {fx}:\n{err}")
    print("Control passed.")

    print("=== Sabotage 1: shared borrow treated as owned in placed_local_of ===")
    apply_and_build(
        "Type::Borrow { is_mut: false, .. } => RefKind::Shared,",
        "Type::Borrow { is_mut: false, .. } => RefKind::None,",
    )
    out = emit_json(FIXTURE_NO_EDGES)
    assert_fails_at_line(FIXTURE_NO_EDGES, "call_returning_shared_ref", '"edges": null', out)
    assert_fn_block(FIXTURE_NO_EDGES, "generic_call_returning_shared_ref", out, should_pass=False, expected_needle='"edges": null')
    assert_fn_block(FIXTURE_NO_EDGES, "call_returning_shared_ref_into_call", out, should_pass=False, expected_needle='"callee": "count"')

    print("=== Sabotage 2: shared borrow omitted from ref_return_reason ===")
    apply_and_build(
        'RefKind::Shared => Some("a call returns a `&` reference to a placed tensor"),',
        "RefKind::Shared => None,",
    )
    out = emit_json(FIXTURE_NO_EDGES)
    assert_fails_at_line(FIXTURE_NO_EDGES, "call_returning_shared_ref", '"edges": null', out)
    assert_fn_block(FIXTURE_NO_EDGES, "generic_call_returning_shared_ref", out, should_pass=False, expected_needle='"edges": null')
    assert_fn_block(FIXTURE_NO_EDGES, "call_returning_shared_ref_into_call", out, should_pass=False, expected_needle='"callee": "count"')

    print("=== Sabotage 3: call() skips self.refuse(reason) on returned reference ===")
    apply_and_build(
        "                    // A returned reference names a caller buffer, not a fresh one.\n                    self.refuse(reason);",
        "                    // A returned reference names a caller buffer, not a fresh one.\n                    let _ = reason;",
    )
    out = emit_json(FIXTURE_NO_EDGES)
    # bind() catches call_returning_shared_ref and generic_call_returning_shared_ref with the same reason:
    assert_fn_block(FIXTURE_NO_EDGES, "call_returning_shared_ref", out, should_pass=True)
    assert_fn_block(FIXTURE_NO_EDGES, "generic_call_returning_shared_ref", out, should_pass=True)
    # Only call_returning_shared_ref_into_call fails, on edges_absent_reason:
    assert_fails_at_line(
        FIXTURE_NO_EDGES,
        "call_returning_shared_ref_into_call",
        '"edges_absent_reason": "a call returns a `&` reference to a placed tensor"',
        out,
        extra_substr="the result of a call or a region goes directly into another call",
    )

    print("=== Sabotage 4: mut borrow omitted from ref_return_reason ===")
    apply_and_build(
        'RefKind::Mut => Some("a call returns a `&mut` reference to a placed tensor"),',
        "RefKind::Mut => None,",
    )
    out = emit_json(FIXTURE_NO_EDGES)
    assert_fails_at_line(FIXTURE_NO_EDGES, "call_returning_mut_ref", '"edges": null', out)
    assert_fn_block(FIXTURE_NO_EDGES, "generic_call_returning_mut_ref", out, should_pass=False, expected_needle='"edges": null')

    print("=== Sabotage 5: is_mut_ref treats shared borrow as mut borrow ===")
    apply_and_build(
        "self.ref_kind == RefKind::Mut",
        "self.ref_kind != RefKind::None",
    )
    out = emit_json(FIXTURE_MAY)
    assert_fails_at_line(
        FIXTURE_MAY,
        "passes_a_shared_ref",
        '{"from": 0, "to": 1, "buffer": "x", "space": "HBM", "buffer_bytes": 16, "may": false}',
        out,
    )

    print("\nALL 5/5 SABOTAGES + ISOLATED GENERIC/DIRECT CHECKS VERIFIED BY EXACT LINE!")
finally:
    with open(SRC, "w", encoding="utf-8") as f:
        f.write(orig)
