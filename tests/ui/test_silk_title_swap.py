"""round9 PR-6 pr6g（PM 12-31 裁定 A / B）：丝绸舞台的两条硬要求，冻结时钟（__moManual / __moAdv）逐帧。

A. 继续等后端回话才翻（pr6f 起）——回话 300ms 还没到：只在被按的播放键上出等待态（沿平针圈缝的针 / 平针圈），舞台不压暗、字形和状态不动；
   回话到了照常翻、等待态收掉；请求失败：等待态收掉、出错误提示、照旧暂停着（再按能再发）。后端回话由测试攥着（DEFER），时钟由测试推。
B. 提交那一帧的大标题（pr6i，PM 12-31 终裁 1，替换 pr6g 的「标题区一帧 ≤ .35」）：「一帧 ≤ .35」只管图形（色块、丝带、卡片、亮度）；字一律在数据帧硬切——
   数据帧之前只有旧字、数据帧起只有新字（大字、副标题、第几首、状态），任何一帧新旧不同在、没有旧字的副本（.sx-gh 淡影拿掉了），新字满亮、不缩放不位移；
   英文长场景名的字号（fitTitle）也在数据帧一步到位；眉标整条一起硬切（不滑：只滑没换字的段会和换了字的段叠在一起）。
   像素量法沿用 measure_e：区域里起点到终点灰度差 > 16 级的像素，每个像素这一帧走了全程的多少（夹到 0–1），取平均。整块一帧硬切 = 1.0。
   titleslide（PM 01-02）：full 的 press / 系统换场景，大字整块多一个 translateX（−offset → 0，test_silk_title_slide 管时间轴和位移）——
   这里对那两格只放开这一样：大字行内 transform 只许纯 translateX ≤ 0；字面的像素进度按这一帧的 translateX 把终点平移过去再比（字照旧在数据帧整字到位）；
   标题区整体的 ② 扣掉大字那一条（大字由 ① 管）；文字框只在 x 上差这一帧的 translateX。其余每一格、每一条照旧。"""
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_stage_skeleton as SK  # noqa: E402
from test_silk_motion import DEFER, FREEZE  # noqa: E402
from ui_wait import wait_until  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
np = pytest.importorskip("numpy")

STEP = 1000 / 60
WAIT_MS = 300            # PM 12-31 裁定 A：回话 300ms 还没到才出等待态（silk_fx.js WAIT_MS = --d-base + --d-instant）


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def frozen(env, lv, **kw):
    S = SK.Stage(env, look="silk", motion=lv, **kw)
    S.js(FREEZE)
    return S


def adv(S, ms=STEP):
    S.js("(ms) => __moAdv(ms, 16.667)", ms)


# ---------------- B. 提交帧的大标题（pr6i，PM 12-31 终裁 1：字在数据帧硬切） ----------------
BOX = """() => { const e = STAGE._ST.el, R = n => { if (n.hidden || !n.getClientRects().length) return null; const r = n.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  const bs = [e.eb, e.name, e.song, e.msg].map(R).filter(Boolean);
  return {x: Math.min(...bs.map(b => b[0])), y: Math.min(...bs.map(b => b[1])), width: Math.max(...bs.map(b => b[2])) - Math.min(...bs.map(b => b[0])),
          height: Math.max(...bs.map(b => b[3])) - Math.min(...bs.map(b => b[1]))}; }"""
# 大字：eff = 字号 × transform 的 scale（pr6i 起不该有 scale），box = 文字框（含 transform），o = 画出来的透明度（连祖先一起乘）
NAME = """() => { const n = STAGE._ST.el.name, m = /scale\\(([-\\d.]+)\\)/.exec(n.style.transform), r = document.createRange(); r.selectNodeContents(n); const b = r.getBoundingClientRect();
  let o = 1; for (let x = n; x && x.nodeType === 1; x = x.parentElement) o *= +getComputedStyle(x).opacity;
  const tm = /^translateX\\((-?[\\d.]+)px\\)$/.exec(n.style.transform);
  return {o, eff: parseFloat(getComputedStyle(n).fontSize) * (m ? +m[1] : 1), x: b.left, y: b.top, w: b.width, h: b.height, t: n.textContent, tf: n.style.transform, tx: tm ? +tm[1] : 0}; }"""
