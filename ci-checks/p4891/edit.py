from pathlib import Path
p = Path("src/hir/check/operators.rs"); s = p.read_text()
old = "self.is_assignable(lhs_inner, rhs_inner)\n                    && self.is_assignable(rhs_inner, lhs_inner);"
assert s.count(old) == 1
p.write_text(s.replace(old, "self.is_assignable(lhs_inner, rhs_inner);"))
