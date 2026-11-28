import * as THREE from "three";

/**
 * Physically consistent two-zone 3D water layer:
 * 1) Canal water (Z = +3.2 to +8.0): always visible, surface at Y = -freeboardCm / 100.
 * 2) Overland / house flood water (Z = -4.5 to +3.2): ONLY visible when freeboardCm <= 0
 *    (strictly matches waterDepthInHouseCm = 0 whenever freeboard > 0).
 */
export class WaterLayer {
  constructor(scene) {
    this.targetY = -1.0;
    this.currentY = -1.0;
    this.overtopped = false;
    this.rainIntensity = 0;

    // Shared translucent water surface material
    this.surfaceMat = new THREE.MeshPhysicalMaterial({
      color: 0x0ea5e9,
      roughness: 0.18,
      metalness: 0.05,
      transparent: true,
      opacity: 0.72,
      side: THREE.DoubleSide,
    });

    this.volumeMat = new THREE.MeshStandardMaterial({
      color: 0x0369a1,
      roughness: 0.4,
      transparent: true,
      opacity: 0.48,
    });

    // Zone 1: Canal water surface (animated sine wave)
    this.canalGeo = new THREE.PlaneGeometry(11.96, 4.76, 36, 16);
    this.canalGeo.rotateX(-Math.PI / 2);
    this.canalMesh = new THREE.Mesh(this.canalGeo, this.surfaceMat);
    this.canalMesh.position.set(0, -1.0, 5.6);
    scene.add(this.canalMesh);

    // Canal water volume block (diorama cutaway)
    this.canalVol = new THREE.Mesh(new THREE.BoxGeometry(11.94, 1.0, 4.74), this.volumeMat);
    this.canalVol.position.set(0, -1.3, 5.6);
    scene.add(this.canalVol);

    // Zone 2: Overland + house flood surface (only visible when freeboard <= 0)
    this.floodGeo = new THREE.PlaneGeometry(11.96, 7.8, 36, 24);
    this.floodGeo.rotateX(-Math.PI / 2);
    this.floodMesh = new THREE.Mesh(this.floodGeo, this.surfaceMat);
    this.floodMesh.position.set(0, 0.01, -0.7);
    this.floodMesh.visible = false;
    scene.add(this.floodMesh);

    this.floodVol = new THREE.Mesh(new THREE.BoxGeometry(11.94, 0.1, 7.78), this.volumeMat);
    this.floodVol.position.set(0, 0, -0.7);
    this.floodVol.visible = false;
    scene.add(this.floodVol);
  }

  setTarget(freeboardCm, rainVisualMmHr = 0) {
    if (freeboardCm === null || freeboardCm === undefined) return;
    this.targetY = Math.max(-1.55, Math.min(1.05, -freeboardCm / 100));
    this.overtopped = freeboardCm <= 0;
    this.rainIntensity = Math.max(0, Math.min(150, rainVisualMmHr));
  }

  update(elapsedSec, still = false) {
    // Smooth interpolation along Y
    this.currentY += (this.targetY - this.currentY) * (still ? 1 : 0.12);
    const bedY = -1.65;

    // Color shifts from clear canal blue to muddy teal-amber on overflow
    const targetColor = this.overtopped ? new THREE.Color(0x0d9488) : new THREE.Color(0x0ea5e9);
    this.surfaceMat.color.lerp(targetColor, still ? 1 : 0.08);

    // Update canal surface & volume
    this.canalMesh.position.y = this.currentY;
    const canalDepth = Math.max(0.05, this.currentY - bedY);
    this.canalVol.scale.y = canalDepth;
    this.canalVol.position.y = bedY + canalDepth / 2;

    // Subtle vertex ripple scaled by rain
    const amp = still ? 0 : 0.012 + (this.rainIntensity / 150) * 0.025;
    const pos = this.canalGeo.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i);
      const z = pos.getZ(i);
      pos.setY(i, Math.sin(x * 1.4 + elapsedSec * 2.2) * Math.cos(z * 1.3 + elapsedSec * 1.8) * amp);
    }
    pos.needsUpdate = true;

    // Overland flood water ONLY visible when water overtops bank (Y > 0.002 and overtopped)
    const showOverland = this.overtopped && this.currentY > -0.002;
    this.floodMesh.visible = showOverland;
    this.floodVol.visible = showOverland;

    if (showOverland) {
      const floodDepth = Math.max(0.015, this.currentY);
      this.floodMesh.position.y = floodDepth;
      this.floodVol.scale.y = floodDepth / 0.1;
      this.floodVol.position.y = floodDepth / 2;
    }
  }
}
