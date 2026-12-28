"""Undo one part of the fix, or all of it (`baseline`). Each part must match exactly once."""
import sys
ARCH, MEM, ENV, PARSER = "src/arch.rs", "src/hir/memory.rs", "src/hir/env.rs", "src/parser/decl.rs"
EARLY = (MEM, "            if bw.bytes == 0 {\n                return None;\n            }\n            terms.push(", "            terms.push(")
MIXED = (MEM, "hop_cost(bytes, *bw)? as u128;\n                    cycles", "bytes.div_ceil(bw.bytes) as u128;\n                    cycles")
HOP = (MEM, "    if bw.bytes == 0 {\n        return None;\n    }\n    match bw.per {", "    match bw.per {")
PARSE = (PARSER, "            if bytes == 0 {\n", "            if false {\n")
RATE = (ARCH, "if bw.bytes > 0 && current.is_none_or(|&cur| is_faster_rate(bw, cur)) {", "if current.is_none_or(|&cur| is_faster_rate(bw, cur) || true) {")
DECLARED = (ARCH, "self.edge_declared.get(&key).map_or(c, |&cur| cur.min(c));", "self.edge_declared.get(&key).map_or(c, |_| c);")
DERIVED = (ARCH, "self.route_cost.get(&key).map_or(a, |&c| c.min(a));", "self.route_cost.get(&key).map_or(a, |_| a);")
SORT = (ENV, "            decls.sort_by(|a, b| a.name.as_ref().cmp(b.name.as_ref()));\n", "            decls.reserve(0);\n")
CASES = {
    "clean": [],
    "baseline": [MIXED, HOP, PARSE, RATE, DECLARED, DERIVED, SORT],
    "parser_zero": [PARSE],
    "hop_cost_zero": [HOP],
    "mixed_cycles": [MIXED],
    "mixed_cycles_and_early_return": [MIXED, EARLY],
    "faster_rate": [RATE],
    "rate_units": [(ARCH, "(RatePer::Cycle, RatePer::Second) => false,", "(RatePer::Cycle, RatePer::Second) => true,")],
    "rate_zero_skip": [(ARCH, "if bw.bytes > 0 && current", "if current")],
    "declared_min": [DECLARED],
    "derived_min": [DERIVED],
    "topology_sort": [SORT],
}
for path, new, old in CASES[sys.argv[1]]:
    s = open(path).read(); assert s.count(new) == 1, (path, new, s.count(new))
    open(path, "w").write(s.replace(new, old))
