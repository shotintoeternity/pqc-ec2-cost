#!/usr/bin/env bash
# Independent watchdog for scripts/run_cohorts.sh: macOS notifications on problems and on completion.
# Runs outside any Claude Code session:  nohup scripts/watchdog_cohorts.sh >/dev/null 2>&1 &
ROOT=$(cd "$(dirname "$0")/.." && pwd)
LOG=$ROOT/out/cohorts.log
notify() { osascript -e "display notification \"$1\" with title \"PQC study\" sound name \"Glass\"" >/dev/null 2>&1; echo "$(date -u +%FT%TZ) $1" >> "$ROOT/out/watchdog.log"; }
pos=$(wc -l < "$LOG"); stalled=0
notify "Watchdog started"
while true; do
  n=$(wc -l < "$LOG")
  if [ "$n" -gt "$pos" ]; then
    new=$(sed -n "$((pos+1)),${n}p" "$LOG"); pos=$n; stalled=0
    while IFS= read -r l; do
      case "$l" in
        *"all requested cohorts done"*) notify "All cohorts done. Ask Claude for the analysis."; exit 0 ;;
        *"gate reported"*) notify "$(echo "$l" | awk '{print $2}') collected (upstream deviations, informational)" ;;
        *"gate GO"*) notify "$(echo "$l" | awk '{print $2}') collected, gate GO" ;;
        *interrupt*|*relaunch*) notify "Spot interruption: $(echo "$l" | cut -c22-120)" ;;
        *"failed=1"*|*"failed=2"*|*"failed=3"*|*FAIL*|*"not ready"*|*"launch failed"*|*"prices changed"*|*TEARDOWN*|*Error*)
          notify "NEEDS ATTENTION: $(echo "$l" | cut -c1-120 | tr -d '"')" ;;
      esac
    done <<< "$new"
  fi
  age=$(( $(date +%s) - $(stat -f %m "$LOG") ))
  if [ $age -gt 900 ] && [ $stalled = 0 ]; then notify "NEEDS ATTENTION: cohort log quiet for $((age/60)) min"; stalled=1; fi
  if ! pgrep -f run_cohorts.sh >/dev/null; then
    sleep 30
    if ! grep -q "all requested cohorts done" "$LOG"; then
      notify "NEEDS ATTENTION: cohort runner stopped. Last: $(grep -v 'done=0' "$LOG" | tail -1 | cut -c1-90 | tr -d '"')"
    fi
    exit 0
  fi
  sleep 60
done
