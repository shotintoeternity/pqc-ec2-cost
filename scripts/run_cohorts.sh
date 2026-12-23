#!/usr/bin/env bash
# Runs the main-study cohorts back to back, one zone each (protocol v1.1 items 21 and 24).
#   scripts/run_cohorts.sh [c1 c2 ...]      (default: all five)
# Needs infra/<cohort>.tfvars; they are written from infra/cohort.tfvars.example using BUDGET_EMAIL if missing.
# Resumable: a cohort whose data/raw/<cohort> already holds three primitives.done markers is skipped.
# On any failure it removes the hosts, verifies teardown and exits non-zero.
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT" || exit 1
zone() { case $1 in c1) echo use1-az1;; c2) echo use1-az2;; c3) echo use1-az4;; c4) echo use1-az5;; c5) echo use1-az6;; esac; }
COHORTS=("$@"); [ ${#COHORTS[@]} -eq 0 ] && COHORTS=(c1 c2 c3 c4 c5)
O="python3 -I scripts/orchestrate.py"
log() { echo "$(date -u +%FT%TZ) $*"; }

tf() { (cd infra && terraform "$@" -input=false -no-color); }

teardown() {  # $1 = tfvars
  log "teardown"
  tf apply -auto-approve -var-file="$1" -var 'hosts={}' | grep -E "Apply complete|Error" || true
  scripts/verify-teardown.sh || { log "TEARDOWN CHECK FAILED"; return 1; }
}

prices_unchanged() {
  python3 -I - <<'EOF'
import json, subprocess, sys
want = json.load(open("infra/prices.json"))["usd_per_hour"]
for t, p in want.items():
    f = [f"Type=TERM_MATCH,Field={k},Value={v}" for k, v in (("instanceType", t), ("location", "US East (N. Virginia)"),
         ("operatingSystem", "Linux"), ("tenancy", "Shared"), ("preInstalledSw", "NA"), ("capacitystatus", "Used"))]
    out = subprocess.run(["aws", "pricing", "get-products", "--region", "us-east-1", "--service-code", "AmazonEC2",
                          "--filters", *f, "--query", "PriceList[0]", "--output", "text"], capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    got = [float(v["pricePerUnit"]["USD"]) for x in d["terms"]["OnDemand"].values() for v in x["priceDimensions"].values()][0]
    print(f"  {t} on-demand {got} (prices.json {p})")
    if abs(got - p) > 1e-6:
        sys.exit(1)
EOF
}

for c in "${COHORTS[@]}"; do
  az=$(zone "$c"); [ -n "$az" ] || { log "unknown cohort $c"; exit 1; }
  vars=$ROOT/infra/$c.tfvars
  if [ "$(ls data/raw/$c/*-primitives.done 2>/dev/null | wc -l)" -ge 3 ]; then log "$c already collected, skipping"; continue; fi
  if [ ! -f "$vars" ]; then
    : "${BUDGET_EMAIL:?set BUDGET_EMAIL or create $vars}"
    sed -e "s/you@example.com/$BUDGET_EMAIL/" -e "s/^cohort *=.*/cohort       = \"$c\"/" \
        -e "s/^az_id *=.*/az_id        = \"$az\"/" infra/cohort.tfvars.example > "$vars"
  fi
  log "=== $c in $az"
  prices_unchanged || { log "On-Demand prices changed: update infra/prices.json, commit, rerun"; exit 1; }
  (cd infra && ./package.sh) | tail -1 || exit 1

  for round in 1 2; do  # round 2 only after a Spot interruption: relaunch On-Demand in the same zone
    launched=0
    attempts="spot spot-retry on-demand"; [ $round = 2 ] && attempts="on-demand"
    for attempt in $attempts; do
      spot=true; [ $attempt = on-demand ] && spot=false
      log "apply ($attempt)"
      if tf apply -auto-approve -var-file="$vars" -var "spot=$spot" > "out/$c-apply.log" 2>&1; then launched=1; break; fi
      grep -E "Error" "out/$c-apply.log" | head -3
      grep -qiE "capacity|InsufficientInstanceCapacity|MaxSpotInstanceCountExceeded|SpotMaxPriceTooLow" "out/$c-apply.log" || { teardown "$vars"; exit 1; }
      tf apply -auto-approve -var-file="$vars" -var 'hosts={}' > /dev/null 2>&1
      [ $attempt = spot ] && { log "Spot capacity error, retrying in 10 min"; sleep 600; }
    done
    [ $launched = 1 ] || { log "launch failed"; teardown "$vars"; exit 1; }

    log "waiting for READY"
    ok=0; for i in $(seq 1 30); do sleep 60; $O ready > "out/$c-ready.txt" 2>&1 && { ok=1; break; }; done
    cat "out/$c-ready.txt"
    [ $ok = 1 ] || { log "hosts not ready after 30 min"; teardown "$vars"; exit 1; }

    log "primitives"
    $O primitives --cohort "$c" || { teardown "$vars"; exit 1; }
    state=timeout
    for i in $(seq 1 60); do  # up to 180 min
      sleep 180
      alive=$(aws ec2 describe-instances --filters "Name=tag:Project,Values=pqc-ec2" "Name=tag:Cohort,Values=$c" \
              "Name=instance-state-name,Values=pending,running" --query 'length(Reservations[].Instances[])' --output text)
      out=$($O status --cohort "$c" 2>&1)
      n=$(grep -c "primitives\.done" <<<"$out"); f=$(grep -c "primitives\.failed" <<<"$out")
      log "$c done=$n failed=$f alive=$alive"
      if [ "$f" -gt 0 ]; then state=failed; break; fi
      if [ "$n" -ge 3 ]; then state=done; break; fi
      if [ "$alive" -lt 3 ]; then state=interrupted; break; fi
    done
    if [ $state != done ]; then
      log "$c $state"; echo "$out"
      $O fetch --cohort "$c" > /dev/null 2>&1
      [ -d "data/raw/$c" ] && mv "data/raw/$c" "data/raw/$c-$state-$(date -u +%H%M)"
      [ -d "manifests/$c" ] && mv "manifests/$c" "manifests/$c-$state-$(date -u +%H%M)"
      teardown "$vars" || exit 1
      if [ $state = interrupted ] && [ $round = 1 ]; then log "$c: Spot interruption, relaunching On-Demand in $az (v1.1 item 24)"; continue; fi
      exit 1
    fi
    $O fetch --cohort "$c" > /dev/null || { teardown "$vars"; exit 1; }
    teardown "$vars" || exit 1
    break
  done
  python3 -I analysis/pilot_gate.py --cohort "$c" > "out/$c-gate.txt" 2>&1 && log "$c gate GO" || { log "$c gate reported a CHECK or FAIL; continuing"; grep -E "CHECK|FAIL" "out/$c-gate.txt"; }
done
log "all requested cohorts done"
