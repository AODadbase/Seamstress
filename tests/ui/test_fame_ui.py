"""U6 名人堂（fame.js / tfx.js；plan E.10 / E.11，Amendment 8c）的浏览器测试。

真实的 seamstress/ui/index.html；/api/** 用夹具：组排页 party_view 来自 tests/fixtures/ui，fame_view 用真实目录
（fame.view + 空成就上下文 → 104 个称号、真实的风味句与解锁条件）。时钟用 motion.js 的 __moManual + __moAdv 冻结推进。
"""
import copy
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_party_page as T  # noqa: E402

from seamstress import achgen as A  # noqa: E402
from seamstress import fame as FM  # noqa: E402
from seamstress import fame_catalog as FC  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

RAW = re.compile(r"\b(rar|hof|fame|hf|fm|pt|err|coin|bets|loan)_[a-z0-9_]+\b|undefined|NaN|\{[a-z]+\}")
CTX = FM.AchCtx(A.build(), {})
ME, SONA = "a1b2c3d4e5f60718", "5b0a7e11c2d3f405"


def fame_view(owned=("hf_shears", "hf_couture", "hf_crowned"), equipped="hf_shears", balance=1240, blocked="", status=None, unlock_all=False):
    v = FM.view({"owned": list(owned), "equipped": equipped}, balance, 1 if blocked else 0, "2026-12-07", CTX, status)
    for i, c in enumerate(v["catalog"]):                     # 每三个解锁一个，其余给一半进度：三个分段都有内容
        go = unlock_all or i % 3 == 0 or c["id"] in owned
        for r in c["req"]:
            if go:
                r["got"], r["have"] = True, r.get("need", 1)
            elif r.get("need"):
                r["have"] = int(r["need"]) // 2
        c["unlocked"] = all(r["got"] for r in c["req"])
    v["counts"]["unlocked"] = sum(c["unlocked"] for c in v["catalog"])
    return {"ok": True, "data": v}


MF = [{"id": "hf_shears", "state": "active"}, {"id": "hf_couture", "state": "active"}, {"id": "hf_crowned", "state": "active"},
      {"id": "hf_velvet", "state": "none"}, None]


def party(mf=None, base="party_view.fame_ribbons", duels=None):
    pv = T.fx(base)
    for m, f in zip(pv["data"]["members"], mf or MF):
        m["fame"] = f
    if duels is not None:
        pv["data"]["duels"] = duels
    return pv


def stubs(pv=None, fv=None, **extra):
    return T.stubs(pv or party(), fame_view=fv or fame_view(), **extra)


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def open_page(env, st=None, w=1440, lang="zh", motion="full", manual=True):
    b, port = env
    P = E.Page(b, port, None, w=w, h=900, lang=lang, stub=st or stubs(), page="party", motion=motion, manual=manual)
    P.p.wait_for_function("() => document.querySelector('#pt .pt-mem') && window.PARTYUI && PARTYUI._S.rev === 1 && !PARTYUI._S.loading")
    P.p.wait_for_function("() => window.FAME && FAME._F.view && document.querySelector('#pt .fm-rb')")
    return P


TFX_ANIMS = "() => document.getAnimations().filter(a => a.animationName && /^tfx-/.test(a.animationName)).length"


def settle(P, ms=4000):
    P.adv(ms, 32)


