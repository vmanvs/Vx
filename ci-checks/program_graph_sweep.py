#!/usr/bin/env python3
"""Compile every test program with --diagnostics-json and check the program graph.

Fails when the compiler panics in the program graph code, when a record is not valid JSON, or
when a graph breaks one of its rules: ids in order, edges going forward, `edges` null exactly
when a reason is given, and indices that name real records.
"""
import collections
import concurrent.futures
import glob
import json
import re
import subprocess
import sys

KEEP = {"`spawn`", "`transfer`", "`if`", "`match`", "`assert`", "`routes`", "`spawn_regions`", "`mut`"}
OURS = ("program_graph.rs", "diagnostics_json.rs", "report.rs")


def compile_one(path):
    try:
        p = subprocess.run(
            ["target/release/vxc", path, "--action", "emit-mlir", "-o", "/dev/null",
             "--diagnostics-json", "-"],
            capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return path, None, "", "timeout"
    return path, p.returncode, p.stdout, p.stderr


def record_of(stdout):
    at = stdout.find('{\n  "schema"')
    if at < 0:
        return None
    rec, _ = json.JSONDecoder().raw_decode(stdout[at:])
    return rec


def main():
    files = sorted(glob.glob("tests/frontend/**/*.vx", recursive=True)
                   + glob.glob("tests/optimizations/**/*.vx", recursive=True)
                   + glob.glob("tests/backend/**/*.vx", recursive=True))
    problems = []
    other_panics = []
    reasons = collections.Counter()
    examples = {}
    stats = collections.Counter()
    kinds = collections.Counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for path, rc, out, err in pool.map(compile_one, files):
            stats["files"] += 1
            if err == "timeout":
                stats["timeouts"] += 1
                continue
            if "panicked at" in err:
                line = next(l for l in err.splitlines() if "panicked at" in l)
                if any(o in err for o in OURS):
                    problems.append(f"{path}: panic in the new code: {line}")
                else:
                    other_panics.append(f"{path}: {line}")
                continue
            try:
                rec = record_of(out)
            except json.JSONDecodeError as e:
                problems.append(f"{path}: the record is not valid JSON: {e}")
                continue
            if rec is None:
                stats["no record"] += 1
                continue
            stats["records"] += 1
            if rc != 0:
                stats["records of a compile that failed"] += 1
            graphs = rec.get("program_graph")
            if graphs is None:
                problems.append(f"{path}: the record has no program_graph")
                continue
            routes = rec["routes"]
            regions = rec["spawn_regions"]
            seen_routes = collections.Counter()
            for g in graphs:
                stats["graphs"] += 1
                fn = g["function"]
                for i, n in enumerate(g["nodes"]):
                    kinds[n["kind"]] += 1
                    if n["id"] != i:
                        problems.append(f"{path}: {fn}: node {i} has id {n['id']}")
                    if "route_index" in n:
                        seen_routes[n["route_index"]] += 1
                        if n["route_index"] >= len(routes):
                            problems.append(f"{path}: {fn}: route_index out of range")
                    for r in n.get("route_indices", []):
                        seen_routes[r] += 1
                        if r >= len(routes):
                            problems.append(f"{path}: {fn}: route_indices out of range")
                    if "spawn_region_index" in n:
                        r = n["spawn_region_index"]
                        if r >= len(regions) or regions[r]["function"] != fn:
                            problems.append(f"{path}: {fn}: bad spawn_region_index {r}")
                if (g["edges"] is None) != (g["edges_absent_reason"] is not None):
                    problems.append(f"{path}: {fn}: edges and edges_absent_reason disagree")
                if g["edges"] is None:
                    stats["graphs without edges"] += 1
                    why = re.sub(r"`[A-Za-z_][A-Za-z_0-9]*`", lambda m: m.group(0) if m.group(0) in KEEP else "`NAME`", g["edges_absent_reason"])
                    why = re.sub(r"[0-9]+", "N", why)
                    if rc != 0:
                        why = "[the compile failed] " + why
                    reasons[why] += 1
                    examples.setdefault(why, f"{path}: {fn}")
                    if any(l["carried"] for l in g["loops"]):
                        problems.append(f"{path}: {fn}: carried edges without edges")
                else:
                    stats["graphs with edges"] += 1
                    stats["edges"] += len(g["edges"])
                    for e in g["edges"]:
                        if not e["from"] < e["to"] < len(g["nodes"]):
                            problems.append(f"{path}: {fn}: edge {e['from']} -> {e['to']}")
                for l in g["loops"]:
                    stats["carried"] += len(l["carried"])
            twice = [r for r, c in seen_routes.items() if c > 1]
            if twice:
                problems.append(f"{path}: routes named by two nodes: {twice}")
            stats["routes"] += len(routes)
            stats["routes named by a node"] += len(seen_routes)
    print("== totals")
    for k, v in sorted(stats.items()):
        print(f"  {k}: {v}")
    print("== node kinds")
    for k, v in kinds.most_common():
        print(f"  {k}: {v}")
    print("== why a graph has no edges (each file is compiled without the flags of its RUN line)")
    for k, v in reasons.most_common():
        print(f"  {v:6}  {k}")
        print(f"          for example {examples[k]}")
    print(f"== panics outside the new code: {len(other_panics)}")
    for p in other_panics[:20]:
        print(f"  {p}")
    print(f"== problems: {len(problems)}")
    for p in problems[:100]:
        print(f"  {p}")
    if problems:
        print("RESULT sweep FAIL")
        return 1
    print("RESULT sweep PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
