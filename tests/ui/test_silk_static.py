"""round9 PR-4：丝绸外观（静态）——LANDING-PLAN §1.3 / §3.1 / §5.1 / §7 PR-4；定稿 ui-alive/round12-final/silk-final。

- 真实数据（四组 15 个场景：一个关着、两个没配歌）在 1280×800 / 1440×900 / 1920×1080 × 中 / 英：没有横向滚动、#lkr 不出竖向滚动、
  卡片两两不重叠、最下一排卡片的底边在页脚花边上面（PM 备注 1：抬起的卡片不挤页脚）、舞台标题不压播放控制；
- 空场景 = 清楚的添加位：灰标题 + 青色「＋ 添加歌曲」、整张卡不变暗；
- 页脚「管理场景」只在新外观 + 配乐页出现；音量组件只有一份：丝绸在播放控制里、换回经典放回主角条；
- 丝带（wave_style=auto → 丝绸 = ribbon）真的画进 #st-cv；lite 不跑逐帧，只在进度走过半列 / 状态变了才重画（PM 裁定 7）；
- 舞台上没有剪刀；字重 800 只经 --fw-display；
- 卡片名（中 / 英）在 1280 / 1440 / 1920 一个都不截断（放不下先按 fitSong 缩字）；中文歌名（舞台 + 垂旗）不截断；经典外观下 wave_style=auto 和 bars 逐像素相同；
- 已播放的丝带填充停在播放头上（3 尺寸 × 2 主题 × 3 个进度，裁切位置 + 截图像素）；墨白组色全是金色系、关着的卡不划线、接缝把手平时不画、页脚小字形收掉（PR 171 评审）；
- timing：1440 × full + 放歌，每帧 JS（STAGE.tick 整条：进度 + 画丝带）p95 ≤ 3ms。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_stage_skeleton as SK  # noqa: E402
from ui_wait import FRAME_PROBE, frame_shortfall  # noqa: E402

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


# PM 裁定（PR 171 评审）：中文卡片名在支持的最窄档（1280×800）也一个都不许截断；英文先按 fitSong 规则缩字（stage.js fitText），也不许省略。
# 量的是文字的真实宽度（Range，含小数）对名字按钮自己的内容宽（卡片里右边那枚试听圆钮已经让出去了）。名字读页面上真的那份（SCENE_NAMES），以后改文案自动跟着测。
NAME_FIT = """(lang) => [...document.querySelectorAll('#lgroups .lg-card')].map(c => {
  const n = c.querySelector('.lg-name'), rg = document.createRange(); rg.selectNodeContents(n);
  const cn = getComputedStyle(n), a = c.querySelector('.lg-act'), ar = a.getBoundingClientRect(), nr = n.getBoundingClientRect(), cr = c.getBoundingClientRect();
  return {id: c.dataset.scene, st: c.dataset.state, t: n.textContent, want: (SCENE_NAMES[lang] || SCENE_NAMES.en)[c.dataset.scene], tw: rg.getBoundingClientRect().width,
          room: nr.width - parseFloat(cn.paddingLeft) - parseFloat(cn.paddingRight), sw: n.scrollWidth, cw: n.clientWidth, fs: parseFloat(cn.fontSize), wrap: cn.whiteSpace,
          lines: rg.getClientRects().length, inCard: nr.left >= cr.left - .5 && nr.right <= cr.right + .5,
          actClear: a.hidden || ar.width === 0 || c.dataset.state === 'empty' || ar.left >= nr.right - .5};
})"""


@pytest.mark.parametrize("w,h", [(1280, 800), (1440, 900), (1920, 1080)])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_card_names_never_truncate(env, real, w, h, lang):
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    for th in ("navy", "ink"):
        S.js("(t) => { if (t !== 'navy') document.documentElement.dataset.theme = t; STAGE.commit(); }", th)
        tok = S.js("() => parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--fs-2xl')) || 0")
        r = S.js(NAME_FIT, lang)
        assert len(r) == 15, r
        for x in r:
            assert x["t"] == x["want"], x                                  # 真的那份名字，没被改写 / 缩写
            assert x["sw"] <= x["cw"] and x["tw"] <= x["room"] + .01, (th, x)   # 没有省略号 / 溢出
            assert x["wrap"] == "nowrap" and x["lines"] == 1, (th, x)      # 不是靠折行塞进去的
            assert x["fs"] >= max(14, .74 * tok) - .01, (th, x, tok)       # 缩字最多到 max(14px, 0.74×)（fitSong）
            assert x["inCard"] and x["actClear"], (th, x)                  # 名字不压试听圆钮、不出卡片
    assert S.P.errs == []
    S.close()


# PR 171 评审 bug 2：1280 下正在放的垂旗里歌名截成「夜...」。中文歌名（舞台歌名行 + 垂旗）在支持的宽度下一律不截断；
# 放不下先缩字（最小 max(14px, 0.74×)），舞台上挤的时候让信息行先省略。夹具里再放一首长一点的中文歌名一起量
SONG_FIT = """() => { const out = []; const one = (el, k) => { const rg = document.createRange(); rg.selectNodeContents(el); const cs = getComputedStyle(el);
    out.push({k, t: el.textContent, sw: el.scrollWidth, cw: el.clientWidth, bw: el.getBoundingClientRect().width, tw: rg.getBoundingClientRect().width, lines: rg.getClientRects().length,
              fs: parseFloat(cs.fontSize), ov: cs.textOverflow, clip: el.classList.contains('st-clip')}); };
  one(document.querySelector('#st-title'), 'stage');
  const row = document.querySelector('#st-song').getBoundingClientRect(), st = document.querySelector('#stage').getBoundingClientRect();
  const p = document.querySelector('.lg-card[data-state=playing] .lg-now'); if (p) one(p, 'pennant');
  return {out, row: [row.left, row.right], stage: [st.left, st.right], fs0: parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--fs-md'))}; }"""


@pytest.mark.parametrize("w,h", [(1280, 800), (1440, 900), (1920, 1080)])
@pytest.mark.parametrize("title", ["夜航灯", "夜航灯（现场版）"])
def test_zh_song_title_never_truncates(env, real, w, h, title):
    keep = SK.SONGS["lobby"][0]
    SK.SONGS["lobby"][0] = title
    try:
        S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang="zh")
        S.polls(2)
        for th in ("navy", "ink"):
            S.js("(t) => { if (t !== 'navy') document.documentElement.dataset.theme = t; STAGE.commit(); }", th)
            r = S.js(SONG_FIT)
            ks = [x["k"] for x in r["out"]]
            assert ks == ["stage", "pennant"], r
            for x in r["out"]:
                assert x["t"] == title and not x["clip"], (th, x)
                assert x["sw"] <= x["cw"] and x["tw"] <= x["bw"] + .01 and x["lines"] == 1, (th, x)
            assert r["row"][0] >= r["stage"][0] and r["row"][1] <= r["stage"][1], r
        assert S.P.errs == []
        S.close()
    finally:
        SK.SONGS["lobby"][0] = keep


# PR 171 评审 bug 1：1920 墨白下已播放的填充只到 x≈335、播放头在 x≈727。已播放那一层（.st-cvp）由 stage.js 在写播放头的同一处裁切：
# 每个尺寸 × 主题 × 三个进度，① 裁切的右边 = 播放头中心（±1px）；② 截图上中线：播放头左边 12px 是已播放的实心亮线、右边 12px 是 25% 的暗线
FILL = r"""(k) => { window.__phPos = 200 * k; const s = MUSIC._S; s.pos = 200 * k; s.dur = 200; s.at = performance.now(); STAGE.commit(); STAGE.tick(performance.now(), false);
  const w = document.querySelector('#st-wave').getBoundingClientRect(), cv = document.querySelector('#st-cv').getBoundingClientRect(), ph = document.querySelector('.st-ph').getBoundingClientRect();
  const c = document.querySelector('.st-cvp'), m = /inset\(0px ([\d.]+)px/.exec(c ? c.style.clipPath : '');
  return {x0: w.left, w: w.width, ph: ph.left + ph.width / 2, cut: m ? w.left + w.width - parseFloat(m[1]) : null, cy: cv.top + cv.height / 2}; }"""


@pytest.mark.parametrize("w,h", [(1280, 800), (1440, 900), (1920, 1080)])
@pytest.mark.parametrize("theme", ["navy", "ink"])
def test_played_fill_matches_playhead(env, real, w, h, theme):
    import io
    from PIL import Image
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang="en")
    S.polls(2)
    if theme != "navy":
        S.js("(t) => { document.documentElement.dataset.theme = t; STAGE.commit(); }", theme)
    # 轮询每 250ms 把进度写回 30 秒：截图前要是刚好轮询一次，填充会退回去（CI 1920 navy k=.81 偶发）。让轮询带上测试的进度（同 test_playhead_never_crosses_time_labels）
    S.js("() => { window.__flowHold = true; const o = MUSIC.onState; MUSIC.onState = s => o(window.__phPos == null ? s : Object.assign(s, {pos: window.__phPos, dur: 200})); }")
    for k in (.12, .37, .81):
        r = S.js(FILL, k)
        assert r["cut"] is not None and abs(r["cut"] - r["ph"]) <= 1, (k, r)
        assert abs(r["ph"] - (r["x0"] + k * r["w"])) <= 2, (k, r)
        S.P.p.wait_for_timeout(50)
        S.js(FILL, k)                                                   # 轮询可能刚好在两次之间写过进度：截图前再对齐一次
        im = Image.open(io.BytesIO(S.P.p.screenshot())).convert("L")
        y = round(r["cy"])
        lum = lambda x: max(im.getpixel((round(x), yy)) for yy in (y - 1, y, y + 1))
        lft, rgt = lum(r["ph"] - 14), lum(r["ph"] + 14)
        assert lft >= 200 and rgt <= lft - 60, (k, theme, lft, rgt, r)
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
    S.js(FRAME_PROBE)
    r = S.js("""() => new Promise(ok => { const t = [], t0 = performance.now(), at = [], probe = __frameProbe(4000); const f = STAGE.tick;
        STAGE.tick = (now, live) => { const a = performance.now(); f(now, live); t.push(performance.now() - a); at.push(a - t0); };
        setTimeout(async () => { STAGE.tick = f; const end = performance.now() - t0; t.sort((a, b) => a - b);
          ok({n: t.length, p95: t[Math.floor(t.length * .95)], max: t[t.length - 1], at, probe: (await probe).filter(p => p <= end)}); }, 4000); })""")
    # 帧数下限：原来写死 4 秒 > 100 帧（量的是 CI 机器的帧率）；现在跟同一段时间帧探针记到的帧数比，和机器快慢无关。
    # full + 放歌每帧都 tick，但机器跟不上 60 帧时（帧间隔均值 > 22ms，index.html WS2）循环按设计隔帧画一次——所以是 40%，不是 80%
    # 探针只算到采样结束（setTimeout 到点）那一刻：探针自己要跑到 4000ms 之后的第一帧才停，隔帧画时最后一次 tick 和它能差三帧，
    # 不截掉会把「按设计隔帧」误判成「提前停了」（CPU 降速 4× 实测 3957 / 4016ms）
    short = frame_shortfall(r.pop("at"), r.pop("probe"), fraction=.4)
    # 12-30（CI-bugs review）：去掉了另一个写死的「n ≥ 20」——那也是量机器的帧数；p95 的样本量由上面跟探针走的下限保证
    assert not short and r["p95"] <= 3, (short, r)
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


