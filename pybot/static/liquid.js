/* ============================================================
   v1.6 · 液态玻璃四动效（Liquid Glass motions）
   ① 形变 Squash   按下去横向撑开、纵向压扁（不是等比缩小）
   ② 回弹 Spring   松手先冲过头再收 —— 真的解微分方程，不是 cubic-bezier 假装
   ③ 融合 Gooey    两个形靠高斯模糊 + alpha 对比焊在一起，近连远断
   ④ 流光 Specular 指针移动 → 边缘亮环与内部高光同时跟手
   规范：ui-interaction-spec R19 / R20 / R21；prefers-reduced-motion 全部降级
   —— 不修改 app.js 的逻辑，只旁挂监听（app.js 先绑，本文件后绑，读到的已是新状态）
   ============================================================ */
(() => {
  'use strict';

  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const reduce = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

  /* ---------- 0. SVG 滤镜：goo（融合）与 refract（折射） ----------
     注：CSS 里 filter: url(#x) 指向不存在的 id 时元素会直接不渲染，
     所以必须先注入 defs，再让 goo 图层显形（html.lg-defs-ready）。 */
  function ensureDefs() {
    if ($('#lg-goo')) { document.documentElement.classList.add('lg-defs-ready'); return; }
    const wrap = document.createElement('div');
    wrap.innerHTML = `
<svg width="0" height="0" style="position:absolute;left:-9999px" aria-hidden="true" focusable="false">
  <defs>
    <filter id="lg-goo" x="-35%" y="-35%" width="170%" height="170%" color-interpolation-filters="sRGB">
      <!-- 只有两步：模糊 + alpha 阈值。不要在后面接 feComposite atop ——
           那会把膨胀出来的形状裁回原图形，缝里永远是空的（焊接等于没发生） -->
      <feGaussianBlur in="SourceGraphic" stdDeviation="9" result="b"/>
      <feColorMatrix in="b" mode="matrix"
        values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 19 -9"/>
    </filter>
    <filter id="lg-refract" x="-25%" y="-25%" width="150%" height="150%" color-interpolation-filters="sRGB">
      <feTurbulence type="fractalNoise" baseFrequency="0.05 0.06" numOctaves="2" seed="7" result="n"/>
      <feGaussianBlur in="n" stdDeviation="1.4" result="ns"/>
      <feDisplacementMap in="SourceGraphic" in2="ns" scale="4"
        xChannelSelector="R" yChannelSelector="G"/>
    </filter>
  </defs>
</svg>`;
    document.body.appendChild(wrap.firstElementChild);
    document.documentElement.classList.add('lg-defs-ready');
  }

  /* ---------- 1. 弹簧：阻尼振荡 → WAAPI 关键帧 ----------
     不是"缓动曲线猜一条"，是解 x'' + 2ζω₀x' + ω₀²x = 0：
     ζ<1 必然过冲一次，ζ 越大晃得越少。改 stiffness/damping 立刻能感到"手感"变。 */
  function springFrames({ stiffness = 420, damping = 26, mass = 1, seconds = 0.72, frames = 34 } = {}) {
    const w0 = Math.sqrt(stiffness / mass);
    const z = damping / (2 * Math.sqrt(stiffness * mass));
    const wd = w0 * Math.sqrt(Math.max(1e-4, 1 - z * z));
    const out = [];
    for (let i = 0; i <= frames; i++) {
      const t = (i / frames) * seconds;
      const e = Math.exp(-z * w0 * t);
      const x = 1 - e * (Math.cos(wd * t) + ((z * w0) / wd) * Math.sin(wd * t));
      out.push({ offset: i / frames, x });
    }
    return { frames: out, zeta: z, overshoot: Math.max(...out.map((f) => f.x)) - 1, settle: settleTime(w0, z) };
  }
  function settleTime(w0, z) {
    if (z >= 1) return (4 / w0) * 1000;
    const decay = Math.exp(-z * w0 * 0.0);
    // 幅值衰减到 1% 的时长：t = ln(100)/(ζω₀)
    return (Math.log(100) / (z * w0)) * 1000 * (decay ? 1 : 1);
  }

  /* 手感参数：可被实验台的旋钮改写 */
  const springKnob = { stiffness: 420, damping: 24, seconds: 0.72, amp: 2.6 };

  function springBack(el, sx, sy) {
    if (reduce()) { el.style.transform = ''; return; }
    const { frames } = springFrames(springKnob);
    // 只放大"过冲段"（x>1）：起点必须等于按下的那一刻，否则会先往下掉一截
    const ease = (x) => (x <= 1 ? x : 1 + (x - 1) * springKnob.amp);
    el.animate(
      frames.map(({ offset, x }) => {
        const k = ease(x);
        return {
          offset,
          transform: `scale(${(sx + (1 - sx) * k).toFixed(4)}, ${(sy + (1 - sy) * k).toFixed(4)})`,
        };
      }),
      { duration: Math.round(springKnob.seconds * 1000), easing: 'linear' }
    );
    lastSpring = frames.reduce((m, f) => Math.max(m, f.x), 0);
    readout();
  }
  let lastSpring = 1;

  /* ---------- 2. ① 形变 + ② 回弹 ---------- */
  const PRESS_SEL = [
    '.rail__item', '.rail__toggle',
    '.top__tools .iconbtn', '.top__tools .avatar',
    '.seg__btn', '.lg-press',
  ].join(',');

  function bindPress() {
    $$(PRESS_SEL).forEach((el) => {
      if (el.dataset.lgPress === '1') return;
      el.dataset.lgPress = '1';
      el.classList.add('lg-press');

      const down = (e) => {
        if (e.pointerType === 'mouse' && e.button !== 0) return;
        el.classList.add('is-lg-press');
      };
      const up = () => {
        if (!el.classList.contains('is-lg-press')) return;
        // 读"此刻真实"的缩放：即使按压动画还没跑完，起跳点也不跳变
        const tr = getComputedStyle(el).transform;
        let sx = 1, sy = 1;
        if (tr && tr !== 'none') {
          try { const m = new DOMMatrixReadOnly(tr); sx = m.a || 1; sy = m.d || 1; } catch (_) { /* 老浏览器：用默认 */ }
        }
        el.classList.remove('is-lg-press');
        springBack(el, sx, sy);
      };

      el.addEventListener('pointerdown', down);
      el.addEventListener('pointerup', up);
      el.addEventListener('pointercancel', up);
      el.addEventListener('pointerleave', up);
      el.addEventListener('blur', up);
    });
  }

  /* ---------- 3. ④ 流光：指针 → 边缘环 + 内部高光 ---------- */
  let lit = null;
  let raf = 0;
  let pending = null;

  function applySpec() {
    raf = 0;
    const p = pending;
    if (!p) return;
    const el = p.t;
    if (lit && lit !== el) resetSpec(lit);
    if (!el) return;
    lit = el;
    const r = el.getBoundingClientRect();
    const x = clamp(p.x - r.left, 0, r.width);
    const y = clamp(p.y - r.top, 0, r.height);
    el.style.setProperty('--lfx-x', `${x.toFixed(1)}px`);
    el.style.setProperty('--lfx-y', `${y.toFixed(1)}px`);
    el.classList.add('is-lg-lit');
    readout();
  }
  function resetSpec(el) {
    el.style.removeProperty('--lfx-x');
    el.style.removeProperty('--lfx-y');
    el.classList.remove('is-lg-lit');
  }
  function bindSpec() {
    document.addEventListener('pointermove', (e) => {
      if (e.pointerType === 'touch') return;         // 手指盖住的地方没有"流光"
      // 默认不追：大面板上跟手会让光斑像手电筒扫过数据（你录屏里那团）。
      // 只有显式标了 data-lg-spec（实验台的 ④ 号卡）才追。
      const t = e.target instanceof Element ? e.target.closest('[data-lg-spec], .lg--live') : null;
      pending = { t, x: e.clientX, y: e.clientY };
      if (!raf) raf = requestAnimationFrame(applySpec);
    }, { passive: true });

    document.addEventListener('pointerleave', () => { if (lit) { resetSpec(lit); lit = null; } }, { passive: true });
    document.addEventListener('blur', () => { if (lit) { resetSpec(lit); lit = null; } });
  }

  /* ---------- 4. ③ 融合：两个形被焊住，滑走时先拉伸再断 ---------- */
  function gooLayer(host) {
    let layer = host.querySelector(':scope > .lg-goo');
    if (layer) return layer;
    layer = document.createElement('div');
    layer.className = 'lg-goo';
    layer.setAttribute('aria-hidden', 'true');
    layer.innerHTML = '<span class="lg-goo__drop"></span><span class="lg-goo__tail"></span>';
    host.insertBefore(layer, host.firstChild);
    return layer;
  }

  function rectIn(host, el) {
    const h = host.getBoundingClientRect();
    const r = el.getBoundingClientRect();
    return { x: r.left - h.left, y: r.top - h.top, w: r.width, h: r.height };
  }

  /** from→to 的一滴"水"：拉长、越过、收口；尾巴在原位缩没 */
  function playGoo(host, from, to) {
    if (reduce()) return;
    const layer = gooLayer(host);
    const [drop, tail] = layer.children;
    const midX = (from.x + to.x) / 2;
    const stretch = 1 + Math.min(0.6, Math.abs(to.x - from.x) / 420);
    const D = 300;

    for (const el of [drop, tail]) {
      el.getAnimations?.().forEach((a) => a.cancel());
    }
    layer.getAnimations?.().forEach((a) => a.cancel());

    drop.animate([
      { left: `${from.x}px`, width: `${from.w}px`, opacity: 1 },
      { left: `${midX}px`, width: `${from.w * stretch}px`, opacity: 1, offset: 0.46 },
      { left: `${to.x}px`, width: `${to.w}px`, opacity: 1 },
    ], { duration: D, easing: 'cubic-bezier(.32,.72,0,1)' });
    drop.animate([{ top: `${from.y}px`, height: `${from.h}px` }, { top: `${to.y}px`, height: `${to.h}px` }],
      { duration: D, easing: 'cubic-bezier(.32,.72,0,1)' });

    tail.animate([
      { left: `${from.x}px`, top: `${from.y}px`, width: `${from.w}px`, height: `${from.h}px`, opacity: 1 },
      { left: `${midX}px`, top: `${from.y}px`, width: `${from.w * 1.3}px`, height: `${from.h * 0.8}px`, opacity: 1, offset: 0.4 },
      { left: `${to.x}px`, top: `${to.y}px`, width: `${to.w * 0.4}px`, height: `${to.h * 0.6}px`, opacity: 0 },
    ], { duration: D, easing: 'cubic-bezier(.4,0,.2,1)' });

    // 峰值 = .rail 的 --lg-goo-o（10%）：和选中底色同深度，看着才是"底色在流动"
    const peak = (parseFloat(getComputedStyle(host).getPropertyValue('--lg-goo-o')) || 0.1) * 0.55;
    layer.animate([{ opacity: 0 }, { opacity: peak, offset: 0.10 }, { opacity: peak, offset: 0.58 }, { opacity: 0 }],
      { duration: D + 80, easing: 'linear' });
  }

  function bindNavGoo() {
    const rail = $('#rail');
    if (rail) {
      let prev = rail.querySelector('.rail__item.is-active');
      rail.addEventListener('click', (e) => {
        const item = e.target instanceof Element ? e.target.closest('.rail__item') : null;
        if (!item || item === prev) return;
        requestAnimationFrame(() => {
          const active = rail.querySelector('.rail__item.is-active') || item;
          if (prev) playGoo(rail, rectIn(rail, prev), rectIn(rail, active));
          prev = active;
        });
      });
    }

    const seg = $('#seg');
    if (seg) {
      let prev = seg.querySelector('.seg__btn.is-on') || seg.querySelector('.seg__btn');
      seg.addEventListener('click', (e) => {
        const btn = e.target instanceof Element ? e.target.closest('.seg__btn') : null;
        if (!btn || btn === prev) return;
        requestAnimationFrame(() => {
          if (prev) playGoo(seg, rectIn(seg, prev), rectIn(seg, btn));
          prev = btn;
        });
      });
    }
  }

  /* ---------- 4b. 实验台：一键重放"按下 → 松手"的整套手感 ---------- */
  function replaySpring(el) {
    if (reduce()) return;
    const press = el.animate(
      [{ transform: 'none' }, { transform: 'scale(1.06, .875)' }],
      { duration: 90, easing: 'cubic-bezier(.2,.7,.3,1)', fill: 'forwards' }
    );
    press.finished.then(() => { press.cancel(); springBack(el, 1.06, 0.875); }).catch(() => {});
  }
  function bindLabReplay() {
    const btn = document.getElementById('springBtn');
    if (!btn) return;
    btn.addEventListener('click', () => replaySpring(btn));
  }

  /* ---------- 5. 实验台：读数与旋钮 ---------- */
  function readout() {
    const sp = springFrames(springKnob);
    const over = Math.max(0, sp.overshoot * 100);
    const set = (id, text) => { const el = document.getElementById(id); if (el) el.textContent = text; };
    set('squashReadout', `按压 scale(1.05, .90) → 松手过冲 +${over.toFixed(1)}% · 阻尼 ζ ${sp.zeta.toFixed(2)}`);
    set('springReadout', `stiffness ${springKnob.stiffness} · damping ${springKnob.damping} · 过冲 +${over.toFixed(1)}% · 收住 ${Math.round(sp.settle)}ms`);
  }

  const KNOBS = [
    { id: 'kBlur', var: '--lg-blur', unit: 'px', min: 0, max: 40, step: 1, def: 20 },
    { id: 'kSat', var: '--lg-sat', unit: '', min: 1, max: 2.6, step: 0.05, def: 1.8 },
    { id: 'kSheen', var: '--lg-sheen', unit: '', min: 0, max: 0.8, step: 0.02, def: 0.42 },
    { id: 'kRim', var: '--lg-rim', unit: 'px', min: 0.4, max: 3, step: 0.1, def: 1.2 },
    { id: 'kTint', var: '--lg-tint', unit: '%', min: 0, max: 90, step: 2, def: 34 },
  ];

  function bindKnobs() {
    const root = document.documentElement;
    KNOBS.forEach((k) => {
      const input = document.getElementById(k.id);
      if (!input) return;
      const out = document.getElementById(`${k.id}Out`);
      const paint = () => {
        const v = Number(input.value);
        root.style.setProperty(k.var, `${v}${k.unit}`);
        if (out) out.textContent = `${v}${k.unit}`;
      };
      input.value = String(k.def);
      paint();
      input.addEventListener('input', paint);
    });

    const kRefr = document.getElementById('kRefr');
    if (kRefr) {
      const map = document.querySelector('#lg-refract feDisplacementMap');
      const out = document.getElementById('kRefrOut');
      const paint = () => {
        const v = Number(kRefr.value);
        map?.setAttribute('scale', String(v));
        if (out) out.textContent = `${v}`;
      };
      kRefr.value = '4';
      paint();
      kRefr.addEventListener('input', paint);
    }

    const kStiff = document.getElementById('kStiff');
    const kDamp = document.getElementById('kDamp');
    const paintSpring = () => {
      if (kStiff) springKnob.stiffness = Number(kStiff.value);
      if (kDamp) springKnob.damping = Number(kDamp.value);
      const a = document.getElementById('kStiffOut');
      const b = document.getElementById('kDampOut');
      if (a && kStiff) a.textContent = kStiff.value;
      if (b && kDamp) b.textContent = kDamp.value;
      // 时长跟着固有频率走：更硬的弹簧 = 更快收住
      springKnob.seconds = clamp(2.4 / Math.sqrt(springKnob.stiffness / 1), 0.34, 1.2);
      readout();
    };
    kStiff?.addEventListener('input', paintSpring);
    kDamp?.addEventListener('input', paintSpring);
    if (kStiff && kDamp) {
      kStiff.value = String(springKnob.stiffness);
      kDamp.value = String(springKnob.damping);
      paintSpring();
    }

    const kGap = document.getElementById('kGooGap');
    if (kGap) {
      const stage = $('.goo-stage');
      const out = document.getElementById('kGooGapOut');
      const paint = () => {
        const v = Number(kGap.value);
        stage?.style.setProperty('--goo-gap', `${v}px`);
        if (out) out.textContent = `${v}px`;
      };
      kGap.value = '24';
      paint();
      kGap.addEventListener('input', paint);
    }
  }

  /* 实验台 ④：角度读数 + 光点跟随 */
  function bindSpecStage() {
    const stage = $('.spec-stage');
    if (!stage) return;
    const dot = $('.spec-stage__dot', stage);
    const label = $('.spec-stage__readout', stage);
    stage.addEventListener('pointermove', (e) => {
      const r = stage.getBoundingClientRect();
      const cx = r.left + r.width / 2;
      const cy = r.top + r.height / 2;
      const dx = e.clientX - cx;
      const dy = e.clientY - cy;
      const deg = ((Math.atan2(dy, dx) * 180) / Math.PI + 360) % 360;
      const dist = Math.min(100, Math.round((Math.hypot(dx, dy) / Math.hypot(r.width / 2, r.height / 2)) * 100));
      if (label) label.textContent = `边缘高光角度 ${deg.toFixed(0)}° · 距中心 ${dist}%`;
      if (dot) dot.style.transform = `translate(${e.clientX - r.left}px, ${e.clientY - r.top}px)`;
    }, { passive: true });
  }


  /* ---------- 7. 全局上玻璃：三档 ----------
     用 JS 挂类而不是改一堆 HTML：面板里的表格行、菜单项、面板正文都是 JS 动态建的，
     统一在这里挂一遍，再用 MutationObserver 追新节点。 */
  const GLASS_SETS = [
    // A 档：大面板（完整五步材质，含边缘折射）
    { sel: '.drawer, .sheet, .dialog, .bulk', cls: ['lg', 'lg--thick', 'lg--refr'] },
    // A' 档：小浮层（菜单/下拉）—— 只做 1~4 步，不上折射。
    //     折射是"边缘 9px 位移映射"，套在 100px 宽的下拉上会把整块糊成噪点（已踩）
    { sel: '.menu__pop, .select__list', cls: ['lg', 'lg--thick'] },
    // B 档：小控件（自有材质，不动文字颜色）
    {
      // .seg__btn 故意不在列表里：分段器是"一条轨道 + 一块指示器"，标签再加磨砂就又挤又灰
      sel: '.btn:not(.btn--primary):not(.btn--danger), .iconbtn, .select__btn, .rowbtn, .chip, .avatar, .search, .card-item, .table thead th',
      cls: ['lg-frost'],
    },
    { sel: '.field input, .field textarea', cls: ['lg-frost'] },
    // C 档：彩色面（只加玻壳）
    { sel: '.btn--primary, .btn--danger, .badge, .snackbar', cls: ['lg-shell'] },
  ];


  function stripSmallRefraction(root = document) {
    root.querySelectorAll('.menu__pop.lg--refr, .select__list.lg--refr').forEach((el) => el.classList.remove('lg--refr'));
  }

  function applyGlass(root = document) {
    for (const { sel, cls } of GLASS_SETS) {
      root.querySelectorAll(sel).forEach((el) => {
        for (const k of cls) el.classList.add(k);
      });
    }
    stripSmallRefraction(root);
    // KPI 卡在"扁平行"里不加玻璃，避免卡中卡（R3/R20）
    root.querySelectorAll('.kpi').forEach((el) => {
      if (!el.closest('.kpis--flat')) el.classList.add('lg-frost');
      else el.classList.remove('lg-frost');
    });
  }

  function watchGlass() {
    let t = 0;
    const again = () => {
      clearTimeout(t);
      t = setTimeout(() => applyGlass(), 120);
    };
    new MutationObserver((records) => {
      const structural = records.some((r) => r.type === 'childList' && (r.addedNodes.length || r.removedNodes.length));
      if (structural) again();
    }).observe(document.body, { childList: true, subtree: true });
  }


  /* ---------- 6. 启动 ---------- */
  const BUILD = 'v1.7.5';

  function boot() {
    document.documentElement.dataset.build = BUILD;
    console.info('[demo] build', BUILD);
    ensureDefs();
    bindPress();
    bindSpec();
    bindNavGoo();
    bindLabReplay();
    bindKnobs();
    bindSpecStage();
    readout();
    applyGlass();
    watchGlass();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }

  window.LiquidGlass = { playGoo, springFrames, resetSpec };
})();
