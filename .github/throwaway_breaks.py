"""Undo one part of the change. Each text must match exactly once."""
import sys
P = "src/hir/check/across_proof.rs"
CASES = {
    "clean": [], "baseline": [],
    "first_error": [("let (error, open) = prove(Some(2));\n    if let Some(error) = error {", "let (second, open) = prove(Some(2));\n    if second.is_some() {")],
    "one_pass": [("prove(Some(2))", "prove(Some(1))"), ("(2i128, 1i128 << 64)", "(1i128, 1i128 << 64)")],
    "no_outside_division": [("BinaryOp::Div | BinaryOp::Rem if outside(&l) && outside(&r) => {", "BinaryOp::Div | BinaryOp::Rem if outside(&l) && outside(&r) && l.constant == i64::MIN => {")],
    "limit_only_the_outer_loop": [("if let Some(k) = self.most {", "if let Some(k) = self.most.filter(|_| self.open.len() == 1) {")],
}
s = open(P, encoding="utf-8").read()
for new, old in CASES[sys.argv[1]]:
    assert s.count(new) == 1, (new, s.count(new)); s = s.replace(new, old)
open(P, "w", encoding="utf-8").write(s)
