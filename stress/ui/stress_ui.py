#!/usr/bin/env python3
"""Seamstress 2.4.0 发版前压力测试 · 小窗与界面层（押注小窗 bets_mini.html / 战报小窗 overlay.html）。

一条命令：
    python stress/ui/stress_ui.py                       # 默认：两个小窗 × 960x680 / 1440x900，每组 2000 步，种子 20261221
    python stress/ui/stress_ui.py --steps 300 --ui-dir /tmp/xxx/ui   # 变异检查：指向一份改坏的 ui 拷贝

不改产品代码、不写 tests/。页面用 tests/ui/mini_env.py 同样的方式起：进程内静态服务器（ui 目录 + /ui-tokens.css 走 app.ui_tokens_css()），
/api/** 用 page.route 假后端（这里是有状态的：下注 / 撤回 / 借币 / 结算 / 锁盘 / 作废 / 倒计时），miniPush / miniClose / ovClose 照后端的调法。
每步后检查不变量；失败截图到 --out，并对每类失败做 ddmin 缩减出最短复现动作序列（重放到新页面）。
"""
from __future__ import annotations

import argparse
import copy
import functools
import http.server
import json
import os
import random
import re
import sys
import threading
import time
import traceback

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests", "ui"))
import mini_env  # noqa: E402  （只读复用：CHROME 路径 / launch(pw) 写法）
import overlay_env  # noqa: E402  （只读复用：真出的战报图）
from playwright.sync_api import sync_playwright  # noqa: E402

LANGS = ("zh", "en", "es", "ja", "ko")
THEMES = ("ink", "blue-white", "")
MOTIONS = ("full", "lite", "off")
NATIVE = {"bets": (304, 368), "overlay": (436, 308)}
RES_DEFAULT = ("960x680", "1440x900")
LONG_NAMES = ["Ｗｗｗｗｗｗｗｗｗｗｗｗｗｗｗｗ", "加里奥加里奥加里奥加里奥加里奥加里奥", "MMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMM",
              "😀😀😀😀😀😀😀😀😀😀", "ﷺﷺﷺﷺﷺﷺﷺﷺ", "WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW", "Sona", "金克丝"]
ERR_CODES = ("max_stake", "closed", "insufficient", "loan_limit", "locked", "offline", "bad_amount", "in_debt", "pending", "zz_unknown")
REASONS = ("disabled", "mode", "no_relay", "not_party", "offline", "old_relay", "phase", "solo")

# ---------------------------------------------------------------- 页面注入：定时器计数 + 未捕获错误
INIT_JS = r"""(() => {
  if (window.__stress) return;
  const W = window, o = {st: W.setTimeout, ct: W.clearTimeout, si: W.setInterval, ci: W.clearInterval, raf: W.requestAnimationFrame, caf: W.cancelAnimationFrame};
  const T = new Map(), I = new Map(), R = new Map(); let rafLast = -1e9, nRaf = 0;
  const stk = () => (new Error().stack || '').split('\n').slice(2, 4).map(s => s.trim()).join(' <- ');
  W.setTimeout = function (fn, d, ...a) { let id; id = o.st.call(W, function () { T.delete(id); if (typeof fn === 'function') return fn.apply(this, a); }, d);
    T.set(id, {d: +d || 0, at: performance.now(), s: stk()}); return id; };
  W.clearTimeout = id => { T.delete(id); I.delete(id); o.ct.call(W, id); };
  W.setInterval = function (fn, d, ...a) { const id = o.si.call(W, fn, d, ...a); I.set(id, {d: +d || 0, s: stk()}); return id; };
  W.clearInterval = id => { I.delete(id); T.delete(id); o.ci.call(W, id); };
  W.requestAnimationFrame = fn => { let id; id = o.raf.call(W, ts => { R.delete(id); fn(ts); }); R.set(id, {s: stk()}); rafLast = performance.now(); nRaf++; return id; };
  W.cancelAnimationFrame = id => { R.delete(id); o.caf.call(W, id); };
  W.__errs = [];
  W.addEventListener('error', e => W.__errs.push('error: ' + (e.message || e)));
  W.addEventListener('unhandledrejection', e => W.__errs.push('unhandledrejection: ' + (e.reason && (e.reason.stack || e.reason.message) || e.reason)));
  W.__stress = {o, timers: () => {
    const now = performance.now();
    return {timeouts: [...T.values()].map(x => ({d: x.d, due: Math.round(x.at + x.d - now), s: x.s})), intervals: [...I.values()],
            rafs: [...R.values()].map(x => x.s), rafAgo: Math.round(now - rafLast), nRaf,
            anims: document.getAnimations().filter(a => a.playState === 'running').map(a => (a.effect && a.effect.target && (a.effect.target.id || a.effect.target.className && String(a.effect.target.className.baseVal ?? a.effect.target.className))) + ':' + (a.effect && a.effect.getTiming().iterations))};
  }};
})();"""

# 公共：可见判断、焦点描述、重叠
COMMON_JS = r"""
const vis = e => { if (!e || !e.isConnected || !e.getClientRects().length) return false;
  for (let x = e; x && x.nodeType === 1; x = x.parentElement) { const cs = getComputedStyle(x);
    if (cs.display === 'none' || parseFloat(cs.opacity) < 0.02) return false; }
  return getComputedStyle(e).visibility !== 'hidden'; };
const desc = e => !e ? 'null' : e === document.body ? 'body' : (e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (typeof e.className === 'string' && e.className ? '.' + e.className.trim().replace(/\s+/g, '.') : '')
  + (e.dataset && e.dataset.k && e.dataset.k.length < 24 && !e.classList.contains('ft') ? '[k=' + e.dataset.k + ']' : '') + (e.dataset && e.dataset.i ? '[i=' + e.dataset.i + ']' : '') + (e.closest && e.closest('[data-id]') ? '@' + e.closest('[data-id]').dataset.id : ''));
const shown = e => !!e && e.isConnected && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
const tabbables = () => [...document.querySelectorAll('button, a[href], input, select, textarea, [tabindex]')]
  .filter(e => !e.disabled && e.tabIndex >= 0 && !e.closest('[inert]') && shown(e));
const focusInfo = () => { const a = document.activeElement, tb = tabbables(), i = tb.indexOf(a);
  const bad = a && a !== document.body && (!shown(a) || a.disabled || !!a.closest('[inert]'));
  return {act: desc(a), body: !a || a === document.body, nTab: tb.length, isLast: i >= 0 && i === tb.length - 1, isFirst: i === 0,
          stranded: bad ? (a.disabled ? 'disabled' : a.closest('[inert]') ? 'inert' : 'invisible') : ''}; };
const R = e => e.getBoundingClientRect();
const ov = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 0.5 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 0.5;
const pairs = (els, tag, out) => { const v = els.filter(vis); for (let i = 0; i < v.length; i++) for (let j = i + 1; j < v.length; j++)
  if (ov(R(v[i]), R(v[j]))) out.push(`overlap:${tag}:${desc(v[i])}~${desc(v[j])}`); };
const running = skip => document.getAnimations().filter(a => a.playState === 'running' && !skip(a)).length;
const negText = root => { const out = []; const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n; (n = w.nextNode());) { const p = n.parentElement; if (!p || !vis(p) || p.closest('.sr,#live')) continue;
    if (/(^|[^\w\u2212])-\s?\d/.test(n.textContent) || /[\u2212+]\s?-\d/.test(n.textContent) || /NaN|Infinity|undefined/.test(n.textContent)) out.push('negtext:' + desc(p) + ':' + n.textContent.slice(0, 40)); }
  return out; };
"""

