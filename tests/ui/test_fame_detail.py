"""名人堂称号详情页（fame_detail.js）的浏览器测试：PM 六层标准（seamstress-review-skill）里前端那几层。

L1 穷举：105 个称号 × 960×680 / 1440×900 × 中 / 英 × 新存档 / 中等存档 / 满存档；每个称号断言
    无报错、树上节点数 = 后端 fame_route 给的、名字不被截断、不横向溢出、没有原始键、没达成的隐藏成就不进 DOM。
L3 随机：固定种子 2,000 步（点称号卡、←/→、试穿两页、MVP 切换、穿上 / 取下、购买、去针织成就再回来、Esc、
    改窗口大小、换主题、换语言、顶栏切页、关抽屉）。不变量：
    ① 详情关着时整窗外框 = 当前装备的称号（试穿从不落成装备）；
    ② 装备只在点了「穿上 / 取下」那一步变；
    ③ 币只在买成功时少，且每个称号只扣一次（后端夹具拒绝重复）；
    ④ 没达成的隐藏成就的 id / 名字从不出现在 DOM 里。
L4 浸泡：1,000 次快速 ←/→：DOM 节点数、挂着的动画、JS 堆不涨；战报预览只画最后停下的那一个；前端预览缓存有上限。
L5 故障：fame_route 报错 / 挂起 / 不认识的 id；战报预览报错 / 挂起 / 返回坏图 → 都有兜底，页面照常可用。
另：试穿的每一种离开方式都把外框还原（返回、Esc、顶栏切页、去针织成就、穿上别的、fame_view 刷新、关抽屉）。
"""
import os
import random
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_fame_ui as TF  # noqa: E402
from ui_wait import quiet  # noqa: E402

from seamstress import achgen as A  # noqa: E402
from seamstress import fame as FM  # noqa: E402
from seamstress import fame_catalog as FC  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
CAT = A.build()
ENTS = list(CAT.entries)
COUNTERS = sorted({e["counter"] for e in ENTS if e.get("counter")})
RANDOM_STEPS = int(os.environ.get("FDET_STEPS", "2000"))
SOAK_STEPS = int(os.environ.get("FDET_SOAK", "1000"))


class Save:
    """一份存档：成就上下文 + 名人堂状态（拥有 / 装备 / 余额）。fame_view / fame_route / fame_buy / fame_equip 都按它现算。"""

    def __init__(self, kind, seed=20261221):
        rnd = random.Random(seed)
        p = {"fresh": 0.0, "medium": 0.3, "full": 1.0}[kind]
        # 自洽的存档（PM 复审 r2）：先定计数器，再按真实发法（postgame：counter >= need 就发）把计数类成就发齐；
        # 只有不走计数器的成就（一次性、英雄专属……）才随机。这样同族各档、n / n 和「已达成」不会互相矛盾。
        counters = {c: (10 ** 6 if p == 1 else rnd.choice((0, 1, rnd.randint(0, 50), rnd.randint(0, 5000)))) for c in COUNTERS if p}
        ach = {}
        for e in ENTS:
            if e.get("counter") and e.get("scope") != "champ" and not e.get("template"):
                if counters.get(e["counter"], 0) >= e["need"]:
                    ach[e["id"]] = {"t": 1, "game": 0}
            elif rnd.random() < p:
                ach[e["id"]] = {"t": 1, "game": 0}
        st = {"ach": ach, "counters": counters}
        self.ctx = FM.AchCtx(CAT, st)
        ids = list(FC.IDS)
        self.owned = [t for t in ids if FC.BY_ID[t]["free"] or (p == 1 and ids.index(t) % 9) or (0 < p < 1 and rnd.random() < p)]
        self.equipped = self.owned[0] if self.owned else ""
        self.balance = {"fresh": 300, "medium": 6000, "full": 99999}[kind]
        self.armed = {"buy": 0, "equip": 0}
        self.bad = []                               # 夹具发现的不变量违例（买了两次、没点就装备……）
        self.buys = self.equips = 0
        sealed = [e for e in ENTS if A.is_hidden(e["id"]) and e["id"] not in self.ctx.got]
        shown = {n for e in ENTS if e not in sealed for n in (e["zh"], e["en"])}
        self.sealed_ids = sorted({e["id"] for e in sealed})
        self.sealed_names = sorted({n for e in sealed for n in (e["zh"], e["en"])} - shown)

    def view(self):
        return FM.view({"owned": list(self.owned), "equipped": self.equipped}, self.balance, 0, "2026-12-07", self.ctx, None)

    def route(self, tid):
        return FM.route(tid, self.ctx, self.owned)

    def stubs(self, **kw):
        def fv(a):
            return {"ok": True, "data": self.view()}

        def fr(a):
            try:
                return {"ok": True, "data": self.route(str(a.get("id") or ""))}
            except KeyError:
                return {"ok": False, "error": "unknown"}

        def buy(a):
            tid = a.get("id")
            if not self.armed["buy"]:
                self.bad.append(("buy_unarmed", tid))
            self.armed["buy"] = 0
            c = next((c for c in self.view()["catalog"] if c["id"] == tid), None)
            if c is None or tid in self.owned:
                self.bad.append(("buy_twice", tid))
                return {"ok": False, "error": "owned"}
            if not c["unlocked"] or c["price"] > self.balance:
                return {"ok": False, "error": "locked" if not c["unlocked"] else "insufficient"}
            self.balance -= c["price"]
            self.owned.append(tid)
            self.buys += 1
            return {"ok": True, "data": {"balance": self.balance, "view": self.view()}}

        def equip(a):
            tid = a.get("id") or ""
            if not self.armed["equip"]:
                self.bad.append(("equip_unarmed", tid))
            self.armed["equip"] = 0
            if tid and tid not in self.owned:
                return {"ok": False, "error": "not_owned"}
            self.equipped = tid
            self.equips += 1
            return {"ok": True, "data": {"view": self.view()}}

        d = dict(fame_route=fr, fame_buy=buy, fame_equip=equip,
                 fame_report_preview=lambda a: {"ok": True, "data": {"png": PNG, "skin": False}})
        d.update(kw)
        return TF.stubs(fv=fv, **d)


def expect_nodes(r):
    """树上应有的可点项数：单条件 = 主卡 + 同族各档；否则每列 1 个（任一组按选项数），成长线再加它的低档数。"""
    cols = r["cols"]
    line = lambda c: 1 + (len(c.get("steps") or []) if c["kind"] == "line" else 0)
    if len(cols) == 1 and cols[0]["kind"] != "any":
        return line(cols[0])
    return sum(sum(line(o) for o in c["of"]) if c["kind"] == "any" else line(c) for c in cols)


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw, gc=True)          # 浸泡测试量堆前要真的 gc()
        yield b, port
        b.close()
    srv.terminate()


_HOF = []


def hof():
    """针织成就那边要一份名人堂（跳去看成就时用）；整个模块共用一份。"""
    if not _HOF:
        _HOF.append(E.big_hof(games=40))
    return _HOF[0]


def open_page(env, save, w=1440, h=900, lang="zh", motion="off", **kw):
    b, port = env
    P = E.Page(b, port, hof(), w=w, h=h, lang=lang, stub=save.stubs(**kw), page="party", motion=motion)
    P.p.wait_for_function("() => document.querySelector('#pt .pt-mem') && window.FAME && FAME._F.view && window.FDET")
    P.js("() => { localStorage.setItem('fm_pull_hint_side', '1'); localStorage.setItem('fm_pull_hint_page', '1'); }")
    P.js("([ids, names]) => { window.__sealed = ids; window.__sealedNames = new Set(names); }", [save.sealed_ids, save.sealed_names])
    return P


def show(P, tid):
    P.js("id => FAME.showDetail(id)", tid)
    P.p.wait_for_function("id => FDET.isOpen() && FDET._S.id === id && FDET._S.route && FDET._S.route.id === id && document.querySelector('.hd-canvas')", arg=tid)


