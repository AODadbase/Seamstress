"""titleslide（PM 01-02 裁定；原型 ui-alive/motion/title-proto/v2/，评审 ui-critic/reviews/title-proto-v2-motion.md 首选 0.30H）：丝绸换场景时大字平移进场。

合同（silk_fx.js 7b.）：
- 字照旧在数据帧硬切（同一个节点、只有新字、不写透明度 / 遮罩 / 裁切），只多一个行内 transform = translateX，从 −offset 到 0，--d-fast --ease-out；
  数据帧正好画在 −offset，之后每帧往回走，走完行内 transform 清掉。大字下面那道平针（.sx-th）按静止位置量，不跟着平移。
- 只在 full + 换场景（按下换场景、系统自己换场景）；换歌、lite / off 照旧硬切（逐帧合同在 test_silk_wave_title.test_title_hard_cut_contract）。
- offset = min(0.30 × H, 行框到幕线的余量 − 14px)；夹过以后 < max(0.15 × H, 30px) 就不平移（硬切；30px 下限是 PM 01-02 追加的）。H = 大字自己的字体在 canvas 上量：
  有汉字 / 假名 / 谚文取「口」的字面高，纯拉丁取大写 H 的高。720 档不画幕线：余量量到舞台左沿。
- 总开关 TITLE_SLIDE = false：和硬切一样。打断（第二次按下在平移中途）走 sceneFx 同一条 finish：终态清掉，不留 transform。

这里的期望值都由测试自己独立量（canvas 字高、幕线取点同 test_silk_static.CURTAIN），不读产品算出来的数。
测试自己喂状态（OWN + STALL_POLL），共享时钟冻结（__moManual / __moAdv）逐帧推，同 test_silk_wave_title。"""
import math
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_silk_wave_title as WT  # noqa: E402
import test_stage_skeleton as SK  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

STEP = WT.STEP
DATA_AT = WT.DATA_AT
K, KMIN, KMIN_PX, GAP = .30, .15, 30, 14   # 位移系数、不平移的下限（× H）、不平移的下限（px）、幕线留白（px）：PM 01-02 裁定的数
FX_PATH = os.path.join(E.UI, "silk_fx.js")
SWITCH = "const TITLE_SLIDE = true;"

# 每帧：大字的文字、computed transform 里的 tx、行内样式、文字框、大字下平针的位置、产品记下的量法（只用来核对，不当期望值）
PROBE = """() => { const e = STAGE._ST.el, n = e.name, cs = getComputedStyle(n), rg = document.createRange(); rg.selectNodeContents(n);
  const r = rg.getBoundingClientRect(), sr = e.st.getBoundingClientRect(), th = e.st.querySelector('.sx-th');
  const m = /^matrix\\(1, 0, 0, 1, (-?[\\d.e+-]+), 0\\)$/.exec(cs.transform);
  return {text: n.textContent, tf: cs.transform, tx: cs.transform === 'none' ? 0 : m ? +m[1] : null, props: [...n.style].filter(p => p !== 'font-size'),
    tfi: n.style.transform, op: cs.opacity, mask: cs.maskImage, clip: cs.clipPath, L: r.left, T: r.top, B: r.bottom, W: r.width, stL: sr.left,
    th: th ? {l: parseFloat(th.style.left), w: parseFloat(th.style.width)} : null, ls: window.SILKFX && SILKFX.lastSlide, live: MO.TL.live('scene')}; }"""