# PR 171 评审：墨白的组色全进金色系（bug 7，5/5：「峡谷」「团战时刻」薄荷绿标签、绿框试听）；关掉的场景不划线（bug 10）；
# 左缘接缝把手平时不画（bug 6，热区照常能点）；页脚今日塔罗 / 设置前的小字形收掉（bug 9）
def test_ink_gold_groups_off_card_handle_footer(env, real):
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off", lang="zh")
    S.polls(2)
    S.js("() => { document.documentElement.dataset.theme = 'ink'; STAGE.commit(); }")
    r = S.js("""() => { const hue = c => { const m = c.match(/\\d+(\\.\\d+)?/g).map(Number), [r, g, b] = m.map(v => v / 255), mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
        if (!d) return {h: 0, s: 0}; let h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; h = (h * 60 + 360) % 360; return {h, s: d / (1 - Math.abs(mx + mn - 1))}; };
      const out = {};
      for (const g of ['client', 'rift', 'fight', 'result']) { const e = document.querySelector(`.lg-grp[data-group=${g}] .lg-gn`); out[g] = hue(getComputedStyle(e).backgroundColor); }
      const act = document.querySelector('.lg-card[data-state=idle] .lg-act'); out.act = hue(getComputedStyle(act).color);
      const off = document.querySelector('.lg-card[data-state=off] .lg-name'); out.deco = getComputedStyle(off).textDecorationLine;
      const sv = document.querySelector('#scr-music .seam-handle svg'); out.handle = +getComputedStyle(sv).opacity;
      const tb = document.querySelector('#tarot-btn'), rg = document.createRange(); rg.selectNodeContents(tb);
      out.tarotW = rg.getBoundingClientRect().width - tb.querySelector('span').getBoundingClientRect().width;
      return out; }""")
    for g in ("client", "rift", "fight", "result", "act"):
        h = r[g]
        assert h["s"] < .12 or 25 <= h["h"] <= 55, (g, h)                # 金 / 米白：色相 25–55°，或者几乎无彩（不是绿 / 青 / 蓝）
    assert r["deco"] == "none" and r["handle"] == 0 and r["tarotW"] <= .5, r
    assert S.js("() => { const h = document.querySelector('#scr-music .seam-handle').getBoundingClientRect(); return !!document.elementFromPoint(h.left + h.width / 2, h.top + h.height / 2).closest('.seam-handle'); }")
    S.close()