INSPECT = r"""() => {
  const hd = document.querySelector('.fm-panel > .hd'), T = hd.querySelector('.hd-tree'), tr = T.getBoundingClientRect(), bad = [];
  hd.querySelectorAll('.hd-node .n, .hd-hero b, .hd-name').forEach(n => {
    if (n.scrollHeight > n.clientHeight + 1 || n.scrollWidth > n.clientWidth + 1) bad.push('clip:' + n.textContent); });
  T.querySelectorAll('.hd-node, .hd-ms, .hd-hero, .hd-knot').forEach(n => { const r = n.getBoundingClientRect();
    if (r.right > tr.right + 1 || r.left < tr.left - 1) bad.push('xover:' + n.textContent.slice(0, 24)); });
  if (hd.scrollWidth > hd.clientWidth + 1) bad.push('hd-xscroll');
  const html = hd.innerHTML, leak = window.__sealed.filter(id => new RegExp('(^|[^a-z0-9_])' + id + '($|[^a-z0-9_])').test(html));
  hd.querySelectorAll('*').forEach(e => { if (!e.children.length && window.__sealedNames.has(e.textContent.trim())) leak.push('name:' + e.textContent); });
  return {n: T.querySelectorAll('.hd-node, .hd-ms, .hd-hero').length, bad, leak, text: hd.innerText,
          sel: T.querySelectorAll('.sel').length, over: T.scrollHeight - T.clientHeight};
}"""


# ------------------------------------------------------------------------------------------------ L1 穷举
@pytest.mark.parametrize("kind", ["fresh", "medium", "full"])
@pytest.mark.parametrize("w,h", [(960, 680), (1440, 900)])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_every_title_renders_clean(env, kind, w, h, lang):
    save = Save(kind)
    P = open_page(env, save, w=w, h=h, lang=lang)
    probs = []
    for tid in FC.IDS:
        show(P, tid)
        m = P.js(INSPECT)
        want = expect_nodes(save.route(tid))
        if m["n"] != want:
            probs.append((tid, "nodes", m["n"], want))
        if m["bad"]:
            probs.append((tid, m["bad"]))
        if m["leak"]:
            probs.append((tid, "leak", m["leak"]))
        if TF.RAW.search(m["text"]):
            probs.append((tid, "raw", TF.RAW.findall(m["text"])[:3]))
        if m["sel"] > 1:
            probs.append((tid, "sel", m["sel"]))
        assert not P.errs, (tid, P.errs)
    assert not probs, probs[:12]
    P.close()


def test_long_chain_fits_at_960_en(env):
    """PM：画法 C 的英文 960 截图按「永恒」那条 7 档链；最底一档写全名、整条链在树区里放得下（不靠滚动）。"""
    save = Save("medium")
    P = open_page(env, save, w=960, h=680, lang="en")
    show(P, "hf_eternal")
    m = P.js(INSPECT)
    assert m["over"] <= 2 and not m["bad"], m
    base = P.js("() => [...document.querySelectorAll('.hd-node.base .n')].map(e => e.textContent)")
    assert "Warm-Up" in base
    assert P.js("() => [...document.querySelectorAll('.hd-ms')].every(b => b.getBoundingClientRect().height >= 28 && b.dataset.tip)")
    P.close()


# ------------------------------------------------------------------------------------------------ 试穿的每种离开方式
FRAME = "() => [TFRAME._S.job ? TFRAME._S.job.restId : TFRAME._S.rest, FAME._F.view.equipped || '', FAME._F.tryId || '']"


def _enter_try(P, tid):
    show(P, tid)
    if P.js("id => FAME._x.cat(id).owned", tid):                                          # 已拥有：不试穿，外框一直是装备着的
        P.p.wait_for_timeout(450)
        assert P.js("() => [TFRAME._S.rest, FAME._F.view.equipped || '', FAME._F.tryId]") == [P.js("() => FAME._F.view.equipped || ''")] * 2 + [""]
        return
    P.p.wait_for_function("id => TFRAME._S.rest === id", arg=tid, timeout=3000)          # 300ms 防抖后外框换成试穿的


@pytest.mark.parametrize("how", ["back", "esc", "nav", "ach", "equip_this", "unequip", "refresh", "close_drawer", "pager_owned", "dialog_esc"])
def test_try_on_reverts_on_every_exit(env, how):
    save = Save("full")
    P = open_page(env, save, w=1280, h=800)
    eq = save.equipped
    tid = next(t for t in FC.IDS if t != eq and FC.BY_ID[t]["req"] and t not in save.owned)   # 试穿只给没买的
    if how == "equip_this":
        tid = next(t for t in FC.IDS if t != eq and t in save.owned)
    if how == "dialog_esc":                        # 买的确认框开着：Esc 先关框（详情还在、试穿还在），再 Esc 才离开
        tid = next(c["id"] for c in save.view()["catalog"] if c["unlocked"] and not c["owned"] and c["price"] <= save.balance)
    _enter_try(P, tid)
    if how == "back":
        P.js("() => document.querySelector('.hd-back').click()")
    elif how == "esc":
        P.p.keyboard.press("Escape")
    elif how == "nav":
        P.js("() => NAV.go('music')")
    elif how == "ach":                             # 去针织成就：详情留着（好回来），外框先还原；回来再换上试穿的
        P.js("() => document.querySelector('.hd-det .hd-go, .hd-hero .hd-go').click()")
        P.p.wait_for_function("() => window.SW && SW.isOpen()")
        P.p.wait_for_function(f"() => {{ const f = ({FRAME})(); return f[0] === f[1] && !f[2]; }}", timeout=3000)
        P.js("() => document.querySelector('.sw-ret').click()")
        P.p.wait_for_function("id => !SW.isOpen() && TFRAME._S.rest === id", arg=tid, timeout=3000)
        P.p.keyboard.press("Escape")
    elif how == "equip_this":                     # 在详情里穿上「这个」：装备变了，外框跟着装备走（不是试穿留下的）
        save.armed["equip"] = 1
        P.js("() => document.querySelector('.hd-main').click()")
        P.p.wait_for_function("id => FAME._F.view.equipped === id", arg=tid)
        P.js("() => document.querySelector('.hd-back').click()")
        eq = tid
    elif how == "unequip":                        # 看的是正装备着的那个，点「取下」：装备清空，离开后外框也是空的
        P.js("() => document.querySelector('.hd-back').click()")
        P.p.wait_for_function("() => !FDET._S.id")
        assert eq
        _enter_try(P, eq)
        save.armed["equip"] = 1
        P.js("() => document.querySelector('.hd-main').click()")
        P.p.wait_for_function("() => !FAME._F.view.equipped")
        P.js("() => document.querySelector('.hd-back').click()")
        eq = ""
    elif how == "dialog_esc":
        P.js("() => document.querySelector('.hd-main').click()")
        P.p.wait_for_function("() => document.querySelector('.fm-dlg')")
        P.p.keyboard.press("Escape")
        P.p.wait_for_function("() => !document.querySelector('.fm-dlg')")
        assert P.js("() => FDET.isOpen() && TFRAME._S.rest") == tid
        P.p.keyboard.press("Escape")
    elif how == "refresh":                        # fame_view 刷新：试穿的外框留着（setView 认 tryId），装备没被改
        P.js("() => FAME.load()")
        P.p.wait_for_function("() => !FAME._F.loading")
        P.p.wait_for_timeout(100)
        assert P.js("() => [FDET.isOpen(), TFRAME._S.rest, FAME._F.view.equipped || '']") == [True, tid, eq]
        P.js("() => document.querySelector('.hd-back').click()")
    elif how == "close_drawer":
        P.js("() => FAME.closeDrawer()")
    elif how == "pager_owned":                     # 翻到下一个称号再返回：也是试穿，不落成装备
        P.p.keyboard.press("ArrowRight")
        P.p.wait_for_timeout(500)
        P.js("() => document.querySelector('.hd-back').click()")
    P.p.wait_for_function("() => !FDET._S.id", timeout=3000)
    P.p.wait_for_function(f"() => {{ const f = ({FRAME})(); return f[0] === f[1] && !f[2]; }}", timeout=3000)
    assert P.js(FRAME)[1] == eq and save.equipped == eq
    assert not save.bad, save.bad
    P.close()


