func.func @f(%a: memref<4x64xf32> {llvm.readonly}, %b: memref<4x64xf32> {llvm.noalias}, %c: memref<4x64xf32> {llvm.noalias}, %r: index) {
  %c1 = arith.constant 1.0 : f32
  affine.for %i = 0 to 64 {
    %x = affine.load %a[symbol(%r), %i] : memref<4x64xf32>
    %y = arith.addf %x, %c1 : f32
    affine.store %y, %b[symbol(%r), %i] : memref<4x64xf32>
  }
  affine.for %i = 0 to 64 {
    %x = affine.load %b[symbol(%r), %i] : memref<4x64xf32>
    %y = arith.mulf %x, %x : f32
    affine.store %y, %c[symbol(%r), %i] : memref<4x64xf32>
  }
  return
}
