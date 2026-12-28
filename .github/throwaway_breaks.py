"""Change src/syntax/resolve.rs for one case."""
import re, sys
P = "src/syntax/resolve.rs"
s = open(P).read(); case = sys.argv[1]
i = s.index("#[cfg(test)]\nmod tests"); code, tests = s[:i], s[i:]
def arm(name, new):
    global code
    m = re.search(rf"(?ms)^            Expr::{name}\(e\) => (\{{.*?^            \}}\n|[^\n]*,\n)", code); assert m, name
    code = code[:m.start()] + new(m.group(0)) + code[m.end():]
def cut(text):
    def f(a):
        assert a.count(text) == 1, a
        return a.replace(text, "")
    return f
def add(text): return lambda a: a[:a.rindex("            }\n")] + text + "            }\n"
ARGS = "                for arg in e.type_args.iter_mut().flatten() {\n                    arg.resolve_names(scope);\n                }\n"
skip = lambda n: lambda a: f"            Expr::{n}(_) => {{}}\n"
if case == "clean": pass
elif case == "baseline": code = open(".github/base_resolve.rs").read() + "\n"
elif case == "function_call": arm("FunctionCall", cut(ARGS))
elif case == "method_call": arm("MethodCall", cut(ARGS))
elif case == "match": arm("Match", skip("Match"))
elif case == "closure": arm("Closure", skip("Closure"))
elif case == "struct_init": arm("StructInit", cut("                for arg in &mut e.type_args {\n                    arg.resolve_names(scope);\n                }\n"))
elif case == "transfer_device": arm("Transfer", cut("                if let Some(device) = &mut e.device {\n                    device.resolve_names(scope);\n                }\n"))
elif case == "pattern": arm("Match", cut("                    arm.pattern.resolve_names(scope);\n"))
elif case == "as_cast": arm("AsCast", cut("                e.target_ty.resolve_names(scope);\n"))
elif case == "mlir_returns": arm("InlineMlir", add("                if let Some(t) = &mut e.returns {\n                    t.resolve_names(scope);\n                }\n"))
elif case == "custom_topology":
    old = "                if let Some(e) = index {\n                    e.resolve_names(scope);\n                }\n"; assert code.count(old) == 1
    code = code.replace(old, "                let _ = index;\n")
elif case == "checker_fields":
    walk = lambda f: f"                if let Some(t) = &mut e.{f} {{\n                    t.resolve_names(scope);\n                }}\n"
    arm("AsCast", add(walk("source_ty"))); arm("IndirectCall", add(walk("target_func_ty")))
    for n, x, f in [("MemberAccess", "base", "struct_ty"), ("Dereference", "expr", "ty")]:
        arm(n, lambda a, n=n, x=x, f=f: f"            Expr::{n}(e) => {{\n                e.{x}.resolve_names(scope);\n{walk(f)}            }}\n")
else: sys.exit("unknown case")
open(P, "w").write(code + tests)
