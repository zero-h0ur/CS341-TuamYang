import React from "react";
import { ArrowRight, CalendarDays, MapPin } from "lucide-react";
import LatestStatusPanel from "./components/LatestStatusPanel.jsx";

function valOrDash(v) {
  return v === null || v === undefined || v === "" ? "—" : v;
}

/**
 * Home Page (ภาพรวม):
 * - Plain-Thai question heading for general public
 * - 2 side-by-side event window cards (NO WebGL loaded here)
 * - Exact 3-line summary driven strictly from exported JSON metrics (never guessed)
 */
export function HomePage({ bundle }) {
  const { meta, comparison } = bundle;
  const hm = comparison?.home_summary_metrics || {};
  const [w1, w2] = comparison?.windows || [];

  const rainPeak = valOrDash(hm.rain_24h_peak_int);
  const peakCm = valOrDash(hm.peak_cm_int);
  const floodTotal = valOrDash(hm.flood_total);
  const overflowHours = valOrDash(hm.overflow_hours);
  const closestCm = valOrDash(hm.closest_cm_int);
  const oct3RoadHours = valOrDash(hm.oct3_road_hours);
  const nBelowW1 = valOrDash(hm.n_below_w1);
  const pctOverW2 = valOrDash(hm.pct_over_w2);
  const pctBelowW2 = valOrDash(hm.pct_below_w2);
  const w1Floors = hm.canal_house_thresholds?.sep24_26 || [];
  const w2Floors = hm.canal_house_thresholds?.sep30_oct03 || [];

  function formatFloorRange(entry) {
    if (!entry || entry.hours_entered === 0) return "ไม่พบชั่วโมงที่น้ำคลองสูงกว่าพื้นบ้านระดับนี้";
    return `${entry.first_label_th} – ${entry.last_label_th} (รวม ${entry.hours_entered} ชม., สูงสุดบนพื้นบ้านประมาณ ${entry.max_depth_in_house_cm} ซม.)`;
  }

  return (
    <article className="home-page">
      <header className="home-hero">
        <p className="location">
          <MapPin size={17} aria-hidden="true" />
          แขวง{meta.scope.khwaeng} เขต{meta.scope.khet}
          <span>· {meta.scope.corridor}</span>
        </p>
        <h1>
          น้ำในแขวงอนุสาวรีย์ <span className="keep-together">เขตบางเขน</span>{" "}
          <span className="keep-together">ตอนนี้และที่ผ่านมา</span>
        </h1>
        <p className="hero-summary">
          ดูสถานะล่าสุดในข้อมูล และเปรียบเทียบเหตุการณ์ย้อนหลัง 2 ช่วงเวลา จากระดับน้ำคลองบางบัว จุดตรวจวัดบนถนน
          และเรื่องแจ้งในแอป Traffy Fondue เพื่อดูว่าข้อมูลบอกอะไรได้ และยังบอกอะไรไม่ได้
        </p>
        <p className="disclaimer-pill">{meta.disclaimer}</p>
      </header>

      <LatestStatusPanel meta={meta} />

      {/* 2 Event Window Cards Side-by-Side */}
      <section className="event-cards-grid" aria-label="ช่วงเหตุการณ์ที่ศึกษา 2 ช่วง">
        {w1 && (
          <article className="event-card">
            <div className="card-kicker">ช่วงที่ 1 · {w1.total_hours} ชั่วโมง</div>
            <h2>{w1.label_th}</h2>
            <p className="subtle">
              มีข้อมูลระดับน้ำคลองบางบัว (ทุก 10 นาที) ฝนรายวันรอบ 07:00–07:00 และเรื่องแจ้งในแอป (ยังไม่มีจุดตรวจวัดบนถนน)
            </p>
            <dl className="card-metrics">
              <div>
                <dt>ฝนหนักสุดใน 24 ชม.</dt>
                <dd>{rainPeak} มม.</dd>
              </div>
              <div>
                <dt>น้ำคลองสูงกว่าริมตลิ่งสูงสุด</dt>
                <dd>+{peakCm} ซม.</dd>
              </div>
              <div>
                <dt>เรื่องแจ้งน้ำท่วมในแอป</dt>
                <dd>{floodTotal} เรื่อง</dd>
              </div>
            </dl>
            <a className="button button-primary" href="#/explore?window=sep24_26">
              สำรวจช่วงที่ 1 รายชั่วโมง
              <ArrowRight size={17} aria-hidden="true" />
            </a>
          </article>
        )}

        {w2 && (
          <article className="event-card">
            <div className="card-kicker">ช่วงที่ 2 · {w2.total_hours} ชั่วโมง · ครบ 3 แหล่งข้อมูล</div>
            <h2>{w2.label_th}</h2>
            <p className="subtle">
              น้ำถึงริมตลิ่งอยู่แล้วตั้งแต่ต้นช่วง — มีครบทั้งจุดตรวจวัดบนถนน 6 จุด ฝนรายชั่วโมง ระดับน้ำคลอง และเรื่องแจ้งในแอป
            </p>
            <dl className="card-metrics">
              <div>
                <dt>คลองอยู่ที่ริมตลิ่งหรือสูงกว่า</dt>
                <dd>{overflowHours} ชม.</dd>
              </div>
              <div>
                <dt>จุดตรวจวัดบนถนนพบน้ำ ≥ 10 ซม.</dt>
                <dd>{valOrDash(w2.hours_road_10cm)} ชม.</dd>
              </div>
              <div>
                <dt>วันที่ 3 ต.ค. (คลองต่ำกว่าตลิ่งตลอดวัน)</dt>
                <dd>ถนนพบน้ำ ≥ 10 ซม. {oct3RoadHours} ชม.</dd>
              </div>
            </dl>
            <a className="button button-primary" href="#/explore?window=sep30_oct03">
              สำรวจช่วงที่ 2 รายชั่วโมง
              <ArrowRight size={17} aria-hidden="true" />
            </a>
          </article>
        )}
      </section>

      {/* Monthly Archive Callout Banner */}
      <section className="monthly-cta-card" aria-label="ดูข้อมูลย้อนหลังรายเดือน">
        <div>
          <div className="card-kicker">
            <CalendarDays size={15} aria-hidden="true" style={{ verticalAlign: "-2px", marginRight: "6px" }} />
            ข้อมูลย้อนหลังต่อเนื่องรายเดือน · อัปเดตเพิ่มได้เรื่อยๆ
          </div>
          <h2>อยากดูวันอื่นๆ นอกเหนือจาก 2 ช่วงนี้ไหม?</h2>
          <p className="subtle">
            เปิดดูปฏิทินสรุปรายวันของแขวงอนุสาวรีย์ เขตบางเขน แล้วคลิกเจาะดูระดับน้ำคลอง จุดตรวจวัดบนถนน และฉากบ้านตัวอย่างรายชั่วโมงได้ทุกวัน
          </p>
        </div>
        <a className="button button-primary" href="#/monthly">
          ดูข้อมูลย้อนหลังรายเดือน
          <ArrowRight size={17} aria-hidden="true" />
        </a>
      </section>

      {/* Exact 3-Line Summary from Exported Data */}
      <section className="summary-3lines" aria-labelledby="summary-heading">
        <div className="summary-3lines-head">
          <h2 id="summary-heading">สรุป 3 ข้อจากข้อมูลจริง</h2>
          <span className="subtle">
            หมายเหตุ: ช่วงที่ 1 และช่วงที่ 2 เป็น{comparison?.diff_note_th || "คนละช่วงเวลา (ฝนและวิธีคัดรายงานต่างกัน)"}
          </span>
        </div>
        <ol className="summary-list">
          <li>
            <strong>ช่วงที่ 1 (24–26 ก.ย.):</strong> ฝนหนัก (วัดได้ {rainPeak} มม. ใน 24 ชั่วโมง)
            น้ำคลองบางบัวสูงกว่าริมตลิ่งสูงสุด {peakCm} ซม. มีเรื่องแจ้งน้ำท่วมในแอป {floodTotal} เรื่อง
          </li>
          <li>
            <strong>ช่วงที่ 2 (30 ก.ย.–3 ต.ค.):</strong> น้ำคลองอยู่ที่ริมตลิ่งหรือสูงกว่ารวม {overflowHours} ชั่วโมง
            ส่วนวันที่ 3 ต.ค. น้ำคลองต่ำกว่าริมตลิ่งตลอดวัน (ใกล้สุดเหลือ {closestCm} ซม.)
            แต่จุดตรวจวัดบนถนนพบน้ำ ≥ 10 ซม. อย่างน้อย 1 จุด รวม {oct3RoadHours} ชั่วโมง
          </li>
          <li>
            <strong>สิ่งที่ข้อมูลยังบอกไม่ได้:</strong> ข้อมูลนี้ยังบอกไม่ได้ว่าน้ำล้นคลองทำให้มีคนแจ้งน้ำท่วมมากขึ้นหรือไม่
            ช่วงที่ 1 มีเรื่องแจ้งตอนน้ำต่ำกว่าตลิ่งเพียง {nBelowW1} เรื่อง น้อยเกินจะเทียบ
            ส่วนช่วงที่ 2 สัดส่วนเรื่องแจ้งน้ำท่วมใกล้เคียงกัน ({pctOverW2}% ตอนน้ำล้น, {pctBelowW2}% ตอนต่ำกว่า)
          </li>
        </ol>

        {(w1Floors.length > 0 || w2Floors.length > 0) && (
          <div className="house-threshold-box">
            <h3>ช่วงเวลาที่น้ำคลองบางบัวสูงกว่าพื้นชั้น 1 (กรณีบ้านตัวอย่างสมมติริมคลอง)</h3>
            <p className="subtle">
              คำนวณจากระดับน้ำคลองจริงเทียบกับความสูงพื้นบ้านสมมติเหนือริมตลิ่ง (ไม่ใช่ระดับพื้นบ้านจริงรายหลัง และยังไม่รวมน้ำขังจากฝนบนผิวถนน)
            </p>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>ความสูงพื้นชั้น 1 เทียบริมตลิ่ง</th>
                    <th>ช่วงที่ 1 (24–26 ก.ย.)</th>
                    <th>ช่วงที่ 2 (30 ก.ย.–3 ต.ค.)</th>
                  </tr>
                </thead>
                <tbody>
                  {w1Floors.map((row1, idx) => {
                    const row2 = w2Floors[idx];
                    const cm = row1.floor_above_bank_cm;
                    const label = cm === 0 ? "เสมอริมตลิ่ง (+0 ซม.)" : `สูงกว่าริมตลิ่ง +${cm} ซม.`;
                    return (
                      <tr key={cm}>
                        <th>{label}</th>
                        <td>{formatFloorRange(row1)}</td>
                        <td>{formatFloorRange(row2)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        <p className="subtle" style={{ marginTop: "14px" }}>
          ตำแหน่งสถานีวัดน้ำคลองบางบัว: {meta.scope.station_location_note}
        </p>
      </section>
    </article>
  );
}
