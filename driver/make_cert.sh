#!/usr/bin/env bash
# Self-signed ECDSA P-256 server certificate for TLS runs (fixed authentication algorithm, one-certificate chain).
# usage: make_cert.sh DIR   -> DIR/cert.pem DIR/key.pem (kept if they already exist)
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); D=${1:?dir}; mkdir -p "$D"
[ -f "$D/cert.pem" ] && [ -f "$D/key.pem" ] && exit 0
cnf=$(mktemp); trap 'rm -f "$cnf"' EXIT
printf '[req]\ndistinguished_name=dn\nprompt=no\n[dn]\nCN=pqc-ec2-test\n' > "$cnf"
"$ROOT/out/openssl/bin/openssl" req -config "$cnf" -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 30 \
  -keyout "$D/key.pem" -out "$D/cert.pem" 2>/dev/null
chmod 600 "$D/key.pem"
