"""U7 组队战报面板 v5（debrief.js；plan E.9b，Amendment 7）的浏览器测试。

真实的 seamstress/ui/index.html；/api/** 用 tests/fixtures/ui 的 debrief* / debrief_list* 夹具。
时钟用 motion.js 的 __moManual + __moAdv 冻结推进（manual=True），真实时钟的用例单独标注。
"""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_party_page as T  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

RAW = re.compile(r"\b(db|rc|hof|fame|pt|debrief)_[a-z0-9_]+\b|undefined|NaN|\{[a-z]+\}")
FAME = {"ok": True, "data": {"catalog": [{"id": "hf_shears", "zh": "行刑者", "en": "Executioner", "rarity": "gold"},
                                         {"id": "hf_velvet", "zh": "奥术之手", "en": "Arcane Hand", "rarity": "silver"}],
                             "counts": {"owned": 0, "unlocked": 0, "total": 104}}}
SRC = os.path.join(E.ROOT, "seamstress", "ui", "debrief.js")


def state(fresh="7302948811", phase="EndOfGame", rev=4):
    st = T.fx("state.debrief_new")
    st["data"].update(debrief_new=fresh, phase=phase, debrief_rev=rev)
    return st


def stubs(debrief="debrief.full5", lst="debrief_list.five", st=None, **kw):
    s = T.stubs(view="party_view.settled", fame_view=FAME, debrief=T.fx(debrief), debrief_list=T.fx(lst), **kw)
    s["state"] = st or state(fresh="")
    s["state"]["data"]["party_rev"] = 1
    return s


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def open_page(env, st=None, w=1440, lang="zh", motion="full", manual=True, page="party"):
    b, port = env
    P = E.Page(b, port, None, w=w, h=900, lang=lang, stub=st or stubs(), page=page, motion=motion, manual=manual)
    P.p.wait_for_function("() => window.DEBRIEF && DEBRIEF._S.list && DEBRIEF._S.rev != null")
    return P


def show(P, how="instant"):
    P.js("(how) => { DEBRIEF.open({how}); }", how)
    P.p.wait_for_function("() => DEBRIEF.isOpen() && !DEBRIEF._S.loading && document.querySelector('#db .db-body').children.length")
    P.adv(1200, 40)


def panel_text(P):
    return P.js("() => document.querySelector('#db').innerText")


def folds(P):
    return P.js("""() => [...document.querySelectorAll('#db .db-body .rc-fold')].map(f => {
        const b = f.querySelector('.fh'); return [b.getAttribute('aria-expanded'), !!f.querySelector('.fb') && f.querySelector('.fb').children.length > 0]; })""")


# ---------------------------------------------------------------- 静态约束
def test_source_has_no_raw_formatting():
    """数字一律走 RECAP.fmt；不自画多边形雷达（复用 RECAP.radar）。"""
    src = open(SRC, encoding="utf-8").read()
    assert not re.search(r"toLocaleString|toFixed|polygon", src)


# ---------------------------------------------------------------- 默认状态 / 折叠
@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("w", [1440, 960])
def test_default_only_summary_open(env, w, lang):
    P = open_page(env, w=w, lang=lang)
    P.js("() => localStorage.removeItem('debrief_open')")
    show(P)
    assert P.js("() => !!document.querySelector('#db[data-noswipe]')")
    assert P.js("() => !!document.querySelector('#db .db-sum')")
    fs = folds(P)
    assert fs and all(e == "false" and not built for e, built in fs), fs      # 其余全部折叠且未渲染
    txt = panel_text(P)
    assert not RAW.search(txt), RAW.search(txt).group(0)
    assert "≈" in txt                                                         # 存活时间为估算时带 ≈
    # 名字（22px / 600）是面板里最大的字
    sizes = P.js("""() => { const m = {name: 0, other: 0}; const w = document.createTreeWalker(document.querySelector('#db'), NodeFilter.SHOW_TEXT);
        while (w.nextNode()) { const n = w.currentNode; if (!n.textContent.trim() || !n.parentElement.getClientRects().length) continue;
          const e = n.parentElement, f = parseFloat(getComputedStyle(e).fontSize); if (e.closest('.db-row .db-name')) m.name = Math.max(m.name, f); else m.other = Math.max(m.other, f); }
        return m; }""")
    assert sizes["name"] == 22 and sizes["other"] < 22, sizes
    assert P.js("() => getComputedStyle(document.querySelector('#db .db-row .db-name')).fontWeight") == "600"
    assert not P.js("() => { const d = document.querySelector('#db'); return d.scrollWidth > d.clientWidth + 1; }")
    P.close()


