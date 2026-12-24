import collections
import concurrent.futures
import glob
import json
import os
import subprocess
import sys
import tempfile

def run_one(args):
    vxc, idx, path, tmpdir = args
    diag_path = os.path.join(tmpdir, f"d_{idx}.json")
    p = subprocess.run(
        [vxc, path, "--action", "emit-mlir", "-o", "/dev/null", "--diagnostics-json", diag_path],
        capture_output=True, text=True,
    )
    if p.returncode < 0 or "panicked at" in p.stderr:
        return ("panic", path, p.returncode, p.stderr[:300])
    if not os.path.exists(diag_path):
        return ("no_json", path, p.returncode, None)
    try:
        with open(diag_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        return ("bad_json", path, p.returncode, str(e))
    finally:
        try:
            os.remove(diag_path)
        except OSError:
            pass
    graphs = []
    violations = []
    for g in data.get("program_graph", []):
        fn = g.get("function")
        edges = g.get("edges")
        reason = g.get("edges_absent_reason")
        if edges is None:
            if not reason:
                violations.append((path, fn, "edges is null without reason"))
            for lp in g.get("loops", []):
                if lp.get("carried"):
                    violations.append((path, fn, "carried edges non-empty when refused"))
            graphs.append((fn, None, reason))
        else:
            if reason is not None:
                violations.append((path, fn, "edges present with reason"))
            graphs.append((fn, len(edges), None))
    return ("ok", path, p.returncode, (graphs, violations))

def sweep(vxc, out_path):
    files = sorted(glob.glob("tests/**/*.vx", recursive=True))
    workers = max(1, os.cpu_count() or 2)
    panics = []
    violations = []
    no_json = 0
    bad_json = 0
    compiled_ok = 0
    compiled_err = 0
    reasons = collections.Counter()
    per_fn = {}
    with_edges = 0
    absent = 0
    total_edges = 0
    with tempfile.TemporaryDirectory(prefix="vx_sweep_") as tmpdir:
        tasks = [(vxc, i, f, tmpdir) for i, f in enumerate(files)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            for kind, path, rc, payload in ex.map(run_one, tasks):
                if kind == "panic":
                    panics.append((path, rc, payload))
                elif kind == "no_json":
                    no_json += 1
                elif kind == "bad_json":
                    bad_json += 1
                else:
                    if rc == 0:
                        compiled_ok += 1
                    else:
                        compiled_err += 1
                    graphs, viols = payload
                    violations.extend(viols)
                    for fn, edge_count, reason in graphs:
                        key = f"{path}::{fn}"
                        per_fn[key] = {"edges": edge_count, "reason": reason}
                        if edge_count is None:
                            absent += 1
                            reasons[reason] += 1
                        else:
                            with_edges += 1
                            total_edges += edge_count
    summary = {
        "files": len(files),
        "compiled_ok": compiled_ok,
        "compiled_err_with_json": compiled_err,
        "no_json": no_json,
        "bad_json": bad_json,
        "graphs": with_edges + absent,
        "with_edges": with_edges,
        "absent": absent,
        "total_edges": total_edges,
        "reasons": dict(reasons.most_common()),
        "per_fn": per_fn,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(
        f"[{vxc}] files={len(files)} ok={compiled_ok} err_json={compiled_err} "
        f"no_json={no_json} bad_json={bad_json} | graphs={with_edges+absent} "
        f"with_edges={with_edges} absent={absent} total_edges={total_edges}"
    )
    print("Top reasons:")
    for r, c in reasons.most_common(15):
        print(f"  {c:4d}  {r}")
    if panics:
        print("PANICS:", panics[:10])
        sys.exit(1)
    if bad_json:
        print(f"BAD JSON: {bad_json}")
        sys.exit(1)
    if violations:
        print("VIOLATIONS:", violations[:10])
        sys.exit(1)

def diff_sweeps(base_path, branch_path):
    with open(base_path, "r", encoding="utf-8") as f:
        base = json.load(f)
    with open(branch_path, "r", encoding="utf-8") as f:
        branch = json.load(f)
    b_fns = base["per_fn"]
    n_fns = branch["per_fn"]
    changed = []
    for k in sorted(set(b_fns) | set(n_fns)):
        if b_fns.get(k) != n_fns.get(k):
            changed.append((k, b_fns.get(k), n_fns.get(k)))
    print(f"\n=== Baseline vs Branch diff: {len(changed)} changed function graphs ===")
    for k, old, new in changed:
        print(f"  {k}:\n    base  : {old}\n    branch: {new}")
    new_shared_ref = [
        k for k, old, new in changed
        if new and new.get("reason") == "a call returns a `&` reference to a placed tensor"
    ]
    print(f"\nFunctions newly refusing with shared-ref reason: {len(new_shared_ref)}")
    for k in new_shared_ref:
        print(f"  - {k}")

if __name__ == "__main__":
    if sys.argv[1] == "--diff":
        diff_sweeps(sys.argv[2], sys.argv[3])
    else:
        sweep(sys.argv[1], sys.argv[2])
