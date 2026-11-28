"""POPNIX Flood ingestion configuration (Issue #21, aligned with Issue #22 / PR #31)."""

import os

POPNIX_BASE_URL = os.getenv("POPNIX_BASE_URL", "https://flood.pop.in.th/")
MIN_REQUEST_INTERVAL_SEC = float(os.getenv("POPNIX_MIN_INTERVAL_SEC", "1.0"))
DEFAULT_TIMEOUT_SEC = int(os.getenv("POPNIX_TIMEOUT_SEC", "30"))
DEFAULT_RETRIES = int(os.getenv("POPNIX_RETRIES", "3"))

RAW_ROADS_PREFIX = "raw/popnix/roads"
RAW_RAIN_PREFIX = "raw/popnix/rain"
INCOMING_PREFIX = "incoming/popnix"

ATTRIBUTION_ROADS = "ข้อมูล: สำนักการระบายน้ำ กรุงเทพมหานคร ผ่าน POPNIX Flood (flood.pop.in.th)"
ATTRIBUTION_RAIN = (
    "ข้อมูล: สำนักการระบายน้ำ กรุงเทพมหานคร ผ่าน POPNIX Flood (flood.pop.in.th); "
    "ข้อมูลฝนบางสถานีจาก สสน."
)

POPNIX_RAIN_MIN_HOURS = 20

# api_overview.php -> range.min is 2026-09-29 15:00 (BKK). Earlier dates return
# no road frames, no rain stations and stale canal values, so they are rejected.
POPNIX_FIRST_DATA_DATE = "2026-09-29"
