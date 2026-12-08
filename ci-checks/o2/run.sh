export PATH=$PWD/target/debug:$PATH
cd ci-checks/o2
for f in *.vx; do for o in "-O0" "-O1" "-O2" "-O3" "-O2 --legacy-codegen"; do
  echo "== $f $o"; timeout 300 vxc $f $o > out.txt 2>&1; c=$?; grep -v '^\[JIT\]' out.txt | tail -5 | cut -c1-260; echo "exit=$c"
done; done
for p in "vx-inline" "vx-inline,vx-inline-recursion" "vx-inline,vx-inline-recursion,canonicalize"; do
  echo "== passes: $p"; vxc mismatch_runs.vx --action emit-mlir -X mlir=--pass-pipeline="builtin.module(vx-check-tensor-allocs,convert-vx-to-standard,$p)" > out.txt 2>&1; echo "exit=$?"; grep -n "error\|matmul\|inferred" out.txt | tail -4
done
true
