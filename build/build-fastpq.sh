#!/usr/bin/env bash
# Build libfastpq.a with upstream's Makefile and default flags (CFLAGS=-O2), then run its test suite
# against the published vectors. Note: upstream's timing tables use a variant build; see writeup/speed.md#method.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); . "$ROOT/build/pins.env"
CODE=$ROOT/third_party/crypto-notes/$UPSTREAM_NOTE/code; OUT=$ROOT/out/fastpq
[ -d "$CODE" ] || "$ROOT/build/fetch.sh"
J=${J:-$( (nproc || sysctl -n hw.ncpu) 2>/dev/null)}
make -C "$CODE" -j"$J" OUT="$OUT" "$OUT/libfastpq.a"
if [ "${SKIP_TESTS:-0}" != 1 ]; then
  # run-tests is the core of `make check` (vectors for every target the CPU supports); check-residue etc. need Linux
  make -C "$CODE" -j"$J" run-tests OUT="$OUT/test" CFLAGS='-O2 -DFASTPQ_ALL_WIDTHS' VECTORS="$CODE/../vectors" 2>&1 | tail -n 25
fi
ls -l "$OUT/libfastpq.a"
