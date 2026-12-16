// Theme Switcher + Bilingual Kannada/English Voice Assistant (Speech-to-Text + Text-to-Speech + Text Fallback)
(function () {
  function initThemeToggle() {
    const root = document.documentElement;
    const saved = localStorage.getItem('ccp_theme') || 'light';
    root.setAttribute('data-theme', saved);

    const btn = document.getElementById('themeToggleBtn');
    const icon = document.getElementById('themeToggleIcon');
    const updateIcon = (mode) => {
      if (!icon) return;
      icon.className = mode === 'dark' ? 'bi bi-sun-fill text-warning' : 'bi bi-moon-stars-fill';
    };
    updateIcon(saved);

    if (btn) {
      btn.addEventListener('click', () => {
        const next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
        root.setAttribute('data-theme', next);
        localStorage.setItem('ccp_theme', next);
        updateIcon(next);
      });
    }
  }

  function initVoiceAssistant() {
    const fab = document.getElementById('voiceAssistantFab');
    const panel = document.getElementById('voiceAssistantPanel');
    const closeBtn = document.getElementById('voicePanelCloseBtn');
    const micBtn = document.getElementById('voiceMicBtn');
    const langSel = document.getElementById('voiceLangSelect');
    const form = document.getElementById('voiceTextForm');
    const inputEl = document.getElementById('voiceTextInput');
    const replyEl = document.getElementById('voiceReplyBox');
    const statusEl = document.getElementById('voiceStatusText');
    if (!fab || !panel) return;

    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    const csrfToken = csrfMeta ? csrfMeta.getAttribute('content') : '';

    fab.addEventListener('click', () => {
      panel.classList.toggle('open');
    });
    if (closeBtn) {
      closeBtn.addEventListener('click', () => panel.classList.remove('open'));
    }

    function speakText(text, langCode) {
      if (!('speechSynthesis' in window) || !text) return;
      try {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(text);
        utter.lang = langCode === 'kn' ? 'kn-IN' : 'en-IN';
        utter.rate = 0.96;
        window.speechSynthesis.speak(utter);
      } catch (e) {}
    }

    function submitQuery(queryText) {
      const langCode = langSel ? langSel.value : (document.documentElement.lang === 'kn' ? 'kn' : 'en');
      if (replyEl) replyEl.textContent = 'Processing...';
      fetch('/api/voice-query', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrfToken,
        },
        body: JSON.stringify({ query: queryText, lang: langCode }),
      })
        .then((r) => r.json())
        .then((data) => {
          const msg = data.reply || 'Command processed.';
          if (replyEl) {
            replyEl.innerHTML = '';
            if (data.source_type) {
              const badge = document.createElement('span');
              badge.className = 'badge bg-success-subtle text-success border border-success-subtle mb-2 d-inline-block';
              badge.textContent = data.source_type;
              replyEl.appendChild(badge);
            }
            const p = document.createElement('div');
            p.textContent = msg;
            replyEl.appendChild(p);
            if (data.navigate_url) {
              const a = document.createElement('a');
              a.href = data.navigate_url;
              a.className = 'btn btn-sm btn-ag-primary mt-2 d-inline-block';
              a.textContent = data.kind === 'nav' ? 'Opening Page...' : 'View Related Page';
              replyEl.appendChild(document.createElement('br'));
              replyEl.appendChild(a);
              if (data.kind === 'nav') {
                setTimeout(() => {
                  window.location.href = data.navigate_url;
                }, 1100);
              }
            }
          }
          speakText(msg, langCode);
        })
        .catch(() => {
          if (replyEl) replyEl.textContent = 'Voice helper could not reach backend. Use navigation menu above.';
        });
    }

    if (form) {
      form.addEventListener('submit', (e) => {
        e.preventDefault();
        const val = (inputEl ? inputEl.value : '').trim();
        if (val) submitQuery(val);
      });
    }

    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      if (micBtn) micBtn.disabled = true;
      if (statusEl) statusEl.textContent = 'Browser microphone Speech-to-Text unavailable here — type your command below instead.';
      return;
    }

    const rec = new SpeechRec();
    rec.interimResults = false;
    rec.maxAlternatives = 1;

    if (micBtn) {
      micBtn.addEventListener('click', () => {
        const langCode = langSel ? langSel.value : 'en';
        rec.lang = langCode === 'kn' ? 'kn-IN' : 'en-IN';
        try {
          rec.start();
          if (statusEl) statusEl.textContent = langCode === 'kn' ? 'ಕೇಳುತ್ತಿದೆ... ಮಾತನಾಡಿ' : 'Listening... speak your command';
          micBtn.classList.add('btn-danger');
        } catch (e) {}
      });
    }

    rec.onresult = (evt) => {
      const transcript = (evt.results[0][0].transcript || '').trim();
      if (inputEl) inputEl.value = transcript;
      if (statusEl) statusEl.textContent = `Heard: "${transcript}"`;
      if (micBtn) micBtn.classList.remove('btn-danger');
      submitQuery(transcript);
    };

    rec.onerror = () => {
      if (micBtn) micBtn.classList.remove('btn-danger');
      if (statusEl) statusEl.textContent = 'Microphone blocked or unavailable. Use the text box below.';
    };

    rec.onend = () => {
      if (micBtn) micBtn.classList.remove('btn-danger');
    };
  }

  document.addEventListener('DOMContentLoaded', () => {
    initThemeToggle();
    initVoiceAssistant();
  });
})();