# ---------------------------------------------------------------- 缎带 / ID 横幅
@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("w", [1440, 960])
def test_ribbon_states_render_clean(env, w, lang):
    """缎带 4 状态：active（我的 = --gwen 平针框 + 蝴蝶结）/ contested / challenging（粉笔框 + 布标）/ lost（删除线，无横幅）。"""
    mf = [{"id": "hf_shears", "state": "challenging"}, {"id": "hf_shears", "state": "lost"}, {"id": "hf_crowned", "state": "active"},
          {"id": "hf_couture", "state": "contested"}, None]
    P = open_page(env, stubs(party(mf)), w=w, lang=lang)
    settle(P)
    got = P.js("""() => [...document.querySelectorAll('#pt .pt-mem[data-key]')].map(r => { const rb = r.querySelector('.fm-rb');
        return rb ? [rb.className.match(/s-(\\w+)/)[1], !!rb.querySelector('.fm-frame.chalk'), !!rb.querySelector('.fm-strike'),
                     !!rb.querySelector('.fm-tag'), r.classList.contains('tfx'), !!rb.querySelector('.rc-bow')] : null; })""")
    assert got[0] == ["challenging", True, False, True, False, True]          # 我的：蝴蝶结在左端
    assert got[1] == ["lost", False, True, False, False, False]
    assert got[2] == ["active", False, False, False, True, False]             # 只有生效中的称号挂横幅
    assert got[3] == ["contested", True, False, True, False, False]
    assert got[4] is None
    txt = T.pt_text(P)
    assert not RAW.search(txt), RAW.search(txt).group(0)
    # 名字那一行不被缎带挤掉（名字完整可见）
    assert P.js("() => [...document.querySelectorAll('#pt .pt-mem.fm-has .pt-mname b')].every(b => b.scrollWidth <= b.clientWidth + 1)")
    assert not P.js("() => document.querySelector('#pt').scrollWidth > document.querySelector('#pt').clientWidth + 1")
    # 缎带上的称号名不被截断（窄卡放不下就换到名字下面一整行；gate U6 非阻断 4）
    cut = P.js("() => [...document.querySelectorAll('#pt .pt-mem .rc-rib > .f')].filter(f => f.scrollWidth > f.clientWidth + 1).map(f => f.textContent)")
    assert not cut, cut
    P.close()


def test_ribbon_size_follows_window_immediately(env):
    """PM 裁定 5：窗口 1440 → 960 → 1440，缎带大小（窄卡小缎带）由 ResizeObserver 立即切换，不等下一次刷新；名字不被截。"""
    mf = [{"id": "hf_couture", "state": "active"}, {"id": "hf_dragon_thread", "state": "active"}, {"id": "hf_thousand_threads", "state": "active"},
          {"id": "hf_sharpshooter", "state": "active"}, {"id": "hf_little_seamstress", "state": "active"}]
    P = open_page(env, stubs(party(mf)), lang="en", manual=False)
    P.p.wait_for_timeout(300)
    sm = "() => [...document.querySelectorAll('#pt .pt-mem .fm-rb')].map(r => r.classList.contains('sm'))"
    cut = "() => [...document.querySelectorAll('#pt .pt-mem .rc-rib > .f')].filter(f => f.scrollWidth > f.clientWidth + 1).length"
    assert not any(P.js(sm)) and P.js(cut) == 0
    n = len(P.calls)
    P.p.set_viewport_size({"width": 960, "height": 900})
    P.p.wait_for_timeout(300)
    assert all(P.js(sm)) and P.js(cut) == 0
    assert not [c for c in P.calls[n:] if c[0] == "party_view"]                           # 不是等刷新换的
    P.p.set_viewport_size({"width": 1440, "height": 900})
    P.p.wait_for_timeout(300)
    assert not any(P.js(sm)) and P.js(cut) == 0
    assert P.js("() => [...document.querySelectorAll('#pt .pt-mem.tfx')].every(r => Math.abs(r._tfx.G.W - r.clientWidth) < 1)")   # 横幅也按新尺寸
    assert not P.errs
    P.close()


def test_mine_active_frame_is_gwen_running_stitch(env):
    P = open_page(env)
    settle(P)
    dash = P.js("() => getComputedStyle(document.querySelector('#pt .pt-mem.me .fm-frame rect')).strokeDasharray")
    assert dash.replace("px", "").replace(",", " ").split() == ["3", "2.4"]
    P.close()


def test_banners_play_once_staggered_then_idle(env):
    """首次出现：每条横幅播一次（错开，棱彩最后），播完回到静态（= 最后一帧），零循环、零残留动画。"""
    P = open_page(env)
    P.adv(100)
    assert P.js("() => document.querySelectorAll('#pt .pt-mem.tfx').length") == 4
    order, ended, prev = [], [], set()
    for _ in range(60):
        P.adv(48, 16)
        now = set(P.js("() => [...document.querySelectorAll('#pt .pt-mem.tfx-play')].map(r => r.dataset.key)"))
        order += [k for k in now if k not in order]
        ended += [k for k in prev - now]
        prev = now
    keys = P.js("() => [...document.querySelectorAll('#pt .pt-mem.tfx')].map(r => [r.dataset.key, r.dataset.tier])")
    tiers = dict(keys)
    assert set(order) == set(tiers)
    assert tiers[ended[-1]] == "prism"                                                 # 棱彩最后收尾（PM 裁定 2：从 0 起播）
    settle(P)
    assert P.js("() => document.querySelectorAll('.tfx-play').length") == 0
    assert P.js(TFX_ANIMS) == 0
    assert P.js("() => document.getAnimations().filter(a => a.effect && a.effect.target && a.effect.target.closest && a.effect.target.closest('#pt, .mo-layer, .fm-dw') && a.effect.getComputedTiming().iterations === Infinity).length") == 0
    assert P.js("() => MO.activeCount()") == 0
    # 轮询刷新（同样的成员）不会再播
    T.bump(P)
    P.p.wait_for_function("() => PARTYUI._S.rev === 2 && !PARTYUI._S.loading")
    P.adv(200)
    assert P.js("() => document.querySelectorAll('.tfx-play').length") == 0
    P.close()