# 标题区的字（大字 / 副标题 = 歌名行 / 第几首 / 状态 / 组标签 / 说明）：屏上读得到的字（没画出来 = null）、画出来的透明度（连祖先）、行内 transform；
# others = 屏上看得见、不在这六块里、自己直接带着字的节点（舞台里的其它字，不算量字用的 .st-fit），和文档里所有带字的 .sx-* 动效节点：[类名, 自己的字, 是不是 .sx-*]
TXT = """() => { const e = STAGE._ST.el, U = {name: e.name, song: e.song, ord: e.ord, kk: e.kk, grp: e.grp, msg: e.msg};
  const vis = n => !!n && !n.hidden && n.getClientRects().length > 0 && n.checkVisibility({opacityProperty: true, visibilityProperty: true});
  const out = {};
  for (const [k, n] of Object.entries(U)) { let o = 1; for (let x = n; x && x.nodeType === 1; x = x.parentElement) o *= +getComputedStyle(x).opacity;
    out[k] = vis(n) ? n.textContent : null; out[k + '_o'] = vis(n) ? o : 1; out[k + '_tf'] = n.style.transform;
    const b = n.getBoundingClientRect(); out[k + '_r'] = vis(n) ? [b.left, b.right] : null; }
  const own = Object.values(U), mine = x => own.some(u => u === x || u.contains(x)) || x.closest('.st-fit');
  const ownText = x => [...x.childNodes].filter(t => t.nodeType === 3).map(t => t.data).join('').trim();
  const sx = [...document.querySelectorAll('[class*="sx-"]')];
  out.others = [...e.st.querySelectorAll('*')].filter(x => !mine(x) && !sx.includes(x) && vis(x) && ownText(x)).map(x => [String(x.className), ownText(x), false])
    .concat(sx.filter(x => vis(x) && x.textContent.trim()).map(x => [String(x.className), x.textContent.trim(), true]));
  out.gh = document.querySelectorAll('.sx-gh').length;
  return out; }"""
TEXTK = ("name", "song", "ord", "kk", "grp", "msg")
SLIDE = ("press", "scene")   # titleslide：full 下大字多一个 translateX 的换法


def _tf_ok(k, v, slide):
    """行内 transform：只有 full 的 press / 系统换场景的大字许一个纯 translateX（≤ 0）；其余一律空。"""
    if v == "":
        return True
    import re
    m = re.fullmatch(r"translateX\((-?[\d.]+)px\)", v)
    return bool(slide and k == "name" and m and float(m.group(1)) <= 0)
ACTS = {   # 起始在放的场景, 按的选择器（None = 系统自己换）, 攥住的接口, 数据到了的判据, 语言
    "press": ("lobby", "#lg-dragon .lg-act", "test", "() => STAGE._ST.last.playing === 'dragon'", "zh"),
    "scene": ("lobby", None, None, "() => STAGE._ST.last.playing === 'dragon'", "zh"),
    "song": ("lobby", "#st-sw", "scene_jump", "() => STAGE._ST.last.track === 'Paper Lanterns'", "zh"),
    "play": ("", "#st-pp", "test", "() => STAGE._ST.last.state === 'play'", "zh"),
    "resume": ("lobby", "#st-pp", "resume", "() => !STAGE._ST.last.paused", "zh"),
    "scene_resize": ("lobby", None, None, "() => STAGE._ST.last.playing === 'matchmaking'", "en"),   # Lobby 181.7px → Matchmaking 154.5px（fitTitle 真缩字）
}


def _gray(S, box):
    from PIL import Image
    return np.asarray(Image.open(io.BytesIO(S.P.p.screenshot(clip=box))).convert("L"), dtype=np.float32)


