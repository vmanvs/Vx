#!/bin/bash
# Throwaway: what vxc says about a copy between two devices of one topology.
set -u
VXC=target/debug/vxc
DIR=ci-checks/peer
for prog in peer peer_edge host_only; do
  echo "################ $prog"
  echo "== check and diagnostics json"
  $VXC $DIR/$prog.vx --action emit-mlir -o /dev/null --diagnostics-json 2>/tmp/$prog.err
  echo "exit $?"
  echo "== stderr"
  cat /tmp/$prog.err
  echo "== run"
  $VXC $DIR/$prog.vx --run 2>&1 | tail -6
  echo "exit ${PIPESTATUS[0]}"
done
