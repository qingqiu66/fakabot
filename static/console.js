/* ============================================================
   控制台交互（console.js）· FakaBot 管理后台
   1) 主题切换（浅 / 深，记忆在 localStorage）
   2) 手机端底部标签栏：选中滑块跟手弹簧 + 「更多」格变当前入口
   3) 「更多」Bottom Sheet：遮罩 / Esc / 下拉 >55% 关闭 / 长按拖动排序
   4) Toast：入场上浮 + 自动消失（错误不自动消失）
   5) 复制按钮（发货内容）
   6) 长表单「未保存」吸底条：有改动才浮出，可放弃 / 保存，离开页面前拦一下
   7) 提交防重复：点过保存就禁用按钮并改文案，避免连点建出两条
   8) 刚保存的那一行闪一下（服务端带 ?hl=<id>）
   全量支持 prefers-reduced-motion 降级。
   ============================================================ */
(() => {
  'use strict';

  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const reduce = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
  const KEY_THEME = 'fakabot.theme';
  const KEY_MORE_ORDER = 'fakabot.more.order';

  /* ---------------- 1. 主题 ---------------- */
  function currentTheme() {
    return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
  }
  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    const btn = $('#themeToggle');
    if (btn) {
      btn.setAttribute('aria-label', theme === 'dark' ? '切换到浅色' : '切换到深色');
      btn.dataset.theme = theme;
      const sun = $('.ico-sun', btn), moon = $('.ico-moon', btn);
      if (sun && moon) {
        sun.style.display = theme === 'dark' ? 'none' : 'block';
        moon.style.display = theme === 'dark' ? 'block' : 'none';
      }
    }
    try { localStorage.setItem(KEY_THEME, theme); } catch (_) {}
  }
  function bindTheme() {
    applyTheme(currentTheme());
    const btn = $('#themeToggle');
    if (btn) btn.addEventListener('click', () => applyTheme(currentTheme() === 'dark' ? 'light' : 'dark'));
  }

  /* ---------------- 2. 底部标签栏 ---------------- */
  const tabbar = $('#tabbar');
  const ind = $('#tabbarInd');
  const moreBtn = $('#tabbarMore');
  const sheet = $('#moreSheet');
  const scrim = $('#sheetScrim');
  const tilesHost = $('#moreTiles');

  function tabItems() {
    return tabbar ? $$('.tabbar__item', tabbar) : [];
  }

  function moveIndicator(animate = true) {
    if (!tabbar || !ind) return;
    const active = tabbar.querySelector('.tabbar__item.is-on:not([hidden])');
    if (!active || !tabbar.offsetWidth) { ind.style.opacity = '0'; return; }
    const r = active.getBoundingClientRect();
    const base = tabbar.getBoundingClientRect();
    ind.style.opacity = '1';
    // 指示器是 tabbar 内的绝对定位元素，静态位置已在 padding(5px) 内侧 → 差值扣掉 5
    ind.style.width = `${r.width}px`;
    ind.style.transform = `translateX(${(r.left - base.left - 5).toFixed(2)}px)`;
    if (!animate || reduce()) ind.style.transition = 'none';
    else ind.style.transition = '';
  }

  /* 「更多」格：进了哪一页就换成那个入口的图标 + 文字（抽屉把手，不是目的地）
     注意：写 DOM 会触发 MutationObserver → 再进这里。所有写入都必须"先比较后写"，
     否则 textContent / innerHTML 每次都算一次 childList 变更，observer 自激成死循环。 */
  let syncing = false;

  function setText(el, text) {
    if (el && el.textContent !== text) el.textContent = text;
  }

  function syncMoreTile() {
    if (!moreBtn || syncing) return;
    syncing = true;
    try {
      const page = document.body.dataset.page || '';
      const tile = tilesHost ? $(`.tile[data-key="${page}"]`, tilesHost) : null;
      const iconSlot = $('.tabbar__more-ico', moreBtn);
      const labelSlot = $('.tabbar__more-label', moreBtn);
      $$('.tile', tilesHost || document).forEach((t) => {
        const on = t.dataset.key === page;
        if (t.classList.contains('is-current') !== on) t.classList.toggle('is-current', on);
        const has = t.hasAttribute('aria-current');
        if (on && !has) t.setAttribute('aria-current', 'page');
        if (!on && has) t.removeAttribute('aria-current');
      });
      const overflowKeys = tilesHost ? $$('.tile', tilesHost).map((t) => t.dataset.key) : [];
      if (tile && iconSlot && labelSlot) {
        const svg = tile.querySelector('svg');
        if (iconSlot.dataset.who !== page) {
          iconSlot.innerHTML = svg ? svg.outerHTML : '';
          iconSlot.dataset.who = page;
        }
        const narrow = moreBtn.offsetWidth < 70;
        setText(labelSlot, narrow ? (tile.dataset.short || tile.dataset.label || '更多') : (tile.dataset.label || '更多'));
        if (!moreBtn.classList.contains('is-context')) moreBtn.classList.add('is-context');
        const label = `更多，当前在${tile.dataset.label || ''}`;
        if (moreBtn.getAttribute('aria-label') !== label) moreBtn.setAttribute('aria-label', label);
      } else if (iconSlot && labelSlot) {
        if (iconSlot.dataset.who !== '') {
          iconSlot.innerHTML = moreBtn.dataset.moreIcon || '';
          iconSlot.dataset.who = '';
        }
        setText(labelSlot, '更多');
        if (moreBtn.classList.contains('is-context')) moreBtn.classList.remove('is-context');
        if (moreBtn.getAttribute('aria-label') !== '更多') moreBtn.setAttribute('aria-label', '更多');
      }
      $$('.tabbar__item', tabbar).forEach((el) => {
        const key = el.dataset.key;
        const on = key === 'more' ? overflowKeys.includes(page) : key === page;
        if (el.classList.contains('is-on') !== on) el.classList.toggle('is-on', on);
      });
    } finally {
      syncing = false;
    }
  }

  /* ---------------- 3. Sheet ---------------- */
  let sheetOpen = false;

  function openSheet() {
    if (!sheet || sheetOpen) return;
    sheetOpen = true;
    sheet.hidden = false;
    scrim.hidden = false;
    requestAnimationFrame(() => {
      sheet.classList.add('is-open');
      scrim.classList.add('is-open');
    });
    moreBtn?.setAttribute('aria-expanded', 'true');
    const first = $('.tile', sheet);
    if (first) first.focus({ preventScroll: true });
    document.addEventListener('keydown', onSheetKey);
  }

  function closeSheet() {
    if (!sheet || !sheetOpen) return;
    sheetOpen = false;
    sheet.classList.remove('is-open');
    scrim.classList.remove('is-open');
    moreBtn?.setAttribute('aria-expanded', 'false');
    const done = () => {
      if (sheetOpen) return;
      sheet.hidden = true;
      scrim.hidden = true;
    };
    if (reduce()) done();
    else setTimeout(done, 280);
    document.removeEventListener('keydown', onSheetKey);
    moreBtn?.focus({ preventScroll: true });
  }

  function onSheetKey(e) {
    if (e.key === 'Escape') {
      e.stopPropagation();
      closeSheet();
    }
  }

  /* 下拉关闭：Pointer 手势，>55% 即弃 */
  function bindSheetDrag() {
    if (!sheet) return;
    let startY = 0, dy = 0, dragging = false;
    const onDown = (e) => {
      if (!sheetOpen) return;
      if (!(e.target.closest('.sheet__grip') || e.target.closest('.sheet__head'))) return;
      dragging = true;
      startY = e.clientY;
      dy = 0;
      sheet.style.transition = 'none';
      sheet.setPointerCapture?.(e.pointerId);
    };
    const onMove = (e) => {
      if (!dragging) return;
      dy = Math.max(0, e.clientY - startY);
      sheet.style.transform = `translateY(${dy}px)`;
    };
    const onUp = () => {
      if (!dragging) return;
      dragging = false;
      sheet.style.transition = '';
      sheet.style.transform = '';
      const h = sheet.getBoundingClientRect().height || 1;
      if (dy > h * 0.55) closeSheet();
    };
    sheet.addEventListener('pointerdown', onDown);
    sheet.addEventListener('pointermove', onMove);
    sheet.addEventListener('pointerup', onUp);
    sheet.addEventListener('pointercancel', onUp);
  }

  /* 长按拖动排序：380ms 长按 / 8px 死区 / FLIP 落位 / localStorage */
  function bindTileSort() {
    if (!tilesHost) return;
    const tiles = () => $$('.tile', tilesHost);
    let timer = 0, dragging = null, startX = 0, startY = 0, armed = false, skipClick = false;

    function persist() {
      try {
        localStorage.setItem(KEY_MORE_ORDER, JSON.stringify(tiles().map((t) => t.dataset.key)));
      } catch (_) {}
    }
    function restore() {
      let order = [];
      try { order = JSON.parse(localStorage.getItem(KEY_MORE_ORDER) || '[]'); } catch (_) {}
      if (!order.length) return;
      const map = new Map(tiles().map((t) => [t.dataset.key, t]));
      order.forEach((k) => { const el = map.get(k); if (el) tilesHost.appendChild(el); });
    }

    function layoutRect(el) {
      const keep = el.style.transform;
      el.style.transform = 'none';
      const r = el.getBoundingClientRect();
      el.style.transform = keep;
      return r;
    }

    tilesHost.addEventListener('pointerdown', (e) => {
      const tile = e.target.closest('.tile');
      if (!tile || e.button !== 0) return;
      skipClick = false;
      startX = e.clientX;
      startY = e.clientY;
      armed = false;
      timer = setTimeout(() => {
        armed = true;
        dragging = tile;
        tile.style.transition = 'none';
        tile.style.zIndex = '3';
        tile.style.cursor = 'grabbing';
        tile.animate?.([{ transform: 'scale(1)' }, { transform: 'scale(1.04)' }], { duration: 120, fill: 'forwards' });
      }, 380);
    });

    tilesHost.addEventListener('pointermove', (e) => {
      if (!armed) {
        if (Math.abs(e.clientX - startX) > 8 || Math.abs(e.clientY - startY) > 8) clearTimeout(timer);
        return;
      }
      if (!dragging) return;
      const host = tilesHost.getBoundingClientRect();
      const dx = Math.max(host.left + 8 - startX, Math.min(e.clientX - startX, host.right - 8 - startX));
      const dyy = Math.max(host.top + 8 - startY, Math.min(e.clientY - startY, host.bottom - 8 - startY));
      dragging.style.transform = `translate(${dx}px, ${dyy}px)`;
      const center = { x: e.clientX, y: e.clientY };
      const next = tiles().find((t) => {
        if (t === dragging) return false;
        const r = layoutRect(t);
        return center.x > r.left && center.x < r.right && center.y > r.top && center.y < r.bottom;
      });
      if (next) {
        const list = tiles();
        const from = list.indexOf(dragging), to = list.indexOf(next);
        if (to < from) tilesHost.insertBefore(dragging, next);
        else tilesHost.insertBefore(dragging, next.nextSibling);
      }
      e.preventDefault();
    });

    const end = () => {
      clearTimeout(timer);
      if (dragging) {
        dragEnd(dragging);
        skipClick = true;
      }
      dragging = null;
      armed = false;
    };
    function dragEnd(tile) {
      tile.style.transition = '';
      const from = tile.getBoundingClientRect();
      tile.style.transform = '';
      tile.style.zIndex = '';
      tile.style.cursor = '';
      if (!reduce()) {
        const to = tile.getBoundingClientRect();
        tile.animate?.(
          [{ transform: `translate(${from.left - to.left}px, ${from.top - to.top}px)` }, { transform: 'none' }],
          { duration: 300, easing: 'cubic-bezier(.32,.72,0,1)' }
        );
      }
      persist();
    }
    tilesHost.addEventListener('pointerup', end);
    tilesHost.addEventListener('pointercancel', end);
    tilesHost.addEventListener('click', (e) => {
      if (skipClick) { e.preventDefault(); e.stopPropagation(); skipClick = false; return; }
      const tile = e.target.closest('.tile');
      if (!tile || !sheetOpen) return;
      // 点一格：正常跳转（<a>），「更多」格随之变成当前入口
    });
    tilesHost.addEventListener('keydown', (e) => {
      if (!e.altKey || (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight')) return;
      const tile = e.target.closest('.tile');
      if (!tile) return;
      e.preventDefault();
      if (e.key === 'ArrowLeft' && tile.previousElementSibling) {
        tilesHost.insertBefore(tile, tile.previousElementSibling);
      } else if (e.key === 'ArrowRight' && tile.nextElementSibling) {
        tilesHost.insertBefore(tile.nextElementSibling, tile);
      }
      persist();
      tile.focus();
    });

    restore();
  }

  function bindTabbar() {
    if (!tabbar) return;
    tabbar.addEventListener('click', (e) => {
      const btn = e.target.closest('.tabbar__more');
      if (btn) {
        e.preventDefault();
        if (sheetOpen) closeSheet(); else openSheet();
      }
    });
    scrim?.addEventListener('click', closeSheet);
    $$('[data-sheet-close]').forEach((b) => b.addEventListener('click', closeSheet));
    addEventListener('resize', () => { moveIndicator(false); syncMoreTile(); }, { passive: true });
    matchMedia('(max-width: 860px)').addEventListener('change', () => { moveIndicator(false); syncMoreTile(); });
    let moRaf = 0;
    new MutationObserver(() => {
      if (moRaf) return;
      moRaf = requestAnimationFrame(() => {
        moRaf = 0;
        moveIndicator(false);
        syncMoreTile();
      });
    }).observe(tabbar, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] });
    moveIndicator(false);
    syncMoreTile();
  }

  /* ---------------- 4. Toast ---------------- */
  function bindToast() {
    $$('.toast').forEach((t) => {
      requestAnimationFrame(() => t.classList.add('is-in'));
      const bad = t.classList.contains('toast--bad');
      const close = () => {
        t.classList.remove('is-in');
        setTimeout(() => t.remove(), 240);
      };
      const x = $('.toast__x', t);
      if (x) x.addEventListener('click', close);
      if (!bad) setTimeout(close, 4200);   // 失败提示留给用户自己关
    });
  }

  /* ---------------- 5. 复制 ---------------- */
  function bindCopy() {
    document.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-copy]');
      if (!btn) return;
      e.preventDefault();
      const el = document.querySelector(btn.getAttribute('data-copy'));
      if (!el) return;
      const val = ('value' in el ? el.value : el.textContent) || '';
      const done = () => {
        const old = btn.textContent;
        btn.textContent = '已复制';
        setTimeout(() => { btn.textContent = old; }, 1200);
      };
      if (navigator.clipboard?.writeText) navigator.clipboard.writeText(val).then(done, done);
      else done();
    });
  }

  /* 输入框右下角是页面上唯一的可拖拽手柄（不是分屏）。双击手柄 = 高度归位，
     等价 React 里的 onDoubleClick；配合 Esc 关浮层，构成"拖过界也能一键复原"。 */
  function bindTextareaReset() {
    $$('.textarea').forEach((t) => {
      t.addEventListener('dblclick', () => {
        t.style.height = '';
      });
    });
  }

  /* ---------------- 6. 未保存吸底条 ----------------
     只对"长表单"生效：<form class="form">。行内小表单（保存/删除按钮）不动，
     否则点一下按钮还弹一条"未保存"提示，纯噪音。 */
  const dirtyForms = new Map();   // form -> { initial, bar }

  function formSnapshot(form) {
    const fd = new FormData(form);
    const out = [];
    for (const [k, v] of fd.entries()) out.push(k + '\u0000' + (typeof v === 'string' ? v : v.name));
    return out.sort().join('\u0001');
  }

  function isDirty(form) {
    const st = dirtyForms.get(form);
    return st ? st.initial !== formSnapshot(form) : false;
  }

  function makeBar(form) {
    const bar = document.createElement('div');
    bar.className = 'savebar lg lg--thick';
    bar.setAttribute('role', 'status');
    bar.innerHTML =
      '<span class="savebar__dot" aria-hidden="true"></span>' +
      '<span class="savebar__text">有未保存的修改</span>' +
      '<span class="savebar__acts">' +
      '<button class="btn btn--ghost btn--sm" type="button" data-savebar="discard">放弃</button>' +
      '<button class="btn btn--sm" type="button" data-savebar="save">保存</button>' +
      '</span>';
    bar.addEventListener('click', (e) => {
      const act = e.target.closest('[data-savebar]')?.dataset.savebar;
      if (!act) return;
      if (act === 'discard') {
        form.reset();
        // reset 不会触发 input 事件，手动同步一次状态
        dirtyForms.get(form).initial = formSnapshot(form);
        syncBar(form);
      } else {
        // requestSubmit 会走正常校验和提交链路（含防重复提交）
        if (form.requestSubmit) form.requestSubmit();
        else form.submit();
      }
    });
    document.body.appendChild(bar);
    return bar;
  }

  function syncBar(form) {
    const st = dirtyForms.get(form);
    if (!st) return;
    const dirty = isDirty(form);
    st.bar.classList.toggle('is-on', dirty);
    if (dirty) {
      // 记住哪个表单脏了，离开页面前拦一下
      st.bar.dataset.formId = form.id || form.getAttribute('action') || 'form';
    }
  }

  function bindSaveBar() {
    const forms = $$('form.form');
    if (!forms.length) return;
    if (document.documentElement.dataset.uiSavebar === 'none') return;
    forms.forEach((form) => {
      if (dirtyForms.has(form)) return;
      dirtyForms.set(form, { initial: formSnapshot(form), bar: null });
      dirtyForms.get(form).bar = makeBar(form);
      const onChange = () => syncBar(form);
      form.addEventListener('input', onChange);
      form.addEventListener('change', onChange);
      form.addEventListener('reset', () => setTimeout(onChange, 0));
    });

    addEventListener('beforeunload', (e) => {
      for (const form of dirtyForms.keys()) {
        if (isDirty(form)) {
          e.preventDefault();
          e.returnValue = '';
          return '';
        }
      }
      return undefined;
    });
  }

  /* ---------------- 7. 提交防重复 ---------------- */
  function bindSubmitGuard() {
    document.addEventListener('submit', (e) => {
      const form = e.target;
      if (!(form instanceof HTMLFormElement)) return;
      const btns = $$('button[type="submit"], button:not([type])', form);
      const hits = btns.filter((b) => !b.disabled);
      hits.forEach((b) => {
        b.disabled = true;
        if (!b.dataset.label) b.dataset.label = b.textContent;
        if (!b.classList.contains('rowbtn')) b.textContent = '处理中…';
      });
      // 提交失败（页面没跳走）时把按钮放回去，别让用户卡在"处理中"
      setTimeout(() => {
        hits.forEach((b) => {
          b.disabled = false;
          if (b.dataset.label && !b.classList.contains('rowbtn')) b.textContent = b.dataset.label;
        });
      }, 12000);
    }, true);
  }

  /* ---------------- 8. 刚保存的那一行闪一下 ---------------- */
  function bindFlash() {
    const id = (window.__flash || '').trim();
    if (!id) return;
    requestAnimationFrame(() => {
      const hit = document.getElementById('p' + id) || document.getElementById('c' + id) || $('tr[data-id="' + id + '"]');
      if (!hit) return;
      hit.classList.add('is-flash');
      if (!reduce()) {
        setTimeout(() => hit.classList.remove('is-flash'), 1600);
      }
    });
  }

  /* ---------------- 9. 键盘：/ 聚焦搜索 ---------------- */
  function bindKeyboard() {
    addEventListener('keydown', (e) => {
      if (e.key !== '/' || e.metaKey || e.ctrlKey || e.altKey) return;
      const el = document.activeElement;
      const typing = el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' ||
        el.tagName === 'SELECT' || el.isContentEditable);
      if (typing) return;
      const box = $('input[name="q"], input[type="search"]');
      if (!box) return;
      e.preventDefault();
      box.focus();
      box.select();
    });
  }

  function boot() {
    bindTheme();
    bindTabbar();
    bindSheetDrag();
    bindTileSort();
    bindToast();
    bindCopy();
    bindTextareaReset();
    bindSaveBar();
    bindSubmitGuard();
    bindFlash();
    bindKeyboard();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
