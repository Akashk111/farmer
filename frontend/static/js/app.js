// Shared frontend utilities, searchable 31-district selectors, and scroll reveal for Crop Choice Planner

function populateTalukSelect(districtSelectId, talukSelectId, districtsMap, currentTaluk) {
  const distEl = document.getElementById(districtSelectId);
  const talukEl = document.getElementById(talukSelectId);
  if (!distEl || !talukEl || !districtsMap) return;

  const updateTaluks = () => {
    const dist = distEl.value;
    const taluks = (districtsMap[dist] && districtsMap[dist].taluks) ? districtsMap[dist].taluks : [];
    const prev = currentTaluk || talukEl.value;
    talukEl.innerHTML = '<option value="">-- Select Taluk (Optional) --</option>';
    taluks.forEach((t) => {
      const opt = document.createElement('option');
      opt.value = t;
      opt.textContent = t;
      if (t === prev) opt.selected = true;
      talukEl.appendChild(opt);
    });
    talukEl.dispatchEvent(new Event('change'));
  };

  distEl.addEventListener('change', updateTaluks);
  updateTaluks();
}

function populateVillageSelect(districtSelectId, talukSelectId, villageSelectId, districtsMap, currentVillage) {
  const distEl = document.getElementById(districtSelectId);
  const talukEl = document.getElementById(talukSelectId);
  const vilEl = document.getElementById(villageSelectId);
  if (!distEl || !talukEl || !vilEl || !districtsMap) return;

  const updateVillages = () => {
    const dist = distEl.value;
    const taluk = talukEl.value;
    const villagesObj = (districtsMap[dist] && districtsMap[dist].villages) ? districtsMap[dist].villages : {};
    const list = (taluk && villagesObj[taluk]) ? villagesObj[taluk] : [];
    const prev = currentVillage || vilEl.value;

    vilEl.innerHTML = '';
    const defaultOpt = document.createElement('option');
    defaultOpt.value = '';
    defaultOpt.textContent = list.length ? '-- Select Village (Optional) --' : '-- No preset villages for taluk --';
    vilEl.appendChild(defaultOpt);

    list.forEach((v) => {
      const opt = document.createElement('option');
      opt.value = v;
      opt.textContent = v;
      if (v === prev) opt.selected = true;
      vilEl.appendChild(opt);
    });
  };

  talukEl.addEventListener('change', updateVillages);
  updateVillages();
}

function initSearchableDistrictSelect(searchInputId, selectId) {
  const searchEl = document.getElementById(searchInputId);
  const selectEl = document.getElementById(selectId);
  if (!searchEl || !selectEl) return;

  const originalOptions = Array.from(selectEl.options).map((opt) => ({
    value: opt.value,
    text: opt.textContent,
    selected: opt.selected,
  }));

  searchEl.addEventListener('input', () => {
    const q = searchEl.value.trim().toLowerCase();
    const currentVal = selectEl.value;
    selectEl.innerHTML = '';

    const matched = originalOptions.filter((o) => o.text.toLowerCase().includes(q));
    if (matched.length === 0) {
      const emptyOpt = document.createElement('option');
      emptyOpt.value = '';
      emptyOpt.textContent = 'No matching district';
      selectEl.appendChild(emptyOpt);
      return;
    }

    matched.forEach((o, idx) => {
      const opt = document.createElement('option');
      opt.value = o.value;
      opt.textContent = o.text;
      if (q && idx === 0) {
        opt.selected = true;
      } else if (!q && o.value === currentVal) {
        opt.selected = true;
      }
      selectEl.appendChild(opt);
    });

    if (q) {
      selectEl.dispatchEvent(new Event('change'));
    }
  });
}

function attachDeleteConfirmations() {
  document.querySelectorAll('form[data-confirm]').forEach((form) => {
    form.addEventListener('submit', (e) => {
      const msg = form.getAttribute('data-confirm') || 'Are you sure you want to proceed?';
      if (!window.confirm(msg)) {
        e.preventDefault();
      }
    });
  });
}

function initScrollEffects() {
  const nav = document.querySelector('.ag-navbar');
  if (nav) {
    const onScroll = () => {
      nav.classList.toggle('scrolled', window.scrollY > 18);
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
  }

  const revealEls = document.querySelectorAll('.reveal-up');
  if (revealEls.length > 0 && 'IntersectionObserver' in window) {
    const obs = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('revealed');
            obs.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.1 }
    );
    revealEls.forEach((el) => obs.observe(el));
  } else {
    revealEls.forEach((el) => el.classList.add('revealed'));
  }
}

function initSidebarCollapse() {
  const ws = document.getElementById('agWorkspace');
  const btn = document.getElementById('sidebarCollapseBtn');
  if (!ws || !btn) return;
  try {
    if (localStorage.getItem('ccp_sidebar_collapsed') === '1') {
      ws.classList.add('sidebar-collapsed');
    }
  } catch (e) {}
  btn.addEventListener('click', () => {
    ws.classList.toggle('sidebar-collapsed');
    try {
      localStorage.setItem('ccp_sidebar_collapsed', ws.classList.contains('sidebar-collapsed') ? '1' : '0');
    } catch (e) {}
  });
}

document.addEventListener('DOMContentLoaded', () => {
  attachDeleteConfirmations();
  initScrollEffects();
  initSidebarCollapse();
});
