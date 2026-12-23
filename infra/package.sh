#!/usr/bin/env bash
# Package the committed study code (git archive HEAD) for hosts. Uncommitted changes are NOT included.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); mkdir -p "$ROOT/out"
if [ -n "$(git -C "$ROOT" status --porcelain --untracked-files=no)" ]; then
  echo "warning: working tree has uncommitted changes; they will not be in the archive" >&2
  [ "${ALLOW_DIRTY:-0}" = 1 ] || { echo "commit first, or set ALLOW_DIRTY=1 (pilot only)" >&2; exit 1; }
fi
git -C "$ROOT" archive --format=tar.gz --add-virtual-file="STUDY_COMMIT:$(git -C "$ROOT" rev-parse HEAD)" \
  -o "$ROOT/out/study.tar.gz" HEAD
echo "out/study.tar.gz from $(git -C "$ROOT" rev-parse --short HEAD)"