def test_fold_keyboard_and_expand_all_persist(env):
    P = open_page(env)
    P.js("() => localStorage.removeItem('debrief_open')")
    show(P)
    P.js("() => document.querySelector('#db .db-body .rc-fold .fh').focus()")
    P.p.keyboard.press("Enter"); P.adv(400, 40)
    assert folds(P)[0] == ["true", True]
    P.p.keyboard.press(" "); P.adv(400, 40)
    assert folds(P)[0][0] == "false"
    P.js("() => document.querySelector('#db .db-all').click()"); P.adv(600, 40)
    assert all(e == "true" for e, _ in folds(P))
    P.js("() => document.querySelector('#db .db-all').click()"); P.adv(600, 40)
    assert all(e == "false" for e, _ in folds(P))
    # 打开的折叠在切换历史局后保持
    P.js("() => document.querySelector('#db .db-body .rc-fold .fh').click()"); P.adv(400, 40)
    first = P.js("() => document.querySelector('#db .db-body .rc-fold').className")
    P.js("() => document.querySelector('#db .db-sw:not(.cur)').click()")
    P.p.wait_for_function("() => !DEBRIEF._S.loading"); P.adv(600, 40)
    assert P.js("(c) => document.querySelector('#db .db-body .rc-fold').className === c && document.querySelector('#db .db-body .rc-fold .fh').getAttribute('aria-expanded') === 'true'", first)
    P.close()


def test_radar_draws_only_on_first_expand(env):
    P = open_page(env)
    P.js("() => localStorage.removeItem('debrief_open')")
    show(P)
    P.js("() => document.querySelector('#db .rc-fold.radar .fh, #db .rc-fold[class*=radar] .fh').click()")
    P.adv(40, 40)
    n1 = P.js("() => document.getAnimations().filter(a => a.effect.target && a.effect.target.closest && a.effect.target.closest('#db .rc-radar, #db .db-radar svg')).length")
    P.adv(800, 40)
    P.js("() => document.querySelector('#db .rc-fold[class*=radar] .fh').click()"); P.adv(400, 40)
    P.js("() => document.querySelector('#db .rc-fold[class*=radar] .fh').click()"); P.adv(40, 40)
    n2 = P.js("() => document.getAnimations().filter(a => a.effect.target && a.effect.target.closest && a.effect.target.closest('#db .rc-radar, #db .db-radar svg')).length")
    assert n1 > 0 and n2 == 0, (n1, n2)
    P.close()


# ---------------------------------------------------------------- 自动展开 / 收起
def test_auto_expand_once_then_idle(env):
    st = stubs(st=state())
    P = open_page(env, st, manual=False)
    P.p.wait_for_function("() => DEBRIEF.isOpen() && document.querySelector('#db .db-row')", timeout=8000)
    P.p.wait_for_timeout(1500)
    idle = P.js("""() => ({panel: document.getAnimations().filter(a => a.effect && a.effect.target && a.effect.target.closest && a.effect.target.closest('#db, .db-reopen')).length,
                          mo: MO.activeCount(), raf: MO.rafLive()})""")
    assert idle == {"panel": 0, "mo": 0, "raf": False}, idle
    assert P.js("() => sessionStorage.getItem('debrief_auto_done') || ''").find("7302948811") >= 0
    P.p.keyboard.press("Escape"); P.p.wait_for_timeout(500)
    assert P.js("() => !DEBRIEF.isOpen() && document.querySelector('#db').hidden")
    # 同一局再推一次 debrief_new：不再自动展开
    P.js("() => { DEBRIEF._S.newSeen = ''; DEBRIEF.onState({phase: 'EndOfGame', debrief_rev: 4, debrief_new: '7302948811'}); }")
    P.p.wait_for_timeout(300)
    assert not P.js("() => DEBRIEF.isOpen()")
    assert P.js("() => !!document.querySelector('.db-reopen .db-knot, .db-reopen [class*=knot]')")    # 未读线结
    P.close()


