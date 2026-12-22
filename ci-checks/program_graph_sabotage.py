#!/usr/bin/env python3
"""Break each check of the program graph on its own, and show which check then fails.

First a control run: every fixture and the unit test must pass on the code as it is. Then each
sabotage changes one place, rebuilds, runs the one test that should catch it, and requires that
the test fails at the expected check. The file is put back after each one.

The expected check of a fixture is a CHECK line, given by its text and which match of the text
it is. FileCheck names the line number of the CHECK that failed, so the script compares that.
"""
import pathlib
import subprocess
import sys

PG = "src/hir/check/program_graph.rs"
DJ = "src/diagnostics_json.rs"
TR = "src/hir/check/transfer.rs"
FX = "tests/frontend/pass/"
LINKS = FX + "program_graph_links_a_transfer_to_the_region_that_reads_it.vx"
LOOP = FX + "program_graph_lists_the_buffer_a_loop_carries.vx"
PASSES = FX + "program_graph_carries_only_what_a_later_pass_reads.vx"
NO_EDGES = FX + "program_graph_has_no_edges_for_code_it_cannot_follow.vx"
CALL = FX + "program_graph_follows_a_call_that_changes_a_tensor.vx"
GIVES = FX + "program_graph_follows_what_a_call_gives_back.vx"
BRANCHES = FX + "program_graph_joins_the_producers_of_two_branches.vx"
MAY = FX + "program_graph_marks_may_only_for_an_uncertain_producer.vx"
VIEWS = FX + "program_graph_follows_views_and_handles_in_a_region.vx"
REGION_CALL = FX + "program_graph_follows_a_call_in_a_region_that_changes_a_tensor.vx"
UNIT = "diagnostics_json::tests::program_graph_without_edges_says_why"

EDGES_OF_PING_PONG = '{"from": 1, "to": 3, "buffer": "next"'

