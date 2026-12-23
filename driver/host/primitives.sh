#!/usr/bin/env bash
# usage: primitives.sh COHORT PRICE PRICE_CHECKED SEED   (on a server or pilot host)
TASK=primitives; . "$(dirname "$0")/common.sh"
PRICE=${2:?price}; CHECKED=${3:?checked}; SEED=${4:?seed}
RUN=$COHORT-$PQC_NAME
python3 -I scripts/collect_manifest.py --run-id "$RUN" --role server --price "$PRICE" --price-checked "$CHECKED" \
  > "manifests/$COHORT/$RUN.json"
python3 -I driver/run_matrix.py --run-id "$RUN" --out "$RAW/$RUN-primitives.csv" --seed "$SEED" > "$RAW/$RUN-primitives.stderr" 2>&1