# 独立量：大字自己的字体在 canvas 上量「口」的字面高 / H 的 cap height；左半边幕线（.sk-line，同 test_silk_static.CURTAIN 每 2px 取点）在文字框上下范围内最右的 x
TRUTH = """() => { const e = STAGE._ST.el, n = e.name, cs = getComputedStyle(n), c = document.createElement('canvas').getContext('2d');
  c.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
  const t = n.textContent, cjk = /[\\u3040-\\u30ff\\u3400-\\u9fff\\uf900-\\ufaff\\uac00-\\ud7af]/.test(t), q = c.measureText(cjk ? '口' : 'H');
  const H = cjk ? q.actualBoundingBoxAscent + q.actualBoundingBoxDescent : q.actualBoundingBoxAscent;
  const rg = document.createRange(); rg.selectNodeContents(n); const r = rg.getBoundingClientRect();
  let cx = null;
  for (const p of document.querySelectorAll('#stage > .sk-cur path.sk-line')) {
    if (getComputedStyle(p).display === 'none') continue;
    const L = p.getTotalLength(), M = p.getScreenCTM();
    for (let s = 0; s <= L; s += 2) { const o = p.getPointAtLength(s), x = M.a * o.x + M.c * o.y + M.e, y = M.b * o.x + M.d * o.y + M.f;
      if (x < innerWidth / 2 && y >= r.top - 1 && y <= r.bottom + 1 && (cx === null || x > cx)) cx = x; } }
  return {text: t, cjk, fs: parseFloat(cs.fontSize), H, L: r.left, T: r.top, B: r.bottom, cx, stL: e.st.getBoundingClientRect().left}; }"""
# 这一帧幕线（含正在收的那一褶）的点有没有落进大字文字框（左右 2px、上下 1px，同 test_silk_static.CURTAIN）
HIT = """() => { const n = STAGE._ST.el.name, rg = document.createRange(); rg.selectNodeContents(n); const hits = [];
  for (const r of rg.getClientRects()) { if (!(r.width > 0)) continue;
    for (const p of document.querySelectorAll('#stage > .sk-cur path.sk-line')) { if (getComputedStyle(p).display === 'none') continue;
      const L = p.getTotalLength(), M = p.getScreenCTM();
      for (let s = 0; s <= L; s += 2) { const o = p.getPointAtLength(s), x = M.a * o.x + M.c * o.y + M.e, y = M.b * o.x + M.d * o.y + M.f;
        if (x >= r.left - 2 && x <= r.right + 2 && y >= r.top - 1 && y <= r.bottom + 1) { hits.push([Math.round(x), Math.round(y), p.getAttribute('class')]); break; } } } }
  return hits; }"""


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def _patched(switch_off):
    """switch_off：页面拿到的 silk_fx.js 里总开关改成 false（其余一字不改）。"""
    if not switch_off:
        return None
    src = open(FX_PATH, encoding="utf-8").read()
    assert src.count(SWITCH) == 1, "总开关那一行变了：测试要跟着改"
    return src.replace(SWITCH, "const TITLE_SLIDE = false;")


def setup(env, lv="full", lang="zh", w=1440, h=900, switch_off=False):
    body = _patched(switch_off)
    orig = E.Page.__init__

    def init(self, browser, port, hof, **kw):
        if body is None:
            return orig(self, browser, port, hof, **kw)
        ctx_new = browser.new_context

        def nc(**k):
            c = ctx_new(**k)
            c.route("**/silk_fx.js", lambda r: r.fulfill(status=200, content_type="application/javascript", body=body))
            return c
        browser.new_context = nc
        try:
            orig(self, browser, port, hof, **kw)
        finally:
            del browser.new_context
    E.Page.__init__ = init
    try:
        S = SK.Stage(env, look="silk", motion=lv, playing="lobby", lang=lang, w=w, h=h)
    finally:
        E.Page.__init__ = orig
    if switch_off:
        assert S.js("() => !!window.SILKFX && SILKFX.on") is True                  # 改过的文件照样载入、其余动效照常
    S.js(WT.FREEZE)
    S.js(WT.OWN)
    S.js(WT.STALL_POLL)
    S.P.p.wait_for_function("() => window.__pollStalled === true", timeout=5000)
    S.js(WT.FEED, WT.state(S, "lobby", 0, 30))
    for _ in range(6):
        S.js(WT.ADV, STEP)
    return S


def press(S, scene):
    b = S.P.p.locator(f"#lg-{scene} .lg-act").bounding_box()
    S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    S.P.p.mouse.down()


