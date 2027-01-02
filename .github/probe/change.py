import sys
C,P='src/hir/check/calls.rs','src/hir/check/projection.rs'
def sub(p,a,b):
    s=open(p).read(); assert s.count(a)==1,(s.count(a),a); open(p,'w').write(s.replace(a,b))
M={
'no-copy-rule':lambda: sub(P,'if bound.trait_name.as_ref() == "Copy" {\n            return','if false {\n            return'),
'no-mut-iterator':lambda: sub(P,'if trait_name == "Iterator" =>','if trait_name == "Iterator" && false =>'),
'shared-iterator':lambda: sub(P,'''        Type::Borrow {
            inner,
            is_mut: true,
            ..
        } if trait_name == "Iterator" =>''','''        Type::Borrow { inner, .. } if trait_name == "Iterator" =>'''),
'no-item-of-mut-iterator':lambda: sub(P,'self.impl_applies(ib, type_with_the_impl(trait_name, ty), &mut m)','self.impl_applies(ib, { let _ = trait_name; ty }, &mut m)'),
'no-static-check':lambda: sub(C,'if !self.check_generic_bounds(&found_generics, &found_mapping, &shown, span) {','if false {'),
'static-impl-bounds-only':lambda: sub(C,'if !self.check_generic_bounds(&found_generics, &found_mapping, &shown, span) {','if !self.check_generic_bounds(chosen.map_or(&[][..], |ib| &ib.generics[..]), &found_mapping, &shown, span) {'),
'no-method-check':lambda: sub(C,'if !self.check_generic_bounds(&own, &mapping, &shown, &span) {','if { let _ = (&own, &shown); false } {'),
'no-unknown-skip':lambda: sub(C,'if self.speculating || is_reported {','if self.speculating || (is_reported && false) {'),
'unknown-meets-the-bound':lambda: sub(C,'if !self.bound_holds(&bound, ty) {\n                    success','if *ty != Type::Unknown && !self.bound_holds(&bound, ty) {\n                    success'),
'no-pkg-impl-check':lambda: sub(C,'} else if self.trait_has_a_pkg_impl(&bound.trait_name) {','} else if false && self.trait_has_a_pkg_impl(&bound.trait_name) {'),
'no-scalar-result-static':lambda: sub(C,'return declared_scalar(&generic_func.return_type);','return Type::Unknown;'),
'no-scalar-result-method':lambda: sub(C,'return (declared_scalar(&generic_method.return_type), obj.clone());','return (Type::Unknown, obj.clone());'),
'only-the-first-bound':lambda: sub(C,"""                    success = false;
                    // An unknown""","""                    if !success { continue; }
                    success = false;
                    // An unknown"""),
}
if __name__=='__main__': M[sys.argv[1]]()
