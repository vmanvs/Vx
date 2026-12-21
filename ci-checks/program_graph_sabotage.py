#!/usr/bin/env python3
"""Break each check of the program graph on its own, and show which check then fails.

First a control run: every fixture and the unit test must pass on the code as it is. Then each
sabotage changes one line, rebuilds, runs the one test that should catch it, and requires that
the test fails with the expected text in its output. The file is put back after each one.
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
NO_EDGES = FX + "program_graph_has_no_edges_for_code_it_cannot_follow.vx"
CALL = FX + "program_graph_follows_a_call_that_changes_a_tensor.vx"
BRANCHES = FX + "program_graph_joins_the_producers_of_two_branches.vx"
UNIT = "diagnostics_json::tests::program_graph_without_edges_says_why"

SABOTAGES = [
    ("a region write replaces the older producers", PG,
     "            for producer_may in buf.producers.values_mut() {\n"
     "                *producer_may = true;\n"
     "            }\n",
     "            buf.producers.clear();\n",
     LINKS, '{"from": 1, "to": 3, "buffer": "od"'),
    ("a loop lists no carried buffer", PG,
     "            self.carried(id, &frame.reads, end);\n",
     "            let _ = (id, end);\n",
     LOOP, '"carried": [{"from": 1, "to": 1'),
    ("code the graph cannot follow is not refused", PG,
     "        if self.refusal.is_none() {\n"
     "            self.refusal = Some(why.into());\n"
     "        }\n",
     "        let _: String = why.into();\n",
     NO_EDGES, '"edges": null'),
    ("a `&mut` argument is a certain read", PG,
     "        self.link(node, &changed, true);\n",
     "        self.link(node, &changed, false);\n",
     CALL, '{"from": 0, "to": 1, "buffer": "x", "space": "HBM", "buffer_bytes": 16, "may": true}'),
    ("a written `&mut` parameter has no param_out node", PG,
     "            if !self.state.buffers[&b].written {\n",
     "            if true || !self.state.buffers[&b].written {\n",
     # Without the param_out node, the spawn node is the last one, so its line loses the comma.
     CALL, 'program_graph_follows_a_call_that_changes_a_tensor.vx:22:16: error'),
    ("a region does not list the routes inside it", PG,
     "                            region.routes.push(index);\n",
     "                            let _ = index;\n",
     LINKS, '"route_indices": [2]'),
    ("a region does not read the buffers it uses", PG,
     "        self.link(node, &reads, false);\n"
     "        for (&b, &may) in &region.writes {\n",
     "        let _ = &reads;\n"
     "        for (&b, &may) in &region.writes {\n",
     LINKS, '{"from": 0, "to": 2, "buffer": "ad"'),
    ("a producer of only one branch is certain", PG,
     "            if !bb.producers.contains_key(node) {\n",
     "            if false && !bb.producers.contains_key(node) {\n",
     BRANCHES, '{"from": 1, "to": 2, "buffer": "x", "space": "HBM", "buffer_bytes": 16, "may": true}'),
    ("an `if` statement counts as a chosen value", PG,
     "            Statement::ExprStmt(e) => self.eval_discarded(&e.expr),\n",
     "            Statement::ExprStmt(e) => {\n"
     "                let _ = self.eval(&e.expr);\n"
     "            }\n",
     BRANCHES, 'CHECK-NEXT: "edges": ['),
    ("a route does not get its index", TR,
     "        t.route_index = Some(self.traffic.staging_routes.len());\n",
     "",
     LINKS, '"route_index": 0}'),
    ("a function with no placed tensor prints a graph", DJ,
     "        .filter(|g| !g.nodes.is_empty() || g.edges_absent_reason.is_some())\n",
     "        .filter(|_| true)\n",
     UNIT, '!out.contains("scalar_only")'),
    ("a function without edges prints an empty list", DJ,
     '        None => "null".to_string(),\n    };\n    let loops = g\n',
     '        None => "[]".to_string(),\n    };\n    let loops = g\n',
     UNIT, '\\"edges\\": null'),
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
    """For a unit test, the panic names the line of its `assert!`, not the text of it."""
    if target != UNIT:
        return expected
    lines = pathlib.Path(DJ).read_text().splitlines()
    at = next(i for i, l in enumerate(lines) if expected in l)
    while "assert!(" not in lines[at]:
        at -= 1
    return f"src/diagnostics_json.rs:{at + 1}:"


def main():
    targets = sorted({s[4] for s in SABOTAGES})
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
            rows.append((name, target, "NOT APPLIED: the line is not in the file once"))
            continue
        file.write_text(text.replace(old, new))
        try:
            if target != UNIT:
                build()
            rc, out = run_test(target)
        finally:
            file.write_text(text)
        if rc == 0:
            verdict = "NOT CAUGHT: the test passed"
        elif marker(target, expected) in out:
            verdict = "caught, by the expected check"
        else:
            verdict = "FAILED FOR ANOTHER REASON"
        rows.append((name, target, verdict))
        print(f"--- {name}\n{out[-2500:]}\n")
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
