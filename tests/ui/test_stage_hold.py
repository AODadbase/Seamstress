"""stage.js 压暗欠着提交的窗口（LANDING-PLAN §5.2，round7 F-5「屏上永远只有一套数据」）：STAGE.fx.hold 返回 true 之后、STAGE.release() 之前，
屏上只有上一次提交的那一套——舞台字、卡片、播放头和三个时间标签、顶栏芯片；这期间再到的提交（轮询）只记着，放开那一帧整份提交一次。

现状：pr6d 起 silk_fx.js 的 STAGE.fx.hold 一律返回 false（不再欠着提交），产品里走不到这个窗口；但 stage.js 的契约（fx.hold / release / holding）
还在、别的外观 / 动效挂上就会用。这里挂一个测试用的 fx.hold（和 PR-6 初版 silk_fx 一样：换场景 / 换歌就欠着，--d-base 后在共享时钟上放开），
只测 stage.js 这一侧（PM 合并复审 12-31 指出的 3 条没被抓住的变异，结果写在 PR 描述里）：
  ① commit() 里「欠着时再提交 → 只对齐芯片、返回」改成清掉欠账接着走：不等价。第二次轮询 fx.hold 还认得出来（同样的新状态）时会重新欠上，
     屏上的数据和原来一样，差别只是 fx.hold 被再问一次（= 动效层的压暗重起一遍，hk 抓）；认不出来（已经停了）时新数据当场上屏、放开时什么都不做（stop 抓）；
  ② progress() 去掉「|| ST.hold」：压暗中播放头和时间读数跟着新歌走；
  ③ holdChip() 变空：顶栏芯片压暗中就是新阶段。
写这条测试时查出的真问题（stage.js 已改）：MUSIC.onState 换歌后、调到 commit 之前，markPlaying → flowKick 同步补画一帧会走到 progress，
  那时还没欠上，旧的那一套上就写进了新歌的位置（还剩 2:50 → 3:15、播放头 0:30 → 0:05）；progress 现在不替 commit 还没看过的那首写位置。
冻结时钟（__moManual / __moAdv）每帧 16ms；轮询停住，状态只由测试喂（SKILL「测试喂状态时屏蔽轮询」，同 test_c_motion 的 OWN / STALL_POLL）。"""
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


# 播放位置 = 最近一次喂进来的 pos（不按真实时间插值：两帧之间隔多久真实时间都是同一个读数；换歌以后就是新歌的位置，② 靠它）
FREEZE = ("() => { window.__flowHold = true; window.__moManual = true; window.__vt = performance.now(); MUSIC.curPos = () => MUSIC._S.pos;"
          " document.activeElement && document.activeElement.blur(); }")
OWN = "() => { if (!window.__os) { window.__os = MUSIC.onState; MUSIC.onState = () => {}; } }"
STALL_POLL = """() => { if (window.__pollStalled !== undefined) return; window.__pollStalled = false; const a = api;
  api = (name, args) => name === 'state' ? (window.__pollStalled = true, new Promise(() => {})) : a(name, args); }"""
# 喂一次状态 = poll() 里和这里有关的两步，同一个任务里：先按新阶段写顶栏芯片，再 MUSIC.onState（→ STAGE.commit）
FEED = """(s) => { lastPhase = s.phase; lastLcu = !!s.lcu; lastGame = !!s.game; setText($('#phase'), phaseText()); window.__os(s); }"""
# 测试用的 fx.hold：换场景 / 换歌（对上一次提交的那一套）就欠着，--d-base 后放开；已经排了放开就不再排（第二次认出来也只等同一次放开）
HOOK = """() => { window.__rel = 0; window.__hk = 0;
  STAGE.fx.hold = (m, p) => {
    const h = !!(p.playing && m.playing && (p.playing !== m.playing || (p.track && m.track && p.track !== m.track)));
    if (h) { window.__hk++; if (!MO.TL.live('thold')) MO.TL('thold', [{t: MO.D.base, d: 0, fn: () => { window.__rel++; STAGE.release(); }}], {lead: 0}); }
    return h; }; }"""
# 推一帧：index.html 那一个 rAF 停着，按同一虚拟时间调一次 MUSIC.tick（→ STAGE.tick → progress，播放头 / 时间标签逐帧跟进度就在这里），再推共享时钟
ADV = """async () => { window.__vt += 16;
  if (MUSIC._S.playing) MUSIC.tick(__vt, {energy: .62, pulse: .5, accent: '', once: false});
  await __moAdv(16, 16); }"""