def test_debrief_auto_off_is_honoured(env):
    """设置 `debrief_auto = false`：新战报不自动展开，只亮未读线结；打开设置后照常展开。（以前判断的是 window.SET，永远是 undefined。）"""
    for name in ("debrief.js", "party.js"):
        with open(os.path.join(E.ROOT, "seamstress", "ui", name), encoding="utf-8") as f:
            assert "W.SET" not in re.sub(r"//.*", "", f.read()), name                    # SET 是顶层 let，不是 window 的属性
    P = open_page(env, stubs(), manual=False)
    assert P.js("() => typeof SET === 'object' && !!SET.general && window.SET === undefined")
    P.js("() => { SET.general.debrief_auto = false; DEBRIEF.onState({phase: 'EndOfGame', debrief_rev: 5, debrief_new: '7302948811'}); }")
    P.p.wait_for_timeout(600)
    assert not P.js("() => DEBRIEF.isOpen()") and P.js("() => document.querySelector('#db').hidden")
    assert P.js("() => DEBRIEF._S.unread === true")
    assert P.js("() => !!document.querySelector('.db-reopen .db-knot, .db-reopen [class*=knot]')")    # 未读线结
    assert "7302948811" not in P.js("() => sessionStorage.getItem('debrief_auto_done') || ''")
    P.js("() => { SET.general.debrief_auto = true; DEBRIEF._S.newSeen = ''; DEBRIEF.onState({phase: 'EndOfGame', debrief_rev: 6, debrief_new: '7302948811'}); }")
    P.p.wait_for_function("() => DEBRIEF.isOpen() && document.querySelector('#db .db-row')", timeout=8000)
    assert not P.errs, P.errs
    P.close()


def test_new_debrief_on_music_screen_toasts(env):
    P = open_page(env, stubs(), page="music")
    P.js("() => DEBRIEF.onState({phase: 'EndOfGame', debrief_rev: 4, debrief_new: '999'})")
    assert not P.js("() => DEBRIEF.isOpen()")
    assert P.js("() => !!document.querySelector('#toast .toast-act') && document.querySelector('#toast').textContent.trim().length > 4")
    P.close()


def test_champselect_collapses_with_toast(env):
    P = open_page(env)
    show(P)
    P.js("() => DEBRIEF.onState({phase: 'ChampSelect', debrief_rev: 4, debrief_new: ''})")
    P.adv(600, 40)
    assert not P.js("() => DEBRIEF.isOpen()")
    assert P.js("() => !!document.querySelector('#toast .toast-act') && document.querySelector('#toast').textContent.trim().length > 4")
    P.close()


def test_esc_collapses_and_yields_to_modal(env):
    P = open_page(env)
    show(P)
    # 更高层的弹窗在时：Esc 不收面板
    P.js("() => { const m = document.createElement('div'); m.className = 'modal on'; m.id = 'tmpmodal'; document.body.append(m); }")
    P.p.keyboard.press("Escape"); P.adv(400, 40)
    assert P.js("() => DEBRIEF.isOpen()")
    P.js("() => document.querySelector('#tmpmodal').remove()")
    P.p.keyboard.press("Escape"); P.adv(400, 40)
    assert not P.js("() => DEBRIEF.isOpen()")
    P.close()


def test_lite_is_opacity_only(env):
    P = open_page(env, motion="lite")
    P.js("() => { DEBRIEF.open({how: 'auto'}); }")
    P.p.wait_for_function("() => document.querySelector('#db .db-all')")
    P.js("() => document.querySelector('#db .db-all').click()")
    P.p.wait_for_function("() => document.querySelector('#db .db-row')")
    props = P.js("""() => [...new Set(document.getAnimations().filter(a => a.effect.target.closest && a.effect.target.closest('#db'))
        .flatMap(a => a.effect.getKeyframes().flatMap(k => Object.keys(k).filter(x => !['offset', 'easing', 'composite', 'computedOffset'].includes(x)))))]""")
    who = P.js("""() => document.getAnimations().filter(a => a.effect.target.closest && a.effect.target.closest('#db')).map(a => [a.constructor.name, a.transitionProperty || a.animationName || "", a.effect.getTiming().duration, a.effect.target.tagName, String(a.effect.target.className.baseVal ?? a.effect.target.className), Object.keys(a.effect.getKeyframes()[0]).join()])""")
    assert set(props) <= {"opacity"}, who
    P.close()