BETS_CHECK = "(opts) => {" + COMMON_JS + r"""
  const out = [], sub = [], card = document.getElementById('mini');
  const st = window.__mini && window.__mini.state();
  const res = {focus: focusInfo(), errs: window.__errs.splice(0), out, sub, neg: [], stable: false, closed: !!(st && st.closing) || card.style.opacity === '0'};
  res.stable = running(a => a.effect && a.effect.target && a.effect.target.classList && a.effect.target.classList.contains('ln')) === 0;
  // 倒计时（撤回线）：scaleX 必须在 [0,1]；文字里不出现负数 / NaN
  for (const ln of card.querySelectorAll('.c.on .ln')) { const m = getComputedStyle(ln).transform;
    if (m && m !== 'none') { const a = parseFloat(m.slice(7)); if (!(a >= -0.001 && a <= 1.001)) res.neg.push('undo-line scaleX=' + a); } }
  res.neg.push(...negText(card));
  if (!(opts.layout && res.stable) || res.closed || !vis(card)) { res.checked = false; return res; }
  res.checked = true;
  const C = R(card), small = innerWidth < 304 || innerHeight < 368;
  const push = s => (small ? sub : out).push(s);
  if (C.right > innerWidth + .5 || C.bottom > innerHeight + .5) sub.push('card-clipped-by-viewport');
  if (document.documentElement.scrollWidth > innerWidth || document.documentElement.scrollHeight > innerHeight) push('page-scroll');
  for (const e of card.querySelectorAll('*')) {
    if (e.closest('.sr') || e.closest('svg') || !vis(e)) continue;
    const hasText = [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (!hasText) continue;
    const cs = getComputedStyle(e), r = R(e);
    if (r.right > C.right - .5 || r.left < C.left - .01) push('out-of-card:' + desc(e) + ':' + e.textContent.slice(0, 30));
    if ((cs.overflow === 'hidden' || cs.textOverflow === 'ellipsis' || cs.overflowX === 'hidden') && e.scrollWidth > e.clientWidth + 1)
      push('cut:' + desc(e) + ':' + e.textContent.slice(0, 30) + ` (${e.scrollWidth}>${e.clientWidth})`);
    if (e.scrollHeight > e.clientHeight + 1 && cs.overflowY !== 'visible' && cs.display !== 'inline') push('vcut:' + desc(e) + ':' + e.textContent.slice(0, 30));
    const box = e.closest('.m, .hd, .ft');
    if (box && !e.closest('.ft')) { const b = R(box); if (r.bottom > b.bottom + .5) push('below:' + desc(e) + ':' + e.textContent.slice(0, 30)); }
  }
  // 父容器截断：每个可见的叶子盒子要在自己的 .m / .hd / .ft 里
  const q = s => [...card.querySelectorAll(s)];
  pairs([card.querySelector('.mk'), card.querySelector('.ttl'), card.querySelector('.ph'), card.querySelector('.bal'), card.querySelector('.x')], 'head', out);
  pairs([card.querySelector('.hd'), ...q('.m'), card.querySelector('.ft')], 'rows', out);
  for (const m of q('.m')) {
    pairs([...m.querySelectorAll('.r1>.nm,.r1>.nt,.r1>.pool,.r1>.cm')], 'r1@' + m.dataset.id, out);
    pairs([...m.querySelectorAll('.c')], 'chips@' + m.dataset.id, out);
    pairs([...m.querySelectorAll('.qb .btn')], 'borrow-btns@' + m.dataset.id, out);
    pairs([m.querySelector('.r1'), m.querySelector('.st'), m.querySelector('.chips'), m.querySelector('.bq')], 'stack@' + m.dataset.id, out);
    const mb = R(m);
    for (const k of m.querySelectorAll('.r1,.st,.chips,.bq,.btn,.c')) if (vis(k)) { const r = R(k);
      if (r.bottom > mb.bottom + .5 || r.right > mb.right + .5 || r.left < mb.left - .5) out.push('clipped-by-parent:' + desc(k) + '@' + m.dataset.id); }
  }
  pairs([...card.querySelectorAll('.ft>.avs,.ft>.ftx,.ft>.lk')], 'foot', out);
  return res;
}"""

OV_CHECK = "(opts) => {" + COMMON_JS + r"""
  const out = [], sub = [], card = document.getElementById('card');
  const res = {focus: focusInfo(), errs: window.__errs.splice(0), out, sub, neg: [], stable: false, ready: !!(window.__ov && window.__ov.ready())};
  res.closed = !!window.__stress && window.__stress.timers().intervals.length === 0 && res.ready;
  res.stable = running(a => a.effect && a.effect.target && a.effect.target.id === 'spool') === 0;
  // 倒计时：秒数文字不为负、不是 NaN；线在 [−100%, 0]
  const secs = document.getElementById('secs').textContent;
  if (/-\s?\d|\u2212\s?\d|NaN|Infinity|undefined/.test(secs)) res.neg.push('secs-text:' + secs);
  const sp = document.getElementById('spool'), m = getComputedStyle(sp).transform;
  if (m && m !== 'none') { const tx = parseFloat(m.split(',')[4]), w = sp.getBoundingClientRect().width || 1;
    if (!(tx <= 1 && tx >= -w - 1)) res.neg.push(`spool translateX=${tx} width=${w}`); }
  res.neg.push(...negText(document.querySelector('.hd')));
  if (!(opts.layout && res.stable) || !res.ready || res.closed || !vis(card)) { res.checked = false; return res; }
  res.checked = true;
  const C = R(card), small = innerWidth < 436 || innerHeight < 308;
  const push = s => (small ? sub : out).push(s);
  const hd = document.querySelector('.hd');
  pairs(['res', 'meta', 'tabs', 'left', 'x'].map(i => document.getElementById(i)).filter(e => !e.hidden), 'head', out.length >= 0 && small ? sub : out);
  pairs([...document.querySelectorAll('#tabs .tab')], 'tabs', small ? sub : out);
  for (const el of hd.querySelectorAll('*')) {
    if (el.closest('.meta') || el.closest('svg') || !el.textContent.trim() || !vis(el)) continue;
    const cs = getComputedStyle(el);
    if (el.scrollWidth > el.clientWidth + 1 && (cs.textOverflow === 'ellipsis' || cs.overflow === 'hidden')) push('cut:' + desc(el) + ':' + el.textContent.slice(0, 30));
  }
  if (hd.scrollWidth > hd.clientWidth + 1) push(`head-overflow ${hd.scrollWidth}>${hd.clientWidth}`);
  for (const id of ['x', 'left', 'tabs', 'res']) { const e = document.getElementById(id); if (!e.hidden && vis(e)) { const r = R(e);
    if (r.right > C.right + .5 || r.left < C.left - .5) push('out-of-card:' + id); } }
  const M = document.getElementById('meta'), mr = R(M).right;
  for (const g of M.querySelectorAll('.seg')) if (getComputedStyle(g).display !== 'none' && (g.scrollWidth > g.clientWidth + 1 || R(g).right > mr + 0.01))
    push('meta-seg-cut:p' + g.dataset.p + ':' + g.textContent.slice(0, 30));
  const kda = [...M.querySelectorAll('.seg')].find(g => g.dataset.p === '0');
  if (kda && getComputedStyle(kda).display === 'none') push('kda-hidden');
  for (const f of document.querySelectorAll('.fig')) if (vis(f)) { const r = R(f);
    if (r.right > C.right + .5 || r.bottom > C.bottom + .5) push('fig-out-of-card'); }
  if (C.right > innerWidth + .5 || C.bottom > innerHeight + .5) sub.push('card-clipped-by-viewport');
  return res;
}"""

