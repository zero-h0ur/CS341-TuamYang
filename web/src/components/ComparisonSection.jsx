import React from "react";

function RatioCell({ bucket }) {
  if (!bucket) return <span>—</span>;
  const fraction = `${bucket.flood_reports} จาก ${bucket.total_reports} เรื่อง`;
  if (!bucket.has_enough_n) {
    return (
      <div className="ratio-cell">
        <strong className="ratio-limited">ยังสรุปไม่ได้</strong>
        <span className="subtle">
          ({fraction} · {bucket.hours_total} ชม. — น้อยกว่า 20 เรื่อง)
        </span>
      </div>
    );
  }
  return (
    <div className="ratio-cell">
      <strong>{bucket.flood_ratio_pct}%</strong>
      <span className="subtle">
        ({fraction} · {bucket.hours_total} ชม.)
      </span>
    </div>
  );
}

/**
 * Side-by-side comparison of Window 1 vs Window 2 ONLY.
 * Never pools the two windows into a combined row (prevents Simpson's-style distortion).
 */
export default function ComparisonSection({ comparison, meta }) {
  if (!comparison?.windows?.length) return null;
  const [w1, w2] = comparison.windows;
  const rec1 = w1.reconciliation;

  return (
    <section className="comparison-section" id="comparison-section" aria-labelledby="comparison-heading">
      <div className="section-head">
        <h2 id="comparison-heading">น้ำคลองล้นตลิ่งทำให้มีเรื่องแจ้งน้ำท่วมมากขึ้นจริงหรือไม่?</h2>
        <p className="subtle">
          เปรียบเทียบ <strong>ช่วงที่ 1</strong> กับ <strong>ช่วงที่ 2</strong> แยกข้างกันโดยไม่นำมารวมเป็นแถวเดียว
          เนื่องจากเป็น<strong>{comparison.diff_note_th}</strong>
        </p>
      </div>

      <div className="comparison-grid">
        {/* Window 1 Card */}
        <article className="comparison-card">
          <div className="card-kicker">ช่วงที่ 1 · {w1.total_hours} ชั่วโมง</div>
          <h3>{w1.label_th}</h3>
          <p className="subtle">วิธีคัดเรื่องแจ้งในแอป: {w1.traffy_method_th}</p>

          <dl className="compare-dl">
            <div>
              <dt>ตอนน้ำคลองอยู่ที่ริมตลิ่งหรือสูงกว่า</dt>
              <dd><RatioCell bucket={w1.overflow_vs_non_overflow.overflow} /></dd>
            </div>
            <div>
              <dt>ตอนน้ำคลองต่ำกว่าริมตลิ่ง</dt>
              <dd><RatioCell bucket={w1.overflow_vs_non_overflow.non_overflow} /></dd>
            </div>
          </dl>

          <p className="reconciliation-note">
            <strong>ตรวจยอดเรื่องแจ้งน้ำท่วม:</strong>{" "}
            ล้นตลิ่ง {rec1.overflow_flood} + ต่ำกว่าตลิ่ง {rec1.non_overflow_flood} + ไม่มีข้อมูลระดับน้ำ (1 ชม.) {rec1.no_telemetry_flood} ={" "}
            <strong>{rec1.total_flood} เรื่อง</strong>
          </p>
        </article>

        {/* Window 2 Card */}
        <article className="comparison-card">
          <div className="card-kicker">ช่วงที่ 2 · {w2.total_hours} ชั่วโมง</div>
          <h3>{w2.label_th}</h3>
          <p className="subtle">วิธีคัดเรื่องแจ้งในแอป: {w2.traffy_method_th}</p>

          <dl className="compare-dl">
            <div>
              <dt>ตอนน้ำคลองอยู่ที่ริมตลิ่งหรือสูงกว่า</dt>
              <dd><RatioCell bucket={w2.overflow_vs_non_overflow.overflow} /></dd>
            </div>
            <div>
              <dt>ตอนน้ำคลองต่ำกว่าริมตลิ่ง</dt>
              <dd><RatioCell bucket={w2.overflow_vs_non_overflow.non_overflow} /></dd>
            </div>
            {w2.road_wet_vs_dry && (
              <>
                <div>
                  <dt>ตอนจุดตรวจวัดบนถนนพบน้ำ ≥ 10 ซม. (อย่างน้อย 1 จาก 6 จุด)</dt>
                  <dd><RatioCell bucket={w2.road_wet_vs_dry.road_flood_10cm} /></dd>
                </div>
                <div>
                  <dt>ตอนจุดตรวจวัดบนถนนต่ำกว่า 10 ซม. ทุกจุด</dt>
                  <dd><RatioCell bucket={w2.road_wet_vs_dry.road_below_10cm} /></dd>
                </div>
              </>
            )}
          </dl>

          <p className="reconciliation-note">
            <strong>สรุปช่วงที่ 2:</strong> สัดส่วนเรื่องแจ้งน้ำท่วมตอนน้ำคลองล้น ({w2.overflow_vs_non_overflow.overflow.flood_ratio_pct}%)
            กับตอนน้ำคลองต่ำกว่าตลิ่ง ({w2.overflow_vs_non_overflow.non_overflow.flood_ratio_pct}%) ใกล้เคียงกันมาก
          </p>
        </article>
      </div>

      <div className="callout-note">
        <strong>สิ่งที่ข้อมูลนี้บอกไม่ได้:</strong>{" "}
        <span>
          {comparison.no_combined_row_reason_th} และแยกผลของระดับน้ำคลองออกจากผลของฝนที่ตกในพื้นที่ไม่ได้
          จึงไม่สรุปเป็นเหตุและผล
        </span>
      </div>

      {meta?.scope?.limitations?.length > 0 && (
        <details className="disclosure">
          <summary>ข้อจำกัดของข้อมูลและขอบเขตการศึกษา</summary>
          <ul className="source-list">
            {meta.scope.limitations.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
