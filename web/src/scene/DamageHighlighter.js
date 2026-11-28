import * as THREE from "three";

const COLOR_SAFE = new THREE.Color(0x000000);
const COLOR_RISK = new THREE.Color(0xd97706);
const COLOR_SUBMERGED = new THREE.Color(0xdc2626);

/**
 * Highlights hypothetical ground-floor assets in 3D when at risk or submerged.
 */
export class DamageHighlighter {
  constructor(assetTargets, outletLed) {
    this.assetTargets = assetTargets;
    this.outletLed = outletLed;
    this.statusById = {};
  }

  setAssetStatuses(assets = []) {
    const map = {};
    assets.forEach((a) => {
      map[a.id] = a.status;
    });
    this.statusById = map;
  }

  update(elapsedSec) {
    const pulse = 0.35 + 0.35 * Math.sin(elapsedSec * 5.0);

    Object.entries(this.assetTargets).forEach(([id, meshes]) => {
      const st = this.statusById[id] || "safe";
      meshes.forEach((mesh) => {
        if (!mesh.material || !("emissive" in mesh.material)) return;
        if (mesh === this.outletLed) return;
        if (st === "submerged") {
          mesh.material.emissive.copy(COLOR_SUBMERGED);
          mesh.material.emissiveIntensity = pulse;
        } else if (st === "at_risk") {
          mesh.material.emissive.copy(COLOR_RISK);
          mesh.material.emissiveIntensity = 0.25;
        } else {
          mesh.material.emissive.copy(COLOR_SAFE);
          mesh.material.emissiveIntensity = 0;
        }
      });
    });

    if (this.outletLed?.material) {
      const outletSt = this.statusById.outlet || "safe";
      if (outletSt === "submerged") {
        this.outletLed.material.color.setHex(0xef4444);
        this.outletLed.material.emissive.setHex(0xdc2626);
        this.outletLed.material.emissiveIntensity = 0.6 + pulse;
      } else if (outletSt === "at_risk") {
        this.outletLed.material.color.setHex(0xf59e0b);
        this.outletLed.material.emissive.setHex(0xd97706);
        this.outletLed.material.emissiveIntensity = 0.85;
      } else {
        this.outletLed.material.color.setHex(0x22c55e);
        this.outletLed.material.emissive.setHex(0x16a34a);
        this.outletLed.material.emissiveIntensity = 0.7;
      }
    }
  }
}
