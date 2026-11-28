import * as THREE from "three";

/**
 * Build procedural canal, concrete embankment (Y = 0.0 m), front yard,
 * water gauge pole (marked every 10 cm with real tier color bands), and foliage.
 */
export function buildEnvironment(scene) {
  const envGroup = new THREE.Group();
  envGroup.name = "environment";

  // 1. Sub-base / diorama earth block
  const earthGeo = new THREE.BoxGeometry(12, 1.8, 12.6);
  const earthMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.95 });
  const earth = new THREE.Mesh(earthGeo, earthMat);
  earth.position.set(0, -0.9, -1.0);
  earth.receiveShadow = true;
  envGroup.add(earth);

  // 2. Front yard & house lot ground surface (Y = 0.00 m = bank crest)
  const yardGeo = new THREE.BoxGeometry(12, 0.08, 8.2);
  const yardMat = new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.9 });
  const yard = new THREE.Mesh(yardGeo, yardMat);
  yard.position.set(0, -0.04, -0.9);
  yard.receiveShadow = true;
  envGroup.add(yard);

  // Grass strips beside walkway
  const grassMat = new THREE.MeshStandardMaterial({ color: 0x3f6212, roughness: 0.95 });
  [-4.1, 4.1].forEach((xPos) => {
    const grass = new THREE.Mesh(new THREE.BoxGeometry(3.4, 0.04, 2.4), grassMat);
    grass.position.set(xPos, 0.01, 1.8);
    grass.receiveShadow = true;
    envGroup.add(grass);
  });

  // Concrete walkway from bank to front steps
  const walkMat = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.85 });
  const walkway = new THREE.Mesh(new THREE.BoxGeometry(2.1, 0.03, 2.6), walkMat);
  walkway.position.set(0, 0.015, 1.85);
  walkway.receiveShadow = true;
  envGroup.add(walkway);

  // 3. Canal bed (Z = +3.2 to +8.0, Y = -1.65 m)
  const bedGeo = new THREE.BoxGeometry(12, 0.2, 4.8);
  const bedMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 1.0 });
  const bed = new THREE.Mesh(bedGeo, bedMat);
  bed.position.set(0, -1.75, 5.6);
  envGroup.add(bed);

  // Concrete canal embankment wall at Z = +3.2 (Y = -1.65 to 0.00)
  const bankWall = new THREE.Mesh(
    new THREE.BoxGeometry(12, 1.7, 0.35),
    new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.8 })
  );
  bankWall.position.set(0, -0.85, 3.2);
  bankWall.castShadow = true;
  bankWall.receiveShadow = true;
  envGroup.add(bankWall);

  // Coping / bank crest highlight strip at Y = 0.00
  const coping = new THREE.Mesh(
    new THREE.BoxGeometry(12, 0.07, 0.44),
    new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.7 })
  );
  coping.position.set(0, 0.02, 3.2);
  coping.receiveShadow = true;
  envGroup.add(coping);

  // 4. Water Gauge Pole at canal bank (X = 3.2, Z = 3.48)
  // Y = -1.5..+1.0 m -> colored by real tier bands
  const gaugeGroup = new THREE.Group();
  gaugeGroup.position.set(3.2, 0, 3.48);

  const bands = [
    { y0: -1.5, y1: -1.0, color: 0x16a34a }, // NORMAL (> +100 cm)
    { y0: -1.0, y1: -0.5, color: 0xd97706 }, // WATCH (+50..+100 cm)
    { y0: -0.5, y1: 0.0, color: 0xea580c },  // HIGH_ALERT (0..+50 cm)
    { y0: 0.0, y1: 1.0, color: 0xdc2626 },   // CRITICAL_OVERFLOW (<= 0 cm)
  ];
  bands.forEach((b) => {
    const h = b.y1 - b.y0;
    const seg = new THREE.Mesh(
      new THREE.BoxGeometry(0.14, h, 0.14),
      new THREE.MeshStandardMaterial({ color: b.color, roughness: 0.5 })
    );
    seg.position.y = b.y0 + h / 2;
    gaugeGroup.add(seg);
  });

  // White tick marks every 20 cm + thicker mark at Y = 0.0 (bank crest)
  const tickMat = new THREE.MeshBasicMaterial({ color: 0xffffff });
  for (let cm = -140; cm <= 100; cm += 20) {
    const isZero = cm === 0;
    const tick = new THREE.Mesh(
      new THREE.BoxGeometry(isZero ? 0.24 : 0.17, isZero ? 0.035 : 0.015, 0.17),
      tickMat
    );
    tick.position.y = cm / 100;
    gaugeGroup.add(tick);
  }
  envGroup.add(gaugeGroup);

  // 5. Simple low-poly trees on sides
  const trunkMat = new THREE.MeshStandardMaterial({ color: 0x78350f, roughness: 0.9 });
  const leafMat = new THREE.MeshStandardMaterial({ color: 0x15803d, roughness: 0.85 });
  [
    [-4.6, 1.9, 1.0],
    [4.7, 1.7, 0.85],
    [-4.8, -3.2, 1.15],
  ].forEach(([tx, tz, sc]) => {
    const tree = new THREE.Group();
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.12 * sc, 0.16 * sc, 1.1 * sc, 7), trunkMat);
    trunk.position.y = 0.55 * sc;
    trunk.castShadow = true;
    const crown = new THREE.Mesh(new THREE.ConeGeometry(0.75 * sc, 1.6 * sc, 7), leafMat);
    crown.position.y = 1.65 * sc;
    crown.castShadow = true;
    tree.add(trunk, crown);
    tree.position.set(tx, 0, tz);
    envGroup.add(tree);
  });

  scene.add(envGroup);
  return envGroup;
}