def _run(S, what, shots=True):
    """0 = pointerdown（系统换 = 轮询带回）；100ms 松手；后端回话在 150ms。
    返回 (起点, 每一帧, 终点, 每一帧的大字, 每一帧的标题区字, 提交帧下标, 起点的字, 大字区的框)。帧 0 = 按下 / 换之前那一帧。"""
    playing, sel, api, done, _ = ACTS[what]
    if what == "resume":
        S.P.p.click("#st-pp")
        S.P.p.wait_for_function("() => STAGE._ST.last.paused")
        adv(S, 600)
    box = {k: round(v) for k, v in S.js(BOX).items()}
    nb = S.js(NAME)
    nbox = {"x": round(nb["x"]) + 2, "y": round(nb["y"]) + 2, "width": max(4, round(nb["w"]) - 4), "height": max(4, round(nb["h"] * .7))}   # 大字的字面（上 70%：不碰大字下那道平针）
    t0 = S.js(TXT)
    pre = _gray(S, box) if shots else None
    if sel:
        S.js(DEFER, api)
        b = S.P.p.locator(sel).bounding_box()
        S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
        S.P.p.mouse.down()
    fr, nm, tx, c = [_gray(S, box) if shots else None], [S.js(NAME)], [S.js(TXT)], None
    for i in range(1, 28):
        if sel and abs(i * STEP - 100) < STEP / 2:
            S.P.p.mouse.up()
        adv(S)
        if c is None and i * STEP >= (150 if sel else 0):
            if sel:
                S.P.p.wait_for_function("() => !!window.__defer")
                S.js("() => { const f = __defer; window.__defer = null; f(); }")
            else:
                tgt = "matchmaking" if what == "scene_resize" else "dragon"
                S.cur.update(playing=tgt, song=tgt + "-0", paused=False)
            S.P.p.wait_for_function(done)
            c = i
        fr.append(_gray(S, box) if shots else None); nm.append(S.js(NAME)); tx.append(S.js(TXT))
    adv(S, 500)
    assert not S.js("() => ['swap', 'nudge0', 'nudge1', 'nudge2'].some(k => MO.TL.live(k))") and S.js("() => document.querySelectorAll('.sx-gh').length") == 0
    return pre, fr, _gray(S, box) if shots else None, nm, tx, c, t0, nbox


def _jumps(pre, fr, end):
    seq = [pre] + fr + [end]
    d = end - pre
    m = np.abs(d) > 16
    assert m.sum() > 500, m.sum()                                       # 标题区真的换了东西
    prog = [np.clip((x - pre)[m] / d[m], 0, 1) for x in seq]
    return [float((b - a).mean()) for a, b in zip(prog, prog[1:-1])]


@pytest.mark.parametrize("lv", ["full", "lite"])
@pytest.mark.parametrize("what", list(ACTS))
def test_title_text_hard_cuts_on_data_frame(env, lv, what):
    """pr6i（PM 12-31 终裁 1；评审 landing-pr6h-motion 第 1 条 5/5：旧字淡影 + 新字提亮读成新旧同屏 / 叠化）：
    数据帧之前每一帧标题区（大字、副标题 = 歌名行、第几首、状态、组标签、说明）只有旧的字；数据帧起每一帧只有新的字——大字、副标题、状态和落定后完全一样
    （第几首是新场景另取的播放列表，晚到的那一次是另一个数据帧：从数据帧起它只能是空的或新的值，不会是旧的），都满亮（画出来的透明度 1）、没有写 transform；
    屏上没有别的带字节点（没有 .sx-gh 之类的旧字副本，舞台里没有第二份旧字）；眉标三段不滑、任何一帧不互相压着。"""
    S = frozen(env, lv, playing=ACTS[what][0], lang=ACTS[what][4])
    _, _, _, nm, tx, c, t0, _ = _run(S, what, shots=False)
    fin = S.js(TXT)
    S.close()
    changed = [k for k in TEXTK if t0[k] != fin[k]]
    assert changed, (t0, fin)                                           # 这个动作真的换了字
    gone = [t0[k] for k in changed if t0[k] and t0[k] not in [fin[j] for j in TEXTK]]   # 换掉了、终点里没有的旧字
    for i, x in enumerate(tx):
        ghosts = [o for o in x["others"] if o[2] or (i >= c and any(w in o[1] for w in gone))]
        assert x["gh"] == 0 and not ghosts, (i, ghosts)                 # 任何一帧都没有旧字的副本（数据帧起舞台里也没有第二份旧字）
        for k in TEXTK:
            assert _tf_ok(k, x[k + "_tf"], lv == "full" and what in SLIDE and i >= c), (i, k, x[k + "_tf"])   # 不缩放、不位移（眉标也整条硬切，不滑；titleslide 只放开大字的 translateX）
            if i < c:
                assert x[k] == t0[k] and x[k + "_o"] >= .999, (i, k, x[k], t0[k])          # 数据到之前：旧的一套，满亮
            elif k == "ord":
                assert x[k] in (fin[k], None, "") and (x[k] != t0[k] or x[k] in (None, "") or t0[k] == fin[k]), (i, x[k], t0[k], fin[k])
                assert x[k + "_o"] >= .999, (i, k, x)
            else:
                assert x[k] == fin[k] and x[k + "_o"] >= .999, (i, k, x[k], fin[k], x[k + "_o"])   # 数据帧起：只有新的，满亮
    assert all(x["t"] == fin["name"] for x in nm[c:]), [x["t"] for x in nm]
    # 眉标三段任何一帧不互相压着（pr6i 截图：只滑没换字的段时「峡谷」压在「正在播放」上）
    for i, x in enumerate(tx):
        rs = sorted(x[k + "_r"] for k in ("grp", "kk", "ord") if x[k + "_r"] and x[k + "_r"][1] - x[k + "_r"][0] > 1)
        assert all(b[0] >= a[1] - 1 for a, b in zip(rs, rs[1:])), (i, rs)