def test_banners_once_per_session_per_player(env):
    """PM 裁定 1：离开组排页再回来不重播；换了称号（新的 pid:称号）才再播一次。"""
    P = open_page(env)
    settle(P)
    P.js("() => { document.dispatchEvent(new CustomEvent('nav:change', {detail: {page: 'music'}})); document.dispatchEvent(new CustomEvent('nav:change', {detail: {page: 'party'}})); }")
    P.adv(120)
    assert P.js("() => document.querySelectorAll('.tfx-play').length") == 0
    settle(P)
    T.bump(P, party_view=party([{"id": "hf_spool", "state": "active"}] + MF[1:]))
    P.p.wait_for_function("() => PARTYUI._S.rev === 2 && !PARTYUI._S.loading")
    P.adv(60)
    assert P.js("() => [...document.querySelectorAll('.tfx-play')].map(r => r._tfx.id)") == ["hf_spool"]
    settle(P)
    assert P.js(TFX_ANIMS) == 0
    P.close()


def test_stagger_total_within_budget_and_many_fade_only(env):
    """PM 裁定 2：多条横幅错开用 --stagger，整段 ≤ 1.2s（棱彩最后收尾）；超过 5 条只淡入。"""
    mf = [{"id": "hf_spool", "state": "active"}, {"id": "hf_couture", "state": "active"}, {"id": "hf_crowned", "state": "active"},
          {"id": "hf_eternal", "state": "active"}, {"id": "hf_dice", "state": "active"}]
    P = open_page(env, stubs(party(mf)))
    seen, t = {}, 0
    while t < 2000:
        P.adv(16, 16); t += 16
        for k in P.js("() => [...document.querySelectorAll('#pt .pt-mem.tfx-play')].map(r => r.dataset.key)"):
            seen.setdefault(k, [t, t])[1] = t
    assert len(seen) == 5
    assert max(e for _, e in seen.values()) <= P.js("() => MO.D.tfxPrism") + 20 + 2 * 16, seen       # .tfx-play 在末帧后 20ms 摘掉；采样步长 16ms
    last = max(seen, key=lambda k: seen[k][1])
    assert P.js("(k) => document.querySelector('#pt .pt-mem[data-key=\"' + k + '\"]').dataset.tier", last) == "prism"
    names = P.js("""() => { const ids = ['hf_spool', 'hf_couture', 'hf_crowned', 'hf_eternal', 'hf_dice', 'hf_red_thread'];
        const hs = ids.map(id => { const d = document.createElement('div'); d.className = 'pt-mem'; d.style.cssText = 'width:300px;height:70px;position:relative'; document.body.append(d); TFX.mount(d, id, {swatch: true}); return d; });
        window.__hs = hs; TFX.stagger(hs, 'first'); return 0; }""")
    P.adv(40)
    names = P.js("() => [...new Set(document.getAnimations().filter(a => a.animationName && /^tfx-/.test(a.animationName) && window.__hs.some(h => h.contains(a.effect.target))).map(a => a.animationName))]")
    assert names == ["tfx-fade"], names
    settle(P)
    assert P.js(TFX_ANIMS) == 0
    P.close()


def test_poll_during_play_does_not_cut_banner(env):
    P = open_page(env)
    P.adv(120)
    playing = P.js("() => [...document.querySelectorAll('#pt .pt-mem.tfx-play')].map(r => r.dataset.key)")
    assert playing
    T.bump(P)
    P.p.wait_for_function("() => PARTYUI._S.rev === 2 && !PARTYUI._S.loading")
    still = P.js("(ks) => ks.filter(k => { const r = document.querySelector('#pt .pt-mem[data-key=\"' + k + '\"]'); return r && r.classList.contains('tfx-play') && r.querySelector('.tfx-svg'); })", playing)
    assert still == playing
    P.close()


