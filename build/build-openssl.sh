#!/usr/bin/env bash
# Build the pinned OpenSSL into out/openssl (static libcrypto + libssl, and the openssl app for TLS runs).
# Configure options follow upstream's openssl plug (bench/compare/plugs/openssl/build.sh) except that apps are
# kept (needed for s_server/s_client in the TLS workload); app code is not linked into libcrypto.
# Compiler: $CC or the system default; upstream used clang 22. The manifest records which one was used.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); . "$ROOT/build/pins.env"
SRC=$ROOT/third_party/openssl-$OPENSSL_VERSION; B=$ROOT/out/openssl-build; P=$ROOT/out/openssl
[ -d "$SRC" ] || "$ROOT/build/fetch.sh"
rm -rf "$B"; mkdir -p "$B"; cd "$B"
J=${J:-$( (nproc || sysctl -n hw.ncpu) 2>/dev/null)}
perl "$SRC/Configure" --prefix="$P" --libdir=lib no-shared no-module no-dso no-tests no-docs no-autoload-config \
  -fPIC -ffunction-sections > configure.log
make -j"$J" > make.log 2>&1
make install_sw > install.log 2>&1
grep -E '^(CC|CFLAGS|CNF_CFLAGS)=' Makefile > "$P/build-flags.txt"
"$P/bin/openssl" version -a | head -4