def run(env, scene="dragon", how="press", lv="full", lang="zh", w=1440, h=900, switch_off=False, probe=None, extra=None):
    """0 = pointerdown（how = press），100ms 松手，第 DATA_AT 帧喂回话（换到 scene）；how = scene：没有按下，系统自己换。
    extra(S, k)：每帧推完、量之前调（打断用）。返回 (S, 按下前, 每一帧, 数据帧下标)——S 还开着，调用方量完再关。"""
    S = setup(env, lv, lang, w, h, switch_off)
    probe = probe or (lambda S: S.js(PROBE))
    pre = probe(S)
    if how == "press":
        press(S, scene)
    fr = [probe(S)]
    for k in range(1, 30):
        if how == "press" and abs(k * STEP - 100) < STEP / 2:
            S.P.p.mouse.up()
        S.js(WT.ADV, STEP)
        if k == DATA_AT:
            S.js(WT.FEED, WT.state(S, scene, 0, 0))
        if extra:
            extra(S, k)
        fr.append(probe(S))
    return S, pre, fr, DATA_AT


def settle(S, n=40):
    for _ in range(n):
        S.js(WT.ADV, STEP)
    assert not S.js("() => MO.TL.live()"), "还有时间轴在跑"


def expect_off(t):
    margin = (t["L"] - t["cx"]) if t["cx"] is not None else (t["L"] - t["stL"])
    o = min(K * t["H"], margin - GAP)
    return (o if o >= max(KMIN * t["H"], KMIN_PX) else 0.0), margin


def ease_out(S, ks):
    return S.js("(ks) => ks.map(k => MO.E.out(k))", ks)


CASES = [("zh", "dragon", "小龙"), ("en", "champ_select", "Draft / Loading"), ("ja", "champ_select", "ピック / ロード")]
# 逐帧时间轴用会平移的两格：1440 中文（47px）、1920 日文（33px）。30px 下限加上以后 1440 的英文 / 日文都夹到 30px 以下 = 硬切
TL_CASES = [("zh", "dragon", "小龙", 1440, 900), ("ja", "champ_select", "ピック / ロード", 1920, 1080)]


@pytest.mark.parametrize("how", ["press", "scene"])
@pytest.mark.parametrize("lang,scene,name,w,h", TL_CASES)
def test_slide_timeline(env, lang, scene, name, w, h, how):
    """full（1440 中文、1920 日文）：数据帧之前一点不动；数据帧 = −offset（offset = 独立量的 min(.30H, 余量 − 14)，> 0）；之后每帧 = −offset ×（1 − ease-out(j × 16.7 / --d-fast)），
    只往 0 走；--d-fast 走完那一帧起行内 transform 清掉；任何一帧只有 translateX（没有透明度 / 遮罩 / 裁切），字只在数据帧换；
    大字下面的平针按静止的文字框画（平移中不跟着挪）；平移中每一帧大字文字框都不碰幕线。"""
    S, pre, fr, c = run(env, scene, how, lang=lang, w=w, h=h)
    settle(S)
    t = S.js(TRUTH)
    end = S.js(PROBE)
    dfast = S.js("() => MO.D.fast")
    assert dfast == 140 and t["text"] == name and end["text"] == name, (dfast, t["text"])
    off, margin = expect_off(t)
    assert off >= KMIN_PX, (t, margin)
    assert abs(end["ls"]["off"] - off) <= .05 and end["ls"]["cjk"] == t["cjk"], (end["ls"], off, t)
    n_move = math.ceil(dfast / STEP)                                                   # 9 帧在动（数据帧 + 8），第 9 帧起静止
    eo = ease_out(S, [min(1, j * STEP / dfast) for j in range(n_move + 2)])
    for i, x in enumerate(fr):
        assert x["op"] == "1" and x["mask"] == "none" and x["clip"] == "none", (i, x)
        if i < c:
            assert x["text"] == pre["text"] and x["tx"] == 0 and not x["props"], (i, x)
            continue
        j = i - c
        assert x["text"] == name and x["tx"] is not None, (i, x)
        want = -off * (1 - eo[j]) if j < len(eo) else 0.0
        assert abs(x["tx"] - want) <= .02, (j, x["tx"], want)
        if j >= n_move:
            assert not x["props"] and x["tf"] == "none", (j, x)                          # 走完：行内 transform 清掉
        else:
            assert x["props"] == ["transform"] and x["tfi"].startswith("translateX("), (j, x)
        assert abs(x["L"] - (end["L"] + x["tx"])) <= .5 and abs(x["T"] - end["T"]) <= .5 and abs(x["W"] - end["W"]) <= .5, (j, x, end)
        if x["th"]:
            assert abs(x["th"]["l"] - (end["L"] - end["stL"])) <= .5 and abs(x["th"]["w"] - end["W"]) <= .5, (j, x["th"], end)   # 平针 = 静止位置
    assert abs(fr[c]["tx"] + off) <= .02, (fr[c]["tx"], off)                              # 数据帧正好在 −offset
    txs = [x["tx"] for x in fr[c:]]
    assert all(b >= a - 1e-6 for a, b in zip(txs, txs[1:])), txs                          # 只往 0 走
    assert any(x["th"] for x in fr[c:c + 3]), "平针没出现"
    S.close()


