// Ultra-Premium 4-Scene Cinematic 3D Opening Experience (Three.js Farmland Flyover + Sunlight + Glass Scenes)
(function () {
  const INTRO_STORAGE_KEY = 'ccp_launch_intro_v8';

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

  function animateHeroAndNav() {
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
        { y: 20, opacity: 0 },
        { y: 0, opacity: 1, duration: 0.85, stagger: 0.1, ease: 'power3.out', clearProps: 'transform' }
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

  function startThreeFarmlandScene(host) {
    if (!host || typeof THREE === 'undefined') return () => {};
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
    } catch (e) {
      return () => {};
    }

    const isMobile = window.innerWidth < 768;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, isMobile ? 1.4 : 1.75));
    renderer.setSize(window.innerWidth, window.innerHeight);
    host.innerHTML = '';
    host.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x051a10, 0.032);

    const camera = new THREE.PerspectiveCamera(48, window.innerWidth / window.innerHeight, 0.1, 120);
    camera.position.set(0, 3.8, 16);

    // Morning sunlight + emerald ambient
    scene.add(new THREE.AmbientLight(0x16a34a, 0.65));
    const sunLight = new THREE.DirectionalLight(0xfde68a, 1.8);
    sunLight.position.set(12, 16, -18);
    scene.add(sunLight);

    // 3D undulating green agricultural field rows
    const geo = new THREE.PlaneGeometry(56, 56, isMobile ? 32 : 52, isMobile ? 32 : 52);
    geo.rotateX(-Math.PI / 2);
    const pos = geo.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i);
      const z = pos.getZ(i);
      const hill = Math.sin(x * 0.24) * 0.55 + Math.cos(z * 0.22) * 0.45 + Math.sin((x + z) * 0.5) * 0.12;
      pos.setY(i, hill);
    }
    geo.computeVertexNormals();
    const mat = new THREE.MeshStandardMaterial({
      color: 0x0d4f2b,
      emissive: 0x042213,
      roughness: 0.78,
      metalness: 0.08,
      wireframe: false,
    });
    const terrain = new THREE.Mesh(geo, mat);
    terrain.position.y = -1.8;
    scene.add(terrain);

    // Subtle floating golden/emerald particles
    const pCount = isMobile ? 120 : 240;
    const pGeo = new THREE.BufferGeometry();
    const pArr = new Float32Array(pCount * 3);
    for (let i = 0; i < pCount; i++) {
      pArr[i * 3] = (Math.random() - 0.5) * 32;
      pArr[i * 3 + 1] = Math.random() * 8 - 0.5;
      pArr[i * 3 + 2] = (Math.random() - 0.5) * 32;
    }
    pGeo.setAttribute('position', new THREE.BufferAttribute(pArr, 3));
    const pMat = new THREE.PointsMaterial({ color: 0xfde68a, size: 0.09, transparent: true, opacity: 0.65 });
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
      const t = (now - t0) * 0.001;
      camera.position.z = 16 - Math.min(t * 1.4, 11);
      camera.position.x = Math.sin(t * 0.35) * 1.3;
      camera.lookAt(0, 0.3, camera.position.z - 12);
      particles.rotation.y = t * 0.04;
      renderer.render(scene, camera);
      rafId = requestAnimationFrame(animate);
    }
    rafId = requestAnimationFrame(animate);

    return () => {
      disposed = true;
      if (rafId) cancelAnimationFrame(rafId);
      window.removeEventListener('resize', onResize);
      geo.dispose();
      mat.dispose();
      pGeo.dispose();
      pMat.dispose();
      renderer.dispose();
      host.innerHTML = '';
    };
  }

  function initOpeningIntro() {
    const overlay = document.getElementById('openingIntroOverlay');
    const canvasHost = document.getElementById('intro3dCanvas');
    const sceneBrand = document.getElementById('introSceneBrand');
    const sceneFeatures = document.getElementById('introSceneFeatures');
    const sceneFinal = document.getElementById('introSceneFinal');
    const skipBtn = document.getElementById('skipIntroBtn');
    const exploreBtn = document.getElementById('exploreIntroBtn');
    const replayBtn = document.getElementById('replayIntroBtn');
    const timers = [];
    let stop3d = null;

    function clearAll() {
      while (timers.length) clearTimeout(timers.pop());
      if (stop3d) {
        stop3d();
        stop3d = null;
      }
    }

    function showScene(activeEl) {
      [sceneBrand, sceneFeatures, sceneFinal].forEach((el) => {
        if (!el) return;
        const isOn = el === activeEl;
        el.style.opacity = isOn ? '1' : '0';
        el.style.pointerEvents = isOn ? 'auto' : 'none';
        el.style.transform = isOn ? 'translateY(0) scale(1)' : 'translateY(14px) scale(0.97)';
      });
    }

    function finishIntro(immediate) {
      clearAll();
      try {
        sessionStorage.setItem(INTRO_STORAGE_KEY, '1');
      } catch (e) {}

      if (!overlay) {
        animateHeroAndNav();
        return;
      }

      if (immediate) {
        overlay.classList.add('hidden-intro');
        overlay.classList.remove('fade-out-intro');
        animateHeroAndNav();
        return;
      }

      overlay.classList.add('fade-out-intro');
      setTimeout(() => {
        overlay.classList.add('hidden-intro');
        overlay.classList.remove('fade-out-intro');
        animateHeroAndNav();
      }, 780);
    }

    function startIntro() {
      if (!overlay) {
        animateHeroAndNav();
        return;
      }
      clearAll();
      overlay.classList.remove('hidden-intro', 'fade-out-intro');
      showScene(null); // Scene 1: pure 3D farmland flyover + sunlight + particles

      stop3d = startThreeFarmlandScene(canvasHost);

      timers.push(setTimeout(() => showScene(sceneBrand), 1200));    // Scene 2: Brand Reveal
      timers.push(setTimeout(() => showScene(sceneFeatures), 3200)); // Scene 3: Smart Farming Glass Cards
      timers.push(setTimeout(() => showScene(sceneFinal), 5200));    // Scene 4: Final Landing + EXPLORE YOUR FARM ->
    }

    if (skipBtn) skipBtn.addEventListener('click', () => finishIntro(false));
    if (exploreBtn) exploreBtn.addEventListener('click', () => finishIntro(false));
    if (replayBtn) replayBtn.addEventListener('click', () => startIntro());

    if (shouldSkipIntroOnLoad()) {
      finishIntro(true);
    } else {
      startIntro();
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    initOpeningIntro();
    initCounters();
  });
})();