# ---------------------------------------------------------------- 降级矩阵
@pytest.mark.parametrize("fx", ["debrief.waiting", "debrief.missing", "debrief.no_app", "debrief.old", "debrief.offline", "debrief.error",
                                "debrief.arena", "debrief.aram", "debrief.no_timeline", "debrief.no_bets", "debrief.void", "debrief.refund_all",
                                "debrief.only_duel", "debrief.penta", "debrief.long_names", "debrief.unknown", "debrief.share_hidden"])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_degraded_states_render_clean(env, fx, lang):
    P = open_page(env, stubs(debrief=fx), w=960, lang=lang)
    show(P)
    P.js("() => { const b = document.querySelector('#db .db-all'); if (b && !b.hidden) b.click(); }")
    P.adv(1500, 40)
    txt = panel_text(P)
    assert txt.strip()
    assert not RAW.search(txt), (fx, RAW.search(txt).group(0))
    assert not P.js("() => { const d = document.querySelector('#db'); return d.scrollWidth > d.clientWidth + 1; }")
    P.close()


@pytest.mark.parametrize("theme", ["", "ink", "blue-white"])
def test_title_shapes_no_bows(env, theme):
    """George 2026-12-21 称号改版：组排 / 对局称号 = 平签（.rc-tag，不标「我的」）；名人堂称号 = 燕尾缎带，「我的」= .rc-mk 竖线；任何称号里都没有蝴蝶结。"""
    P = open_page(env)
    if theme:
        P.js("(t) => { document.documentElement.dataset.theme = t; }", theme)
    P.js("() => { RECAP.names.party = id => id === 'comeback' ? '大翻盘' : ''; }")   # 夹具没有组排称号目录；每个用例新开页面，不用还原
    show(P)
    P.js("() => document.querySelector('#db .db-all').click()"); P.adv(600, 40)
    got = P.js("""() => { const db = document.querySelector('#db');
        return {tags: db.querySelectorAll('.rc-tag').length, tagMk: db.querySelectorAll('.rc-tag .rc-mk').length,
                bows: db.querySelectorAll('.rc-rib .rc-bow, .rc-tag .rc-bow').length,
                partyRib: [...db.querySelectorAll('.ln')].filter(l => l.querySelector('.rc-rib') && /组排称号|Party title/.test(l.textContent)).length,
                mkNotMine: [...db.querySelectorAll('.rc-rib .rc-mk')].filter(m => !m.closest('.rc-rib').classList.contains('mine')).length}; }""")
    assert got["tags"] > 0, got
    assert got["tagMk"] == 0 and got["bows"] == 0 and got["mkNotMine"] == 0, got
    # 平签不被截断、可读：字色与底色不同
    ok = P.js("""() => [...document.querySelectorAll('#db .rc-tag')].every(e => { const s = getComputedStyle(e);
        const tx = e.querySelector('.tx'); return s.color !== s.backgroundColor && e.offsetHeight >= 15 && (!tx || tx.scrollWidth <= tx.clientWidth + 1); })""")
    assert ok
    P.close()


def test_ribbon_api_mine_marker(env):
    P = open_page(env)
    got = P.js("""() => { const a = RECAP.ribbon('X', {mine: true, rarity: 'gold'}), b = RECAP.ribbon('Y', {}), c = RECAP.tag('Z', {button: true});
        document.body.append(a, b, c);
        const r = [!!a.querySelector('.rc-mk'), !!b.querySelector('.rc-mk'), c.tagName, c.type, !!a.querySelector('.rc-bow'),
                   getComputedStyle(a.querySelector('.rc-mk')).width, a.querySelector('.f').textContent];
        a.remove(); b.remove(); c.remove(); return r; }""")
    assert got == [True, False, "BUTTON", "button", False, "2px", "X"], got
    P.close()


