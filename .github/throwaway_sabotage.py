"""Break the source memory of a transfer one change at a time and run each check alone."""
import os
import re
import subprocess
import sys

VX = "tests/middle_end/pass/a_transfer_names_the_memory_of_its_source.vx"
VXC = "target/release/vxc"
ARCH, GEN, TENSORS = "src/arch.rs", "src/codegen/generator.rs", "src/codegen/lower/tensors.rs"
UNIT = ["a_transfer_from_a_declared_device_names_its_memory",
        "a_transfer_from_a_built_in_device_names_the_device"]
clean = {p: open(p, encoding="utf-8").read() for p in (ARCH, GEN, TENSORS)}

# Print the result of each unit assertion, so that one failure does not hide the next.
probe = clean[ARCH]
for test in UNIT:
    start = probe.index("fn " + test)
    end = probe.index("\n    }\n", start)
    body = re.sub(r"assert_eq!\((.*), ([^,\n]*)\);",
                  lambda m: 'println!("UNIT {}: {{}}", ({}) == ({}));'.format(
                      re.sub(r'["{}]', "", m[1] + " == " + m[2]), m[1], m[2]),
                  probe[start:end])
    assert "assert" not in body
    probe = probe[:start] + body + probe[end:]
CUSTOM = "            Topology::Custom(..) => memory_space_dispatch_id(&space_of(p)),\n"
OTHER = "            top => topology_dispatch_id(top),\n"
BREAKS = [
    ("CLEAN", None, None, None),
    ("BREAK 1 (id of the device, as before)", ARCH, CUSTOM + OTHER, OTHER),
    ("BREAK 2 (legacy reads the guess of the parser)", TENSORS, "|p| gen.placement_space(p)", "|p| p.space.clone()"),
    ("BREAK 3 (legacy ignores a written memory)", GEN,
     "            syntax::Written::Space => p.space.clone(),\n",
     "            syntax::Written::Space => {\n"
     "                crate::arch::topology_default_space(&p.topology, &self.topologies)\n            }\n"),
    ("BREAK 4 (id of the memory for built-in devices too)", ARCH, CUSTOM + OTHER,
     "            _ => memory_space_dispatch_id(&space_of(p)),\n"),
    ("BREAK 5 (a tensor with no placement is on device 1)", ARCH,
     "t.placement().map_or(0, |p| match &p.topology {", "t.placement().map_or(1, |p| match &p.topology {"),
]
MODES = {"default": [], "-j 2": ["-j", "2"], "legacy": ["--legacy-codegen"]}

# The checks of each prefix as units: (function, its label, the check lines, the next label).
units, captures = {"CHECK": [], "LLVM": []}, []
for prefix in units:
    lines = [l for l in open(VX, encoding="utf-8").read().splitlines() if re.match(rf"// {prefix}(-LABEL|-NOT|-SAME)?:", l)]
    labels = [i for i, l in enumerate(lines) if "-LABEL" in l]
    for n, i in enumerate(labels):
        after = labels[n + 1] if n + 1 < len(labels) else len(lines)
        name = re.search(r"@(\w+)", lines[i])[1]
        body, held = lines[i + 1:after], []
        nxt = [lines[after]] if after < len(lines) else []
        for l, following in zip(body, body[1:] + [""]):
            held.append(l)
            # The checks around a NOT line only mean something together.
            if "-NOT" not in l and "-NOT" not in following:
                units[prefix].append((name, lines[i], held, nxt))
                held = []
        if held:
            units[prefix].append((name, lines[i], held, nxt))
        if name == "to_each_memory":
            captures = [lines[i]] + body
print({p: len(u) for p, u in units.items()})


def sh(cmd, **kw):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **kw)


def filecheck(text, checks, prefix):
    open("/tmp/checks.txt", "w").write("\n".join(checks) + "\n")
    p = sh(["FileCheck", "/tmp/checks.txt", "--check-prefix=" + prefix], input=text)
    line = re.search(r"error: .*", p.stdout)
    return p.returncode == 0, line.group(0) if line else ""


