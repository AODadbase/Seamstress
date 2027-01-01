"""round9 PR-6 pr6j（PM 01-01 裁定，评审 ui-critic/reviews/landing-pr6i-motion.md 第 1、2 条）：丝绸舞台 song / press 的两处。
pr6k（评审 landing-pr6j-motion.md）：① 拿掉新丝带的 .3 预告轮廓（5/5 读成第二条波形）——任何一帧每张画布只描一条丝带；
② press 大字数据帧就露出一半（至少整个第一个字），前沿 10px 羽化遮罩（不是 clip-path 硬边），盒子上下放宽把投影包进来；
遗留 ④ 扫光收尾淡到静止亮度（不在走完那一帧一步掉回去）。

① 数据帧波形塌成一条平线（5/5）：换歌 / 按下换场景的数据帧起，丝带一直是满亮、满高的一条（形状 --d-fast 从旧丝带变成新丝带，不在针前面收成 0 高、
   不退成 .6 的淡影）；pr6k 起不另描新形状的轮廓（屏上只有一条）；图形一帧的变化 ≤ .35。lite / off：数据帧就是终态。
② press 大标题硬切太平（5/5）：PM 放开这一条，只给按下换来的新大字——数据帧起屏上只有新字这一个节点（没有旧字、没有两套字），
   跟着缝旗的方向从左往右擦入（pr6k：羽化遮罩前沿 + translateX），单调、第 3 帧以内回到静态；其它字照旧数据帧硬切。lite / off：数据帧就是静态。

测试自己喂状态（轮询停住：OWN + STALL_POLL，同 test_c_motion），共享时钟冻结（__moManual / __moAdv）逐帧推，每帧先按同一虚拟时间补一次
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
SWEEP_END = 2.5          # 遗留 ④：针走完（门控复位）前 4 帧里，两层画布平均 alpha（0–255）一帧变化的上限；pr6j 走完那一帧整段提亮一下没了 ≈ 6
OLD_HI = .65             # 遗留 ③：按下换场景时正在放的旧旗降到的透明度（silk_fx.js OLD_HI）
DATA_AT = 9              # 第 9 帧（150ms）喂回话：按下 0ms、松手 100ms（同评审联系表）

FREEZE = ("() => { window.__flowHold = true; window.__moManual = true; window.__vt = performance.now(); MUSIC.curPos = () => MUSIC._S.pos;"
          " document.querySelector('#flow').style.visibility = 'hidden'; document.activeElement && document.activeElement.blur(); }")
OWN = "() => { if (!window.__os) { window.__os = MUSIC.onState; MUSIC.onState = () => {}; } }"
STALL_POLL = """() => { if (window.__pollStalled !== undefined) return; window.__pollStalled = false; const a = api;
  api = (name, args) => name === 'state' ? (window.__pollStalled = true, new Promise(() => {})) : a(name, args); }"""
# pr6k：每张丝带画布（#st-cv / .st-cvp）每画一次（clearRect 起算）描了几次边——丝带 = 一次填充 + 一次描边；多描一道 = 屏上多了一条形状（pr6j 的预告轮廓）
STROKES = """() => { if (window.__sk) return; const P = CanvasRenderingContext2D.prototype, cr = P.clearRect, st = P.stroke, cur = new Map();
  const ours = c => c && (c.id === 'st-cv' || c.classList.contains('st-cvp'));
  window.__sk = {max: 0, paints: 0};
  P.clearRect = function (...a) { if (ours(this.canvas)) { cur.set(this.canvas, 0); __sk.paints++; } return cr.apply(this, a); };
  P.stroke = function (...a) { if (cur.has(this.canvas)) { const n = cur.get(this.canvas) + 1; cur.set(this.canvas, n); __sk.max = Math.max(__sk.max, n); } return st.apply(this, a); }; }"""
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
  const sk = window.__sk ? {max: __sk.max, paints: __sk.paints} : null; if (window.__sk) { __sk.max = 0; __sk.paints = 0; }
  return {px, ext: ext[ext.length >> 1], lo: G.lo || 0, x: G.x == null ? 1 : G.x, base: G.base, live: MO.TL.live('song') || MO.TL.live('scene'), track: STAGE._ST.last.track, sk}; }"""
