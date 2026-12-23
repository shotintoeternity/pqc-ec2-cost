# Sourced by the host task scripts. Runs as root under systemd-run on an EC2 host bootstrapped by infra/userdata.
set -euo pipefail
cd /opt/study
. ./HOST.env
AWS=/snap/bin/aws
COHORT=${1:?cohort}
TASK=${TASK:?}
RAW=data/raw/$COHORT
mkdir -p "$RAW" "manifests/$COHORT"
MARK=$RAW/$PQC_NAME-$TASK
rm -f "$MARK.done" "$MARK.failed"
upload() {
  $AWS s3 cp --only-show-errors --recursive "$RAW" "s3://$PQC_BUCKET/raw/$COHORT/" || true
  $AWS s3 cp --only-show-errors --recursive "manifests/$COHORT" "s3://$PQC_BUCKET/manifests/$COHORT/" || true
}
finish() {
  rc=$?
  if [ $rc -eq 0 ]; then date -u +%FT%TZ > "$MARK.done"; else echo "rc=$rc $(date -u +%FT%TZ)" > "$MARK.failed"; fi
  upload
  exit $rc
}
trap finish EXIT
