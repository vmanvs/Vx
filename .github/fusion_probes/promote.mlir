func.func @plain() -> memref<64xf32> {
  %q = memref.alloc() : memref<64xf32>
  return %q : memref<64xf32>
}
func.func @cast_only() -> memref<32xf32, strided<[1], offset: ?>> {
  %q = memref.alloc() : memref<64xf32>
  %a0 = memref.reinterpret_cast %q to offset: [0], sizes: [32], strides: [1] : memref<64xf32> to memref<32xf32, strided<[1], offset: ?>>
  return %a0 : memref<32xf32, strided<[1], offset: ?>>
}
func.func @distinct() -> memref<32xf32, strided<[1], offset: ?>> {
  %q = memref.alloc() : memref<64xf32>
  %a0 = memref.reinterpret_cast %q to offset: [0], sizes: [32], strides: [1] : memref<64xf32> to memref<32xf32, strided<[1], offset: ?>>
  %b0 = memref.reinterpret_cast %q to offset: [32], sizes: [32], strides: [1] : memref<64xf32> to memref<32xf32, strided<[1], offset: ?>>
  %a, %b = memref.distinct_objects %a0, %b0 : memref<32xf32, strided<[1], offset: ?>>, memref<32xf32, strided<[1], offset: ?>>
  return %a : memref<32xf32, strided<[1], offset: ?>>
}
