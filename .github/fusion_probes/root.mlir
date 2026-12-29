func.func @f(%q: memref<128xf32> {llvm.noalias}) {
  %c1 = arith.constant 1.0 : f32
  affine.for %i = 0 to 64 {
    %x = affine.load %q[%i] : memref<128xf32>
    %y = arith.addf %x, %c1 : f32
    affine.store %y, %q[%i] : memref<128xf32>
  }
  affine.for %i = 0 to 64 {
    %x = affine.load %q[%i] : memref<128xf32>
    %y = arith.mulf %x, %x : f32
    affine.store %y, %q[%i + 64] : memref<128xf32>
  }
  return
}
