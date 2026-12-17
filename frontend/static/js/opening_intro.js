// Apple-Inspired Futuristic Agritech Opening Experience: 3D Glass Sphere, Geometric Shapes, Light Streaks & Flowing Particles
(function () {
  const INTRO_STORAGE_KEY = 'ccp_apple_intro_v6';
  const INTRO_DURATION_MS = 3800;

  function runCountUp(el) {
    const target = parseInt(el.getAttribute('data-countup'), 10);
    if (isNaN(target) || el.dataset.counted === '1') return;
    el.dataset.counted = '1';

    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced) {
      el.textContent = target;
      return;
    }

    const obj = { val: 0 };
    if (typeof gsap !== 'undefined') {
      gsap.to(obj, {
        val: target,
        duration: 1.35,
        ease: 'power2.out',
        onUpdate: () => {
          el.textContent = Math.round(obj.val);
        },
      });
    } else {
      el.textContent = target;
    }
  }

  function initCounters() {
    const els = document.querySelectorAll('[data-countup]');
    if (!els.length) return;
    if ('IntersectionObserver' in window) {
      const obs = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              runCountUp(entry.target);
              obs.unobserve(entry.target);
            }
          });
        },
        { threshold: 0.25 }
      );
      els.forEach((el) => obs.observe(el));
    } else {
      els.forEach(runCountUp);
    }
  }

  function animateHeroAndScroll() {
    const els = document.querySelectorAll('.hero-anim-ltr');
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced || typeof gsap === 'undefined') {
      els.forEach((el) => {
        el.style.opacity = '1';
        el.style.transform = 'none';
      });
      return;
    }
    if (els.length) {
      gsap.fromTo(
        els,
        { y: 24, opacity: 0 },
        { y: 0, opacity: 1, duration: 0.9, stagger: 0.11, ease: 'power3.out', clearProps: 'transform' }
      );
    }
  }

  function shouldSkipIntroOnLoad() {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return true;
    try {
      return sessionStorage.getItem(INTRO_STORAGE_KEY) === '1';
    } catch (e) {}
    return false;
  }

  function createThreeGlassSphereScene(canvasContainer) {
    if (!canvasContainer || typeof THREE === 'undefined') return null;
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
    } catch (err) {
      return null;
    }

    const isMobile = window.innerWidth < 768;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, isMobile ? 1.5 : 2));
    renderer.setSize(window.innerWidth, window.innerHeight);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.18;
    canvasContainer.innerHTML = '';
    canvasContainer.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, window.innerWidth / window.innerHeight, 0.1, 100);
    camera.position.set(0, 0.15, isMobile ? 7.8 : 6.4);

    // Emerald & Studio Rim Lighting
    const ambient = new THREE.AmbientLight(0x064e3b, 0.85);
    scene.add(ambient);

    const emeraldCoreLight = new THREE.PointLight(0x10b981, 4.5, 22);
    emeraldCoreLight.position.set(0, 0.3, 0);
    scene.add(emeraldCoreLight);

    const keyLight = new THREE.DirectionalLight(0xd1fae5, 2.2);
    keyLight.position.set(4.5, 5.5, 5.0);
    scene.add(keyLight);

    const rimLight = new THREE.PointLight(0x34d399, 3.2, 20);
    rimLight.position.set(-4.2, -2.2, 3.5);
    scene.add(rimLight);

    const centerGroup = new THREE.Group();
    centerGroup.position.y = 0.52;
    centerGroup.scale.setScalar(0.01);
    scene.add(centerGroup);

    // 1. Large 3D Glass Sphere
    const sphereGeo = new THREE.SphereGeometry(1.32, isMobile ? 36 : 56, isMobile ? 36 : 56);
    const sphereMat = new THREE.MeshPhysicalMaterial({
      color: 0x059669,
      emissive: 0x022c22,
      emissiveIntensity: 0.45,
      roughness: 0.08,
      metalness: 0.12,
      transmission: 0.82,
      thickness: 1.6,
      ior: 1.48,
      clearcoat: 1.0,
      clearcoatRoughness: 0.06,
      transparent: true,
      opacity: 0.92,
    });
    const glassSphere = new THREE.Mesh(sphereGeo, sphereMat);
    centerGroup.add(glassSphere);

    // Inner glowing wireframe lattice inside the glass sphere
    const innerGeo = new THREE.IcosahedronGeometry(0.88, 1);
    const innerMat = new THREE.MeshBasicMaterial({
      color: 0x34d399,
      wireframe: true,
      transparent: true,
      opacity: 0.32,
    });
    const innerLattice = new THREE.Mesh(innerGeo, innerMat);
    centerGroup.add(innerLattice);

    // 2. Animated Green Light Streaks (sweeping orbital rings)
    const streaks = [];
    const streakConfigs = [
      { radius: 1.85, tube: 0.016, arc: Math.PI * 0.72, color: 0x34d399, rx: 0.42, ry: 0.25, speed: 1.25 },
      { radius: 2.18, tube: 0.013, arc: Math.PI * 0.58, color: 0x6ee7b7, rx: -0.55, ry: 0.48, speed: -0.95 },
      { radius: 2.48, tube: 0.011, arc: Math.PI * 0.45, color: 0x10b981, rx: 0.85, ry: -0.35, speed: 0.75 },
    ];
    streakConfigs.forEach((cfg) => {
      const geo = new THREE.TorusGeometry(cfg.radius, cfg.tube, 12, 72, cfg.arc);
      const mat = new THREE.MeshBasicMaterial({
        color: cfg.color,
        transparent: true,
        opacity: 0.85,
      });
      const mesh = new THREE.Mesh(geo, mat);
      mesh.rotation.set(cfg.rx, cfg.ry, 0);
      centerGroup.add(mesh);
      streaks.push({ mesh, geo, mat, speed: cfg.speed });
    });

    // 3. Floating Translucent Geometric Shapes
    const floaters = [];
    const shapeGeo = new THREE.OctahedronGeometry(0.18, 0);
    const shapeMat = new THREE.MeshPhysicalMaterial({
      color: 0x6ee7b7,
      emissive: 0x064e3b,
      emissiveIntensity: 0.4,
      roughness: 0.12,
      metalness: 0.2,
      transparent: true,
      opacity: 0.65,
    });
    const floaterCount = isMobile ? 6 : 10;
    for (let i = 0; i < floaterCount; i++) {
      const m = new THREE.Mesh(shapeGeo, shapeMat);
      const angle = (i / floaterCount) * Math.PI * 2;
      const dist = 2.3 + (i % 3) * 0.55;
      const yOff = ((i % 4) - 1.5) * 0.65;
      m.position.set(Math.cos(angle) * dist, yOff, Math.sin(angle) * dist * 0.65);
      m.scale.setScalar(0.65 + (i % 3) * 0.35);
      centerGroup.add(m);
      floaters.push({ mesh: m, angle, dist, yOff, speed: 0.25 + (i % 3) * 0.12 });
    }

    // 4. Smooth Flowing Particles around the Sphere
    const particleCount = isMobile ? 140 : 280;
    const pGeo = new THREE.BufferGeometry();
    const pPos = new Float32Array(particleCount * 3);
    const pCol = new Float32Array(particleCount * 3);
    const cEmerald = new THREE.Color(0x34d399);
    const cMint = new THREE.Color(0xa7f3d0);
    const pMeta = [];

    for (let i = 0; i < particleCount; i++) {
      const r = 1.65 + Math.random() * 2.8;
      const theta = Math.random() * Math.PI * 2;
      const phi = (Math.random() - 0.5) * Math.PI;
      pMeta.push({ r, theta, phi, speed: 0.15 + Math.random() * 0.35 });
      pPos[i * 3] = Math.cos(theta) * Math.cos(phi) * r;
      pPos[i * 3 + 1] = Math.sin(phi) * r * 0.75 + 0.5;
      pPos[i * 3 + 2] = Math.sin(theta) * Math.cos(phi) * r;
      const col = Math.random() > 0.3 ? cEmerald : cMint;
      pCol[i * 3] = col.r;
      pCol[i * 3 + 1] = col.g;
      pCol[i * 3 + 2] = col.b;
    }
    pGeo.setAttribute('position', new THREE.BufferAttribute(pPos, 3));
    pGeo.setAttribute('color', new THREE.BufferAttribute(pCol, 3));
    const pMat = new THREE.PointsMaterial({
      size: isMobile ? 0.065 : 0.052,
      vertexColors: true,
      transparent: true,
      opacity: 0.0,
      blending: THREE.AdditiveBlending,
    });
    const particles = new THREE.Points(pGeo, pMat);
    scene.add(particles);

    let rafId = null;
    let disposed = false;
    const t0 = performance.now();

    function onResize() {
      if (disposed) return;
      camera.aspect = window.innerWidth / window.innerHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(window.innerWidth, window.innerHeight);
    }
    window.addEventListener('resize', onResize);

    function animate(now) {
      if (disposed) return;
      const elapsed = now - t0;
      const p = Math.min(1, elapsed / INTRO_DURATION_MS);

      // Reveal 3D sphere smoothly, then zoom/dissolve at end
      const inP = Math.min(1, Math.max(0, (p - 0.04) / 0.30));
      const inEase = 1 - Math.pow(1 - inP, 3);
      const outP = Math.min(1, Math.max(0, (p - 0.80) / 0.20));
      const outEase = outP * outP;

      centerGroup.scale.setScalar(Math.max(0.01, inEase * (1 + outEase * 0.55)));
      glassSphere.rotation.y = elapsed * 0.00035;
      innerLattice.rotation.y = -elapsed * 0.00055;
      innerLattice.rotation.x = elapsed * 0.00025;

      // Light streaks orbit
      streaks.forEach((s) => {
        s.mesh.rotation.z += s.speed * 0.016;
        s.mat.opacity = inEase * (1 - outEase) * 0.88;
      });

      // Floating geometric shapes
      const tSec = elapsed * 0.001;
      floaters.forEach((f, idx) => {
        const a = f.angle + tSec * f.speed;
        f.mesh.position.x = Math.cos(a) * f.dist;
        f.mesh.position.z = Math.sin(a) * f.dist * 0.65;
        f.mesh.position.y = f.yOff + Math.sin(tSec * 1.4 + idx) * 0.18;
        f.mesh.rotation.x += 0.012;
        f.mesh.rotation.y += 0.015;
      });

      // Flowing particles
      const arr = pGeo.attributes.position.array;
      for (let i = 0; i < particleCount; i++) {
        const m = pMeta[i];
        const a = m.theta + tSec * m.speed;
        arr[i * 3] = Math.cos(a) * Math.cos(m.phi) * m.r;
        arr[i * 3 + 1] = Math.sin(m.phi) * m.r * 0.75 + 0.5 + Math.sin(tSec + i) * 0.08;
        arr[i * 3 + 2] = Math.sin(a) * Math.cos(m.phi) * m.r;
      }
      pGeo.attributes.position.needsUpdate = true;
      pMat.opacity = Math.min(1, p / 0.22) * (1 - outEase * 0.85) * 0.85;

      camera.position.z = (isMobile ? 7.8 : 6.4) - outEase * 2.2;
      sphereMat.opacity = inEase * (1 - outEase * 0.85) * 0.92;

      renderer.render(scene, camera);
      rafId = requestAnimationFrame(animate);
    }

    rafId = requestAnimationFrame(animate);

    return {
      dispose() {
        disposed = true;
        if (rafId) cancelAnimationFrame(rafId);
        window.removeEventListener('resize', onResize);
        sphereGeo.dispose();
        sphereMat.dispose();
        innerGeo.dispose();
        innerMat.dispose();
        shapeGeo.dispose();
        shapeMat.dispose();
        streaks.forEach((s) => {
          s.geo.dispose();
          s.mat.dispose();
        });
        pGeo.dispose();
        pMat.dispose();
        renderer.dispose();
        canvasContainer.innerHTML = '';
      },
    };
  }

  function initOpeningIntro() {
    const overlay = document.getElementById('openingIntroOverlay');
    const canvasHost = document.getElementById('intro3dCanvas');
    const skipBtn = document.getElementById('skipIntroBtn');
    const exploreBtn = document.getElementById('exploreIntroBtn');
    const replayBtn = document.getElementById('replayIntroBtn');
    let finishTimer = null;
    let threeScene = null;

    function clearTimers() {
      if (finishTimer) {
        clearTimeout(finishTimer);
        finishTimer = null;
      }
    }

    function dispose3D() {
      if (threeScene) {
        threeScene.dispose();
        threeScene = null;
      }
    }

    function finishIntro(immediate) {
      clearTimers();
      try {
        sessionStorage.setItem(INTRO_STORAGE_KEY, '1');
      } catch (e) {}

      if (!overlay) {
        dispose3D();
        animateHeroAndScroll();
        return;
      }

      if (immediate) {
        dispose3D();
        overlay.classList.add('hidden-intro');
        overlay.classList.remove('fade-out-intro');
        animateHeroAndScroll();
        return;
      }

      overlay.classList.add('fade-out-intro');
      setTimeout(() => {
        dispose3D();
        overlay.classList.add('hidden-intro');
        overlay.classList.remove('fade-out-intro');
        animateHeroAndScroll();
      }, 650);
    }

    function restartCssAnimations() {
      if (!overlay) return;
      const animated = overlay.querySelectorAll('.ag-intro-title, .ag-intro-tagline, .ag-intro-glass-fallback');
      animated.forEach((el) => {
        el.style.animation = 'none';
        void el.offsetWidth;
        el.style.animation = '';
      });
    }

    function startIntro(isReplay) {
      if (!overlay) {
        animateHeroAndScroll();
        return;
      }
      clearTimers();
      dispose3D();
      overlay.classList.remove('hidden-intro', 'fade-out-intro');
      if (isReplay) restartCssAnimations();

      threeScene = createThreeGlassSphereScene(canvasHost);
      if (!threeScene) {
        overlay.classList.add('ag-intro-static-fallback');
      }

      finishTimer = setTimeout(() => {
        finishIntro(false);
      }, INTRO_DURATION_MS);
    }

    if (skipBtn) {
      skipBtn.addEventListener('click', () => finishIntro(false));
    }
    if (exploreBtn) {
      exploreBtn.addEventListener('click', () => finishIntro(false));
    }
    if (replayBtn) {
      replayBtn.addEventListener('click', () => startIntro(true));
    }

    if (shouldSkipIntroOnLoad()) {
      finishIntro(true);
    } else {
      startIntro(false);
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    initOpeningIntro();
    initCounters();
  });
})();
