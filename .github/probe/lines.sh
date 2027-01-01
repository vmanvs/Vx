bad=0
for f in "$@"; do
  [ -f "$f" ] || { echo "FAIL $f: no such file"; bad=1; continue; }
  want=$(sed -n 's|^// EXPECT: ||p' "$f")
  if [ -n "$want" ]; then
    for o in "" -O2 --legacy-codegen; do
      got=$(timeout 120 vxc "$f" $o 2> err.txt < /dev/null)
      if [ "$(echo "$got" | tail -1)" = "$want" ]; then echo "PASS $f: EXPECT $o"; else echo "FAIL $f: EXPECT $o: $got"; head -5 err.txt; bad=1; fi
    done
  fi
  while IFS= read -r cmd; do
    if out=$(timeout 120 bash -o pipefail -c "${cmd//%s/$f}" < /dev/null 2>&1); then echo "PASS $f: $cmd"; else echo "FAIL $f: $cmd"; echo "$out" | head -40; bad=1; fi
  done < <(sed -n 's|^// RUN: ||p' "$f")
done
exit $bad