# pr4b 复比第 1 条（5/5）：左下「开始匹配时 / once you queue up」被幕布弧线穿过。幕布 SVG 里每条幕线（.sk-line：三条垂幔线 + 下摆两条）沿路径每 2px 取一个点，
# 用 getScreenCTM 换成屏幕坐标（SVG 是 preserveAspectRatio=none 拉伸的，CTM 里带着拉伸），再和 #lkr 里每个看得见的文字框（Range 的 client rects，逐行）比：
# 一个点都不许落进任何文字框（左右各放 2px、上下各 1px 的线宽余量）。真实数据 × 三个尺寸 × 两套主题 × 中 / 英，各量三个场景（大厅 + 名字长的 BP / 载入、远古龙）
CURTAIN = """() => {
  const svg = document.querySelector('#stage > .sk-cur'); if (!svg) return {err: 'no curtain'};
  const pts = [];
  for (const p of svg.querySelectorAll('path.sk-line')) {
    const L = p.getTotalLength(), M = p.getScreenCTM();
    for (let s = 0; s <= L; s += 2) { const q = p.getPointAtLength(s); pts.push([M.a * q.x + M.c * q.y + M.e, M.b * q.x + M.d * q.y + M.f, p.getAttribute('class')]); }
  }
  const boxes = [], tw = document.createTreeWalker(document.querySelector('#lkr'), NodeFilter.SHOW_TEXT);
  for (let n; (n = tw.nextNode());) {
    if (!n.textContent.trim()) continue;
    const el = n.parentElement; if (!el.checkVisibility({visibilityProperty: true, opacityProperty: true})) continue;
    // 省略号截断的字（fitTitle 缩到 0.74× 还放不下的西 / 日长名字，.st-clip）：Range 的框照旧是整串字的长度，伸出盒子的那一截根本没画出来。
    // 按沿途 overflow 不是 visible 的祖先把框裁到它的内边距盒里——量的是真正画出来的字，不是没画的那一截
    let cl = -Infinity, ct = -Infinity, cr = Infinity, cb = Infinity;
    for (let a = el; a && a !== document.body; a = a.parentElement) {
      const cs = getComputedStyle(a), b = a.getBoundingClientRect();
      if (cs.overflowX !== 'visible') { cl = Math.max(cl, b.left + a.clientLeft); cr = Math.min(cr, b.left + a.clientLeft + a.clientWidth); }
      if (cs.overflowY !== 'visible') { ct = Math.max(ct, b.top + a.clientTop); cb = Math.min(cb, b.top + a.clientTop + a.clientHeight); }
    }
    const rg = document.createRange(); rg.selectNodeContents(n);
    for (const q of rg.getClientRects()) {
      const r = [Math.max(q.left, cl), Math.max(q.top, ct), Math.min(q.right, cr), Math.min(q.bottom, cb)];
      if (r[2] > r[0] && r[3] > r[1]) boxes.push({t: n.textContent.trim().slice(0, 40), r, cut: r[2] < q.right - .5 || r[0] > q.left + .5});
    }
  }
  const hits = [];
  for (const b of boxes) { const [l, t, r, bt] = b.r, h = pts.find(([x, y]) => x >= l - 2 && x <= r + 2 && y >= t - 1 && y <= bt + 1);
    if (h) hits.push({t: b.t, box: b.r.map(Math.round), at: [Math.round(h[0]), Math.round(h[1]), h[2]]}); }
  return {pts: pts.length, boxes: boxes.length, texts: boxes.map(b => b.t), cut: boxes.filter(b => b.cut).map(b => b.t), hits};
}"""