def test_motion_off_and_lite(env):
    P = open_page(env, motion="off")
    P.adv(300)
    assert P.js("() => document.querySelectorAll('#pt .pt-mem.tfx').length") == 4       # 静态标志样式照样在
    assert P.js("() => document.querySelectorAll('.tfx-play').length") == 0
    assert P.js(TFX_ANIMS) == 0
    P.close()
    P = open_page(env, motion="lite")
    P.adv(60)
    names = P.js("() => [...new Set(document.getAnimations().filter(a => a.animationName && /^tfx-/.test(a.animationName)).map(a => a.animationName))]")
    assert names == ["tfx-fade"]                                                       # lite = 只有透明度
    settle(P)
    assert P.js(TFX_ANIMS) == 0
    P.close()


def test_every_title_mounts_a_banner(env):
    """104 个称号都能在真实成员卡上建出横幅：档位 = 稀有度，名字区遮罩宽度在卡片里，没有脚本错误。"""
    P = open_page(env, motion="off")
    res = P.js("""(ids) => { const row = document.querySelector('#pt .pt-mem.me'); const out = {};
        for (const id of ids) { const e = TFX.mount(row, id, {bow: () => row.querySelector('.rc-bow')});
          const nz = parseFloat(row.style.getPropertyValue('--tfx-nz'));
          out[id] = [e && e.tier, e && e.fam, !!row.querySelector(':scope > .tfx-svg'), nz > 40 && nz < row.clientWidth]; }
        return out; }""", list(FC.IDS))
    assert len(res) == 104
    for tid, (tier, fam, svg, nz_ok) in res.items():
        assert tier == FC.rarity(tid) and fam and svg and nz_ok, (tid, tier, fam, svg, nz_ok)
    P.close()


LF_PLAY = """(trig) => { const r = document.querySelector('#pt .pt-mem.me'); TFX.play(r, trig);
    return Math.max(0, ...r.getAnimations({subtree: true}).filter(a => /^tfx-/.test(a.animationName || '')).map(a => a.effect.getComputedTiming().endTime)); }"""


