import sys
p = sys.argv[1]
s = open(p).read()
a = "        let switches = r.switches.load(Ordering::SeqCst);\n"
assert s.count(a) == 1
open(p, "w").write(s.replace(a, a + '        eprintln!("SWITCHES {switches} END");\n'))