# 12-31（PM）：原来只量 1280 / 1440 / 1920 × 中 / 英，960 / 1024 的英 / 日长名字（「Draft / Loading」「ピック / ロード」）静止时压过左边幕线 83–100px 没量到。
# 现在量画幕布的每一档（960 / 1024 起；720 档不画幕布）× 五种语言 × 三套主题，场景加上各语言最长的名字（匹配中、首杀、团灭）。
# 省略号截断的长名字只量画出来的那一截（CURTAIN 里按 overflow 裁框）；西 / 日里确实有截断的，量法要真的裁到过（cut 非空），证明那一步在起作用
@pytest.mark.parametrize("w,h", [(960, 680), (1024, 768), (1280, 800), (1440, 900), (1920, 1080)])
@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
def test_no_text_crosses_curtain_lines(env, real, w, h, lang):
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    cut = set()
    for scene in ("lobby", "matchmaking", "champ_select", "first_blood", "elder_dragon", "enemy_wipe"):
        if scene != "lobby":
            S.cur.update(playing=scene, song=SK.sid(scene, 0), paused=False)
            S.polls(2)
        for th in ("navy", "ink", "blue-white"):
            S.js("(t) => { document.documentElement.dataset.theme = t === 'navy' ? '' : t; STAGE.commit(); }", th)
            r = S.js(CURTAIN)
            assert r.get("pts", 0) > 1000 and r["boxes"] > 30, r
            names = {"zh": ("开始匹配时", "0:00", "3:20"), "en": ("once you queue up", "0:00", "3:20")}.get(lang, ("0:00", "3:20")) if scene == "lobby" else ("0:00",)
            for x in names:                                                # 被量的文字里真的有左下那几句和两端的时间
                assert x in r["texts"], (x, r["texts"])
            assert S.js("() => document.querySelector('#st-name').textContent") in r["texts"]   # 场景大字在被量的文字里
            assert r["hits"] == [], (scene, th, r["hits"])
            cut.update(r["cut"])
    if lang in ("es", "ja"):                                               # 「Enemigos aniquilados」「ファーストブラッド」每一档都缩到 0.74× 还放不下、省略
        assert cut, lang
    # 量法有分辨力：把舞台内容的让位撤掉（回到 --padx），同一个量法要量出交叉
    S.js("() => { document.querySelector('#lkr').style.setProperty('--stx', '64px'); document.querySelector('#lkr').style.setProperty('--sth', '64px'); STAGE.commit(); }")
    S.P.p.wait_for_timeout(100)
    assert S.js(CURTAIN)["hits"], "撤掉让位后应当量出交叉"
    assert S.P.errs == []
    S.close()