# (name, file, old text, new text, test, expected check)
# The expected check is (text, n): the n-th CHECK line (from 1) of the fixture that holds the
# text. For the unit test it is the text of an `assert!`.
SABOTAGES = [
    ("a region write replaces the older producers", PG,
     "            for producer in buf.producers.values_mut() {\n"
     "                producer.may = true;\n"
     "            }\n",
     "            buf.producers.clear();\n",
     LINKS, ('{"from": 1, "to": 3, "buffer": "od"', 1)),
    ("a loop lists no carried buffer", PG,
     "                    found.entry((from, to, key)).or_insert(edge);\n",
     "                    let _ = (found, edge, key);\n",
     LOOP, ('"carried": [{"from": 1, "to": 1', 1)),
    ("code the graph cannot follow is not refused", PG,
     "        if self.refusal.is_none() {\n"
     "            self.refusal = Some(why.into());\n"
     "        }\n",
     "        let _: String = why.into();\n",
     NO_EDGES, ('"edges": null', 1)),
    ("a `&mut` argument is a certain read", PG,
     "        self.link(node, &changed, true);\n",
     "        self.link(node, &changed, false);\n",
     CALL, ('{"from": 0, "to": 1, "buffer": "x", "space": "HBM", "buffer_bytes": 16, "may": true}', 1)),
    ("a written `&mut` parameter has no param_out node", PG,
     "            if !self.state.buffers[&b].written {\n",
     "            if true || !self.state.buffers[&b].written {\n",
     # Without the param_out node, the spawn node is the last one, so its line loses the comma.
     CALL, ('{"id": 1, "kind": "spawn"', 1)),
    ("a region does not list the routes inside it", PG,
     "                            region.routes.push(index);\n",
     "                            let _ = index;\n",
     LINKS, ('"route_indices": [2]', 1)),
    ("a region does not read the buffers it uses", PG,
     "        self.link(node, &reads, false);\n"
     "        for (&b, &may) in &region.writes {\n",
     "        let _ = &reads;\n"
     "        for (&b, &may) in &region.writes {\n",
     LINKS, ('{"from": 0, "to": 2, "buffer": "ad"', 1)),
    ("a producer of only one branch is certain", PG,
     "        if !b.producers.contains_key(node) {\n",
     "        if false && !b.producers.contains_key(node) {\n",
     BRANCHES, ('{"from": 1, "to": 2, "buffer": "x", "space": "HBM", "buffer_bytes": 16, "may": true}', 1)),
    ("an `if` statement counts as a chosen value", PG,
     "            Statement::ExprStmt(e) => self.eval_discarded(&e.expr),\n",
     "            Statement::ExprStmt(e) => {\n"
     "                let _ = self.eval(&e.expr);\n"
     "            }\n",
     BRANCHES, ('CHECK-NEXT: "edges": [', 1)),
    ("a route does not get its index", TR,
     "        t.route_index = Some(self.traffic.staging_routes.len());\n",
     "",
     LINKS, ('"route_index": 0}', 1)),
    ("a function with no placed tensor prints a graph", DJ,
     "        .filter(|g| !g.nodes.is_empty() || g.edges_absent_reason.is_some())\n",
     "        .filter(|_| true)\n",
     UNIT, '!out.contains("scalar_only")'),
    ("a function without edges prints an empty list", DJ,
     '        None => "null".to_string(),\n    };\n    let loops = g\n',
     '        None => "[]".to_string(),\n    };\n    let loops = g\n',
     UNIT, '\\"edges\\": null'),
    # The checks below are new.
    ("a buffer that a pass makes counts as one from an earlier pass", PG,
     "        (self.buffer_mut(b).producers).insert(node, Producer { may: false, pass });\n",
     "        let _ = pass;\n"
     "        (self.buffer_mut(b).producers).insert(node, Producer { may: false, pass: 0 });\n",
     PASSES, ('"trip_count": 4, "line": {{[0-9]+}}, "column": {{[0-9]+}}, "carried": []}', 1)),
    ("a carried read must come before its producer in the loop body", PG,
     "            (pass < start && self.in_loop(from, f.id) && self.in_loop(to, f.id)).then_some(f.id)\n",
     "            (pass < start && from >= to && self.in_loop(from, f.id) && self.in_loop(to, f.id))\n"
     "                .then_some(f.id)\n",
     PASSES, (EDGES_OF_PING_PONG, 1)),
    ("the state after a loop is the end of its first pass", PG,
     "            (Some(_), true) => breaks.into_iter().chain(later_end).collect(),\n",
     "            (Some(_), true) => {\n"
     "                let _ = later_end;\n"
     "                breaks.into_iter().chain(pass_end).collect()\n"
     "            }\n",
     PASSES, ('{"from": 2, "to": 3, "buffer": "next"', 1)),
    ("a path that read a parameter differs from one that did not", PG,
     "            self.normalize(s);\n",
     "            let _ = &s;\n",
     MAY, ('{"from": 0, "to": 2, "buffer": "x", "space": "HBM", "buffer_bytes": 16, "may": false}', 1)),
    ("a variable that may name two buffers reads each one for certain", PG,
     "                    Some(bufs) => Value {\n"
     "                        reads: bufs.iter().map(|&b| (Some(l), b, bufs.len() > 1)).collect(),\n",
     "                    Some(bufs) => Value {\n"
     "                        reads: bufs.iter().map(|&b| (Some(l), b, false)).collect(),\n",
     MAY, ('{"from": 0, "to": 2, "buffer": "x", "space": "HBM", "buffer_bytes": 16, "may": true}', 1)),
    ("a call does not give the placed tensor it returns", PG,
     "            CallResult::Placed { placed, .. } => Some(Some(placed)),\n",
     "            CallResult::Placed { .. } => None,\n",
     GIVES, ('{"id": 0, "kind": "call"', 1)),
    ("a call that returns a scalar counts as a new placed value", PG,
     "            Some(None) => Value::default(),\n",
     "            Some(None) => Value {\n"
     "                reads: Vec::new(),\n"
     "                made_by: Some(node),\n"
     "            },\n",
     GIVES, ('CHECK-NEXT: "edges": [', 1)),
    ("a `transfer` inside host code the graph does not follow is not refused", PG,
     "            Expr::Transfer(_) | Expr::SpawnOn(_) => found = true,\n",
     "            Expr::SpawnOn(_) => found = true,\n",
     NO_EDGES, ('"function": "transfer_into_a_field"', 1)),
    ("a call that returns a placed tensor inside host code is not refused", PG,
     "                found |= matches!(self.call_result(c), CallResult::Placed { .. });\n",
     "                let _ = c;\n",
     NO_EDGES, ('"function": "call_into_a_field"', 1)),
    ("a call through a reference in a region does not write its `&mut` argument", PG,
     "                self.region_expr(&c.callee, region);\n"
     "                self.region_call_args(&c.args, region);\n",
     "                self.region_expr(&c.callee, region);\n"
     "                for a in &c.args {\n"
     "                    self.region_expr(a, region);\n"
     "                }\n",
     REGION_CALL, ('{"from": 0, "to": 2, "buffer": "x", "space": "HBM", "buffer_bytes": 16, "may": true}', 1)),
    ("handing a tensor out of a region reads it", PG,
     "        if let (Some(r), None) = (&s.ret, &handle) {\n",
     "        if let Some(r) = &s.ret {\n",
     VIEWS, ('{"from": 0, "to": 2, "buffer": "a"', 1)),
    ("the index of a view is part of the view", PG,
     "            Expr::IndexAccess(ix) => {\n"
     "                self.region_expr(&ix.index, region);\n"
     "                self.view_owners(&ix.base, region)\n"
     "            }\n",
     "            Expr::IndexAccess(ix) => {\n"
     "                let index = self.view_owners(&ix.index, region);\n"
     "                let base = self.view_owners(&ix.base, region);\n"
     "                index.zip(base).map(|(mut a, b)| {\n"
     "                    a.extend(b);\n"
     "                    a\n"
     "                })\n"
     "            }\n",
     VIEWS, ('{"from": 1, "to": 2, "buffer": "k"', 1)),
    ("an edge keeps the empty name of a buffer that a variable names later", PG,
     "            if *eb == key && e.buffer.is_empty() {\n",
     "            if false && *eb == key && e.buffer.is_empty() {\n",
     GIVES, ('{"from": 5, "to": 6, "buffer": "_back"', 1)),
    ("a concrete call returning `&mut` to a placed tensor is not refused", PG,
     "            Some(Some(placed)) if placed.mut_ref => {\n",
     "            Some(Some(placed)) if false && placed.mut_ref => {\n",
     NO_EDGES, ('"edges": null', 4)),
    ("a generic call returning `&mut` to a placed tensor is not refused", PG,
     "        } else if let Some(node) = v.made_by {\n"
     "            if placed.mut_ref {\n",
     "        } else if let Some(node) = v.made_by {\n"
     "            if false && placed.mut_ref {\n",
     NO_EDGES, ('"edges": null', 5)),
]


