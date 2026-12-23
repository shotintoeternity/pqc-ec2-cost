#!/usr/bin/env bash
# usage: ena_sampler.sh OUT.csv   Logs ENA allowance counters (ethtool -S) once per second until killed.
# Long format: unix_time,counter,value. Cumulative counters; analysis takes differences over each load point.
OUT=${1:?out}; DEV=$(ip route show default | awk '{for(i=1;i<NF;i++) if($i=="dev") print $(i+1); exit}')
echo "unix_time,counter,value" > "$OUT"
while :; do
  t=$(date +%s.%N)
  ethtool -S "$DEV" 2>/dev/null | awk -v t="$t" -F: '/allowance/ {gsub(/ /,"",$1); gsub(/ /,"",$2); print t "," $1 "," $2}' >> "$OUT"
  sleep 1
done
