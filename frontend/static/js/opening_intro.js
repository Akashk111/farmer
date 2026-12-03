// Bulletproof Opening Intro Animation (CSS Keyframes + Optional GSAP Enhancement), Left-to-Right Hero Entrance, and Count-Up Stats
(function () {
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
      // Skip only when navigating back to "/" from another page inside the same site during this session
      const seen = sessionStorage.getItem('ccp_intro_v3') === '1';
      const ref = document.referrer || '';
      const isInternalNav = ref.startsWith(window.location.origin) && !ref.endsWith('/') && !ref.endsWith('/?');
      if (seen && isInternalNav) return true;
      // Also skip browser back/forward cache navigation
      const navEntries = performance.getEntriesByType ? performance.getEntriesByType('navigation') : [];
      if (seen && navEntries.length && navEntries[0].type === 'back_forward') return true;
      // If seen already in this exact tab and not a reload/direct launch, skip
      if (seen && navEntries.length && navEntries[0].type === 'navigate' && ref.startsWith(window.location.origin)) return true;
    } catch (e) {}
    return false;
  }

  function initOpeningIntro() {
    const overlay = document.getElementById('openingIntroOverlay');
    const skipBtn = document.getElementById('skipIntroBtn');
    const replayBtn = document.getElementById('replayIntroBtn');
    const statusTxt = document.getElementById('introLoadText');
    let finishTimer = null;
    let pctInterval = null;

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

    function finishIntro(immediate) {
      clearTimers();
      try {
        sessionStorage.setItem('ccp_intro_v3', '1');
      } catch (e) {}

      if (!overlay) {
        animateHeroContent();
        return;
      }

      if (immediate) {
        overlay.classList.add('hidden-intro');
        overlay.classList.remove('fade-out-intro');
        animateHeroContent();
        return;
      }

      overlay.classList.add('fade-out-intro');
      setTimeout(() => {
        overlay.classList.add('hidden-intro');
        overlay.classList.remove('fade-out-intro');
        animateHeroContent();
      }, 650);
    }

    function restartCssAnimations() {
      if (!overlay) return;
      const animated = overlay.querySelectorAll('.ag-intro-stem, .ag-intro-leaf-l, .ag-intro-leaf-r, .ag-intro-title, .ag-intro-tagline, .ag-intro-progress-fill, .ag-intro-field-wave');
      animated.forEach((el) => {
        el.style.animation = 'none';
        void el.offsetWidth; // trigger reflow to restart CSS keyframe timeline
        el.style.animation = '';
      });
    }

    function startIntro(isReplay) {
      if (!overlay) {
        animateHeroContent();
        return;
      }
      clearTimers();
      overlay.classList.remove('hidden-intro', 'fade-out-intro');
      if (isReplay) restartCssAnimations();

      const startTime = Date.now();
      const durationMs = 4300;
      pctInterval = setInterval(() => {
        const pct = Math.min(100, Math.round(((Date.now() - startTime) / durationMs) * 100));
        if (statusTxt) {
          statusTxt.textContent = `Initializing 3D Agricultural Environment... ${pct}%`;
        }
        if (pct >= 100) {
          clearInterval(pctInterval);
          pctInterval = null;
        }
      }, 60);

      finishTimer = setTimeout(() => {
        finishIntro(false);
      }, 4500);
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
