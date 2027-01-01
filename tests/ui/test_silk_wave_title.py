"""round9 PR-6 pr6j（PM 01-01 裁定，评审 ui-critic/reviews/landing-pr6i-motion.md 第 1、2 条）：丝绸舞台 song / press 的两处。

① 数据帧波形塌成一条平线（5/5）：换歌 / 按下换场景的数据帧起，丝带一直是满亮、满高的一条（形状 --d-fast 从旧丝带变成新丝带，不在针前面收成 0 高、
   不退成 .6 的淡影），数据帧起另描一道新丝带的低亮度轮廓（≤ .35）；图形一帧的变化 ≤ .35。lite / off：数据帧就是终态。
② press 大标题硬切太平（5/5）：PM 放开这一条，只给按下换来的新大字——数据帧起屏上只有新字这一个节点（没有旧字、没有两套字），
   跟着缝旗的方向从左往右擦入（clip-path 右沿 + translateX），单调、第 3 帧以内回到静态；其它字照旧数据帧硬切。lite / off：数据帧就是静态。

测试自己喂状态（轮询停住：OWN + STALL_POLL，同 test_stage_hold），共享时钟冻结（__moManual / __moAdv）逐帧推，每帧先按同一虚拟时间补一次
index.html 那一个 rAF（MUSIC.tick），再推时钟。波形量的是两层画布（未播放 #st-cv + 已播放 .st-cvp，后者按 CSS clip-path 只算播放头左边）合成后的 alpha。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_stage_skeleton as SK  # noqa: E402
import sw_env as E  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
np = pytest.importorskip("numpy")

STEP = 1000 / 60
DATA_AT = 9              # 第 9 帧（150ms）喂回话：按下 0ms、松手 100ms（同评审联系表）

FREEZE = ("() => { window.__flowHold = true; window.__moManual = true; window.__vt = performance.now(); MUSIC.curPos = () => MUSIC._S.pos;"
          " document.querySelector('#flow').style.visibility = 'hidden'; document.activeElement && document.activeElement.blur(); }")
OWN = "() => { if (!window.__os) { window.__os = MUSIC.onState; MUSIC.onState = () => {}; } }"
STALL_POLL = """() => { if (window.__pollStalled !== undefined) return; window.__pollStalled = false; const a = api;
  api = (name, args) => name === 'state' ? (window.__pollStalled = true, new Promise(() => {})) : a(name, args); }"""
FEED = """(s) => { lastPhase = s.phase; lastLcu = !!s.lcu; lastGame = !!s.game; setText($('#phase'), phaseText()); window.__os(s); }"""
ADV = """async (ms) => { window.__vt += ms;
  if (MO.level() === 'full' && MUSIC._S.playing && !MUSIC._S.paused) MUSIC.tick(__vt, {energy: .62, pulse: .5, accent: '', once: false});
  await __moAdv(ms, ms); }"""
# 两层画布合成后的 alpha（2×2 下采样，0–255）；ext = 10–90% 宽度上每 4 列、alpha > .1 的行数（扣掉中线 ±3px）的中位数
CV = """() => { const a = document.querySelector('#st-cv'), b = document.querySelector('.st-cvp'), W = a.width, H = a.height;
  const da = a.getContext('2d').getImageData(0, 0, W, H).data, db = b && b.width === W ? b.getContext('2d').getImageData(0, 0, W, H).data : null;
  const cl = b ? /inset\\(0(?:px)? ([\\d.]+)px/.exec(b.style.clipPath || '') : null, sc = W / a.clientWidth;
  const hx = !b ? 0 : !b.style.clipPath || b.style.clipPath === 'none' ? W : W - (cl ? +cl[1] * sc : 0);
  const al = i => { const x = da[i] / 255, y = db && ((i >> 2) % W) < hx ? db[i] / 255 : 0; return x + y - x * y; };
  const cy = H >> 1, px = [], ext = [];
  for (let y = 0; y < H; y += 2) for (let x = 0; x < W; x += 2) px.push(Math.round(255 * al((y * W + x) * 4 + 3)));
  for (let x = Math.round(W * .1); x < W * .9; x += 4) { let n = 0; for (let y = 0; y < H; y++) if (Math.abs(y - cy) > 3 && al((y * W + x) * 4 + 3) > .1) n++; ext.push(n); }
  ext.sort((p, q) => p - q);
  const G = MO.G;
  return {px, ext: ext[ext.length >> 1], lo: G.lo || 0, x: G.x == null ? 1 : G.x, live: MO.TL.live('song') || MO.TL.live('scene'), track: STAGE._ST.last.track}; }"""
# 大字：舞台上（#stage 里；顶栏芯片、下半屏卡片上的场景名是别的控件，量字的 .st-fit 不算）看得见、自己带着某段字的节点；大字的行内 translateX / clip-path 右沿
TITLE = """([t0, t1]) => { const e = STAGE._ST.el, n = e.name;
  const vis = x => x.getClientRects().length > 0 && x.checkVisibility({opacityProperty: true, visibilityProperty: true});
  const own = x => [...x.childNodes].filter(t => t.nodeType === 3).map(t => t.data).join('').trim();
  const all = [...e.st.querySelectorAll('*')].filter(x => !x.closest('.st-fit') && vis(x));
  const m = /translateX\\(([-\\d.]+)px\\)/.exec(n.style.transform), c = /inset\\([^ ]+ ([\\d.]+)px/.exec(n.style.clipPath);
  return {name: n.textContent, nNew: all.filter(x => own(x) === t1).length, nOld: all.filter(x => own(x) === t0).length,
    tx: m ? +m[1] : (n.style.transform ? NaN : 0), clip: c ? +c[1] : (n.style.clipPath ? NaN : 0),
    rest: !n.style.transform && !n.style.clipPath,
    song: e.song.textContent, songRest: !e.song.style.transform && !e.song.style.clipPath && !e.song.style.opacity,
    gh: document.querySelectorAll('.sx-gh').length}; }"""
ACTS = {   # 按的选择器, 回话（喂的状态：场景, 第几首）, 新大字
    "song": ("#st-sw", ("lobby", 1), "大厅"),
    "press": ("#lg-dragon .lg-act", ("dragon", 0), "小龙"),
    "scene": (None, ("dragon", 0), "小龙"),          # 系统自己换场景（没有按下）：只用于 ②「只放开 press」
}


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def state(S, playing, song=0, pos=30):
    S.cur.update(playing=playing, song=SK.sid(playing, song), paused=False)
    d = dict(S.P.stub["state"]({})["data"])
    d["pos"] = pos
    return d


def setup(env, lv):
    S = SK.Stage(env, look="silk", motion=lv, playing="lobby")
    S.js(FREEZE)
    S.js(OWN)
    S.js(STALL_POLL)
    S.P.p.wait_for_function("() => window.__pollStalled === true", timeout=5000)
    S.js(FEED, state(S, "lobby", 0, 30))                  # 轮询停住以后由测试提交「旧的那一套」：大厅第 1 首，播到 0:30
    for _ in range(6):
        S.js(ADV, STEP)
    return S


def run(env, lv, what, probe):
    """0 = pointerdown，100ms 松手，150ms（DATA_AT）喂后端回话（新歌从 0:00 起）。返回 (按下前, 每一帧, 落定, 数据帧下标)；帧 i = 推了 i 帧以后。"""
    sel, (sc, i), _ = ACTS[what]
    S = setup(env, lv)
    pre = probe(S)
    if sel:
        b = S.P.p.locator(sel).bounding_box()
        S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
        S.P.p.mouse.down()
    fr = [probe(S)]
    for k in range(1, 40):
        if sel and abs(k * STEP - 100) < STEP / 2:
            S.P.p.mouse.up()
        S.js(ADV, STEP)
        if k == DATA_AT:
            S.js(FEED, state(S, sc, i, 0))                 # 回话到了：同一个任务里 onState → STAGE.commit（数据帧）
        fr.append(probe(S))
    for _ in range(40):
        S.js(ADV, STEP)
    end = probe(S)
    assert not S.js("() => MO.TL.live()"), "40 帧后还有时间轴在跑"
    S.close()
    return pre, fr, end, DATA_AT


def _alpha(x):
    return np.array(x["px"], dtype=float)


@pytest.mark.parametrize("what", ["song", "press"])
def test_wave_never_flat_after_data_frame(env, what):
    """① full：数据帧起每一帧丝带都在（10–90% 宽度上丝带高度的中位数 ≥ 落定的一半；旧做法数据帧后 6 帧只剩中线 ≈ .13）；
    新丝带的轮廓数据帧就画出来（lo > 0），轮廓透明度 ≤ .35、变形进度一帧 ≤ .35；两层画布合起来，一帧走了全程的多少 ≤ .35（图形的上限）；
    落定后门控清回去、画出来的和静态一样。"""
    pre, fr, end, c = run(env, "full", what, lambda S: S.js(CV))
    assert end["ext"] >= 8 and end["lo"] == 0 and end["x"] == 1 and not end["live"], {k: v for k, v in end.items() if k != "px"}
    assert pre["track"] != end["track"]
    data = fr[c]
    assert data["track"] == end["track"] and data["live"], "数据帧没提交 / 没起动效"
    assert data["lo"] > 0 and data["lo"] * (1 - data["x"]) <= .35 + 1e-6, (data["lo"], data["x"])   # 数据帧就有新丝带的低亮度轮廓
    flat = [(round(i * STEP), x["ext"]) for i, x in enumerate(fr[c:], c) if x["ext"] < .5 * end["ext"]]
    assert not flat, (end["ext"], flat)                    # 没有一帧是平线 / 空的
    xs = [0] + [x["x"] for x in fr[c:]]
    assert max(b - a for a, b in zip(xs, xs[1:])) <= .35 + 1e-6, xs
    assert all(x["lo"] * (1 - x["x"]) <= .35 + 1e-6 for x in fr[c:]), [(x["lo"], x["x"]) for x in fr[c:]]
    p0, p1 = _alpha(pre), _alpha(end)
    d = p1 - p0
    m = np.abs(d) > 12
    assert m.sum() > 500, m.sum()                          # 波形真的换了
    prog = [float(np.clip((_alpha(x) - p0)[m] / d[m], 0, 1).mean()) for x in fr[c - 1:]]
    jumps = [round(b - a, 3) for a, b in zip(prog, prog[1:])]
    assert max(jumps) <= .35, jumps


@pytest.mark.parametrize("lv", ["lite", "off"])
@pytest.mark.parametrize("what", ["song", "press"])
def test_wave_lite_off_instant(env, lv, what):
    """① lite / off：没有装饰动效——数据帧画出来的就是落定的那一张（逐像素），门控一直是静止值。"""
    pre, fr, end, c = run(env, lv, what, lambda S: S.js(CV))
    assert fr[c]["track"] == end["track"] != pre["track"]
    for i, x in enumerate(fr[c:], c):
        assert x["lo"] == 0 and x["x"] == 1, (round(i * STEP), x["lo"], x["x"])
        assert x["px"] == end["px"], (lv, what, round(i * STEP), "数据帧起就该是终态")


def _title(what):
    t0 = "大厅"
    return lambda S: S.js(TITLE, [t0, ACTS[what][2]])


def test_press_title_directional_entrance(env):
    """② full press：数据帧之前屏上只有旧大字；数据帧起（帧 0–3）屏上恰好一个节点带着新大字、没有旧大字、没有 .sx-gh 副本；
    新大字从左往右擦入：translateX 从负值单调升到 0、clip-path 右沿单调收到 0，帧 0 还在进场（不是硬切），第 3 帧以内回到静态（不留行内样式）。
    其它字（歌名行）照旧数据帧硬切。"""
    pre, fr, end, c = run(env, "full", "press", _title("press"))
    assert pre["name"] == "大厅" and pre["nOld"] == 1 and pre["nNew"] == 0, pre
    for i, x in enumerate(fr[:c]):
        assert x["name"] == "大厅" and x["nOld"] == 1 and x["nNew"] == 0 and x["rest"], (round(i * STEP), x)
    seg = fr[c:c + 4]
    for j, x in enumerate(seg):
        assert x["name"] == "小龙" and x["nNew"] == 1 and x["nOld"] == 0 and x["gh"] == 0, (j, x)   # 只有新字这一个节点
        assert x["song"] == end["song"] and x["songRest"], (j, x)                                   # 其它字数据帧硬切
    assert seg[0]["tx"] < 0 and seg[0]["clip"] > 0, seg[0]                                       # 帧 0 在进场
    assert all(x["tx"] <= 0 and x["clip"] >= 0 for x in seg), seg                                # 只从左边来、不越过终位（不回弹）
    txs, cls = [x["tx"] for x in seg], [x["clip"] for x in seg]
    assert all(b >= a for a, b in zip(txs, txs[1:])) and all(b <= a for a, b in zip(cls, cls[1:])), (txs, cls)
    assert any(x["rest"] for x in seg), seg                                                      # 第 3 帧以内到静态
    k = next(j for j, x in enumerate(seg) if x["rest"])
    assert all(x["rest"] and x["name"] == "小龙" and x["nNew"] == 1 and x["nOld"] == 0 for x in fr[c + k:]), "回到静态以后又动了"
    assert end["rest"] and end["nNew"] == 1


@pytest.mark.parametrize("lv", ["lite", "off"])
def test_press_title_lite_off_hard_cut(env, lv):
    """② lite / off：没有进场，数据帧新大字就在静态位置（没有行内 transform / clip-path），屏上只有它一个。"""
    pre, fr, end, c = run(env, lv, "press", _title("press"))
    assert all(x["rest"] and x["nOld"] == 1 and x["nNew"] == 0 for x in fr[:c])
    for i, x in enumerate(fr[c:], c):
        assert x["name"] == "小龙" and x["rest"] and x["nNew"] == 1 and x["nOld"] == 0, (round(i * STEP), x)


@pytest.mark.parametrize("what", ["song", "scene"])
def test_title_hard_cut_without_press(env, what):
    """② 只放开 press：换歌（大字不换）、系统自己换场景（大字换了，但没有按下），大字都没有任何行内进场样式，数据帧硬切。"""
    pre, fr, end, c = run(env, "full", what, _title(what))
    want = ACTS[what][2]
    assert all(x["rest"] for x in fr), [x for x in fr if not x["rest"]][:2]
    assert all(x["name"] == want and x["nNew"] == 1 for x in fr[c:]), fr[c]