@pytest.mark.parametrize("motion,trig", [("full", "first"), ("full", "equip"), ("lite", "first")])
def test_last_frame_equals_static_all_titles(env, motion, trig):
    """gate U6 阻断 1：走真实的 TFX.play()，104 个称号的最后一帧（所有动画都到终点、.tfx-play 还在）= 静态标志样式，
    播完去掉 .tfx-play 之后也 = 静态（逐像素，容差 2/255：只允许渐变抖动）。lite 只动透明度，底布不被遮住。"""
    from PIL import Image, ImageChops
    import io
    P = open_page(env, motion=motion)
    P.js("() => { const s = document.createElement('style'); s.textContent = '#pt .pt-mem.me .pt-av{visibility:hidden!important;transition:none!important;animation:none!important}'; document.head.append(s); }")  # 头像有自己的在线动效，不属于横幅
    settle(P)

    def shot():
        b = P.js("() => { const r = document.querySelector('#pt .pt-mem.me').getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }")
        return Image.open(io.BytesIO(P.p.screenshot(clip=dict(x=b[0] - 6, y=b[1] - 6, width=b[2] + 12, height=b[3] + 12)))).convert("RGB")

    def dmax(a, b):
        return max(hi for lo, hi in ImageChops.difference(a, b).getextrema())
    bad = []
    for tid in FC.IDS:
        P.js("(id) => TFX.mount(document.querySelector('#pt .pt-mem.me'), id, {})", tid)
        P.adv(20, 20)
        st = shot()
        end = P.js(LF_PLAY, trig)
        t = int(-(-end // 10) * 10)                     # 到终点（≤ end + 9ms；play() 在 end + 20ms 才去掉 .tfx-play）
        P.adv(t, t)
        playing = P.js("() => document.querySelector('#pt .pt-mem.me').classList.contains('tfx-play')")
        last = shot()
        P.adv(60, 30)
        after = shot()
        if not playing or dmax(last, st) > 2 or dmax(after, st) > 2:
            bad.append((tid, playing, dmax(last, st), dmax(after, st)))
    assert not bad, bad
    assert P.js(TFX_ANIMS) == 0
    P.close()


FLASH = ["tfx-mv", "tfx-mv-r", "tfx-dr", "tfx-p", "tfx-trace", "tfx-steps", "tfx-glow", "tfx-cone", "tfx-cone-r", "tfx-sweep", "tfx-sweep-r", "tfx-ripple", "tfx-needle-op"]


def test_banner_flashes_at_most_three_per_second(env):
    """SKILL §472 / gate U6：104 个称号（首次出现 + 装备）里"出现又消失"的演员按起播时刻聚类（100ms 内算一次闪），任意 1 秒内 ≤ 3 次。
    （画出来就留下的线 / 弹出来就留下的绣章不算闪。）"""
    P = open_page(env, motion="full")
    settle(P)
    over = []
    for trig in ("first", "equip"):
        for tid in FC.IDS:
            ds = sorted(set(P.js("""([id, trig, T]) => { const r = document.querySelector('#pt .pt-mem.me'); TFX.mount(r, id, {}); TFX.play(r, trig);
                return r.getAnimations({subtree: true}).filter(a => T.includes(a.animationName)).map(a => Math.round(a.effect.getComputedTiming().delay || 0)); }""",
                                 [tid, trig, FLASH])))
            fl = []
            for d in ds:
                if not fl or d - fl[-1] > 100:
                    fl.append(d)
            n = max((sum(1 for y in fl if x <= y < x + 1000) for x in fl), default=0)
            if n > 3:
                over.append((tid, trig, fl))
    assert not over, over
    P.js("() => TFX.stop(document.querySelector('#pt .pt-mem.me'))")
    P.close()


def test_equip_plays_from_ribbon_with_mist_ring(env):
    box = {}

    def equip(a):                                  # 后端：换装后 fame_view 变；组排页随后重新拉 party_view，我的成员卡换成新称号
        box["P"].stub["party_view"] = party([{"id": a["id"], "state": "active"}] + MF[1:])
        return {"ok": True, "data": {"view": fame_view(equipped=a["id"])["data"]}}
    P = box["P"] = open_page(env, stubs(fame_equip=equip))
    settle(P)
    P.js("() => FAME.openDrawer('owned')")
    P.adv(800)
    P.js("() => document.querySelector('.fm-dw .fm-card[data-id=hf_couture] .fm-buy .btn').click()")
    P.p.wait_for_function("() => document.querySelector('#pt .pt-mem.me')._tfx && document.querySelector('#pt .pt-mem.me')._tfx.id === 'hf_couture'")
    assert ("fame_equip", {"id": "hf_couture"}) in P.calls
    assert P.js("() => document.querySelector('#pt .pt-mem.me').classList.contains('tfx-equip')")
    P.adv(700)
    assert P.js("() => document.querySelectorAll('.mo-mist').length") >= 1                 # 雾环 = 生效那一刻
    settle(P)
    assert P.js(TFX_ANIMS) == 0 and P.js("() => document.querySelectorAll('.mo-mist').length") == 0
    P.close()


# ---------------------------------------------------------------- 商店抽屉
@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("w", [1440, 960])
def test_drawer_segments_render_clean(env, w, lang):
    P = open_page(env, w=w, lang=lang)
    P.js("() => FAME.openDrawer('buy')")
    P.adv(800)
    counts = {}
    for seg in ("buy", "locked", "owned"):
        P.js("(s) => document.querySelector('.fm-dw [data-seg=' + s + ']').click()", seg)
        P.adv(500)
        counts[seg] = P.js("() => document.querySelectorAll('.fm-dw .fm-card').length")
        txt = P.js("() => document.querySelector('.fm-dw').innerText")
        assert not RAW.search(txt), (seg, RAW.search(txt).group(0))
        assert P.js("() => { const d = document.querySelector('.fm-dw .fm-bd'); return d.scrollWidth <= d.clientWidth + 1; }"), seg
        # 风味句换行、不截断
        assert P.js("() => [...document.querySelectorAll('.fm-dw .fm-fl')].every(p => getComputedStyle(p).textOverflow !== 'ellipsis' && p.scrollWidth <= p.clientWidth + 1)")
    assert counts["owned"] == 3 and counts["buy"] + counts["locked"] + counts["owned"] == 104
    assert P.js("() => document.querySelector('.fm-dw [data-seg=owned]').getAttribute('aria-selected')") == "true"
    P.close()


def test_buy_flow_confirm_then_buy(env):
    bought = {}

    def buy(a):
        bought.update(a)
        return {"ok": True, "data": {"balance": 940, "view": fame_view(owned=("hf_shears", "hf_couture", "hf_crowned", a["id"]), balance=940)["data"]}}
    P = open_page(env, stubs(fame_buy=buy), manual=False)
    P.js("() => FAME.openDrawer('buy')")
    P.p.wait_for_timeout(700)
    tid = P.js("() => { const c = document.querySelector('.fm-dw .fm-card.s-buy'); c.querySelector('.fm-buy .btn.fill').click(); return c.dataset.id; }")
    P.p.wait_for_selector(".fm-dlg.on")
    assert P.js("() => document.activeElement.textContent") == "取消"                     # 默认焦点在取消
    assert "300" in P.js("() => document.querySelector('.fm-dlg').innerText")
    P.p.keyboard.press("Escape")                                                       # Esc 只关确认框，抽屉还在
    P.p.wait_for_function("() => !document.querySelector('.fm-dlg')", timeout=3000)     # 真实时钟：全量并发时退场动画会慢一点
    assert not P.js("() => !!document.querySelector('.fm-dlg')") and P.js("() => !document.querySelector('.fm-dw').hidden")
    P.js("(id) => document.querySelector('.fm-dw .fm-card[data-id=' + id + '] .fm-buy .btn.fill').click()", tid)
    P.p.wait_for_selector(".fm-dlg.on")
    P.js("() => document.querySelector('.fm-dlg .ft .btn.fill').click()")
    P.p.wait_for_function("(id) => { const c = document.querySelector('.fm-dw .fm-card[data-id=' + id + ']'); return c && c.querySelector('.fm-buy .btn') && /拥有/.test(c.innerText); }", arg=tid)
    assert bought == {"id": tid}
    P.p.wait_for_timeout(2500)
    assert P.js("() => document.querySelectorAll('.coin-fly, .fm-sew').length") == 0     # 飞币 / 缝圈播完即清
    P.close()


def test_buy_double_click_opens_one_dialog_and_toast_has_view(env):
    """非阻断 3：同一帧连点两次"买"只开一个确认框；买完 toast 带"查看 →"（PM 裁定 4），点了切到"已拥有"并聚焦这张卡。"""
    def buy(a):
        return {"ok": True, "data": {"balance": 940, "view": fame_view(owned=("hf_shears", "hf_couture", "hf_crowned", a["id"]), balance=940)["data"]}}
    P = open_page(env, stubs(fame_buy=buy), manual=False)
    P.js("() => FAME.openDrawer('buy')")
    P.p.wait_for_timeout(700)
    tid = P.js("() => { const c = document.querySelector('.fm-dw .fm-card.s-buy'); const b = c.querySelector('.fm-buy .btn.fill'); b.click(); b.click(); return c.dataset.id; }")
    P.p.wait_for_selector(".fm-dlg.on")
    assert P.js("() => document.querySelectorAll('.fm-dlg').length") == 1
    P.js("() => { const b = document.querySelector('.fm-dlg .ft .btn.fill'); b.click(); b.click(); }")
    P.p.wait_for_selector("#toast .toast-act")
    assert P.js("() => document.querySelector('#toast .toast-act').textContent") == "查看 →"
    P.p.wait_for_timeout(600)
    assert P.js("() => document.querySelectorAll('.fm-dlg').length") == 0
    assert [c for c in P.calls if c[0] == "fame_buy"] == [("fame_buy", {"id": tid})]
    P.js("() => document.querySelector('#toast .toast-act').click()")
    P.p.wait_for_timeout(400)
    assert P.js("() => document.querySelector('.fm-dw [data-seg=owned]').getAttribute('aria-selected')") == "true"
    assert P.js("(id) => document.activeElement.closest('.fm-card') && document.activeElement.closest('.fm-card').dataset.id", tid) == tid
    P.close()


ERRS = [("insufficient", {"need": 60, "loan_room": 10}), ("insufficient", None), ("loan_limit", None), ("loan_limit", {"loan_room": 40}),
        ("in_debt", None), ("closed", None), ("locked", None), ("no_duel", None), ("owned", None), ("not_owned", None), ("unknown", None), ("weird", None)]


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_error_texts_never_leak_placeholders(env, lang):
    """阻断 2：重赛 / 购买 / 装备的每个错误码都换成人话，不露出 {need} / {room}；购买欠款用购买的句子（非阻断 5）。"""
    out = {}
    for code, extra in ERRS:
        body = {"ok": False, "error": code, **({"extra": extra} if extra else {})}
        P = open_page(env, stubs(T.fx("party_view.duel_lost"), fame_rematch=body, fame_buy=body), manual=False, lang=lang)
        P.p.wait_for_timeout(300)
        P.js("() => document.querySelectorAll('#pt-duels .fm-btns .btn')[1].click()")
        P.p.wait_for_timeout(500)
        if P.js("() => !!document.querySelector('.fm-dlg.on')"):            # 差额在可借额度内 → 借款确认框（不是错误）
            msg = P.js("() => document.querySelector('.fm-dlg').innerText")
            P.js("() => document.querySelector('.fm-dlg .ft .btn.ghost').click()")
        else:
            msg = P.js("() => document.querySelector('#pt-duels .fm-merr').innerText")
        P.js("() => FAME.openDrawer('buy')")
        P.p.wait_for_timeout(600)
        P.js("() => document.querySelector('.fm-dw .fm-card.s-buy .fm-buy .btn.fill').click()")
        P.p.wait_for_selector(".fm-dlg.on")
        P.js("() => document.querySelector('.fm-dlg .ft .btn.fill').click()")
        P.p.wait_for_timeout(600)
        tst = P.js("() => document.querySelector('#toast').innerText")
        for txt in (msg, tst):
            assert txt.strip() and not RAW.search(txt), (code, extra, txt)
        out[(code, bool(extra))] = (msg, tst)
        assert not P.errs
        P.close()
    zh = lang == "zh"
    assert ("60" in out[("insufficient", True)][0]) and ("10" in out[("insufficient", True)][0])
    assert "40" in out[("loan_limit", True)][0]
    assert ("买称号" if zh else "buy titles") in out[("in_debt", False)][1]
    assert ("压" if zh else "stake") not in out[("in_debt", False)][1]


def test_settled_pot_reads_paid_out(env):
    """非阻断 6：结算后奖池的数字留作记录，标"已发放"。"""
    P = open_page(env, stubs(T.fx("party_view.duel_won")))
    settle(P)
    assert P.js("() => { const p = document.querySelector('#pt-duels .fm-pot'); return p && p.classList.contains('paid') && /已发放/.test(p.innerText); }")
    P.close()


@pytest.mark.parametrize("name, fv, why", [
    ("debt", fame_view(balance=0, blocked="debt"), "先还清欠款"),
    ("poor", fame_view(balance=120), "还差 180"),
])
def test_buy_disabled_with_reason(env, name, fv, why):
    P = open_page(env, stubs(fv=fv))
    P.js("() => FAME.openDrawer('buy')")
    P.adv(800)
    btns = P.js("() => [...document.querySelectorAll('.fm-dw .fm-card.s-buy.t-silver .fm-buy')].map(r => [r.querySelector('.btn').disabled, r.innerText])")
    assert btns and all(d and why in txt for d, txt in btns), btns[:2]
    if name == "debt":
        assert "有欠款时无法购买称号" in P.js("() => document.querySelector('.fm-dw').innerText")
    P.close()


def test_focus_trap_and_escape(env):
    P = open_page(env, manual=False)
    P.p.wait_for_timeout(300)
    P.js("() => document.querySelector('#pt .fm-entry').click()")
    P.p.wait_for_timeout(700)
    inside = []
    for _ in range(40):
        P.p.keyboard.press("Tab")
        inside.append(P.js("() => !!document.activeElement.closest('.fm-dw')"))
    assert all(inside)                                                                 # Tab 困在抽屉里
    # 更高一层的弹窗（组排页自己的抽屉 / 确认框）打开时，陷阱让位
    P.js("() => { const m = document.createElement('div'); m.className = 'modal on'; m.id = 'hi'; m.innerHTML = '<button id=hb>x</button>'; document.body.append(m); document.getElementById('hb').focus(); }")
    P.p.keyboard.press("Tab")
    assert not P.js("() => !!document.activeElement.closest('.fm-dw')")
    P.p.keyboard.press("Escape")
    assert P.js("() => document.querySelector('.fm-dw').classList.contains('on')")       # Esc 不归抽屉管
    P.js("() => document.getElementById('hi').remove()")
    P.js("() => document.querySelector('.fm-dw .fm-x').focus()")
    P.p.keyboard.press("Escape")
    P.p.wait_for_timeout(600)
    assert P.js("() => document.querySelector('.fm-dw').hidden")
    assert P.js("() => document.activeElement.classList.contains('fm-entry')")          # 焦点回到入口
    P.close()


# ---------------------------------------------------------------- 单挑卡
DUELS = ["duel_pending", "duel_locked", "duel_won", "duel_lost", "duel_rematch", "duel_void"]


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_duel_states(env, lang):
    seen = {}
    for d in DUELS:
        P = open_page(env, stubs(T.fx("party_view." + d)), lang=lang)
        settle(P)
        card = P.js("() => { const c = document.querySelector('#pt-duels .fm-duel'); return c && [c.dataset.state, c.innerText, [...c.querySelectorAll('.fm-btns .btn')].map(b => b.textContent)]; }")
        assert card, d
        assert not RAW.search(card[1]), (d, RAW.search(card[1]).group(0))
        assert not re.search(r"押\s*0|stake 0\b", card[1]), d
        assert P.js("() => !!document.querySelector('#pt-duels .rc-duelg')")             # 两根针尖对尖 = 单挑
        seen[d] = card
        P.close()
    assert seen["duel_lost"][2] == (["更换称号", "重赛（60）"] if lang == "zh" else ["Switch title", "Rematch (60)"])
    assert seen["duel_won"][2] == [] and seen["duel_void"][2] == []


def test_zero_cost_rematch_reads_no_stake(env):
    pv = T.fx("party_view.duel_lost")
    pv["data"]["duels"][0]["rematch_cost"] = 0
    P = open_page(env, stubs(pv))
    settle(P)
    btns = P.js("() => [...document.querySelectorAll('#pt-duels .fm-btns .btn')].map(b => b.textContent)")
    assert btns[1] == "重赛（不押注）"
    assert "押 0" not in P.js("() => document.querySelector('#pt-duels').innerText")
    P.close()


def test_rematch_insufficient_offers_loan(env):
    P = open_page(env, stubs(T.fx("party_view.duel_lost"), fame_rematch=T.fx("fame_rematch.insufficient")), manual=False)
    P.p.wait_for_timeout(500)
    P.js("() => document.querySelectorAll('#pt-duels .fm-btns .btn')[1].click()")
    P.p.wait_for_selector(".fm-dlg.on")
    assert ("fame_rematch", {"title": "hf_shears", "borrow": False}) in P.calls
    assert "20" in P.js("() => document.querySelector('.fm-dlg').innerText")
    P.js("() => document.querySelector('.fm-dlg .ft .btn.fill').click()")
    P.p.wait_for_timeout(300)
    assert ("fame_rematch", {"title": "hf_shears", "borrow": True}) in P.calls
    P.close()


def test_duel_settlement_cut_sew_coin_then_idle(env):
    """待开 → 结算赢：剪断输家缎带 → 线迁到赢家缎带 + 雾环 → 奖池飞到赢家头像；最后零动画、零残留节点。"""
    P = open_page(env, stubs(T.fx("party_view.duel_pending")))
    settle(P)
    T.bump(P, party_view=T.fx("party_view.duel_won"))
    P.p.wait_for_function("() => PARTYUI._S.rev === 2 && !PARTYUI._S.loading && document.querySelector('#pt-duels .fm-duel[data-state=settled]')")
    seen, paid = set(), []
    PAID = "() => { const e = document.querySelector('#pt-duels .fm-pot.paid small'); return e ? +getComputedStyle(e).opacity : -1; }"
    for _ in range(40):
        P.adv(64, 16)
        seen |= set(P.js("() => ['.fm-snip', '.fm-thread', '.fm-sew', '.coin-fly', '.mo-mist'].filter(s => document.querySelector(s))"))
        paid.append((bool(P.js("() => !!document.querySelector('.coin-fly')")), P.js(PAID)))
    assert {".fm-snip", ".fm-thread", ".coin-fly", ".mo-mist"} <= seen, seen
    # U8（gate U6 小瑕疵 ③）："已发放"在飞币落地之前不可见，之后淡进来
    first_fly = next(i for i, (f, _o) in enumerate(paid) if f)
    assert all(o == 0 for _f, o in paid[:first_fly + 1]), paid
    settle(P)
    assert P.js(PAID) == 1
    assert P.js("() => document.querySelectorAll('.fm-snip, .fm-thread, .fm-sew, .coin-fly, .mo-mist').length") == 0
    assert P.js("() => document.getAnimations().filter(a => a.effect && a.effect.target && a.effect.target.closest && a.effect.target.closest('#pt, .mo-layer')).length") == 0
    P.close()