@pytest.mark.parametrize("lv", ["full", "lite"])
@pytest.mark.parametrize("what", list(ACTS))
def test_title_commit_frame_no_ghost_and_box(env, lv, what):
    """pr6i（替换 pr6g 的 test_title_commit_frame_no_jump：「标题区一帧 ≤ .35」只管图形，字豁免）：
    ① 大字的字面在数据帧一帧就到终点（像素进度 ≥ .97，没有旧字的影子、没有提亮）、之前一帧还是起点（≤ .03）；之后不再变；
    ② 标题区整体：数据帧之前不动，数据帧之后不会再倒回去（只剩图形：大字下那道平针），终点真的走到了；
    ③ 大字的大小 / 位置：字号 × scale 和文字框在数据帧之前和起点一样、数据帧起和终点一样（字号变了也这一帧一步到位）——除了字本身要求的变化，盒子不动。"""
    S = frozen(env, lv, playing=ACTS[what][0], lang=ACTS[what][4])
    pre, fr, end, nm, _, c, _, nbox = _run(S, what)
    bx = S.js(BOX)
    slide = lv == "full" and what in SLIDE
    assert slide or all(x["tx"] == 0 and x["tf"] == "" for x in nm), [x["tf"] for x in nm]
    # titleslide：平移中的帧拿「落定画面 + 同一个 translateX」当终点比（同一套渲染，只差位置）；参照拍完清回去
    box0 = {k: round(v) for k, v in bx.items()}
    refs = {}
    for t in sorted({x["tx"] for x in nm if x["tx"]}):
        S.js("(t) => { STAGE._ST.el.name.style.transform = `translateX(${t}px)`; }", t)
        refs[t] = _gray(S, box0)
    S.js("() => { STAGE._ST.el.name.style.transform = ''; }")
    from PIL import Image
    S.close()
    # ① 大字字面：只看大字的框（帧 / 起点 / 终点都是同一块标题区截的，换成大字框里的那一块）
    b0 = {k: round(v) for k, v in bx.items()}
    def sub(a):
        x0, y0 = nbox["x"] - b0["x"], nbox["y"] - b0["y"]
        return a[max(0, y0):y0 + nbox["height"], max(0, x0):x0 + nbox["width"]]
    p0, p1 = sub(pre), sub(end)
    m = np.abs(p1 - p0) > 16
    if nm[0]["t"] != nm[-1]["t"]:                                       # 大字真的换了字（song / play / resume 大字不换：跳过这一条）
        assert m.sum() > 200, m.sum()
        prog = []
        for x, n in zip(fr, nm):
            q1 = sub(refs[n["tx"]]) if n["tx"] else p1                     # 平移中：终点 = 落定画面平移到这一帧的位置
            mm = np.abs(q1 - p0) > 16
            prog.append(float(np.clip((sub(x) - p0)[mm] / (q1 - p0)[mm], 0, 1).mean()))
        assert all(v <= .03 for v in prog[:c]), [round(v, 3) for v in prog]
        assert all(v >= .97 for v in prog[c:]), [round(v, 3) for v in prog]
    # ② 标题区整体（titleslide 平移那两格：扣掉大字那一条——整条行高、左右整宽，大字由 ① 管）
    if slide:
        y0, y1 = int(nbox["y"] - 2 - b0["y"]), int(nbox["y"] - 2 - b0["y"] + nbox["height"] / .7 + 4)
        keep = lambda a: np.concatenate([a[:max(0, y0)], a[max(0, y1):]], axis=0)
        pre, fr, end = keep(pre), [keep(x) for x in fr], keep(end)
    js = _jumps(pre, fr, end)
    assert all(v <= .03 for v in js[:c]), [round(v, 3) for v in js]
    assert sum(js) > .9, sum(js)
    assert all(v >= -.05 for v in js[c + 1:]), [round(v, 3) for v in js]
    # ③ 大字的大小 / 位置
    eff = [x["eff"] for x in nm]
    for i, x in enumerate(nm):
        ref = nm[0] if i < c else nm[-1]
        assert abs(x["eff"] - ref["eff"]) <= .5 and abs(x["h"] - ref["h"]) <= 1 and abs(x["y"] - ref["y"]) <= 1, (i, x, ref)
        assert abs(x["w"] - ref["w"]) <= 1 and abs(x["x"] - (ref["x"] + x["tx"])) <= 1, (i, x, ref)   # titleslide：只差这一帧的 translateX
    if what == "scene_resize":
        assert eff[0] > eff[-1] + 20 and abs(eff[c] - eff[-1]) <= .5, eff   # 夹具真的缩了字，数据帧就是新字号
    else:
        assert len({round(v, 1) for v in eff}) == 1, eff                  # 字号不变的换法：一直一样大
    if what in ("song", "play", "resume"):                              # 大字的字没换：文字框一个像素都不动
        assert all(abs(x["w"] - nm[0]["w"]) <= 1 and abs(x["x"] - nm[0]["x"]) <= 1 for x in nm), [x["w"] for x in nm]


