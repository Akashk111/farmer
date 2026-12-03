// Full-screen Three.js 3D Agricultural Sunrise Hero Scene (Realistic Soil Texture & Curved Crop Tufts)
(function () {
  function createHeroSoilTexture() {
    const size = 256;
    const cnv = document.createElement('canvas');
    cnv.width = cnv.height = size;
    const ctx = cnv.getContext('2d');
    const img = ctx.createImageData(size, size);

    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        const u = x / size;
        const v = y / size;
        const n =
          0.5 * Math.sin(u * Math.PI * 10) * Math.cos(v * Math.PI * 10) +
          0.5;
        const grit = Math.abs(Math.sin(x * 12.9898 + y * 78.233) * 43758.5453) % 1;
        const furrow = (Math.sin(v * Math.PI * 8) + 1) * 0.5;
        const mix = n * 0.4 + grit * 0.25 + furrow * 0.35;

        const r = Math.round(34 + mix * 42);
        const g = Math.round(58 + mix * 48);
        const b = Math.round(28 + mix * 22);
        const idx = (y * size + x) * 4;
        img.data[idx] = r;
        img.data[idx + 1] = g;
        img.data[idx + 2] = b;
        img.data[idx + 3] = 255;
      }
    }
    ctx.putImageData(img, 0, 0);
    const tex = new THREE.CanvasTexture(cnv);
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(16, 16);
    tex.encoding = THREE.sRGBEncoding;
    return tex;
  }

  function buildRealisticTuftGeometry() {
    const positions = [];
    const colors = [];
    const indices = [];
    const cBase = new THREE.Color(0x14532d);
    const cTip = new THREE.Color(0x84cc16);
    const cPanicle = new THREE.Color(0xeab308);

    // 6 slender arching rice leaves per clump
    const blades = 6;
    for (let b = 0; b < blades; b++) {
      const yaw = (b / blades) * Math.PI * 2 + (b % 2) * 0.28;
      const cy = Math.cos(yaw);
      const sy = Math.sin(yaw);
      const segs = 5;
      const baseV = positions.length / 3;

      for (let s = 0; s <= segs; s++) {
        const t = s / segs;
        const w = 0.038 * (1 - t * 0.88);
        const out = 0.03 * t + 0.22 * t * t;
        const up = t * 0.92 - 0.22 * t * t * t;
        const col = cBase.clone().lerp(cTip, t);

        [-w, w].forEach((lx) => {
          const wx = lx * cy - out * sy;
          const wz = lx * sy + out * cy;
          positions.push(wx, up, wz);
          colors.push(col.r, col.g, col.b);
        });
      }
      for (let s = 0; s < segs; s++) {
        const a = baseV + s * 2;
        indices.push(a, a + 2, a + 1, a + 1, a + 2, a + 3);
      }
    }

    // 2 drooping golden rice grain panicles per clump
    for (let p = 0; p < 2; p++) {
      const yaw = p * 2.7 + 0.5;
      const cy = Math.cos(yaw);
      const sy = Math.sin(yaw);
      const baseV = positions.length / 3;
      const segs = 4;
      for (let s = 0; s <= segs; s++) {
        const t = s / segs;
        const w = 0.028 * Math.sin(t * Math.PI * 0.85 + 0.2);
        const out = 0.05 + t * 0.16;
        const up = 0.68 + Math.sin(t * Math.PI) * 0.14 - t * 0.12;
        const col = cTip.clone().lerp(cPanicle, t);
        [-w, w].forEach((lx) => {
          positions.push(lx * cy - out * sy, up, lx * sy + out * cy);
          colors.push(col.r, col.g, col.b);
        });
      }
      for (let s = 0; s < segs; s++) {
        const a = baseV + s * 2;
        indices.push(a, a + 2, a + 1, a + 1, a + 2, a + 3);
      }
    }

    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    geo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
    geo.setIndex(indices);
    geo.computeVertexNormals();
    return geo;
  }

  function showWebGLFallback() {
    const fb = document.getElementById('heroFallbackImg');
    const cnv = document.getElementById('hero3dCanvas');
    if (fb) fb.classList.remove('d-none');
    if (cnv) cnv.classList.add('d-none');
  }

  function initHero3D() {
    const canvas = document.getElementById('hero3dCanvas');
    if (!canvas || typeof THREE === 'undefined') {
      showWebGLFallback();
      return;
    }

    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: 'high-performance' });
    } catch (e) {
      showWebGLFallback();
      return;
    }

    const container = canvas.parentElement;
    const width = container.clientWidth || window.innerWidth;
    const height = container.clientHeight || window.innerHeight;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height, false);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.08;
    renderer.outputEncoding = THREE.sRGBEncoding;

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0xdcfce7, 0.012);

    const camera = new THREE.PerspectiveCamera(46, width / height, 0.1, 220);
    camera.position.set(-4.2, 4.3, 14.8);

    // 1. Bright Sunny Morning Sky Dome
    const skyGeo = new THREE.SphereGeometry(120, 32, 24);
    const skyMat = new THREE.ShaderMaterial({
      side: THREE.BackSide,
      depthWrite: false,
      uniforms: {
        topColor: { value: new THREE.Color(0x0ea5e9) },
        midColor: { value: new THREE.Color(0xbae6fd) },
        horizonColor: { value: new THREE.Color(0xfef9c3) },
      },
      vertexShader: `
        varying vec3 vWorldPos;
        void main() {
          vec4 wp = modelMatrix * vec4(position, 1.0);
          vWorldPos = wp.xyz;
          gl_Position = projectionMatrix * viewMatrix * wp;
        }
      `,
      fragmentShader: `
        uniform vec3 topColor;
        uniform vec3 midColor;
        uniform vec3 horizonColor;
        varying vec3 vWorldPos;
        void main() {
          float h = normalize(vWorldPos).y;
          vec3 col = mix(horizonColor, midColor, smoothstep(-0.04, 0.28, h));
          col = mix(col, topColor, smoothstep(0.25, 0.85, h));
          gl_FragColor = vec4(col, 1.0);
        }
      `,
    });
    scene.add(new THREE.Mesh(skyGeo, skyMat));

    // Sunrise Sun Orb & Glow
    const sunOrb = new THREE.Mesh(
      new THREE.SphereGeometry(3.4, 24, 24),
      new THREE.MeshBasicMaterial({ color: 0xfef08a })
    );
    sunOrb.position.set(18, 13, -46);
    scene.add(sunOrb);

    const sunHalo = new THREE.Mesh(
      new THREE.SphereGeometry(5.8, 24, 24),
      new THREE.MeshBasicMaterial({ color: 0xeab308, transparent: true, opacity: 0.24 })
    );
    sunHalo.position.copy(sunOrb.position);
    scene.add(sunHalo);

    // Lighting
    scene.add(new THREE.HemisphereLight(0xfef9c3, 0x14532d, 0.74));

    const sunLight = new THREE.DirectionalLight(0xffe699, 1.65);
    sunLight.position.set(18, 16, -24);
    sunLight.castShadow = true;
    sunLight.shadow.mapSize.width = 1024;
    sunLight.shadow.mapSize.height = 1024;
    sunLight.shadow.camera.near = 1;
    sunLight.shadow.camera.far = 90;
    sunLight.shadow.camera.left = -28;
    sunLight.shadow.camera.right = 28;
    sunLight.shadow.camera.top = 24;
    sunLight.shadow.camera.bottom = -24;
    scene.add(sunLight);

    const fillLight = new THREE.DirectionalLight(0xdcfce7, 0.45);
    fillLight.position.set(-14, 8, 14);
    scene.add(fillLight);

    // 2. Rolling 3D Farmland Terrain with Soil Texture & Furrows
    function terrainHeight(x, z) {
      const hill = Math.sin(x * 0.08) * Math.cos(z * 0.08) * 1.45;
      const ridge = z < -12 ? Math.pow((-12 - z) * 0.09, 1.5) * 1.6 : 0;
      const furrow = Math.sin(z * 2.2) * 0.065;
      return hill + ridge + furrow - 0.5;
    }

    const groundGeo = new THREE.PlaneGeometry(110, 110, 72, 72);
    groundGeo.rotateX(-Math.PI / 2);
    const posAttr = groundGeo.attributes.position;
    const colors = [];
    const cDark = new THREE.Color(0x1f4b2c);
    const cMid = new THREE.Color(0x2d6a3e);
    const cSoil = new THREE.Color(0x4a3520);

    for (let i = 0; i < posAttr.count; i++) {
      const x = posAttr.getX(i);
      const z = posAttr.getZ(i);
      posAttr.setY(i, terrainHeight(x, z));

      const ridgeFactor = (Math.sin(z * 2.2) + 1) * 0.5;
      const col = cDark.clone().lerp(cMid, ridgeFactor * 0.55);
      if (ridgeFactor < 0.28 && z > -15) col.lerp(cSoil, 0.55);
      colors.push(col.r, col.g, col.b);
    }
    groundGeo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
    groundGeo.computeVertexNormals();

    const groundTex = createHeroSoilTexture();
    const groundMesh = new THREE.Mesh(
      groundGeo,
      new THREE.MeshStandardMaterial({
        map: groundTex,
        vertexColors: true,
        roughness: 0.92,
        metalness: 0.02,
      })
    );
    groundMesh.receiveShadow = true;
    scene.add(groundMesh);

    // 2b. Small Shimmering Water Irrigation Channel running across the paddy fields
    const channelGeo = new THREE.PlaneGeometry(48, 1.35, 24, 2);
    channelGeo.rotateX(-Math.PI / 2);
    const chPos = channelGeo.attributes.position;
    for (let i = 0; i < chPos.count; i++) {
      const cx = chPos.getX(i);
      const cz = chPos.getZ(i) + 1.8;
      chPos.setZ(i, cz);
      chPos.setY(i, terrainHeight(cx, cz) + 0.11);
    }
    channelGeo.computeVertexNormals();
    const channelWaterMat = new THREE.MeshStandardMaterial({
      color: 0x1d7874,
      roughness: 0.12,
      metalness: 0.38,
      transparent: true,
      opacity: 0.82,
    });
    const irrigationChannel = new THREE.Mesh(channelGeo, channelWaterMat);
    irrigationChannel.receiveShadow = true;
    scene.add(irrigationChannel);

    // 3. Multiple Rows of Realistic Curved Multi-Blade Crop Tufts
    const tuftGeo = buildRealisticTuftGeometry();
    const tuftMat = new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.65,
      side: THREE.DoubleSide,
    });

    const cropPositions = [];
    for (let row = -15; row <= 12; row += 1.4) {
      for (let col = -21; col <= 21; col += 0.85) {
        if (Math.abs(col - 3.2) < 1.35 && Math.abs(row - 4.2) < 1.5) continue;
        const jx = col + (Math.random() - 0.5) * 0.25;
        const jz = row + (Math.random() - 0.5) * 0.18;
        cropPositions.push({
          x: jx,
          y: terrainHeight(jx, jz),
          z: jz,
          scale: 0.8 + Math.random() * 0.45,
          rotY: Math.random() * Math.PI * 2,
          phase: jx * 0.35 + jz * 0.25,
        });
      }
    }

    const cropMesh = new THREE.InstancedMesh(tuftGeo, tuftMat, cropPositions.length);
    cropMesh.castShadow = true;
    cropMesh.receiveShadow = true;
    const dummy = new THREE.Object3D();
    cropPositions.forEach((p, idx) => {
      dummy.position.set(p.x, p.y, p.z);
      dummy.rotation.set(0, p.rotY, 0);
      dummy.scale.set(p.scale, p.scale, p.scale);
      dummy.updateMatrix();
      cropMesh.setMatrixAt(idx, dummy.matrix);
    });
    scene.add(cropMesh);

    // 4. Realistic Coconut Palms (curved ringed trunks, coconuts, & feathery multi-leaflet fronds)
    const trees = [];
    function buildPalmFrondGeometry(scale) {
      const positions = [];
      const colors = [];
      const indices = [];
      const cMid = new THREE.Color(0x166534);
      const cLeaf = new THREE.Color(0x22c55e);

      const leaflets = 14;
      for (let i = 1; i <= leaflets; i++) {
        const t = i / leaflets;
        const spineX = t * 2.4 * scale;
        const spineY = (Math.sin(t * Math.PI * 0.85) * 0.55 - t * t * 0.65) * scale;
        const span = Math.sin(t * Math.PI) * 0.42 * scale + 0.08 * scale;

        [-1, 1].forEach((side) => {
          const baseV = positions.length / 3;
          const col = cMid.clone().lerp(cLeaf, t);
          positions.push(spineX, spineY, 0);
          colors.push(cMid.r, cMid.g, cMid.b);
          positions.push(spineX + 0.08 * scale, spineY - 0.03 * scale, side * span * 0.5);
          colors.push(col.r, col.g, col.b);
          positions.push(spineX + 0.16 * scale, spineY - 0.14 * scale, side * span);
          colors.push(cLeaf.r, cLeaf.g, cLeaf.b);
          positions.push(spineX + 0.02 * scale, spineY - 0.02 * scale, 0.03 * side * scale);
          colors.push(cMid.r, cMid.g, cMid.b);
          indices.push(baseV, baseV + 1, baseV + 2, baseV, baseV + 2, baseV + 3);
        });
      }
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
      g.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
      g.setIndex(indices);
      g.computeVertexNormals();
      return g;
    }

    const sharedFrondGeo = buildPalmFrondGeometry(1.0);
    const frondMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.68, side: THREE.DoubleSide });

    function createPalmTree(x, z, scale) {
      const grp = new THREE.Group();
      grp.position.set(x, terrainHeight(x, z), z);

      const trunkCurve = new THREE.CatmullRomCurve3([
        new THREE.Vector3(0, 0, 0),
        new THREE.Vector3(0.15 * scale, 1.6 * scale, 0.06 * scale),
        new THREE.Vector3(0.38 * scale, 3.2 * scale, 0.1 * scale),
        new THREE.Vector3(0.42 * scale, 4.5 * scale, 0.05 * scale),
      ]);
      const trunk = new THREE.Mesh(
        new THREE.TubeGeometry(trunkCurve, 10, 0.2 * scale, 8, false),
        new THREE.MeshStandardMaterial({ color: 0x6b4c35, roughness: 0.92 })
      );
      trunk.castShadow = true;
      grp.add(trunk);

      const crown = new THREE.Group();
      crown.position.set(0.42 * scale, 4.45 * scale, 0.05 * scale);

      // Coconut cluster under fronds
      const nutMat = new THREE.MeshStandardMaterial({ color: 0x4d7c0f, roughness: 0.72 });
      for (let n = 0; n < 4; n++) {
        const na = (n / 4) * Math.PI * 2;
        const nut = new THREE.Mesh(new THREE.SphereGeometry(0.14 * scale, 7, 7), nutMat);
        nut.position.set(Math.cos(na) * 0.2 * scale, -0.18 * scale, Math.sin(na) * 0.2 * scale);
        crown.add(nut);
      }

      for (let i = 0; i < 10; i++) {
        const pivot = new THREE.Group();
        pivot.rotation.y = (i / 10) * Math.PI * 2;
        pivot.rotation.z = (i % 2 === 0 ? 0.12 : -0.06);
        const frond = new THREE.Mesh(sharedFrondGeo, frondMat);
        frond.scale.set(scale, scale, scale);
        frond.castShadow = true;
        pivot.add(frond);
        crown.add(pivot);
      }
      grp.add(crown);
      scene.add(grp);
      trees.push({ crown, basePhase: x * 0.3 });
    }

    function createRoundTree(x, z, scale) {
      const grp = new THREE.Group();
      grp.position.set(x, terrainHeight(x, z), z);
      const trunkCurve = new THREE.CatmullRomCurve3([
        new THREE.Vector3(0, 0, 0),
        new THREE.Vector3(0.08 * scale, 1.4 * scale, 0),
        new THREE.Vector3(-0.04 * scale, 2.7 * scale, 0.06 * scale),
      ]);
      const trunk = new THREE.Mesh(
        new THREE.TubeGeometry(trunkCurve, 7, 0.24 * scale, 7, false),
        new THREE.MeshStandardMaterial({ color: 0x5c3a21, roughness: 0.92 })
      );
      trunk.castShadow = true;
      grp.add(trunk);

      const foliage = new THREE.Group();
      foliage.position.y = 2.95 * scale;
      const leafMat = new THREE.MeshStandardMaterial({ color: 0x15803d, roughness: 0.85 });
      [[0, 0, 0, 1.25], [-0.75, -0.25, 0.45, 0.9], [0.72, -0.18, -0.32, 0.95], [0.1, 0.55, 0.25, 0.85]].forEach(([fx, fy, fz, r]) => {
        const blob = new THREE.Mesh(new THREE.IcosahedronGeometry(r * scale, 2), leafMat);
        blob.position.set(fx * scale, fy * scale, fz * scale);
        blob.castShadow = true;
        foliage.add(blob);
      });
      grp.add(foliage);
      scene.add(grp);
      trees.push({ crown: foliage, basePhase: z * 0.4 });
    }

    createPalmTree(11, -10, 1.25);
    createPalmTree(14.5, -14, 1.05);
    createPalmTree(-13, -12, 1.15);
    createRoundTree(-16, -5, 1.2);
    createRoundTree(16, -2, 1.1);
    createRoundTree(8, -19, 1.35);

    // 5. Multiple Farmers Working in the Rice Fields
    function createFarmerFigure(fx, fz, yaw, shirtHex, dhotiHex, hatHex, pose) {
      const f = new THREE.Group();
      f.position.set(fx, terrainHeight(fx, fz), fz);
      f.rotation.y = yaw;

      const skinMat = new THREE.MeshStandardMaterial({ color: 0xc68642, roughness: 0.7 });
      const shirtMat = new THREE.MeshStandardMaterial({ color: shirtHex, roughness: 0.8 });
      const dhotiMat = new THREE.MeshStandardMaterial({ color: dhotiHex, roughness: 0.85 });
      const hatMat = new THREE.MeshStandardMaterial({ color: hatHex, roughness: 0.85 });

      const lLeg = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.09, 0.82, 8), dhotiMat);
      lLeg.position.set(-0.14, 0.41, 0);
      lLeg.castShadow = true;
      f.add(lLeg);
      const rLeg = lLeg.clone();
      rLeg.position.x = 0.14;
      f.add(rLeg);

      const bodyPivot = new THREE.Group();
      bodyPivot.position.y = 0.82;
      if (pose === 'working') bodyPivot.rotation.x = 0.35;

      const torso = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.28, 0.9, 10), shirtMat);
      torso.position.y = 0.45;
      torso.castShadow = true;
      bodyPivot.add(torso);

      const head = new THREE.Mesh(new THREE.SphereGeometry(0.21, 12, 12), skinMat);
      head.position.y = 1.08;
      head.castShadow = true;
      bodyPivot.add(head);

      const hatBrim = new THREE.Mesh(new THREE.CylinderGeometry(0.46, 0.48, 0.05, 16), hatMat);
      hatBrim.position.y = 1.24;
      hatBrim.castShadow = true;
      bodyPivot.add(hatBrim);
      const hatCone = new THREE.Mesh(new THREE.ConeGeometry(0.26, 0.25, 16), hatMat);
      hatCone.position.y = 1.37;
      bodyPivot.add(hatCone);

      const rightArm = new THREE.Group();
      rightArm.position.set(0.32, 0.72, 0.08);
      const armMesh = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.06, 0.58, 8), shirtMat);
      armMesh.rotation.x = -Math.PI * 0.35;
      armMesh.position.set(0, -0.14, 0.16);
      rightArm.add(armMesh);
      if (pose === 'tablet') {
        const tablet = new THREE.Mesh(
          new THREE.BoxGeometry(0.28, 0.03, 0.36),
          new THREE.MeshStandardMaterial({ color: 0x16a34a, emissive: 0x16a34a, emissiveIntensity: 0.4 })
        );
        tablet.position.set(-0.08, -0.24, 0.38);
        tablet.rotation.x = 0.3;
        rightArm.add(tablet);
      } else {
        // Bamboo basket / paddy sheaf
        const sheaf = new THREE.Mesh(
          new THREE.ConeGeometry(0.2, 0.45, 7),
          new THREE.MeshStandardMaterial({ color: 0x84cc16, roughness: 0.8 })
        );
        sheaf.rotation.x = Math.PI * 0.4;
        sheaf.position.set(-0.08, -0.22, 0.38);
        rightArm.add(sheaf);
      }
      bodyPivot.add(rightArm);

      const leftArm = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.06, 0.6, 8), shirtMat);
      leftArm.position.set(-0.32, 0.5, 0);
      leftArm.rotation.z = 0.18;
      bodyPivot.add(leftArm);

      f.add(bodyPivot);
      scene.add(f);
      return { group: f, bodyPivot, rightArm, baseYaw: yaw };
    }

    const farmers = [
      createFarmerFigure(3.2, 4.2, -0.55, 0xf8faf2, 0x14532d, 0xeab308, 'tablet'),
      createFarmerFigure(-4.2, 1.5, 0.7, 0xdcfce7, 0x166534, 0xfacc15, 'working'),
      createFarmerFigure(6.8, -2.5, -0.9, 0xfef9c3, 0x14532d, 0xd97706, 'working'),
    ];
    const farmer = farmers[0].group;
    const rightArm = farmers[0].rightArm;

    // 6. Animated Clouds
    const clouds = [];
    const cloudMat = new THREE.MeshStandardMaterial({
      color: 0xfefce8,
      roughness: 0.95,
      transparent: true,
      opacity: 0.88,
    });
    for (let i = 0; i < 7; i++) {
      const cGroup = new THREE.Group();
      const puffs = 3 + (i % 3);
      for (let p = 0; p < puffs; p++) {
        const puff = new THREE.Mesh(new THREE.DodecahedronGeometry(1.4 + Math.random() * 0.8, 1), cloudMat);
        puff.position.set(p * 1.35 - 1.5, Math.random() * 0.5, (Math.random() - 0.5) * 0.8);
        puff.scale.y = 0.65;
        cGroup.add(puff);
      }
      cGroup.position.set(-35 + i * 12, 13 + (i % 3) * 2.5, -24 - (i % 4) * 6);
      scene.add(cGroup);
      clouds.push({ group: cGroup, speed: 0.45 + Math.random() * 0.35 });
    }

    // 7. Floating Agricultural Particles
    const pCount = 240;
    const pGeo = new THREE.BufferGeometry();
    const pArr = new Float32Array(pCount * 3);
    for (let i = 0; i < pCount; i++) {
      pArr[i * 3] = (Math.random() - 0.5) * 44;
      pArr[i * 3 + 1] = 0.4 + Math.random() * 7.5;
      pArr[i * 3 + 2] = (Math.random() - 0.5) * 32;
    }
    pGeo.setAttribute('position', new THREE.BufferAttribute(pArr, 3));
    const particles = new THREE.Points(
      pGeo,
      new THREE.PointsMaterial({ color: 0xfef08a, size: 0.14, transparent: true, opacity: 0.78 })
    );
    scene.add(particles);

    let targetMouseX = 0;
    let targetMouseY = 0;
    let mouseX = 0;
    let mouseY = 0;
    window.addEventListener(
      'pointermove',
      (e) => {
        targetMouseX = (e.clientX / window.innerWidth - 0.5) * 2;
        targetMouseY = (e.clientY / window.innerHeight - 0.5) * 2;
      },
      { passive: true }
    );

    function onResize() {
      const w = container.clientWidth || window.innerWidth;
      const h = container.clientHeight || window.innerHeight;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h, false);
    }
    window.addEventListener('resize', onResize);

    const clock = new THREE.Clock();
    let rafId = 0;

    function animate() {
      rafId = requestAnimationFrame(animate);
      const t = clock.getElapsedTime();

      for (let i = 0; i < cropPositions.length; i++) {
        const p = cropPositions[i];
        dummy.position.set(p.x, p.y, p.z);
        dummy.rotation.set(Math.sin(t * 2.0 + p.phase) * 0.12, p.rotY, Math.cos(t * 1.4 + p.phase) * 0.06);
        dummy.scale.set(p.scale, p.scale, p.scale);
        dummy.updateMatrix();
        cropMesh.setMatrixAt(i, dummy.matrix);
      }
      cropMesh.instanceMatrix.needsUpdate = true;

      trees.forEach((tr) => {
        tr.crown.rotation.z = Math.sin(t * 1.2 + tr.basePhase) * 0.045;
      });

      farmers.forEach((fm, idx) => {
        fm.group.rotation.y = fm.baseYaw + Math.sin(t * 0.7 + idx) * 0.08;
        fm.rightArm.rotation.x = Math.sin(t * 1.6 + idx * 1.2) * 0.08;
        if (idx > 0) {
          fm.bodyPivot.rotation.x = 0.32 + Math.sin(t * 1.4 + idx) * 0.08;
        }
      });

      clouds.forEach((c) => {
        c.group.position.x += c.speed * 0.016;
        if (c.group.position.x > 46) c.group.position.x = -46;
      });

      const pAttr = pGeo.attributes.position;
      for (let i = 0; i < pCount; i++) {
        let py = pAttr.getY(i) + 0.006;
        let px = pAttr.getX(i) + Math.sin(t * 0.7 + i) * 0.004;
        if (py > 8.5) py = 0.4;
        pAttr.setXY(i, px, py);
      }
      pAttr.needsUpdate = true;

      // Subtle warm sunlight modulation & forward camera glide into farm
      sunLight.intensity = 1.62 + Math.sin(t * 0.35) * 0.08;
      mouseX += (targetMouseX - mouseX) * 0.04;
      mouseY += (targetMouseY - mouseY) * 0.04;
      const dollyForward = Math.min(2.6, t * 0.14);
      camera.position.x = -3.8 + Math.sin(t * 0.18) * 1.3 + mouseX * 1.1;
      camera.position.y = 4.15 + Math.cos(t * 0.22) * 0.3 - mouseY * 0.5;
      camera.position.z = 14.8 - dollyForward + Math.sin(t * 0.12) * 0.6;
      camera.lookAt(2.2, 1.45, -3.5);

      renderer.render(scene, camera);
    }

    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reducedMotion) {
      renderer.render(scene, camera);
    } else {
      animate();
    }

    if ('IntersectionObserver' in window) {
      const visObs = new IntersectionObserver((entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting && rafId) {
            cancelAnimationFrame(rafId);
            rafId = 0;
          } else if (entry.isIntersecting && !rafId) {
            clock.getDelta();
            animate();
          }
        });
      });
      visObs.observe(canvas);
    }
  }

  document.addEventListener('DOMContentLoaded', initHero3D);
})();