# 大字：舞台上（#stage 里；顶栏芯片、下半屏卡片上的场景名是别的控件，量字的 .st-fit 不算）看得见、自己带着某段字的节点；大字的行内 translateX；
# pr6k：遮罩前沿（mask-image 线性渐变的两个停点：不透明到 a − 羽化、a 处透明）换算成露出的比例 rev（相对字的左端 / 字宽）、羽化宽 fe；第一个字的右沿 g1（比例）；
# 盒子（遮罩画得到的范围）上下离字的行盒多远（pt / pb）和大字投影伸出去多远（drop-shadow 的 y 偏移 ± 1.5 × 模糊半径：Chromium 高斯 σ = 半径 / 2，3σ 以内）；有没有 clip-path 硬边
TITLE = """([t0, t1]) => { const e = STAGE._ST.el, n = e.name;
  const vis = x => x.getClientRects().length > 0 && x.checkVisibility({opacityProperty: true, visibilityProperty: true});
  const own = x => [...x.childNodes].filter(t => t.nodeType === 3).map(t => t.data).join('').trim();
  const all = [...e.st.querySelectorAll('*')].filter(x => !x.closest('.st-fit') && vis(x));
  const m = /translateX\\(([-\\d.]+)px\\)/.exec(n.style.transform), mi = n.style.maskImage || n.style.webkitMaskImage || '';
  const rg = document.createRange(); rg.selectNodeContents(n); const r = rg.getBoundingClientRect(), b = n.getBoundingClientRect();
  const t = n.firstChild, r1 = document.createRange(); r1.setStart(t, 0); r1.setEnd(t, [...t.data][0].length);
  const st = mi ? [...mi.matchAll(/([-\\d.]+)px/g)].map(x => +x[1]) : [];
  const sh = /drop-shadow\\((?:rgba?\\([^)]*\\)\\s*)?([-\\d.]+)px\\s+([-\\d.]+)px\\s+([-\\d.]+)px/.exec(getComputedStyle(n).filter) || [0, 0, 0, 0];
  const l = r.left - b.left, props = ['transform', 'mask-image', '-webkit-mask-image', 'clip-path', 'padding-top', 'padding-bottom', 'margin-top', 'margin-bottom', 'background-size', 'background-position'];
  return {name: n.textContent, nNew: all.filter(x => own(x) === t1).length, nOld: all.filter(x => own(x) === t0).length,
    tx: m ? +m[1] : (n.style.transform ? NaN : 0), mask: !!mi, rev: st.length === 2 ? (st[1] - l) / r.width : (mi ? NaN : 1), fe: st.length === 2 ? st[1] - st[0] : 0,
    g1: (r1.getBoundingClientRect().right - r.left) / r.width, clip: n.style.clipPath,
    pt: r.top - b.top, pb: b.bottom - r.bottom, shUp: 1.5 * +sh[3] - +sh[2], shDn: +sh[2] + 1.5 * +sh[3], top: r.top,
    rest: props.every(p => !n.style.getPropertyValue(p)),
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
    S.js(STROKES)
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
    数据帧就在变形（lo > 0），变形进度一帧 ≤ .35；两层画布合起来，一帧走了全程的多少 ≤ .35（图形的上限）；
    pr6k：任何一帧只有一条丝带——每张画布每画一次只描一次边（pr6j 的 .3 预告轮廓 = 第二次描边）；
    遗留 ④：扫光收尾淡到静止——针后提亮走完（门控复位）的前一帧，两层画布和落定的差 ≤ SWEEP_END（pr6j 走完前一帧还亮着一整段）；
    落定后门控清回去、画出来的和静态一样。"""
    pre, fr, end, c = run(env, "full", what, lambda S: S.js(CV))
    assert end["ext"] >= 8 and end["lo"] == 0 and end["x"] == 1 and not end["live"], {k: v for k, v in end.items() if k != "px"}
    assert pre["track"] != end["track"]
    data = fr[c]
    assert data["track"] == end["track"] and data["live"], "数据帧没提交 / 没起动效"
    assert data["lo"] > 0 and data["x"] < 1, (data["lo"], data["x"])                      # 数据帧就在变形（从旧形状起）
    sk = [(round(i * STEP), x["sk"]) for i, x in enumerate(fr[c:], c)]
    assert all(x and x["paints"] > 0 for _, x in sk), sk                                  # 每帧都真画了
    assert all(x["max"] == 1 for _, x in sk), sk                                           # 每张画布每画一次只描一条丝带（没有第二道轮廓）
    flat = [(round(i * STEP), x["ext"]) for i, x in enumerate(fr[c:], c) if x["ext"] < .5 * end["ext"]]
    assert not flat, (end["ext"], flat)                    # 没有一帧是平线 / 空的
    xs = [0] + [x["x"] for x in fr[c:]]
    assert max(b - a for a, b in zip(xs, xs[1:])) <= .35 + 1e-6, xs
    p0, p1 = _alpha(pre), _alpha(end)
    d = p1 - p0
    m = np.abs(d) > 12
    assert m.sum() > 500, m.sum()                          # 波形真的换了
    prog = [float(np.clip((_alpha(x) - p0)[m] / d[m], 0, 1).mean()) for x in fr[c - 1:]]
    jumps = [round(b - a, 3) for a, b in zip(prog, prog[1:])]
    assert max(jumps) <= .35, jumps
    k = next(i for i, x in enumerate(fr[c:], c) if x["base"] == 1)                       # 针走完、门控复位的那一帧
    mean = [round(float(_alpha(x).mean()), 2) for x in fr[k - 4:k + 1]]
    assert max(abs(b - a) for a, b in zip(mean, mean[1:])) <= SWEEP_END, mean              # 收尾几帧一帧的变化小：淡到静止，不是一步掉回去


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
    新大字从左往右擦入：translateX 从负值单调升到 0、露出的比例单调升，帧 0 还在进场（不是硬切），第 3 帧以内回到静态（不留行内样式）。
    pr6k（评审 landing-pr6j-motion：150ms 只露出「小」的一撇、硬边竖着切过字、投影被切）：帧 0 就露出 45–60%、且至少整个第一个字；
    前沿是 8–12px 的羽化遮罩（不是 clip-path 硬边）；进场的每一帧遮罩画得到的盒子上下都包住大字的投影（盒子离行盒 ≥ 投影伸出去的距离）。
    其它字（歌名行）照旧数据帧硬切。"""
    pre, fr, end, c = run(env, "full", "press", _title("press"))
    assert pre["name"] == "大厅" and pre["nOld"] == 1 and pre["nNew"] == 0, pre
    for i, x in enumerate(fr[:c]):
        assert x["name"] == "大厅" and x["nOld"] == 1 and x["nNew"] == 0 and x["rest"], (round(i * STEP), x)
    seg = fr[c:c + 4]
    for j, x in enumerate(seg):
        assert x["name"] == "小龙" and x["nNew"] == 1 and x["nOld"] == 0 and x["gh"] == 0, (j, x)   # 只有新字这一个节点
        assert x["song"] == end["song"] and x["songRest"], (j, x)                                   # 其它字数据帧硬切
        assert not x["clip"], (j, x)                                                                 # 没有 clip-path 硬边
        assert abs(x["top"] - end["top"]) < .5, (j, x["top"], end["top"])                            # 放宽盒子不挪字
    f0 = seg[0]
    assert f0["mask"] and f0["tx"] < 0 and f0["rev"] < 1, f0                                      # 帧 0 在进场
    assert .45 <= f0["rev"] <= .6 and f0["rev"] >= f0["g1"] - 1e-3, f0                            # 帧 0 就露出一半、整个第一个字
    ms = [x for x in seg if x["mask"]]
    assert all(8 <= x["fe"] <= 12 for x in ms), [x["fe"] for x in ms]                              # 羽化前沿 8–12px
    assert all(x["pt"] >= x["shUp"] and x["pb"] >= x["shDn"] > 0 for x in ms), [(x["pt"], x["pb"], x["shUp"], x["shDn"]) for x in ms]   # 盒子包住投影
    assert all(x["tx"] <= 0 for x in seg), seg                                                   # 只从左边来、不越过终位（不回弹）
    txs, rv = [x["tx"] for x in seg], [x["rev"] for x in seg]
    assert all(b >= a for a, b in zip(txs, txs[1:])) and all(b >= a for a, b in zip(rv, rv[1:])), (txs, rv)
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


OLDFLAG = """() => { const c = document.querySelector('#lg-lobby'), cs = getComputedStyle(c, '::after');
  return {o: +cs.opacity, sc: cs.scale, hi: c.style.getPropertyValue('--sx-hi'), st: c.dataset.state, pend: MO.TL.live('pend')}; }"""


@pytest.mark.parametrize("lv", ["full", "lite", "off"])
def test_press_old_flag_dims_then_restores_without_reply(env, lv):
    """遗留 ③（pr6k）：按别的卡换场景，pointerdown 那一帧正在放的旧旗降一档（透明度 OLD_HI，形状不动）；后端一直不回话（轮询停住）：
    --d-hold 后跟着等回话的标记回满（一帧变化 ≤ .35），走完卡上不留行内变量。off：一直不动。"""
    S = setup(env, lv)
    pre = S.js(OLDFLAG)
    assert pre["st"] == "playing" and pre["o"] == 1 and not pre["hi"], pre
    b = S.P.p.locator("#lg-dragon .lg-act").bounding_box()
    S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    S.P.p.mouse.down()
    fr = [S.js(OLDFLAG)]
    for k in range(1, 150):
        if abs(k * STEP - 100) < STEP / 2:
            S.P.p.mouse.up()
        S.js(ADV, STEP)
        fr.append(S.js(OLDFLAG))
    S.close()
    os_ = [x["o"] for x in fr]
    assert all(x["st"] == "playing" and x["sc"] == pre["sc"] for x in fr), fr[:3]                  # 没提交、形状不动
    if lv == "off":
        assert all(o == 1 and not x["hi"] for o, x in zip(os_, fr)), os_
        return
    assert abs(os_[0] - OLD_HI) < 1e-3, os_[:3]                                                    # 按下那一帧就降一档
    assert max(abs(b_ - a) for a, b_ in zip([1] + os_, os_)) <= .35 + 1e-6, os_                     # 一帧变化 ≤ .35
    assert all(abs(o - OLD_HI) < 1e-3 for o in os_[:int(1500 / STEP)]), os_                         # 等回话期间一直是这一档
    assert os_[-1] == 1 and not fr[-1]["hi"] and not fr[-1]["pend"], fr[-1]                          # 没回话：回满、不留行内变量
    assert all(b_ >= a - 1e-6 for a, b_ in zip(os_, os_[1:])), os_                                  # 只往回走

