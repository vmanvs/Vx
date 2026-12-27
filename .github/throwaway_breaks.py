"""Run the RUN lines of two tests on a clean compiler, then break the compiler and run them again."""
import re, subprocess, sys

ARCH = "src/arch.rs"
FAIL = "tests/frontend/fail/a_tensor_does_not_fit_another_place.vx"
NEW_PASS = "tests/frontend/pass/a_tensor_fits_both_names_of_its_place.vx"
OLD_PASS = ".github/old_pass.vx"
CASES = ["default_memory_to_shared", "shared_to_default_memory", "shared_variable"]
OTHERS = ["network_memory", "second_gpu", "read_only_pointer"]
clean = open(ARCH, encoding="utf-8").read()

SAME_OLD = "                && self.placement_space(a) == self.placement_space(b))\n    }\n"
SAME_NEW = """                && self.placement_space(a) == self.placement_space(b))
            || self.sees(a, b)
            || self.sees(b, a)
    }

    fn sees(&self, d: &crate::syntax::Placement, m: &crate::syntax::Placement) -> bool {
        d.written() == crate::syntax::Written::Device
            && matches!(d.topology, Topology::Custom(..))
            && self
                .descriptor(&d.topology.kind())
                .is_some_and(|t| t.visibility.contains(&self.placement_space(m)))
    }
"""
MEM_OLD = "        self.descriptor(&topology.kind())\n            .map(|d| d.default_space.clone())\n"
MEM_ALL = "        self.descriptor(&topology.kind())\n            .map(|d| d.visibility.last().unwrap_or(&d.default_space).clone())\n"
MEM_DECLARED = """        self.descriptor(&topology.kind())
            .map(|d| match topology {
                Topology::Custom(..) => d.visibility.last().unwrap_or(&d.default_space).clone(),
                _ => d.default_space.clone(),
            })
"""


def sh(cmd):
    p = subprocess.run(["bash", "-c", 'not() { ! "$@"; }; export PATH="$PWD/target/release:$PATH"; ' + cmd],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    return p.returncode, p.stdout


def build(old=None, new=None):
    text = clean
    if old:
        assert text.count(old) == 1, text.count(old)
        text = text.replace(old, new)
    open(ARCH, "w", encoding="utf-8").write(text)
    rc, out = sh("cargo build --release --bin vxc")
    if rc:
        print(out[-4000:])
        sys.exit("did not build")


def runs(path, raw):
    """Run each RUN line. Return the exit codes."""
    codes = []
    for line in re.findall(r"^// RUN: (.*)$", open(path).read(), re.M):
        cmd = line.replace("%s", path)
        print(f"$ {cmd}")
        if raw:
            only = cmd.split("|")[0].replace("2>/dev/null", "2>&1").replace("not vxc", "vxc")
            rc, out = sh(only)
            keep = [l for l in out.splitlines() if re.search(r"Error|error\(s\)|panicked", l)]
            print(f"  vxc exit {rc}, {len(out.splitlines())} lines of output, lines with an error: {len(keep)}")
            for l in keep:
                print("    " + l)
            if not keep:
                print("    first lines: " + " / ".join(out.splitlines()[:4])[:400])
        rc, out = sh(cmd)
        codes.append(rc)
        print(f"  RUN line exit {rc}")
        if rc:
            print("\n".join("    " + l for l in out.splitlines()[:8]))
    sys.stdout.flush()
    return codes


def only(case):
    text = open(FAIL).read()
    for fn in [f for f in CASES + OTHERS if f != case]:
        text, n = re.subn(rf"(?:^//[^\n]*\n)?^fn {fn}\(.*?^}}\n", "", text, flags=re.M | re.S)
        assert n == 1, fn
    assert text.count("// CHECK: ") == 1
    path = f"/tmp/{case}.vx"
    open(path, "w").write(text)
    return path


singles = [only(c) for c in CASES]
bad = []


def expect(name, codes, count, passes):
    ok = len(codes) == count and all((c == 0) == passes for c in codes)
    print(f">> {name}: exit codes {codes}, expected {'all pass' if passes else 'all fail'}: {'OK' if ok else 'WRONG'}\n")
    if not ok:
        bad.append(name)


try:
    print("===== CLEAN")
    build()
    expect("new pass file", runs(NEW_PASS, False), 3, True)
    expect("old pass file", runs(OLD_PASS, False), 3, True)
    expect("fail file", runs(FAIL, True), 2, True)
    for s in singles:
        expect(s, runs(s, True), 2, True)
    print("===== BREAK 1: a topology name matches each memory that the topology sees")
    build(SAME_OLD, SAME_NEW)
    for s in singles:
        expect(s, runs(s, True), 2, False)
    print("===== BREAK 2: a declared topology uses the last memory it sees as its default memory")
    build(MEM_OLD, MEM_DECLARED)
    expect("old pass file", runs(OLD_PASS, True), 3, True)
    expect("new pass file", runs(NEW_PASS, True), 3, False)
    print("===== FOR INFORMATION: break 2 for the built-in topologies too")
    build(MEM_OLD, MEM_ALL)
    print("old pass file:", runs(OLD_PASS, True), "\n")
finally:
    open(ARCH, "w", encoding="utf-8").write(clean)
print("WRONG:", bad)
sys.exit(bool(bad))
