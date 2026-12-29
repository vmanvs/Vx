func.func @f(%q: memref<8x8xf32> {llvm.noalias}, %o: memref<8x8xf32> {llvm.noalias}) {
  affine.for %i = 0 to 8 { affine.for %j = 0 to 8 {
    %x = affine.load %q[%j, %i] : memref<8x8xf32>
    affine.store %x, %o[%i, %j] : memref<8x8xf32>
  } }
  affine.for %i = 0 to 8 { affine.for %j = 0 to 8 {
    %x = affine.load %o[%i, %j] : memref<8x8xf32>
    affine.store %x, %q[%i, %j] : memref<8x8xf32>
  } }
  return
}