@pytest.mark.parametrize("w,h", [(960, 680), (1280, 800), (1440, 900), (1920, 1080)])
@pytest.mark.parametrize("lang,scene,name", CASES)
def test_slide_offset_and_curtain(env, lang, scene, name, w, h):
    """四个窗口宽 × zh / en / ja（按下换场景）：产品用的位移 = 独立量的期望（含 0.15H 以下不平移）；平移中每一帧大字文字框不碰幕线
    （夹过以后 < max(0.15H, 30px) = 硬切，只核位移：英文四档全是、日文 960 / 1280 / 1440 也是——1440 日文夹到 26px；中文四档和 1920 日文平移）。"""
    S, pre, fr, c = run(env, scene, "press", lang=lang, w=w, h=h,
                        probe=lambda S: dict(S.js(PROBE), hit=S.js(HIT)))
    settle(S)
    t = S.js(TRUTH)
    S.close()
    off, margin = expect_off(t)
    ls = fr[c]["ls"]
    print(f"\n[titleslide] {lang} {w}x{h} {name!r}: fs={t['fs']:.1f} H={t['H']:.1f} margin={margin:.1f} off={off:.1f} (.30H={K * t['H']:.1f}, .15H={KMIN * t['H']:.1f}) product={ls}")
    assert ls and abs(ls["off"] - off) <= .05 and abs(ls["H"] - t["H"]) <= .05, (ls, off, t)
    if off == 0:
        assert all(x["tx"] == 0 and not x["props"] for x in fr), [(i, x["tx"]) for i, x in enumerate(fr)]   # 不平移 = 硬切
        return
    assert abs(fr[c]["tx"] + off) <= .02, (fr[c]["tx"], off)
    static_hit = fr[-1]["hit"]
    assert not static_hit, static_hit
    bad = [(i - c, x["tx"], x["hit"]) for i, x in enumerate(fr) if i >= c and x["hit"]]
    assert not bad, bad                                                                   # 平移中不压幕线（夹取生效）