PROBE = """() => { const e = STAGE._ST.el, l = STAGE._ST.last;
  return {last: [l.playing, l.track, l.state], name: e.name.textContent, title: e.title.textContent, kk: e.kk.textContent,
    cards: [...document.querySelectorAll('#lkr .lg-card')].map(c => c.dataset.scene + ':' + c.dataset.state).join(','),
    now: [...document.querySelectorAll('#lkr .lg-now, #lkr .lg-rem')].map(n => n.textContent).join('|'),
    tp: e.tp.textContent, t0: e.t0.textContent, t1: e.t1.textContent, tpx: e.tp.style.transform, phx: e.ph.style.transform,
    phh: e.ph.hidden, k: e.pp.style.getPropertyValue('--st-k'), vnow: e.wave.getAttribute('aria-valuenow'),
    chip: document.querySelector('#phase').textContent, commits: STAGE._ST.commits, hold: STAGE.holding(), rel: window.__rel, hk: window.__hk}; }"""
SHOWN = ("last", "name", "title", "kk", "cards", "now", "tp", "t0", "t1", "tpx", "phx", "phh", "k", "vnow", "chip")
TIMES = ("tp", "t0", "t1", "tpx", "phx", "k", "vnow")


def state(S, playing, song=0, pos=30):
    if playing:
        S.cur.update(playing=playing, song=SK.sid(playing, song), paused=False)
    else:
        S.cur.update(playing="", song="", paused=False)
    d = dict(S.P.stub["state"]({})["data"])
    if playing:
        d["pos"] = pos
    return d


def setup(env, lv):
    S = SK.Stage(env, look="silk", motion=lv, playing="lobby")
    S.js(FREEZE)
    S.js(OWN)
    S.js(STALL_POLL)
    S.P.p.wait_for_function("() => window.__pollStalled === true", timeout=5000)
    S.js(FEED, state(S, "lobby", 0, 30))                  # 轮询停住以后由测试提交一次「旧的那一套」：大厅第 1 首，播到 0:30
    for _ in range(3):
        S.js(ADV)
    S.js(HOOK)
    return S


@pytest.mark.parametrize("lv", ["full", "lite"])
@pytest.mark.parametrize("second", ["same", "stop"])
def test_hold_window_shows_only_old_set(env, lv, second):
    """换场景（大厅 0:30 → 小龙 0:05，顶栏 大厅 → 游戏中）被欠着：放开之前每一帧屏上都是旧的那一套；中途再来一次轮询（同样的新状态 / 已经停了）
    也只记着；放开那一帧整份提交最新的那次，之后不再提交。"""
    S = setup(env, lv)
    pre = S.js(PROBE)
    assert pre["last"][0] == "lobby" and pre["tp"] == "0:30" and pre["t1"] == "3:20" and pre["chip"] and not pre["hold"], pre
    new = state(S, "dragon", 0, 5)
    S.js(FEED, new)
    assert S.js("() => phaseText()") != pre["chip"]       # 新阶段的字确实不一样（否则 ③ 测不出来）
    fr = [S.js(PROBE)]
    assert fr[0]["hold"], fr[0]
    rel_at = None
    for i in range(1, 40):
        if i == 4:                                         # 压暗中又来一次轮询
            S.js(FEED, new if second == "same" else state(S, ""))
        S.js(ADV)
        fr.append(S.js(PROBE))
        if rel_at is None and fr[-1]["rel"]:
            rel_at = i
        if rel_at is not None and i >= rel_at + 6:
            break
    assert rel_at is not None, fr[-1]
    base = S.js("() => MO.D.base")
    assert rel_at * 16 >= base, (rel_at, base)             # 放开由测试挂的时间轴决定（--d-base），不是被中途的轮询提前放开
    for i, x in enumerate(fr[:rel_at]):
        assert x["hold"] and x["rel"] == 0, (i * 16, x)
        assert x["commits"] == pre["commits"], (i * 16, "压暗中不能提交", x)
        for k in SHOWN:
            assert x[k] == pre[k], (i * 16, k, pre[k], x[k])   # 屏上只有旧的那一套（播放头 / 三个时间标签 / 芯片同样停在旧值）
    r = fr[rel_at]
    want = ["dragon", "Ember Run", "play"] if second == "same" else ["", "", "idle"]
    assert not r["hold"] and r["rel"] == 1 and r["commits"] == pre["commits"] + 1, r   # 放开：整份提交一次
    assert r["last"] == want, (r["last"], want)
    assert r["chip"] == S.js("() => phaseText()"), r       # 芯片在放开那一帧才换
    if second == "same":
        assert r["name"] == "小龙" and r["title"] == "Ember Run" and r["tp"] == "0:05" and r["phx"] != pre["phx"], r
        assert r["chip"] != pre["chip"], r
    else:
        assert r["name"] != pre["name"] or r["kk"] != pre["kk"], r
    for x in fr[rel_at + 1:]:
        assert x["commits"] == r["commits"] and x["rel"] == 1 and not x["hold"], x   # 只放开一次、之后不再补提交
    # 欠着时再到的提交不再问 fx.hold（只记着「还欠一次」）：问第二次 = 动效层的压暗被重新起一遍（PR-6 初版 silk_fx 的 hold 里就是 sceneFx / songFx）
    assert all(x["hk"] == 1 for x in fr), [x["hk"] for x in fr]
    S.close()