# ---------------- A. 继续：等回话超过 300ms ----------------
DEFER2 = """(name) => { const a0 = window.api; window.__defer = null; window.__fail = null;
  window.api = function (n, x) { if (n === name) { window.api = a0; return new Promise((res, rej) => { window.__defer = () => a0(n, x).then(res, rej); window.__fail = () => rej(new Error('net')); }); }
    return a0.apply(this, arguments); }; }"""
WAITP = """() => { const q = s => document.querySelector(s), r = q('.sx-ring.sx-wr'), w = q('.sx-wt'), e = STAGE._ST.el, R = n => { const b = n.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; };
  return {ring: r ? +getComputedStyle(r).opacity : 0, wt: w ? +getComputedStyle(w).opacity : 0, rot: w ? w.style.transform : '', n: document.querySelectorAll('.sx-wr, .sx-wt').length,
    rr: r ? R(r) : null, pp: R(e.pp), glyph: e.pp.textContent, paused: STAGE._ST.last.paused, state: STAGE._ST.last.state,
    stage: Math.min(...[e.name, e.eb, e.grp, e.kk, e.ord, e.song, e.wave].map(n => { let o = 1; for (let x = n; x && x.nodeType === 1; x = x.parentElement) o *= +getComputedStyle(x).opacity; return o; })),
    toast: q('#toast').className, msg: q('#toast').textContent, live: MO.TL.live('wait'), t: MO.now()}; }"""


def _resume_held(S):
    """暂停着 → 按 ▶（真的点：pointerdown / up / click），后端的 resume 回话攥在测试手里。返回点下去那一刻的虚拟时间。"""
    S.P.p.click("#st-pp")
    S.P.p.wait_for_function("() => STAGE._ST.last.paused")
    adv(S, 600)
    S.js(DEFER2, "resume")
    t0 = S.js("() => MO.now()")
    S.P.p.click("#st-pp")
    S.P.p.wait_for_function("() => !!window.__defer")
    return t0


