import sys
C,F='src/hir/check/calls.rs','src/hir/flatten.rs'
def sub(p,a,b):
    s=open(p).read(); assert s.count(a)==1,(a,s.count(a)); open(p,'w').write(s.replace(a,b))
c=sys.argv[1]
SH='''                    obj_layers
                        .iter()
                        .any(|l| matches!(l, Type::Borrow { is_mut: false, .. }))
'''
M={
'no-dereferences':lambda: sub(C,'for _ in param_layers.len()..obj_layers.len() {','for _ in 0..usize::from(param_layers.is_empty() && !obj_layers.is_empty()) {'),
'no-shared':lambda: sub(C,SH,'                    matches!(base_ty, Type::Borrow { is_mut: false, .. })\n'),
'no-const':lambda: sub(C,'.any(|l| matches!(l, Type::Pointer(_, _, false)))','.any(|l| matches!(l, Type::Pointer(_, _, false)) && false)'),
'no-move':lambda: sub(C,'''        let (layers, target) = Self::peel_receiver_refs(base_ty);
        match layers.last() {''','''        let (layers, target): (Vec<&Type>, &Type) = match base_ty {
            Type::Borrow { inner, .. } | Type::Pointer(inner, _, _) => (vec![base_ty], inner),
            _ => (vec![], base_ty),
        };
        match layers.last() {'''),
'no-unsafe':lambda: sub(C,'let through_raw = layers.iter().any(|l| matches!(l, Type::Pointer(..)));','let through_raw = layers.first().is_some_and(|l| matches!(l, Type::Pointer(..)));'),
'no-receiver':lambda: sub(C,'let (_, receiver) = Self::peel_receiver_refs(&base_ty);','let receiver = match &base_ty { Type::Borrow { inner, .. } => &**inner, ty => ty };'),
'no-element-type':lambda: sub(F,'                Some(Type::Pointer(inner, ..)) => Some(*inner),\n',''),
'no-fall-through':lambda: sub(F,'''                    return Ok((tagged.reg, gid));
                }
            }
        }
''','''                    return Ok((tagged.reg, gid));
                }
                return Err(Decline::TypeNotModelled {
                    what: "a field of a pointer element that is not a struct",
                });
            }
        }
'''),
}
M[c]()
