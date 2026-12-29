"""round9 PR-4：丝绸外观（静态）——LANDING-PLAN §1.3 / §3.1 / §5.1 / §7 PR-4；定稿 ui-alive/round12-final/silk-final。

- 真实数据（四组 15 个场景：一个关着、两个没配歌）在 1280×800 / 1440×900 / 1920×1080 × 中 / 英：没有横向滚动、#lkr 不出竖向滚动、
  卡片两两不重叠、最下一排卡片的底边在页脚花边上面（PM 备注 1：抬起的卡片不挤页脚）、舞台标题不压播放控制；
- 空场景 = 清楚的添加位：灰标题 + 青色「＋ 添加歌曲」、整张卡不变暗；
- 页脚「管理场景」只在新外观 + 配乐页出现；音量组件只有一份：丝绸在播放控制里、换回经典放回主角条；
- 丝带（wave_style=auto → 丝绸 = ribbon）真的画进 #st-cv；lite 不跑逐帧，只在进度走过半列 / 状态变了才重画（PM 裁定 7）；
- 舞台上没有剪刀；字重 800 只经 --fw-display；
- 中文卡片名在 1280 / 1440 / 1920 一个都不截断（PM 裁定，PR 171 评审）；经典外观下 wave_style=auto 和 bars 逐像素相同（同上）；
- timing：1440 × full + 放歌，每帧 JS（STAGE.tick 整条：进度 + 画丝带）p95 ≤ 3ms。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_stage_skeleton as SK  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

REAL_GROUPS = [("client", ["lobby", "matchmaking", "champ_select"]),
               ("rift", ["rift", "first_blood", "dragon", "voidgrubs", "baron", "elder_dragon"]),
               ("fight", ["pentakill", "last_alive", "ally_wipe", "enemy_wipe"]), ("result", ["victory", "defeat"])]
REAL_SONGS = {"lobby": ["夜航灯", "Glass Harbor", "Paper Lanterns"], "matchmaking": ["Queue Pop", "Ready Check"],
              "champ_select": ["Draft Ink", "Loading Seam", "Warp"], "rift": [], "first_blood": ["First Thread"], "dragon": ["Ember Run", "Kiln"],
              "voidgrubs": ["Grub Hop"], "baron": ["Purple Hand", "Nashor"], "elder_dragon": ["Elder Flame"], "pentakill": ["Five Needles"],
              "last_alive": ["Lone Spool"], "ally_wipe": [], "enemy_wipe": ["Clean Sweep", "Ace"], "victory": ["Warp & Weft"], "defeat": []}
REAL_OFF = {"ally_wipe"}


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


@pytest.fixture
def real():
    """把骨架测试的夹具换成真实规模（四组 15 个场景），测完换回去。"""
    keep = (list(SK.GROUPS), dict(SK.SONGS), set(SK.OFF), dict(SK.PHASE))
    SK.GROUPS[:] = REAL_GROUPS
    SK.SONGS.clear(); SK.SONGS.update(REAL_SONGS)
    SK.OFF.clear(); SK.OFF.update(REAL_OFF)
    for k in REAL_SONGS:
        SK.PHASE.setdefault(k, "InProgress")
    yield
    SK.GROUPS[:] = keep[0]
    SK.SONGS.clear(); SK.SONGS.update(keep[1])
    SK.OFF.clear(); SK.OFF.update(keep[2])
    SK.PHASE.clear(); SK.PHASE.update(keep[3])


LAYOUT = """() => {
  const R = e => e.getBoundingClientRect(), lkr = document.querySelector('#lkr'), sc = document.querySelector('#screens');
  const cards = [...document.querySelectorAll('#lgroups .lg-card')].map(c => ({id: c.dataset.scene, r: R(c)}));
  const hit = (a, b) => a.left < b.right - .5 && b.left < a.right - .5 && a.top < b.bottom - .5 && b.top < a.bottom - .5;
  const over = [];
  for (let i = 0; i < cards.length; i++) for (let j = i + 1; j < cards.length; j++) if (hit(cards[i].r, cards[j].r)) over.push([cards[i].id, cards[j].id]);
  const ft = R(document.querySelector('footer'));
  const name = R(document.querySelector('#st-name')), ctl = R(document.querySelector('#stage .st-ctl'));
  const low = Math.max(...cards.map(c => c.r.bottom));
  return {cards: cards.length, over, doc: [document.documentElement.scrollWidth, innerWidth],
          lkrX: [lkr.scrollWidth, lkr.clientWidth], lkrY: [lkr.scrollHeight, lkr.clientHeight],
          low, ftTop: ft.top, screensBottom: R(sc).bottom, nameCtl: hit(name, ctl)};
}"""


@pytest.mark.parametrize("w,h", [(1280, 800), (1440, 900), (1920, 1080)])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_layout_real_data(env, real, w, h, lang):
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    for th in ("navy", "ink"):
        S.js("(t) => { if (t !== 'navy') document.documentElement.dataset.theme = t; STAGE.commit(); }", th)
        r = S.js(LAYOUT)
        assert r["cards"] == 15 and not r["over"] and not r["nameCtl"], r
        assert r["doc"][0] <= r["doc"][1] and r["lkrX"][0] <= r["lkrX"][1] and r["lkrY"][0] <= r["lkrY"][1] + 1, r
        assert r["low"] <= r["ftTop"] - 10, r              # 页脚花边压在页脚上沿往上 10px：最下一排卡片的底边要在它上面
    assert S.P.errs == []
    S.close()


# PM 裁定（PR 171 评审）：中文卡片名在支持的最窄档（1280×800）也一个都不许截断；英文可以截断（悬停 title 看全名）。
# 量的是文字的真实宽度（Range，含小数）对卡片内容宽减去任何状态下最大的内边距（正在放 / 没配歌 = 左右各 10px）：
# 卡片宽只和窗口、卡片数有关、和状态无关（§5.1），所以哪张卡换成正在放也放得下。名字读页面上真的那份（SCENE_NAMES.zh），以后改文案自动跟着测。
NAME_FIT = """() => [...document.querySelectorAll('#lgroups .lg-card')].map(c => {
  const n = c.querySelector('.lg-name'), rg = document.createRange(); rg.selectNodeContents(n);
  const cc = getComputedStyle(c), cn = getComputedStyle(n);
  const room = c.getBoundingClientRect().width - 20 - parseFloat(cn.paddingLeft) - parseFloat(cn.paddingRight);
  return {id: c.dataset.scene, t: n.textContent, want: SCENE_NAMES.zh[c.dataset.scene], tw: rg.getBoundingClientRect().width, room,
          sw: n.scrollWidth, cw: n.clientWidth, fs: parseFloat(cn.fontSize), wrap: cn.whiteSpace, lines: rg.getClientRects().length};
})"""


@pytest.mark.parametrize("w,h", [(1280, 800), (1440, 900), (1920, 1080)])
def test_zh_card_names_never_truncate(env, real, w, h):
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang="zh")
    S.polls(2)
    tok = S.js("() => parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--fs-2xl')) || 0")
    for th in ("navy", "ink"):
        S.js("(t) => { if (t !== 'navy') document.documentElement.dataset.theme = t; STAGE.commit(); }", th)
        r = S.js(NAME_FIT)
        assert len(r) == 15, r
        for x in r:
            assert x["t"] == x["want"], x                                  # 真的那份中文名，没被改写 / 缩写
            assert x["sw"] <= x["cw"] and x["tw"] <= x["room"] + .01, (th, x)   # 没有省略号 / 溢出，正在放的内边距下也放得下
            assert x["wrap"] == "nowrap" and x["lines"] == 1, (th, x)      # 不是靠折行塞进去的
            assert x["fs"] >= max(14, .74 * tok), (th, x, tok)             # 不低于批准的字号（fitTitle 式缩字最多到 max(14px, 0.74×)）
    assert S.P.errs == []
    S.close()


def test_empty_scene_is_add_slot_not_dimmed(env, real):
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off")
    S.polls(2)
    r = S.js("""() => { const c = document.querySelector('.lg-card[data-scene="rift"]'), a = c.querySelector('.lg-act'), n = c.querySelector('.lg-name');
        const cs = getComputedStyle(c), ca = getComputedStyle(a), cn = getComputedStyle(n), root = getComputedStyle(document.documentElement);
        return {st: c.dataset.state, text: a.textContent, vis: !a.hidden && ca.display !== 'none', op: +cs.opacity, filter: cs.filter,
                act: ca.color, hi: root.getPropertyValue('--stage-hi').trim(), nm: cn.color, txt: root.getPropertyValue('--text').trim()}; }""")
    assert r["st"] == "empty" and r["text"] == "＋ 添加歌曲" and r["vis"] and r["op"] == 1 and r["filter"] == "none", r
    S.close()


def test_footer_manage_only_new_look_on_music(env):
    S = SK.Stage(env, look="silk", motion="off")
    vis = "() => { const b = document.querySelector('#ft-manage'); return !!b && !b.hidden && b.getBoundingClientRect().width > 0; }"
    assert S.js(vis) is True
    S.js("() => NAV.go('party', 'click')")
    S.P.p.wait_for_function("() => NAV.page === 'party'")
    assert S.js(vis) is False
    S.js("() => NAV.go('music', 'click')")
    S.P.p.wait_for_function("() => NAV.page === 'music'")
    assert S.js(vis) is True
    S.js("() => LOOK.apply('', {instant: true})")
    assert S.js(vis) is False
    S.close()


def test_volume_is_one_component_that_moves(env):
    S = SK.Stage(env, look="silk", motion="off")
    where = """() => { const v = document.querySelectorAll('.ms-vol'); return {n: v.length, stage: !!v[0].closest('#stage .st-ctl'),
        strip: !!v[0].closest('#mstrip'), w: v[0].getBoundingClientRect().width}; }"""
    r = S.js(where)
    assert r["n"] == 1 and r["stage"] and not r["strip"] and r["w"] > 100, r
    S.js("() => LOOK.apply('', {instant: true})")
    r = S.js(where)
    assert r["n"] == 1 and r["strip"] and not r["stage"], r
    S.js("() => LOOK.apply('silk', {instant: true})")
    r = S.js(where)
    assert r["n"] == 1 and r["stage"], r
    S.close()


def test_ribbon_draws_and_lite_redraws_only_on_half_column(env):
    S = SK.Stage(env, look="silk", motion="lite")
    S.P.p.wait_for_function("() => MUSIC._SG.draws > 0")
    assert S.js("() => MUSIC.stageStyle('silk')") == "ribbon"
    assert S.js("() => MUSIC.stageStyle('')") == "bars"          # 经典的 auto 还是原来的柱子
    d0 = S.js("() => MUSIC._SG.draws")
    S.P.p.wait_for_timeout(2000)
    d1 = S.js("() => MUSIC._SG.draws")
    # 曲长 200s、104 列：半列 ≈ 0.96s → 2s 里最多重画 2–3 次；绝不是逐帧（PM 裁定 7）
    assert d1 - d0 <= 3, (d0, d1)
    on = S.js("""() => { const c = document.querySelector('#st-cv'), px = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let n = 0; for (let i = 3; i < px.length; i += 4) if (px[i]) n++; return n / (px.length / 4); }""")
    assert on > .05, on
    S.close()


def test_no_scissors_on_stage_and_display_weight_via_token(env):
    S = SK.Stage(env, look="silk", motion="off")
    r = S.js("""() => { const st = document.querySelector('#lkr');
        const sc = [...st.querySelectorAll('img,use,svg,[class*="shear"],[class*="sciss"]')].filter(e =>
            /shear|sciss/i.test((e.getAttribute('src') || '') + (e.getAttribute('href') || '') + (e.getAttribute('class') || '')));
        return {sc: sc.length, fw: getComputedStyle(document.documentElement).getPropertyValue('--fw-display').trim()}; }""")
    assert r["sc"] == 0 and r["fw"] == "800", r
    S.close()
    # 丝绸的 CSS 里字重只走 token：没有 font-weight 字面量（800 只经 --fw-display）
    css = open(os.path.join(SK.UI, "index.html"), encoding="utf-8").read()
    a = css.index("/* ===== round9 PR-4：丝绸外观")
    b = css.index("/* N-4：", a)
    import re
    lit = re.findall(r"font-weight:\s*(?!var\()[^;}]+", css[a:b])
    assert lit == [], lit


@pytest.mark.timing
def test_per_frame_js_under_3ms_at_1440(env):
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="full")
    S.P.p.wait_for_function("() => MUSIC._SG.draws > 5")
    r = S.js("""() => new Promise(ok => { const t = []; const f = STAGE.tick;
        STAGE.tick = (now, live) => { const a = performance.now(); f(now, live); t.push(performance.now() - a); };
        setTimeout(() => { STAGE.tick = f; t.sort((a, b) => a - b); ok({n: t.length, p95: t[Math.floor(t.length * .95)], max: t[t.length - 1]}); }, 4000); })""")
    assert r["n"] > 100 and r["p95"] <= 3, r
    S.close()


# PM 裁定（PR 171 评审）：经典外观（data-look 为空）下 wave_style=auto 画出来和 bars 逐像素一样。
# 冻结时钟 = 测试自己给 MUSIC.tick 递 now（index.html 的 rAF 和轮询都停掉，见 test_bg_wave.page）；同一首歌、同一份种子：
# 每一轮先把音浪的模拟状态（WV 的标量 + 高度）恢复到同一份快照、清掉种子让它按同一个歌名重新播种，再推同样的 12 帧 + 一张暂停的平静帧。
WAVE_RUN = """(style) => {
  const WV = MUSIC._WV, S = MUSIC._S, c = document.getElementById('ms-wave'), x = c.getContext('2d');
  if (!window.__wv0) window.__wv0 = Object.fromEntries(['t', 'bPrev', 'beats', 'bAt', 'bPer', 'kick', 'snare', 'kAmp'].map(k => [k, WV[k]]));
  Object.assign(WV, window.__wv0); WV.seed = ''; WV.stillKey = ''; WV.last = null; WV.settling = false;
  SET.general.wave_style = style; S.paused = false;
  const frames = [], grab = () => { const d = x.getImageData(0, 0, c.width, c.height).data; let hsh = 2166136261, on = 0;
    for (let i = 0; i < d.length; i++) { hsh ^= d[i]; hsh = Math.imul(hsh, 16777619); } for (let i = 3; i < d.length; i += 4) if (d[i]) on++;
    return {hsh: hsh >>> 0, on, px: Array.from(d.subarray(0, 4096))}; };
  for (let i = 0; i < 12; i++) { MUSIC.tick(10000 + i * 1000 / 60, {energy: .7, pulse: i % 4 ? .5 : .9, accent: '#E8C77A'}); frames.push(grab()); }
  S.paused = true; MUSIC.tick(10000 + 12 * 1000 / 60, {energy: .7, pulse: .8, accent: '#E8C77A', once: true}); MUSIC.waveRestyle(); frames.push(grab());
  S.paused = false;
  return {look: document.documentElement.dataset.look || '', classic: MUSIC.stageStyle(''), w: c.width, h: c.height, frames};
}"""


def test_classic_auto_draws_pixel_identical_to_bars(env):
    import test_bg_wave as BW
    P = BW.page(env)
    P.js("() => LOOK.apply('', {instant: true})")
    P.p.wait_for_function("() => document.getElementById('ms-wave') && document.getElementById('ms-wave').width > 0")
    bars = P.js(WAVE_RUN, "bars")
    auto = P.js(WAVE_RUN, "auto")
    again = P.js(WAVE_RUN, "bars")
    line = P.js(WAVE_RUN, "line")
    assert auto["look"] == "" and auto["classic"] == "bars" and auto["w"] > 0, {k: auto[k] for k in ("look", "classic", "w", "h")}
    assert all(f["on"] > 0 for f in bars["frames"])                     # 真的画了东西（不是两张空画布相等）
    assert [f["hsh"] for f in again["frames"]] == [f["hsh"] for f in bars["frames"]]   # 同一画法重跑一遍逐帧相同：比对本身是确定的
    assert [f["hsh"] for f in line["frames"]] != [f["hsh"] for f in bars["frames"]]    # 换个画法比得出来不同：比对有分辨力
    for i, (a, b) in enumerate(zip(auto["frames"], bars["frames"])):
        assert a["hsh"] == b["hsh"] and a["on"] == b["on"] and a["px"] == b["px"], i
    assert not P.errs
    P.close()
