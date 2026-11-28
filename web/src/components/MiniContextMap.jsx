import React from "react";

const width = 420;
const height = 240;
const pixelsPerKm = 44;

export default function MiniContextMap({ khwaengMap }) {
  const station = khwaengMap.station;
  const centroid = khwaengMap.report_centroid;
  const radius = station.reference_radius_km * pixelsPerKm;
  const kmPerDegreeLongitude = 111.32 * Math.cos(station.latitude * Math.PI / 180);
  const dx = (centroid.longitude - station.longitude) * kmPerDegreeLongitude * pixelsPerKm;
  const dy = (station.latitude - centroid.latitude) * 111.32 * pixelsPerKm;
  const stationPoint = {
    x: (width - Math.min(-radius, dx) - Math.max(radius, dx)) / 2,
    y: (height - Math.min(-radius, dy) - Math.max(radius, dy)) / 2,
  };
  const centroidPoint = { x: stationPoint.x + dx, y: stationPoint.y + dy };
  return (
    <figure className="station-map">
      <svg viewBox={"0 0 " + width + " " + height} role="img" aria-label="แผนภาพพิกัดสถานีวัดบางบัวและจุดเฉลี่ยรายงาน Traffy">
        <line x1={stationPoint.x} y1={stationPoint.y} x2={centroidPoint.x} y2={centroidPoint.y} className="map-connection" />
        <circle cx={stationPoint.x} cy={stationPoint.y} r={radius} className="map-radius" />
        <circle cx={stationPoint.x} cy={stationPoint.y} r="8" className="map-station" />
        <circle cx={centroidPoint.x} cy={centroidPoint.y} r="8" className="map-centroid" />
        <line x1="20" y1="217" x2={20 + pixelsPerKm} y2="217" className="map-scale" />
        <text x="20" y="207" className="map-scale-label">1 กม.</text>
      </svg>
      <figcaption>
        <span><i className="map-key map-station" aria-hidden="true" /> สถานี{station.station_name_th}</span>
        <span><i className="map-key map-centroid" aria-hidden="true" /> พิกัดเฉลี่ยของรายงาน Traffy</span>
        <p className="subtle">วงเส้นประแสดงรัศมีอ้างอิง {station.reference_radius_km} กม. จากสถานี</p>
      </figcaption>
    </figure>
  );
}
