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
PRICED = "via_other_space_prefers_priced_route_over_unpriced_route"

COST = "cost: first_cost.saturating_add(rest_key.cost),"
WEIGHT = "weight: edge_weight.saturating_add(rest_key.weight),"
SELF = "            if next == space {\n                continue;\n            }\n"
GUARD = "            if priced_only && priced.is_none() {\n                continue;\n            }\n"
LESS = "is_none_or(|(key, _)| total_key < *key)"

BREAKS = [
    ("1 compare by weight only", COST, "cost: 0,", {FASTER}),
    ("2 follow a self-edge on the first hop", SELF, "", {STAGES, NONE}),
    ("3 the last tie wins", LESS, LESS.replace("<", "<="), {TIE}),
    ("4a leave out the first-hop cost", COST, "cost: rest_key.cost,", {ADDS}),
    ("4b leave out the return cost", COST, "cost: first_cost,", {ADDS}),
    ("4c leave out the first-hop weight", WEIGHT, "weight: rest_key.weight,", {ADDS}),
    ("4d leave out the return weight", WEIGHT, "weight: *edge_weight,", {ADDS}),
    ("5 accept a first hop with no bandwidth", GUARD, "", {PRICED}),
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
    return failed, ran.group(0), detail


bad = 0
failed, result, _ = run(clean)
print(f"CLEAN | {result}")
if failed != set():
    sys.exit("the clean file does not pass")

for name, old, new, want in BREAKS:
    # The new function is the only place these lines may change.
    start = clean.index("    fn search_via_other_space(")
    end = clean.index("    /// One Dijkstra pass.")
    fn = clean[start:end]
    assert fn.count(old) == 1, (name, fn.count(old))
    failed, result, detail = run(clean[:start] + fn.replace(old, new) + clean[end:])
    ok = failed is not None and want <= failed
    bad += not ok
    print(f"BREAK {name} | {'caught' if ok else 'NOT CAUGHT'} | expected {sorted(want)} | failed {sorted(failed or [])} | {result}")
    print(detail, flush=True)

# For information: the new tests against the code before this change.
base = open(sys.argv[1], encoding="utf-8").read()
assert base.count(MOD) == 1 and clean.count(MOD) == 1
failed, result, detail = run(base.split(MOD)[0] + MOD + clean.split(MOD)[1])
print(f"OLD CODE, NEW TESTS (information only) | failed {sorted(failed or [])} | {result}")
print(detail)
sys.exit(1 if bad else 0)
