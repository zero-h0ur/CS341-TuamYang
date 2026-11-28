#!/usr/bin/env bash
# Refresh static web data from prod S3 trusted/ partitions (read-only) -> curated -> web/public/data/
#
# Usage:
#   TUAMYANG_PROD_BUCKET=your-prod-bucket bash scripts/refresh_web_data.sh [END_DATE]
#   bash scripts/refresh_web_data.sh your-prod-bucket 2026-11-30
#
# Privacy guard:
#   - Only reads from S3 (aws s3 sync is strictly read-only on S3).
#   - data/trusted/* (including data/trusted/traffy/) is gitignored and MUST NEVER be committed.
#   - Only aggregated counts (anusawari_hourly + web/public/data/*.json) are written for git/PR.

set -euo pipefail

BUCKET="${TUAMYANG_PROD_BUCKET:-${1:-}}"
END_DATE="${2:-}"
PYTHON_BIN="${PYTHON_BIN:-python3}"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  PYTHON_BIN="python"
fi

if [[ -z "$END_DATE" ]]; then
  END_DATE="$("$PYTHON_BIN" -X utf8 -c 'from datetime import datetime, timedelta, timezone; print((datetime.now(timezone(timedelta(hours=7))) - timedelta(days=1)).strftime("%Y-%m-%d"))')"
fi

echo "=== TUAMYANG Static Web Data Refresh ==="
echo "  End date (BKK): $END_DATE"

if [[ -n "$BUCKET" ]]; then
  echo "  Syncing read-only trusted/ partitions from s3://$BUCKET/trusted/ ..."
  for ds in thaiwater_waterlevel thaiwater_rain popnix_roads popnix_rain traffy; do
    mkdir -p "data/trusted/$ds"
    aws s3 sync "s3://$BUCKET/trusted/$ds/" "data/trusted/$ds/" --only-show-errors
  done
else
  echo "  [INFO] TUAMYANG_PROD_BUCKET not set — skipping aws s3 sync and using local data/trusted/."
fi

echo "=== 1/4 Rebuilding curated tables up to $END_DATE 23:00 (BKK) ==="
"$PYTHON_BIN" -X utf8 scripts/run_anusawari_curated.py --source auto --end "$END_DATE"

echo "=== 2/4 Exporting static web JSON bundles (including monthly/*.json) ==="
"$PYTHON_BIN" -X utf8 scripts/export_web_data.py

echo "=== 3/4 Running Python & frontend tests + production build ==="
"$PYTHON_BIN" -X utf8 -m unittest discover -s tests
npm --prefix web test
npm --prefix web run build

echo "=== 4/4 Git privacy check (confirming data/trusted/ is not tracked) ==="
git status -sb
if git status --porcelain | grep -qE "data/(trusted|raw)/traffy"; then
  echo "[ERROR] Traffy raw/trusted files detected in git status! Aborting." >&2
  exit 1
fi
echo "Done. Review git diff and open a PR with the updated curated + web/public/data/ files."