def state(name, path, old, new):
    text = dict(clean)
    text[ARCH] = probe
    if path:
        assert text[path].count(old) == 1, (name, text[path].count(old))
        text[path] = text[path].replace(old, new)
    for p, t in text.items():
        open(p, "w", encoding="utf-8").write(t)
    p = sh(["cargo", "build", "--release", "--bin", "vxc"])
    if p.returncode:
        print(p.stdout[-4000:])
        sys.exit(name + " did not build")
    got = {}
    for mode, args in MODES.items():
        for prefix, action in (("CHECK", "emit-mlir"), ("LLVM", "emit-llvm")):
            r = subprocess.run([VXC, VX] + args + ["--action", action], stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, env={**os.environ, "VX_NO_AST_FALLBACK": "1"})
            assert r.returncode == 0, r.stderr[-2000:]
            assert mode != "-j 2" or "emitted module with -j 2" in r.stderr, r.stderr[-2000:]
            for fn, label, checks, nxt in units[prefix]:
                before = captures if prefix == "CHECK" and fn != "to_each_memory" else []
                ok, why = filecheck(r.stdout, before + [label] + checks + nxt, prefix)
                got[(mode, prefix, fn, checks[-1])] = ok
                print(f"{name} | {mode} | {fn} | {' + '.join(c[3:] for c in checks)} | {'pass' if ok else 'FAIL ' + why}")
            whole = sh(["FileCheck", VX, "--check-prefix=" + prefix], input=r.stdout).returncode == 0
            print(f"{name} | {mode} | {prefix} | the RUN line: {'pass' if whole else 'FAIL'}")
            got[(mode, prefix, "RUN", "")] = whole
    t = sh(["cargo", "test", "--release", "--lib", "a_transfer_from_a_", "--", "--nocapture", "--test-threads=1"])
    found = re.findall(r"UNIT (.*): (true|false)", t.stdout)
    assert len(found) == probe.count('println!("UNIT '), t.stdout[-3000:]
    for check, ok in found:
        got[("unit", check)] = ok == "true"
        print(f"{name} | unit | {check} | {'pass' if ok == 'true' else 'FAIL'}")
    return got


def main():
    results = {}
    try:
        for b in BREAKS:
            results[b[0]] = state(*b)
    finally:
        for p, t in clean.items():
            open(p, "w", encoding="utf-8").write(t)
    names = [b[0] for b in BREAKS]
    bad = [("clean", k) for k, ok in results["CLEAN"].items() if not ok]
    fails = {n: {k for k, ok in results[n].items() if not ok} for n in names}
    for n in names:
        print(f"SUMMARY {n}: {len(fails[n])} of {len(results[n])} checks failed")
    never = [k for k in results["CLEAN"] if not any(k in fails[n] for n in names[1:])]
    for k in never:
        print("NEVER FAILED:", k)
        # The checks of `to_each_memory` only read the two numbers.
        if k[2:3] != ("to_each_memory",):
            bad.append(("never", k))
    b1, b2, b3, b4, b5 = (fails[n] for n in names[1:])
    for mode in MODES:
        for prefix in units:
            if (mode, prefix, "RUN", "") not in b1:
                bad.append(("break 1", mode, prefix))
    # Each legacy check but the written memory fails in break 2, and only that one in break 3.
    legacy = {k for k in results["CLEAN"] if k[0] == "legacy" and k[2] != "to_each_memory"}
    near = {k for k in legacy if k[2] == "from_near_memory"} | {("legacy", "CHECK", "RUN", "")}
    if b2 != legacy - {k for k in legacy if k[2] == "from_near_memory"}:
        bad.append(("break 2", b2 ^ legacy))
    if b3 != near:
        bad.append(("break 3", b3 ^ near))
    if len(b4) != 1 or "501" not in next(iter(b4))[1]:
        bad.append(("break 4", b4))
    if len(b5) != 1 or "make_tensor" not in next(iter(b5))[1]:
        bad.append(("break 5", b5))
    print("NOT AS EXPECTED:", bad)
    sys.exit(bool(bad))


main()
