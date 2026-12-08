show() { echo "=== $1"; for f in $2/*.vx; do for m in "" "--legacy-codegen"; do
  o=$(timeout 300 ./target/debug/vxc $m $f 2>&1); r=$?; echo "--- $(basename $f .vx) $m exit=$r"; echo "$o" | head -12 | cut -c1-260; done; done; }
D=ci-checks/p4891
git fetch -q --depth 1 https://github.com/vx-lang/Vx 421b6aeb846774e127de3a276d025c07cb4e0bdd && B=$(git rev-parse FETCH_HEAD)
git fetch -q --depth 1 https://github.com/vx-lang/Vx refs/pull/4892/head && P=$(git rev-parse FETCH_HEAD); echo "4892 head $P"
cargo build --workspace 2>&1 | tail -2 && show "4891" $D/cases
git checkout -q $B -- src && cargo build --workspace 2>&1 | tail -2 && show "main" $D/cases
git checkout -q $P -- src stdlib tests && cargo build --workspace 2>&1 | tail -2 && show "4892" $D/ours
