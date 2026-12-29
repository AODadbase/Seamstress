// round9 PR-4：配乐屏「丝绸」外观的两样按外观分支的东西（LANDING-PLAN §1.3；样子全在 index.html 的 html[data-look="silk"] 规则里）：
//   1. 幕布：一张静态 SVG（舞台面 + 中心光晕 + 两侧细线弧形幕布 + 舞台下摆弧线），垫在 #stage 最底下，随舞台盒拉伸（preserveAspectRatio=none，
//      线条 non-scaling-stroke）；颜色全走 CSS（--stage-bg / --stage-glow / --stage-hi / --stage-hi-lo），SVG 属性里不写颜色。不动：没有任何动画。
//   2. 波形：STAGE.looks.silk.draw → MUSIC.stageDraw（画法 auto = ribbon 丝带；用户手动选过的四种照常）。
// 只在 <html data-look="silk"> 时挂上；换外观 / 换回经典时 STAGE.onLook 调 unmount 拿掉。
'use strict';
{
const W = window;
if (W.STAGE) {
  const NS = 'http://www.w3.org/2000/svg';
  // 视框 1440 × 612：舞台盒高对应 0–600（下摆最低点 = 舞台盒底边），多出的 12 给下摆下面那条淡线；两侧幕布右边那份是左边的镜像
  const SIDE = '<path class="sk-drape" d="M0 0H200C176 112 134 192 108 302C90 398 106 498 132 572H0Z"/>'
    + '<path class="sk-line sk-l1" d="M200 0C176 112 134 192 108 302C90 398 106 498 132 574"/>'
    + '<path class="sk-line sk-l2" d="M132 0C114 112 80 200 64 302C54 398 68 498 88 574"/>'
    + '<path class="sk-line sk-l3" d="M70 0C58 112 36 204 28 302C23 398 32 498 44 574"/>';
  const FACE = 'M0 0H1440V564C1100 582 900 600 720 600S340 582 0 564Z';
  const SVG = `<defs><radialGradient id="sk-glow" cx="720" cy="290" r="640" gradientUnits="userSpaceOnUse">`
    + `<stop class="sk-sg" offset="0" stop-opacity=".9"/><stop class="sk-sg" offset=".6" stop-opacity=".35"/><stop class="sk-sg" offset="1" stop-opacity="0"/></radialGradient>`
    + `<linearGradient id="sk-drape" x1="0" y1="0" x2="1" y2="0"><stop class="sk-sd" offset="0" stop-opacity=".34"/><stop class="sk-sd" offset="1" stop-opacity="0"/></linearGradient></defs>`
    + `<path class="sk-face" d="${FACE}"/><path class="sk-face-glow" d="${FACE}" fill="url(#sk-glow)"/>`
    + `<g>${SIDE}</g><g transform="translate(1440 0) scale(-1 1)">${SIDE}</g>`
    + '<path class="sk-line sk-lip2" d="M0 571C340 589 540 607 720 607S1100 589 1440 571"/>'
    + '<path class="sk-line sk-lip" d="M0 564C340 582 540 600 720 600S1100 582 1440 564"/>';
  const mount = el => {
    if (!el || el.st.querySelector(':scope > .sk-cur')) return;
    const s = document.createElementNS(NS, 'svg');
    s.setAttribute('class', 'sk-cur'); s.setAttribute('viewBox', '0 0 1440 612'); s.setAttribute('preserveAspectRatio', 'none');
    s.setAttribute('aria-hidden', 'true'); s.setAttribute('focusable', 'false');
    s.innerHTML = SVG;
    for (const p of s.querySelectorAll('.sk-line')) p.setAttribute('vector-effect', 'non-scaling-stroke');
    el.st.prepend(s);
    // 丝带已播放的那一层：叠在 #st-cv 上，stage.js 写播放头的同一处按同一个 px 裁切（填充永远停在播放头上，PR 171 评审 bug 1）
    if (!el.cvp) { const c = document.createElement('canvas'); c.className = 'st-cv st-cvp'; c.setAttribute('aria-hidden', 'true'); el.cv.after(c); el.cvp = c; }
  };
  const unmount = el => {
    const s = el && el.st.querySelector(':scope > .sk-cur'); if (s) s.remove();
    if (el && el.cvp) { el.cvp.remove(); el.cvp = null; }
  };
  STAGE.looks.silk = {mount, unmount, draw: (d, o) => (W.MUSIC && MUSIC.stageDraw ? MUSIC.stageDraw(d, Object.assign(o, {cvp: STAGE._ST.el && STAGE._ST.el.cvp})) : false)};
  if (STAGE.on() && LOOK.cur() === 'silk') { mount(STAGE._ST.el); STAGE.commit(); }   // stage.js 已经按首帧的 data-look 建好骨架：补上幕布
}
}