# ------------------------------------------------------------------------------------------------ L3 随机
ACTIONS = [("open_card", 8), ("open_any", 6), ("next", 14), ("prev", 8), ("tab", 8), ("mvp", 4), ("main", 9), ("node", 8),
           ("ach", 5), ("tl", 2), ("esc", 6), ("back", 5), ("resize", 3), ("theme", 2), ("lang", 2), ("nav", 2), ("close", 3), ("refresh", 2)]


def test_random_walk_invariants(env):
    rnd = random.Random(20261221)
    save = Save("medium")
    start = save.balance
    P = open_page(env, save, w=1280, h=800)
    names, weights = zip(*ACTIONS)
    log = []
    for step in range(RANDOM_STEPS):
        act = rnd.choices(names, weights)[0]
        log.append(act)
        is_open = P.js("() => FDET.isOpen()")
        if act == "open_card":
            n = P.js("() => document.querySelectorAll('.fm-dw:not([hidden]) .fm-panel .fm-card .fm-open').length")
            if n and not is_open:
                P.js("i => document.querySelectorAll('.fm-panel .fm-card .fm-open')[i].click()", rnd.randrange(n))
            else:
                P.js("id => FAME.showDetail(id)", rnd.choice(FC.IDS))
        elif act == "open_any":
            P.js("id => FAME.showDetail(id)", rnd.choice(FC.IDS))
        elif act in ("next", "prev") and is_open:
            P.p.keyboard.press("ArrowRight" if act == "next" else "ArrowLeft")
        elif act == "tab" and is_open:
            P.js("t => { const b = document.querySelector(`.hd-seg [data-tab=${t}]`); b && b.click(); }", rnd.choice(["look", "report"]))
        elif act == "mvp" and is_open:
            P.js("() => { const b = document.querySelector('.hd-chip:not(.on)'); b && b.click(); }")
        elif act == "main" and is_open:
            kind = P.js("""() => { const b = document.querySelector('.hd-main'); if (!b || b.getAttribute('aria-disabled') === 'true') return '';
                                    const c = FAME._x.cat(FDET._S.id); return c.owned ? 'equip' : 'buy'; }""")
            if kind == "equip":
                save.armed["equip"] = 1
                P.js("() => document.querySelector('.hd-main').click()")
            elif kind == "buy":
                P.js("() => document.querySelector('.hd-main').click()")
                P.p.wait_for_timeout(30)
                if rnd.random() < 0.8:
                    save.armed["buy"] = 1
                    P.js("() => { const g = document.querySelector('.fm-dlg .btn.fill, .fm-dlg [data-go]'); g && g.click(); }")
                    P.p.wait_for_timeout(60)
                    save.armed["buy"] = 0
                else:
                    P.p.keyboard.press("Escape")
        elif act == "node" and is_open:
            P.js("r => { const b = [...document.querySelectorAll('.hd-canvas .hd-node, .hd-canvas .hd-ms')]; if (b.length) b[Math.floor(r * b.length)].click(); }", rnd.random())
        elif act == "ach" and is_open:
            if P.js("() => { const b = document.querySelector('.hd-det:not([hidden]) .hd-go, .hd-hero .hd-go'); if (!b) return false; b.click(); return true; }"):
                P.p.wait_for_timeout(60)
                if rnd.random() < 0.6:
                    P.js("() => { const b = document.querySelector('.sw-ret'); b && b.click(); }")
                else:
                    P.p.keyboard.press("Escape")
        elif act == "tl" and is_open:
            P.js("() => { const b = document.querySelector('.hd-det .hd-tl'); b && b.click(); }")
        elif act == "esc":
            P.p.keyboard.press("Escape")
        elif act == "back" and is_open:
            P.js("() => document.querySelector('.hd-back').click()")
        elif act == "resize":
            w, h = rnd.choice([(960, 680), (1280, 800), (1440, 900)])
            P.p.set_viewport_size({"width": w, "height": h})
        elif act == "theme":
            P.js("t => { if (t) document.documentElement.dataset.theme = t; else delete document.documentElement.dataset.theme; }", rnd.choice(["", "ink", "blue-white"]))
        elif act == "lang":
            P.js("l => { LANG = l; applyI18n(); }", rnd.choice(["zh", "en"]))
        elif act == "nav":
            P.js("() => NAV.go(NAV.page === 'party' ? 'music' : 'party')")
            if rnd.random() < 0.7:
                P.js("() => NAV.go('party')")
        elif act == "close":
            P.js("() => FAME.closeDrawer()")
        elif act == "refresh":
            P.js("() => FAME.load()")
        P.p.wait_for_timeout(15)
        # ① 详情关着、没有演出：外框 = 装备
        st = P.js("""() => ({open: FDET.isOpen() || !!FDET._S.id, f: [TFRAME._S.job ? TFRAME._S.job.restId : TFRAME._S.rest, (FAME._F.view || {}).equipped || '', FAME._F.tryId || ''],
                             leak: (() => { const h = (document.querySelector('.fm-dw') || {}).innerHTML || ''; return window.__sealed.filter(id => new RegExp('(^|[^a-z0-9_])' + id + '($|[^a-z0-9_])').test(h)); })()})""")
        if not st["open"]:
            P.p.wait_for_function(f"() => FDET.isOpen() || (() => {{ const f = ({FRAME})(); return f[0] === f[1] && !f[2]; }})()", timeout=3000)
        assert not st["leak"], (step, act, st["leak"])
        assert not save.bad, (step, act, save.bad, log[-8:])
        assert not P.errs, (step, act, P.errs, log[-8:])
    P.p.wait_for_timeout(400)
    # ② ③：界面上的余额 = 起始 − 买成功的价钱；装备 = 后端的
    v = P.js("() => [FAME._F.view.balance, FAME._F.view.equipped || '', FAME._F.view.catalog.filter(c => c.owned).length]")
    assert v[0] == save.balance and v[1] == save.equipped and v[2] == len(save.owned), (v, save.balance, save.equipped)
    assert save.buys == 0 or save.balance < start
    body = P.js("() => document.body.innerHTML")
    assert not [i for i in save.sealed_ids if re.search(r"(^|[^a-z0-9_])" + re.escape(i) + r"($|[^a-z0-9_])", body)]
    kinds = {a for a in log}
    assert {"next", "main", "ach", "resize", "lang"} <= kinds
    assert save.buys >= 1 and save.equips >= 1, (save.buys, save.equips)        # 真的走到了买和穿
    P.close()


