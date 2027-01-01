bad=0
for f in "$@"; do
  [ -f "$f" ] || { echo "FAIL $f: no such file"; bad=1; continue; }
  while IFS= read -r cmd; do
    if out=$(timeout 120 bash -o pipefail -c "${cmd//%s/$f}" < /dev/null 2>&1); then echo "PASS $f: $cmd"; else echo "FAIL $f: $cmd"; echo "$out" | head -40; bad=1; fi
  done < <(sed -n 's|^// RUN: ||p' "$f")
done
exit $bad