def test_offset_boundary_pinned(env):
    """不平移的下限 = max(0.15H, 30px) 钉死（纯函数 SILKFX.slideOff(H, 余量)）：夹过以后正好到下限平移、差一点点就不平移；没夹到时取 0.30H；
    余量为负（静止就压线）= 0。三种字高：0.15H < 30（30px 说了算）、0.30H 正好 = 30、0.15H > 30（0.15H 说了算）。"""
    S = setup(env)
    f = lambda H, m: S.js("([H, m]) => SILKFX.slideOff(H, m)", [H, m])
    # H = 160：0.15H = 24 < 30，30px 说了算（这些数加减 14 在浮点里都是精确的）
    H = 160.0
    assert abs(f(H, 1000) - K * H) < 1e-9                                                  # 余量很大：0.30H
    assert abs(f(H, GAP + K * H) - K * H) < 1e-9                                           # 正好夹到
    assert abs(f(H, GAP + 40) - 40) < 1e-9                                                 # 夹到 40px：照样平移，位移 = 余量 − 14
    assert abs(f(H, GAP + 30) - 30) < 1e-9                                                 # 正好 30px：平移
    assert f(H, GAP + 29.9) == 0 and f(H, GAP + 30 - 1e-6) == 0                            # 29.9px：不平移
    assert f(H, GAP + KMIN * H) == 0 and f(H, GAP + 26) == 0                               # ≥ 0.15H 但 < 30px（1440 日文那种 26px）：不平移
    assert f(H, GAP) == 0 and f(H, 0) == 0 and f(H, -80) == 0                              # 余量 ≤ 14 / 负的：不平移（不会从右边滑进来）
    # H = 100：0.30H 正好 = 30（960 中文「小龙」的字高就是 100）——没夹到也正好踩在下限上：平移 30
    assert abs(f(100.0, 1000) - 30) < 1e-9 and f(100.0, GAP + 29.9) == 0
    assert f(90.0, 1000) == 0                                                              # 0.30H = 27 < 30：字再小，余量再大也不平移
    # H = 240：0.15H = 36 > 30，0.15H 说了算
    H = 240.0
    assert abs(f(H, 1000) - K * H) < 1e-9
    assert abs(f(H, GAP + KMIN * H) - KMIN * H) < 1e-9                                     # 正好 0.15H = 36：平移
    assert f(H, GAP + 35.9) == 0 and f(H, GAP + 30) == 0                                   # ≥ 30px 但 < 0.15H：不平移
    S.close()


def test_min_px_decides_on_real_page(env):
    """真页面 1440 × 900：日文「ピック / ロード」夹过以后 ≈ 26px（≥ 0.15H、< 30px）= 只因为 30px 下限才硬切，逐帧不动；
    中文「小龙」≈ 47px（> 30px）照样平移，数据帧在 −offset。期望值都是独立量的。"""
    S, pre, fr, c = run(env, "champ_select", "press", lang="ja")
    settle(S)
    t = S.js(TRUTH)
    S.close()
    margin = t["L"] - t["cx"]
    capped = min(K * t["H"], margin - GAP)
    assert KMIN * t["H"] <= capped < KMIN_PX and capped > 20, (capped, t)                 # 决定它的是 30px，不是 0.15H
    assert fr[c]["ls"]["off"] == 0 and fr[c]["text"] == "ピック / ロード", fr[c]["ls"]
    assert all(x["tx"] == 0 and not x["props"] for x in fr), [(i, x["tx"]) for i, x in enumerate(fr)]
    S, pre, fr, c = run(env, "dragon", "press", lang="zh")
    settle(S)
    t = S.js(TRUTH)
    S.close()
    off, _ = expect_off(t)
    assert off > KMIN_PX + 10 and abs(fr[c]["ls"]["off"] - off) <= .05, (off, fr[c]["ls"])
    assert abs(fr[c]["tx"] + off) <= .02 and fr[c]["props"] == ["transform"], fr[c]


@pytest.mark.parametrize("how", ["press", "scene"])
def test_switch_off_is_hard_cut(env, how):
    """总开关 TITLE_SLIDE = false：逐帧和硬切一样（没有行内样式、transform none、文字框不动、字只在数据帧换）；换场景的其余动效照常（平针照样缝）。"""
    S, pre, fr, c = run(env, "dragon", how, switch_off=True)
    settle(S)
    end = S.js(PROBE)
    n = S.js("() => [SILKFX.n.scene, SILKFX.n.slide || 0]")
    S.close()
    assert n == [1, 0], n
    for i, x in enumerate(fr):
        ref = pre if i < c else end
        assert x["text"] == ref["text"] and x["tx"] == 0 and x["tf"] == "none" and not x["props"], (i, x)
        assert abs(x["L"] - ref["L"]) <= .5 and abs(x["T"] - ref["T"]) <= .5, (i, x["L"], ref["L"])
    assert any(x["th"] for x in fr[c:c + 3]), "换场景的平针也没了（开关关多了）"


