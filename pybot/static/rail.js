/* ============================================================
   胶囊导航（横向）交互 —— 展开/收起 + 选中 + 滚动时自动收起
   用法：
     <aside class="rail" id="rail"> … </aside>
     <script src="/js/rail.js" defer></script>
   伸给外部：window.Rail.setExpanded(bool) / setActive(index)
   ============================================================ */

(function () {
  const rail = document.querySelector('#rail');
  if (!rail) return;
  const nav = rail.querySelector('.rail__nav');
  const toggle = rail.querySelector('.rail__toggle');
  if (!nav) return;

  const items = () => [...nav.querySelectorAll('.rail__item')];
  const reduce = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function setExpanded(on, persist = true) {
    rail.classList.toggle('is-expanded', on);
    if (toggle) {
      toggle.setAttribute('aria-expanded', String(on));
      toggle.setAttribute('aria-label', on ? '收起导航' : '展开导航');
      const label = toggle.querySelector('.rail__label');
      if (label) label.textContent = on ? '收起' : '展开';
    }
    if (persist) { try { localStorage.setItem('rail-expanded', on ? '1' : '0'); } catch {} }
  }

  function setActive(index) {
    const list = items();
    list.forEach((i) => { i.classList.remove('is-active'); i.removeAttribute('aria-current'); });
    const next = list[index] || list[0];
    if (!next) return;
    next.classList.add('is-active');
    next.setAttribute('aria-current', 'page');
  }

  if (toggle) toggle.addEventListener('click', () => setExpanded(!rail.classList.contains('is-expanded')));

  nav.addEventListener('click', (e) => {
    const item = e.target.closest('.rail__item');
    if (!item) return;
    // 多页面导航：<a href> 让它正常跳转，只由服务端渲染选中态；非链接才拦截
    if (item.tagName !== 'A' || !item.getAttribute('href')) {
      e.preventDefault();
      setActive(items().indexOf(item));
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && rail.classList.contains('is-expanded')) {
      setExpanded(false);
      toggle && toggle.focus();
    }
  });

  /* 滚动时收起：只允许这一个变化（累计 6px 以上、且已经离开顶部才触发，避免惯性抖动） */
  let lastY = window.scrollY;
  let ticking = false;
  window.addEventListener('scroll', () => {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => {
      ticking = false;
      const y = window.scrollY;
      const dy = y - lastY;
      if (Math.abs(dy) < 6) return;
      if (dy > 0 && y > 80 && rail.classList.contains('is-expanded')) setExpanded(false);
      lastY = y;
    });
  }, { passive: true });

  try {
    if (localStorage.getItem('rail-expanded') === '1') rail.classList.add('is-expanded');
  } catch {}

  window.Rail = { setExpanded, setActive };
})();
