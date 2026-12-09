#!/bin/bash
# Throwaway: find the pass that gives a linalg op operands with fixed sizes
# that do not match.
set -u
VXC=target/debug/vxc
OPT=target/debug/vx-opt
DIR=ci-checks/o1_sizes
PRE="vx-expand-narrow-floats,vx-count-callbacks,vx-libc-externs-to-llvm,vx-check-tensor-allocs,convert-vx-to-standard,vx-remove-unseen-drop-scopes,vx-check-integer-division,vx-check-tensor-sizes,vx-reorderable-reductions"
for prog in matmul add; do
  echo "################ $prog"
  for o in 0 1; do
    echo "== vxc -O$o --run"
    $VXC $DIR/$prog.vx -O$o --run 2>&1 | tail -4
  done
  $VXC $DIR/$prog.vx --emit-mlir > /tmp/$prog.mlir 2>/tmp/$prog.err || { echo "emit-mlir failed"; cat /tmp/$prog.err; continue; }
  echo "== frontend MLIR has $(wc -l < /tmp/$prog.mlir) lines"
  echo "== the pipeline of -O1 up to and with canonicalize"
  $OPT /tmp/$prog.mlir \
    --pass-pipeline="builtin.module($PRE,vx-inline,vx-inline-recursion,canonicalize)" \
    --mlir-print-ir-after-all --mlir-print-ir-after-failure \
    -o /dev/null > /tmp/$prog.dump 2>&1
  echo "exit $?"
  grep -nE "IR Dump|error|linalg\.(matmul|add)|memref\.alloc|memref\.cast|check_same_size|func\.func @main" /tmp/$prog.dump \
    | grep -vE "^\s*$" | head -150
  echo "== canonicalize without the size check pass"
  $OPT /tmp/$prog.mlir \
    --pass-pipeline="builtin.module(${PRE/vx-check-tensor-sizes,/},vx-inline,vx-inline-recursion,canonicalize)" \
    -o /dev/null 2>&1 | head -5
  echo "exit ${PIPESTATUS[0]}"
done
