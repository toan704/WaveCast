/* KIT JS dung chung: toast, dropdown (hop dong B10), nhom tab co chi bao truot (C4), bo nho tam (D1). */
(function () {
  const Kit = {};

  let toastTimer = 0;
  Kit.toast = function (msg) {
    let t = document.getElementById('kit-toast');
    if (!t) { t = document.createElement('div'); t.id = 'kit-toast'; t.className = 'toast'; t.setAttribute('role', 'status'); document.body.appendChild(t); }
    t.textContent = msg; t.classList.add('show');
    clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), 2400);
  };

  Kit.cache = {
    get(k) { try { return JSON.parse(localStorage.getItem('pab:' + k)); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem('pab:' + k, JSON.stringify(v)); } catch (e) {} }
  };

  /* Dropdown: <div class="dd"><button class="ctl dd-btn"><span></span>chevron</button><div class="dd-menu"></div></div> */
  const CHEVRON = '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M7 10l5 5 5-5z"/></svg>';
  Kit.dropdown = function (root, onChange) {
    const btn = root.querySelector('.dd-btn'), menu = root.querySelector('.dd-menu');
    let items = [], value = null;
    btn.innerHTML = '<span></span>' + CHEVRON;
    const label = btn.querySelector('span');
    function close() { menu.classList.remove('open'); btn.setAttribute('aria-expanded', 'false'); }
    function open() {
      document.querySelectorAll('.dd-menu.open').forEach((m) => m !== menu && m.classList.remove('open'));
      menu.classList.add('open'); btn.setAttribute('aria-expanded', 'true');
    }
    btn.addEventListener('click', (e) => { e.stopPropagation(); menu.classList.contains('open') ? close() : open(); });
    menu.addEventListener('click', (e) => {
      const it = e.target.closest('.dd-item'); if (!it) return;
      e.stopPropagation(); api.set(it.dataset.value); close(); onChange && onChange(value);
    });
    document.addEventListener('click', close);
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') close(); });
    const api = {
      setItems(list) {
        const sig = JSON.stringify(list);
        if (sig === api._sig) return; api._sig = sig; items = list;
        menu.innerHTML = '';
        list.forEach((o) => {
          const d = document.createElement('div');
          d.className = 'dd-item'; d.setAttribute('role', 'option'); d.tabIndex = 0;
          d.dataset.value = o.value; d.textContent = o.label; menu.appendChild(d);
        });
        api.set(value);
      },
      set(v) {
        value = v;
        const o = items.find((x) => x.value === v);
        label.textContent = o ? o.label : (v || '');
        menu.querySelectorAll('.dd-item').forEach((d) => d.classList.toggle('selected', d.dataset.value === v));
      },
      get() { return value; },
      isOpen() { return menu.classList.contains('open'); }
    };
    btn.setAttribute('aria-haspopup', 'listbox'); btn.setAttribute('aria-expanded', 'false');
    return api;
  };

  /* Nhom tab: mot cau hinh dung chung. <div class="tabs"><button class="tab" data-panel="id">..</button>..</div> */
  Kit.tabs = function (root, onChange) {
    const ind = document.createElement('span'); ind.className = 'tab-ind'; root.appendChild(ind);
    const tabs = [...root.querySelectorAll('.tab')];
    function place(t) { ind.style.width = t.offsetWidth + 'px'; ind.style.transform = 'translateX(' + t.offsetLeft + 'px)'; }
    function select(t) {
      tabs.forEach((x) => {
        const on = x === t; x.classList.toggle('selected', on); x.setAttribute('aria-selected', on);
        const p = document.getElementById(x.dataset.panel); if (p) p.hidden = !on;
      });
      place(t); onChange && onChange(t.dataset.panel);
    }
    tabs.forEach((t) => t.addEventListener('click', () => select(t)));
    window.addEventListener('resize', () => { const s = tabs.find((x) => x.classList.contains('selected')); s && place(s); });
    return { select(id) { const t = tabs.find((x) => x.dataset.panel === id) || tabs[0]; select(t); } };
  };

  /* Nhom chip chon mot gia tri */
  Kit.choice = function (root, onChange) {
    const btns = [...root.querySelectorAll('.ctl')];
    btns.forEach((b) => b.addEventListener('click', () => { api.set(b.dataset.value); onChange && onChange(b.dataset.value); }));
    const api = { set(v) { btns.forEach((b) => { const on = b.dataset.value === String(v); b.classList.toggle('selected', on); b.setAttribute('aria-pressed', on); }); } };
    return api;
  };

  window.Kit = Kit;
})();
