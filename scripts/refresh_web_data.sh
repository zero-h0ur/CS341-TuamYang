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
#   - Only aggregated counts (data/curated_live/ + web/public/data/*.json) are written for git/PR.
#
# Report safety:
#   - The study window in data/curated/ and the Q1/Q2 evidence in evidence/analysis/ are not rebuilt.
#     New hours (after 2026-11-27 23:00) go to data/curated_live/ and only reach web/public/data/monthly/.

set -euo pipefail

if [[ -n "${TUAMYANG_PROD_BUCKET:-}" ]]; then
  BUCKET="$TUAMYANG_PROD_BUCKET"
  END_DATE="${1:-}"
else
  BUCKET="${1:-}"
  END_DATE="${2:-}"
fi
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
  # Dataset prefixes as written by the prod pipeline: trusted/{waterlevel,popnix_roads,popnix_rain,traffy}/
  for ds in waterlevel popnix_roads popnix_rain traffy; do
    mkdir -p "data/trusted/$ds"
    aws s3 sync "s3://$BUCKET/trusted/$ds/" "data/trusted/$ds/" --only-show-errors
  done
else
  echo "  [INFO] TUAMYANG_PROD_BUCKET not set — skipping aws s3 sync and using local data/trusted/."
fi

echo "=== 1/4 Building hours after the study window up to $END_DATE 23:00 (BKK) into data/curated_live/ ==="
"$PYTHON_BIN" -X utf8 scripts/run_anusawari_curated.py --live --end "$END_DATE"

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
if git status --porcelain | grep -qE "data/curated/|evidence/analysis/"; then
  echo "[ERROR] The study snapshot or report evidence changed. Restore it with: git checkout -- data/curated evidence/analysis" >&2
  exit 1
fi
echo "Done. Review git diff and open a PR with data/curated_live/ and web/public/data/ only."