# pr4b 复比第 2 条（4/5）：「正在播放 · 01 / 03」点号左边比右边宽（flex 吃掉了 ::before 的行首空格，又叠上 14px gap）。
# 逐像素量：眉标截两张（字照常 / 字透明），变了的像素按列投影，找出点号那一段（在「正在播放」的字和「01」之间），左右两段空白差 ≤ 2px。五种语言都量
EB_BOX = """() => { const e = document.querySelector('#st-eb'); e.querySelector('.st-grp').style.visibility = 'hidden';
  const kk = document.querySelector('#st-eb .st-kk'), ord = document.querySelector('#st-eb .st-ord');
  const a = document.createRange(); a.selectNodeContents(kk); const b = document.createRange(); b.setStart(ord.firstChild, 0); b.setEnd(ord.firstChild, 1);
  const r = e.getBoundingClientRect(); return {box: [r.left, r.top, r.width, r.height], kkR: a.getBoundingClientRect().right, ordL: b.getBoundingClientRect().left,
  ord: ord.textContent, before: getComputedStyle(ord, '::before').content}; }"""


@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
def test_eyebrow_separator_even(env, lang):
    import io

    import numpy as np
    from PIL import Image
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off", lang=lang)
    S.polls(2)
    r = S.js(EB_BOX)
    assert r["ord"] == "01 / 03" and r["before"] == '" · "', r            # 和别处同一个分隔写法：空格 · 空格
    x, y, w, h = r["box"]
    clip = {"x": x - 4, "y": y, "width": w + 8, "height": h}
    on = np.asarray(Image.open(io.BytesIO(S.P.p.screenshot(clip=clip))).convert("L"), dtype=np.int16)
    S.js("() => { document.querySelector('#st-eb').style.color = 'transparent'; }")
    off = np.asarray(Image.open(io.BytesIO(S.P.p.screenshot(clip=clip))).convert("L"), dtype=np.int16)
    ink = (np.abs(on - off) > 24).any(axis=0)
    runs, i = [], 0
    while i < len(ink):
        if ink[i]:
            j = i
            while j + 1 < len(ink) and ink[j + 1]:
                j += 1
            runs.append((i + clip["x"], j + 1 + clip["x"]))
            i = j + 1
        else:
            i += 1
    dot = [k for k, (a, b) in enumerate(runs) if a >= r["kkR"] - 6 and b <= r["ordL"] + 1]
    assert len(dot) == 1 and 0 < dot[0] < len(runs) - 1, (runs, r)
    k = dot[0]
    left, right = runs[k][0] - runs[k - 1][1], runs[k + 1][0] - runs[k][1]
    # 量的是墨迹之间的空白，含字形自带的侧边距（「中」「放」和「0」的侧边距不一样，最多差 2px）；修之前左边比右边宽 10px 以上
    assert left > 2 and right > 2 and abs(left - right) <= 2, (lang, left, right, runs, r)
    assert S.P.errs == []
    S.close()


