import * as THREE from "three";

/**
 * Visual-only 3D rain streaks & overcast sky/fog response.
 * Never adds fabricated water depth inside the house.
 */
export class RainSystem {
  constructor(scene) {
    this.maxDrops = 2400;
    this.activeDrops = 0;
    this.positions = new Float32Array(this.maxDrops * 2 * 3);
    this.velocities = new Float32Array(this.maxDrops);

    for (let i = 0; i < this.maxDrops; i++) {
      this._resetDrop(i, true);
    }

    this.geometry = new THREE.BufferGeometry();
    this.geometry.setAttribute("position", new THREE.BufferAttribute(this.positions, 3));
    this.geometry.setDrawRange(0, 0);

    this.material = new THREE.LineBasicMaterial({
      color: 0xbae6fd,
      transparent: true,
      opacity: 0.48,
    });

    this.lines = new THREE.LineSegments(this.geometry, this.material);
    scene.add(this.lines);
  }

  _resetDrop(i, randomY = false) {
    const x = (Math.random() - 0.5) * 16;
    const y = randomY ? Math.random() * 11 : 9 + Math.random() * 3;
    const z = (Math.random() - 0.5) * 16 + 1;
    const len = 0.28 + Math.random() * 0.22;
    const base = i * 6;
    this.positions[base] = x;
    this.positions[base + 1] = y;
    this.positions[base + 2] = z;
    this.positions[base + 3] = x - 0.04;
    this.positions[base + 4] = y - len;
    this.positions[base + 5] = z;
    this.velocities[i] = 9 + Math.random() * 6;
  }

  setIntensity(mmPerHour) {
    const clamped = Math.max(0, Math.min(150, Number(mmPerHour) || 0));
    this.activeDrops = Math.round((clamped / 150) * this.maxDrops);
    this.geometry.setDrawRange(0, this.activeDrops * 2);
    this.material.opacity = clamped > 0 ? 0.25 + (clamped / 150) * 0.45 : 0;
  }

  update(dtSec) {
    if (this.activeDrops <= 0) return;
    const step = Math.min(dtSec, 0.05);
    for (let i = 0; i < this.activeDrops; i++) {
      const base = i * 6;
      const dy = this.velocities[i] * step;
      this.positions[base + 1] -= dy;
      this.positions[base + 4] -= dy;
      if (this.positions[base + 1] < -0.2) {
        this._resetDrop(i, false);
      }
    }
    this.geometry.attributes.position.needsUpdate = true;
  }
}
