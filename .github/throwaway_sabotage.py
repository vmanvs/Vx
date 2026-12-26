"""Undo one part of the change at a time and list which checks of the new tests fail."""
import os, re, subprocess, sys
PASS = "tests/frontend/pass/a_tensor_fits_both_names_of_its_place.vx"
FAIL = "tests/frontend/fail/a_tensor_does_not_fit_another_place.vx"
LIB = "tests/frontend/fail/a_linked_library_keeps_the_gpu_of_a_parameter.vx"
VXC = "target/release/vxc"
A, T, E, N, M, O, C = ("src/arch.rs", "src/hir/check/transfer.rs", "src/hir/expr.rs", "src/hir/env.rs",
                       "src/metadata.rs", "src/hir/check/operators.rs", "src/hir/check/calls.rs")
clean = {p: open(p, encoding="utf-8").read() for p in (A, T, E, N, M, O, C)}
G = "self.transfer_cost_graph"
BREAKS = [
    ("CLEAN", None, None, None),
    ("BREAK 1 pinned_topology_for", T, """        self.transfer_cost_graph
            .owning_topology(space)
            .unwrap_or_else(|_| Topology::Custom(space.name().as_str().into(), None))
""", """        match space {
            MemorySpace::Custom(name) => Topology::Custom(name.clone(), None),
            _ => self.transfer_cost_graph.owning_topology(space).unwrap(),
        }
"""),
    ("BREAK 2 is_assignable of tensors", E, f"return {G}.is_same_place(&t_place, &s_place)",
     f"return t_place.topology == s_place.topology\n && {G}.placement_space(&t_place) == {G}.placement_space(&s_place)"),
    ("BREAK 3 unify_types", N, None, None),
    ("BREAK 4 the memory in is_same_place", A,
     "                && self.placement_space(a) == self.placement_space(b))", "                )"),
    ("BREAK 5 host memory of a device", E, f"if {G}.placement_space(p) != MemorySpace::CPUDRAM", "if p.space != MemorySpace::CPUDRAM"),
    ("BREAK 6 is_assignable of pointers", E, re.compile(r"self\s*\.transfer_cost_graph\s*\.is_same_pointer_place\(target_mem, source_mem\)"), "target_mem == source_mem"),
    ("BREAK 7 the tag in the library file", M, "                Written::Device => 2,", "                Written::Device => 1,"),
    ("BREAK 8 the topology query", O, f"Some({G}.placement_topology(&p))", "Some(p.topology)"),
    ("BREAK 9 the pointer error", C, re.compile(r"!self\s*\.transfer_cost_graph\s*\.is_same_pointer_place\(p_place, a_place\)"), "p_place != a_place"),
    ("BREAK 10 written type arguments", C, None, None),
    ("BREAK 11 the old topology of a transfer and the old comparison", E,
     f"return {G}.is_same_place(&t_place, &s_place)", "return t_place.topology == s_place.topology"),
    ("BREAK 12 the device number", A, "            || (self.placement_topology(a) == self.placement_topology(b)",
     "            || (self.placement_topology(a).kind() == self.placement_topology(b).kind()"),
]
OLD_TRANSFER = BREAKS[1]
BREAKS = [BREAKS[0]] + BREAKS[-2:]
MODES = {"default": [], "-j 2": ["-j", "2"], "legacy": ["--legacy-codegen"]}

def sh(cmd, **kw):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", **kw)
    return p.returncode, p.stdout

def change(name, path, old, new):
    t = clean[path]
    if name.startswith("BREAK 3"):
        old = re.compile(r"let (generic_ty|concrete_ty) = self\s*\.transfer_cost_graph\s*\.with_complete_placements\(\1\);")
        got = old.subn(r"let \1 = std::borrow::Cow::Borrowed(\1);", t)
        assert got[1] == 2, (name, got[1])
        return got[0]
    if name.startswith("BREAK 10"):
        old = re.compile(r"let written = self\s*\.transfer_cost_graph\s*\.with_complete_placements\((&explicit_generic_args\[i\])\);")
        new = r"let written = std::borrow::Cow::Borrowed(\1);"
    if isinstance(old, str):
        assert t.count(old) == 1, (name, t.count(old))
        return t.replace(old, new)
    got = old.subn(new, t)
    assert got[1] == 1, (name, got[1])
    return got[0]

def split(path, d):
    os.makedirs(d, exist_ok=True)
    parts = re.split(r"^//--- (\S+)\n", open(path).read(), flags=re.M)[1:]
    for n, body in zip(parts[::2], parts[1::2]):
        open(f"{d}/{n}", "w").write(body)

src = open(PASS).read()
lines = src.split("\n")
fail_lines = open(FAIL).read().split("\n")
# The copies of `give_back`, in a program with no call that a break refuses.
copies = src.replace("  return length(&c);", "  return 1;")
for fn in ("variables", "pinned_argument", "device_with_host_memory", "pointer_argument", "function_argument", "struct_field", "asks_for_the_topology", "arguments"):
    copies, n = re.subn(rf"^fn {fn}\(.*?^}}\n", "", copies, flags=re.M | re.S)
    assert n == 1, fn
assert copies != src
open("/tmp/copies.vx", "w").write(copies)
split(LIB, "/tmp/lib")

