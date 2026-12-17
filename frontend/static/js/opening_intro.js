// Cinematic 4.5s Three.js 3D Agricultural Leaf Logo Opening Animation (with 2D SVG Fallback, Hero Entrance & Count-Up Stats)
(function () {
  const INTRO_STORAGE_KEY = 'ccp_logo_intro_v5';
  const INTRO_DURATION_MS = 4500;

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
      return sessionStorage.getItem(INTRO_STORAGE_KEY) === '1';
    } catch (e) {}
    return false;
  }

  function createThreeLeafLogoScene(canvasContainer) {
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
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.15;
    canvasContainer.innerHTML = '';
    canvasContainer.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, window.innerWidth / window.innerHeight, 0.1, 100);
    camera.position.set(0, 0.35, isMobile ? 7.6 : 6.2);

    // Premium studio & rim lighting
    const ambient = new THREE.AmbientLight(0x14532d, 0.7);
    scene.add(ambient);

    const keyLight = new THREE.DirectionalLight(0xdcfce7, 2.2);
    keyLight.position.set(4, 6, 5);
    keyLight.castShadow = true;
    scene.add(keyLight);

    const goldRim = new THREE.PointLight(0xfacc15, 2.4, 18);
    goldRim.position.set(-3.5, 2.5, -2.5);
    scene.add(goldRim);

    const emeraldFill = new THREE.PointLight(0x22c55e, 1.8, 16);
    emeraldFill.position.set(3.2, -1.8, 2.2);
    scene.add(emeraldFill);

    // Custom 3D Agricultural Leaf Logo Group
    const logoGroup = new THREE.Group();
    logoGroup.position.y = 0.72;
    logoGroup.scale.set(0.01, 0.01, 0.01);
    scene.add(logoGroup);

    const extrudeSettings = {
      depth: 0.16,
      bevelEnabled: true,
      bevelSegments: 4,
      steps: 1,
      bevelSize: 0.045,
      bevelThickness: 0.045,
    };

    // Left Leaf Shape
    const leftShape = new THREE.Shape();
    leftShape.moveTo(0, -0.3);
    leftShape.bezierCurveTo(-0.95, -0.25, -1.25, 0.55, -0.95, 1.2);
    leftShape.bezierCurveTo(-0.35, 1.15, -0.05, 0.55, 0, -0.3);

    const leftGeo = new THREE.ExtrudeGeometry(leftShape, extrudeSettings);
    leftGeo.translate(0, 0, -0.08);
    const leftMat = new THREE.MeshStandardMaterial({
      color: 0x16a34a,
      emissive: 0x052e16,
      emissiveIntensity: 0.45,
      roughness: 0.28,
      metalness: 0.35,
    });
    const leftLeaf = new THREE.Mesh(leftGeo, leftMat);
    leftLeaf.castShadow = true;
    logoGroup.add(leftLeaf);

    // Right Leaf Shape
    const rightShape = new THREE.Shape();
    rightShape.moveTo(0, 0.05);
    rightShape.bezierCurveTo(0.95, 0.1, 1.22, 0.85, 0.92, 1.48);
    rightShape.bezierCurveTo(0.32, 1.42, 0.06, 0.85, 0, 0.05);

    const rightGeo = new THREE.ExtrudeGeometry(rightShape, extrudeSettings);
    rightGeo.translate(0, 0, -0.08);
    const rightMat = new THREE.MeshStandardMaterial({
      color: 0x22c55e,
      emissive: 0x064e3b,
      emissiveIntensity: 0.5,
      roughness: 0.24,
      metalness: 0.38,
    });
    const rightLeaf = new THREE.Mesh(rightGeo, rightMat);
    rightLeaf.castShadow = true;
    logoGroup.add(rightLeaf);

    // Central Stem
    const stemGeo = new THREE.CylinderGeometry(0.055, 0.085, 1.55, 16);
    const stemMat = new THREE.MeshStandardMaterial({
      color: 0x86efac,
      emissive: 0x14532d,
      emissiveIntensity: 0.4,
      roughness: 0.3,
      metalness: 0.4,
    });
    const stem = new THREE.Mesh(stemGeo, stemMat);
    stem.position.set(0, 0.15, 0);
    logoGroup.add(stem);

    // Golden Crown Seed / Dewdrop
    const seedGeo = new THREE.SphereGeometry(0.14, 24, 24);
    const seedMat = new THREE.MeshStandardMaterial({
      color: 0xfacc15,
      emissive: 0xca8a04,
      emissiveIntensity: 0.6,
      roughness: 0.2,
      metalness: 0.75,
    });
    const seedMesh = new THREE.Mesh(seedGeo, seedMat);
    seedMesh.position.set(0, 1.15, 0);
    logoGroup.add(seedMesh);

    // Subtle Ground Shadow Disc
    const shadowGeo = new THREE.CircleGeometry(1.4, 32);
    shadowGeo.rotateX(-Math.PI / 2);
    const shadowMat = new THREE.MeshBasicMaterial({
      color: 0x000000,
      transparent: true,
      opacity: 0.28,
    });
    const shadowDisc = new THREE.Mesh(shadowGeo, shadowMat);
    shadowDisc.position.set(0, -0.55, 0);
    scene.add(shadowDisc);

    // Glowing Green & Golden Particles
    const particleCount = isMobile ? 110 : 220;
    const pGeo = new THREE.BufferGeometry();
    const pPos = new Float32Array(particleCount * 3);
    const pCol = new Float32Array(particleCount * 3);
    const cGreen = new THREE.Color(0x4ade80);
    const cGold = new THREE.Color(0xfacc15);

    for (let i = 0; i < particleCount; i++) {
      const radius = 1.4 + Math.random() * 4.5;
      const angle = Math.random() * Math.PI * 2;
      pPos[i * 3] = Math.cos(angle) * radius;
      pPos[i * 3 + 1] = (Math.random() - 0.35) * 4.2;
      pPos[i * 3 + 2] = Math.sin(angle) * radius - 0.5;
      const chosen = Math.random() > 0.38 ? cGreen : cGold;
      pCol[i * 3] = chosen.r;
      pCol[i * 3 + 1] = chosen.g;
      pCol[i * 3 + 2] = chosen.b;
    }
    pGeo.setAttribute('position', new THREE.BufferAttribute(pPos, 3));
    pGeo.setAttribute('color', new THREE.BufferAttribute(pCol, 3));
    const pMat = new THREE.PointsMaterial({
      size: isMobile ? 0.08 : 0.065,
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

      // Phase 1 (0 - 0.25): Particles fade in, 3D leaf logo forms in centre
      const formP = Math.min(1, Math.max(0, (p - 0.06) / 0.28));
      const formEase = 1 - Math.pow(1 - formP, 3);

      // Phase 4 (0.80 - 1.0): Smooth zoom out before transition
      const zoomOutP = Math.min(1, Math.max(0, (p - 0.80) / 0.20));
      const zoomEase = zoomOutP * zoomOutP;

      const targetScale = formEase * (1.0 - zoomEase * 0.45);
      logoGroup.scale.setScalar(Math.max(0.01, targetScale));

      // Smooth 3D rotation
      logoGroup.rotation.y = p * Math.PI * 1.45;
      logoGroup.rotation.x = Math.sin(p * Math.PI) * 0.08;
      logoGroup.position.y = 0.72 + Math.sin(elapsed * 0.0025) * 0.06;

      // Particles glow & gentle orbit
      const partFadeIn = Math.min(1, p / 0.2);
      pMat.opacity = partFadeIn * (1 - zoomEase * 0.8) * 0.88;
      particles.rotation.y = elapsed * 0.00028;

      camera.position.z = (isMobile ? 7.6 : 6.2) + zoomEase * 2.4;
      shadowMat.opacity = formEase * (1 - zoomEase) * 0.28;

      renderer.render(scene, camera);
      rafId = requestAnimationFrame(animate);
    }

    rafId = requestAnimationFrame(animate);

    return {
      dispose() {
        disposed = true;
        if (rafId) cancelAnimationFrame(rafId);
        window.removeEventListener('resize', onResize);
        leftGeo.dispose();
        leftMat.dispose();
        rightGeo.dispose();
        rightMat.dispose();
        stemGeo.dispose();
        stemMat.dispose();
        seedGeo.dispose();
        seedMat.dispose();
        shadowGeo.dispose();
        shadowMat.dispose();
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
    const fallbackSvg = document.getElementById('introFallbackSvg');
    const skipBtn = document.getElementById('skipIntroBtn');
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
        '.ag-intro-stem, .ag-intro-leaf-l, .ag-intro-leaf-r, .ag-intro-title, .ag-intro-tagline'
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

      threeScene = createThreeLeafLogoScene(canvasHost);
      if (threeScene) {
        if (fallbackSvg) fallbackSvg.classList.add('d-none');
      } else {
        overlay.classList.add('ag-intro-static-fallback');
        if (fallbackSvg) fallbackSvg.classList.remove('d-none');
      }

      finishTimer = setTimeout(() => {
        finishIntro(false);
      }, INTRO_DURATION_MS);
    }

    if (skipBtn) {
      skipBtn.addEventListener('click', () => finishIntro(false));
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
