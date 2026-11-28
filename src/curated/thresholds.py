"""Single source of truth for flood risk tier thresholds shared between
src/curated/builder.py and scripts/export_web_data.py.
"""

from typing import Any, Dict, List, Optional

RISK_TIERS: List[Dict[str, Any]] = [
    {
        "id": "CRITICAL_OVERFLOW",
        "label_th": "ล้นตลิ่ง",
        "range_th": "≤ 0 ซม. (น้ำสูงกว่าหรือเสมอสันตลิ่ง)",
        "min_freeboard_m": None,
        "max_freeboard_m": 0.0,
        "min_inclusive": False,
        "max_inclusive": True,
        "color": "#dc2626",
        "is_overflow": True,
        "is_telemetry_tier": True,
    },
    {
        "id": "HIGH_ALERT",
        "label_th": "ใกล้ล้นตลิ่ง",
        "range_th": "มากกว่า 0 ถึง +50 ซม. ต่ำกว่าสันตลิ่ง",
        "min_freeboard_m": 0.0,
        "max_freeboard_m": 0.5,
        "min_inclusive": False,
        "max_inclusive": True,
        "color": "#ea580c",
        "is_overflow": False,
        "is_telemetry_tier": True,
    },
    {
        "id": "WATCH",
        "label_th": "เฝ้าระวัง",
        "range_th": "มากกว่า +50 ถึง +100 ซม. ต่ำกว่าสันตลิ่ง",
        "min_freeboard_m": 0.5,
        "max_freeboard_m": 1.0,
        "min_inclusive": False,
        "max_inclusive": True,
        "color": "#d97706",
        "is_overflow": False,
        "is_telemetry_tier": True,
    },
    {
        "id": "NORMAL",
        "label_th": "ระดับน้ำปกติ",
        "range_th": "มากกว่า +100 ซม. ต่ำกว่าสันตลิ่ง",
        "min_freeboard_m": 1.0,
        "max_freeboard_m": None,
        "min_inclusive": False,
        "max_inclusive": False,
        "color": "#16a34a",
        "is_overflow": False,
        "is_telemetry_tier": True,
    },
    {
        "id": "SUSPECT_DATUM",
        "label_th": "เซ็นเซอร์ผิดปกติ",
        "range_th": "ใช้ประเมินระยะพ้นตลิ่งไม่ได้ (usable_for_freeboard=false)",
        "min_freeboard_m": None,
        "max_freeboard_m": None,
        "min_inclusive": False,
        "max_inclusive": False,
        "color": "#7c3aed",
        "is_overflow": False,
        "is_telemetry_tier": False,
    },
    {
        "id": "NO_TELEMETRY",
        "label_th": "ไม่มีข้อมูลระดับน้ำ",
        "range_th": "ไม่มีสัญญาณโทรมาตรในชั่วโมงนั้น",
        "min_freeboard_m": None,
        "max_freeboard_m": None,
        "min_inclusive": False,
        "max_inclusive": False,
        "color": "#64748b",
        "is_overflow": False,
        "is_telemetry_tier": False,
    },
]


def classify_risk_tier(
    freeboard_m: Optional[float],
    usable_for_freeboard: bool = True,
) -> str:
    """Classify freeboard (meters) into canonical risk_tier using shared thresholds."""
    if not usable_for_freeboard:
        return "SUSPECT_DATUM"
    if freeboard_m is None:
        return "NO_TELEMETRY"
    if freeboard_m <= 0.0:
        return "CRITICAL_OVERFLOW"
    if freeboard_m <= 0.5:
        return "HIGH_ALERT"
    if freeboard_m <= 1.0:
        return "WATCH"
    return "NORMAL"
