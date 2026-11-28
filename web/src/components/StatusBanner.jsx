import React from "react";
import { AlertTriangle, ShieldAlert, Radio, FlaskConical } from "lucide-react";
import { DATA_STATUS_META } from "../domain/dataStatus.js";

export default function StatusBanner({
  meta,
  appMode,
  dataStatus,
  activeFixture,
  devFixtures,
  onSelectDevFixture,
}) {
  const statusInfo = DATA_STATUS_META[dataStatus] || DATA_STATUS_META.NO_DATA;

  const modeLabels = {
    replay: "โหมด: Replay เหตุการณ์ 24–26 ก.ย. 2569",
    whatif: "โหมด: ทดลองสมมติ (What-If)",
    dev_fixture: "โหมด: ข้อมูลสังเคราะห์สำหรับทดสอบระบบ (Dev-Only)",
  };

  return (
    <header className="top-banner">
      <div className="banner-row">
        <div className="brand-block">
          <span className="brand-logo">TUAMYANG (ท่วมยัง)</span>
          <span className="scope-pill">{meta.scope.banner_text}</span>
        </div>

        <div className="badge-pair">
          <span className={`mode-badge mode-${appMode}`}>
            <Radio size={14} />
            {modeLabels[appMode] || appMode}
          </span>
          <span className={`status-badge status-${statusInfo.tone}`} title={statusInfo.descriptionTh}>
            คุณภาพข้อมูล: {statusInfo.labelTh}
          </span>
        </div>
      </div>

      <div className="disclaimer-bar">
        <AlertTriangle size={15} className="shrink-0" />
        <span>{meta.disclaimer}</span>
      </div>

      {activeFixture && (
        <div className="fixture-warning-bar">
          <FlaskConical size={15} className="shrink-0" />
          <span>
            <strong>ข้อมูลสังเคราะห์สำหรับทดสอบระบบ (Synthetic Test Fixture):</strong>{" "}
            {activeFixture.label_th} — {activeFixture.reason_th}
          </span>
        </div>
      )}

      {import.meta.env.DEV && devFixtures?.fixtures?.length > 0 && (
        <div className="dev-toolbar">
          <span className="dev-toolbar-label">
            <ShieldAlert size={13} /> Dev-Only ทดสอบสถานะข้อมูล (ไม่แสดงใน Production Build):
          </span>
          <button
            type="button"
            className={`dev-btn ${!activeFixture ? "active" : ""}`}
            onClick={() => onSelectDevFixture(null)}
          >
            ใช้ข้อมูลจริง
          </button>
          {devFixtures.fixtures.map((fx) => (
            <button
              key={fx.id}
              type="button"
              className={`dev-btn ${activeFixture?.id === fx.id ? "active" : ""}`}
              onClick={() => onSelectDevFixture(fx)}
            >
              {fx.data_status}
            </button>
          ))}
        </div>
      )}
    </header>
  );
}
