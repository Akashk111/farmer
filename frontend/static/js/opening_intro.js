// Apple-Inspired Cinematic Opening Animation + Floating Sunlight Particles + Parallax
(function () {
  const INTRO_STORAGE_KEY = 'ccp_cinematic_intro_v7';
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

  function startParticles(canvas) {
    if (!canvas || !canvas.getContext) return () => {};
    const ctx = canvas.getContext('2d');
    if (!ctx) return () => {};

    let rafId = null;
    let disposed = false;
    const isMobile = window.innerWidth < 768;
    const count = isMobile ? 28 : 54;

    function resize() {
      canvas.width = window.innerWidth;
      canvas.height = window.innerHeight;
    }
    resize();
    window.addEventListener('resize', resize);

    const particles = Array.from({ length: count }, () => ({
      x: Math.random() * canvas.width,
      y: Math.random() * canvas.height,
      r: 1.0 + Math.random() * 2.2,
      vx: (Math.random() - 0.5) * 0.28,
      vy: -0.18 - Math.random() * 0.35,
      alpha: 0.2 + Math.random() * 0.55,
      gold: Math.random() > 0.68,
    }));

    function draw() {
      if (disposed) return;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      for (const p of particles) {
        p.x += p.vx;
        p.y += p.vy;
        if (p.y < -10) {
          p.y = canvas.height + 10;
          p.x = Math.random() * canvas.width;
        }
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fillStyle = p.gold
          ? `rgba(250, 204, 21, ${p.alpha})`
          : `rgba(167, 243, 208, ${p.alpha})`;
        ctx.fill();
      }
      rafId = requestAnimationFrame(draw);
    }
    rafId = requestAnimationFrame(draw);

    return () => {
      disposed = true;
      if (rafId) cancelAnimationFrame(rafId);
      window.removeEventListener('resize', resize);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
    };
  }

  function initOpeningIntro() {
    const overlay = document.getElementById('openingIntroOverlay');
    const bgVisual = document.getElementById('introBgVisual');
    const pCanvas = document.getElementById('introParticlesCanvas');
    const skipBtn = document.getElementById('skipIntroBtn');
    const exploreBtn = document.getElementById('exploreIntroBtn');
    const replayBtn = document.getElementById('replayIntroBtn');
    let finishTimer = null;
    let stopParticles = null;

    function clearTimers() {
      if (finishTimer) {
        clearTimeout(finishTimer);
        finishTimer = null;
      }
      if (stopParticles) {
        stopParticles();
        stopParticles = null;
      }
    }

    function onMouseMove(e) {
      if (!bgVisual) return;
      const dx = (e.clientX / window.innerWidth - 0.5) * -14;
      const dy = (e.clientY / window.innerHeight - 0.5) * -10;
      bgVisual.style.transform = `translate3d(${dx.toFixed(1)}px, ${dy.toFixed(1)}px, 0) scale(1.04)`;
    }

    function finishIntro(immediate) {
      clearTimers();
      window.removeEventListener('mousemove', onMouseMove);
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

    function restartCssAnimations() {
      if (!overlay) return;
      const animated = overlay.querySelectorAll(
        '.ag-intro-bg-wrap, .ag-intro-bg-img, .ag-intro-sunlight, .ag-intro-logo-glass, .ag-intro-title, .ag-intro-tagline, .ag-intro-explore-min'
      );
      animated.forEach((el) => {
        el.style.animation = 'none';
        void el.offsetWidth;
        el.style.animation = '';
      });
    }

    function startIntro(isReplay) {
      if (!overlay) {
        animateHeroAndNav();
        return;
      }
      clearTimers();
      overlay.classList.remove('hidden-intro', 'fade-out-intro');
      if (isReplay) restartCssAnimations();

      stopParticles = startParticles(pCanvas);
      window.addEventListener('mousemove', onMouseMove, { passive: true });

      finishTimer = setTimeout(() => {
        finishIntro(false);
      }, INTRO_DURATION_MS);
    }

    if (skipBtn) skipBtn.addEventListener('click', () => finishIntro(false));
    if (exploreBtn) exploreBtn.addEventListener('click', () => finishIntro(false));
    if (replayBtn) replayBtn.addEventListener('click', () => startIntro(true));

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
