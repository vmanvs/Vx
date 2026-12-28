"""Run each RUN line of the new tests, and show what fails."""
import re, subprocess
FILES = ["tests/middle_end/pass/a_type_inside_an_expression_names_its_memory.vx",
         "tests/backend/pass/a_struct_as_a_type_argument_and_in_a_cast.vx",
         "tests/backend/pass/mlir_block_returns_t_with_a_struct_named_t.vx",
         "tests/backend/pass/mlir_block_returns_a_type_parameter.vx"]
def sh(cmd):
    p = subprocess.run(["bash", "-c", 'export PATH="$PWD/target/release:$PATH"; ' + cmd],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    return p.returncode, p.stdout
FN = re.compile(r"(?ms)^fn (send_\w+)\(.*?^}\n")
for f in FILES:
    text = open(f).read()
    lines = re.findall(r"^// RUN: (.*)$", text, re.M) or [f"vxc %s {m} 2>&1 | grep -qx 42" for m in ["", "-j 2", "--legacy-codegen"]]
    todo = [("whole file", f, lines)]
    # FileCheck stops at its first error, so check each function on its own too.
    names = [m.group(1) for m in FN.finditer(text)]
    for n in names:
        t = FN.sub(lambda m: m.group(0) if m.group(1) == n else "", text)
        t = re.sub(r"(?m)^  (send_\w+)\(.*\);\n", lambda m: m.group(0) if m.group(1) == n else "", t)
        out, keep = [], True
        for l in t.split("\n"):
            m = re.match(r"// CHECK-LABEL: func.func @(\w+)\(", l)
            if m: keep = m.group(1) in (n, "transfer_to_gpu_1")
            if l.startswith("// CHECK") and not keep: continue
            out.append(l)
        p = f"/tmp/{n}.vx"; open(p, "w").write("\n".join(out)); todo.append((n, p, lines))
    for what, path, ls in todo:
        for line in ls:
            mode = "-j 2" if "-j 2" in line else "legacy" if "--legacy" in line else "default"
            rc, o = sh(line.replace("%s", path))
            print(f"{'PASS' if rc == 0 else 'FAIL'} | {f.split('/')[-1]} | {what} | {mode}")
            if rc and (what != "whole file" or not names):
                rc2, o2 = sh(line.split("|")[0].replace("2>/dev/null", "2>&1").replace("%s", path))
                keep = [x for x in o.splitlines() if x.strip()][:14] + [x for x in o2.splitlines() if re.search(r"Error|error|panicked", x)][:5]
                print("\n".join("      " + x[:260] for x in keep))
