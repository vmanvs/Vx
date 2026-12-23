"""Break src/arch.rs one change at a time and check which unit tests fail."""
import re
import subprocess
import sys

P = "src/arch.rs"
MOD = "\n#[cfg(test)]\nmod tests {\n"
clean = open(P, encoding="utf-8").read()

FASTER = "via_other_space_picks_faster_intermediate_relay"
STAGES = "via_other_space_stages_through_host_and_skips_self_edge"
NONE = "via_other_space_is_none_without_return_path"
TIE = "via_other_space_keeps_first_declared_relay_on_tie"
ADDS = "via_other_space_adds_first_hop_and_return_costs"
WEIGHTS = "via_other_space_adds_first_hop_and_return_weights"
PRICED = "via_other_space_prefers_priced_route_over_unpriced_route"

COST = "cost: first_cost.saturating_add(rest_key.cost),"
WEIGHT = "weight: edge_weight.saturating_add(rest_key.weight),"
SELF = "            if next == space {\n                continue;\n            }\n"
GUARD = "            if priced_only && priced.is_none() {\n                continue;\n            }\n"
LESS = "is_none_or(|(key, _)| total_key < *key)"

BREAKS = [
    ("4c leave out the first-hop weight", WEIGHT, "weight: rest_key.weight,", {ADDS, WEIGHTS}, "FAST_BACK"),
    ("4d leave out the return weight", WEIGHT, "weight: *edge_weight,", {ADDS, WEIGHTS}, "FAST_OUT"),
]


def run(text):
    open(P, "w", encoding="utf-8").write(text)
    p = subprocess.run(["cargo", "test", "--release", "--lib", "arch::tests"],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    open(P, "w", encoding="utf-8").write(clean)
    ran = re.search(r"test result: .*", p.stdout)
    if not ran:
        print(p.stdout[-6000:])
        return None, "DID NOT COMPILE", ""
    failed = set(re.findall(r"^test arch::tests::(\S+) \.\.\. FAILED", p.stdout, re.M))
    detail = "\n".join(re.findall(r"^(?:thread '.*panicked at .*|assertion .*| *left: .*| *right: .*)$", p.stdout, re.M))
    passed = sum(int(n) for n in re.findall(r"test result: .*? (\d+) passed", p.stdout))
    return failed, f"{passed} passed, {len(failed)} failed", detail


bad = 0
failed, result, _ = run(clean)
print(f"CLEAN | {result}")
if failed != set() or result != "78 passed, 0 failed":
    sys.exit("the clean file does not pass")

for name, old, new, want, relay in BREAKS:
    # The new function is the only place these lines may change.
    start = clean.index("    fn search_via_other_space(")
    end = clean.index("    /// One Dijkstra pass.")
    fn = clean[start:end]
    assert fn.count(old) == 1, (name, fn.count(old))
    failed, result, detail = run(clean[:start] + fn.replace(old, new) + clean[end:])
    ok = failed is not None and want <= failed
    left = re.search(r"thread 'arch::tests::" + WEIGHTS + r"'.*?^ *left: (.*?)$", detail, re.M | re.S)
    ok = ok and left is not None and relay in left.group(1)
    print(f"WEIGHTS TEST took {left and left.group(1)} | expected relay {relay}")
    bad += not ok
    print(f"BREAK {name} | {'caught' if ok else 'NOT CAUGHT'} | expected {sorted(want)} | failed {sorted(failed or [])} | {result}")
    print(detail, flush=True)

sys.exit(1 if bad else 0)
