import collections, os, re, subprocess, sys, time
label, binary = sys.argv[1:]
qemu = [os.path.expanduser("~/qemu/bin/qemu-riscv64"), "-L", "/usr/riscv64-linux-gnu", binary]
T = "ffi::io::tests::"
pair = ["--exact", T + "a_socket_wait_on_one_worker_does_not_sleep_the_worker",
        T + "a_new_socket_interrupts_the_poll_of_another_worker"]
for mode, args, seconds in (("suite", [], 1200), ("pair", pair, 480)):
    end = time.time() + seconds
    runs, failed, why, sleeps = 0, 0, collections.Counter(), []
    while time.time() < end:
        runs += 1
        r = subprocess.run(qemu + args + ["--nocapture"], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, errors="replace", timeout=600)
        sleeps += [int(n) for n in re.findall(r"SWITCHES (-?\d+) END", r.stdout)]
        if r.returncode:
            failed += 1
            names = set(re.findall(r"thread '([^']*::[^']*)'[^\n]*panicked", r.stdout))
            why[", ".join(sorted(names)) or "no name: " + r.stdout[-200:]] += 1
    sleeps.sort()
    n = len(sleeps)
    at = lambda q: sleeps[min(n - 1, int(n * q))] if n else None
    print(f"RESULT {label} {mode}: runs={runs} failed={failed} sleeps: n={n} p50={at(.5)} "
          f"p90={at(.9)} p99={at(.99)} p99.9={at(.999)} max={at(1)} "
          f"over50={sum(x >= 50 for x in sleeps)} over100={sum(x >= 100 for x in sleeps)}", flush=True)
    for k, v in why.most_common():
        print(f"RESULT   {v} {k}", flush=True)
