#!/usr/bin/env bash
# usage: tls_client.sh COHORT TARGET_NAME TARGET_IP SEED (--probe | LOADS_JSON)
TASK=tls-client-${2:?target}; . "$(dirname "$0")/common.sh"
TARGET=$2; IP=${3:?ip}; SEED=${4:?seed}; MODE=${5:?loads}
# client-side limits: ephemeral ports and file descriptors (RST close means TIME_WAIT is not expected anyway)
sysctl -q -w net.ipv4.ip_local_port_range="1024 65535" net.ipv4.tcp_tw_reuse=1 net.core.somaxconn=65535
ulimit -n 1048576
RUN=$COHORT-$TARGET-via-$PQC_NAME
python3 -I scripts/collect_manifest.py --run-id "$RUN" --role client > "manifests/$COHORT/$RUN.json"
driver/host/ena_sampler.sh "$RAW/$RUN-ena-client.csv" & ENA=$!
trap 'rc=$?; kill $ENA 2>/dev/null; (exit $rc); finish' EXIT  # keep the script's exit status for finish
if [ "$MODE" = --probe ]; then
  python3 -I driver/tls_sweep.py --server-ip "$IP" --port "$PQC_TLS_PORT" --run-id "$RUN" --seed "$SEED" \
    --probe --out "$RAW/$RUN-tls-probe.csv" > "$RAW/$RUN-tls-probe.json"
else
  python3 -I driver/tls_sweep.py --server-ip "$IP" --port "$PQC_TLS_PORT" --run-id "$RUN" --seed "$SEED" \
    --loads "$MODE" --out "$RAW/$RUN-tls.csv" --summary "$RAW/$RUN-tls-summary.json"
fi