def test_second_press_mid_slide_ends_at_rest(env):
    """打断：平移到一半（数据帧后 3 帧）按另一张卡——pointerdown 那一帧（等回话 finish('scene')）大字就回到静止、没有行内 transform；
    第二次回话到了重新从 −offset 起平移（按静止位置量），走完不留 transform；中途换歌（同场景）= 那一帧清掉、换歌不平移。"""
    st = {}

    def extra(S, k):
        if k == DATA_AT + 3:
            st["mid"] = S.js(PROBE)
            press(S, "victory")
            st["down"] = S.js(PROBE)
        if k == DATA_AT + 8:
            S.P.p.mouse.up()
        if k == DATA_AT + 12:
            S.js(WT.FEED, WT.state(S, "victory", 0, 0))
    S, pre, fr, c = run(env, "dragon", "press", extra=extra)
    c2 = DATA_AT + 12
    assert st["mid"]["tx"] < 0 and st["mid"]["props"] == ["transform"], st["mid"]                 # 确实在平移中途
    assert st["down"]["tx"] == 0 and not st["down"]["props"] and st["down"]["text"] == "小龙", st["down"]   # 按下那一帧就到终态
    assert all(x["tx"] == 0 and not x["props"] for x in fr[c + 3:c2]), [(i, x["tx"]) for i, x in enumerate(fr)]
    assert fr[c2]["text"] != "小龙" and fr[c2]["tx"] < 0, fr[c2]
    assert abs(fr[c2]["tx"] + fr[c2]["ls"]["off"]) <= .02, fr[c2]                                # 第二次从它自己的 −offset 起
    settle(S)
    end = S.js(PROBE)
    assert end["tx"] == 0 and not end["props"] and end["tf"] == "none", end
    # 平移中途换歌：换歌那一帧（fx.pre finish('scene')）清掉，换歌本身不平移
    S.js(WT.FEED, WT.state(S, "dragon", 0, 0))
    for _ in range(3):
        S.js(WT.ADV, STEP)
    mid = S.js(PROBE)
    assert mid["tx"] < 0, mid
    S.js(WT.FEED, WT.state(S, "dragon", 1, 0))
    cut = S.js(PROBE)
    assert cut["tx"] == 0 and not cut["props"], cut
    for _ in range(12):
        S.js(WT.ADV, STEP)
        x = S.js(PROBE)
        assert x["tx"] == 0 and not x["props"], x
    settle(S)
    S.close()


@pytest.mark.parametrize("lv", ["lite", "off"])
def test_lite_off_never_slide(env, lv):
    """lite / off：按下换场景、系统换场景都不平移（没有 transform，位移记录都不产生）。逐帧硬切的完整合同在 test_title_hard_cut_contract。"""
    for how in ("press", "scene"):
        S, pre, fr, c = run(env, "dragon", how, lv=lv)
        settle(S)
        n = S.js("() => SILKFX.n.slide || 0")
        S.close()
        assert n == 0 and all(x["tx"] == 0 and not x["props"] for x in fr), (how, [(i, x["tx"], x["props"]) for i, x in enumerate(fr)])
        assert fr[c]["text"] == "小龙"


def test_no_slide_leaves_underline_unchanged(env):
    """虚线平针（titleThread）和 origin/main 一样：开 / 关平移，数据帧起每一帧 .sx-th 的位置、宽、透明度、scaleX 都相同。"""
    TH = """() => { const t = document.querySelector('.sx-th'); if (!t) return null; const cs = getComputedStyle(t);
      return [t.style.left, t.style.top, t.style.width, cs.opacity, cs.transform]; }"""
    rows = []
    for off in (False, True):
        S, pre, fr, c = run(env, "dragon", "press", switch_off=off, probe=lambda S: S.js(TH))
        settle(S)
        S.close()
        rows.append(fr[c:])
    assert any(rows[0]) and rows[0] == rows[1], rows
