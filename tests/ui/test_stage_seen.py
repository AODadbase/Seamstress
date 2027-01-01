"""stage.js progress() 的 ST.seen 守卫（round7 F-5「屏上永远只有一套数据」）：MUSIC.onState 换了歌、还没调到 STAGE.commit 的那一段，
index.html 的 markPlaying → flowKick(true) 会同步补画一帧（MUSIC.tick → STAGE.tick → progress）。那一刻 MUSIC 的位置已经是新歌的，
舞台（STAGE._ST.last）还是旧的那一套——progress 不能替 commit 还没看过的那首写位置（原来写进了旧的那一套：还剩 2:50 → 3:15、播放头 0:30 → 0:05）。
这条测试在那一个任务里拦下时间读数 / 三个时间标签 / 卡片「还剩」/ 播放头和时间标签的位移 / 播放键进度环 / 读屏值的每一次写，记下写的时候舞台是哪一套：
提交帧之前（STAGE._ST.last 还是旧的那一套）一次都不许写；提交之后写的是新歌的位置。
冻结时钟（__moManual / __moAdv）每帧 16ms；轮询停住，状态只由测试喂（同 test_c_motion 的 OWN / STALL_POLL）。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_stage_skeleton as SK  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


# 播放位置 = 最近一次喂进来的 pos（不按真实时间插值），换歌以后就是新歌的位置
FREEZE = ("() => { window.__flowHold = true; window.__moManual = true; window.__vt = performance.now(); MUSIC.curPos = () => MUSIC._S.pos;"
          " document.activeElement && document.activeElement.blur(); }")
OWN = "() => { if (!window.__os) { window.__os = MUSIC.onState; MUSIC.onState = () => {}; } }"
STALL_POLL = """() => { if (window.__pollStalled !== undefined) return; window.__pollStalled = false; const a = api;
  api = (name, args) => name === 'state' ? (window.__pollStalled = true, new Promise(() => {})) : a(name, args); }"""
# 喂一次状态 = poll() 里和这里有关的两步，同一个任务里：先按新阶段写顶栏芯片，再 MUSIC.onState（→ markPlaying → flowKick → … → STAGE.commit）。
# __wlog 只在这一个任务里开着
FEED = """(s) => { lastPhase = s.phase; lastLcu = !!s.lcu; lastGame = !!s.game; setText($('#phase'), phaseText());
  window.__wlog = []; try { window.__os(s); } finally { const l = window.__wlog; window.__wlog = null; return l; } }"""
ADV = """async () => { window.__vt += 16;
  if (MUSIC._S.playing) MUSIC.tick(__vt, {energy: .62, pulse: .5, accent: '', once: false});
  await __moAdv(16, 16); }"""
# 在节点实例上挂访问器：每次写先记下（写的是什么、这时舞台提交的是哪一套），再交给原型上的实现
INSTR = """() => { const e = STAGE._ST.el;
  const who = () => { const l = STAGE._ST.last; return l ? l.playing + '|' + l.track : ''; };
  const mark = (n, v) => { if (window.__wlog) window.__wlog.push({n, v: String(v), last: who()}); };
  const desc = (o, k) => { for (let p = Object.getPrototypeOf(o); p; p = Object.getPrototypeOf(p)) { const d = Object.getOwnPropertyDescriptor(p, k); if (d) return d; } };
  const hook = (o, k, n) => { const d = desc(o, k); Object.defineProperty(o, k, {configurable: true, get() { return d.get.call(this); }, set(v) { mark(n, v); d.set.call(this, v); }}); };
  const nodes = [['tp', e.tp], ['t0', e.t0], ['t1', e.t1]].concat(Object.entries(e.cards).map(([id, c]) => ['rem:' + id, c.rem]));
  for (const [n, x] of nodes) if (x) hook(x, 'textContent', n);
  for (const [n, st] of [['tpx', e.tp.style], ['phx', e.ph.style]]) Object.defineProperty(st, 'transform', {configurable: true,   // CSS 属性不在原型链上（命名属性），走 get/setProperty
    get() { return this.getPropertyValue('transform'); }, set(v) { mark(n, v); this.setProperty('transform', v); }});
  const sp = e.pp.style.setProperty; e.pp.style.setProperty = function (k, v) { if (k === '--st-k') mark('k', v); return sp.apply(this, arguments); };
  const sa = e.wave.setAttribute; e.wave.setAttribute = function (k, v) { if (/^aria-value/.test(k)) mark(k, v); return sa.apply(this, arguments); };
  window.__flowFrames = 0; const mt = MUSIC.tick; MUSIC.tick = function () { if (window.__wlog) window.__flowFrames++; return mt.apply(this, arguments); }; }"""
PROBE = """() => { const e = STAGE._ST.el, l = STAGE._ST.last, c = e.cards[l.playing];
  return {last: l.playing + '|' + l.track, name: e.name.textContent, title: e.title.textContent, tp: e.tp.textContent, t1: e.t1.textContent,
    rem: c ? c.rem.textContent : '', phx: e.ph.style.transform, vnow: e.wave.getAttribute('aria-valuenow')}; }"""
CASES = {   # 换到：场景, 第几首, 标题；scene = 换场景（markPlaying → flowKick 同步补画一帧，守卫要拦的就是这一帧），song = 同场景换歌
    "scene": ("dragon", 0, "Ember Run"),
    "song": ("lobby", 1, "Paper Lanterns"),
}


def state(S, playing, song, pos):
    S.cur.update(playing=playing, song=SK.sid(playing, song), paused=False)
    d = dict(S.P.stub["state"]({})["data"])
    d["pos"] = pos
    return d


@pytest.mark.parametrize("lv", ["full", "lite", "off"])
@pytest.mark.parametrize("what", sorted(CASES))
def test_no_new_position_on_old_set_before_commit(env, lv, what):
    S = SK.Stage(env, look="silk", motion=lv, playing="lobby")
    S.js(FREEZE)
    S.js(OWN)
    S.js(STALL_POLL)
    S.P.p.wait_for_function("() => window.__pollStalled === true", timeout=5000)
    S.js("(s) => window.__os(s)", state(S, "lobby", 0, 30))   # 轮询停住以后由测试提交一次「旧的那一套」：大厅第 1 首，播到 0:30
    for _ in range(3):
        S.js(ADV)
    S.js(INSTR)
    pre = S.js(PROBE)
    assert pre["title"] == "Night Harbor" and pre["tp"] == "0:30" and pre["vnow"] == "30", pre
    playing, song, title = CASES[what]
    log = S.js(FEED, state(S, playing, song, 5))
    frames = S.js("() => window.__flowFrames")
    if what == "scene":
        assert frames >= 1, frames                         # 守卫要拦的那一帧确实在提交之前跑了（否则这条测不出东西）
    early = [x for x in log if x["last"] == pre["last"]]
    assert not early, ("提交之前往旧的那一套上写了", early)
    new_key = playing + "|" + title
    assert any(x["n"] == "tp" and x["v"] == "0:05" and x["last"] == new_key for x in log), log   # 提交之后写的是新歌的位置
    fr = [S.js(PROBE)]
    for _ in range(4):
        S.js(ADV)
        fr.append(S.js(PROBE))
    for x in fr:                                           # 提交那一帧起：新的一套，新歌的位置
        assert x["last"] == new_key and x["title"] == title and x["tp"] == "0:05" and x["vnow"] == "5", x
    S.close()
