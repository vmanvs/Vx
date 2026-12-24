"""Corrupt the bytes of a remote copy and check that the worker test compares values."""
import re
import subprocess
import sys

P = "runtime/vx_remote_routing.h"
LOOP = "a_copy_in_the_memory_of_one_worker_keeps_the_values"
MARK = "  /* And write it wherever the destination is. */\n"
clean = open(P, encoding="utf-8").read()
assert clean.count(MARK) == 1


def run(name, text):
    open(P, "w", encoding="utf-8").write(text)
    t = subprocess.run(["cargo", "test", "--release", "--workspace", "--test", "integration_test", LOOP],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    ran = re.search(r"test result: .*?(\d+) passed; (\d+) failed", t.stdout)
    assert ran and int(ran.group(1)) + int(ran.group(2)) == 1, t.stdout[-3000:]
    print(name, "|", ran.group(0))
    print("\n".join(l for l in t.stdout.splitlines()
                    if re.search(r"panicked|did not complete|does not have|^copy:|FATAL", l)))
    return ran.group(1) == "1", t.stdout


try:
    ok, _ = run("CLEAN", clean)
    bad, out = run("BREAK 3 (the copied bytes become 0)", clean.replace(MARK, "  memset(transit, 0, bytes);\n" + MARK))
finally:
    open(P, "w", encoding="utf-8").write(clean)
sys.exit(not (ok and not bad and "does not have the values" in out and "copy: 0 0 0 0" in out))
