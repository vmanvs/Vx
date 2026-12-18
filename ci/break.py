import sys
kind, path = sys.argv[1:]
src = open(path).read()

def change(old, new):
    global src
    assert src.count(old) == 1, (src.count(old), old)
    src = src.replace(old, new)

if kind.startswith("no-interrupt"):
    change("        if self.is_polling() {\n            self.interrupt();\n        }\n", "")
if kind.endswith("no-wait-for-a-sleeper"):
    change(" == 1 && sched.sleepers() == 1\n", " == 1\n")
if kind == "hook-stores-minus-1":
    change(".store(words.len() as i64, Ordering::SeqCst);", ".store(-1, Ordering::SeqCst);")
open(path, "w").write(src)
