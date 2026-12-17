// Cinematic Three.js 3D Sunrise Over Rice Fields Opening Intro (6.5s) with Static Fallback, Hero Entrance, and Count-Up Stats
(function () {
  const INTRO_STORAGE_KEY = 'ccp_intro_v4';
  const INTRO_DURATION_MS = 6500;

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

  function animateHeroContent() {
    const els = document.querySelectorAll('.hero-anim-ltr');
    if (!els.length) return;
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced || typeof gsap === 'undefined') {
      els.forEach((el) => {
        el.style.opacity = '1';
        el.style.transform = 'none';
      });
      return;
    }
    gsap.fromTo(
      els,
      { x: -44, opacity: 0 },
      { x: 0, opacity: 1, duration: 0.85, stagger: 0.13, ease: 'power3.out', clearProps: 'transform' }
    );
  }

  function shouldSkipIntroOnLoad() {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return true;
    try {
      // Show only once per browser session
      return sessionStorage.getItem(INTRO_STORAGE_KEY) === '1';
    } catch (e) {}
    return false;
  }

  function createThreeSunriseScene(canvasContainer) {
    if (!canvasContainer || typeof THREE === 'undefined') return null;
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
    } catch (err) {
      return null;
    }

    const isMobile = window.innerWidth < 768;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, isMobile ? 1.35 : 1.75));
    renderer.setSize(window.innerWidth, window.innerHeight);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.05;
    canvasContainer.innerHTML = '';
    canvasContainer.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const darkSky = new THREE.Color(0x030a06);
    const dawnSky = new THREE.Color(0x0f3b24);
    const sunriseSky = new THREE.Color(0x1b5e34);
    scene.background = darkSky.clone();
    scene.fog = new THREE.FogExp2(0x06150d, 0.048);

    const camera = new THREE.PerspectiveCamera(52, window.innerWidth / window.innerHeight, 0.1, 140);
    camera.position.set(0, 4.8, 24);

    // Lighting: starts dark, warms into golden sunrise
    const hemiLight = new THREE.HemisphereLight(0x86efac, 0x0b2214, 0.15);
    scene.add(hemiLight);

    const sunLight = new THREE.DirectionalLight(0xffd580, 0.1);
    sunLight.position.set(0, 1.5, -35);
    scene.add(sunLight);

    // Rising Sun & Soft Halo
    const sunGeo = new THREE.SphereGeometry(2.8, 28, 28);
    const sunMat = new THREE.MeshBasicMaterial({ color: 0xfde047, transparent: true, opacity: 0.0 });
    const sunMesh = new THREE.Mesh(sunGeo, sunMat);
    sunMesh.position.set(0, -1.5, -42);
    scene.add(sunMesh);

    const haloGeo = new THREE.RingGeometry(2.9, 6.2, 36);
    const haloMat = new THREE.MeshBasicMaterial({
      color: 0xf59e0b,
      transparent: true,
      opacity: 0.0,
      side: THREE.DoubleSide,
    });
    const haloMesh = new THREE.Mesh(haloGeo, haloMat);
    haloMesh.position.copy(sunMesh.position);
    scene.add(haloMesh);

    // Rolling Farmland Terrain
    const terrainGeo = new THREE.PlaneGeometry(80, 80, 48, 48);
    terrainGeo.rotateX(-Math.PI / 2);
    const posAttr = terrainGeo.attributes.position;
    for (let i = 0; i < posAttr.count; i++) {
      const x = posAttr.getX(i);
      const z = posAttr.getZ(i);
      const ridge = Math.sin(x * 0.14) * 0.45 + Math.cos(z * 0.18) * 0.35;
      const terrace = Math.floor((z + 20) / 5) * 0.12;
      posAttr.setY(i, ridge + terrace * 0.3 - 0.6);
    }
    terrainGeo.computeVertexNormals();
    const terrainMat = new THREE.MeshStandardMaterial({
      color: 0x14532d,
      roughness: 0.88,
      metalness: 0.05,
    });
    const terrain = new THREE.Mesh(terrainGeo, terrainMat);
    scene.add(terrain);

    // Shimmering Paddy Water Strip
    const waterGeo = new THREE.PlaneGeometry(60, 26);
    waterGeo.rotateX(-Math.PI / 2);
    const waterMat = new THREE.MeshStandardMaterial({
      color: 0x0d9488,
      roughness: 0.18,
      metalness: 0.45,
      transparent: true,
      opacity: 0.32,
    });
    const waterPlane = new THREE.Mesh(waterGeo, waterMat);
    waterPlane.position.set(0, -0.38, 2);
    scene.add(waterPlane);

    // Instanced Rice / Paddy Stalks for 60fps mobile & desktop performance
    const stalkCount = isMobile ? 450 : 1100;
    const stalkGeo = new THREE.ConeGeometry(0.06, 0.72, 4);
    stalkGeo.translate(0, 0.36, 0);
    const stalkMat = new THREE.MeshStandardMaterial({
      color: 0x22c55e,
      roughness: 0.65,
      metalness: 0.05,
    });
    const stalks = new THREE.InstancedMesh(stalkGeo, stalkMat, stalkCount);
    const dummy = new THREE.Object3D();
    const stalkData = [];

    for (let i = 0; i < stalkCount; i++) {
      const x = (Math.random() - 0.5) * 38;
      const z = (Math.random() - 0.5) * 34 + 2;
      const y = Math.sin(x * 0.14) * 0.45 + Math.cos(z * 0.18) * 0.35 - 0.52;
      const scale = 0.75 + Math.random() * 0.75;
      const phase = Math.random() * Math.PI * 2;
      stalkData.push({ x, y, z, scale, phase });
      dummy.position.set(x, y, z);
      dummy.scale.set(scale, scale, scale);
      dummy.updateMatrix();
      stalks.setMatrixAt(i, dummy.matrix);
    }
    scene.add(stalks);

    // Floating Golden Pollen / Morning Mist Particles
    const particleCount = isMobile ? 120 : 260;
    const partGeo = new THREE.BufferGeometry();
    const partPos = new Float32Array(particleCount * 3);
    for (let i = 0; i < particleCount; i++) {
      partPos[i * 3] = (Math.random() - 0.5) * 36;
      partPos[i * 3 + 1] = Math.random() * 6.5;
      partPos[i * 3 + 2] = (Math.random() - 0.5) * 32;
    }
    partGeo.setAttribute('position', new THREE.BufferAttribute(partPos, 3));
    const partMat = new THREE.PointsMaterial({
      color: 0xfef08a,
      size: isMobile ? 0.14 : 0.11,
      transparent: true,
      opacity: 0.0,
    });
    const particles = new THREE.Points(partGeo, partMat);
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
      const ease = 1 - Math.pow(1 - p, 3);

      // 1. Dark screen -> Sunrise sky & fog transition
      if (p < 0.5) {
        scene.background.lerpColors(darkSky, dawnSky, p * 2);
      } else {
        scene.background.lerpColors(dawnSky, sunriseSky, (p - 0.5) * 2);
      }
      scene.fog.color.copy(scene.background);
      scene.fog.density = 0.048 - ease * 0.022;

      // 2. Rising sun & warm directional light
      const sunProgress = Math.min(1, Math.max(0, (p - 0.08) / 0.65));
      sunMesh.position.y = -1.5 + sunProgress * 8.2;
      haloMesh.position.y = sunMesh.position.y;
      sunMat.opacity = sunProgress * 0.95;
      haloMat.opacity = sunProgress * 0.28;
      sunLight.intensity = 0.1 + sunProgress * 2.1;
      sunLight.position.y = 1.5 + sunProgress * 12;
      hemiLight.intensity = 0.15 + sunProgress * 0.95;
      partMat.opacity = sunProgress * 0.72;

      // 3. Smooth camera flyover across rice fields
      camera.position.z = 24 - ease * 18.5;
      camera.position.y = 4.8 - ease * 2.6 + Math.sin(p * Math.PI) * 0.35;
      camera.position.x = Math.sin(p * Math.PI * 1.1) * 1.6;
      camera.lookAt(0, 1.4 + sunProgress * 1.4, -22);

      // 4. Sway rice stalks gently in morning breeze
      const timeSec = elapsed * 0.0018;
      for (let i = 0; i < stalkCount; i++) {
        const s = stalkData[i];
        dummy.position.set(s.x, s.y, s.z);
        dummy.rotation.z = Math.sin(timeSec + s.phase) * 0.11;
        dummy.rotation.x = Math.cos(timeSec * 0.8 + s.phase) * 0.06;
        dummy.scale.set(s.scale, s.scale, s.scale);
        dummy.updateMatrix();
        stalks.setMatrixAt(i, dummy.matrix);
      }
      stalks.instanceMatrix.needsUpdate = true;

      // 5. Drift floating particles upward
      const pArr = partGeo.attributes.position.array;
      for (let i = 0; i < particleCount; i++) {
        pArr[i * 3 + 1] += 0.006;
        if (pArr[i * 3 + 1] > 6.8) pArr[i * 3 + 1] = 0.1;
      }
      partGeo.attributes.position.needsUpdate = true;

      renderer.render(scene, camera);
      rafId = requestAnimationFrame(animate);
    }

    rafId = requestAnimationFrame(animate);

    return {
      dispose() {
        disposed = true;
        if (rafId) cancelAnimationFrame(rafId);
        window.removeEventListener('resize', onResize);
        terrainGeo.dispose();
        terrainMat.dispose();
        waterGeo.dispose();
        waterMat.dispose();
        stalkGeo.dispose();
        stalkMat.dispose();
        sunGeo.dispose();
        sunMat.dispose();
        haloGeo.dispose();
        haloMat.dispose();
        partGeo.dispose();
        partMat.dispose();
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
    const statusTxt = document.getElementById('introLoadText');
    let finishTimer = null;
    let pctInterval = null;
    let threeScene = null;

    function clearTimers() {
      if (finishTimer) {
        clearTimeout(finishTimer);
        finishTimer = null;
      }
      if (pctInterval) {
        clearInterval(pctInterval);
        pctInterval = null;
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
        animateHeroContent();
        return;
      }

      if (immediate) {
        dispose3D();
        overlay.classList.add('hidden-intro');
        overlay.classList.remove('fade-out-intro');
        animateHeroContent();
        return;
      }

      overlay.classList.add('fade-out-intro');
      setTimeout(() => {
        dispose3D();
        overlay.classList.add('hidden-intro');
        overlay.classList.remove('fade-out-intro');
        animateHeroContent();
      }, 650);
    }

    function restartCssAnimations() {
      if (!overlay) return;
      const animated = overlay.querySelectorAll(
        '.ag-intro-stem, .ag-intro-leaf-l, .ag-intro-leaf-r, .ag-intro-title, .ag-intro-tagline, .ag-intro-explore-btn, .ag-intro-progress-fill, .ag-intro-field-wave'
      );
      animated.forEach((el) => {
        el.style.animation = 'none';
        void el.offsetWidth;
        el.style.animation = '';
      });
    }

    function startIntro(isReplay) {
      if (!overlay) {
        animateHeroContent();
        return;
      }
      clearTimers();
      dispose3D();
      overlay.classList.remove('hidden-intro', 'fade-out-intro');
      if (isReplay) restartCssAnimations();

      threeScene = createThreeSunriseScene(canvasHost);
      if (!threeScene && overlay) {
        overlay.classList.add('ag-intro-static-fallback');
      }

      const startTime = Date.now();
      pctInterval = setInterval(() => {
        const pct = Math.min(100, Math.round(((Date.now() - startTime) / (INTRO_DURATION_MS - 200)) * 100));
        if (statusTxt) {
          statusTxt.textContent = threeScene
            ? `Sunrise over Karnataka Rice Fields... ${pct}%`
            : `Preparing Smart Agriculture Workspace... ${pct}%`;
        }
        if (pct >= 100) {
          clearInterval(pctInterval);
          pctInterval = null;
        }
      }, 80);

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
