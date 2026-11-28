import * as THREE from "three";

/**
 * Physically consistent three-zone 3D water layer (Z-fighting free):
 * 1) Canal water (Z = +3.24 to +7.98, X = -5.96..+5.96): always visible, surface at Y = -freeboardCm / 100.
 * 2) Overland / house flood water (Z = -4.40 to +3.02, X = -5.96..+5.96): ONLY visible when freeboardCm <= 0
 *    (strictly matches waterDepthInHouseCm = 0 whenever freeboard > 0).
 * 3) Separate POPNIX road water (Z = -4.40 to +3.02, X = +6.21..+8.95): ONLY visible when POPNIX signal
 *    is enabled AND road sensors report standing water (> 0 cm). Completely disjoint in X from house lot.
 */
export class WaterLayer {
  constructor(scene) {
    this.targetY = -1.0;
    this.currentY = -1.0;
    this.overtopped = false;
    this.rainIntensity = 0;

    // Separate POPNIX road water state
    this.showRoadWater = false;
    this.roadTargetDepthM = 0;
    this.roadCurrentDepthM = 0;
    this.roadCensored = false;

    // Canal translucent water surface material
    this.surfaceMat = new THREE.MeshPhysicalMaterial({
      color: 0x0ea5e9,
      roughness: 0.2,
      metalness: 0.04,
      transparent: true,
      opacity: 0.78,
      side: THREE.FrontSide,
    });

    // Cutaway canal water volume material (inset below surface, depthWrite off)
    this.volumeMat = new THREE.MeshStandardMaterial({
      color: 0x0369a1,
      roughness: 0.45,
      transparent: true,
      opacity: 0.46,
      depthWrite: false,
      polygonOffset: true,
      polygonOffsetFactor: 2,
      polygonOffsetUnits: 2,
    });

    // Distinct warm amber translucent material for POPNIX road standing water
    this.roadSurfaceMat = new THREE.MeshPhysicalMaterial({
      color: 0xd97706,
      roughness: 0.22,
      metalness: 0.04,
      transparent: true,
      opacity: 0.72,
      side: THREE.FrontSide,
    });

    this.roadVolumeMat = new THREE.MeshStandardMaterial({
      color: 0xb45309,
      roughness: 0.45,
      transparent: true,
      opacity: 0.44,
      depthWrite: false,
      polygonOffset: true,
      polygonOffsetFactor: 2,
      polygonOffsetUnits: 2,
    });

    // Zone 1: Canal water surface (animated sine wave)
    this.canalGeo = new THREE.PlaneGeometry(11.92, 4.62, 32, 14);
    this.canalGeo.rotateX(-Math.PI / 2);
    this.canalMesh = new THREE.Mesh(this.canalGeo, this.surfaceMat);
    this.canalMesh.position.set(0, -1.0, 5.69);
    this.canalMesh.renderOrder = 2;
    scene.add(this.canalMesh);

    // Canal water volume block (top face inset 0.05m below canalMesh)
    this.canalVol = new THREE.Mesh(new THREE.BoxGeometry(11.88, 1.0, 4.58), this.volumeMat);
    this.canalVol.position.set(0, -1.35, 5.69);
    this.canalVol.renderOrder = 1;
    scene.add(this.canalVol);

    // Zone 2: Overland + house flood surface (only visible when freeboard <= 0)
    this.floodGeo = new THREE.PlaneGeometry(11.92, 7.36, 32, 20);
    this.floodGeo.rotateX(-Math.PI / 2);
    this.floodMesh = new THREE.Mesh(this.floodGeo, this.surfaceMat);
    this.floodMesh.position.set(0, 0.04, -0.72);
    this.floodMesh.visible = false;
    this.floodMesh.renderOrder = 2;
    scene.add(this.floodMesh);

    this.floodVol = new THREE.Mesh(new THREE.BoxGeometry(11.88, 1.0, 7.32), this.volumeMat);
    this.floodVol.position.set(0, 0.02, -0.72);
    this.floodVol.visible = false;
    this.floodVol.renderOrder = 1;
    scene.add(this.floodVol);

    // Zone 3: Separate POPNIX road standing water (X = +6.21..+8.95, Z = -4.40..+3.02)
    this.roadGeo = new THREE.PlaneGeometry(2.74, 7.36, 10, 20);
    this.roadGeo.rotateX(-Math.PI / 2);
    this.roadMesh = new THREE.Mesh(this.roadGeo, this.roadSurfaceMat);
    this.roadMesh.position.set(7.58, 0.02, -0.69);
    this.roadMesh.visible = false;
    this.roadMesh.renderOrder = 2;
    scene.add(this.roadMesh);

    this.roadVol = new THREE.Mesh(new THREE.BoxGeometry(2.70, 1.0, 7.32), this.roadVolumeMat);
    this.roadVol.position.set(7.58, 0.0, -0.69);
    this.roadVol.visible = false;
    this.roadVol.renderOrder = 1;
    scene.add(this.roadVol);
  }

