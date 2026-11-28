export const DATA_STATUSES = Object.freeze({
  NORMAL: "NORMAL",
  NO_DATA: "NO_DATA",
  ANOMALY: "ANOMALY",
});

export const DATA_STATUS_META = Object.freeze({
  NORMAL: {
    id: "NORMAL",
    labelTh: "ข้อมูลปกติ",
    tone: "ok",
    descriptionTh: "มีสัญญาณโทรมาตรระดับน้ำและผ่านเกณฑ์ตรวจสอบข้อมูล",
  },
  NO_DATA: {
    id: "NO_DATA",
    labelTh: "ไม่มีข้อมูลระดับน้ำ",
    tone: "muted",
    descriptionTh: "ไม่มีสัญญาณโทรมาตรในชั่วโมงนี้ — งดขับฉาก 3D และงดคำนวณระดับความเสี่ยงอัตโนมัติ",
  },
  ANOMALY: {
    id: "ANOMALY",
    labelTh: "เซ็นเซอร์ผิดปกติ",
    tone: "danger",
    descriptionTh: "ข้อมูลไม่ผ่านเกณฑ์ฐานอ้างอิง/คุณภาพ — งดขับฉาก 3D และงดคำนวณระดับความเสี่ยงอัตโนมัติ",
  },
});

/**
 * Resolve canonical data status from telemetry point or fixture.
 */
export function resolveDataStatus({
  usableForFreeboard = true,
  minFreeboardM = null,
  explicitStatus = null,
} = {}) {
  if (explicitStatus && DATA_STATUSES[explicitStatus]) {
    return explicitStatus;
  }
  if (usableForFreeboard === false) {
    return DATA_STATUSES.ANOMALY;
  }
  if (minFreeboardM === null || minFreeboardM === undefined || !Number.isFinite(Number(minFreeboardM))) {
    return DATA_STATUSES.NO_DATA;
  }
  return DATA_STATUSES.NORMAL;
}

/**
 * Only NORMAL telemetry (or user-driven What-If mode) may drive the 3D scene and flood tier.
 * ANOMALY and NO_DATA must NEVER drive 3D water height or flood tier automatically.
 */
export function canDriveSceneAndTier(dataStatus) {
  return dataStatus === DATA_STATUSES.NORMAL;
}

export function hasUsableCanalReading(hour, station) {
  return station.usable_for_freeboard !== false
    && Number.isFinite(hour?.min_freeboard_cm)
    && canDriveSceneAndTier(resolveDataStatus({
      minFreeboardM: hour.min_freeboard_m,
      explicitStatus: hour.data_status,
    }));
}
