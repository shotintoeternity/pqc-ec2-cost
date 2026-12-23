#!/usr/bin/env bash
# usage: tls_server.sh COHORT   Runs one server per group (ports PQC_TLS_PORT and +1) until the unit is stopped.
TASK=tls-server; . "$(dirname "$0")/common.sh"
RUN=$COHORT-$PQC_NAME
driver/make_cert.sh /opt/study/out/tls
B=out/driver/tlsbench; C="--cert out/tls/cert.pem --key out/tls/key.pem"
$B server --port "$PQC_TLS_PORT" --group X25519 $C --out "$RAW/$RUN-tls-server-X25519.csv" & a=$!
$B server --port $((PQC_TLS_PORT + 1)) --group X25519MLKEM768 $C --out "$RAW/$RUN-tls-server-X25519MLKEM768.csv" & b=$!
driver/host/ena_sampler.sh "$RAW/$RUN-ena-server.csv" & e=$!
stop() { kill -TERM $a $b $e 2>/dev/null || true; wait $a $b 2>/dev/null || true; exit 0; }
trap 'stop' TERM INT
wait $a $b
