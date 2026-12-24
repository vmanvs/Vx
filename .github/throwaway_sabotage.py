"""Break the peer copy condition one change at a time and check each test alone."""
import os
import re
import subprocess
import sys

CPP = "src/dialect/VxLowering.cpp"
VX = "tests/optimizations/pass/a_copy_in_the_same_gpu_memory_is_a_device_copy.vx"
LOOP = "a_copy_in_the_memory_of_one_worker_keeps_the_values"
VXC = "target/release/vxc"
clean = open(CPP, encoding="utf-8").read()
fixture = open(VX, encoding="utf-8").read().splitlines()
GOOD = "    const bool peerHandoff = goingOut && srcTopology != 0;\n"
assert clean.count(GOOD) == 1
B1 = """    int32_t targetTopology = 0;
    if (auto a = op->getAttrOfType<IntegerAttr>("target_topology"))
      targetTopology = static_cast<int32_t>(a.getInt());
    const bool peerHandoff =
        goingOut && srcTopology != 0 && srcTopology != targetTopology;
"""
B2 = "    const bool peerHandoff = goingOut;\n"

groups, group = {}, None
for line in fixture:
    m = re.match(r"// CHECK-LABEL: .*@(\w+)\(", line)
    if m:
        group = m.group(1)
        groups[group] = [line]
    elif line.startswith("// CHECK") and group:
        groups[group].append(line)
names = list(groups)
END = {g: [groups[n][0]] for g, n in zip(names, names[1:])}
print({g: len(c) - 1 for g, c in groups.items()})
SAME = {"copy_in_declared_memory", "copy_in_builtin_memory", "async_copy_in_declared_memory"}
HOST = {"copy_from_the_cpu", "async_copy_from_the_cpu"}
assert set(groups) == SAME | HOST
MODES = {"flat": (["--action", "emit-llvm"], {"VX_NO_AST_FALLBACK": "1"}),
         "ast": (["--legacy-codegen", "--action", "emit-llvm"], {})}


def sh(cmd, **kw):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **kw)


def filecheck(text, checks):
    open("/tmp/checks.txt", "w").write("\n".join(checks) + "\n")
    p = sh(["FileCheck", "/tmp/checks.txt"], input=text)
    line = re.search(r"error: .*", p.stdout)
    return p.returncode == 0, line.group(0) if line else ""


def state(name, text, loop_must_pass):
    open(CPP, "w", encoding="utf-8").write(text)
    p = sh(["cargo", "build", "--release", "--workspace"])
    if p.returncode:
        print(p.stdout[-4000:])
        sys.exit(name + " did not build")
    got = {}
    for mode, (args, env) in MODES.items():
        r = subprocess.run([VXC, VX] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, env={**os.environ, **env})
        assert r.returncode == 0, r.stderr[-2000:]
        for g, lines in groups.items():
            for c in lines[1:]:
                ok, why = filecheck(r.stdout, [lines[0], c] + END.get(g, []))
                got[(mode, g, c)] = ok
                print(f"{name} | {mode} | {g} | {c[3:]} | {'pass' if ok else 'FAIL ' + why}")
    t = sh(["cargo", "test", "--release", "--workspace", "--test", "integration_test", LOOP])
    ran = re.search(r"test result: .*?(\d+) passed; (\d+) failed", t.stdout)
    assert ran and int(ran.group(1)) + int(ran.group(2)) == 1, t.stdout[-3000:]
    loop = ran.group(1) == "1"
    print(f"{name} | loopback | {'pass' if loop else 'FAIL'}")
    if not loop:
        print("\n".join(l for l in t.stdout.splitlines() if re.search(r"panicked|FATAL|did not complete|does not have", l)))
    f = sh(["cargo", "test", "--release", "--workspace", "--test", "integration_test", "test_optimizations"])
    named = VX.split("/")[-1] in f.stdout
    print(f"{name} | fixture harness | {re.findall('test result: .*', f.stdout)} | names the fixture: {named}")
    return got, loop, named


def main():
    bad = []
    try:
        got, loop, _ = state("CLEAN", clean, True)
        bad += [k for k, ok in got.items() if not ok] + ([] if loop else ["loop"])
        got, loop, named = state("BREAK 1 (old condition)", clean.replace(GOOD, B1), False)
        bad += [("b1",) + k for k, ok in got.items() if ok == (k[1] in SAME)]
        bad += ["b1 loop"] if loop else []
        got, loop, _ = state("BREAK 2 (no source test)", clean.replace(GOOD, B2), None)
        bad += [("b2",) + k for k, ok in got.items() if k[1] in HOST and ok]
    finally:
        open(CPP, "w", encoding="utf-8").write(clean)
    print("NOT AS EXPECTED:", bad)
    sys.exit(bool(bad))


main()