def state(name, path, old, new):
    for p, t in clean.items():
        t = change(name, path, old, new) if p == path else t
        if p == T and name.startswith("BREAK 11"):
            t = change(*OLD_TRANSFER)
        open(p, "w", encoding="utf-8").write(t)
    rc, out = sh(["cargo", "build", "--release", "--bin", "vxc"])
    if rc:
        print(out[-4000:]); sys.exit(name + " did not build")
    got = set()
    for mode, args in MODES.items():
        rc, out = sh([VXC, PASS] + args + ["--action", "emit-mlir"])
        for m in re.finditer(r"Error(?:\[(\w+)\])? at \S+?:(\d+):\d+", out):
            got.add((mode, "fits", str(m[1]), lines[int(m[2]) - 1].strip()))
        if rc and "Error" not in out: got.add((mode, "fits", "crash", out[-300:]))
        n = len(set(re.findall(r"func\.func (?:private )?@(give_back\$[^(]*)\(", sh([VXC, "/tmp/copies.vx"] + args + ["--action", "emit-mlir"])[1])))
        if n != 1: got.add((mode, "copies of give_back", n))
        if mode == "legacy": continue
        rc, out = sh([VXC, FAIL] + args)
        seen = {int(m[2]): m[1] for m in re.finditer(r"Error(?:\[(\w+)\])? at \S+?:(\d+):\d+", out)}
        for i, l in enumerate(fail_lines):
            if "// CHECK: Error" in l and seen.get(i + 2) != "E3003":
                got.add((mode, "does not fit", str(seen.get(i + 2)), fail_lines[i + 1].strip()))
        extra = set(seen) - {i + 2 for i, l in enumerate(fail_lines) if "// CHECK: Error" in l}
        if extra: got.add((mode, "does not fit", "extra", str(extra)))
    rc, out = sh([VXC, "/tmp/lib/lib.vx", "--action", "emit-interface", "-o", "/tmp/lib/lib.vxlib"])
    assert rc == 0, out
    for f, want in (("second_gpu", 0), ("first_gpu", 1)):
        rc, out = sh([VXC, "--link-interface", "/tmp/lib/lib.vxlib", f"/tmp/lib/{f}.vx", "--action", "emit-mlir"])
        if rc != want: got.add(("library", f, rc))
    if path in (None, M):
        rc, out = sh(["cargo", "test", "--release", "--lib", "a_placement_keeps_the_half"])
        for m in re.finditer(r"^test (\S+) \.\.\. FAILED", out, re.M): got.add(("unit", m[1]))
        assert re.search(r"running 2 tests", out), out[-2000:]
    for f in (PASS, FAIL, LIB):
        rc, out = sh(["cargo", "test", "--release", "--workspace", "--test", "integration_test", "frontend"]) if f == PASS and path is None else (0, "")
        if rc: got.add(("suite", out[-3000:]))
    if name == "CLEAN" or name.startswith("BREAK 11"): programs(name)
    print(f"== {name}: {len(got)} failures")
    for g in sorted(got, key=str): print("  ", *g, sep=" | ")
    sys.stdout.flush()
    return got

PROGRAMS = {"kernel": 'fn first(t : &Tensor<i32, [?], Memory::HBM>) on Topology::Device -> i32 {\n  return t[0];\n}\n\npub fn kernel(t : &Tensor<i32, [?], Memory::HBM>, out : &mut Tensor<i32, [?], Memory::HBM>) -> void {\n  spawn on(Topology::Device) {\n    out[0] = first(t);\n  }\n  return;\n}\n\nfn main() -> i32 {\n  let t = transfer(Tensor<i32, [8]>::fill(3), Memory::HBM);\n  let mut out = transfer(Tensor<i32, [1]>::fill(0), Memory::HBM);\n  kernel(&t, &mut out);\n  let o = transfer(out, Memory::CPU_DRAM);\n  return o[0];\n}\n', "small": 'fn first(y : &Tensor<f32, [?], Memory::HBM>) -> i32 {\n  return 0;\n}\n\nfn main() -> i32 {\n  let y = transfer(Tensor<f32, [8]>::fill(1.0), Memory::HBM);\n  print(first(&y));\n  return 0;\n}\n', "struct": 'Memory CPU_DRAM {}\nMemory HBM {\n  within: Memory::CPU_DRAM, capacity: 1 GiB, managed: explicit, scope: device\n}\nTopology Device {\n  arch: nvptx64,\n  memory: Memory::HBM,\n  visible: [Memory::HBM],\n  transfer Memory::CPU_DRAM -> Memory::HBM : 10\n}\n\nstruct Holder {\n  t : Tensor<f32, [4], Memory::HBM>,\n}\n\nfn main() -> i32 {\n  let _h = Holder { t: unsafe { Tensor<f32, [4], Memory::HBM>::uninit() } };\n  return 0;\n}\n'}
FLEET = ["--host", "default", "--machine", "fleet/h100-sxm.vx"]
BOOK = "tests/optimizations/pass/book_gpu_rows_from_a_distinct_tensor.vx"
def programs(when):
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    for n, text in PROGRAMS.items():
        open(f"/tmp/{n}.vx", "w").write(text)
    for n, f, fleet in (("kernel", "/tmp/kernel.vx", FLEET), ("small", "/tmp/small.vx", FLEET), ("struct", "/tmp/struct.vx", []), ("book", BOOK, FLEET)):
        for j in ([], ["-j", "1"], ["-j", "2"], ["-j", "4"]):
            rc, out = sh([VXC, f] + fleet + j)
            print("PROGRAM", when, n, j, "exit", rc, "|", " / ".join([l for l in out.splitlines() if l.strip()][-3:])[:400])
    sys.stdout.flush()
res = {}
try:
    for b in BREAKS: res[b[0]] = state(*b)
finally:
    for p, t in clean.items(): open(p, "w", encoding="utf-8").write(t)
none = [n for n, g in res.items() if n != "CLEAN" and not g]
print("BREAKS WITH NO FAILURE:", none)
print("CLEAN FAILURES:", res["CLEAN"])
sys.exit(bool(none or res["CLEAN"]))
