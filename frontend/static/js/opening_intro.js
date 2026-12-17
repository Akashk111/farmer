// Signature 4-Second Apple-Inspired Opening Experience & Scroll Choreography
(function () {
  const INTRO_STORAGE_KEY = 'ccp_signature_intro_v1';
  const INTRO_DURATION_MS = 4000;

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

  function initScrollReveals() {
    const reveals = document.querySelectorAll('.reveal-up');
    if (!reveals.length) return;
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced || !('IntersectionObserver' in window)) {
      reveals.forEach((el) => el.classList.add('is-visible'));
      return;
    }
    const obs = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            if (typeof gsap !== 'undefined') {
              gsap.fromTo(
                entry.target,
                { y: 26, opacity: 0 },
                { y: 0, opacity: 1, duration: 0.75, ease: 'power3.out', clearProps: 'transform' }
              );
            }
            entry.target.classList.add('is-visible');
            obs.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.12 }
    );
    reveals.forEach((el) => obs.observe(el));
  }

  function animateHeroAndNav() {
    const els = document.querySelectorAll('.hero-anim-ltr');
    const nav = document.querySelector('.ag-navbar');
    const heroMedia = document.querySelector('.ag-hero-organic-wrap');
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    if (reduced || typeof gsap === 'undefined') {
      els.forEach((el) => {
        el.style.opacity = '1';
        el.style.transform = 'none';
      });
      if (nav) nav.style.opacity = '1';
      return;
    }

    if (nav) {
      gsap.fromTo(nav, { opacity: 0, y: -10 }, { opacity: 1, y: 0, duration: 0.65, ease: 'power2.out', clearProps: 'transform' });
    }
    if (heroMedia) {
      gsap.fromTo(
        heroMedia,
        { scale: 1.06, opacity: 0.85 },
        { scale: 1, opacity: 1, duration: 0.95, ease: 'power3.out', clearProps: 'transform' }
      );
    }
    if (els.length) {
      gsap.fromTo(
        els,
        { y: 22, opacity: 0 },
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

  function initOpeningIntro() {
    const overlay = document.getElementById('openingIntroOverlay');
    const skipBtn = document.getElementById('skipIntroBtn');
    const exploreBtn = document.getElementById('exploreIntroBtn');
    const replayBtn = document.getElementById('replayIntroBtn');
    let finishTimer = null;

    function clearTimers() {
      if (finishTimer) {
        clearTimeout(finishTimer);
        finishTimer = null;
      }
    }

    function finishIntro(immediate) {
      clearTimers();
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
      }, 720);
    }

    function restartCssAnimations() {
      if (!overlay) return;
      const animated = overlay.querySelectorAll(
        '.ag-intro-light-bloom, .ag-intro-visual-frame, .ag-intro-visual-img, .ag-intro-eyebrow, .ag-intro-title, .ag-intro-tagline, .ag-intro-explore-min'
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
    initScrollReveals();
  });
})();
