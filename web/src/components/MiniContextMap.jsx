import React from "react";

const width = 480;
const height = 310;

// Clean collision-free label offsets per sensor code
const LABEL_OFFSETS = {
  "FL.BKA.02": { dx: 9, dy: -4, anchor: "start" },
  "FL.BKA.03": { dx: 9, dy: 4, anchor: "start" },
  "FL.BKA.04": { dx: -9, dy: 4, anchor: "end" },
  "FL.BKA.05": { dx: 9, dy: 4, anchor: "start" },
  "FL.BKA.06": { dx: 9, dy: 4, anchor: "start" },
  "FL.BKA.08": { dx: -9, dy: -4, anchor: "end" },
};

/**
 * Cartographic SVG map using the real TH100502 (แขวงอนุสาวรีย์) polygon boundary
 * projected with true cos(lat) geographic aspect ratio (100% static-first, zero external tiles).
 */
export default function MiniContextMap({ khwaengMap, activeWetCodes = [] }) {
  if (!khwaengMap?.station) return null;

  const station = khwaengMap.station;
  const centroid = khwaengMap.report_centroid;
  const roadSensors = khwaengMap.road_sensors || [];
  const polygon = khwaengMap.boundary_polygon || [];
  const wetSet = new Set(activeWetCodes);

  const cosLat = Math.cos((station.latitude * Math.PI) / 180);
  const allCoords = [
    [station.latitude, station.longitude],
    [centroid.latitude, centroid.longitude],
    ...roadSensors.map((s) => [s.latitude, s.longitude]),
    ...polygon,
  ];

  // Convert to local km relative to station to preserve true map proportions
  const toKm = (lat, lng) => ({
    xKm: (lng - station.longitude) * 111.32 * cosLat,
    yKm: (lat - station.latitude) * 111.32,
  });

  const kmPts = allCoords.map(([lat, lng]) => toKm(lat, lng));
  const minX = Math.min(...kmPts.map((p) => p.xKm)) - 0.55;
  const maxX = Math.max(...kmPts.map((p) => p.xKm)) + 0.55;
  const minY = Math.min(...kmPts.map((p) => p.yKm)) - 0.65;
  const maxY = Math.max(...kmPts.map((p) => p.yKm)) + 0.45;

  const pad = 22;
  const availW = width - 2 * pad;
  const availH = height - 2 * pad;
  const pxPerKm = Math.min(availW / Math.max(0.5, maxX - minX), availH / Math.max(0.5, maxY - minY));

  const contentW = (maxX - minX) * pxPerKm;
  const contentH = (maxY - minY) * pxPerKm;
  const offX = (width - contentW) / 2;
  const offY = (height - contentH) / 2;

  const project = (lat, lng) => {
    const { xKm, yKm } = toKm(lat, lng);
    return {
      x: offX + (xKm - minX) * pxPerKm,
      y: offY + (maxY - yKm) * pxPerKm,
    };
  };

  const polyPoints = polygon
    .map(([lat, lng]) => {
      const p = project(lat, lng);
      return `${p.x.toFixed(1)},${p.y.toFixed(1)}`;
    })
    .join(" ");

  const stPt = project(station.latitude, station.longitude);
  const cenPt = project(centroid.latitude, centroid.longitude);
  const sensorPts = roadSensors.map((s) => ({ ...s, pt: project(s.latitude, s.longitude) }));
  const gmapsUrl = `https://www.google.com/maps?q=${station.latitude},${station.longitude}`;

  return (
    <figure className="station-map">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label="แผนที่ขอบเขตแขวงอนุสาวรีย์ เขตบางเขน แสดงตำแหน่งสถานีวัดน้ำคลองบางบัวและจุดตรวจวัดบนถนน 6 จุด"
      >
        {/* Background canvas */}
        <rect x="0" y="0" width={width} height={height} fill="#f4f6f1" />

        {/* Real TH100502 (แขวงอนุสาวรีย์) boundary polygon */}
        {polyPoints && (
          <polygon
            points={polyPoints}
            fill="#e3efe4"
            stroke="#4c7361"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />
        )}

        {/* Map title & North arrow */}
        <text x="14" y="22" fontSize="12" fill="#165144" fontWeight="700">
          ขอบเขตแขวงอนุสาวรีย์ เขตบางเขน (พิกัดจริง)
        </text>
        <g transform={`translate(${width - 28}, 24)`} aria-hidden="true">
          <text x="0" y="0" textAnchor="middle" fontSize="10" fill="#52645b" fontWeight="700">N</text>
          <path d="M0,4 L-4,15 L0,12 L4,15 Z" fill="#52645b" />
        </g>

        {/* 6 POPNIX road sensors */}
        {sensorPts.map((s) => {
          const isWet = wetSet.has(s.sensor_code);
          const off = LABEL_OFFSETS[s.sensor_code] || { dx: 8, dy: 4, anchor: "start" };
          return (
            <g key={s.sensor_code}>
              <title>{`${s.sensor_code}: ${s.name}`}</title>
              <circle
                cx={s.pt.x}
                cy={s.pt.y}
                r={isWet ? 6 : 4.8}
                fill={isWet ? "#c2410c" : "#247a66"}
                stroke="#ffffff"
                strokeWidth="1.5"
              />
              <text
                x={s.pt.x + off.dx}
                y={s.pt.y + off.dy}
                textAnchor={off.anchor}
                fontSize="9.5"
                fill="#182a24"
                fontWeight={isWet ? "700" : "500"}
              >
                {s.sensor_code.replace("FL.", "")}
              </text>
            </g>
          );
        })}

        {/* Traffy centroid */}
        <g>
          <title>พิกัดเฉลี่ยของรายงาน Traffy Fondue</title>
          <circle cx={cenPt.x} cy={cenPt.y} r="6.5" className="map-centroid" stroke="#ffffff" strokeWidth="1.5" />
          <text x={cenPt.x + 9} y={cenPt.y - 6} fontSize="9.5" fill="#77431f" fontWeight="650">
            จุดเฉลี่ย Traffy
          </text>
        </g>

        {/* Station 1 (outside/adjacent to southern edge of polygon) */}
        <g>
          <title>{`สถานีวัดน้ำคลองบางบัว (${station.latitude}, ${station.longitude})`}</title>
          <rect
            x={stPt.x - 5.5}
            y={stPt.y - 5.5}
            width="11"
            height="11"
            rx="2"
            className="map-station"
            stroke="#ffffff"
            strokeWidth="1.5"
          />
          <text x={stPt.x + 10} y={stPt.y + 4} fontSize="10" fill="#165144" fontWeight="700">
            สถานีคลองบางบัว (ติดแนวเขต ~14 ม.)
          </text>
        </g>

        {/* 1 km scale bar */}
        <g transform={`translate(16, ${height - 16})`}>
          <line x1="0" y1="0" x2={pxPerKm} y2="0" stroke="#52645b" strokeWidth="2" />
          <line x1="0" y1="-3" x2="0" y2="3" stroke="#52645b" strokeWidth="1.5" />
          <line x1={pxPerKm} y1="-3" x2={pxPerKm} y2="3" stroke="#52645b" strokeWidth="1.5" />
          <text x={pxPerKm / 2} y="-6" textAnchor="middle" fontSize="10" fill="#52645b">
            1 กม.
          </text>
        </g>
      </svg>

      <figcaption>
        <span>
          <i className="map-key map-station" aria-hidden="true" />
          สถานีวัดน้ำคลองบางบัว — {khwaengMap.station_location_note}
        </span>
        <span>
          <i className="map-key" style={{ background: "#247a66" }} aria-hidden="true" />
          จุดตรวจวัดบนถนน POPNIX 6 จุดในแขวงอนุสาวรีย์ เขตบางเขน (ไม่รวมอุโมงค์ TN.BKA.01)
          {activeWetCodes.length > 0 && " · จุดสีส้มเข้มคือจุดที่พบน้ำในชั่วโมงที่เลือก"}
        </span>
        <span>
          <i className="map-key map-centroid" aria-hidden="true" />
          {centroid.note}
        </span>
        <a href={gmapsUrl} target="_blank" rel="noreferrer" className="text-link">
          เปิดพิกัดสถานีบน Google Maps
        </a>
      </figcaption>
    </figure>
  );
}