RECT_JS = r"""([sel, i]) => { const els = [...document.querySelectorAll(sel)]; const e = els[i % Math.max(1, els.length)];
  if (!e || !e.getClientRects().length) return null; const r = e.getBoundingClientRect();
  if (r.width < 1 || r.height < 1 || getComputedStyle(e).visibility === 'hidden') return null;
  const x = r.left + r.width / 2, y = r.top + r.height / 2;
  if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) return null;   // 点不到（视口比小窗还小时）：跳过，不算点了
  return {x: r.left + r.width / 2, y: r.top + r.height / 2, en: e.matches('button:not(:disabled)')}; }"""


# ---------------------------------------------------------------- 静态服务器（ui 目录可换：变异检查指向 /tmp 拷贝）
class _H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.split("?")[0] == "/ui-tokens.css":
            from seamstress.app import ui_tokens_css
            b = ui_tokens_css().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/css; charset=utf-8")
            self.end_headers()
            self.wfile.write(b)
            return
        return super().do_GET()


def serve(ui_dir):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_H, directory=ui_dir))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


# ---------------------------------------------------------------- 押注小窗：有状态假后端
def bets_base(lang, theme, motion):
    v = mini_env.base(lang, theme, motion)
    v["avail"] = v["balance"]
    return v


class BetsBackend:
    def __init__(self, v):
        self.v = v
        self.fail = None          # 下一次 stage / borrow 的错误码（动作里带着，重放一致）
        self.close_req = False
        self.pid = 100
        self.calls = []

    def _avail(self):
        self.v["avail"] = self.v["balance"] - sum((m["pending"] or {}).get("add", 0) for m in self.v["markets"])

    def handle(self, name, a):
        v, m = self.v, None
        if "market" in a:
            m = next((x for x in v["markets"] if x["id"] == a["market"]), None)
        if name == "bets_mini_state":
            return v
        if name == "bets_mini_stage":
            if self.fail:
                f, self.fail = self.fail, None
                return {"__error": f, "extra": {"need": 20, "loan_room": v.get("loan_room", 0)}}
            if m is None or not v["can_bet"]:
                return {"__error": "closed"}
            if m["pending"]:
                return {"__error": "pending"}
            add = int(a.get("add", 0))
            if add > v.get("avail", v["balance"]) and v.get("loan_confirm"):
                return {"borrow": {"market": m["id"], "add": add, "need": add - max(0, v.get("avail", 0)), "room": v.get("loan_room", 0),
                                   "err": "", "win": 40 if m["pool"] else 0, "fee": 2}, "view": v}
            self.pid += 1
            m["pending"] = {"add": add, "id": self.pid, "borrow": False}
            v["left"][m["id"]] = v["undo_ms"]
            self._avail()
            return {"view": v}
        if name == "bets_mini_undo":
            if m is not None:
                m["pending"] = None
                v["left"].pop(m["id"], None)
            self._avail()
            return {"undone": True, "view": v}
        if name == "bets_mini_borrow":
            if self.fail:
                f, self.fail = self.fail, None
                return {"__error": f, "extra": {"loan_room": 0}}
            if m is not None and v["can_bet"] and not m["pending"]:
                self.pid += 1
                m["pending"] = {"add": int(a.get("add", 0)), "id": self.pid, "borrow": True}
                v["left"][m["id"]] = v["undo_ms"]
            self._avail()
            return {"view": v}
        if name == "bet_preview":
            add = int(a.get("add", 0))
            return {"win_if_right": (add * 7) % 90, "fee_if_right": add // 25, "borrow": 0, "loan_room": v.get("loan_room", 0)}
        if name == "bets_mini_close":
            self.close_req = True
            return True
        if name == "bets_mini_full":
            return True
        return None


def bets_push_kinds():
    return ["settle", "left0", "leftneg", "bal0", "balbig", "lock", "lockflag", "unlock", "offline", "reason", "voidphase", "leaving", "preview",
            "err", "names", "lang", "theme", "motion", "pool", "loanflip", "newround", "oc_lost_nocl", "oc_balhuge", "oc_team"]


def bets_mutate(v, kind, rng):
    """返回新的后端状态（deepcopy）。oc_ 开头 = 超出后端契约的推送（后端 view() 不会这样发）。"""
    v = copy.deepcopy(v)
    ms = v["markets"]
    if kind == "settle":
        for m in ms:
            if m["pending"]:
                m["mine"] += m["pending"]["add"]; m["pool"] += m["pending"]["add"]; m["k"] += 1
                v["balance"] = max(0, v["balance"] - m["pending"]["add"]); m["win"] = rng.choice([0, 7, 57, 1234])
                m["pending"] = None
        v["left"] = {}
    elif kind == "left0":
        v["left"] = {m["id"]: 0 for m in ms if m["pending"]} or {"dmg": 0}
    elif kind == "leftneg":                      # 负数时间戳（后端 view() 里 max(0, …) 夹过；这里当后端时钟回拨 / 异常）
        v["left"] = {m["id"]: rng.choice([-1, -500, -86400000]) for m in ms if m["pending"]} or {"dmg": -1500}
    elif kind == "bal0":
        v["balance"] = 0
    elif kind == "balbig":
        v["balance"] = rng.choice([9_999_999, 123_456_789, 1_000_000])
    elif kind == "lock":
        v.update(phase="game", locked=True, can_bet=False, state="locked")
        for m in ms:
            m["pending"] = None
        v["left"] = {}
    elif kind == "lockflag":
        v.update(phase="cs", locked=True, state="locked", can_bet=False)
    elif kind in ("unlock", "newround"):
        v.update(phase="cs", locked=False, state="open", can_bet=True, reason="", void=None, lost=[])
        if kind == "newround":
            for m in ms:
                m.update(pool=0, k=0, mine=0, win=0, pending=None, err=None)
            v["left"] = {}
    elif kind == "offline":
        v.update(phase="offline", state="closed", reason="offline", can_bet=False)
    elif kind == "reason":
        v.update(phase="cs", state="closed", reason=rng.choice(REASONS), can_bet=False)
    elif kind == "voidphase":
        v.update(phase="void", state="cancelled", can_bet=False, void={"dmg": rng.choice([50, 300, 99999])})
    elif kind == "leaving":
        v.update(phase="leaving", can_bet=False)
    elif kind == "preview":
        v.update(phase="preview", can_bet=False)
    elif kind == "err":
        m = rng.choice(ms)
        m["err"] = None if m["err"] else {"code": rng.choice(ERR_CODES), "extra": {"need": 20, "loan_room": 180}}
    elif kind == "names":                        # 队友 ≤ 4（五人组排）；已押人数 ≤ 队友数
        n = rng.choice([1, 2, 3, 4])
        v["team"] = [{"name": rng.choice(LONG_NAMES), "in": rng.random() < .6} for _ in range(n)]
        v["staked"] = rng.randint(0, n)
    elif kind == "oc_team":                      # 契约外：5 个队友 / 已押 99 人
        v["team"] = [{"name": rng.choice(LONG_NAMES), "in": True} for _ in range(5)]
        v["staked"] = rng.choice([5, 99])
    elif kind == "lang":
        v["lang"] = rng.choice(LANGS)
    elif kind == "theme":
        v["theme"] = rng.choice(THEMES)
    elif kind == "motion":
        v["motion"] = rng.choice(MOTIONS)
    elif kind == "pool":
        m = rng.choice(ms)
        m.update(pool=rng.choice([0, 9_999, 999_999]), k=rng.choice([0, 1, 4, 5]))
    elif kind == "loanflip":
        v["loan_confirm"] = not v.get("loan_confirm")
        v["loan_room"] = rng.choice([0, 180, 999_999])
    elif kind == "oc_lost_nocl":                 # 契约外：锁盘阶段带 lost 但没 closing
        v.update(phase="game", can_bet=False, lost=[{"market": "dmg", "add": 50}])
    v["avail"] = v["balance"] - sum((m["pending"] or {}).get("add", 0) for m in ms)
    return v


# ---------------------------------------------------------------- 战报小窗：假后端（倒计时按真时间走，悬停停表；可推负数 / 0）
class OvBackend:
    def __init__(self, cfg):
        self.calls = []
        self.gen = 1
        self.set(cfg)

    def set(self, cfg):
        self.cfg = dict(cfg)
        self.full = overlay_env.state(cfg["lang"], cfg["theme"], cfg["dims"], cfg["motion"], left=cfg["left"], total=cfg["total"],
                                      keys=tuple(cfg["keys"]), empty=cfg["empty"])
        self.full.pop("_theme", None)
        if cfg.get("head") and self.full.get("head"):
            self.full["head"] = dict(self.full["head"], **cfg["head"])
        self.full["opacity"] = cfg.get("opacity", 1.0)
        self.base_left, self.t0, self.held, self.held_left, self.closing, self.stuck = cfg["left"], time.monotonic(), False, None, "", False
        self.opacity = cfg.get("opacity", 1.0)
        self.raw_left = None

    def left(self):
        if self.raw_left is not None:
            return self.raw_left
        if self.held:
            return self.held_left
        return self.base_left - (time.monotonic() - self.t0)

    def set_left(self, x, stuck=False):
        self.base_left, self.t0, self.stuck = x, time.monotonic(), stuck
        self.raw_left = x if stuck else None
        if self.held:
            self.held_left = x

    def handle(self, name, a):
        if name == "overlay_report":
            if a.get("hover") and not self.held:
                self.held, self.held_left = True, self.left()
            left = self.left()
            if left <= 0 and not self.stuck and not self.closing:
                self.closing = "timeout"
            s = {"state": self.full["state"], "preview": False, "secs_left": round(left, 2), "secs_total": self.cfg["total"], "held": self.held,
                 "closing": self.closing, "gen": self.gen, "lang": self.cfg["lang"], "motion": self.cfg["motion"], "opacity": self.opacity,
                 "theme": self.full["theme"]}
            if a.get("full"):
                s = dict(self.full, **s)
            return s
        if name == "overlay_hold":
            if a.get("on") and not self.held:
                self.held, self.held_left = True, self.left()
            elif not a.get("on") and self.held:
                self.held = False
                self.base_left, self.t0 = self.held_left, time.monotonic()
            return True
        if name == "overlay_close":
            self.closing = self.closing or "user"
            return True
        return None


# ---------------------------------------------------------------- 一次会话（一个页面，从打开到关闭）
class Session:
    def __init__(self, h, open_act):
        self.h = h
        self.kind = h.kind
        self.open_act = open_act
        self.errors = []
        self.closed = False
        self.prev_focus = None
        b = h.browser
        vw, vh = h.viewport
        self.ctx = b.new_context(viewport={"width": vw, "height": vh}, reduced_motion=open_act.get("reduce", "no-preference"))
        self.ctx.add_init_script(INIT_JS)
        if self.kind == "overlay" and open_act.get("tab"):
            self.ctx.add_init_script(f"try{{localStorage.setItem('ov_tab',{json.dumps(open_act['tab'])})}}catch(e){{}}")
        self.p = self.ctx.new_page()
        self.p.on("console", lambda m: self.errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        self.p.on("pageerror", lambda e: self.errors.append(f"pageerror: {e}"))
        if self.kind == "bets":
            self.be = BetsBackend(copy.deepcopy(open_act["view"]))
        else:
            self.be = OvBackend(open_act["cfg"])
        self.p.route("**/api/**", self._route)
        th = open_act["view"]["theme"] if self.kind == "bets" else open_act["cfg"]["theme"]
        page = "bets_mini.html" if self.kind == "bets" else "overlay.html"
        self.p.goto(f"http://127.0.0.1:{h.port}/{page}?theme={th}")
        self.wait_ready()

    def wait_ready(self, timeout=15000):
        if self.kind == "bets":
            self.p.wait_for_function("() => window.__mini && window.__mini.state()", timeout=timeout)
        else:
            self.p.wait_for_function("() => window.__ov && window.__ov.ready()", timeout=timeout)

    def _route(self, route):
        name = route.request.url.rsplit("/api/", 1)[1].split("?")[0]
        try:
            args = json.loads(route.request.post_data or "{}")
        except Exception:
            args = {}
        self.be.calls.append((name, args, self.closed))
        try:
            data = self.be.handle(name, args)
        except Exception as e:  # 假后端自己的问题：当测试误报记下
            self.errors.append(f"HARNESS backend exception {name}: {e!r}")
            data = None
        if isinstance(data, dict) and "__error" in data:
            body = {"ok": False, "error": data["__error"], "extra": data.get("extra", {})}
        else:
            body = {"ok": True, "data": data}
        try:
            route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
        except Exception:
            pass

    def check(self, layout):
        js = BETS_CHECK if self.kind == "bets" else OV_CHECK
        return self.p.evaluate(js, {"layout": layout})

    def close(self):
        try:
            self.ctx.close()
        except Exception:
            pass


# ---------------------------------------------------------------- 一组（一个小窗 × 一个分辨率）
class Harness:
    def __init__(self, browser, port, kind, viewport, seed, steps, out_dir, tag, verbose=False):
        self.browser, self.port, self.kind, self.base_vp, self.seed, self.steps = browser, port, kind, viewport, seed, steps
        self.viewport = viewport
        self.out_dir, self.tag, self.verbose = out_dir, tag, verbose
        self.rng = random.Random(f"{seed}/{kind}/{viewport[0]}x{viewport[1]}")
        self.fail = []            # 每条：dict
        self.sigs = {}            # 签名 -> 第一次出现的 (session 动作序列, 失败)
        self.stats = {"steps": 0, "layout_checks": 0, "sessions": 0, "closes": 0, "timer_checks": 0, "per_lang": {l: 0 for l in LANGS},
                      "per_theme": {t or "gwen": 0 for t in THEMES}, "per_vp": {}, "actions": {}}
        self.shots = {}
        self.session_no = 0
        self.replaying = False

    # ---------- 动作生成
    def gen_open(self):
        i = self.session_no
        lang = LANGS[i % 5]
        theme = THEMES[(i // 5) % 3]
        motion = self.rng.choice(MOTIONS + ("full", "full"))
        reduce = "reduce" if self.rng.random() < .1 else "no-preference"
        if self.kind == "bets":
            v = bets_base(lang, theme, motion)
            if self.rng.random() < .3:
                v = bets_mutate(v, "names", self.rng)
            return {"a": "open", "view": v, "reduce": reduce}
        cfg = self.ov_cfg(lang, theme, motion)
        return {"a": "open", "cfg": cfg, "reduce": reduce, "tab": self.rng.choice([None, "card", "radar", "trends"])}

    def ov_cfg(self, lang, theme, motion):
        r = self.rng
        keys = r.choice([("card", "radar", "trends")] * 4 + [("card",), ("radar", "trends"), ("card", "trends")])
        head = None
        if r.random() < .35:
            head = {"champion": r.choice(LONG_NAMES), "mode": r.choice(["Ultra Rapid Fire Arena Extended Mode Name", "斗魂竞技场·超长模式名称测试", "Summoner's Rift"]),
                    "k": r.choice([0, 99, 999]), "d": r.choice([0, 99, 999]), "a": r.choice([0, 99, 999]), "len": r.choice([0, 1890, 359999]),
                    "total": r.choice([0, 10.9, 99999.99]), "place": r.choice([0, 1, 16])}
        total = r.choice([60, 120, 999])
        left = min(total, r.choice([3, 8, 30, 60, 120, 999]))        # 契约内：剩余 ≤ 总时长
        return {"lang": lang, "theme": theme, "motion": motion, "dims": r.random() < .5, "keys": list(keys), "empty": r.random() < .08,
                "left": left, "total": total, "head": head, "opacity": r.choice([1.0, 0.85, 0.4])}

    def gen_action(self, s):
        r = self.rng
        x = r.random()
        if self.kind == "bets":
            table = [(.22, "chip"), (.05, "dblchip"), (.04, "chip_then_push"), (.06, "borrow_btn"), (.12, "push"), (.10, "key"), (.10, "hover"),
                     (.05, "resize"), (.11, "wait"), (.02, "x"), (.02, "lk"), (.025, "close"), (.03, "fail_chip"), (.025, "theme_lang_burst"),
                     (.03, "click_blank")]
        else:
            table = [(.16, "tab"), (.08, "tab2"), (.10, "key"), (.10, "hover"), (.09, "leave"), (.05, "wheel"), (.06, "resize"), (.14, "wait"),
                     (.06, "secs"), (.03, "opacity"), (.025, "reload_lang"), (.025, "reload_theme"), (.02, "reload_misc"), (.015, "x"),
                     (.012, "esc"), (.012, "closing"), (.04, "click_blank")]
        tot = sum(w for w, _ in table)
        x *= tot
        for w, k in table:
            x -= w
            if x <= 0:
                break
        return getattr(self, "g_" + self.kind)(k, s)

    def g_bets(self, k, s):
        r = self.rng
        if k in ("chip", "dblchip", "fail_chip", "chip_then_push"):
            a = {"a": k, "m": r.choice(["dmg", "tank", "both"]), "i": r.randrange(4)}
            if k == "fail_chip":
                a["fail"] = r.choice(ERR_CODES)
            if k == "chip_then_push":
                a["kind"] = r.choice(bets_push_kinds())
                a["view"] = bets_mutate(s.be.v, a["kind"], r)
            return a
        if k == "borrow_btn":
            return {"a": "borrow_btn", "which": r.choice([".go", ".go", ".no"]), "fail": r.choice([None, None, None, "loan_limit"])}
        if k == "push":
            kind = r.choice(bets_push_kinds())
            return {"a": "push", "kind": kind, "view": bets_mutate(s.be.v, kind, r)}
        if k == "theme_lang_burst":
            vs, v = [], s.be.v
            for _ in range(r.randint(2, 5)):
                v = bets_mutate(v, r.choice(["lang", "theme", "motion"]), r)
                vs.append(v)
            return {"a": "burst", "views": vs}
        if k == "key":
            return {"a": "key", "key": r.choice(["Tab", "Tab", "Tab", "Shift+Tab", "Enter", "Enter", "Space", "Escape"])}
        if k == "hover":
            return {"a": "hover", "sel": r.choice([".c", ".c", ".c", ".x", ".lk", ".nt", ".go", ".av"]), "i": r.randrange(12)}
        if k == "resize":
            return {"a": "resize", "vp": self.pick_vp()}
        if k == "wait":
            return {"a": "wait", "ms": r.choice([0, 16, 60, 150, 300, 800, 1700])}
        if k == "close":
            why = r.choice(["user", "phase", "preview", "lock", "lost", "cancel"])
            v = copy.deepcopy(s.be.v)
            if why == "lost":
                v.update(phase="game", can_bet=False, closing="lost", lost=[{"market": r.choice(["dmg", "tank", "both"]), "add": 50}])
            elif why == "lock":
                v.update(phase="game", can_bet=False, closing="lock")
            elif why == "cancel":
                v.update(phase="void", state="cancelled", can_bet=False, closing="cancel", void={"dmg": 50})
            return {"a": "close", "why": why, "view": v if r.random() < .8 else None}
        if k == "click_blank":
            return {"a": "click_xy", "x": r.randrange(0, 960), "y": r.randrange(0, 680)}
        return {"a": k}

    def g_overlay(self, k, s):
        r = self.rng
        if k == "tab":
            return {"a": "tab", "i": r.randrange(3)}
        if k == "tab2":
            return {"a": "tab2", "i": r.randrange(3), "j": r.randrange(3), "gap": r.choice([0, 16, 50, 120])}
        if k == "key":
            return {"a": "key", "key": r.choice(["Tab", "Tab", "Shift+Tab", "ArrowRight", "ArrowLeft", "Home", "End", "Enter", "Space", "PageDown"])}
        if k == "hover":
            return {"a": "hover", "sel": r.choice([".tab", "#x", ".pane", "#left", "#res"]), "i": r.randrange(3)}
        if k == "leave":
            return {"a": "leave"}
        if k == "wheel":
            return {"a": "wheel", "dy": r.choice([-400, -60, 60, 400, 2000])}
        if k == "resize":
            return {"a": "resize", "vp": self.pick_vp()}
        if k == "wait":
            return {"a": "wait", "ms": r.choice([0, 16, 60, 150, 300, 800, 1200])}
        if k == "secs":
            tot = s.be.cfg["total"]
            v = r.choice([0, 0.4, 1, 5, tot - 0.5, tot, -1, -5, -0.3, -1e9, "oc_over"])
            if v == "oc_over":            # 契约外：剩余 > 总时长（后端 deadline 只会被停表顺延，不会超过 total）
                return {"a": "oc_secs_over", "left": tot * 3, "stuck": False}
            return {"a": "secs", "left": v, "stuck": v <= 0 and r.random() < .7, "out": r.random() < .7}
        if k == "opacity":
            return {"a": "opacity", "v": r.choice([0.4, 0.6, 1.0, 0, 2, -1])}
        if k in ("reload_lang", "reload_theme", "reload_misc"):
            c = dict(s.be.cfg)
            nc = self.ov_cfg(c["lang"], c["theme"], c["motion"])
            if k == "reload_lang":
                nc["lang"] = r.choice(LANGS)
            elif k == "reload_theme":
                nc["theme"] = r.choice(THEMES)
            else:
                nc["motion"] = r.choice(MOTIONS)
            return {"a": k, "cfg": nc}
        if k == "closing":
            return {"a": "closing", "why": r.choice(["timeout", "phase", "user"])}
        if k == "click_blank":
            return {"a": "click_xy", "x": r.randrange(0, 960), "y": r.randrange(0, 680)}
        return {"a": k}

    def pick_vp(self):
        nw, nh = NATIVE[self.kind]
        return self.rng.choice([list(self.base_vp)] * 3 + [[960, 680], [1440, 900], [nw, nh], [800, 600], [640, 480], [nw - 24, nh - 40], [280, 240], [nw + 1, nh + 1]])

    # ---------- 动作执行
    def rect(self, s, sel, i):
        return s.p.evaluate(RECT_JS, [sel, i])

    def run_action(self, s, a):
        p, k = s.p, a["a"]
        info = {}
        if k in ("chip", "dblchip", "fail_chip", "chip_then_push"):
            if a.get("fail"):
                s.be.fail = a["fail"]
            rc = self.rect(s, f'.m[data-id="{a["m"]}"] .c', a["i"])
            if not rc:
                s.be.fail = None
                return {"skip": True}
            info["target_enabled"] = rc["en"]
            p.mouse.click(rc["x"], rc["y"], click_count=1)
            if k == "dblchip":
                p.mouse.click(rc["x"], rc["y"])
            if k == "chip_then_push":
                self.push(s, a["view"])
        elif k == "borrow_btn":
            if a.get("fail"):
                s.be.fail = a["fail"]
            rc = self.rect(s, ".m.big " + a["which"], 0)
            if not rc:
                s.be.fail = None
                return {"skip": True}
            info["target_enabled"] = rc["en"]
            p.mouse.click(rc["x"], rc["y"])
        elif k == "push":
            self.push(s, a["view"])
        elif k == "burst":
            for v in a["views"]:
                self.push(s, v)
        elif k == "key":
            p.keyboard.press(a["key"])
        elif k == "hover":
            rc = self.rect(s, a["sel"], a["i"])
            if not rc:
                return {"skip": True}
            p.mouse.move(rc["x"], rc["y"])
        elif k == "leave":
            p.mouse.move(self.viewport[0] + 300, self.viewport[1] + 300)
        elif k == "wheel":
            rc = self.rect(s, ".pane.scroll", 0)
            if rc:
                p.mouse.move(rc["x"], rc["y"])
            p.mouse.wheel(0, a["dy"])
        elif k == "resize":
            self.viewport = tuple(a["vp"])
            p.set_viewport_size({"width": a["vp"][0], "height": a["vp"][1]})
            # resize 事件在下一帧的渲染步骤里才派发（fitMeta 挂在它上面）：等两帧再查，否则会读到用户看不到的中间态（首轮全量的误报）
            p.evaluate("() => new Promise(r => window.__stress.o.raf.call(window, () => window.__stress.o.raf.call(window, r)))")
        elif k == "wait":
            p.wait_for_timeout(a["ms"])
        elif k in ("x", "lk", "tab", "tab2"):
            sel = {"x": ".x" if self.kind == "bets" else "#x", "lk": ".lk", "tab": "#tabs .tab", "tab2": "#tabs .tab"}[k]
            rc = self.rect(s, sel, a.get("i", 0))
            if not rc:
                return {"skip": True}
            info["target_enabled"] = rc["en"]
            p.mouse.click(rc["x"], rc["y"])
            if k == "tab2":
                if a["gap"]:
                    p.wait_for_timeout(a["gap"])
                rc = self.rect(s, sel, a["j"])
                if rc:
                    p.mouse.click(rc["x"], rc["y"])
            if self.kind == "bets" and k == "x":
                p.wait_for_timeout(30)
                if s.be.close_req:
                    p.evaluate("() => window.miniClose('user')")
                    info["closing"] = True
            if self.kind == "overlay" and k == "x":
                info["closing"] = True
                info["must_close"] = True
        elif k == "click_xy":
            p.mouse.click(min(a["x"], self.viewport[0] - 1), min(a["y"], self.viewport[1] - 1))
        elif k == "close":
            p.evaluate("([w, v]) => window.miniClose(w, v || undefined)", [a["why"], a["view"]])
            info["closing"] = True
        elif k == "esc":
            p.keyboard.press("Escape")
            info["closing"] = True
            info["must_close"] = True
        elif k in ("secs", "oc_secs_over"):
            if a.get("out"):           # 鼠标移出小窗：不然悬停停表，秒数文字不会跟着后端变
                p.mouse.move(self.viewport[0] + 300, self.viewport[1] + 300)
            s.be.set_left(a["left"], a["stuck"])
            if a["left"] <= 0 and not a["stuck"]:
                info["maybe_closing"] = True
        elif k == "opacity":
            s.be.opacity = a["v"]
        elif k in ("reload_lang", "reload_theme", "reload_misc"):
            closed = p.evaluate("() => window.__stress.timers().intervals.length === 0")
            p.evaluate("() => { window.__oldDoc = 1; }")
            s.be.gen += 1
            s.be.set(a["cfg"])
            url = f"http://127.0.0.1:{self.port}/overlay.html?theme={a['cfg']['theme']}"
            if k == "reload_theme" or closed:   # 主题在地址里：miniwin 换主题 = 换 url 重开；已关掉的页面也只能重开
                for _ in range(3):
                    try:
                        p.goto(url)
                        break
                    except Exception:
                        p.wait_for_timeout(200)
            else:                      # 下一次轮询看到 gen 变了 → ovReload
                try:
                    p.wait_for_function("() => !window.__oldDoc", timeout=3500)
                except Exception:
                    info["reload_missing"] = True
                    p.goto(url)
            s.wait_ready()
            s.prev_focus = None
            info["reloaded"] = True
        elif k == "closing":
            s.be.closing = a["why"]
            info["closing"] = True
        return info

    def push(self, s, v):
        s.be.v = copy.deepcopy(v)
        try:
            s.p.evaluate("v => window.miniPush(v)", v)
        except Exception as e:
            s.errors.append(f"miniPush threw: {str(e).splitlines()[0][:300]}")

    # ---------- 检查
    def check(self, s, a, info, step, force_layout):
        layout = True
        if force_layout:
            try:
                s.p.wait_for_function("""() => document.getAnimations().filter(a => a.playState === 'running' && !(a.effect && a.effect.target &&
                    (a.effect.target.id === 'spool' || (a.effect.target.classList && a.effect.target.classList.contains('ln'))))).length === 0""", timeout=2500)
            except Exception:
                pass
        r = s.check(layout)
        found = []
        if info.get("reload_missing"):
            found.append(("reload", "后端 gen 变了 3.5 秒内页面没有 ovReload"))
        for e in s.errors + r["errs"]:
            found.append(("console/pageerror", e))
        s.errors.clear()
        for n in r["neg"]:
            found.append(("countdown-negative", n))
        if r.get("checked") and not self.replaying:
            self.stats["layout_checks"] += 1
            for o in r["out"]:
                found.append(("layout", o))
            for o in r["sub"]:
                found.append(("layout-subnative", o))
        f = r["focus"]
        pf = s.prev_focus
        exempt = info.get("closing") or info.get("reloaded") or info.get("skip") or a["a"] in ("open", "close", "esc", "click_xy", "closing")
        closed_now = r.get("closed")
        if not exempt and not closed_now and f["stranded"]:
            found.append(("focus-lost", f"焦点停在{f['stranded']}元素上 {f['act']}（动作 {a['a']}）"))
        if not exempt and not closed_now and pf and not pf["body"] and f["body"] and f["nTab"] > 0:
            ok = (a["a"] == "key" and a["key"] == "Tab" and pf["isLast"]) or (a["a"] == "key" and a["key"] == "Shift+Tab" and pf["isFirst"])
            if a["a"] in ("chip", "dblchip", "fail_chip", "tab", "tab2", "borrow_btn", "x", "lk", "chip_then_push") and not info.get("target_enabled"):
                ok = True   # 点在禁用按钮上：Chromium 把焦点交给 body，不算页面丢焦点
            if not ok:
                found.append(("focus-lost", f"焦点从 {pf['act']} 掉到 body（动作 {a['a']}{'/' + a.get('key', '') if a['a'] == 'key' else ''}{'/' + a.get('kind', '') if a['a'] == 'push' else ''}）"))
        s.prev_focus = f
        return found, r

    def timers_after_close(self, s):
        wait = 5600 if self.kind == "bets" else 1800
        n0 = len(s.be.calls)
        s.p.wait_for_timeout(wait)
        t = s.p.evaluate("() => window.__stress.timers()")
        if not self.replaying:
            self.stats["timer_checks"] += 1
        found = []
        live = [x for x in t["timeouts"] if x["due"] > -50]
        if t["intervals"]:
            found.append(("timer-leak", f"关闭后 {wait}ms 仍有 setInterval：{t['intervals']}"))
        if live:
            found.append(("timer-leak", f"关闭后 {wait}ms 仍有未触发的 setTimeout：{live[:3]}"))
        if t["rafs"] and t["rafAgo"] < 300:
            found.append(("timer-leak", f"关闭后 {wait}ms 仍在 requestAnimationFrame 循环：{t['rafs'][:2]}"))
        if t["anims"]:
            found.append(("timer-leak", f"关闭后 {wait}ms 仍有 running 动画：{t['anims'][:4]}"))
        late = [c for c in s.be.calls[n0:] if c[0] not in ("overlay_close",)]
        if len(late) > 1:
            found.append(("post-close-requests", f"关闭后 {wait}ms 内又发了 {len(late)} 个请求：{[c[0] for c in late][:5]}"))
        for e in s.errors:
            found.append(("console/pageerror", e))
        s.errors.clear()
        return found

    # ---------- 记录
    @staticmethod
    def sig(inv, detail):
        d = re.sub(r"\s+", " ", detail)
        if inv == "focus-lost":                  # 同一类焦点丢失不按盘口 / 筹码序号 / 推送种类拆开
            d = re.sub(r"@(dmg|tank|both)|\[i=\d+\]|\.on\b", "", d)
            d = re.sub(r"/[a-z_]+）", "）", d)
        d = re.sub(r"\d+(\.\d+)?", "#", d)
        d = re.sub(r"(<-|at ).*", "", d)
        return inv + "|" + d[:160]

    @staticmethod
    def is_oc(a):
        """超出后端契约的动作（后端会夹掉 / 不会发）：负数剩余时间、剩余 > 总时长、透明度越界、oc_* 推送。"""
        k = a.get("a", "")
        if k.startswith("oc_") or str(a.get("kind", "")).startswith("oc_") or a.get("kind") == "leftneg":
            return True
        if k == "secs" and a.get("left", 0) < 0:
            return True
        if k == "opacity" and not (0.4 <= a.get("v", 1) <= 1):
            return True
        if k == "burst":
            return False
        return False

    def record(self, s, step, a, found, seq):
        out = []
        oc = [x.get("kind") or x["a"] for x in seq if self.is_oc(x)]
        for inv, detail in found:
            sg = self.sig(inv, detail)
            cfg = s.be.v if self.kind == "bets" else s.be.cfg
            rec = {"group": self.tag, "step": step, "inv": inv, "detail": detail, "sig": sg, "action": a["a"], "kind": a.get("kind"),
                   "oc_in_session": oc[-3:],
                   "lang": cfg.get("lang"), "theme": cfg.get("theme"), "motion": cfg.get("motion"), "vp": list(self.viewport)}
            self.fail.append(rec)
            if sg not in self.sigs:
                rec["shot"] = self.shot(s, step, inv)
                self.sigs[sg] = {"rec": rec, "seq": copy.deepcopy(seq), "vp0": list(self.cur_open_vp), "count": 0}
            self.sigs[sg]["count"] += 1
            out.append(rec)
        return out

    def shot(self, s, step, inv):
        n = self.shots.get(inv, 0)
        if n >= 6:
            return None
        self.shots[inv] = n + 1
        path = os.path.join(self.out_dir, f"{self.tag}-step{step:05d}-{re.sub(r'[^a-z]+', '_', inv)}.png")
        try:
            s.p.screenshot(path=path)
            return path
        except Exception:
            return None

    # ---------- 主循环
    def open_session(self):
        a = self.gen_open()
        self.session_no += 1
        self.stats["sessions"] += 1
        self.cur_open_vp = self.viewport
        s = Session(self, a)
        return s, [a]

    def run(self):
        t0 = time.time()
        s, seq = self.open_session()
        step = 0
        while step < self.steps:
            a = self.gen_action(s)
            step += 1
            self.stats["steps"] += 1
            self.stats["actions"][a["a"]] = self.stats["actions"].get(a["a"], 0) + 1
            seq.append(a)
            cfg = s.be.v if self.kind == "bets" else s.be.cfg
            self.stats["per_lang"][cfg.get("lang", "zh")] = self.stats["per_lang"].get(cfg.get("lang", "zh"), 0) + 1
            self.stats["per_theme"][cfg.get("theme") or "gwen"] += 1
            vpk = f"{self.viewport[0]}x{self.viewport[1]}"
            self.stats["per_vp"][vpk] = self.stats["per_vp"].get(vpk, 0) + 1
            try:
                info = self.run_action(s, a)
            except Exception as e:
                info = {"harness_error": True}
                self.record(s, step, a, [("harness", f"{a['a']}: {str(e).splitlines()[0][:200]}")], seq)
            if a["a"] in ("chip", "dblchip", "fail_chip", "chip_then_push", "borrow_btn", "key", "tab", "tab2", "x", "lk", "push", "burst"):
                s.p.wait_for_timeout(40)      # 让点击 / 按键引出的异步请求和 setTimeout(0) 先落地，再看焦点
            try:
                found, r = self.check(s, a, info, step, force_layout=(step % 8 == 0))
            except Exception as e:
                found, r = [("harness", f"check: {str(e).splitlines()[0][:200]}")], {}
            if found:
                self.record(s, step, a, found, seq)
            closing = info.get("closing")
            if self.kind == "overlay" and not closing:
                closing = bool(r.get("closed"))
            if closing or (info.get("maybe_closing")):
                if self.kind == "overlay":
                    try:
                        s.p.wait_for_function("() => window.__stress.timers().intervals.length === 0", timeout=3000)
                        closing = True
                    except Exception:
                        closing = bool(info.get("closing"))
                        if closing:
                            why = "点 × / 按 Esc 后 3 秒轮询 setInterval 还在" if info.get("must_close") else "后端发 closing 后 3 秒轮询 setInterval 还在"
                            self.record(s, step, a, [("timer-leak", why)], seq)
                if closing:
                    self.stats["closes"] += 1
                    tf = self.timers_after_close(s)
                    if tf:
                        self.record(s, step, a, tf, seq)
                    s.close()
                    s, seq = self.open_session()
            if self.verbose and step % 250 == 0:
                print(f"[{self.tag}] {step}/{self.steps} fails={len(self.fail)} sigs={len(self.sigs)} {time.time() - t0:.0f}s", flush=True)
        # 收尾：主动关掉最后一个页面，也查定时器
        try:
            if self.kind == "bets":
                s.p.evaluate("() => window.miniClose('user')")
            else:
                s.p.evaluate("() => window.ovClose('user')")
            tf = self.timers_after_close(s)
            self.stats["closes"] += 1
            if tf:
                self.record(s, step, {"a": "final-close"}, tf, seq)
        except Exception as e:
            self.record(s, step, {"a": "final-close"}, [("harness", f"final close: {e}")], seq)
        s.close()
        self.stats["secs"] = round(time.time() - t0, 1)

    # ---------- 重放 + ddmin
    def replay(self, seq, vp0, target):
        self.replaying = True
        self.viewport = tuple(vp0)
        s = None
        try:
            s = Session(self, seq[0])
            for i, a in enumerate(seq[1:], 1):
                a = copy.deepcopy(a)
                try:
                    info = self.run_action(s, a)
                except Exception:
                    info = {"skip": True}
                if a["a"] in ("chip", "dblchip", "fail_chip", "chip_then_push", "borrow_btn", "key", "tab", "tab2", "x", "lk", "push", "burst"):
                    s.p.wait_for_timeout(40)
                found, r = self.check(s, a, info, i, force_layout=True)
                if any(self.sig(inv, d) == target for inv, d in found):
                    return True
                if info.get("closing"):
                    if target.startswith("timer-leak") or target.startswith("post-close") or target.startswith("console"):
                        tf = self.timers_after_close(s)
                        if any(self.sig(inv, d) == target for inv, d in tf):
                            return True
                    return False
            if target.startswith("timer-leak") or target.startswith("post-close"):
                s.p.evaluate("() => window.miniClose ? window.miniClose('user') : window.ovClose('user')")
                tf = self.timers_after_close(s)
                return any(self.sig(inv, d) == target for inv, d in tf)
            return False
        except Exception:
            return False
        finally:
            self.replaying = False
            if s:
                s.close()

    def minimize(self, sg, budget=30):
        ent = self.sigs[sg]
        seq, vp0 = ent["seq"], ent["vp0"]
        tries = 0
        # 只保留到触发那一步
        if not self.replay(seq, vp0, sg):
            ent["min"] = None
            ent["repro"] = "不稳定（整段重放未复现，可能依赖时序）"
            return
        tries += 1
        head, body = seq[:1], seq[1:]
        n = 2
        while len(body) >= 2 and tries < budget:
            chunk = max(1, len(body) // n)
            reduced = False
            for i in range(0, len(body), chunk):
                cand = body[:i] + body[i + chunk:]
                tries += 1
                if self.replay(head + cand, vp0, sg):
                    body, n, reduced = cand, max(n - 1, 2), True
                    break
                if tries >= budget:
                    break
            if not reduced:
                if n >= len(body):
                    break
                n = min(len(body), n * 2)
        # 单步再删一遍
        i = 0
        while i < len(body) and tries < budget + 15 and len(body) > 1:
            cand = body[:i] + body[i + 1:]
            tries += 1
            if self.replay(head + cand, vp0, sg):
                body = cand
            else:
                i += 1
        ent["min"] = head + body
        ent["repro"] = f"重放复现；ddmin 用了 {tries} 次重放，{len(seq) - 1} 步 → {len(body)} 步"


def short(a):
    """动作的人读形式（open / push 带的整份 view 只摘要）。"""
    a = dict(a)
    if a["a"] == "open":
        if "view" in a:
            v = a.pop("view")
            a["view"] = {k: v[k] for k in ("lang", "theme", "motion", "phase", "balance")} | {"team": [x["name"] for x in v["team"]]}
        if "cfg" in a:
            a["cfg"] = {k: a["cfg"][k] for k in ("lang", "theme", "motion", "dims", "keys", "empty", "left", "total", "opacity")} | {"head": a["cfg"].get("head")}
    for key in ("view",):
        if key in a and a["a"] != "open":
            v = a.pop(key)
            if v:
                a["view"] = {k: v.get(k) for k in ("phase", "lang", "theme", "motion", "balance", "can_bet", "left", "locked", "closing", "lost")}
    if "views" in a:
        a["views"] = [{k: v.get(k) for k in ("lang", "theme", "motion")} for v in a.pop("views")]
    if "cfg" in a and a["a"] != "open":
        a["cfg"] = {k: a["cfg"][k] for k in ("lang", "theme", "motion", "keys", "left")}
    return a


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=20261221)
    ap.add_argument("--steps", type=int, default=2000)
    ap.add_argument("--windows", default="bets,overlay")
    ap.add_argument("--res", default=",".join(RES_DEFAULT))
    ap.add_argument("--ui-dir", default=os.path.join(ROOT, "seamstress", "ui"))
    ap.add_argument("--out", default="/tmp/stress-ui")
    ap.add_argument("--json", default=None, help="结果 JSON 路径（默认 <out>/result-<tag>.json）")
    ap.add_argument("--min-budget", type=int, default=30, help="每个失败签名 ddmin 的重放次数上限（0 = 不缩减）")
    ap.add_argument("--max-min", type=int, default=12, help="每组最多缩减几个签名")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    srv, port = serve(args.ui_dir)
    results = {"seed": args.seed, "steps_per_group": args.steps, "ui_dir": args.ui_dir, "groups": []}
    t0 = time.time()
    with sync_playwright() as pw:
        browser = mini_env.launch(pw)
        for kind in args.windows.split(","):
            for res in args.res.split(","):
                w, h = map(int, res.split("x"))
                tag = f"{kind}-{w}x{h}"
                H = Harness(browser, port, kind, (w, h), args.seed, args.steps, args.out, tag, args.verbose)
                try:
                    H.run()
                except Exception:
                    H.fail.append({"group": tag, "inv": "harness", "detail": traceback.format_exc()[-800:], "sig": "harness|crash"})
                    print(traceback.format_exc(), flush=True)
                    H.stats["secs"] = None
                # 缩减：优先非 subnative 的
                pri = ("console", "timer-leak", "post-close", "countdown", "focus", "reload", "layout|", "layout-subnative")
                order = sorted(H.sigs, key=lambda k: (next((i for i, x in enumerate(pri) if k.startswith(x)), 9), -H.sigs[k]["count"]))
                tm = time.time()
                for sg in order[:args.max_min] if args.min_budget else []:
                    if sg.startswith("harness"):
                        continue
                    H.minimize(sg, args.min_budget)
                g = {"tag": tag, "stats": H.stats, "n_fail": len(H.fail), "minimize_secs": round(time.time() - tm, 1), "sigs": []}
                for sg, e in H.sigs.items():
                    g["sigs"].append({"sig": sg, "count": e["count"], "first": e["rec"], "repro": e.get("repro", "未缩减"),
                                      "min": [short(x) for x in e["min"]] if e.get("min") else None,
                                      "first_session_len": len(e["seq"]) - 1})
                results["groups"].append(g)
                print(f"== {tag}: steps={H.stats['steps']} secs={H.stats.get('secs')} layout_checks={H.stats['layout_checks']} "
                      f"closes={H.stats['closes']} fails={len(H.fail)} sigs={len(H.sigs)}", flush=True)
                for sg, e in sorted(H.sigs.items(), key=lambda kv: -kv[1]["count"]):
                    print(f"   [{e['count']:4d}] {sg}", flush=True)
        browser.close()
    srv.shutdown()
    results["secs"] = round(time.time() - t0, 1)
    path = args.json or os.path.join(args.out, f"result-{args.seed}-{args.windows.replace(',', '_')}-{args.res.replace(',', '_')}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1, default=str)
    print("result:", path, "total secs", results["secs"])
    bad = [s for g in results["groups"] for s in g["sigs"] if not s["sig"].startswith(("layout-subnative", "harness"))]
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