# pr4b 复比第 3 条（4/5）：页脚「Manage scenes」吃了 .btn 的 .08em，比另外三项宽、还小一号。四项同一字号、同一字距；skill §2.4：英 / 西 ≤ .08em（这里 .02em），中 / 日 / 韩 .08em
FOOT = """() => [...document.querySelectorAll('footer .bar > .btn:not(.dbg)')].filter(b => b.getBoundingClientRect().width > 0).map(b => {
  const t = b.querySelector(':scope > span') || b, cs = getComputedStyle(t), fs = parseFloat(cs.fontSize);
  return {t: t.textContent.trim(), fs, em: cs.letterSpacing === 'normal' ? 0 : parseFloat(cs.letterSpacing) / fs}; })"""


@pytest.mark.parametrize("lang,em", [("en", .02), ("es", .02), ("zh", .08), ("ja", .08), ("ko", .08)])
def test_footer_items_same_size_and_tracking(env, lang, em):
    S = SK.Stage(env, look="silk", motion="off", lang=lang)
    r = S.js(FOOT)
    assert len(r) == 4, r
    assert len({x["fs"] for x in r}) == 1, r
    for x in r:
        assert abs(x["em"] - em) < .005, (lang, x)
    S.close()


# pr4b 复比第 6 条（3/5）：音量条前写「本地音乐 / Local music」像在给滑条起名。丝绸里看得见的那句 = 「音量」（定稿）；外接播放器时照旧「外部播放器」；
# 读屏名字（滑条 aria-label + 静音键 aria-describedby）两种都说清是哪个音量；换回经典，小字回到「本地音乐」
VCAP = """(ext) => { MUSIC.onState({playing: 'lobby', track: 'X', bpm: 118, pos: 40, dur: 192, game: true, external: ext});
  const v = document.querySelector('.ms-vol'), cap = v.querySelector('.ms-vcap'), sp = [...cap.children], vis = sp.find(s => getComputedStyle(s).visibility !== 'hidden');
  return {cap: vis && vis.textContent, aria: v.querySelector('.ms-vtr').getAttribute('aria-label'), sr: document.getElementById('ms-vcap-sr').textContent,
          desc: v.querySelector('.ms-mute').getAttribute('aria-describedby'), inStage: !!v.closest('#stage')}; }"""


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_volume_caption_says_volume(env, lang):
    S = SK.Stage(env, look="silk", motion="off", lang=lang)
    want = {"zh": ("音量", "本地音乐音量", "外部播放器", "外部播放器音量", "本地音乐"),
            "en": ("Volume", "Local music volume", "External player", "External player volume", "Local music")}[lang]
    r = S.js(VCAP, False)
    assert r["inStage"] and r["cap"] == want[0] and r["aria"] == want[1] and r["sr"] == want[1] and r["desc"] == "ms-vcap-sr", r
    r = S.js(VCAP, True)
    assert r["cap"] == want[2] and r["aria"] == want[3] and r["sr"] == want[3], r
    S.js("() => LOOK.apply('', {instant: true})")
    r = S.js(VCAP, False)
    assert not r["inStage"] and r["cap"] == want[4] and r["aria"] == want[1], r
    assert S.P.errs == []
    S.close()


