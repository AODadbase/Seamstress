// 名人堂：换称号的过场（R-004 P1，PLAN §4.2 / §4.6 / §4.7 / §4.9）。fame.js 的 equip() 只调这里，自己不写动画。
// 一个称号位同时只有一个 job。新的切换、任意 pointerdown / 非修饰键 / Esc / 切层 / 切屏 → 旧 job 直接跳到终态（finish()，不淡、不倒放）。
// 黑铁"穿上"（--d-eq-put 200ms）：
//   0   按钮 scale(1 → .97 → 1)（--d-fast）；旧缎带 + 旧信息条 opacity → 0、translateY(0 → -3px)（--d-fold）
//   40  新缎带 clip-path inset(0 100% 0 0) → inset(0) + translateY(3px → 0)（--d-eq-put − --stagger，--ease-sew，从左"缝上"）
//   80  新信息条 opacity + translateY(4px → 0)（--d-fold）
//   200 静止
// 卸下 = 旧缎带淡出（--d-fold），槽直接是粉笔空位。lite = 只 opacity、每段 ≤ --d-lite；off = 瞬时终态 + aria-live 播报。
// P1 所有档位都走黑铁；钻石（P2）/ 铂金（P3）以后在 TIERS 里挂各自的段落。连点（距上一次开始 < --d-eq-burst）一律只走黑铁。
// 只动 transform / opacity / clip-path；时长 MO.D、缓动 MO.EC；收尾走 MO.wait（共享时钟，测试可冻结推进）。
'use strict';
{
const W = window;
const lvl = () => (W.MO && MO.level ? MO.level() : 'off');
const D = () => MO.D, EC = () => MO.EC;
const S = {job: null, last: -1e9, live: null, seq: 0};

// 旧内容的快照：克隆进 host（称号位所在的层），绝对定位压在原位上，新内容在它下面渲染。
function ghostOf(parts, host) {
  const hr = host.getBoundingClientRect(), out = [];
  for (const el of parts) {
    if (!el || !el.isConnected) continue;
    const r = el.getBoundingClientRect(); if (!r.width || !r.height) continue;
    const g = el.cloneNode(true);
    g.removeAttribute('id'); g.querySelectorAll('[id]').forEach(x => x.removeAttribute('id'));
    g.setAttribute('aria-hidden', 'true'); g.inert = true; g.classList.add('eq-ghost');
    g.style.cssText = `position:absolute;left:${r.left - hr.left + host.scrollLeft}px;top:${r.top - hr.top + host.scrollTop}px;width:${r.width}px;height:${r.height}px;margin:0;pointer-events:none;z-index:3`;
    host.append(g); out.push(g);
  }
  return out;
}
function say(text) {
  if (!S.live) { S.live = document.createElement('div'); S.live.className = 'sr-only eq-live'; S.live.setAttribute('aria-live', 'polite'); document.body.append(S.live); }
  S.live.textContent = ''; S.live.textContent = text;
}
// 跳到终态：所有动画 finish()，快照拿掉。可以重复调用。
function finish() {
  const j = S.job; if (!j) return false;
  S.job = null;
  for (const a of j.anims) { try { a.finish(); } catch (e) { /* 已经被取消 */ } }
  for (const a of j.anims) { try { a.cancel(); } catch (e) { /* — */ } }
  j.ghosts.forEach(g => g.remove());
  j.done();
  return true;
}
// 入口。o = {host, old: [旧缎带, 旧信息条…], render() → {ribbon, info: [..], btn}, kind: 'put' | 'off', say}
// render() 同步渲染新内容并返回新称号位里的元素；返回 job 的完成 Promise（跳终态也会兑现）。
function play(o) {
  finish();
  const lv = document.hidden ? 'off' : lvl(), d = D(), ec = EC();
  const now = MO.now ? MO.now() : performance.now();
  const burst = now - S.last < (d.eqBurst || 1200);
  S.last = now;
  const ghosts = lv === 'off' ? [] : ghostOf(o.old || [], o.host);
  const nu = o.render() || {};
  if (o.say) say(o.say);
  let done; const p = new Promise(r => { done = r; });
  const job = S.job = {anims: [], ghosts, done, kind: o.kind, burst, id: ++S.seq, lv};
  if (lv === 'off') { S.job = null; done(); return p; }
  const A = (el, kf, opt) => { if (!el || !el.isConnected) return; job.anims.push(el.animate(kf, Object.assign({fill: 'backwards'}, opt))); };
  const put = d.eqPut || 200, fold = d.fold, st = d.stagger != null ? d.stagger : 40;
  let total;
  if (lv === 'lite') {
    const dl = Math.min(d.lite, fold);
    ghosts.forEach(g => A(g, [{opacity: 1}, {opacity: 0}], {duration: dl, easing: 'linear', fill: 'forwards'}));
    if (o.kind !== 'off') [nu.ribbon, ...(nu.info || [])].forEach(e => A(e, [{opacity: 0}, {opacity: 1}], {duration: dl, easing: 'linear'}));
    total = dl;
  } else {
    if (nu.btn) A(nu.btn, [{transform: 'scale(1)'}, {transform: 'scale(.97)', offset: .4}, {transform: 'scale(1)'}], {duration: d.fast, easing: ec.out, fill: 'none'});
    // 旧内容线性退（--d-fold）：和 40ms 起缝的新缎带交叉，不出现空档，也不把新缎带盖住
    ghosts.forEach(g => A(g, [{opacity: 1, transform: 'translateY(0)'}, {opacity: 0, transform: 'translateY(-3px)'}], {duration: fold, easing: 'linear', fill: 'forwards'}));
    if (o.kind === 'off') {
      // 卸下：旧缎带淡出的后半段，粉笔空位淡入（两者不叠在一起读）
      [nu.ribbon, ...(nu.info || [])].forEach(e => A(e, [{opacity: 0}, {opacity: 1}], {duration: fold / 2, delay: fold / 2, easing: ec.out}));
      total = fold;
    } else {
      A(nu.ribbon, [{clipPath: 'inset(0 100% 0 0)', transform: 'translateY(3px)'}, {clipPath: 'inset(0 0% 0 0)', transform: 'translateY(0)'}],
        {duration: put - st, delay: st, easing: ec.sew || ec.out});
      (nu.info || []).forEach(e => A(e, [{opacity: 0, transform: 'translateY(4px)'}, {opacity: 1, transform: 'translateY(0)'}], {duration: fold, delay: 2 * st, easing: ec.out}));
      total = put;
    }
  }
  job.total = total;
  MO.wait(total).then(() => { if (S.job === job) finish(); });
  return p;
}
// 打断：任意按下 / 非修饰键 / 切屏 → 当前 job 跳终态（按下的那个控件照常收到点击）
const MOD = new Set(['Shift', 'Control', 'Alt', 'Meta', 'CapsLock']);
document.addEventListener('pointerdown', () => { if (S.job) finish(); }, true);
document.addEventListener('keydown', e => { if (S.job && !MOD.has(e.key)) finish(); }, true);
document.addEventListener('visibilitychange', () => { if (document.hidden) finish(); });

W.EQUIP = {play, finish, busy: () => !!S.job, _S: S};
}
