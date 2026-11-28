import React from "react";
import { MapPin } from "lucide-react";

const W = 360;
const H = 220;
const KM_PER_DEG_LAT = 111.32;

export default function MiniContextMap({ khwaengMap, activeTier }) {
  const st = khwaengMap.station;
  const cen = khwaengMap.report_centroid;

  const centerLat = (st.latitude + cen.latitude) / 2;
  const centerLon = (st.longitude + cen.longitude) / 2;
  const kmPerDegLon = KM_PER_DEG_LAT * Math.cos((centerLat * Math.PI) / 180);

  // Viewport span: 8 km wide x 5 km tall
  const pxPerKm = W / 8.5;

  function project(lat, lon) {
    const dxKm = (lon - centerLon) * kmPerDegLon;
    const dyKm = (lat - centerLat) * KM_PER_DEG_LAT;
    return {
      x: W / 2 + dxKm * pxPerKm,
      y: H / 2 - dyKm * pxPerKm,
    };
  }

  const stPt = project(st.latitude, st.longitude);
  const cenPt = project(cen.latitude, cen.longitude);
  const radiusPx = (st.reference_radius_km || 2.0) * pxPerKm;

  return (
    <section className="panel-card mini-map-card">
      <div className="panel-header">
        <div>
          <span className="section-tag tag-real">แผนที่บริบทพื้นที่ศึกษา</span>
          <h2>แขวง{khwaengMap.khwaeng} เขต{khwaengMap.khet} &amp; สถานี ID {st.api_station_id}</h2>
        </div>
        <span className="muted-inline">
          <MapPin size={13} className="inline-icon" /> {khwaengMap.corridor}
        </span>
      </div>

      <div className="mini-map-wrap">
        <svg viewBox={`0 0 ${W} ${H}`} className="mini-map-svg" role="img" aria-label="แผนที่บริบทแขวงอนุสาวรีย์และสถานีคลองลาดพร้าว วัดบางบัว">
          <rect x="0" y="0" width={W} height={H} fill="#0b1220" rx="8" />

          {/* Subtle 1 km grid */}
          {[1, 2, 3, 4, 5, 6, 7].map((i) => (
            <line
              key={`gx-${i}`}
              x1={i * pxPerKm}
              y1={0}
              x2={i * pxPerKm}
              y2={H}
              stroke="#1e293b"
              strokeWidth="1"
            />
          ))}
          {[1, 2, 3, 4].map((i) => (
            <line
              key={`gy-${i}`}
              x1={0}
              y1={i * pxPerKm}
              x2={W}
              y2={i * pxPerKm}
              stroke="#1e293b"
              strokeWidth="1"
            />
          ))}

          {/* Schematic canal line through Station 1 (Khlong Ladprao - Bang Bua) */}
          <path
            d={`M ${stPt.x - 18} ${H} Q ${stPt.x - 4} ${stPt.y + 20} ${stPt.x} ${stPt.y} T ${stPt.x + 22} 0`}
            fill="none"
            stroke="#0284c7"
            strokeWidth="4"
            strokeOpacity="0.65"
          />

          {/* 2 km reference radius circle around Station 1 */}
          <circle
            cx={stPt.x}
            cy={stPt.y}
            r={radiusPx}
            fill={activeTier.color}
            fillOpacity="0.12"
            stroke={activeTier.color}
            strokeWidth="1.5"
            strokeDasharray="5 4"
          />
          <text x={stPt.x - radiusPx + 6} y={stPt.y - 6} className="map-label-muted">
            รัศมีอ้างอิง 2 กม.
          </text>

          {/* Traffy report centroid in khwaeng */}
          <circle cx={cenPt.x} cy={cenPt.y} r="5" fill="#38bdf8" stroke="#0f172a" strokeWidth="1.5" />
          <text x={cenPt.x + 8} y={cenPt.y + 4} className="map-label-sub">
            จุดเฉลี่ยรายงาน Traffy
          </text>

          {/* Water/Rain Station 1 */}
          <circle cx={stPt.x} cy={stPt.y} r="7" fill={activeTier.color} stroke="#ffffff" strokeWidth="2" />
          <text x={stPt.x + 10} y={stPt.y - 6} className="map-label-main">
            สถานี ID {st.api_station_id}: {st.station_name_th}
          </text>
          <text x={stPt.x + 10} y={stPt.y + 9} className="map-label-muted">
            ({st.latitude.toFixed(4)}, {st.longitude.toFixed(4)})
          </text>

          {/* Scale bar (1 km) */}
          <line x1="14" y1={H - 16} x2={14 + pxPerKm} y2={H - 16} stroke="#94a3b8" strokeWidth="2" />
          <text x="14" y={H - 22} className="map-label-muted">
            1 กม.
          </text>
        </svg>
      </div>

      <p className="footnote">
        <strong>{khwaengMap.station_location_note}</strong> · สีของสถานีและวงรัศมี 2 กม. ปรับตามระดับความเสี่ยงของชั่วโมงที่เลือก ({activeTier.label_th}) · จุดสีฟ้าคือ{cen.note}
      </p>
    </section>
  );
}