# ------------------------------------------------------------------------------------------------ L4 浸泡 + 防抖
def test_soak_rapid_paging_no_growth_and_debounced(env):
    save = Save("medium")
    P = open_page(env, save, w=1280, h=800, motion="full")
    show(P, FC.IDS[0])
    P.js("() => document.querySelector('.hd-seg [data-tab=report]').click()")
    P.p.wait_for_timeout(800)
    P.js("() => { window.__rest = 0; const r = TFRAME.rest; TFRAME.rest = id => { window.__rest++; return r(id); }; }")
    P.js("() => { gc(); gc(); }")
    base = P.js("() => ({dom: document.getElementsByTagName('*').length, an: document.getAnimations().length, heap: performance.memory ? performance.memory.usedJSHeapSize : 0})")
    calls0 = len([c for c in P.calls if c[0] == "fame_report_preview"])
    for i in range(SOAK_STEPS):
        P.p.keyboard.press("ArrowRight" if (i // 37) % 2 == 0 else "ArrowLeft")
    quiet(P.p, 1500, "连按停下后等预览防抖过去，再数一共画了几次（上限，不要求至少一次）")
    n_prev = len([c for c in P.calls if c[0] == "fame_report_preview"]) - calls0
    print("soak", SOAK_STEPS, "presses → previews", n_prev, "rest", P.js("() => window.__rest"))
    assert n_prev <= 3, n_prev                                                                                   # 只画最后停下的
    assert P.js("() => window.__rest") <= 3                                                                     # 外框也只换最后那一次
    assert P.js("() => typeof window.gc === 'function'"), "浏览器没带 --expose-gc，堆的测量不可信"
    P.js("() => { gc(); gc(); }")
    end = P.js("() => ({dom: document.getElementsByTagName('*').length, an: document.getAnimations().length, heap: performance.memory ? performance.memory.usedJSHeapSize : 0})")
    print("soak heap", base["heap"], "→", end["heap"], "Δ", end["heap"] - base["heap"])
    assert end["dom"] <= base["dom"] * 1.1 + 50, (base, end)
    assert end["an"] <= base["an"] + 4, (base, end)
    if base["heap"]:
        assert end["heap"] <= base["heap"] + 3_000_000, (base, end)                                            # 1,000 次翻页后堆涨不过 3 MB
    assert P.js("() => FDET._S.rep.size") <= 12
    P.close()


def test_report_cache_capped_frontend(env):
    save = Save("full")
    P = open_page(env, save, w=1280, h=800)
    show(P, FC.IDS[0])
    P.js("() => document.querySelector('.hd-seg [data-tab=report]').click()")
    for i in range(30):
        P.p.keyboard.press("ArrowRight")
        P.p.wait_for_timeout(380)
    P.p.wait_for_timeout(400)
    assert P.js("() => FDET._S.rep.size") == 12
    P.close()


# ------------------------------------------------------------------------------------------------ L5 故障
@pytest.mark.parametrize("fault", ["error", "hang", "unknown"])
def test_route_faults_degrade(env, fault):
    save = Save("medium")
    tid = "hf_eternal"
    stub = {"error": lambda a: {"ok": False, "error": "net"}, "hang": lambda a: None,
            "unknown": lambda a: {"ok": False, "error": "unknown"}}[fault]
    P = open_page(env, save, w=1280, h=800, fame_route=stub)
    P.js("id => FAME.showDetail(id)", tid)
    P.p.wait_for_function("id => FDET.isOpen() && FDET._S.id === id", arg=tid)
    P.p.wait_for_timeout(600)
    m = P.js("() => ({retry: !!document.querySelector('.hd-tree .btn'), busy: document.querySelector('.hd-tree').getAttribute('aria-busy'), txt: document.querySelector('.hd-tree').innerText, act: !!document.querySelector('.hd-main'), card: !!document.querySelector('.hd-try .pt-mem')})")
    assert m["act"] and m["card"], m                     # 左半边（价格、按钮、试穿）不受影响
    if fault == "hang":                                   # 等着：树区是骨架（aria-busy），8 s 还没回来 → 出错态 + 重试
        assert not m["retry"] and m["txt"].strip() == "" and m["busy"] == "true", m
        assert P.js("() => document.querySelector('.hd-tree').classList.contains('wait')")
        P.p.wait_for_function("() => document.querySelector('.hd-tree .btn')", timeout=12000)
        assert P.js("() => document.querySelector('.hd-tree').getAttribute('aria-busy')") == "false"
    else:
        assert m["retry"] and m["txt"].strip(), m
        P.stub["fame_route"] = save.stubs()["fame_route"]
        P.js("() => document.querySelector('.hd-tree .btn').click()")
        P.p.wait_for_function("() => document.querySelector('.hd-canvas .hd-node')")
    P.p.keyboard.press("ArrowRight")                       # 翻页、返回照常
    P.p.wait_for_timeout(400)
    P.js("() => document.querySelector('.hd-back').click()")
    P.p.wait_for_function("() => !FDET._S.id")
    assert not save.bad
    P.close()


def test_route_display_invariants(env):
    """PM 复审 r2：扣子 / 节点上「已达成」和进度自洽；默认的底部详情只指向目标称号还缺的条件（不指向前置各档）；
    条件全满足、没买时底部写「可以买下了」。遍历中等存档的全部称号。"""
    save = Save("medium")
    P = open_page(env, save, w=1280, h=800)
    bad, ready_seen, todo_seen = [], 0, 0
    for tid in FC.IDS:
        show(P, tid)
        P.p.wait_for_timeout(60)
        r = P.js("""() => { const S = FDET._S, it = S.items[S.sel] || {}, cols = (S.route && S.route.cols) || [];
            const all = cols.length && cols.every(c => c.got), det = document.querySelector('.hd-det');
            const ms = [...document.querySelectorAll('.hd-canvas .hd-ms')].map(b => [b.classList.contains('got'), b.querySelector('.n').textContent.startsWith('✓')]);
            return {step: !!it.step, selGot: !!(it.c && it.c.got), all, owned: S.owned, ready: !!document.querySelector('.hd-r .hd-ready'), free: cols.some(c => c.kind === 'free'),
                    ms, nn: [...document.querySelectorAll('.hd-canvas .hd-node .pg, .hd-canvas .hd-node .prog')].map(e => e.textContent)}; }""")
        if r["step"]:
            bad.append((tid, "默认指向了前置档"))
        if not r["all"] and r["selGot"]:
            bad.append((tid, "还有缺的条件，默认却指向已达成的"))
        if r["ready"] != (r["all"] and not r["owned"] and not r["free"]):
            bad.append((tid, "「可以买下了」提示不对", r["all"], r["owned"], r["ready"]))
        for got, mark in r["ms"]:
            if got != mark:
                bad.append((tid, "扣子达成标记不一致"))
        ready_seen += r["ready"]
        todo_seen += not r["all"]
    assert not bad, bad[:8]
    assert ready_seen and todo_seen, (ready_seen, todo_seen)         # 两种情况都真的覆盖到了
    P.close()


def test_settle_state_display_only(env):
    """PM 复审 r3：计数器到门槛、成就还没发 = 「待结算」。显示「已满 · …」，不打 ✓、不算进已完成，也不能买（购买判据不变）。"""
    save = Save("medium")
    pick = None
    for tid in FC.IDS:
        if tid in save.owned or FC.BY_ID[tid]["free"]:
            continue
        r = FM.route(tid, save.ctx, save.owned)
        c = next((c for c in r["cols"] if c["kind"] == "line" and not c["got"] and not c["target"]["hidden"]), None)
        e = c and next((x for x in ENTS if x["id"] == c["target"]["id"]), None)
        if e and e.get("counter") and e.get("scope") != "champ" and len(r["cols"]) == 1:
            pick = (tid, e)
            break
    assert pick, "中等存档里找不到单条件、计数类、没达成的称号"
    tid, e = pick
    save.ctx.st["counters"][e["counter"]] = e["need"]                        # 计数器到门槛，但成就不发
    save.ctx = FM.AchCtx(CAT, save.ctx.st)
    assert not FM.is_unlocked(tid, save.ctx)
    P = open_page(env, save, w=1280, h=800, lang="zh")
    show(P, tid)
    P.p.wait_for_timeout(200)
    got = P.js("""() => ({hero: (document.querySelector('.hd-hero .st') || {}).textContent || '',
        head: document.querySelector('.hd-r .hd-rh, .hd-r h3, .hd-r header') ? document.querySelector('.hd-r .hd-rh, .hd-r h3, .hd-r header').textContent : '',
        buy: !!document.querySelector('.hd-act .hd-main:not([disabled])'), ready: !!document.querySelector('.hd-r .hd-ready')})""")
    assert "已满" in got["hero"] and "✓" not in got["hero"], got
    assert not got["ready"], got
    assert P.js("() => document.querySelector('.hd-act').textContent").find("还差") >= 0
    P.close()


def test_report_cache_keyed_by_layout(env):
    """改了战报版式（横 / 竖）再回来：不能命中旧版式的缓存，要重新请求；换回原版式再命中缓存。"""
    save = Save("medium")
    P = open_page(env, save, w=1280, h=800,
                  fame_report_preview=lambda a: {"ok": True, "data": {"png": PNG, "skin": False,
                                                                       "layout": (globals().get("_LAY") or "wide")}})
    lay = lambda v: P.js("(v) => { window.SET = window.SET || {}; SET.general = SET.general || {}; SET.general.discord_card_layout = v; }", v)
    n = lambda: len([c for c in P.calls if c[0] == "fame_report_preview"])
    lay("wide")
    show(P, "hf_eternal")
    P.js("() => document.querySelector('.hd-seg [data-tab=report]').click()")
    P.p.wait_for_function("() => document.querySelector('.hd-stage img')")
    a = n()
    tab = lambda: (P.js("() => document.querySelector('.hd-seg [data-tab=look]').click()"),
                   P.js("() => document.querySelector('.hd-seg [data-tab=report]').click()"),
                   P.p.wait_for_function("() => document.querySelector('.hd-stage img')"), P.p.wait_for_timeout(500))
    tab()
    assert n() == a                                       # 同版式：命中缓存
    globals()["_LAY"] = "tall"; lay("tall")
    tab()
    assert n() == a + 1                                   # 换成竖版：重新请求
    assert P.js("() => [...FDET._S.rep.keys()].some(k => k.endsWith('|tall')) && [...FDET._S.rep.keys()].some(k => k.endsWith('|wide'))")
    globals()["_LAY"] = "wide"; lay("wide")
    tab()
    assert n() == a + 1                                   # 换回横版：命中横版缓存
    P.close()


@pytest.mark.parametrize("fault", ["error", "hang", "badpng"])
def test_report_faults_degrade(env, fault):
    save = Save("medium")
    stub = {"error": lambda a: {"ok": False, "error": "render"}, "hang": lambda a: None,
            "badpng": lambda a: {"ok": True, "data": {"png": "data:image/png;base64,AAAA", "skin": False}}}[fault]
    P = open_page(env, save, w=1280, h=800, fame_report_preview=stub)
    show(P, "hf_eternal")
    P.js("() => document.querySelector('.hd-seg [data-tab=report]').click()")
    P.p.wait_for_timeout(1200)
    m = P.js("() => { const s = document.querySelector('.hd-stage'); return {skel: s.classList.contains('skel'), err: s.classList.contains('err'), busy: s.getAttribute('aria-busy'), retry: !!s.querySelector('.btn')}; }")
    if fault == "hang":
        assert m["skel"] and m["busy"] == "true" and not m["retry"], m
    else:
        assert m["err"] and m["retry"] and not m["skel"] and m["busy"] == "false", m
        P.stub["fame_report_preview"] = lambda a: {"ok": True, "data": {"png": PNG, "skin": False}}
        P.js("() => document.querySelector('.hd-stage .btn').click()")
        P.p.wait_for_function("() => document.querySelector('.hd-stage img')")
    P.js("() => document.querySelector('.hd-seg [data-tab=look]').click()")      # 切回外观 / 翻页不受影响
    P.p.keyboard.press("ArrowRight")
    P.p.wait_for_timeout(400)
    P.js("() => document.querySelector('.hd-back').click()")
    P.p.wait_for_function("() => !FDET._S.id")
    P.close()


# ------------------------------------------------------------------------------------------------ 窗口缩放 / 换语言 / 其它语言
def test_resize_relayouts_tree(env):
    """1440 打开再缩到 960：树按新宽度重排（审查 r1 必改 1），选中项不变。"""
    save = Save("full")
    P = open_page(env, save, w=1440, h=900, lang="en")
    for tid in ("hf_loom", "hf_eternal", "hf_quartet"):
        show(P, tid)
        sel = P.js("() => FDET._S.sel")
        for w, h in ((960, 680), (1280, 800), (960, 680), (1440, 900)):
            P.p.set_viewport_size({"width": w, "height": h})
            P.p.wait_for_function("() => Math.abs(FDET._S.tw - document.querySelector('.hd-tree').clientWidth) <= 1", timeout=3000)
            P.p.wait_for_timeout(50)
            m = P.js(INSPECT)
            assert not m["bad"] and m["n"] == expect_nodes(save.route(tid)), (tid, w, m["bad"])
            assert P.js("() => FDET._S.sel") == sel
    P.close()


def test_language_switch_rebuilds_whole_page(env):
    save = Save("medium")
    P = open_page(env, save, w=1280, h=800, lang="zh")
    show(P, "hf_eternal")
    P.js("() => document.querySelector('.hd-seg [data-tab=report]').click()")
    P.js("() => { LANG = 'en'; applyI18n(); }")
    P.p.wait_for_function("() => document.querySelector('.hd-name').textContent === 'Eternal'")
    txt = P.js("() => document.querySelector('.fm-panel > .hd').innerText")
    assert not re.search(r"[\u4e00-\u9fff]", txt), txt[:300]
    assert P.js("() => document.querySelector('.hd-seg [aria-pressed=true]').dataset.tab") == "report"     # 页签保留
    P.p.wait_for_function("() => document.querySelector('.hd-stage img')")
    assert any(c[0] == "fame_report_preview" and c[1].get("lang") == "en" for c in P.calls)
    P.close()


@pytest.mark.parametrize("lang", ["es", "ja", "ko"])
def test_other_languages_render(env, lang):
    save = Save("medium")
    P = open_page(env, save, w=960, h=680, lang=lang)
    for tid in ("hf_eternal", "hf_quartet", "hf_shears", "hf_thimble", "hf_crowned", "hf_little_seamstress", "hf_spindle", "hf_sharkskin"):
        show(P, tid)
        m = P.js(INSPECT)
        assert not m["bad"] and not TF.RAW.search(m["text"]), (tid, m["bad"], TF.RAW.findall(m["text"])[:3])
        labels = P.js("() => [...document.querySelectorAll('.hd-canvas [aria-label]')].map(e => e.getAttribute('aria-label'))")
        if lang != "ja":
            assert not [x for x in labels if "，" in x], labels[:4]                  # 读屏分隔跟语言走
    P.close()


def test_focus_never_lost(env):
    """打开方式 × 离开方式：焦点总落在看得见、没被 inert 的控件上（测试员 r1：showDetail 打开后 Esc 焦点掉到 body）。"""
    save = Save("full")
    P = open_page(env, save, w=1280, h=800)
    FOCUS = "() => { const a = document.activeElement; return !!a && a !== document.body && !a.closest('[inert]') && a.getClientRects().length > 0; }"
    show(P, "hf_eternal")
    # 树重画（fame_view 刷新、改窗口大小）时，键盘焦点留在原来那个节点上（审查 r2 S1）
    key = P.js("() => { const n = document.querySelectorAll('.hd-canvas .hd-ms')[1]; n.focus(); return n.dataset.key; }")
    P.js("() => FAME.load()")
    P.p.wait_for_function("() => !FAME._F.loading")
    P.p.wait_for_timeout(150)
    assert P.js("() => document.activeElement.dataset.key") == key
    P.p.set_viewport_size({"width": 960, "height": 680})
    P.p.wait_for_function("() => Math.abs(FDET._S.tw - document.querySelector('.hd-tree').clientWidth) <= 1", timeout=3000)
    assert P.js("() => document.activeElement.dataset.key") == key
    P.p.set_viewport_size({"width": 1280, "height": 800})
    P.p.keyboard.press("Escape")
    P.p.wait_for_function("() => !FDET._S.id")
    assert P.js(FOCUS)
    show(P, "hf_couture")
    found = P.js("""() => { for (const n of document.querySelectorAll('.hd-canvas .hd-node, .hd-canvas .hd-ms')) { n.click(); if (document.querySelector('.hd-det .hd-tl')) return true; } return false; }""")
    assert found                                                                          # 「再往上一档是某称号的条件」的称号名链接
    P.js("() => document.querySelector('.hd-det .hd-tl').click()")
    P.p.wait_for_function("() => FDET._S.route && FDET._S.id !== 'hf_couture'")
    assert P.js(FOCUS) and P.js("() => document.activeElement.classList.contains('hd-back')")
    assert P.js("() => !document.querySelector('.hd-pager').hidden && FDET._S.ids.length > 1")   # 列表外的称号插进翻页序列，不丢 ←/→
    P.p.keyboard.press("ArrowRight")
    P.p.wait_for_timeout(100)
    cur = P.js("() => FDET._S.id")
    P.p.keyboard.press("Escape")
    P.p.wait_for_function("() => !FDET._S.id")
    assert P.js(FOCUS)
    assert P.js("id => document.activeElement.closest('.fm-card') ? document.activeElement.closest('.fm-card').dataset.id === id : true", cur)
    P.close()


def test_language_switch_while_route_hangs(env):
    """路线还在加载时换语言：新搭的树区照样是骨架，8 s 后出错态 + 重试（审查 r2 S2）。"""
    save = Save("medium")
    P = open_page(env, save, w=1280, h=800, fame_route=lambda a: None)
    P.js("id => FAME.showDetail(id)", "hf_eternal")
    P.p.wait_for_function("() => FDET.isOpen() && document.querySelector('.hd-tree.wait')")
    P.js("() => { LANG = 'en'; applyI18n(); }")
    P.p.wait_for_function("() => document.querySelector('.hd-name').textContent === 'Eternal'")
    assert P.js("() => document.querySelector('.hd-tree').getAttribute('aria-busy')") == "true"
    P.p.wait_for_function("() => document.querySelector('.hd-tree .btn')", timeout=12000)
    P.close()


# ------------------------------------------------------------------------------------------------ 列表顺序（George 2026-12-21）
SIDE_ORDER = """() => { document.querySelectorAll('.fm-dw .fm-side .fm-sgh[data-fold]').forEach(b => FAME._F.sideOpen.add(b.dataset.fold));
  FAME._F.sideShut.clear(); FAME.load && null; return null; }"""
SIDE_IDS = "() => [...document.querySelectorAll('.fm-dw .fm-side .fm-mli')].map(li => li.dataset.id)"
GRID_ORDER = "() => [...document.querySelectorAll('.fm-dw .fm-grid .fm-card')].map(c => c.dataset.id)"


def test_list_order_stable_across_equip_unequip_and_unlock(env):
    """穿上、脱下、解锁新称号前后，「我的称号」和衣橱各分段的顺序完全一致（新解锁的那个按目录位置插进去，别的不动）。"""
    save = Save("medium")
    P = open_page(env, save, w=1440, h=900)
    P.js("() => FAME.openDrawer('buy')")
    P.p.wait_for_function("() => document.querySelectorAll('.fm-dw .fm-side .fm-mli').length")

    def side():                                   # 折叠的档全部展开后再读（折叠开合跟着装备走，不算顺序变化）
        P.js(SIDE_ORDER)
        P.js("() => FAME.load()")
        P.p.wait_for_function("() => !FAME._F.loading")
        P.p.wait_for_timeout(80)
        return P.js(SIDE_IDS)
    side0 = side()
    pos = {t: i for i, t in enumerate(FC.IDS)}
    assert len(side0) > 5
    for g in P.js("() => [...document.querySelectorAll('.fm-dw .fm-side .fm-mrow')].map(u => [...u.children].map(li => li.dataset.id))"):
        assert g == sorted(g, key=pos.get), g                                                # 档内 = 目录顺序
    for tid in (side0[-1], side0[len(side0) // 2], ""):
        save.armed["equip"] = 1
        if tid:
            P.js("id => document.querySelector(`.fm-side .fm-mli[data-id=${id}] .fm-eqb`).click()", tid)
        else:
            P.js("() => document.querySelector('.fm-side .fm-mli.eq .fm-eqb').click()")       # 脱下
        P.p.wait_for_function("id => (FAME._F.view.equipped || '') === id", arg=tid)
        assert side() == side0, tid
    grid0 = {}
    for seg in ("buy", "locked"):
        P.js("s => { FAME.setMode('page', {instant: true}); FAME._x.setSeg(s); }", seg)
        grid0[seg] = P.js(GRID_ORDER)
    # 解锁一个新称号（后端多给一份成就 → fame_view 刷新）：它带线结，但别的卡顺序不变
    cat0 = save.view()["catalog"]
    buyable = [c["id"] for c in cat0 if c["unlocked"] and not c["owned"]]
    tier = lambda i: FC.BY_ID[i].get("tier")
    # 挑一个解锁后会落进「可购买」、而且同档前面已经有可购买的称号的：「新」要是上浮，一定看得出来
    newly = next(c["id"] for c in reversed(cat0) if not c["owned"] and not c["unlocked"]
                 and all(FC.parse(x)["kind"] in ("ach", "any") for x in FC.BY_ID[c["id"]]["req"])
                 and any(tier(b) == tier(c["id"]) and FC.IDS.index(b) < FC.IDS.index(c["id"]) for b in buyable))
    for cond in FC.BY_ID[newly]["req"]:
        q = FC.parse(cond)
        for it in (q["items"] if q["kind"] == "any" else [q]):
            if it.get("kind") == "ach":
                save.ctx.st["ach"][it["id"]] = {"t": 2, "game": 1}
    save.ctx.got = A.got_of(save.ctx.st)
    save.ctx._counts = None
    P.js("() => FAME.load()")
    P.p.wait_for_function("() => !FAME._F.loading")
    P.p.wait_for_timeout(100)
    assert P.js("id => FAME._x.cat(id).unlocked", newly)
    for seg in ("buy", "locked"):
        P.js("s => FAME._x.setSeg(s)", seg)
        now = P.js(GRID_ORDER)
        assert [x for x in now if x != newly] == [x for x in grid0[seg] if x != newly], seg
        if newly in now:                          # 新解锁的不上浮：在本档里和同 rank 的邻居按目录顺序排
            grp = P.js("id => [...document.querySelector(`.fm-grid .fm-card[data-id=${id}]`).closest('.fm-cards').children].map(c => c.dataset.id)", newly)
            rk = P.js("ids => ids.map(i => { const x = FAME._x.cat(i), v = FAME._F.view; return x.owned ? 2 : x.price <= v.balance ? 3 : 4; })", grp)
            want = [i for _, _, i in sorted(zip(rk, [list(FC.IDS).index(i) for i in grp], grp))]
            assert grp == want, (seg, grp, want)                              # 「新」不上浮：本档 = (能否买得起, 目录顺序)
            assert P.js("id => !!document.querySelector(`.fm-grid .fm-card[data-id=${id}] .fm-knot, .fm-grid .fm-card[data-id=${id}][data-new]`)", newly)   # 但有线结
    P.close()


# ------------------------------------------------------------------------------------------------ 搜索框（George 2026-12-21）
COUNT = "() => [...document.querySelectorAll('.fm-dw .fm-seg [data-seg] small')].reduce((a, s) => a + +s.textContent.replace(/\\D/g, ''), 0)"


def _page(P, seg="buy"):
    P.js("s => { FAME.openDrawer(s); FAME.setMode('page', {instant: true}); }", seg)
    P.p.wait_for_function("() => document.querySelector('.fm-dw .fm-panel:not([hidden]) .fm-grid')")


def test_search_filters_debounced_ime_safe_and_esc_clears(env):
    save = Save("medium")
    P = open_page(env, save, w=1280, h=800, lang="zh")
    _page(P)
    q = P.p.locator(".fm-qs[data-q=page] input")
    assert P.js(COUNT) == len(FC.IDS)                                                    # 空搜索 = 105 个全在
    # 输入法拼字中：不过滤
    q.focus()
    P.js("() => { const i = document.querySelector('.fm-qs[data-q=page] input'); i.dispatchEvent(new CompositionEvent('compositionstart')); i.value = 'yong'; i.dispatchEvent(new InputEvent('input', {isComposing: true})); }")
    P.p.wait_for_timeout(300)
    assert P.js("() => FAME._F.q") == "" and P.js(COUNT) == len(FC.IDS)
    P.js("() => { const i = document.querySelector('.fm-qs[data-q=page] input'); i.value = '永恒'; i.dispatchEvent(new CompositionEvent('compositionend', {data: '永恒'})); }")
    P.p.wait_for_function("() => FAME._F.q === '永恒'")
    assert P.js(COUNT) >= 1 and P.js("() => document.activeElement.dataset.q") == "page"       # 列表重画不打断输入框
    # 防抖：连打几个字只过滤一次
    q.fill("")
    P.p.wait_for_function("() => FAME._F.q === ''")
    n0 = len([c for c in P.calls if c[0] == "fame_view"])
    P.js("() => { window.__n = 0; const g = () => { window.__n++; }; new MutationObserver(g).observe(document.querySelector('.fm-main'), {childList: true}); }")
    q.press_sequentially("Eternal", delay=20)
    P.p.wait_for_function("() => FAME._F.q === 'eternal'")
    quiet(P.p, 200, "过滤防抖之后：重画次数有上限、不该请求 fame_view")
    assert P.js("() => window.__n") <= 2                                                     # 7 个键只重画 1 次（childList 一次替换）
    assert len([c for c in P.calls if c[0] == "fame_view"]) == n0                           # 过滤不请求后端
    # 英文名在中文界面也能搜到；来源成就名也能搜
    assert P.js(COUNT) >= 1
    seg = P.js("() => FAME._x.segOf(FAME._x.cat('hf_eternal'))")
    P.js("s => FAME._x.setSeg(s)", seg)
    assert "hf_eternal" in P.js("() => [...document.querySelectorAll('.fm-grid .fm-card')].map(c => c.dataset.id)")
    # 0 条：给一句话 + 清除
    q.fill("zzzz不存在")
    P.p.wait_for_function("() => (document.querySelector('.fm-grid .fm-qnone') || {}).innerText?.includes('zzzz不存在')")
    assert P.js(COUNT) == 0 and P.js("() => document.querySelectorAll('.fm-grid .fm-qnone .btn').length") == 1
    # Esc：先清空，抽屉还开着；再 Esc 才退整页
    q.press("Escape")
    P.p.wait_for_function("() => FAME._F.q === ''")
    assert P.js("() => FAME._F.mode") == "page" and P.js(COUNT) == len(FC.IDS) and q.input_value() == ""
    P.p.keyboard.press("Escape")
    P.p.wait_for_function("() => FAME._F.mode === 'side'")
    assert not P.errs
    P.close()


def test_search_side_lang_longest_and_detail_pager(env):
    save = Save("full")
    P = open_page(env, save, w=960, h=680, lang="en")
    P.js("() => { FAME.openDrawer('buy'); FAME.setMode('side', {instant: true}); }")
    P.p.wait_for_function("() => document.querySelector('.fm-dw .fm-qs[data-q=side] input').getClientRects().length")
    # 侧栏：按「我的称号」过滤，搜索时折叠的档全展开
    side = P.p.locator(".fm-qs[data-q=side] input")
    side.fill("streak")
    P.p.wait_for_function("() => FAME._F.q === 'streak'")
    ids = P.js("() => [...document.querySelectorAll('.fm-side .fm-mli')].map(li => li.dataset.id)")
    assert ids and all(i in save.owned for i in ids)
    # 最长的称号名：搜得到、输入框和结果都不溢出
    longest = max(FC.IDS, key=lambda t: len(FC.BY_ID[t]["en"]))
    side.fill(FC.BY_ID[longest]["en"])
    P.p.wait_for_function("n => FAME._F.q === n.toLowerCase()", arg=FC.BY_ID[longest]["en"])
    assert P.js("() => { const q = document.querySelector('.fm-qs[data-q=side] .fm-q'); return q.scrollWidth <= q.clientWidth + 1; }")
    # 中英切换：搜索词保留，文案换语言
    P.js("() => { LANG = 'zh'; applyI18n(); }")
    assert P.js("() => document.querySelector('.fm-qs[data-q=side] input').placeholder") == "搜索称号或成就"
    assert P.js("() => document.querySelector('.fm-qs[data-q=page] input').value") == FC.BY_ID[longest]["en"]   # 两个框同一个词
    # 整页里搜索后打开详情：←/→ 只在搜索结果里翻
    side.fill("")
    P.p.wait_for_function("() => FAME._F.q === ''")
    P.js("() => FAME.setMode('page', {instant: true})")
    P.p.locator(".fm-qs[data-q=page] input").fill("五杀")
    P.p.wait_for_function("() => FAME._F.q === '五杀'")
    if P.js("() => !document.querySelector('.fm-grid .fm-card')"):                    # 这一栏没有：空结果里的「去某栏看」
        P.js("() => document.querySelector('.fm-qnone .btn').click()")
    first = P.js("() => document.querySelector('.fm-grid .fm-card').dataset.id")
    P.js("() => document.querySelector('.fm-grid .fm-card .fm-open').click()")
    P.p.wait_for_function("id => FDET._S.id === id && FDET._S.route", arg=first)
    hits, cards = P.js("() => [FDET._S.ids, [...document.querySelectorAll('.fm-grid .fm-card')].map(c => c.dataset.id)]")
    assert hits and hits == cards and len(hits) < len(FC.IDS)                             # 翻页序列 = 搜索结果
    assert not P.errs
    P.close()


def test_owned_titles_have_no_try_on(env):
    """已拥有（含已穿上）的称号：侧栏没有「试穿」，徽记打开详情；详情左栏叫「预览」，不换整窗外框；买下那一刻「试穿」→「预览」、外框还原。"""
    save = Save("full")
    P = open_page(env, save, w=1280, h=800, lang="zh")
    P.js("() => { FAME.openDrawer('buy'); FAME.setMode('side', {instant: true}); }")
    P.p.wait_for_function("() => document.querySelector('.fm-side .fm-cur')")
    assert not P.js("() => document.querySelector('.fm-dw [data-act=try]')")
    assert "试穿" not in P.js("() => document.querySelector('.fm-side').innerText")
    own = next(t for t in save.owned if t != save.equipped and FC.BY_ID[t]["req"])
    P.js("id => document.querySelector(`.fm-side .fm-mli[data-id=${id}] .fm-em`).click()", own)
    P.p.wait_for_function("id => FDET._S.id === id && FDET._S.route", arg=own)
    assert P.js("() => document.querySelector('.hd-tryh h3').textContent") == "预览"
    P.p.wait_for_timeout(500)
    assert P.js("() => [TFRAME._S.rest, FAME._F.tryId]") == [save.equipped, ""]
    # 没买的：叫「试穿」，外框换；买下：变「预览」，外框回到装备着的
    buy = next(c["id"] for c in save.view()["catalog"] if c["unlocked"] and not c["owned"] and c["price"] <= save.balance)
    _enter_try(P, buy)
    assert P.js("() => document.querySelector('.hd-tryh h3').textContent") == "试穿"
    save.armed["buy"] = 1
    P.js("() => document.querySelector('.hd-main').click()")
    P.p.wait_for_function("() => document.querySelector('.fm-dlg')")
    P.js("() => document.querySelector('.fm-dlg .btn.fill, .fm-dlg [data-go]').click()")
    P.p.wait_for_function("id => FAME._x.cat(id).owned", arg=buy)
    P.p.wait_for_function("() => document.querySelector('.hd-tryh h3').textContent === '预览'")
    assert P.js("() => [TFRAME._S.job ? TFRAME._S.job.restId : TFRAME._S.rest, FAME._F.tryId]") == [save.equipped, ""]
    assert not save.bad and not P.errs
    P.close()


def test_buying_does_not_reorder_the_buy_list(env):
    save = Save("full")
    P = open_page(env, save, w=1440, h=900)
    _page(P, "buy")
    before = P.js(GRID_ORDER)
    tid = next(i for i in reversed(before) if P.js("id => FAME._x.cat(id).price <= FAME._F.view.balance", i))
    save.armed["buy"] = 1
    P.js("id => document.querySelector(`.fm-grid .fm-card[data-id=${id}] .fm-open`).click()", tid)
    P.p.wait_for_function("id => FDET._S.id === id && FDET._S.route", arg=tid)
    P.js("() => document.querySelector('.hd-main').click()")
    P.p.wait_for_function("() => document.querySelector('.fm-dlg')")
    P.js("() => document.querySelector('.fm-dlg .btn.fill, .fm-dlg [data-go]').click()")
    P.p.wait_for_function("id => FAME._x.cat(id).owned", arg=tid)
    P.p.wait_for_timeout(150)
    assert P.js(GRID_ORDER) == before                                  # 买下的那张留在原位（stayOwned）
    P.close()


def test_search_clears_on_close_esc_anywhere_and_ime_esc(env):
    save = Save("medium")
    P = open_page(env, save, w=1280, h=800, lang="zh")
    _page(P)
    q = P.p.locator(".fm-qs[data-q=page] input")
    q.fill("zzzz")
    P.p.wait_for_function("() => FAME._F.q === 'zzzz'")
    # 拼字中的 Esc 归输入法：不清空
    P.js("() => { FAME._F.qComp = true; }")
    q.press("Escape")
    assert P.js("() => FAME._F.q") == "zzzz"
    P.js("() => { FAME._F.qComp = false; }")
    # 焦点不在搜索框也一样：第一下 Esc 清搜索，不退整页
    P.js("() => document.querySelector('.fm-seg [aria-selected=true]').focus()")
    P.p.keyboard.press("Escape")
    P.p.wait_for_function("() => FAME._F.q === ''")
    assert P.js("() => FAME._F.mode") == "page" and q.input_value() == ""
    # 关抽屉 → 再开：搜索词不残留；从别处跳进一个称号详情：翻页序列不被旧搜索词卡住
    q.fill("zzzz")
    P.p.wait_for_function("() => FAME._F.q === 'zzzz'")
    P.js("() => FAME.closeDrawer()")
    P.js("() => FAME.openDrawer('owned')")
    P.p.wait_for_timeout(100)
    assert P.js("() => [FAME._F.q, document.querySelector('.fm-qs[data-q=side] input').value]") == ["", ""]
    q2 = P.p.locator(".fm-qs[data-q=side] input")
    q2.fill("zzzz")
    P.p.wait_for_function("() => FAME._F.q === 'zzzz'")
    show(P, "hf_eternal")
    assert P.js("() => [FAME._F.q, FDET._S.ids.length > 1]") == ["", True]
    # 读屏：结果数写进常驻的 live 区；过滤不重播入场动画
    P.p.keyboard.press("Escape")
    P.p.wait_for_function("() => !FDET._S.id")
    P.js("() => FAME.setMode('page', {instant: true})")
    P.p.locator(".fm-qs[data-q=page] input").fill("永恒")
    P.p.wait_for_function("() => FAME._F.q === '永恒'")
    assert P.js("() => document.querySelector('.fm-qs[data-q=page] .fm-qlive').textContent").startswith("找到")
    assert P.js("() => document.getAnimations().filter(a => a.effect && a.effect.target && a.effect.target.closest && a.effect.target.closest('.fm-main')).length") == 0
    assert not P.errs
    P.close()


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_search_longest_name_result_not_clipped(env, lang):
    save = Save("full")
    P = open_page(env, save, w=960, h=680, lang=lang)
    _page(P)
    key = "zh" if lang == "zh" else "en"
    longest = max(FC.IDS, key=lambda t: len(FC.BY_ID[t][key]))
    P.p.locator(".fm-qs[data-q=page] input").fill(FC.BY_ID[longest][key])
    P.p.wait_for_function("() => FAME._F.q")
    if P.js("() => !document.querySelector('.fm-grid .fm-card')"):
        P.js("() => document.querySelector('.fm-qnone .btn').click()")
    P.p.wait_for_function("id => document.querySelector(`.fm-grid .fm-card[data-id=${id}]`)", arg=longest)
    clip = P.js("""id => { const c = document.querySelector(`.fm-grid .fm-card[data-id=${id}]`), out = [];
      c.querySelectorAll('h4, .fm-nm, .fm-name, b').forEach(n => { if (n.scrollWidth > n.clientWidth + 1 && getComputedStyle(n).textOverflow !== 'ellipsis') out.push(n.textContent); });
      const r = c.getBoundingClientRect(), g = document.querySelector('.fm-grid').getBoundingClientRect(); if (r.right > g.right + 1) out.push('xover'); return out; }""", longest)
    assert not clip, clip
    P.close()


def test_owned_preview_never_tries_on_after_achievements_round_trip(env):
    save = Save("full")
    P = open_page(env, save, w=1280, h=800)
    own = next(t for t in save.owned if t != save.equipped and FC.BY_ID[t]["req"])
    show(P, own)
    P.p.wait_for_selector(".hd-det .hd-go, .hd-hero .hd-go")             # 树区可能刚被重排（ResizeObserver → relayout）重画，等按钮在
    P.p.locator(".hd-det .hd-go, .hd-hero .hd-go").first.click()
    P.p.wait_for_function("() => window.SW && SW.isOpen()")
    P.js("() => document.querySelector('.sw-ret').click()")
    P.p.wait_for_function("() => !SW.isOpen()")
    P.p.wait_for_timeout(500)                                           # 比 --d-hd-frame 长：试穿若要发生此时已发生
    assert P.js("() => [TFRAME._S.rest, FAME._F.tryId]") == [save.equipped, ""]
    P.close()



def test_search_filter_replays_no_animation_full_motion(env):
    """motion=full：换分段会播淡入（正对照），过滤不播（审查 r4）。"""
    save = Save("medium")
    P = open_page(env, save, w=1280, h=800, motion="full")
    _page(P)
    P.p.wait_for_timeout(1200)
    MAIN = "() => document.getAnimations().filter(a => a.playState === 'running' && a.effect && a.effect.target && a.effect.target.closest && a.effect.target.closest('.fm-main')).length"
    P.p.locator(".fm-qs[data-q=page] input").fill("ＥＴＥＲＮＡＬ")                    # 全角也认（NFKC）
    P.p.wait_for_function("() => FAME._F.q === 'eternal'")
    assert P.js(MAIN) == 0
    assert P.js(COUNT) >= 1
    P.js("() => FAME._x.setSeg(FAME._F.seg === 'locked' ? 'buy' : 'locked')")
    assert P.js(MAIN) >= 1                                                                  # 正对照：换分段确实会播
    P.close()


def test_esc_with_detail_open_keeps_search(env):
    save = Save("medium")
    P = open_page(env, save, w=1280, h=800)
    _page(P)
    P.p.locator(".fm-qs[data-q=page] input").fill("五杀")
    P.p.wait_for_function("() => FAME._F.q === '五杀'")
    if P.js("() => !document.querySelector('.fm-grid .fm-card')"):
        P.js("() => document.querySelector('.fm-qnone .btn').click()")
    P.js("() => document.querySelector('.fm-grid .fm-card .fm-open').click()")
    P.p.wait_for_function("() => FDET.isOpen() && FDET._S.route")
    P.p.keyboard.press("Escape")
    P.p.wait_for_function("() => !FDET._S.id")
    assert P.js("() => [FAME._F.q, FAME._F.mode]") == ["五杀", "page"]                    # 先关详情，搜索还在
    P.close()


def test_paging_owned_titles_does_not_touch_frame(env):
    save = Save("full")
    P = open_page(env, save, w=1280, h=800)
    _page(P, "owned")
    P.js("() => FAME._x.setSeg('owned')")
    P.js("() => document.querySelector('.fm-grid .fm-card .fm-open').click()")
    P.p.wait_for_function("() => FDET.isOpen() && FDET._S.route")
    P.js("() => { window.__rest = 0; const r = TFRAME.rest; TFRAME.rest = id => { window.__rest++; return r(id); }; }")
    for _ in range(20):
        P.p.keyboard.press("ArrowRight")
    P.p.wait_for_timeout(500)
    assert P.js("() => window.__rest") == 0                                                 # 已拥有的连翻：外框一次都不重设
    P.close()


def test_search_go_to_other_tab_respects_tier_filter(env):
    save = Save("medium")
    P = open_page(env, save, w=1280, h=800, lang="zh")
    _page(P, "buy")
    P.p.locator(".fm-qs[data-q=page] input").fill("永恒")
    P.p.wait_for_function("() => FAME._F.q === '永恒'")
    seg = P.js("() => FAME._x.segOf(FAME._x.cat('hf_eternal'))")
    other = "buy" if seg != "buy" else "owned"
    P.js("s => FAME._x.setSeg(s)", other)
    k = P.js("() => FAME._x.tier4(FAME._x.cat('hf_eternal'))")
    wrong = P.js("k => [...document.querySelectorAll('.fm-tf [data-tf]')].map(b => b.dataset.tf).find(x => x !== k)", k)
    P.js("w => document.querySelector(`.fm-tf [data-tf=${w}]`).click()", wrong)              # 筛掉永恒所在档：别的栏也不该说「有 1 个」
    P.p.wait_for_function("() => document.querySelector('.fm-grid .fm-qnone')")
    assert P.js("() => document.querySelectorAll('.fm-grid .fm-qnone .btn').length") == 1
    assert "去「" not in P.js("() => document.querySelector('.fm-grid .fm-qnone').innerText")
    P.close()
