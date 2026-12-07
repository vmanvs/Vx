"""Break src/hir/facts.rs in one way at a time. A unit test must fail each time."""
import re
import subprocess
import sys
from pathlib import Path

path = Path("src/hir/facts.rs")
good = path.read_text()
MIN = "self.indexed = self.indexed.min(self.list.len());"
pop, truncate = [m.start() for m in re.finditer(re.escape(MIN), good)]
CASES = {
    "pop keeps indexed": good[:pop] + good[pop + len(MIN):],
    "truncate keeps indexed": good[:truncate] + good[truncate + len(MIN):],
    "split_off keeps indexed": good.replace("self.indexed = self.indexed.min(at);", ""),
    "a changed fact adds no names": good.replace("(!changed).then_some(name)", "Some(name)"),
    "an unchanged fact leaves the map": good.replace(
        "self.add_to_map(slot, (!changed).then_some(name));",
        "if changed { self.add_to_map(slot, None); }",
    ),
    "old places stay": good.replace("slots.retain(|slot| *slot < self.indexed);", ""),
    "facts never go into the map": good.replace("if self.looks >=", "if false && self.looks >="),
    "new facts are not searched": good.replace("&mut self.list[self.indexed..]", "&mut self.list[..0]"),
    "no list for method calls": good.replace("None => about_any_name.push(slot),", "None => {}"),
}
missed = []
for case, text in CASES.items():
    assert text != good, case
    path.write_text(text)
    run = subprocess.run(
        ["cargo", "test", "-p", "vxc", "--lib", "--", "hir::facts"], capture_output=True, text=True
    )
    failed = re.findall(r"^test (\S+) \.\.\. FAILED", run.stdout, re.M)
    why = re.findall(r"panicked at .*\n(.*)", run.stdout)
    print(f"== {case}: {failed} {why}", flush=True)
    if not failed:
        missed.append(case)
        print(run.stdout[-1500:], run.stderr[-1500:])
path.write_text(good)
sys.exit(f"no test failed for: {missed}" if missed else 0)
