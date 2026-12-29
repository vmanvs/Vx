#!/bin/bash
# Prints the result of each probe. It exits with 0 also when a result is unexpected.
D=.github/fusion_probes
VXC=target/release/vxc; OPT=target/release/vx-opt
$VXC --version; opt --version | head -2; ls $OPT
for f in first half2; do
  for o in "-O0" "-O1" "-O2" "-O2 --disable-mlir-optimizations"; do
    echo "=== $f.vx $o"; timeout 120 $VXC $D/$f.vx $o 2>$f.err; echo "rc=$?"; head -c 1500 $f.err
  done
done
o() { echo "=== $1 | $2"; timeout 60 $OPT --pass-pipeline="builtin.module($2)" $D/$1 2>&1; echo "rc=$?"; }
L='func.func(lower-affine),convert-scf-to-cf,vx-expand-strided-metadata,func.func(lower-affine),finalize-memref-to-llvm,convert-func-to-llvm,convert-index-to-llvm,convert-cf-to-llvm,convert-arith-to-llvm,reconcile-unrealized-casts'
for f in sep_yes sep_no; do
  echo "=== $f.mlir lowered, then opt -O2"
  $OPT --pass-pipeline="builtin.module($L)" $D/$f.mlir | mlir-translate --mlir-to-llvmir > $f.ll; echo "rc=${PIPESTATUS[*]}"
  echo "before opt:"; grep separate_storage $f.ll; echo "after opt:"; opt -O2 -S $f.ll | sed -n '/^define.*@g(/,/^}/p'
done
for f in distinct raw; do
  o $f.mlir "func.func(vx-raise-loop-accesses,affine-loop-fusion)"
  o $f.mlir "func.func(vx-raise-loop-accesses,vx-fuse-and-tile-loops,affine-scalrep)"
done
o promote.mlir "func.func(vx-promote-buffers-to-stack)"
o root.mlir "func.func(vx-fuse-and-tile-loops,affine-scalrep)"
o root_rows.mlir "func.func(vx-fuse-and-tile-loops,affine-scalrep)"
o root_transpose.mlir "func.func(vx-fuse-and-tile-loops)"
exit 0
