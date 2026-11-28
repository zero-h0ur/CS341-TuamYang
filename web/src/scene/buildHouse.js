import * as THREE from "three";

/**
 * Build a procedural 2-story hypothetical Bangkok canal-side house.
 * Local Y = 0.00 m is the Ground Floor top surface.
 * The house group's world Y is shifted by floorAboveBankCm / 100.
 *
 * Returns { houseGroup, cutawayMeshes, assetTargets, updateFloorElevation }
 */
export function buildHouse(scene) {
  const houseGroup = new THREE.Group();
  houseGroup.name = "hypothetical_house";
  houseGroup.position.set(0, 0.2, -1.8); // default +20 cm above bank

  const cutawayMeshes = [];
  const assetTargets = {};

  // Materials
  const wallMat = new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.82 });
  const wallCutawayMat = new THREE.MeshStandardMaterial({
    color: 0xe2e8f0,
    roughness: 0.75,
    transparent: true,
    opacity: 0.16,
    depthWrite: false,
  });
  const floor1Mat = new THREE.MeshStandardMaterial({ color: 0xf1f5f9, roughness: 0.7 });
  const floor2Mat = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.75 });
  const roofMat = new THREE.MeshStandardMaterial({ color: 0x9a3412, roughness: 0.75 });
  const trimMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.6 });
  const glassMat = new THREE.MeshStandardMaterial({
    color: 0x7dd3fc,
    roughness: 0.15,
    metalness: 0.2,
    transparent: true,
    opacity: 0.55,
  });

  // 1. Dynamic foundation plinth (extends below slab1 so top is at local Y = -0.10, zero Z-fighting with slab1)
  const plinth = new THREE.Mesh(
    new THREE.BoxGeometry(5.46, 1.3, 4.46),
    new THREE.MeshStandardMaterial({ color: 0x475569, roughness: 0.9 })
  );
  plinth.position.set(0, -0.75, 0);
  plinth.receiveShadow = true;
  houseGroup.add(plinth);

  // Ground floor slab (top at local Y = 0.00 m, bottom at -0.10 m)
  const slab1 = new THREE.Mesh(new THREE.BoxGeometry(5.5, 0.1, 4.5), floor1Mat);
  slab1.position.set(0, -0.05, 0);
  slab1.receiveShadow = true;
  houseGroup.add(slab1);

  // Front entrance steps (3 steps descending from local Y=0)
  const stepMat = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.85 });
  const stepsGroup = new THREE.Group();
  [
    { y: -0.04, z: 2.42, h: 0.08 },
    { y: -0.12, z: 2.72, h: 0.08 },
    { y: -0.2, z: 3.02, h: 0.08 },
  ].forEach((s) => {
    const step = new THREE.Mesh(new THREE.BoxGeometry(1.7, s.h, 0.32), stepMat);
    step.position.set(0, s.y, s.z);
    step.receiveShadow = true;
    stepsGroup.add(step);
  });
  houseGroup.add(stepsGroup);

  // 2. Ground Floor Walls (local Y = 0.0 to 2.8 m)
  // Back wall
  const backWall = new THREE.Mesh(new THREE.BoxGeometry(5.4, 2.8, 0.16), wallMat);
  backWall.position.set(0, 1.4, -2.17);
  backWall.castShadow = true;
  backWall.receiveShadow = true;
  houseGroup.add(backWall);

  // Left wall (solid — holds electrical outlet!)
  const leftWall = new THREE.Mesh(new THREE.BoxGeometry(0.16, 2.8, 4.5), wallMat);
  leftWall.position.set(-2.62, 1.4, 0);
  leftWall.castShadow = true;
  leftWall.receiveShadow = true;
  houseGroup.add(leftWall);

  // Right wall (cutaway-capable so camera from front-right sees inside)
  const rightWall = new THREE.Mesh(new THREE.BoxGeometry(0.16, 2.8, 4.5), wallCutawayMat.clone());
  rightWall.position.set(2.62, 1.4, 0);
  houseGroup.add(rightWall);
  cutawayMeshes.push(rightWall);

  // Front wall panels around door (cutaway-capable)
  const frontLeft = new THREE.Mesh(new THREE.BoxGeometry(2.05, 2.8, 0.16), wallCutawayMat.clone());
  frontLeft.position.set(-1.6, 1.4, 2.17);
  const frontRight = new THREE.Mesh(new THREE.BoxGeometry(2.05, 2.8, 0.16), wallCutawayMat.clone());
  frontRight.position.set(1.6, 1.4, 2.17);
  const frontHeader = new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.72, 0.16), wallCutawayMat.clone());
  frontHeader.position.set(0, 2.44, 2.17);
  houseGroup.add(frontLeft, frontRight, frontHeader);
  cutawayMeshes.push(frontLeft, frontRight, frontHeader);

  // Corner structural columns (always solid for crisp silhouette)
  [
    [-2.62, 2.17],
    [2.62, 2.17],
    [-2.62, -2.17],
    [2.62, -2.17],
  ].forEach(([cx, cz]) => {
    const col = new THREE.Mesh(new THREE.BoxGeometry(0.22, 2.8, 0.22), trimMat);
    col.position.set(cx, 1.4, cz);
    houseGroup.add(col);
  });

  // 3. Interior Ground Floor Assets (each registered in assetTargets for DamageHighlighter)

  // (a) Rug: raised slightly (bottom at +0.003 m) to avoid coplanar floor contact
  const rugMat = new THREE.MeshStandardMaterial({ color: 0x3b82f6, roughness: 0.95 });
  const rug = new THREE.Mesh(new THREE.BoxGeometry(2.0, 0.03, 1.5), rugMat);
  rug.position.set(-0.2, 0.018, 0.2);
  houseGroup.add(rug);
  assetTargets.rug = [rug];

  // (b) Front Wooden Door: local Y = 0.00 to 2.05 m (10-20 cm threshold)
  const doorMat = new THREE.MeshStandardMaterial({ color: 0x92400e, roughness: 0.7 });
  const door = new THREE.Mesh(new THREE.BoxGeometry(1.06, 2.04, 0.08), doorMat);
  door.position.set(0, 1.02, 2.17);
  const knob = new THREE.Mesh(
    new THREE.SphereGeometry(0.05, 10, 10),
    new THREE.MeshStandardMaterial({ color: 0xfbbf24, metalness: 0.7, roughness: 0.3 })
  );
  knob.position.set(0.38, 0.95, 2.24);
  houseGroup.add(door, knob);
  assetTargets.door = [door];

  // (c) Coffee Table & TV Stand: legs 0.00-0.40 m (15-30 cm threshold)
  const woodMat = new THREE.MeshStandardMaterial({ color: 0xb45309, roughness: 0.65 });
  const tableGroup = new THREE.Group();
  const tableTop = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.06, 0.65), woodMat);
  tableTop.position.set(-0.2, 0.42, 0.35);
  tableGroup.add(tableTop);
  [
    [-0.68, 0.08],
    [0.28, 0.08],
    [-0.68, 0.62],
    [0.28, 0.62],
  ].forEach(([lx, lz]) => {
    const leg = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.4, 0.06), woodMat);
    leg.position.set(lx, 0.2, lz);
    tableGroup.add(leg);
  });
  // TV Stand on right side
  const tvStand = new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.42, 0.45), woodMat);
  tvStand.position.set(1.65, 0.21, -0.35);
  tableGroup.add(tvStand);
  houseGroup.add(tableGroup);
  assetTargets.table = [tableTop, tvStand];

  // (d) Living Room Sofa: base 0.08 m, seat 0.40 m, back 0.85 m (20-40 cm threshold)
  const sofaMat = new THREE.MeshStandardMaterial({ color: 0x0f766e, roughness: 0.85 });
  const sofaBase = new THREE.Mesh(new THREE.BoxGeometry(1.9, 0.34, 0.82), sofaMat);
  sofaBase.position.set(-0.2, 0.25, -0.95);
  const sofaBack = new THREE.Mesh(new THREE.BoxGeometry(1.9, 0.52, 0.22), sofaMat);
  sofaBack.position.set(-0.2, 0.62, -1.25);
  const sofaArmL = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.5, 0.82), sofaMat);
  sofaArmL.position.set(-1.05, 0.35, -0.95);
  const sofaArmR = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.5, 0.82), sofaMat);
  sofaArmR.position.set(0.65, 0.35, -0.95);
  houseGroup.add(sofaBase, sofaBack, sofaArmL, sofaArmR);
  assetTargets.sofa = [sofaBase, sofaBack, sofaArmL, sofaArmR];

  // (e) Ground-Floor Wall Electrical Outlet at local Y = 0.30 m (hypothetical 30 cm)
  const outletPlateMat = new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.4 });
  const outletPlate = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.16, 0.14), outletPlateMat);
  outletPlate.position.set(-2.52, 0.3, 0.45);
  const outletLedMat = new THREE.MeshStandardMaterial({
    color: 0x22c55e,
    emissive: 0x16a34a,
    emissiveIntensity: 0.9,
  });
  const outletLed = new THREE.Mesh(new THREE.SphereGeometry(0.045, 10, 10), outletLedMat);
  outletLed.position.set(-2.48, 0.36, 0.45);
  houseGroup.add(outletPlate, outletLed);
  assetTargets.outlet = [outletPlate, outletLed];

  // (f) Lower Appliances: Refrigerator (left-back) + TV on stand (right)
  const fridgeMat = new THREE.MeshStandardMaterial({ color: 0xdbeafe, roughness: 0.35, metalness: 0.25 });
  const fridge = new THREE.Mesh(new THREE.BoxGeometry(0.72, 1.62, 0.7), fridgeMat);
  fridge.position.set(-2.05, 0.86, -1.5);
  const tvMat = new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.2, metalness: 0.4 });
  const tv = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.65, 1.05), tvMat);
  tv.position.set(1.65, 0.78, -0.35);
  houseGroup.add(fridge, tv);
  assetTargets.appliance = [fridge, tv];

  // Interior stairs to Floor 2 (back-right corner)
  const stairMat = new THREE.MeshStandardMaterial({ color: 0x78716c, roughness: 0.8 });
  for (let i = 0; i < 8; i++) {
    const st = new THREE.Mesh(new THREE.BoxGeometry(0.75, 0.14, 0.28), stairMat);
    st.position.set(2.05, 0.2 + i * 0.32, -1.8 + i * 0.24);
    houseGroup.add(st);
  }

  // 4. Second Floor (local Y = 2.8 to 5.4 m)
  const slab2 = new THREE.Mesh(new THREE.BoxGeometry(5.7, 0.16, 4.8), floor2Mat);
  slab2.position.set(0, 2.84, 0.08);
  slab2.castShadow = true;
  houseGroup.add(slab2);

  const floor2Body = new THREE.Mesh(new THREE.BoxGeometry(5.4, 2.4, 4.4), wallMat);
  floor2Body.position.set(0, 4.12, -0.05);
  floor2Body.castShadow = true;
  floor2Body.receiveShadow = true;
  houseGroup.add(floor2Body);

  // Floor 2 front windows
  [-1.35, 1.35].forEach((wx) => {
    const win = new THREE.Mesh(new THREE.BoxGeometry(1.15, 1.05, 0.08), glassMat);
    win.position.set(wx, 4.2, 2.17);
    houseGroup.add(win);
  });

  // Balcony railing on Floor 2 front
  const rail = new THREE.Mesh(new THREE.BoxGeometry(5.6, 0.06, 0.06), trimMat);
  rail.position.set(0, 3.65, 2.45);
  houseGroup.add(rail);
  [-2.6, -1.3, 0, 1.3, 2.6].forEach((rx) => {
    const post = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.8, 0.06), trimMat);
    post.position.set(rx, 3.25, 2.45);
    houseGroup.add(post);
  });

  // 5. Gable Roof (ExtrudeGeometry triangular prism)
  const roofShape = new THREE.Shape();
  roofShape.moveTo(-3.15, 0);
  roofShape.lineTo(0, 1.65);
  roofShape.lineTo(3.15, 0);
  roofShape.closePath();

  const roofGeo = new THREE.ExtrudeGeometry(roofShape, {
    depth: 5.1,
    bevelEnabled: false,
  });
  roofGeo.translate(0, 0, -2.55);
  const roof = new THREE.Mesh(roofGeo, roofMat);
  roof.position.set(0, 5.32, 0);
  roof.castShadow = true;
  houseGroup.add(roof);

  scene.add(houseGroup);

  function setCutaway(enabled) {
    cutawayMeshes.forEach((m) => {
      m.material.opacity = enabled ? 0.14 : 0.98;
      m.material.depthWrite = !enabled;
      m.material.needsUpdate = true;
    });
  }

  function updateFloorElevation(floorAboveBankCm) {
    houseGroup.position.y = floorAboveBankCm / 100;
  }

  return {
    houseGroup,
    cutawayMeshes,
    assetTargets,
    outletLed,
    setCutaway,
    updateFloorElevation,
  };
}
