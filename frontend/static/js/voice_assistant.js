// Theme Switcher + Bilingual Kannada/English Voice Assistant (Speech-to-Text + Text-to-Speech + Chat History)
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
    const stopBtn = document.getElementById('voiceStopBtn');
    const clearBtn = document.getElementById('voiceClearBtn');
    const langSel = document.getElementById('voiceLangSelect');
    const form = document.getElementById('voiceTextForm');
    const inputEl = document.getElementById('voiceTextInput');
    const replyEl = document.getElementById('voiceReplyBox');
    const historyEl = document.getElementById('voiceChatHistory');
    const statusEl = document.getElementById('voiceStatusText');
    const stateBadge = document.getElementById('voiceStateBadge');
    if (!fab || !panel) return;

    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    const csrfToken = csrfMeta ? csrfMeta.getAttribute('content') : '';
    let lastFailedQuery = '';
    let isListening = false;

    function setState(label, badgeClass) {
      if (!stateBadge) return;
      stateBadge.textContent = label;
      stateBadge.className = `badge ${badgeClass}`;
      stateBadge.style.fontSize = '0.68rem';
    }

    function appendHistory(role, text) {
      if (!historyEl || !text) return;
      historyEl.style.display = 'block';
      const item = document.createElement('div');
      item.className = role === 'user'
        ? 'p-1 px-2 mb-1 rounded bg-success-subtle text-dark small text-end'
        : 'p-1 px-2 mb-1 rounded bg-white border small text-start';
      item.textContent = (role === 'user' ? 'You: ' : 'AI: ') + text;
      historyEl.appendChild(item);
      historyEl.scrollTop = historyEl.scrollHeight;
    }

    fab.addEventListener('click', () => {
      panel.classList.toggle('open');
    });
    if (closeBtn) {
      closeBtn.addEventListener('click', () => panel.classList.remove('open'));
    }

    function stopSpeaking() {
      if ('speechSynthesis' in window) {
        try { window.speechSynthesis.cancel(); } catch (e) {}
      }
      if (stopBtn) stopBtn.classList.add('d-none');
      setState('Ready', 'bg-light text-muted border');
    }

    if (stopBtn) {
      stopBtn.addEventListener('click', stopSpeaking);
    }

    if (clearBtn) {
      clearBtn.addEventListener('click', () => {
        stopSpeaking();
        if (historyEl) {
          historyEl.innerHTML = '';
          historyEl.style.display = 'none';
        }
        if (replyEl) {
          replyEl.textContent = 'Conversation cleared. Ask any crop, soil, weather, or market question.';
        }
        if (inputEl) inputEl.value = '';
        setState('Ready', 'bg-light text-muted border');
      });
    }

    function speakText(text, langCode) {
      if (!('speechSynthesis' in window) || !text) return;
      try {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(text);
        utter.lang = langCode === 'kn' ? 'kn-IN' : 'en-IN';
        utter.rate = 0.96;
        utter.onstart = () => {
          setState('Speaking...', 'bg-success text-white');
          if (stopBtn) stopBtn.classList.remove('d-none');
        };
        utter.onend = () => {
          if (stopBtn) stopBtn.classList.add('d-none');
          setState('Ready', 'bg-light text-muted border');
        };
        utter.onerror = () => {
          if (stopBtn) stopBtn.classList.add('d-none');
          setState('Ready', 'bg-light text-muted border');
        };
        window.speechSynthesis.speak(utter);
      } catch (e) {}
    }

    async function callVoiceApi(queryText, langCode, attempt) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 12000);
      try {
        const resp = await fetch('/api/voice-query', {
          method: 'POST',
          credentials: 'same-origin',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken,
          },
          body: JSON.stringify({ query: queryText, lang: langCode }),
          signal: controller.signal,
        });
        clearTimeout(timer);
        if (!resp.ok) {
          const errJson = await resp.json().catch(() => null);
          throw new Error((errJson && errJson.error) || `Server returned HTTP ${resp.status}`);
        }
        return await resp.json();
      } catch (err) {
        clearTimeout(timer);
        if (attempt < 1) {
          return callVoiceApi(queryText, langCode, attempt + 1);
        }
        throw err;
      }
    }

    function submitQuery(queryText) {
      const cleanQ = (queryText || '').trim();
      if (!cleanQ) return;
      const langCode = langSel ? langSel.value : (document.documentElement.lang === 'kn' ? 'kn' : 'en');

      appendHistory('user', cleanQ);
      setState('Processing...', 'bg-warning text-dark');
      if (replyEl) {
        replyEl.innerHTML = '<span class="spinner-border spinner-border-sm text-success me-2"></span>Analyzing farming query...';
      }

      callVoiceApi(cleanQ, langCode, 0)
        .then((data) => {
          lastFailedQuery = '';
          const msg = data.reply || 'Command processed.';
          appendHistory('ai', msg);
          setState('Ready', 'bg-light text-muted border');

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
        .catch((err) => {
          lastFailedQuery = cleanQ;
          setState('Error', 'bg-danger text-white');
          if (replyEl) {
            replyEl.innerHTML = '';
            const msgDiv = document.createElement('div');
            msgDiv.className = 'text-danger mb-2';
            msgDiv.textContent = `Assistant could not reach backend (${err.message || 'Network error'}).`;
            const retryBtn = document.createElement('button');
            retryBtn.type = 'button';
            retryBtn.className = 'btn btn-sm btn-outline-success';
            retryBtn.textContent = 'Retry Question';
            retryBtn.addEventListener('click', () => submitQuery(lastFailedQuery));
            replyEl.appendChild(msgDiv);
            replyEl.appendChild(retryBtn);
          }
        });
    }

    if (form) {
      form.addEventListener('submit', (e) => {
        e.preventDefault();
        const val = (inputEl ? inputEl.value : '').trim();
        if (val) {
          if (inputEl) inputEl.value = '';
          submitQuery(val);
        }
      });
    }

    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      if (micBtn) micBtn.disabled = true;
      if (statusEl) statusEl.textContent = 'Browser Speech-to-Text unavailable here — type your question below instead.';
      return;
    }

    const rec = new SpeechRec();
    rec.interimResults = false;
    rec.maxAlternatives = 1;

    function resetMicUi() {
      isListening = false;
      if (micBtn) {
        micBtn.classList.remove('btn-danger');
        micBtn.innerHTML = '<i class="bi bi-mic me-1"></i>Speak';
      }
    }

    if (micBtn) {
      micBtn.addEventListener('click', () => {
        if (isListening) {
          try { rec.stop(); } catch (e) {}
          resetMicUi();
          setState('Ready', 'bg-light text-muted border');
          return;
        }
        stopSpeaking();
        const langCode = langSel ? langSel.value : 'en';
        rec.lang = langCode === 'kn' ? 'kn-IN' : 'en-IN';
        try {
          rec.start();
          isListening = true;
          setState('Listening...', 'bg-danger text-white');
          if (statusEl) statusEl.textContent = langCode === 'kn' ? 'ಕೇಳುತ್ತಿದೆ... ಮಾತನಾಡಿ' : 'Listening... speak your question';
          micBtn.classList.add('btn-danger');
          micBtn.innerHTML = '<i class="bi bi-mic-mute-fill me-1"></i>Stop Mic';
        } catch (e) {
          resetMicUi();
        }
      });
    }

    rec.onresult = (evt) => {
      const transcript = (evt.results[0][0].transcript || '').trim();
      if (inputEl) inputEl.value = transcript;
      if (statusEl) statusEl.textContent = `Heard: "${transcript}"`;
      resetMicUi();
      submitQuery(transcript);
    };

    rec.onerror = (evt) => {
      resetMicUi();
      setState('Mic Blocked', 'bg-warning text-dark');
      if (statusEl) {
        statusEl.textContent = evt && evt.error === 'not-allowed'
          ? 'Microphone permission denied. Allow mic access or type below.'
          : 'Microphone unavailable. Use the text box below.';
      }
    };

    rec.onend = () => {
      resetMicUi();
    };
  }

  document.addEventListener('DOMContentLoaded', () => {
    initThemeToggle();
    initVoiceAssistant();
  });
})();
