#!/usr/bin/env bash
# Fetch pinned sources into third_party/: note 000003 of crypto-notes (sparse, at the pinned commit)
# and the OpenSSL release tarball (sha256-verified). Idempotent.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); . "$ROOT/build/pins.env"
TP=$ROOT/third_party; mkdir -p "$TP"

if [ ! -d "$TP/crypto-notes/.git" ]; then
  git clone -q --filter=blob:none --no-checkout --sparse "$UPSTREAM_REPO" "$TP/crypto-notes"
  git -C "$TP/crypto-notes" sparse-checkout set "$UPSTREAM_NOTE"
fi
git -C "$TP/crypto-notes" fetch -q --filter=blob:none origin "$UPSTREAM_COMMIT" 2>/dev/null || true
git -C "$TP/crypto-notes" checkout -q "$UPSTREAM_COMMIT"
got=$(git -C "$TP/crypto-notes" rev-parse HEAD)
[ "$got" = "$UPSTREAM_COMMIT" ] || { echo "crypto-notes at $got, expected $UPSTREAM_COMMIT" >&2; exit 1; }
echo "crypto-notes: $got"

tgz=$TP/openssl-$OPENSSL_VERSION.tar.gz
[ -f "$tgz" ] || curl -fsSL -o "$tgz" "$OPENSSL_URL"
sum=$( (command -v sha256sum >/dev/null && sha256sum "$tgz" || shasum -a 256 "$tgz") | cut -d' ' -f1)
[ "$sum" = "$OPENSSL_SHA256" ] || { echo "openssl sha256 $sum != $OPENSSL_SHA256" >&2; rm -f "$tgz"; exit 1; }
[ -d "$TP/openssl-$OPENSSL_VERSION" ] || tar xzf "$tgz" -C "$TP"
echo "openssl: $OPENSSL_VERSION sha256 ok"