# 「1 songs」由 PR 172 修（t() 在 vars.n === 1 时取 songs_n_1）。丝绸卡片的状态行必须走 tr('songs_n', {n: 数字})，才能自动用上那份修复：
# 记下提交时每次 songs_n 的参数，全是数字、和卡片上的首数一致，且一首的那张卡片文字 = t('songs_n', {n: 1}) 拼出来的那句
def test_card_song_count_goes_through_songs_n(env, real):
    S = SK.Stage(env, look="silk", motion="off", lang="en")
    S.polls(2)
    r = S.js("""() => { const t0 = window.t, calls = []; window.t = (k, v) => { if (k === 'songs_n') calls.push(v && v.n); return t0(k, v); };
        try { STAGE.commit(); } finally { window.t = t0; }
        const one = document.querySelector('.lg-card[data-scene="first_blood"] .lg-st').textContent;
        return {calls, one, want: t0('kind_playlist') + ' · ' + t0('songs_n', {n: 1})}; }""")
    assert r["calls"] and all(isinstance(n, (int, float)) and not isinstance(n, bool) for n in r["calls"]), r
    assert 1 in r["calls"] and r["one"] == r["want"], r
    S.close()


# pr4c 盲比合并前第 1 条（3/5）：1280 宽时播放头竖线（.st-ph，上下各伸出波形 10px）往下穿过时间标签「1:14」。竖线只在波形里（往下不伸进标签行），
# 和任何一个看得见的时间标签（0:00 / 播放头时间 / 3:20）的字形框都不相交，留 ≥ 2px。再用截图核对：把播放头藏掉前后，标签框里的像素一个都不变。
# 3 尺寸 × 3 主题 × 中 / 英 / 日 × 5 个进度（含两端：两端标签让位时，播放头时间贴在边上）
PH_TL = r"""(k) => { window.__phPos = 200 * k; const s = MUSIC._S; s.pos = 200 * k; s.dur = 200; s.at = performance.now(); STAGE.commit(); STAGE.tick(performance.now(), false);
  const ph = document.querySelector('.st-ph').getBoundingClientRect(), out = [];
  for (const e of document.querySelectorAll('#st-wave .st-tl')) {
    if (!e.textContent || e.classList.contains('st-yield') || +getComputedStyle(e).opacity === 0) continue;
    const g = document.createRange(); g.selectNodeContents(e); const r = g.getBoundingClientRect();
    out.push({t: e.textContent, l: r.left, r: r.right, top: r.top, bot: r.bottom});
  }
  return {ph: {l: ph.left, r: ph.right, top: ph.top, bot: ph.bottom}, tl: out}; }"""


@pytest.mark.parametrize("w,h", [(1280, 800), (1440, 900), (1920, 1080)])
@pytest.mark.parametrize("lang", ["zh", "en", "ja"])
def test_playhead_never_crosses_time_labels(env, real, w, h, lang):
    import io

    import numpy as np
    from PIL import Image
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    # 轮询照常走（每 250ms 把进度写回 30 秒）：截图前后进度要一样，所以让轮询带上测试的进度
    S.js("() => { window.__flowHold = true; const o = MUSIC.onState; MUSIC.onState = s => o(window.__phPos == null ? s : Object.assign(s, {pos: window.__phPos, dur: 200})); }")
    for th in ("navy", "ink", "blue-white"):
        S.js("(t) => { document.documentElement.dataset.theme = t === 'navy' ? '' : t; if (t === 'navy') delete document.documentElement.dataset.theme; STAGE.commit(); }", th)
        for k in (.003, .12, .37, .81, .997):
            r = S.js(PH_TL, k)
            p, tls = r["ph"], r["tl"]
            assert any(x["l"] - 1 <= (p["l"] + p["r"]) / 2 <= x["r"] + 1 for x in tls), (th, k, r)   # 播放头时间就在播放头下面（量法真的量到了它）
            for x in tls:
                if p["l"] < x["r"] and x["l"] < p["r"]:
                    assert p["bot"] <= x["top"] - 2, (w, lang, th, k, x, p)
            # 截图：播放头藏掉前后，每个标签框里的像素不变（包括线结的光晕）
            S.P.p.wait_for_timeout(30)
            r = S.js(PH_TL, k)
            shots = []
            for vis in ("", "hidden"):
                S.js("(v) => { document.querySelector('.st-ph').style.visibility = v; }", vis)
                im = np.asarray(Image.open(io.BytesIO(S.P.p.screenshot())).convert("L"), dtype=np.int16)
                shots.append(im)
            for x in r["tl"]:
                y0, y1, x0, x1 = int(x["top"]), int(np.ceil(x["bot"])), int(x["l"]), int(np.ceil(x["r"]))
                d = np.abs(shots[0][y0:y1, x0:x1] - shots[1][y0:y1, x0:x1]).max()
                assert d <= 8, (w, lang, th, k, x["t"], int(d))
    assert S.P.errs == []
    S.close()


