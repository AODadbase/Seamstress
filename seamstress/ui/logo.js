// logo N 的唯一入口（配乐屏两款外观 PR-1）：顶栏（index.html）从这里取。赛后小窗头条不放 logo（PR 159 并排盲比第二轮：0.9x 下认不出）。
// 取回来内联成 <svg> 放进 [data-logo-n] 格子里：<img> 里的 SVG 读不到页面的 CSS，墨白换不了色（PM 12-28：墨白里不许有蓝）。
// 主题换色走 CSS 规则（.lgn-svg .lf / .lk / .lb …，见 index.html 的样式），不在 SVG 的表现属性里写 var()（Safari 16.4 不认）。
//
// 许可（PM 12-28）：logo N 只在应用内用（顶栏），不做应用图标、安装包图标、README 头图、机器人头像、网站 logo
// （tests/test_logo_n_scope.py 守着）。Riot 粉丝作品许可被撤销时只改这一行，换回 r3.3 原创后备（和 shears.js 的 NAV_SHEARS 同一做法）：
//   const LOGO_N = 'assets/logo-n-r33.svg';
{
const LOGO_N = 'assets/logo-n.svg';

// LOGO_N：Promise<{src, ver}>；素材读不到时 reject（格子留空、尺寸不变，排版照常，只是没有剪刀）
window.LOGO_N = fetch(LOGO_N).then(r => r.ok ? r.text() : Promise.reject(r.status)).then(txt => {
  const root = new DOMParser().parseFromString(txt, 'image/svg+xml').documentElement;
  if (root.nodeName !== 'svg') return Promise.reject('logo N: not an svg');
  for (const slot of document.querySelectorAll('[data-logo-n]')) {
    const svg = document.importNode(root, true);
    svg.removeAttribute('width'); svg.removeAttribute('height');
    svg.setAttribute('class', 'lgn-svg');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('focusable', 'false');
    slot.replaceChildren(svg);
    slot.dataset.src = LOGO_N;
  }
  return {src: LOGO_N, ver: root.dataset.ver};
});
window.LOGO_N.catch(() => {});
}
