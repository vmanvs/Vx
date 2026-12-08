show() { echo "=== $1"; for f in $2/*.vx; do for m in "" "--legacy-codegen"; do
  o=$(timeout 300 ./target/debug/vxc $m $f 2>&1); r=$?; echo "--- $(basename $f .vx) $m exit=$r"; echo "$o" | head -12 | cut -c1-260; done; done; }
D=ci-checks/p4891
git fetch -q --depth 1 https://github.com/vx-lang/Vx 421b6aeb846774e127de3a276d025c07cb4e0bdd && B=$(git rev-parse FETCH_HEAD)
cargo build --workspace 2>&1 | tail -2 && show "4891" $D/cases
python3 $D/edit.py && cargo build --workspace 2>&1 | tail -2 && show "one direction" $D/cases && o=$(./target/debug/vxc tests/frontend/fail/borrowed_tensor_operands_of_different_types.vx 2>&1); echo "$o"
git checkout -q $B -- src && cargo build --workspace 2>&1 | tail -2 && show "main" $D/cases