@pytest.mark.parametrize("theme", ["", "ink", "blue-white"])
def test_fame_ribbon_per_title_v4(env, theme):
    """缎带 v4：全部名人堂称号逐个画一条（FAME.ribDeco）。每条都有自己的字形、data-tone（--tc）和档位类；
    T3 没有燕尾、其它有；蓝色系（rally 等）带 .cool 且面不是亮蓝（饱和度压下来）；字对面 ≥ 4.5 : 1；三主题都成立。"""
    P = open_page(env)
    if theme:
        P.js("(t) => { document.documentElement.dataset.theme = t; }", theme)
    P.p.wait_for_function("() => window.FAME && (window.FAME_CAT || FAME._F.view)")
    got = P.js("""() => {
      const ids = Object.keys(TFX_MAP.T), box = document.createElement('div'); box.style.cssText = 'position:fixed;left:0;top:0;background:var(--surface-1-solid)';
      document.body.append(box);
      const rgb = s => { const v = (s.match(/[\\d.]+/g) || []).slice(0, 3).map(Number); return /^color\\(/.test(s) ? v.map(x => x * 255) : v; };   // color-mix 算出来是 color(srgb 0–1)
      const L = c => { const f = v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }; return .2126 * f(c[0]) + .7152 * f(c[1]) + .0722 * f(c[2]); };
      const cr = (a, b) => { const [x, y] = [L(a), L(b)].sort((p, q) => p - q); return (y + .05) / (x + .05); };
      const sat = c => Math.max(...c) - Math.min(...c);          // 彩度（0–255）：原来的亮蓝缎带面 #3E5FAE = 112
      const bad = []; let cool = 0, t0cool = 0;
      for (const id of ids) {
        const r = RECAP.ribbon(id, {id, mine: id === ids[0]}); box.append(r);
        const f = r.querySelector('.f'), cs = getComputedStyle(f), bg = rgb(cs.backgroundColor), fg = rgb(cs.color);
        const tier = [...r.classList].find(c => /^t-T[0-3]$/.test(c)), tail = getComputedStyle(r, '::before').display !== 'none';
        if (!r.dataset.tone || !r.querySelector('.rc-gl') || !tier) bad.push([id, 'deco']);
        if ((tier === 't-T3') === tail) bad.push([id, 'tail', tier]);
        if (cr(bg, fg) < 4.5) bad.push([id, 'contrast', cr(bg, fg).toFixed(2)]);
        if (r.classList.contains('cool')) { cool++; if (sat(bg) > 56) bad.push([id, 'cool-sat', Math.round(sat(bg))]); }
        if (r.querySelector('.rc-bow')) bad.push([id, 'bow']);
        const film = /gradient/.test(cs.backgroundImage), tailFilm = /gradient/.test(getComputedStyle(r, '::before').backgroundImage);
        if ((tier === 't-T0') !== film) bad.push([id, 'film', tier]);                       // 只有宗师有棱彩膜（蓝色系也不能被压掉）
        if (tier === 't-T0' && !tailFilm) bad.push([id, 'tail-film']);
        if (tier === 't-T0' && r.classList.contains('cool')) t0cool++;
        r.remove();
      }
      box.remove();
      return {bad, cool, t0cool, n: ids.length};
    }""")
    assert got["n"] >= 100 and got["cool"] > 0, got
    assert not got["bad"], got["bad"][:8]
    # 蓝色系的宗师（目录里没有时造一条）：棱彩膜不能被 .cool 压掉
    t0 = P.js("""() => { const id = Object.keys(TFX_MAP.T).find(k => { const r = RECAP.ribbon(k, {id: k}); return r.classList.contains('cool'); });
        const r = RECAP.ribbon(id, {id}); r.classList.remove('t-T1', 't-T2', 't-T3'); r.classList.add('t-T0'); document.body.append(r);
        const out = [/gradient/.test(getComputedStyle(r.querySelector('.f')).backgroundImage), /gradient/.test(getComputedStyle(r, '::before').backgroundImage)]; r.remove(); return out; }""")
    assert t0 == [True, True], t0
    P.close()