def sh(cmd):
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def build():
    rc, out = sh("cargo build --bin vxc 2>&1")
    if rc != 0:
        print(out[-6000:])
        sys.exit("the build failed")


def run_test(target):
    if target == UNIT:
        return sh(f"cargo test --lib {UNIT} 2>&1")
    return sh(f"target/debug/vxc {target} --action emit-mlir -o /dev/null --diagnostics-json "
              f"2>/dev/null | FileCheck {target} 2>&1")


def marker(target, expected):
    """The text that the failure output must hold: the place of the expected check."""
    if target == UNIT:
        # The panic names the line of the `assert!`, not its text.
        lines = pathlib.Path(DJ).read_text().splitlines()
        at = next(i for i, l in enumerate(lines) if expected in l)
        while "assert!(" not in lines[at]:
            at -= 1
        return f"src/diagnostics_json.rs:{at + 1}:"
    text, n = expected
    lines = pathlib.Path(target).read_text().splitlines()
    found = [i for i, l in enumerate(lines) if l.startswith("// CHECK") and text in l]
    if len(found) < n:
        sys.exit(f"the expected check {text!r} is not in {target} {n} times")
    return f"{pathlib.Path(target).name}:{found[n - 1] + 1}:"


def main():
    targets = sorted({s[4] for s in SABOTAGES})
    for name, _, _, _, target, expected in SABOTAGES:
        marker(target, expected)
    build()
    for t in targets:
        rc, out = run_test(t)
        print(f"control: {t}: {'pass' if rc == 0 else 'FAIL'}")
        if rc != 0:
            print(out[-6000:])
            sys.exit("a control run failed, so no sabotage can mean anything")
    rows = []
    for name, path, old, new, target, expected in SABOTAGES:
        file = pathlib.Path(path)
        text = file.read_text()
        if text.count(old) != 1:
            rows.append((name, target, "NOT APPLIED: the text is not in the file once"))
            continue
        file.write_text(text.replace(old, new))
        try:
            if target != UNIT:
                build()
            rc, out = run_test(target)
        finally:
            file.write_text(text)
        want = marker(target, expected)
        if rc == 0:
            verdict = "NOT CAUGHT: the test passed"
        elif want in out:
            verdict = "caught, by the expected check"
        else:
            verdict = "FAILED FOR ANOTHER REASON"
        rows.append((name, target, verdict))
        print(f"--- {name} (expected {want})\n{out[-2500:]}\n")
    build()
    print("| sabotage | test | result |")
    print("|---|---|---|")
    for name, target, verdict in rows:
        print(f"| {name} | {pathlib.Path(target).name} | {verdict} |")
    ok = all(v == "caught, by the expected check" for _, _, v in rows)
    print("RESULT sabotage " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
