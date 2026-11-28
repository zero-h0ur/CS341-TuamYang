import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { buildEnvironment } from "./buildEnvironment.js";
import { buildHouse } from "./buildHouse.js";
import { WaterLayer } from "./WaterLayer.js";
import { RainSystem } from "./RainSystem.js";
import { DamageHighlighter } from "./DamageHighlighter.js";

const CAMERA_PRESETS = {
  overview: { pos: [13.4, 9.2, 16.4], target: [1.1, 1.2, 0.5] },
  interior: { pos: [4.2, 2.2, 4.6], target: [-0.4, 0.85, -1.6] },
  canal: { pos: [6.4, 1.8, 6.8], target: [1.5, 0.1, 3.2] },
  road: { pos: [12.8, 3.4, 6.4], target: [7.4, 0.15, 0.0] },
};

export class FloodSceneManager {
  constructor(container) {
    this.container = container;
    this.disposed = false;
    this.clock = new THREE.Clock();
    this.reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

    const width = container.clientWidth || 640;
    const height = container.clientHeight || 420;

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0xe5eee4);
    this.scene.fog = new THREE.FogExp2(0xe5eee4, 0.018);

    this.camera = new THREE.PerspectiveCamera(42, width / height, 0.3, 100);
    this.camera.position.set(...CAMERA_PRESETS.overview.pos);

    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    this.renderer.setSize(width, height);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    container.appendChild(this.renderer.domElement);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = !this.reducedMotion.matches;
    this.controls.dampingFactor = 0.08;
    this.controls.maxPolarAngle = Math.PI / 2 - 0.04;
    this.controls.minDistance = 4.5;
    this.controls.maxDistance = 24;
    this.controls.target.set(...CAMERA_PRESETS.overview.target);

    // Lighting
    this.ambient = new THREE.AmbientLight(0xe5eee4, 0.95);
    this.scene.add(this.ambient);

    this.sun = new THREE.DirectionalLight(0xfffbeb, 1.35);
    this.sun.position.set(10, 16, 12);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(1024, 1024);
    this.sun.shadow.camera.near = 2;
    this.sun.shadow.camera.far = 40;
    this.sun.shadow.camera.left = -10;
    this.sun.shadow.camera.right = 10;
    this.sun.shadow.camera.top = 10;
    this.sun.shadow.camera.bottom = -10;
    this.sun.shadow.bias = -0.0005;
    this.sun.shadow.normalBias = 0.02;
    this.scene.add(this.sun);

    this.fill = new THREE.DirectionalLight(0xc9e1ec, 0.3);
    this.fill.position.set(-8, 5, -6);
    this.scene.add(this.fill);

    // Procedural world
    this.env = buildEnvironment(this.scene);
    this.house = buildHouse(this.scene);
    this.water = new WaterLayer(this.scene);
    this.rain = new RainSystem(this.scene);
    this.highlighter = new DamageHighlighter(this.house.assetTargets, this.house.outletLed);

    this._onResize = this._handleResize.bind(this);
    window.addEventListener("resize", this._onResize);

    this._animate();
  }

  setState({
    freeboardCm,
    floorAboveBankCm,
    rainVisualMmHr,
    cutaway,
    assets,
    active,
    showRoadWater = false,
    roadDepthCm = 0,
    roadDepthCensored = false,
  }) {
    this.house.setCutaway(Boolean(cutaway));
    this.house.updateFloorElevation(floorAboveBankCm);
    this.water.setRoadWater(showRoadWater, roadDepthCm, roadDepthCensored);

    // Update roadside POPNIX sensor beacon color
    if (this.env?.roadBeaconMat) {
      if (!showRoadWater) {
        this.env.roadBeaconMat.color.setHex(0x94a3b8);
        this.env.roadBeaconMat.emissive.setHex(0x475569);
      } else if (roadDepthCm >= 10) {
        this.env.roadBeaconMat.color.setHex(0xf97316);
        this.env.roadBeaconMat.emissive.setHex(0xc2410c);
      } else if (roadDepthCm > 0) {
        this.env.roadBeaconMat.color.setHex(0xfacc15);
        this.env.roadBeaconMat.emissive.setHex(0xa16207);
      } else {
        this.env.roadBeaconMat.color.setHex(0x22c55e);
        this.env.roadBeaconMat.emissive.setHex(0x15803d);
      }
    }

    if (active && freeboardCm !== null && freeboardCm !== undefined) {
      this.water.setTarget(freeboardCm, rainVisualMmHr);
      this.rain.setIntensity(rainVisualMmHr);
      this.highlighter.setAssetStatuses(assets);

      // Subtle sky/light darkening with visual rain intensity
      const rainRatio = Math.max(0, Math.min(1, (rainVisualMmHr || 0) / 150));
      this.sun.intensity = 1.35 - rainRatio * 0.65;
      this.scene.fog.density = 0.016 + rainRatio * 0.022;
    } else {
      this.rain.setIntensity(0);
      this.highlighter.setAssetStatuses([]);
    }
  }

  setCameraPreset(presetName) {
    const p = CAMERA_PRESETS[presetName];
    if (!p) return;
    this.camera.position.set(...p.pos);
    this.controls.target.set(...p.target);
    this.controls.update();
  }

  _handleResize() {
    if (this.disposed || !this.container) return;
    const width = this.container.clientWidth || 640;
    const height = this.container.clientHeight || 420;
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height);
  }

  _animate() {
    if (this.disposed) return;
    this._raf = requestAnimationFrame(() => this._animate());
    const dt = this.clock.getDelta();
    const still = this.reducedMotion.matches;
    const elapsed = still ? 0 : this.clock.elapsedTime;
    this.water.update(elapsed, still);
    if (!still) this.rain.update(dt);
    this.highlighter.update(elapsed);
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  }

  dispose() {
    this.disposed = true;
    cancelAnimationFrame(this._raf);
    window.removeEventListener("resize", this._onResize);
    this.controls.dispose();
    this.renderer.dispose();
    if (this.renderer.domElement.parentNode === this.container) {
      this.container.removeChild(this.renderer.domElement);
    }
  }
}