def _until(S, t0, ms):
    """一帧一帧推到点下去以后 ms（不超过 ms）。"""
    fr = []
    while S.js("() => MO.now()") - t0 + STEP <= ms + .01:
        adv(S)
        fr.append(S.js(WAITP))
    return fr


@pytest.mark.parametrize("lv", ["full", "lite", "off"])
def test_resume_waiting_state_after_300ms(env, lv):
    S = frozen(env, lv)
    t0 = _resume_held(S)
    early = _until(S, t0, WAIT_MS - 1)
    # 300ms 以内：没有等待态（按下反馈照旧，见 test_silk_motion 的按下测试）；屏上照旧是「暂停」
    assert all(x["n"] == 0 and x["paused"] and x["glyph"] == "▶" for x in early), early[-1]
    late = _until(S, t0, WAIT_MS + 200)
    x = late[-1]
    # 300ms 起：被按的播放键上出等待态——平针圈（full / lite / off 都有，lite 淡入、off 直接出），full 还有一根沿圈缝的针（在转）
    assert x["ring"] >= .5 and x["paused"] and x["glyph"] == "▶" and x["state"] == "pause", x
    pp, rr = x["pp"], x["rr"]
    assert all(abs(a - b) <= 8 for a, b in zip(rr, [pp[0] - 5, pp[1] - 5, pp[2] + 5, pp[3] + 5])), (rr, pp)   # 圈贴着被按的那颗键（不是整台）
    if lv == "full":
        assert x["wt"] >= .99 and late[-1]["rot"] != late[-3]["rot"], late[-3:]
    else:
        assert x["wt"] == 0, x                                            # lite / off：没有针、没有位移
    # 舞台不压暗：眉标、大字、歌名行、波形一直是 1
    assert all(y["stage"] >= .999 for y in early + late), min(y["stage"] for y in early + late)
    # 回话到了：照常翻成在放，等待态 --d-fast 收掉，计时也撤了
    S.js("() => { const f = __defer; window.__defer = null; f(); }")
    S.P.p.wait_for_function("() => !STAGE._ST.last.paused && STAGE._ST.el.pp.textContent === '❚❚'")
    adv(S, S.js("() => MO.D.fast") + 34)
    x = S.js(WAITP)
    assert x["n"] == 0 and not x["live"] and x["state"] == "play", x
    S.close()


@pytest.mark.parametrize("lv", ["full", "lite", "off"])
def test_resume_failure_shows_hint_and_stays_paused(env, lv):
    S = frozen(env, lv)
    t0 = _resume_held(S)
    x = _until(S, t0, WAIT_MS + 100)[-1]
    assert x["ring"] > 0 and x["paused"], x
    S.js("() => { const f = __fail; window.__fail = null; f(); }")
    S.P.p.wait_for_function("() => document.querySelector('#toast').classList.contains('err')")
    x = S.js(WAITP)
    # 失败：一条错误提示（toast.err），照旧暂停着（状态、字形都没翻）
    assert x["msg"] == "没能继续播放，再按一次试试", x
    assert x["paused"] and x["glyph"] == "▶" and x["state"] == "pause", x
    adv(S, S.js("() => MO.D.fast") + 34)
    x = S.js(WAITP)
    assert x["n"] == 0 and not x["live"] and x["paused"], x            # 等待态收掉了
    # 提示真的看得见：在窗口里、有大小、不透明（full 的布条进场由共享时钟推，上面已经推过 --d-fast）
    v = S.js("() => { const t = document.querySelector('#toast'), r = t.getBoundingClientRect(), c = getComputedStyle(t); return [+c.opacity, c.visibility, r.width, r.height, r.bottom <= innerHeight]; }")
    assert v[0] >= .99 and v[1] == "visible" and v[2] > 100 and v[3] > 20 and v[4], v
    # 再按能再发一次（失败不会把「正在继续」卡住）
    n0 = sum(1 for c in S.P.calls if c[0] == "resume")
    S.P.p.click("#st-pp")
    assert wait_until(S.P.p, lambda: sum(1 for c in S.P.calls if c[0] == "resume") > n0), "第二次 resume 没发"
    S.close()