  setTarget(freeboardCm, rainVisualMmHr = 0) {
    if (freeboardCm === null || freeboardCm === undefined) return;
    this.targetY = Math.max(-1.55, Math.min(1.05, -freeboardCm / 100));
    this.overtopped = freeboardCm <= 0;
    this.rainIntensity = Math.max(0, Math.min(150, rainVisualMmHr));
  }

  setRoadWater(showRoadWater, roadDepthCm = 0, roadCensored = false) {
    const depth = Number(roadDepthCm) || 0;
    this.showRoadWater = Boolean(showRoadWater && depth > 0);
    this.roadTargetDepthM = this.showRoadWater ? Math.min(0.24, Math.max(0.025, depth / 100)) : 0;
    this.roadCensored = Boolean(roadCensored);
  }

  update(elapsedSec, still = false) {
    // Smooth interpolation along Y
    this.currentY += (this.targetY - this.currentY) * (still ? 1 : 0.12);
    const bedY = -1.64;

    // Color shifts from clear canal blue to muddy teal on overflow
    const targetColor = this.overtopped ? new THREE.Color(0x0d9488) : new THREE.Color(0x0ea5e9);
    this.surfaceMat.color.lerp(targetColor, still ? 1 : 0.08);

    // Update canal surface & inset volume (0.05m gap prevents coplanar Z-fighting)
    this.canalMesh.position.y = this.currentY;
    const volTopY = this.currentY - 0.05;
    const canalVolDepth = volTopY - bedY;
    if (canalVolDepth > 0.02) {
      this.canalVol.visible = true;
      this.canalVol.scale.y = canalVolDepth;
      this.canalVol.position.y = bedY + canalVolDepth / 2;
    } else {
      this.canalVol.visible = false;
    }

    // Subtle vertex ripple scaled by rain
    const amp = still ? 0 : 0.01 + (this.rainIntensity / 150) * 0.02;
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

    if (showOverland) {
      // Keep overland water surface strictly above grass (0.024) and walkway (0.036)
      const floodDepth = Math.max(0.045, this.currentY);
      this.floodMesh.position.y = floodDepth;
      const fVolDepth = floodDepth - 0.04;
      if (fVolDepth > 0.015) {
        this.floodVol.visible = true;
        this.floodVol.scale.y = fVolDepth;
        this.floodVol.position.y = 0.01 + fVolDepth / 2;
      } else {
        this.floodVol.visible = false;
      }
    } else {
      this.floodVol.visible = false;
    }

    // Zone 3: POPNIX Road Water (asphalt top is at Y = -0.020)
    if (!this.showRoadWater) {
      this.roadCurrentDepthM = 0;
      this.roadMesh.visible = false;
      this.roadVol.visible = false;
    } else {
      this.roadCurrentDepthM += (this.roadTargetDepthM - this.roadCurrentDepthM) * (still ? 1 : 0.16);
      const asphaltTopY = -0.02;
      const roadSurfY = asphaltTopY + Math.max(0.025, this.roadCurrentDepthM);
      const roadColor = this.roadCensored ? new THREE.Color(0xc2410c) : new THREE.Color(0xd97706);
      this.roadSurfaceMat.color.lerp(roadColor, still ? 1 : 0.12);

      this.roadMesh.visible = true;
      this.roadMesh.position.y = roadSurfY;

      const rVolDepth = roadSurfY - 0.02 - asphaltTopY;
      if (rVolDepth > 0.015) {
        this.roadVol.visible = true;
        this.roadVol.scale.y = rVolDepth;
        this.roadVol.position.y = asphaltTopY + rVolDepth / 2;
      } else {
        this.roadVol.visible = false;
      }
    }
  }
}
