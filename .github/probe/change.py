import sys
E,B,P='src/hir/check/escape.rs','src/hir/borrow_cx.rs','src/hir/provenance.rs'
def sub(p,a,b,n=1):
    s=open(p).read(); assert s.count(a)==n,(s.count(a),a); open(p,'w').write(s.replace(a,b))
def nth(p,a,b,k):
    s=open(p).read(); i=-1
    for _ in range(k): i=s.index(a,i+1)
    open(p,'w').write(s[:i]+b+s[i+len(a):])
BC='Expr::Borrow(b) if self.borrow_can_write_reference(b) =>'
M={
'any-cell-counts':lambda: sub(E,'Some("SharedCell") => args.iter().any(|t| self.type_can_hold_reference(t)),','Some("SharedCell") => true,'),
'no-phantom-in-escape':lambda: sub(E,'(args.iter()).any(|t| self.type_can_interior_write_reference_in(t, seen))','(args.iter()).any(|t| self.type_can_interior_write_reference_in(t, seen) && false)'),
'no-shared-parameter-rule':lambda: sub(E,'''                        !self.type_can_interior_write_reference(ty)
                            && !self''','''                        true || !self.type_can_interior_write_reference(ty)
                            && !self'''),
'no-target':lambda: (sub(E,'return (self.borrow_can_write_reference(b))\n','return (b.is_mut)\n'),sub(E,'Type::Borrow { inner, .. } if self.type_can_interior_write_reference(inner) => {\n                Some','Type::Borrow { inner, .. } if false && self.type_can_interior_write_reference(inner) => {\n                Some')),
'no-write-through-shared':lambda: sub(E,'Type::Borrow { inner, .. } => self.type_can_interior_write_reference(inner),','Type::Borrow { .. } => false,'),
'no-store-target':lambda: nth(E,BC,'Expr::Borrow(b) if b.is_mut =>',1),
'no-store-target-variable':lambda: nth(E,BC,'Expr::Borrow(b) if b.is_mut =>',2),
'no-wrapped-reference':lambda: nth(E,BC,'Expr::Borrow(b) if b.is_mut =>',3),
'no-field-store':lambda: sub(E,'if is_mut || self.type_can_interior_write_reference(&inner))','if is_mut || { let _ = &inner; false })'),
'no-shared-hop':lambda: sub(E,'|var| self.local_can_interior_write_reference(var.local),','|_| false,'),
'no-lock-rule':lambda: sub(E,'.any(|h| self.local_can_interior_write_reference(h.local))','.any(|h| false && self.local_can_interior_write_reference(h.local))'),
'no-nested-call':lambda: sub(E,'''            Expr::FunctionCall(c)
                if self.type_can_hold_reference(&self.check_expr_type_probe(expr)) =>''','''            Expr::FunctionCall(c)
                if false && self.type_can_hold_reference(&self.check_expr_type_probe(expr)) =>'''),
'lock-stores-itself':lambda: sub(E,'let guard = guard.as_ref().filter(|_| j == i);','let guard = guard.as_ref().filter(|_| j == i && false);'),
'old-wording':lambda: sub(E,'if ty.is_none_or(|ty| self.type_holds_a_mut_reference(ty)) {','if true || ty.is_none_or(|ty| self.type_holds_a_mut_reference(ty)) {'),
'no-phantom-in-can-store':lambda: sub(P,'''                .parts_with_phantom(ty)
                .is_none_or(|parts| parts.iter().any(|t| self.can_store_through(t''','''                .parts(ty)
                .is_none_or(|parts| parts.iter().any(|t| self.can_store_through(t'''),
'no-phantom-in-holds-cell':lambda: sub(P,'''                .parts_with_phantom(ty)
                .is_none_or(|parts| parts.iter().any(|t| self.holds_shared_cell(t''','''                .parts(ty)
                .is_none_or(|parts| parts.iter().any(|t| self.holds_shared_cell(t'''),
'no-phantom-in-the-cell':lambda: sub(P,'self.can_hold_a_borrow_in(t, &mut Vec::new(), Self::parts_with_phantom)','self.can_hold_a_borrow_in(t, &mut Vec::new(), Self::parts)'),
'any-cell-stores':lambda: sub(P,'let Type::GenericInstance(_, args) = ty else {\n                    return true;\n                };','let Type::GenericInstance(_, args) = ty else {\n                    return true;\n                };\n                if true { return true; }'),
'phantom-in-the-call-check':lambda: sub(P,'self.can_hold_a_borrow_in(ty, seen, Self::parts)','self.can_hold_a_borrow_in(ty, seen, Self::parts_with_phantom)'),
}
if __name__=='__main__': M[sys.argv[1]]()
