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
FILL = r"""(k) => { const s = MUSIC._S; s.pos = 200 * k; s.dur = 200; s.at = performance.now(); STAGE.commit(); STAGE.tick(performance.now(), false);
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
    S.js("() => { window.__flowHold = true; }")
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
