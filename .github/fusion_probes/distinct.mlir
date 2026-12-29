func.func @f(%q: memref<128xf32> {llvm.noalias}) {
  %c1 = arith.constant 1.0 : f32
  %a0 = memref.reinterpret_cast %q to offset: [0], sizes: [64], strides: [1] : memref<128xf32> to memref<64xf32, strided<[1], offset: ?>>
  %b0 = memref.reinterpret_cast %q to offset: [64], sizes: [64], strides: [1] : memref<128xf32> to memref<64xf32, strided<[1], offset: ?>>
  %a, %b = memref.distinct_objects %a0, %b0 : memref<64xf32, strided<[1], offset: ?>>, memref<64xf32, strided<[1], offset: ?>>
  affine.for %i = 0 to 64 {
    %x = memref.load %a[%i] : memref<64xf32, strided<[1], offset: ?>>
    %y = arith.addf %x, %c1 : f32
    memref.store %y, %a[%i] : memref<64xf32, strided<[1], offset: ?>>
  }
  affine.for %i = 0 to 64 {
    %x = memref.load %a[%i] : memref<64xf32, strided<[1], offset: ?>>
    %y = arith.mulf %x, %x : f32
    memref.store %y, %b[%i] : memref<64xf32, strided<[1], offset: ?>>
  }
  return
}