# pr4c 盲比合并前第 2 条（5/5）：顶栏「战报 关」中间只有一个窄空格，读成「战报关」，像坏掉的开关。关着的写法和开着（「战报 · #频道」）、
# 客户端芯片（「客户端 · 阶段」）、没发出去（「· 上局没发出去」）同一个分隔：名字 + 「 · 」 + 状态。五种语言：① 字面 = 开着那句的前缀 + 状态；
# ② 渲染后名字最后一个字和状态第一个字之间的空白 ≥ 10px，中间正好有一个看得见的点号墨迹（截图逐列量，不靠字面）
DC_OFF = """() => { const c = document.querySelector('#c-dc'), l = document.querySelector('#dc-l'), s = l.textContent, on = t('dc_chip_on', {x: '\\u0001'});
  const pre = on.slice(0, on.indexOf('\\u0001')), n = l.firstChild, rg = (a, b) => { const r = document.createRange(); r.setStart(n, a); r.setEnd(n, b); return r.getBoundingClientRect(); };
  const a = rg(0, pre.trimEnd().length - (pre.trimEnd().endsWith('·') ? 1 : 0)), lab = pre.replace(/[\\s·]+$/, ''), k = s.startsWith(pre) ? pre.length : lab.length + 1;
  const b = rg(Math.min(k, s.length), s.length), lr = rg(0, lab.length), box = c.getBoundingClientRect();
  return {s, pre, on: c.classList.contains('on'), aria: c.getAttribute('aria-label'), lab: [lr.left, lr.right], st: [b.left, b.right], box: [box.left, box.top, box.width, box.height]}; }"""


@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
def test_report_chip_off_label_and_state_separate(env, lang):
    import io

    import numpy as np
    from PIL import Image
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off", lang=lang)
    S.polls(2)
    r = S.js(DC_OFF)
    assert not r["on"] and r["s"] == S.js("() => t('dc_chip_off')") and r["aria"] == r["s"], r
    gap = r["st"][0] - r["lab"][1]
    assert gap >= 10, (lang, "名字和状态之间只有 %.1fpx" % gap, r["s"])
    assert r["pre"].endswith(" · ") and r["s"].startswith(r["pre"]) and len(r["s"]) > len(r["pre"]), r     # 名字 + 「 · 」 + 状态，和开着同一个前缀
    # 截图：名字和状态之间那段（不含两边的字）里有且只有一段墨迹 = 点号
    x0, y, w, h = r["box"]
    clip = {"x": r["lab"][1] + 1, "y": y + 2, "width": max(1, r["st"][0] - r["lab"][1] - 2), "height": h - 4}
    on = np.asarray(Image.open(io.BytesIO(S.P.p.screenshot(clip=clip))).convert("L"), dtype=np.int16)
    S.js("() => { document.querySelector('#dc-l').style.color = 'transparent'; }")
    off = np.asarray(Image.open(io.BytesIO(S.P.p.screenshot(clip=clip))).convert("L"), dtype=np.int16)
    ink = (np.abs(on - off) > 24).any(axis=0)
    runs = int(ink[0]) + int(np.sum(ink[1:] & ~ink[:-1]))
    assert runs == 1, (lang, runs, ink.astype(int).tolist(), r)
    assert S.P.errs == []
    S.close()
