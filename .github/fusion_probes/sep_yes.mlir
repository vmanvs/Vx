module {
  func.func @g(%q: memref<128xf32>, %i: index, %j: index) -> f32 {
    %c1 = arith.constant 1.0 : f32
    %c2 = arith.constant 2.0 : f32
    %a0 = memref.reinterpret_cast %q to offset: [0], sizes: [64], strides: [1] : memref<128xf32> to memref<64xf32, strided<[1], offset: ?>>
    %b0 = memref.reinterpret_cast %q to offset: [64], sizes: [64], strides: [1] : memref<128xf32> to memref<64xf32, strided<[1], offset: ?>>
    %a, %b = memref.distinct_objects %a0, %b0 : memref<64xf32, strided<[1], offset: ?>>, memref<64xf32, strided<[1], offset: ?>>
    memref.store %c1, %a[%i] : memref<64xf32, strided<[1], offset: ?>>
    memref.store %c2, %a[%j] : memref<64xf32, strided<[1], offset: ?>>
    %x = memref.load %a[%i] : memref<64xf32, strided<[1], offset: ?>>
    return %x : f32
  }
}
