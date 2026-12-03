// High-Realism Interactive 3D Multi-Crop Farm (Paddy, Ragi, Maize, Groundnut)
// Uses procedural seamless PBR CanvasTextures (albedo, bump, roughness), uneven sculpted soil beds,
// scattered stones/clods, sky/water environment reflections, and custom curved botanical BufferGeometries.
(function () {
  // Deterministic pseudo-random & 2D tileable value noise for seamless agricultural textures
  function hash2(ix, iy, seed) {
    let n = Math.sin(ix * 127.1 + iy * 311.7 + seed * 74.7) * 43758.5453123;
    return n - Math.floor(n);
  }

  function tileNoise(u, v, period, seed) {
    const x = u * period;
    const y = v * period;
    const ix = Math.floor(x);
    const iy = Math.floor(y);
    const fx = x - ix;
    const fy = y - iy;
    const sx = fx * fx * (3 - 2 * fx);
    const sy = fy * fy * (3 - 2 * fy);

    const x0 = ((ix % period) + period) % period;
    const x1 = (x0 + 1) % period;
    const y0 = ((iy % period) + period) % period;
    const y1 = (y0 + 1) % period;

    const n00 = hash2(x0, y0, seed);
    const n10 = hash2(x1, y0, seed);
    const n01 = hash2(x0, y1, seed);
    const n11 = hash2(x1, y1, seed);

    return (n00 * (1 - sx) + n10 * sx) * (1 - sy) + (n01 * (1 - sx) + n11 * sx) * sy;
  }

  function fbmTile(u, v, seed) {
    return (
      0.50 * tileNoise(u, v, 6, seed) +
      0.26 * tileNoise(u, v, 14, seed + 3) +
      0.15 * tileNoise(u, v, 30, seed + 7) +
      0.09 * tileNoise(u, v, 62, seed + 11)
    );
  }

  // Generate seamless PBR Soil Texture Set (Albedo + Bump + Roughness)
  function createSoilTextures(baseRgb, darkRgb, fleckRgb, seed, moisture) {
    const size = 256;
    const albCanvas = document.createElement('canvas');
    const bmpCanvas = document.createElement('canvas');
    const rghCanvas = document.createElement('canvas');
    albCanvas.width = bmpCanvas.width = rghCanvas.width = size;
    albCanvas.height = bmpCanvas.height = rghCanvas.height = size;

    const albCtx = albCanvas.getContext('2d');
    const bmpCtx = bmpCanvas.getContext('2d');
    const rghCtx = rghCanvas.getContext('2d');

    const albImg = albCtx.createImageData(size, size);
    const bmpImg = bmpCtx.createImageData(size, size);
    const rghImg = rghCtx.createImageData(size, size);

    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        const u = x / size;
        const v = y / size;
        const n = fbmTile(u, v, seed);
        const micro = tileNoise(u, v, 96, seed + 19);
        const clod = Math.pow(tileNoise(u, v, 24, seed + 29), 2.2);

        let r = darkRgb[0] + (baseRgb[0] - darkRgb[0]) * n;
        let g = darkRgb[1] + (baseRgb[1] - darkRgb[1]) * n;
        let b = darkRgb[2] + (baseRgb[2] - darkRgb[2]) * n;

        // Subtle organic mineral flecks & tiny grit
        if (micro > 0.86) {
          r = r * 0.55 + fleckRgb[0] * 0.45;
          g = g * 0.55 + fleckRgb[1] * 0.45;
          b = b * 0.55 + fleckRgb[2] * 0.45;
        }
        // Darken crevices slightly for micro-AO
        const shade = 0.78 + clod * 0.34;
        r = Math.min(255, Math.max(0, r * shade));
        g = Math.min(255, Math.max(0, g * shade));
        b = Math.min(255, Math.max(0, b * shade));

        const idx = (y * size + x) * 4;
        albImg.data[idx] = r;
        albImg.data[idx + 1] = g;
        albImg.data[idx + 2] = b;
        albImg.data[idx + 3] = 255;

        const hVal = Math.min(255, Math.max(0, Math.round((n * 0.55 + clod * 0.35 + micro * 0.1) * 255)));
        bmpImg.data[idx] = bmpImg.data[idx + 1] = bmpImg.data[idx + 2] = hVal;
        bmpImg.data[idx + 3] = 255;

        const rVal = Math.min(255, Math.max(40, Math.round((1 - moisture * 0.55 - clod * 0.12) * 245)));
        rghImg.data[idx] = rghImg.data[idx + 1] = rghImg.data[idx + 2] = rVal;
        rghImg.data[idx + 3] = 255;
      }
    }

    albCtx.putImageData(albImg, 0, 0);
    bmpCtx.putImageData(bmpImg, 0, 0);
    rghCtx.putImageData(rghImg, 0, 0);

    const configure = (cnv, isSRGB) => {
      const tex = new THREE.CanvasTexture(cnv);
      tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
      tex.repeat.set(3, 3);
      if (isSRGB) tex.encoding = THREE.sRGBEncoding;
      return tex;
    };

    return {
      map: configure(albCanvas, true),
      bumpMap: configure(bmpCanvas, false),
      roughnessMap: configure(rghCanvas, false),
    };
  }

  // Generate seamless Water Normal/Bump Texture for Paddy & Irrigation Channels
  function createWaterBumpTexture() {
    const size = 256;
    const cnv = document.createElement('canvas');
    cnv.width = cnv.height = size;
    const ctx = cnv.getContext('2d');
    const img = ctx.createImageData(size, size);
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        const u = x / size;
        const v = y / size;
        const ripple =
          0.5 * tileNoise(u, v, 10, 41) +
          0.35 * tileNoise(u, v, 22, 53) +
          0.15 * tileNoise(u, v, 44, 67);
        const val = Math.round(ripple * 255);
        const idx = (y * size + x) * 4;
        img.data[idx] = img.data[idx + 1] = img.data[idx + 2] = val;
        img.data[idx + 3] = 255;
      }
    }
    ctx.putImageData(img, 0, 0);
    const tex = new THREE.CanvasTexture(cnv);
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(4, 4);
    return tex;
  }

  // Merge array of BufferGeometries (each must have position, normal, color attributes)
  function mergeColoredGeometries(geos) {
    let totalVerts = 0;
    let totalIndices = 0;
    const prepared = geos.map((g) => {
      const nonIdx = g.index ? g.toNonIndexed() : g;
      if (!nonIdx.attributes.normal) nonIdx.computeVertexNormals();
      totalVerts += nonIdx.attributes.position.count;
      return nonIdx;
    });

    const positions = new Float32Array(totalVerts * 3);
    const normals = new Float32Array(totalVerts * 3);
    const colors = new Float32Array(totalVerts * 3);
    let offset = 0;

    prepared.forEach((g) => {
      const pos = g.attributes.position.array;
      const norm = g.attributes.normal.array;
      const col = g.attributes.color ? g.attributes.color.array : null;
      positions.set(pos, offset * 3);
      normals.set(norm, offset * 3);
      if (col) {
        colors.set(col, offset * 3);
      } else {
        for (let i = 0; i < g.attributes.position.count; i++) {
          colors[(offset + i) * 3] = 0.25;
          colors[(offset + i) * 3 + 1] = 0.65;
          colors[(offset + i) * 3 + 2] = 0.22;
        }
      }
      offset += g.attributes.position.count;
    });

    const merged = new THREE.BufferGeometry();
    merged.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    merged.setAttribute('normal', new THREE.BufferAttribute(normals, 3));
    merged.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    void totalIndices;
    return merged;
  }

  function colorizeGeometry(geo, bottomColor, topColor) {
    const pos = geo.attributes.position;
    let minY = Infinity;
    let maxY = -Infinity;
    for (let i = 0; i < pos.count; i++) {
      const y = pos.getY(i);
      if (y < minY) minY = y;
      if (y > maxY) maxY = y;
    }
    const span = Math.max(0.001, maxY - minY);
    const cols = new Float32Array(pos.count * 3);
    const c = new THREE.Color();
    for (let i = 0; i < pos.count; i++) {
      const t = (pos.getY(i) - minY) / span;
      c.copy(bottomColor).lerp(topColor, t);
      cols[i * 3] = c.r;
      cols[i * 3 + 1] = c.g;
      cols[i * 3 + 2] = c.b;
    }
    geo.setAttribute('color', new THREE.BufferAttribute(cols, 3));
    return geo;
  }

  // Create curved tapering botanical ribbon blade/leaf
  function makeCurvedLeaf(length, width, arch, droop, yaw, tiltOut, startY, startX, startZ, cBase, cTip) {
    const segs = 6;
    const positions = [];
    const indices = [];
    const colors = [];
    const col = new THREE.Color();

    for (let i = 0; i <= segs; i++) {
      const t = i / segs;
      const w = width * (1 - t * 0.88) * Math.sin(Math.min(1, t * 2.2) * Math.PI * 0.5 + 0.2);
      const r = t * length;
      const out = Math.sin(tiltOut) * r + arch * t * t;
      const up = Math.cos(tiltOut) * r - droop * t * t * t;

      const lx = -w * 0.5;
      const rx = w * 0.5;
      // Local V-fold crease down the leaf midrib for 3D realism
      const midY = -0.015 * w;

      const pts = [
        [lx, up, out],
        [0, up + midY, out],
        [rx, up, out],
      ];

      col.copy(cBase).lerp(cTip, t);
      pts.forEach(([px, py, pz]) => {
        const cy = Math.cos(yaw);
        const sy = Math.sin(yaw);
        const wx = px * cy - pz * sy + startX;
        const wz = px * sy + pz * cy + startZ;
        positions.push(wx, py + startY, wz);
        colors.push(col.r, col.g, col.b);
      });
    }

    for (let i = 0; i < segs; i++) {
      const a = i * 3;
      const b = (i + 1) * 3;
      indices.push(a, b, a + 1, a + 1, b, b + 1);
      indices.push(a + 1, b + 1, a + 2, a + 2, b + 1, b + 2);
    }

    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    g.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
    g.setIndex(indices);
    g.computeVertexNormals();
    return g;
  }

  // Create thin segmented stem along a curve
  function makeCurvedStem(points, rBottom, rTop, cBase, cTip) {
    const curve = new THREE.CatmullRomCurve3(points);
    const tube = new THREE.TubeGeometry(curve, 6, rBottom, 5, false);
    const pos = tube.attributes.position;
    // Taper toward top
    for (let i = 0; i < pos.count; i++) {
      const ringIdx = Math.floor(i / 6);
      const t = Math.min(1, ringIdx / 6);
      const center = curve.getPoint(t);
      const scale = 1 - t * (1 - rTop / rBottom);
      pos.setXYZ(
        i,
        center.x + (pos.getX(i) - center.x) * scale,
        center.y + (pos.getY(i) - center.y) * scale,
        center.z + (pos.getZ(i) - center.z) * scale
      );
    }
    tube.computeVertexNormals();
    return colorizeGeometry(tube, cBase, cTip);
  }

  // 1. REALISTIC PADDY CLUMP: thin stems + long arching narrow leaves + drooping golden-green panicles
  function buildPaddyGeometry() {
    const parts = [];
    const stemBase = new THREE.Color(0x166534);
    const leafTip = new THREE.Color(0x65a30d);
    const grainGold = new THREE.Color(0xd9b44a);

    const tillerCount = 5;
    for (let t = 0; t < tillerCount; t++) {
      const ang = (t / tillerCount) * Math.PI * 2 + 0.3;
      const ox = Math.cos(ang) * 0.05;
      const oz = Math.sin(ang) * 0.05;
      const lean = 0.08 + (t % 2) * 0.04;

      // Thin rice stem
      parts.push(
        makeCurvedStem(
          [
            new THREE.Vector3(ox, 0, oz),
            new THREE.Vector3(ox * 1.4, 0.36, oz * 1.4),
            new THREE.Vector3(ox + Math.cos(ang) * lean, 0.72, oz + Math.sin(ang) * lean),
          ],
          0.014,
          0.008,
          stemBase,
          new THREE.Color(0x4d7c0f)
        )
      );

      // 2 long narrow arching rice leaves per tiller
      for (let l = 0; l < 2; l++) {
        parts.push(
          makeCurvedLeaf(
            0.52 + l * 0.08,
            0.036,
            0.12,
            0.28,
            ang + (l === 0 ? 0.5 : -0.55),
            0.35 + l * 0.15,
            0.22 + l * 0.16,
            ox,
            oz,
            stemBase,
            leafTip
          )
        );
      }

      // Drooping rice panicle (grain spikelets) on main tillers
      if (t < 3) {
        const px = ox + Math.cos(ang) * lean;
        const pz = oz + Math.sin(ang) * lean;
        const panicleCurve = [
          new THREE.Vector3(px, 0.7, pz),
          new THREE.Vector3(px + Math.cos(ang) * 0.12, 0.82, pz + Math.sin(ang) * 0.12),
          new THREE.Vector3(px + Math.cos(ang) * 0.24, 0.74, pz + Math.sin(ang) * 0.24),
        ];
        parts.push(makeCurvedStem(panicleCurve, 0.018, 0.009, new THREE.Color(0x84cc16), grainGold));
      }
    }
    return mergeColoredGeometries(parts);
  }

  // 2. REALISTIC RAGI (FINGER MILLET): sturdy culms + narrow leaves + 5-fingered curved spikelet heads
  function buildRagiGeometry() {
    const parts = [];
    const stemBase = new THREE.Color(0x15803d);
    const leafTip = new THREE.Color(0x4d7c0f);
    const earBase = new THREE.Color(0x78350f);
    const earTip = new THREE.Color(0xb45309);

    for (let s = 0; s < 3; s++) {
      const ang = (s / 3) * Math.PI * 2 + 0.2;
      const ox = Math.cos(ang) * 0.045;
      const oz = Math.sin(ang) * 0.045;
      const topX = ox * 1.6;
      const topZ = oz * 1.6;
      const h = 0.82 + (s === 0 ? 0.1 : 0);

      parts.push(
        makeCurvedStem(
          [new THREE.Vector3(ox, 0, oz), new THREE.Vector3(ox * 1.3, h * 0.5, oz * 1.3), new THREE.Vector3(topX, h, topZ)],
          0.018,
          0.012,
          stemBase,
          leafTip
        )
      );

      for (let l = 0; l < 3; l++) {
        parts.push(
          makeCurvedLeaf(0.42, 0.042, 0.09, 0.19, ang + l * 2.1, 0.45, 0.18 + l * 0.17, ox, oz, stemBase, leafTip)
        );
      }

      // Characteristic "finger" millet curved spikelets (5 fingers per ear-head)
      for (let f = 0; f < 5; f++) {
        const fa = (f / 5) * Math.PI * 2;
        const fx = Math.cos(fa);
        const fz = Math.sin(fa);
        parts.push(
          makeCurvedStem(
            [
              new THREE.Vector3(topX, h, topZ),
              new THREE.Vector3(topX + fx * 0.06, h + 0.11, topZ + fz * 0.06),
              new THREE.Vector3(topX + fx * 0.035, h + 0.19, topZ + fz * 0.035),
            ],
            0.016,
            0.011,
            earBase,
            earTip
          )
        );
      }
    }
    return mergeColoredGeometries(parts);
  }

  // 3. REALISTIC MAIZE (CORN): tall jointed stalk + broad arching leaves + husked cob + top tassel
  function buildMaizeGeometry() {
    const parts = [];
    const stalkDark = new THREE.Color(0x14532d);
    const stalkLight = new THREE.Color(0x4d7c0f);
    const leafTip = new THREE.Color(0x65a30d);
    const cobColor = new THREE.Color(0xeab308);
    const tasselColor = new THREE.Color(0xd97706);

    // Tall sturdy corn stalk
    parts.push(
      makeCurvedStem(
        [new THREE.Vector3(0, 0, 0), new THREE.Vector3(0.02, 0.75, 0.01), new THREE.Vector3(0.04, 1.5, 0.02)],
        0.042,
        0.02,
        stalkDark,
        stalkLight
      )
    );

    // Broad arching alternating leaves along the stalk
    for (let i = 0; i < 6; i++) {
      const yaw = i * 2.15;
      const yPos = 0.28 + i * 0.19;
      parts.push(
        makeCurvedLeaf(0.68 - i * 0.04, 0.11, 0.16, 0.34, yaw, 0.58, yPos, 0.01, 0.01, stalkDark, leafTip)
      );
    }

    // Two husked corn cobs at middle nodes
    for (let c = 0; c < 2; c++) {
      const cyaw = c * 2.6 + 0.5;
      const cy = 0.68 + c * 0.2;
      const cob = new THREE.CylinderGeometry(0.035, 0.048, 0.24, 7);
      cob.rotateZ(-0.55);
      cob.rotateY(cyaw);
      cob.translate(Math.cos(cyaw) * 0.09, cy, Math.sin(cyaw) * 0.09);
      parts.push(colorizeGeometry(cob, new THREE.Color(0x16a34a), cobColor));
    }

    // Top branched tassel
    for (let t = 0; t < 4; t++) {
      const ta = (t / 4) * Math.PI * 2;
      parts.push(
        makeCurvedStem(
          [
            new THREE.Vector3(0.04, 1.48, 0.02),
            new THREE.Vector3(0.04 + Math.cos(ta) * 0.08, 1.62, 0.02 + Math.sin(ta) * 0.08),
            new THREE.Vector3(0.04 + Math.cos(ta) * 0.14, 1.68, 0.02 + Math.sin(ta) * 0.14),
          ],
          0.009,
          0.004,
          stalkLight,
          tasselColor
        )
      );
    }

    return mergeColoredGeometries(parts);
  }

  // 4. REALISTIC GROUNDNUT (PEANUT): spreading multi-branch legume bush with oval leaflets & yellow blooms
  function buildGroundnutGeometry() {
    const parts = [];
    const stemCol = new THREE.Color(0x15803d);
    const leafBase = new THREE.Color(0x166534);
    const leafBright = new THREE.Color(0x4ade80);
    const flowerGold = new THREE.Color(0xfacc15);

    const branchCount = 6;
    for (let b = 0; b < branchCount; b++) {
      const ang = (b / branchCount) * Math.PI * 2 + 0.25;
      const dx = Math.cos(ang);
      const dz = Math.sin(ang);
      parts.push(
        makeCurvedStem(
          [
            new THREE.Vector3(0, 0, 0),
            new THREE.Vector3(dx * 0.12, 0.16, dz * 0.12),
            new THREE.Vector3(dx * 0.24, 0.24, dz * 0.24),
          ],
          0.015,
          0.009,
          stemCol,
          leafBright
        )
      );

      // Tetrafoliate (4-leaflet) oval clusters along each branch
      for (let f = 0; f < 4; f++) {
        const dist = 0.12 + (f % 2) * 0.1;
        const fy = 0.16 + (f % 2) * 0.08;
        const lyaw = ang + (f - 1.5) * 0.85;
        parts.push(
          makeCurvedLeaf(
            0.14,
            0.095,
            0.02,
            0.05,
            lyaw,
            1.15,
            fy,
            dx * dist,
            dz * dist,
            leafBase,
            leafBright
          )
        );
      }

      // Small yellow peanut blossoms near lower crown
      if (b % 2 === 0) {
        const fl = new THREE.OctahedronGeometry(0.022, 0);
        fl.translate(dx * 0.11, 0.09, dz * 0.11);
        parts.push(colorizeGeometry(fl, flowerGold, new THREE.Color(0xfef08a)));
      }
    }

    return mergeColoredGeometries(parts);
  }

  // Sculpt natural uneven soil bed geometry with subtle plowed furrows & organic micro-undulation
  function buildUnevenSoilBedGeometry(sizeW, sizeD, ridgeFreq, ridgeAmp, seed) {
    const segs = 36;
    const geo = new THREE.PlaneGeometry(sizeW, sizeD, segs, segs);
    geo.rotateX(-Math.PI / 2);
    const pos = geo.attributes.position;

    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i);
      const z = pos.getZ(i);
      // Taper down slightly at edges so it forms a natural earthen bed/bund
      const edgeX = Math.max(0, 1 - Math.pow(Math.abs(x) / (sizeW * 0.5), 4));
      const edgeZ = Math.max(0, 1 - Math.pow(Math.abs(z) / (sizeD * 0.5), 4));
      const edgeMask = Math.min(edgeX, edgeZ);

      const furrow = Math.sin(z * ridgeFreq) * ridgeAmp;
      const undulation =
        (Math.sin(x * 0.9 + seed) * Math.cos(z * 0.85 - seed) * 0.045) +
        (Math.sin(x * 2.7 + z * 2.3) * 0.018);

      const y = (0.14 + furrow + undulation) * (0.25 + 0.75 * edgeMask);
      pos.setY(i, y);
    }
    geo.computeVertexNormals();
    return geo;
  }

  function initInteractiveFarm3D() {
    const canvas = document.getElementById('farm3dCanvas');
    if (!canvas || typeof THREE === 'undefined') return;

    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
    } catch (e) {
      return;
    }

    const shell = canvas.parentElement;
    const width = shell.clientWidth || 760;
    const height = 460;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height, false);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.05;
    renderer.outputEncoding = THREE.sRGBEncoding;

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0xd8e8d6, 0.017);

    const camera = new THREE.PerspectiveCamera(42, width / height, 0.1, 140);

    // Outdoor Morning Sky Backdrop Dome
    const skyGeo = new THREE.SphereGeometry(75, 24, 18);
    const skyMat = new THREE.ShaderMaterial({
      side: THREE.BackSide,
      depthWrite: false,
      uniforms: {
        topColor: { value: new THREE.Color(0x3b7a57) },
        midColor: { value: new THREE.Color(0xa7d7b8) },
        horizonColor: { value: new THREE.Color(0xf6edd2) },
      },
      vertexShader: `
        varying vec3 vPos;
        void main() {
          vec4 wp = modelMatrix * vec4(position, 1.0);
          vPos = wp.xyz;
          gl_Position = projectionMatrix * viewMatrix * wp;
        }
      `,
      fragmentShader: `
        uniform vec3 topColor;
        uniform vec3 midColor;
        uniform vec3 horizonColor;
        varying vec3 vPos;
        void main() {
          float h = normalize(vPos).y;
          vec3 col = mix(horizonColor, midColor, smoothstep(-0.08, 0.25, h));
          col = mix(col, topColor, smoothstep(0.25, 0.88, h));
          gl_FragColor = vec4(col, 1.0);
        }
      `,
    });
    scene.add(new THREE.Mesh(skyGeo, skyMat));

    // Natural Sun + Sky Hemisphere + Ambient Shadows Lighting
    const hemiLight = new THREE.HemisphereLight(0xfffbeb, 0x3f2e1d, 0.78);
    scene.add(hemiLight);

    const sunLight = new THREE.DirectionalLight(0xfff3d1, 1.55);
    sunLight.position.set(11, 15, 9);
    sunLight.castShadow = true;
    sunLight.shadow.mapSize.width = 2048;
    sunLight.shadow.mapSize.height = 2048;
    sunLight.shadow.camera.near = 1;
    sunLight.shadow.camera.far = 42;
    sunLight.shadow.camera.left = -11;
    sunLight.shadow.camera.right = 11;
    sunLight.shadow.camera.top = 11;
    sunLight.shadow.camera.bottom = -11;
    sunLight.shadow.bias = -0.0006;
    scene.add(sunLight);

    const bounceLight = new THREE.DirectionalLight(0xbbf7d0, 0.36);
    bounceLight.position.set(-10, 6, -8);
    scene.add(bounceLight);

    // Seamless surrounding countryside base terrain
    const outerSoilTex = createSoilTextures([92, 71, 47], [58, 43, 28], [135, 118, 92], 1, 0.25);
    outerSoilTex.map.repeat.set(12, 12);
    outerSoilTex.bumpMap.repeat.set(12, 12);
    outerSoilTex.roughnessMap.repeat.set(12, 12);

    const outerGroundGeo = buildUnevenSoilBedGeometry(60, 60, 0.3, 0.18, 2.5);
    const outerGround = new THREE.Mesh(
      outerGroundGeo,
      new THREE.MeshStandardMaterial({
        map: outerSoilTex.map,
        bumpMap: outerSoilTex.bumpMap,
        bumpScale: 0.08,
        roughnessMap: outerSoilTex.roughnessMap,
        roughness: 0.94,
        metalness: 0.02,
      })
    );
    outerGround.position.y = -0.22;
    outerGround.receiveShadow = true;
    scene.add(outerGround);

    // Earthen Bunds & Water Irrigation Channels
    const bundTex = createSoilTextures([104, 78, 52], [65, 48, 32], [156, 138, 108], 7, 0.2);
    const bundMat = new THREE.MeshStandardMaterial({
      map: bundTex.map,
      bumpMap: bundTex.bumpMap,
      bumpScale: 0.06,
      roughnessMap: bundTex.roughnessMap,
      roughness: 0.92,
    });

    const bundPlatform = new THREE.Mesh(buildUnevenSoilBedGeometry(15.2, 15.2, 0.5, 0.03, 4), bundMat);
    bundPlatform.position.y = -0.06;
    bundPlatform.receiveShadow = true;
    scene.add(bundPlatform);

    const waterBump = createWaterBumpTexture();
    const waterMat = new THREE.MeshStandardMaterial({
      color: 0x2c6b66,
      roughness: 0.14,
      metalness: 0.32,
      bumpMap: waterBump,
      bumpScale: 0.025,
      transparent: true,
      opacity: 0.84,
    });
    const canalNS = new THREE.Mesh(new THREE.PlaneGeometry(0.68, 14.2), waterMat);
    canalNS.rotation.x = -Math.PI / 2;
    canalNS.position.y = 0.065;
    canalNS.receiveShadow = true;
    scene.add(canalNS);

    const canalEW = new THREE.Mesh(new THREE.PlaneGeometry(14.2, 0.68), waterMat);
    canalEW.rotation.x = -Math.PI / 2;
    canalEW.position.y = 0.065;
    canalEW.receiveShadow = true;
    scene.add(canalEW);

    // Plot Definitions with Distinct Realistic Soil Types & Botanical Geometries
    const PLOT_CONFIG = {
      Paddy: {
        key: 'Paddy',
        cx: -3.65,
        cz: 3.65,
        soilBase: [64, 52, 39],      // Rich dark wet paddy soil
        soilDark: [36, 28, 20],
        soilFleck: [95, 84, 68],
        moisture: 0.85,
        ridgeFreq: 0.8,
        ridgeAmp: 0.02,
        waterOverlay: true,
        buildGeo: buildPaddyGeometry,
        grid: 9,
        camTarget: new THREE.Vector3(-3.65, 0.42, 3.65),
        badge: 'Wetland Paddy Terrace • High Water & Alluvial/Lateritic Soil',
      },
      Ragi: {
        key: 'Ragi',
        cx: 3.65,
        cz: 3.65,
        soilBase: [112, 66, 44],     // Natural Karnataka red-loam agricultural soil
        soilDark: [68, 38, 25],
        soilFleck: [164, 128, 102],
        moisture: 0.22,
        ridgeFreq: 4.5,
        ridgeAmp: 0.045,
        waterOverlay: false,
        buildGeo: buildRagiGeometry,
        grid: 8,
        camTarget: new THREE.Vector3(3.65, 0.45, 3.65),
        badge: 'Red Loam Finger Millet • Low Water & Drought Resilient',
      },
      Maize: {
        key: 'Maize',
        cx: -3.65,
        cz: -3.65,
        soilBase: [72, 54, 38],      // Deep dark-brown organic loam
        soilDark: [42, 30, 20],
        soilFleck: [122, 104, 82],
        moisture: 0.38,
        ridgeFreq: 3.6,
        ridgeAmp: 0.055,
        waterOverlay: false,
        buildGeo: buildMaizeGeometry,
        grid: 7,
        camTarget: new THREE.Vector3(-3.65, 0.72, -3.65),
        badge: 'Deep Furrowed Loam • Medium Water Cereal Rows',
      },
      Groundnut: {
        key: 'Groundnut',
        cx: 3.65,
        cz: -3.65,
        soilBase: [124, 92, 62],     // Friable sandy-loam ridges
        soilDark: [78, 56, 36],
        soilFleck: [176, 152, 120],
        moisture: 0.18,
        ridgeFreq: 4.2,
        ridgeAmp: 0.05,
        waterOverlay: false,
        buildGeo: buildGroundnutGeometry,
        grid: 8,
        camTarget: new THREE.Vector3(3.65, 0.28, -3.65),
        badge: 'Friable Sandy Loam • Low Water Oilseed Beds',
      },
    };

    const interactiveMeshes = [];
    const plotRings = {};
    const animatedPlants = [];
    const dummy = new THREE.Object3D();

    // Shared geometry for scattered stones & soil clods
    const stoneGeo = new THREE.DodecahedronGeometry(0.042, 0);
    stoneGeo.scale(1.2, 0.65, 0.95);
    const stoneMat = new THREE.MeshStandardMaterial({ color: 0x7c7469, roughness: 0.92, metalness: 0.04 });

    const clodGeo = new THREE.IcosahedronGeometry(0.036, 0);
    clodGeo.scale(1.1, 0.75, 1.0);

    const foliageMat = new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.62,
      metalness: 0.02,
      side: THREE.DoubleSide,
    });

    Object.values(PLOT_CONFIG).forEach((cfg, pIdx) => {
      const plotGroup = new THREE.Group();
      plotGroup.position.set(cfg.cx, 0, cfg.cz);

      // 1. Realistic PBR Uneven Soil Surface
      const texSet = createSoilTextures(cfg.soilBase, cfg.soilDark, cfg.soilFleck, 13 + pIdx * 17, cfg.moisture);
      const bedGeo = buildUnevenSoilBedGeometry(6.1, 6.1, cfg.ridgeFreq, cfg.ridgeAmp, pIdx + 1);
      const bedMat = new THREE.MeshStandardMaterial({
        map: texSet.map,
        bumpMap: texSet.bumpMap,
        bumpScale: 0.085,
        roughnessMap: texSet.roughnessMap,
        roughness: cfg.moisture > 0.5 ? 0.55 : 0.92,
        metalness: 0.02,
      });
      const bed = new THREE.Mesh(bedGeo, bedMat);
      bed.receiveShadow = true;
      bed.castShadow = true;
      bed.userData = { cropName: cfg.key };
      plotGroup.add(bed);
      interactiveMeshes.push(bed);

      // Subtle glowing selection outline (soft golden ring only emphasized when selected)
      const ringGeo = new THREE.EdgesGeometry(new THREE.BoxGeometry(6.2, 0.08, 6.2));
      const ringMat = new THREE.LineBasicMaterial({ color: 0xeab308, transparent: true, opacity: 0.14 });
      const ring = new THREE.LineSegments(ringGeo, ringMat);
      ring.position.y = 0.12;
      plotGroup.add(ring);
      plotRings[cfg.key] = ring;

      // Translucent shimmering water sheet for Paddy terrace
      if (cfg.waterOverlay) {
        const paddyWater = new THREE.Mesh(
          new THREE.PlaneGeometry(5.6, 5.6),
          new THREE.MeshStandardMaterial({
            color: 0x35695c,
            roughness: 0.1,
            metalness: 0.35,
            bumpMap: waterBump,
            bumpScale: 0.018,
            transparent: true,
            opacity: 0.62,
          })
        );
        paddyWater.rotation.x = -Math.PI / 2;
        paddyWater.position.y = 0.155;
        paddyWater.receiveShadow = true;
        paddyWater.userData = { cropName: cfg.key };
        plotGroup.add(paddyWater);
        interactiveMeshes.push(paddyWater);
      }

      // 2. Scattered Small Stones & Organic Soil Clods
      const pebbleCount = cfg.waterOverlay ? 20 : 55;
      const stones = new THREE.InstancedMesh(stoneGeo, stoneMat, pebbleCount);
      stones.castShadow = true;
      stones.receiveShadow = true;
      for (let i = 0; i < pebbleCount; i++) {
        const sx = (Math.random() - 0.5) * 5.4;
        const sz = (Math.random() - 0.5) * 5.4;
        const sy = 0.13 + Math.sin(sz * cfg.ridgeFreq) * cfg.ridgeAmp;
        const sc = 0.6 + Math.random() * 1.1;
        dummy.position.set(sx, sy, sz);
        dummy.rotation.set(Math.random() * 0.4, Math.random() * Math.PI, Math.random() * 0.4);
        dummy.scale.set(sc, sc * 0.7, sc);
        dummy.updateMatrix();
        stones.setMatrixAt(i, dummy.matrix);
      }
      plotGroup.add(stones);

      if (!cfg.waterOverlay) {
        const clods = new THREE.InstancedMesh(
          clodGeo,
          new THREE.MeshStandardMaterial({
            color: new THREE.Color(cfg.soilDark[0] / 255, cfg.soilDark[1] / 255, cfg.soilDark[2] / 255),
            roughness: 0.95,
          }),
          60
        );
        for (let i = 0; i < 60; i++) {
          const cx = (Math.random() - 0.5) * 5.4;
          const cz = (Math.random() - 0.5) * 5.4;
          const cy = 0.135 + Math.sin(cz * cfg.ridgeFreq) * cfg.ridgeAmp;
          const sc = 0.55 + Math.random() * 1.0;
          dummy.position.set(cx, cy, cz);
          dummy.rotation.set(Math.random(), Math.random(), Math.random());
          dummy.scale.set(sc, sc, sc);
          dummy.updateMatrix();
          clods.setMatrixAt(i, dummy.matrix);
        }
        plotGroup.add(clods);
      }

      // 3. Realistic Botanical Crop InstancedMesh
      const cropGeo = cfg.buildGeo();
      const count = cfg.grid * cfg.grid;
      const inst = new THREE.InstancedMesh(cropGeo, foliageMat, count);
      inst.castShadow = true;
      inst.receiveShadow = true;
      inst.userData = { cropName: cfg.key };
      interactiveMeshes.push(inst);

      const coords = [];
      let idx = 0;
      for (let gx = 0; gx < cfg.grid; gx++) {
        for (let gz = 0; gz < cfg.grid; gz++) {
          const px = -2.35 + (gx / (cfg.grid - 1)) * 4.7 + (Math.random() - 0.5) * 0.14;
          const pz = -2.35 + (gz / (cfg.grid - 1)) * 4.7 + (Math.random() - 0.5) * 0.1;
          const py = 0.13 + Math.sin(pz * cfg.ridgeFreq) * cfg.ridgeAmp;
          const s = 0.86 + Math.random() * 0.28;
          const rotY = Math.random() * Math.PI * 2;
          coords.push({ px, py, pz, s, rotY, phase: px * 0.65 + pz * 0.55 });
          dummy.position.set(px, py, pz);
          dummy.rotation.set(0, rotY, 0);
          dummy.scale.set(s, s, s);
          dummy.updateMatrix();
          inst.setMatrixAt(idx, dummy.matrix);
          idx++;
        }
      }
      plotGroup.add(inst);
      animatedPlants.push({ inst, coords });

      // 4. Clickable 3D Crop Info Marker Beacon above plot
      const markerGrp = new THREE.Group();
      const baseMarkerY = cfg.key === 'Maize' ? 2.25 : 1.65;
      markerGrp.position.set(0, baseMarkerY, 0);
      const beacon = new THREE.Mesh(
        new THREE.OctahedronGeometry(0.24, 0),
        new THREE.MeshStandardMaterial({
          color: 0xeab308,
          emissive: 0xca8a04,
          emissiveIntensity: 0.45,
          roughness: 0.25,
          metalness: 0.3,
        })
      );
      beacon.userData = { cropName: cfg.key };
      interactiveMeshes.push(beacon);
      markerGrp.add(beacon);

      const halo = new THREE.Mesh(
        new THREE.RingGeometry(0.28, 0.36, 20),
        new THREE.MeshBasicMaterial({ color: 0xfef08a, side: THREE.DoubleSide, transparent: true, opacity: 0.7 })
      );
      halo.rotation.x = -Math.PI / 2;
      halo.position.y = -0.25;
      markerGrp.add(halo);
      plotGroup.add(markerGrp);
      if (!window.__farmMarkers) window.__farmMarkers = [];
      window.__farmMarkers.push({ grp: markerGrp, baseY: baseMarkerY, phase: pIdx * 1.3 });

      scene.add(plotGroup);
    });

    // 5. Two Animated Farmers Working along Irrigation Bunds
    const farmWorkers = [];
    function spawnBundFarmer(fx, fz, yaw, shirtCol, working) {
      const f = new THREE.Group();
      f.position.set(fx, 0.08, fz);
      f.rotation.y = yaw;

      const skinM = new THREE.MeshStandardMaterial({ color: 0xc68642, roughness: 0.7 });
      const shirtM = new THREE.MeshStandardMaterial({ color: shirtCol, roughness: 0.8 });
      const clothM = new THREE.MeshStandardMaterial({ color: 0x14532d, roughness: 0.85 });
      const hatM = new THREE.MeshStandardMaterial({ color: 0xeab308, roughness: 0.85 });

      [-0.07, 0.07].forEach((lx) => {
        const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.04, 0.4, 7), clothM);
        leg.position.set(lx, 0.2, 0);
        leg.castShadow = true;
        f.add(leg);
      });

      const bodyPivot = new THREE.Group();
      bodyPivot.position.y = 0.4;
      const torso = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.13, 0.44, 8), shirtM);
      torso.position.y = 0.22;
      torso.castShadow = true;
      bodyPivot.add(torso);

      const head = new THREE.Mesh(new THREE.SphereGeometry(0.1, 10, 10), skinM);
      head.position.y = 0.52;
      head.castShadow = true;
      bodyPivot.add(head);

      const hat = new THREE.Mesh(new THREE.ConeGeometry(0.22, 0.14, 12), hatM);
      hat.position.y = 0.64;
      hat.castShadow = true;
      bodyPivot.add(hat);

      const rArm = new THREE.Mesh(new THREE.CylinderGeometry(0.032, 0.028, 0.3, 6), shirtM);
      rArm.position.set(0.14, 0.3, 0.08);
      rArm.rotation.x = -0.6;
      bodyPivot.add(rArm);

      f.add(bodyPivot);
      scene.add(f);
      farmWorkers.push({ f, bodyPivot, rArm, working, baseYaw: yaw });
    }
    spawnBundFarmer(-0.55, 1.4, -0.7, 0xf8faf2, true);
    spawnBundFarmer(0.55, -1.5, 2.4, 0xdcfce7, false);

    // Camera Orbit + Smooth Fly-To Controls
    const OVERVIEW_TARGET = new THREE.Vector3(0, 0.4, 0);
    let desiredTarget = OVERVIEW_TARGET.clone();
    let currentTarget = OVERVIEW_TARGET.clone();

    let sphericalTheta = 0.68;
    let sphericalPhi = 0.94;
    let sphericalRadius = 16.8;
    let desiredRadius = 16.8;
    let isDragging = false;
    let dragMoved = false;
    let prevX = 0;
    let prevY = 0;
    let activePlotKey = 'Overview';

    let cropApiMap = {};
    fetch('/api/crops')
      .then((r) => r.json())
      .then((list) => {
        list.forEach((c) => {
          cropApiMap[c.crop_name] = c;
        });
        if (activePlotKey !== 'Overview') updateInspector(activePlotKey);
      })
      .catch(() => {});

    function updateInspector(plotKey) {
      activePlotKey = plotKey;
      document.querySelectorAll('.ag-plot-pill').forEach((btn) => {
        btn.classList.toggle('active', btn.dataset.plot === plotKey);
      });
      Object.keys(plotRings).forEach((k) => {
        plotRings[k].material.opacity = k === plotKey ? 0.95 : 0.14;
      });

      const titleEl = document.getElementById('farm3dTitle');
      const badgeEl = document.getElementById('farm3dBadge');
      const metaEl = document.getElementById('farm3dMeta');
      const linkEl = document.getElementById('farm3dDetailLink');
      if (!titleEl || !metaEl) return;

      if (plotKey === 'Overview') {
        desiredTarget.copy(OVERVIEW_TARGET);
        desiredRadius = 16.8;
        titleEl.textContent = 'Interactive 3D Multi-Crop Farm';
        if (badgeEl) badgeEl.textContent = '4 Field Sections • Drag to Orbit';
        metaEl.innerHTML =
          '<p class="small mb-2 text-muted">Click any 3D crop plot (<strong>Paddy</strong>, <strong>Ragi</strong>, <strong>Maize</strong>, or <strong>Groundnut</strong>) or use the quick pills to inspect live agronomic requirements from our database.</p>';
        if (linkEl) linkEl.classList.add('d-none');
        return;
      }

      const cfg = PLOT_CONFIG[plotKey];
      if (cfg) {
        desiredTarget.copy(cfg.camTarget);
        desiredRadius = 8.4;
      }

      const apiCrop = cropApiMap[plotKey];
      titleEl.textContent = apiCrop
        ? `${apiCrop.crop_name}${apiCrop.crop_name_kn ? ' (' + apiCrop.crop_name_kn + ')' : ''}`
        : `${plotKey} Field`;
      if (badgeEl) badgeEl.textContent = cfg ? cfg.badge : '';

      if (apiCrop) {
        metaEl.innerHTML = `
          <div class="row g-2 small mb-2">
            <div class="col-6"><div class="p-2 rounded bg-light"><strong>Category</strong><br>${apiCrop.category}</div></div>
            <div class="col-6"><div class="p-2 rounded bg-light"><strong>Water Demand</strong><br>${apiCrop.water_requirement}</div></div>
            <div class="col-6"><div class="p-2 rounded bg-light"><strong>Optimal Soil pH</strong><br>${apiCrop.min_ph} – ${apiCrop.max_ph}</div></div>
            <div class="col-6"><div class="p-2 rounded bg-light"><strong>Seasons</strong><br>${apiCrop.suitable_seasons.join(', ')}</div></div>
          </div>
          <div class="small text-muted"><strong>Recorded Karnataka Districts:</strong> ${apiCrop.suitable_districts.join(', ')}</div>
        `;
        if (linkEl) {
          linkEl.href = `/crops/${apiCrop.id}`;
          linkEl.classList.remove('d-none');
        }
      } else {
        metaEl.innerHTML = `<p class="small text-muted mb-0">${cfg ? cfg.badge : ''}</p>`;
      }

      // Sync Fullscreen HUD Inspector
      const fsTitle = document.getElementById('farmFullscreenTitle');
      const fsMeta = document.getElementById('farmFullscreenMeta');
      const fsLink = document.getElementById('farmFullscreenLink');
      if (fsTitle) fsTitle.textContent = titleEl.textContent;
      if (fsMeta) fsMeta.innerHTML = metaEl.innerHTML;
      if (fsLink && linkEl) {
        fsLink.href = linkEl.href;
        fsLink.classList.toggle('d-none', linkEl.classList.contains('d-none'));
      }
    }

    document.querySelectorAll('.ag-plot-pill').forEach((btn) => {
      btn.addEventListener('click', () => updateInspector(btn.dataset.plot));
    });

    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();

    canvas.addEventListener('pointerdown', (e) => {
      isDragging = true;
      dragMoved = false;
      prevX = e.clientX;
      prevY = e.clientY;
    });

    window.addEventListener('pointermove', (e) => {
      if (!isDragging) return;
      const dx = e.clientX - prevX;
      const dy = e.clientY - prevY;
      if (Math.abs(dx) > 3 || Math.abs(dy) > 3) dragMoved = true;
      sphericalTheta -= dx * 0.008;
      sphericalPhi = Math.max(0.35, Math.min(1.32, sphericalPhi - dy * 0.007));
      prevX = e.clientX;
      prevY = e.clientY;
    });

    window.addEventListener('pointerup', (e) => {
      if (!isDragging) return;
      isDragging = false;
      if (!dragMoved) {
        const rect = canvas.getBoundingClientRect();
        if (e.clientX >= rect.left && e.clientX <= rect.right && e.clientY >= rect.top && e.clientY <= rect.bottom) {
          pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
          pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
          raycaster.setFromCamera(pointer, camera);
          const hits = raycaster.intersectObjects(interactiveMeshes, false);
          if (hits.length > 0 && hits[0].object.userData.cropName) {
            updateInspector(hits[0].object.userData.cropName);
          }
        }
      }
    });

    canvas.addEventListener(
      'wheel',
      (e) => {
        e.preventDefault();
        desiredRadius = Math.max(6.2, Math.min(23, desiredRadius + e.deltaY * 0.01));
      },
      { passive: false }
    );

    function resizeFarmRenderer() {
      const isFs = shell.classList.contains('fullscreen-active');
      const w = isFs ? window.innerWidth : (shell.clientWidth || 760);
      const h = isFs ? window.innerHeight : 460;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h, false);
    }
    window.addEventListener('resize', resizeFarmRenderer);

    // Full-Screen "Explore 3D Farm" & "Return to Homepage" Mode
    function setFullscreenFarm(enable) {
      shell.classList.toggle('fullscreen-active', enable);
      document.body.style.overflow = enable ? 'hidden' : '';
      const enterBtn = document.getElementById('enterFullscreenFarmBtn');
      const exitBtn = document.getElementById('exitFullscreenFarmBtn');
      if (enterBtn) enterBtn.classList.toggle('d-none', enable);
      if (exitBtn) exitBtn.classList.toggle('d-none', !enable);
      setTimeout(resizeFarmRenderer, 40);
    }

    const enterFsBtn = document.getElementById('enterFullscreenFarmBtn');
    const heroExploreBtn = document.getElementById('heroExplore3dBtn');
    const exitFsBtn = document.getElementById('exitFullscreenFarmBtn');
    if (enterFsBtn) enterFsBtn.addEventListener('click', () => setFullscreenFarm(true));
    if (heroExploreBtn) heroExploreBtn.addEventListener('click', () => setFullscreenFarm(true));
    if (exitFsBtn) exitFsBtn.addEventListener('click', () => setFullscreenFarm(false));
    window.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && shell.classList.contains('fullscreen-active')) {
        setFullscreenFarm(false);
      }
    });

    const clock = new THREE.Clock();
    function animate() {
      requestAnimationFrame(animate);
      const t = clock.getElapsedTime();

      if (!isDragging && activePlotKey === 'Overview') {
        sphericalTheta += 0.0014;
      }

      // Gentle water ripple offset
      waterBump.offset.x = t * 0.015;
      waterBump.offset.y = t * 0.01;

      // Animate clickable 3D crop beacons
      if (window.__farmMarkers) {
        window.__farmMarkers.forEach((m) => {
          m.grp.position.y = m.baseY + Math.sin(t * 2.4 + m.phase) * 0.1;
          m.grp.rotation.y = t * 1.1 + m.phase;
        });
      }

      // Animate bund farmers
      farmWorkers.forEach((fw, idx) => {
        if (fw.working) {
          fw.bodyPivot.rotation.x = 0.35 + Math.sin(t * 1.8 + idx) * 0.12;
          fw.rArm.rotation.x = -0.6 + Math.sin(t * 2.2) * 0.18;
        } else {
          fw.f.rotation.y = fw.baseYaw + Math.sin(t * 0.8) * 0.15;
        }
      });

      // Realistic breeze across botanical crops
      animatedPlants.forEach(({ inst, coords }) => {
        for (let i = 0; i < coords.length; i++) {
          const c = coords[i];
          dummy.position.set(c.px, c.py, c.pz);
          dummy.rotation.set(
            Math.sin(t * 1.9 + c.phase) * 0.055,
            c.rotY,
            Math.cos(t * 1.4 + c.phase) * 0.04
          );
          dummy.scale.set(c.s, c.s, c.s);
          dummy.updateMatrix();
          inst.setMatrixAt(i, dummy.matrix);
        }
        inst.instanceMatrix.needsUpdate = true;
      });

      currentTarget.lerp(desiredTarget, 0.07);
      sphericalRadius += (desiredRadius - sphericalRadius) * 0.08;
      camera.position.set(
        currentTarget.x + sphericalRadius * Math.sin(sphericalPhi) * Math.sin(sphericalTheta),
        currentTarget.y + sphericalRadius * Math.cos(sphericalPhi),
        currentTarget.z + sphericalRadius * Math.sin(sphericalPhi) * Math.cos(sphericalTheta)
      );
      camera.lookAt(currentTarget);

      renderer.render(scene, camera);
    }

    animate();
  }

  document.addEventListener('DOMContentLoaded', initInteractiveFarm3D);
})();
