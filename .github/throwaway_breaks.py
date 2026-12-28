"""Undo one part of the change. The text must match exactly once."""
import sys
ARCH, UNITS, PARSER = "src/arch.rs", "src/units.rs", "src/parser/decl.rs"
TRANSFER, TOPOLOGY = "src/hir/check/transfer.rs", "src/hir/decl_check/topology.rs"
CASES = {
    "clean": None,
    "microsecond_factor": (UNITS, "TimeUnit::Us => 1_000_000,", "TimeUnit::Us => 1_000,"),
    "parser_unitless": (PARSER, "crate::arch::EdgeCost::Fixed(_) => Some(\n", "crate::arch::EdgeCost::Fixed(u32::MAX) => Some(\n"),
    "parser_cycles": (PARSER, "if bw.per == crate::syntax::RatePer::Cycle =>", "if bw.per == crate::syntax::RatePer::Cycle && bw.bytes == 0 =>"),
    "parser_duplicate": (PARSER, "_ if latency_ps.is_some() => {", "_ if latency_ps == Some(7) => {"),
    "parser_comma_hint": (PARSER, '                "latency" => {\n                    return', '                "latency_" => {\n                    return'),
    "e6047_cycles": (TOPOLOGY, "Some(crate::syntax::RatePer::Second) => continue,", "Some(_) => continue,\n#[allow(unreachable_patterns)]"),
    "e6047_no_cost": (TOPOLOGY, "Some(crate::syntax::RatePer::Second) => continue,", "Some(crate::syntax::RatePer::Second) | None => continue,"),
    "e6047_latency_of_zero": (TOPOLOGY, "if edge.latency_ps.is_none() {", "if edge.latency_ps.unwrap_or(0) == 0 {"),
    "link_latency": (TRANSFER, "(rate, latency, CostSource::LinkRate)", "(rate, latency * 0, CostSource::LinkRate)"),
    "shared_latency": (TRANSFER, "(no_copy, latency, CostSource::Shared)", "(no_copy, latency * 0, CostSource::Shared)"),
    "derived_latency": (TRANSFER, "(derived, latency, CostSource::Containment)", "(derived, latency * 0, CostSource::Containment)"),
    "edge_on_the_path": (TRANSFER, "graph.derived_edge_latency_ps(from, to)", "{ let _ = (from, to); graph.derived_edge_latency_ps(source, target) }"),
    "equal_rate_tie": (ARCH, "(bw == cur && latency < cur_latency)", "(bw == cur && latency < cur_latency && false)"),
    "lowest_latency": (ARCH, "*best = (*best).min(latency);", "*best = latency;"),
    "no_time_added_to_cycles": (TRANSFER, "if cost.per == RatePer::Second {", "if cost.per == RatePer::Second || cost.per == RatePer::Cycle {"),
}
if CASES[sys.argv[1]]:
    path, new, old = CASES[sys.argv[1]]
    s = open(path, encoding="utf-8").read(); assert s.count(new) == 1, (path, new, s.count(new))
    open(path, "w", encoding="utf-8").write(s.replace(new, old))
