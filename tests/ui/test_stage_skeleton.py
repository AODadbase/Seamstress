"""round9 PR-3：配乐屏新骨架 + 共用提交（LANDING-PLAN §1.1–1.3、§4、§5.1、§7 PR-3；MOTION-DESIGN §2 第 10 / 11 条、§10）。

- #lkr（#stage + #lgroups）只在 <html data-look> 不为空时存在；data-look 为空 = 经典，一个节点都不多、逐像素不变；
- STAGE.commit()：舞台、所有卡片、顶栏芯片、读屏标签在同一个任务里写完（≤ 1ms，不读布局）；fitTitle() 在提交前离屏量好；
- 场景模型 + nextStop()（关着的场景跳过并点名，绕回当前 = 不换歌）；
- 键盘顺序 = 眉标 → 播放控制 → 波形 → 各组卡片；#skip-play 指向 #stage 的播放控制；
- 同一页连续 20 次换场景 + 2 次换一首（round7 qa/multi.py 的移植），5 个尺寸 × 两款外观：每次落定所有文字面不透明度 ≥ .99、
  fill:forwards 残留 0、恰好 1 张「正在放」、各处指向同一场景；逐帧没有新旧并存、新骨架上没有 CSS / WAAPI 动画
  （round9 PR-6 起丝绸的动效走共享时钟的时间轴、只写行内透明度 / 位移，落定 = 时间轴走完）；
- 动效底座 MO.TL / MO.G / __moLog 只有测试钩子；时间标签避让（§2 第 10 条）；新类名不撞名（qa I8）。"""
import json
import os
import random
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_party_page as T  # noqa: E402
from ui_wait import FRAME_PROBE, frame_shortfall, quiet, repaint, wait_until  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UI = os.path.join(ROOT, "seamstress", "ui")

# ---------------- 夹具：三组八个场景（一个关着、一个没配歌），每个场景一份播放列表 ----------------
GROUPS = [("client", ["lobby", "matchmaking", "champ_select"]), ("rift", ["rift", "first_blood", "dragon"]), ("result", ["victory", "defeat"])]
SONGS = {"lobby": ["Night Harbor", "Paper Lanterns", "Glass Harbor"], "matchmaking": ["Queue Pop", "Ready Check"],
         "champ_select": ["Draft Ink", "Loading Seam"], "rift": ["Tidewater", "Long Lane", "Moss & Iron", "Brushfire", "Quiet Jungle"],
         "first_blood": ["First Thread"], "dragon": ["Ember Run", "Kiln"], "victory": ["Bright Selvedge", "Gold Thimble"], "defeat": []}
OFF = {"first_blood"}
PHASE = {"lobby": "Lobby", "matchmaking": "Matchmaking", "champ_select": "ChampSelect", "rift": "InProgress", "first_blood": "InProgress",
         "dragon": "InProgress", "victory": "EndOfGame", "defeat": "EndOfGame"}
NEXT = {"lobby": ["matchmaking"], "matchmaking": ["champ_select"], "champ_select": ["rift"], "rift": ["victory"], "dragon": ["rift"],
        "victory": ["lobby"]}                      # 夹具下的下一站（战败结算开着但没配歌：照样列出，第二行写「那里还没配歌」→ 见 test_next_stop_rules）
NEXT["rift"] = ["victory", "defeat"]
PLAYABLE = [s for s, v in SONGS.items() if v and s not in OFF]
SIZES = [(1920, 1080), (1440, 900), (1280, 800), (960, 680), (720, 450)]


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def sid(scene, i):
    return f"{scene}-{i}"


def moments():
    return [{"group": g, "items": [{"id": i, "enabled": i not in OFF, "local": False, "phase": "", "type": "playlist" if SONGS[i] else "",
                                    "ref": "pl-" + i if SONGS[i] else "", "label": ("Mix " + i) if SONGS[i] else "", "count": len(SONGS[i]), "tarot": None}
                                   for i in ids]} for g, ids in GROUPS]


class Stage:
    """一页：状态由测试控制（cur），试听 = 换场景（后端 test 接口），scene_jump = 换歌；轮询照常 250ms 一次。"""

    def __init__(self, env, look="silk", w=1440, h=900, motion="full", lang="zh", playing="lobby", paused=False, remote=False, theme="", init_js=None):
        b, port = env
        self.cur = {"playing": "", "song": "", "paused": paused}
        st = T.fx("state.idle")
        self.st = st

        def state(a):
            d = dict(st["data"], party_rev=1)
            sc = self.cur["playing"]
            if sc:
                i = int(self.cur["song"].rsplit("-", 1)[1]) if self.cur["song"] else 0
                d.update(playing=sc, paused=self.cur["paused"], track=SONGS[sc][i], song=sid(sc, i), bpm=120, pos=30, dur=200,
                         phase=PHASE[sc], lcu=True, game=PHASE[sc] == "InProgress", remote=remote)
            else:
                d.update(playing="", track="", phase="Lobby", lcu=True)
            return {"ok": True, "data": d}

        def test(a):
            sc = a.get("id")
            if SONGS.get(sc) and sc not in OFF:
                self.cur.update(playing=sc, song=sid(sc, 0), paused=False)
            return {"ok": True, "data": {}}

        def queue(a):
            sc = a.get("scene")
            return {"ok": True, "data": {"songs": [{"id": sid(sc, i), "name": n, "artist": "A", "dur": 170 + i, "ok": True} for i, n in enumerate(SONGS.get(sc, []))],
                                         "current": self.cur["song"], "loop": False, "kind": "playlist", "label": "Mix " + sc, "remote": remote}}

        def jump(a):
            if a.get("scene") == self.cur["playing"]:
                self.cur["song"] = a["id"]
            return {"ok": True, "data": {}}

        def pause(a):
            self.cur["paused"] = True
            return {"ok": True, "data": {}}

        def resume(a):
            self.cur["paused"] = False
            return {"ok": True, "data": {}}
        if playing:
            self.cur.update(playing=playing, song=sid(playing, 0))
        stubs = T.stubs(**{"test": test, "scene_queue": queue, "scene_jump": jump, "pause": pause, "resume": resume,
                           "moments": {"ok": True, "data": moments()}, "library": {"ok": True, "data": {"songs": {}, "playlists": {}, "scenes": {}}},
                           "tarot": {"ok": True, "data": {"playlist": "", "playlist_name": "", "playlist_count": 0, "day": "2026-12-28", "cards": [], "suits": [], "assign": {}}}})
        stubs["state"] = state
        init = (lambda S0: S0["general"].update(ui_theme=theme)) if theme else None   # 主题：页面第一次读设置就是它（'' 格温 / ink / blue-white）
        self.P = P = E.Page(b, port, None, w=w, h=h, motion=motion, lang=lang, stub=stubs, page="music", init=init, init_js=init_js)
        S = P.S
        S["groups"] = [{"group": g, "ids": ids} for g, ids in GROUPS]
        for g, ids in GROUPS:
            for i in ids:
                S["moments"][i] = {"enabled": i not in OFF, "game_volume": 1.0, "team": "any"}
        P.js("([g, m]) => { SET.groups = g; SET.moments = m; }", [S["groups"], S["moments"]])
        self.polls(2)                                  # 设置里的场景表（游戏声）改过以后至少完整走过一次轮询
        if look:
            P.js("(v) => LOOK.apply(v, {instant: true})", look)
        if playing and look:
            self.wait_scene(playing)
        elif playing:
            P.p.wait_for_function("(s) => window.MUSIC && MUSIC._S.playing === s && document.querySelector('#mstrip')?.dataset.state === 'play'", arg=playing)

    def js(self, code, arg=None):
        return self.P.js(code, arg)

    def polls(self, n=2):
        """等后面再发出 n 次 state 请求：第 n 次发出时，前一次轮询的处理（MUSIC.onState → STAGE.commit）已经同步做完。"""
        k = sum(1 for c in self.P.calls if c[0] == "state") + n
        for _ in range(200):
            if sum(1 for c in self.P.calls if c[0] == "state") >= k:
                return
            self.P.p.wait_for_timeout(25)
        raise AssertionError("轮询没有走")

    def wait_scene(self, scene, track=None, timeout=4000):
        self.P.p.wait_for_function("""([s, t]) => { const m = window.STAGE && STAGE._ST.last; return !!m && m.scene === s && m.playing === s
            && (!t || m.track === t) && document.querySelectorAll('.lg-card').length > 0; }""", arg=[scene, track], timeout=timeout)

    def close(self):
        assert self.P.errs == [], self.P.errs
        self.P.close()


# ---------------- 经典不受影响 ----------------
def test_classic_has_no_stage_and_is_pixel_identical(env):
    """data-look 为空：一个新节点都不建，#groups / #rail 不带 hidden；和把 stage.js 整个拦掉的同一页逐像素、逐个 DOM 节点一致
    （stage.js 不在 = PR-3 之前的经典路径：music.js / picker.js / index.html 的挂钩都只在 STAGE 存在且开着时才走）。"""
    shots, doms = [], []
    for block in (False, True):
        S = _stage_blocked(env) if block else Stage(env, look="", w=1440, h=900, motion="off")
        # 和本 PR 无关、按载入时刻变的三样，两边一样处理再比：背景流线 #flow 按载入时刻画一帧；设置回来之前（档位还是 full）那几帧写在卡片上的 --beat / --energy
        S.js("""() => { document.activeElement && document.activeElement.blur(); window.__moManual = true; document.querySelector('#flow').style.visibility = 'hidden';
            for (const e of document.querySelectorAll('[style*="--beat"]')) { e.style.removeProperty('--beat'); e.style.removeProperty('--energy'); }
            MUSIC.onCards(); }""")      # 进度条按 off 档的位置重画一次（full 那几帧插值过的位置差不到 .0005 时不重写）
        S.P.p.wait_for_function("() => !document.getAnimations().some(a => a.playState === 'running')")   # 载入时的过渡（卡片高亮、光斑）走完
        # 两页各自载入时一路怎么画过来的不一样（机器忙时应用自己的显形计时器先走、顶栏在画过之后又重算样式等），
        # 局部重画的结果和从头画差 1 级灰（PR 184 CI：顶栏右半边 11284 个像素）。截图前两页都从头重画一遍，比的只剩此刻的 DOM 和样式
        repaint(S.P.p)
        r = S.js("""() => ({lk: !!document.querySelector('#lkr, #stage, #lgroups, .lkr, .stg, .lgs'), look: document.documentElement.hasAttribute('data-look'),
                    hid: [document.querySelector('#groups').hidden, document.querySelector('#rail').hidden], stage: typeof window.STAGE})""")
        assert r["lk"] is False and r["look"] is False and r["hid"] == [False, False]
        assert r["stage"] == ("undefined" if block else "object")
        shots.append(S.P.p.screenshot())
        doms.append(S.js("""() => { const out = []; for (const n of document.querySelectorAll('#scr-music *, header *'))
            out.push(n.tagName + '#' + n.id + '.' + (n.getAttribute('class') || '') + '|' + (n.hidden ? 'h' : '') + (n.inert ? 'i' : '') + '|'
                     + [...n.childNodes].filter(c => c.nodeType === 3).map(c => c.data).join('')); return out.join('\\n'); }"""))   # 带上自己的文字：顶栏芯片的字由轮询填，两页的字不一样这里就报
        S.close()
    assert doms[0] == doms[1]
    from io import BytesIO

    from PIL import Image, ImageChops
    d = ImageChops.difference(Image.open(BytesIO(shots[0])).convert("RGB"), Image.open(BytesIO(shots[1])).convert("RGB")).convert("L")
    # 原来这里放过「两次分别载入之间的光栅化抖动」（大厅卡下沿进度线 y≈333、「对局结算」组标签 y≈515–524，最多 9 个像素、灰度差 ≤ 4）：
    # 那也是各自一路画过来的局部重画差，两页都从头重画一遍（repaint）之后一个像素都不差，所以改成严格相等
    hist = d.histogram()
    assert sum(hist[1:]) == 0, (d.getbbox(), sum(hist[1:]), max(i for i, c in enumerate(hist) if c))


def _stage_blocked(env):
    """同一个 Stage 页面，但 stage.js 请求被拦掉（模拟 PR-3 之前）。"""
    orig = E.Page.__init__

    def init(self, browser, port, hof, **kw):
        ctx_new = browser.new_context

        def nc(**k):
            c = ctx_new(**k)
            c.route("**/stage.js", lambda r: r.fulfill(status=200, content_type="application/javascript", body="/* blocked */"))
            return c
        browser.new_context = nc
        try:
            orig(self, browser, port, hof, **kw)
        finally:
            del browser.new_context
    E.Page.__init__ = init
    try:
        return Stage(env, look="", w=1440, h=900, motion="off")
    finally:
        E.Page.__init__ = orig


def test_first_frame_with_look_builds_skeleton_before_data(env):
    """?look=silk：stage.js 加载时同步建好 #lkr（接口还没回来：卡片区是 15 张占位卡、没有一张真卡——PR-5 PM 裁定 1，下半屏不许空着），经典 #groups / #rail 已经藏起来；第一个 rAF 里就是这样。"""
    b, port = env
    ctx = b.new_context(viewport={"width": 1280, "height": 800})
    ctx.add_init_script("""document.addEventListener('DOMContentLoaded', () => requestAnimationFrame(() => { window.__f0 = {
        lk: !!document.querySelector('#lkr #stage'), g: document.querySelector('#groups').hidden, r: document.querySelector('#rail').hidden,
        cards: document.querySelectorAll('#lgroups .lg-card[data-scene]').length, sk: document.querySelectorAll('#lgroups .lg-sk .lg-card').length,
        look: document.documentElement.dataset.look}; }));""")
    p = ctx.new_page()
    p.route("**/api/**", lambda r: None)                      # 接口一直挂着
    p.goto(f"http://127.0.0.1:{port}/index.html?look=silk", wait_until="domcontentloaded")
    p.wait_for_function("() => window.__f0")
    assert p.evaluate("() => window.__f0") == {"lk": True, "g": True, "r": True, "cards": 0, "sk": 15, "look": "silk"}
    ctx.close()


# ---------------- 结构、键盘顺序、跳转按钮 ----------------
def test_keyboard_order_and_every_operation(env):
    """Tab 顺序 = 眉标 → 播放控制（暂停、换一首、音量）→ 波形 → 各组卡片（名字、试听）；每个操作都能用键盘完成：
    眉标 Enter = 为这个场景选歌；暂停 / 继续；换一首 = 跳到列表下一首；卡片名字 Enter = 选歌面板（关掉后焦点回到同一张卡）；
    试听 = 换场景；ContextMenu 键 = 管理场景；#skip-play 回车落到 #stage 的暂停键。"""
    S = Stage(env, motion="off")
    order = S.js("""() => { const L = [...document.querySelectorAll('#lkr button, #lkr [tabindex="0"]')].filter(x => !x.closest('[hidden]') && x.getClientRects().length);
        return L.map(x => x.id || x.className + ':' + x.closest('.lg-card')?.dataset.scene); }""")
    # round9 PR-4：音量（经典同一个组件，经典功能对照表 A12）搬进播放控制，排在「换一首」后面、波形前面
    # round9 PR-5：「换一首」后面是「播放列表」弹层按钮（经典功能对照表 B2；夹具没在对局里，「本局」按钮不出现）
    assert order[:7] == ["st-eb", "st-pp", "st-sw", "st-ql", "ms-mute:undefined", "ms-vtr:undefined", "st-wave"], order
    cards = [x for x in order[7:]]
    assert cards[0] == "lg-name:lobby" and "lg-act:lobby" not in cards          # 正在放的那张没有试听
    assert cards[1:3] == ["lg-name:matchmaking", "lg-act:matchmaking"]
    # 真 Tab 走一遍：从眉标开始，焦点依次落在上面这些控件上
    S.js("() => document.querySelector('#st-eb').focus()")
    seen = [S.js("() => document.activeElement.id || document.activeElement.className + ':' + document.activeElement.closest('.lg-card')?.dataset.scene")]
    for _ in range(len(order) - 1):
        S.P.p.keyboard.press("Tab")
        seen.append(S.js("() => document.activeElement.id || document.activeElement.className + ':' + document.activeElement.closest('.lg-card')?.dataset.scene"))
    assert seen == order
    # 跳到播放控制
    S.js("() => { SKIP.sync(); document.querySelector('#skip-play').focus(); }")
    assert S.js("() => document.querySelector('#skip-play').hidden") is False
    S.P.p.keyboard.press("Enter")
    assert S.js("() => document.activeElement.id") == "st-pp"
    # 暂停 → 继续
    S.P.p.keyboard.press("Enter")
    assert S.js("() => [MUSIC._S.paused, document.querySelector('#st-pp').getAttribute('aria-label'), document.querySelector('#st-eb .st-kk').textContent]") == [True, "继续", "暂停中"]
    S.P.p.keyboard.press("Space")
    # round9 pr6f：丝绸里继续等 resume 的回话才翻（和开始放歌同一条规则，test_silk_motion.py test_play_and_resume_flip_on_reply）
    S.P.p.wait_for_function("() => !MUSIC._S.paused")
    assert S.js("() => [MUSIC._S.paused, document.querySelector('#st-pp').getAttribute('aria-label')]") == [False, "暂停"]
    wait_until(S.P.p, lambda: {"pause", "resume"} <= {c[0] for c in S.P.calls})
    names = [c[0] for c in S.P.calls]
    assert "pause" in names and "resume" in names
    # 换一首 = 列表下一首（scene_jump），轮询回来后歌名、第几首都跟上
    S.js("() => document.querySelector('#st-sw').focus()")
    S.P.p.keyboard.press("Enter")
    S.wait_scene("lobby", track="Paper Lanterns")
    assert [a for n, a in S.P.calls if n == "scene_jump"] == [{"scene": "lobby", "id": "lobby-1"}]
    assert S.js("() => document.querySelector('#st-eb .st-ord').textContent") == "02 / 03"
    # 眉标 Enter = 为当前场景选歌
    S.js("() => document.querySelector('#st-eb').focus()")
    S.P.p.keyboard.press("Enter")
    S.P.p.wait_for_selector("#drawer.open")
    assert S.js("() => [target, document.querySelector('#lkr').inert]") == ["lobby", True]     # 面板盖着：新骨架 inert
    S.P.p.keyboard.press("Escape")
    S.P.p.wait_for_function("() => !document.querySelector('#drawer.open') && !document.querySelector('#lkr').inert")
    # 卡片名字 Enter → 选歌面板；关掉后焦点回到同一张卡的名字
    S.js("() => document.querySelector('#lg-dragon .lg-name').focus()")
    S.P.p.keyboard.press("Enter")
    S.P.p.wait_for_selector("#drawer.open")
    assert S.js("() => target") == "dragon"
    S.P.p.keyboard.press("Escape")
    S.P.p.wait_for_function("() => !document.querySelector('#drawer.open')")
    assert S.js("() => document.activeElement === document.querySelector('#lg-dragon .lg-name')")
    # 试听 = 换场景
    S.js("() => document.querySelector('#lg-dragon .lg-act').focus()")
    S.P.p.keyboard.press("Enter")
    S.wait_scene("dragon")
    assert S.js("() => [document.querySelector('#lg-dragon').dataset.state, document.querySelector('#lg-dragon .lg-act').hidden]") == ["playing", True]
    # 没配歌的卡：「＋ 选歌」= 打开选歌面板
    S.js("() => document.querySelector('#lg-defeat .lg-act').focus()")
    S.P.p.keyboard.press("Enter")
    S.P.p.wait_for_selector("#drawer.open")
    assert S.js("() => target") == "defeat"
    S.P.p.keyboard.press("Escape")
    S.P.p.wait_for_function("() => !document.querySelector('#drawer.open')")
    # ContextMenu 键 = 管理场景
    S.js("() => document.querySelector('#lg-rift .lg-name').focus()")
    S.P.p.keyboard.press("ContextMenu")
    S.P.p.wait_for_function("() => document.documentElement.classList.contains('mg-on')")
    assert S.js("() => document.querySelector('#lkr').closest('[inert]') !== null")
    S.close()


def test_skip_play_follows_stage_and_hides_under_layers(env):
    """#skip-play：新外观下目标 = #stage 的第一个播放控制（没在放也有：▶ 播放这个场景）；选歌面板 / 管理场景盖住时 hidden；换回经典 = 经典规则。"""
    S = Stage(env, motion="off", playing="")
    S.js("() => SKIP.sync()")
    assert S.js("() => [document.querySelector('#skip-play').hidden, SKIP.target() && SKIP.target().id]") == [False, "st-pp"]
    assert S.js("() => document.querySelector('#st-pp').getAttribute('aria-label')") == "播放「大厅」"
    S.js("() => openDrawer('lobby')")
    S.P.p.wait_for_selector("#drawer.open")
    S.js("() => SKIP.sync()")
    assert S.js("() => [document.querySelector('#skip-play').hidden, SKIP.target()]") == [True, None]
    S.js("() => closeDrawer()")
    S.js("() => { LOOK.apply('', {instant: true}); SKIP.sync(); }")
    assert S.js("() => document.querySelector('#skip-play').hidden") is True        # 经典：没在放歌 = 没有播放器 = 没有跳转按钮
    S.close()


# ---------------- 场景模型 / 下一站 / 各状态 ----------------
def test_next_stop_rules(env):
    S = Stage(env, motion="off")
    r = S.js("""() => { const M = STAGE.model().M, f = (s) => { const x = STAGE.nextStop(s, M); return [x.ids, x.why, x.skip]; };
        const out = {lobby: f('lobby'), rift: f('rift'), dragon: f('dragon'), fb: f('first_blood'), victory: f('victory')};
        M.matchmaking.on = false; out.lobby_skip = f('lobby');
        M.champ_select.on = false; M.rift.on = false; M.victory.on = false; M.defeat.on = false; out.wrap = f('lobby');
        return out; }""")
    assert r["lobby"] == [["matchmaking"], "st_why_queue", []]
    assert r["rift"] == [["victory", "defeat"], "st_why_end", []]
    assert r["dragon"] == [["rift"], "st_why_after", []]
    assert r["fb"] == [["rift"], "st_why_after", []]                    # 关着的事件场景自己也能算（放完回峡谷）
    assert r["victory"] == [["lobby"], "st_why_home", []]
    assert r["lobby_skip"] == [["champ_select"], "st_why_cs", ["matchmaking"]]
    assert r["wrap"] == [[], "st_why_queue", ["matchmaking", "champ_select", "rift", "victory", "defeat"]]     # 绕回大厅 = 不换歌
    # 界面上的写法：下一站 · 名字 · 理由（关着的点名、没配歌的说明）
    S.js("() => document.querySelector('#lg-rift .lg-act').click()")
    S.wait_scene("rift")
    assert S.js("() => [...document.querySelectorAll('#st-ns > *')].map(x => x.textContent)") == ["下一站", "胜利结算 / 战败结算", "对局结束时"]
    S.js("() => { moments.matchmaking.enabled = false; GROUPS[0].items[1].enabled = false; }")
    S.js("() => document.querySelector('#lg-lobby .lg-act').click()")
    S.wait_scene("lobby")
    assert S.js("() => [...document.querySelectorAll('#st-ns > *')].map(x => x.textContent)") == ["下一站", "BP / 载入", "「匹配中」已关，跳过 · 进入英雄选择时"]
    assert S.js("() => document.querySelector('#lg-matchmaking').dataset.state") == "off"
    S.close()


@pytest.mark.parametrize("case", ["empty", "idle", "paused", "waiting"])
def test_states_commit_text(env, case):
    """LANDING-PLAN §4 的几种状态在灰盒里的文字（外观 PR 再给样子）：空 / 没在放 / 暂停 / 等这首放完。"""
    S = Stage(env, motion="off", playing="" if case in ("empty", "idle") else "lobby", paused=case == "paused")
    if case == "empty":
        S.js("() => { for (const g of GROUPS) for (const m of g.items) { m.type = ''; m.count = 0; } STAGE.onCards(); }")
    if case == "waiting":
        S.st["data"]["waiting"] = "champ_select"
        S.P.p.wait_for_function("() => document.querySelector('#lg-champ_select').dataset.state === 'waiting'")
    S.P.p.wait_for_function("() => STAGE._ST.commits > 1")
    r = S.js("""() => ({state: document.querySelector('#stage').dataset.state, name: document.querySelector('#st-name').textContent,
        kk: document.querySelector('#st-eb .st-kk').textContent, pp: document.querySelector('#st-pp').getAttribute('aria-label'),
        song: document.querySelector('#st-song').hidden, wave: document.querySelector('#st-wave').getAttribute('role') !== 'progressbar', sw: document.querySelector('#st-sw').hidden,
        playing: [...document.querySelectorAll('.lg-card[data-state=playing]')].map(c => c.dataset.scene)})""")
    want = {"empty": {"state": "empty", "name": "还没有配乐", "kk": "先给一个场景配首歌", "pp": "选第一首", "song": True, "wave": True, "sw": True, "playing": []},
            "idle": {"state": "idle", "name": "大厅", "kk": "没在放", "pp": "播放「大厅」", "song": True, "wave": True, "sw": False, "playing": []},
            "paused": {"state": "pause", "name": "大厅", "kk": "暂停中", "pp": "继续", "song": False, "wave": False, "sw": False, "playing": ["lobby"]},
            "waiting": {"state": "wait", "name": "大厅", "kk": "等这首放完 → BP / 载入", "pp": "暂停", "song": False, "wave": False, "sw": False, "playing": ["lobby"]}}[case]
    # round9 PR-5（§4）：没在放时波形盒照样占位（外观画一根平静的中线），但不是进度条——不带 role=progressbar、不进读屏 / Tab；这里的 wave = 「没有进度条」
    assert r == want
    if case in ("empty", "idle"):
        assert S.js("() => { const w = document.querySelector('#st-wave'); return [w.getAttribute('aria-hidden'), w.tabIndex, w.hasAttribute('aria-valuenow')]; }") == ["true", -1, False]
    if case == "idle":                                   # 没在放：▶ = 试听这个场景（后端 test），轮询回来就是在放
        S.js("() => document.querySelector('#st-pp').click()")
        S.wait_scene("lobby")
    if case == "empty":                                  # 空：主按钮 = 打开选歌面板（定位到大厅）
        S.js("() => document.querySelector('#st-pp').click()")
        S.P.p.wait_for_selector("#drawer.open")
        assert S.js("() => target") == "lobby"
    S.close()


# ---------------- fitTitle / 不跳宽 ----------------
def test_fit_title_measured_before_commit_and_box_width_fixed(env):
    """场景大字：放得下 = 不动字号；放不下 = 先缩（不小于 max(14px, 0.74×)），再不行省略 + title 放全文。量的是离屏的 .st-fit（同类名同字体），
    结果和数据同一次提交写上；大字盒的宽不随场景 / 字号变（只跟窗口走）。同一文字再提交不重复量。"""
    S = Stage(env, motion="off", w=960, h=680)
    S.js("() => { const s = document.createElement('style'); s.textContent = 'html[data-look=\"silk\"] .st-name{font-size:120px}'; document.head.append(s); }")
    S.js("() => STAGE.onCards()")
    # 「缩了但放得下」那一条：2027-01 起 960 的大字盒收进幕线 + 14px 以内（宽 ≈ 665，原来是整个舞台宽 896），
    # 120px 的「Champion Select」（这里按中文排，带 .06em 字距，宽 ≈ 1087）缩到 0.74× 也放不下了；换成同样要缩、缩完放得下的「Elder Dragon」（宽 ≈ 829，约 0.80×）
    r = S.js("""() => { const n = document.querySelector('#st-name'), out = [];
        for (const [s, name] of [['lobby', '大厅'], ['champ_select', 'BP / 载入'], ['rift', 'Elder Dragon'], ['dragon', 'X'.repeat(80)]]) {
          SCENE_NAMES.zh[s] = name; MUSIC._S.playing = s; STAGE.commit();
          out.push({fs: parseFloat(getComputedStyle(n).fontSize), w: n.getBoundingClientRect().width, clip: n.classList.contains('st-clip'), title: n.title,
                    sw: n.scrollWidth, cw: n.clientWidth, fit: document.querySelector('.st-fit').textContent}); }
        const k = STAGE._ST.fit.key; STAGE.commit(); return {out, same: STAGE._ST.fit.key === k}; }""")
    o = r["out"]
    assert o[0]["fs"] == 120 and not o[0]["clip"] and o[0]["title"] == ""
    assert len({round(x["w"]) for x in o}) == 1                          # 盒子宽不跳
    assert 120 * .74 <= o[2]["fs"] < 120 and not o[2]["clip"] and o[2]["sw"] <= o[2]["cw"] + 1
    assert o[3]["fs"] == max(14, 120 * .74) and o[3]["clip"] and o[3]["title"] == "X" * 80
    assert all(x["fit"] == "" for x in o) and r["same"]                    # 量完清空；同一文字不重量
    S.close()


# ---------------- 时间标签避让（MOTION-DESIGN §2 第 10 条） ----------------
@pytest.mark.parametrize("look", ["silk", "poster"])
def test_time_labels_never_overlap(env, look):
    S = Stage(env, look=look, motion="off", w=720, h=450)
    res = S.js("""(look) => { const S = MUSIC._S, out = [];
        for (const k of [0, .005, .5, .995, 1]) {
          S.dur = 200; S.pos = k * 200; S.at = performance.now(); STAGE.commit(); STAGE.tick(performance.now(), false);
          const w = document.querySelector('#st-wave').getBoundingClientRect(), r = id => { const e = document.querySelector(id), b = e.getBoundingClientRect();
            return {l: b.left, r: b.right, y: e.classList.contains('st-yield'), op: +getComputedStyle(e).opacity, t: e.textContent}; };
          out.push({k, w: [w.left, w.right], tp: r('#st-tp'), t0: r('#st-t0'), t1: r('#st-t1'), px: w.left + k * w.width}); }
        return out; }""", look)
    for x in res:
        tp, (wl, wr) = x["tp"], x["w"]
        assert wl - .5 <= tp["l"] and tp["r"] <= wr + .5, x                  # 播放头时间在波形盒里
        if look == "silk" and wl + (tp["r"] - tp["l"]) / 2 < x["px"] < wr - (tp["r"] - tp["l"]) / 2:
            assert abs((tp["l"] + tp["r"]) / 2 - x["px"]) <= 1, x           # 丝绸：以播放头为中心
        for f in ("t0", "t1"):
            lab = x[f]
            if not lab["y"]:
                assert lab["op"] == 1
                gap = max(lab["l"] - tp["r"], tp["l"] - lab["r"])
                assert gap >= 8, (f, x)
            else:
                assert lab["op"] == 0
    assert res[2]["t0"]["y"] is False and res[2]["t1"]["y"] is False      # 中间：两端都在
    assert res[0]["t0"]["y"] and res[4]["t1"]["y"]                        # 两端：固定标签让位，同一处只有一个读数
    S.close()


# ---------------- 同一页连续切换（round7 qa/multi.py 移植） ----------------
SURF = ["#st-eb .st-grp", "#st-eb .st-kk", "#st-name", "#st-title", "#st-meta", "#st-pp", "#st-sw", "#st-nx .st-nxk", "#st-nx .st-nxv",
        "#st-ns .st-nsk", "#st-ns .st-nsv", "#st-ns .st-nsw", "#st-tp", "#st-t0", "#st-t1", ".lg-gn", ".lg-name", ".lg-st", ".lg-now", ".lg-act", "#phase"]
COMMON = r"""
window.__eop = (e) => { let o = 1; for (let n = e; n && n.nodeType === 1; n = n.parentElement) { const cs = getComputedStyle(n); if (cs.display === 'none' || cs.visibility === 'hidden') return 0; o *= +cs.opacity; } return o; };
window.__rendered = e => e.isConnected && !e.closest('[hidden]') && e.getClientRects().length > 0;
"""
# 逐帧采样（真实时钟，每个 rAF）：同一帧里舞台 / 卡片 / 芯片的场景、歌名是不是同一套（新旧并存 = desync），新骨架上有没有任何动画。
# 采多久（12-30，CI-bugs review）：原来固定 700ms，慢的 runner 上切换（等轮询带回新状态 + 换场景的动画）可能拖过 700ms，
# 后面的帧没采到，「逐帧新旧并存」就白查了（本地 CPU 降速 4× 实测落定最晚 1042ms）。现在：至少 ms，并且一直采到「落定」——
# 舞台 / 正在放的卡片 / 歌名已是这一段的目标，且页面上没有还在跑的有限动画（和用例后面等动画跑完的条件一样）——之后的那一帧。
# 落定时刻由一条独立的 rAF 链 g 记下（同一个起点），用例另外断言采样的最后一帧不早于它；15 秒还没落定 → null，用例红。
SAMPLER = r"""({ms, exp, track}) => { const LITE = ['opacity', 'color', 'background-color', 'border-color', 'outline-color', 'fill', 'stroke'];
  let settled, sampling = true; const t0 = performance.now();
  window.__S = new Promise(res => { const fr = [];
  const f = () => { const t = performance.now() - t0, q = s => { const e = document.querySelector(s); return e ? e.textContent : null; };
    const pc = [...document.querySelectorAll('.lg-card[data-state=playing]')];
    fr.push({t: Math.round(t), stage: document.querySelector('#stage').dataset.scene, name: q('#st-name'), grp: q('#st-eb .st-grp'), title: q('#st-title'),
      card: pc.map(c => c.dataset.scene).join(','), now: pc[0] ? pc[0].querySelector('.lg-now').textContent : null,
      label: pc[0] ? pc[0].querySelector('.lg-name').getAttribute('aria-label') : null, phase: q('#phase'),
      // 新骨架上的动画：这一版一个都不加。只有 lite 档的全局规则（index.html：lite 下所有元素的透明度 / 颜色过渡压到 --d-lite）会在
      // 焦点环、让位的时间标签上出一次 ≤ 150ms 的颜色 / 透明度过渡——那是全应用的 lite 约定，不算这里的动画；full / off 必须是 0
      anims: document.getAnimations().filter(a => { const tg = a.effect && a.effect.target; if (!tg || !tg.closest || !tg.closest('#lkr')) return false;
          const lite = document.documentElement.dataset.motion === 'lite' && a.transitionProperty && LITE.includes(a.transitionProperty) && a.effect.getComputedTiming().duration <= 150;
          return !lite; }).map(a => (a.transitionProperty || a.animationName || 'waapi') + '@' + (a.effect.target.id || a.effect.target.className))});
    if ((t < ms || settled === undefined) && t < 15000) requestAnimationFrame(f); else { sampling = false; res(fr); } };
  requestAnimationFrame(f); });
  const settle = new Promise(ok => { const g = () => { const t = performance.now() - t0, pc = document.querySelectorAll('.lg-card[data-state=playing]');
      const st = document.querySelector('#stage').dataset.scene === exp && (document.querySelector('#st-title') || {}).textContent === track
        && pc.length === 1 && pc[0].dataset.scene === exp
        && !document.getAnimations().some(a => a.playState === 'running' && isFinite(a.effect.getComputedTiming().endTime));
      if (st) { settled = t; ok(Math.round(t)); } else if (t > 15000) ok(null); else requestAnimationFrame(g); }; requestAnimationFrame(g); });
  // 同时起帧探针（ui_wait.FRAME_PROBE）：和采样器同进同退，记下这段时间浏览器真正出了多少帧
  window.__S = Promise.all([window.__S, __frameProbe(ms, () => sampling), settle]); }"""
CHECK = r"""(reg) => { const bad = []; let n = 0;
  for (const s of reg) { const els = [...document.querySelectorAll(s)].filter(__rendered);
    for (const [i, e] of els.entries()) { n++; const key = s + '@' + i, t = e.textContent.trim();
      if (!t) { bad.push(key + ' 空'); continue; }
      const o = __eop(e); if (o < .99 && !e.classList.contains('st-yield')) bad.push(key + ' 不透明度 ' + o.toFixed(2) + ' 「' + t.slice(0, 12) + '」');
      if (e.closest('#lkr') && e.scrollHeight - e.clientHeight > 2 && getComputedStyle(e).overflowY !== 'visible') bad.push(key + ' 压扁'); } }   // 顶栏芯片的排版归顶栏（fitHeader），这里只看字和不透明度
  const stuck = document.getAnimations().filter(a => a.playState === 'finished' && /forwards|both/.test(a.effect.getComputedTiming().fill)).length;
  const pc = [...document.querySelectorAll('.lg-card[data-state=playing]')], g = s => { const e = document.querySelector(s); return e ? e.textContent : null; };
  return {bad, n, stuck, playing: pc.map(c => c.dataset.scene), label: pc[0] ? pc[0].querySelector('.lg-name').getAttribute('aria-label') : '',
    now: pc[0] ? pc[0].querySelector('.lg-now').textContent : null, lk: document.querySelector('#lkr').dataset.scene, stage: document.querySelector('#stage').dataset.scene,
    name: g('#st-name'), grp: g('#st-eb .st-grp'), title: g('#st-title'), ord: g('#st-eb .st-ord'), ns: document.querySelector('#st-ns').dataset.scene,
    eb: document.querySelector('#st-eb').getAttribute('aria-label'), phase: g('#phase'), level: document.documentElement.dataset.motion,
    hscroll: document.querySelector('#lkr').scrollWidth - document.querySelector('#lkr').clientWidth,
    names: Object.fromEntries([...document.querySelectorAll('.lg-card')].map(c => [c.dataset.scene, c.querySelector('.lg-name').textContent]))}; }"""


def plan(seed):
    """20 次换场景 + 2 次换一首；每段档位里都要覆盖到各种操作（不满足就换下一个种子，和 round7 一样）。"""
    while True:
        steps = _plan(seed)
        kinds = {lv: {s["kind"] for s in steps if s["level"] == lv} for lv in ("full", "lite", "off")}
        if {"click", "dbl", "enter", "next"} <= kinds["full"] and {"dbl", "enter"} <= kinds["lite"] and "dbl" in kinds["off"]:
            return steps
        seed += 1000


def _plan(seed):
    R = random.Random(seed)
    steps, cur = [], "lobby"
    for i in range(20):
        lv = "full" if i < 8 or i >= 17 else "lite" if i < 13 else "off"
        k = R.choices(["click", "dbl", "enter"], [45, 30, 25])[0]
        a = R.choice([s for s in PLAYABLE if s != cur])
        b = R.choice([s for s in PLAYABLE if s not in (a, cur)]) if k == "dbl" else None
        steps.append({"i": i + 1, "level": lv, "kind": k, "a": a, "b": b, "gap": R.randint(25, 160) if k == "dbl" else 0})
        cur = b or a
        if i in (6, 18):
            steps.append({"i": f"{i + 1}+", "level": lv, "kind": "next", "a": None, "b": None, "gap": 0})
    return steps


@pytest.mark.parametrize("look", ["silk", "poster"])
@pytest.mark.parametrize("w,h", SIZES)
def test_multi_switch_same_page(env, look, w, h):
    S = Stage(env, look=look, w=w, h=h, motion="full")
    P = S.P
    P.p.add_script_tag(content=COMMON)
    S.js(FRAME_PROBE)
    reg = [s for s in SURF if S.js("(s) => [...document.querySelectorAll(s)].some(__rendered)", s)]
    assert len(reg) >= 18, reg
    seed = 7 + SIZES.index((w, h)) + (100 if look == "poster" else 0)
    cur, track, level, log = "lobby", SONGS["lobby"][0], "full", []
    for st in plan(seed):
        if level != st["level"]:
            S.js("(v) => { SET.general.motion_level = v; MO.sync(); }", st["level"])
            level = st["level"]
        if st["kind"] == "next":
            exp, track = cur, SONGS[cur][(SONGS[cur].index(track) + 1) % len(SONGS[cur])]
        else:
            exp = st["b"] or st["a"]
            track = SONGS[exp][0]
        S.js(SAMPLER, {"ms": 700, "exp": exp, "track": track})
        if st["kind"] == "next":
            P.p.click("#st-sw")
        else:
            if st["kind"] == "enter":
                P.p.focus(f"#lg-{st['a']} .lg-act")
                P.p.keyboard.press("Enter")
            else:
                P.p.click(f"#lg-{st['a']} .lg-act")
            if st["kind"] == "dbl":
                P.p.wait_for_timeout(st["gap"])
                if S.js("(s) => !document.querySelector('#lg-' + s + ' .lg-act').hidden", st["b"]):
                    P.p.click(f"#lg-{st['b']} .lg-act")
        frames, probe, settled = S.js("window.__S")
        S.wait_scene(exp, track=track)
        n = len(SONGS[exp])                                        # 播放列表（scene_queue）是换场景后才取的：回来时同帧补上「第几首」
        P.p.wait_for_function("(w) => document.querySelector('#st-eb .st-ord').textContent === w",
                              arg=f"{SONGS[exp].index(track) + 1:02d} / {n:02d}" if n > 1 else "")
        P.p.wait_for_function("() => !document.getAnimations().some(a => a.playState === 'running' && isFinite(a.effect.getComputedTiming().endTime))")
        P.p.wait_for_function("() => !MO.TL.live()")      # round9 PR-6：丝绸换场景 / 换歌的时间轴（共享时钟，不在 getAnimations 里）走完才算落定
        c = S.js(CHECK, reg)
        nm = S.js("(s) => sceneName(s)", exp)
        grp = S.js("(s) => t('grp_' + GROUPS.find(g => g.items.some(m => m.id === s)).group)", exp)
        fail = list(c["bad"])
        if c["stuck"]:
            fail.append(f"fill:forwards 残留 {c['stuck']}")
        if c["playing"] != [exp]:
            fail.append(f"playing={c['playing']} 期望 {exp}")
        i = SONGS[exp].index(track)
        agree = {"lk": c["lk"] == exp, "stage": c["stage"] == exp, "name": c["name"] == nm, "grp": c["grp"] == grp, "title": c["title"] == track,
                 "now": c["now"] == track, "label": c["label"].startswith(nm + "，正在播放「" + track), "eb": c["eb"].endswith("为「" + nm + "」选歌"),
                 "ord": c["ord"] == (f"{i + 1:02d} / {len(SONGS[exp]):02d}" if len(SONGS[exp]) > 1 else ""),
                 "ns": c["ns"] == " ".join(NEXT[exp]), "phase": c["phase"] == S.js("(p) => phaseName(p)", PHASE[exp]),
                 "cardnames": all(v == S.js("(s) => sceneName(s)", k) for k, v in c["names"].items())}
        if not all(agree.values()):
            fail.append("不一致 " + ",".join(k for k, v in agree.items() if not v) + " " + json.dumps({k: c[k] for k in ("name", "title", "ord", "ns", "phase")}, ensure_ascii=False))
        if c["level"] != st["level"]:
            fail.append("档位 " + c["level"])
        if c["hscroll"] > 0:
            fail.append(f"横向滚动 {c['hscroll']}px")
        # 逐帧：新旧并存（同一帧里舞台、卡片、歌名、芯片不是同一个场景）；新骨架上的动画
        desync, anims, anim_ex = [], 0, None
        for fr in frames:
            anims += len(fr["anims"])
            if fr["anims"]:
                anim_ex = fr["anims"]
            if not fr["card"] or fr["stage"] != fr["card"]:
                if fr["card"] or fr["stage"]:
                    desync.append(fr)
                continue
            sc = fr["stage"]
            tr_ok = fr["title"] in SONGS[sc] and fr["now"] == fr["title"] and fr["label"].startswith(S.js("(s) => sceneName(s)", sc) + "，正在播放「" + fr["title"])
            if not tr_ok or fr["phase"] != S.js("(p) => phaseName(p)", PHASE[sc]):
                desync.append(fr)
        if desync:
            fail.append(f"逐帧新旧并存 {len(desync)} 帧：{json.dumps(desync[:2], ensure_ascii=False)}")
        if anims:
            fail.append(f"新骨架上有动画 {anims}：{anim_ex}")
        # 采样器真的逐帧采满了这一段：不是写死的帧数，是同一段时间里帧探针记到的帧数（≈ 采样时长 / 这台机器的帧间隔）的 80%，
        # 慢的 CI runner 上照样成立；漏帧、提前停、改成低频计时器都不够（见 ui_wait.frame_shortfall）
        short = frame_shortfall([fr["t"] for fr in frames], probe)
        if short:
            fail.append("逐帧采样不够密：" + short)
        # 采样窗口盖住了整个切换：最后一帧不早于落定那一帧（目标场景已提交、动画全部跑完；都取整到 ms，同一帧里两个回调差不到 1ms）
        if settled is None or not frames or frames[-1]["t"] < settled - 1:
            fail.append("采样窗口没盖住切换：最后一帧 %sms，落定在 %sms" % (frames[-1]["t"] if frames else None, settled))
        log.append({"step": st["i"], "kind": st["kind"], "level": st["level"], "exp": exp, "frames": len(frames), "settled": settled, "surfaces": c["n"], "fail": fail})
        cur = exp
    bad = [x for x in log if x["fail"]]
    assert not bad, json.dumps(bad[:3], ensure_ascii=False, indent=1)
    # 12-30：原来另有「22 段合计 > 220 帧」——量的是机器帧率（慢的 CI runner 上 8 条用例采样一帧没漏也凑不够），换成上面每段按帧间隔算的下限
    assert len(log) == 22
    S.close()


# ---------------- 预算：提交 ≤ 1ms ----------------
@pytest.mark.timing
def test_commit_budget_under_1ms(env):
    """提交（同一任务里写完舞台 + 全部卡片 + 芯片 + 读屏标签，不读布局）的耗时：1920 下 300 次换场景 / 换歌，p95 ≤ 1ms。
    fitTitle 单独记（只在文字 / 宽度变了时量）。"""
    S = Stage(env, motion="full", w=1920, h=1080)
    S.js("() => { if (window.SILKFX) SILKFX.on = false; }")             # round9 PR-6：量的是提交本身，不带动效（动效另测，test_silk_motion）
    r = S.js("""() => { const S = MUSIC._S, ids = ['lobby', 'champ_select', 'rift', 'dragon', 'victory', 'matchmaking'], ms = [], fit = [];
        for (let i = 0; i < 300; i++) { S.playing = ids[i % ids.length]; S.track = 'Song ' + i; S.paused = i % 7 === 0; STAGE.commit(); ms.push(STAGE._ST.ms); fit.push(STAGE._ST.fitMs); }
        const q = (a, p) => a.slice().sort((x, y) => x - y)[Math.min(a.length - 1, Math.floor(a.length * p))];
        return {p50: q(ms, .5), p95: q(ms, .95), max: Math.max(...ms), fit95: q(fit, .95)}; }""")
    print("commit budget", r)
    assert r["p95"] <= 1.0, r
    S.close()


# ---------------- 音浪数据：沿用 waveSim，这一版不画 ----------------
def test_wave_data_live_but_not_drawn(env):
    """full + 放歌：MUSIC._WV.h 每帧在变（waveSim），柱数按 #stage 波形盒的宽度定；STAGE.draw 挂上就拿到同一份数据
    （测试钩子优先于外观自己的画法，挂着时 #st-cv 一个像素都不画）。lite：不推模拟（PM 裁定 7：新外观 lite 没有装饰帧）。
    round9 PR-4：丝绸自己的画法（STAGE.looks.silk.draw → MUSIC.stageDraw，wave_style=auto → 丝带）真的画进 #st-cv。"""
    S0 = Stage(env, motion="full", w=1440, h=900)
    S0.P.p.wait_for_function("() => MUSIC._SG.draws > 3")
    r0 = S0.js("""() => { const c = document.querySelector('#st-cv'), w = document.querySelector('#st-wave');
        const px = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let on = 0;
        for (let i = 3; i < px.length; i += 4) if (px[i] > 0) on++;
        return {style: MUSIC.stageStyle('silk'), cw: c.width, want: Math.round(w.clientWidth * Math.min(2, devicePixelRatio)), on, all: px.length / 4}; }""")
    assert r0["style"] == "ribbon" and r0["cw"] == r0["want"] and r0["on"] > r0["all"] * .05, r0
    S0.close()
    S = Stage(env, motion="full", w=1440, h=900)
    S.js("() => { window.__drawn = 0; window.__sg0 = MUSIC._SG.draws; STAGE.draw = (d, o) => { window.__drawn++; window.__d = [d.n, o.live]; }; }")
    a = S.js("() => Array.from(MUSIC._WV.h).join()")
    S.P.p.wait_for_function("() => window.__drawn > 10")
    b = S.js("() => Array.from(MUSIC._WV.h).join()")
    r = S.js("""() => { const c = document.querySelector('#st-cv'), w = document.querySelector('#st-wave').clientWidth;
        return {n: MUSIC._WV.n, want: Math.max(8, Math.min(104, Math.floor(w / 6))), d: window.__d, blank: MUSIC._SG.draws === window.__sg0}; }""")   # 钩子挂着：外观自己的画法一次都没跑
    assert a != b and r["n"] == r["want"] and r["d"] == [r["n"], True] and r["blank"], r
    S.js("() => { SET.general.motion_level = 'lite'; MO.sync(); window.__drawn = 0; }")
    S.P.p.wait_for_timeout(400)
    c1 = S.js("() => Array.from(MUSIC._WV.h).join()")
    S.P.p.wait_for_timeout(400)
    assert S.js("() => Array.from(MUSIC._WV.h).join()") == c1
    assert S.js("() => window.__d[1]") is False
    S.close()


def test_classic_wave_canvas_not_redrawn_under_look(env):
    """新外观开着、full + 放歌：经典主角条藏在 #rail 里，它的音浪画布（#ms-wave）一帧都不画——藏着的画布不烧帧
    （轮询的 render()、尺寸变化都会走到 waveStill / waveDraw，靠 waveDraw 里的 stageOn() 拦住）。对照：切回经典，同一页马上开始画。"""
    S = Stage(env, motion="full", w=1440, h=900)
    S.js("""() => { const c = document.querySelector('#ms-wave').getContext('2d'); window.__cw = 0;
        for (const k of ['clearRect', 'fill', 'fillRect', 'stroke']) { const f = c[k].bind(c); c[k] = (...a) => { __cw++; return f(...a); }; } }""")
    S.P.p.wait_for_function("() => MUSIC._WV.last && MUSIC._WV.h && MUSIC._WV.n > 0")      # 新骨架的音浪数据在推（WV.last 有了）
    d0 = S.js("() => [MUSIC._WV.draws, window.__cw]")
    S.polls(6)                                              # 6 次轮询 ≈ 1.5s，每次都 render()
    S.js("() => { MUSIC.waveRestyle(); window.dispatchEvent(new Event('resize')); }")
    S.P.p.wait_for_timeout(300)
    assert S.js("() => [MUSIC._WV.draws, window.__cw]") == d0
    S.js("() => LOOK.apply('', {instant: true})")
    S.P.p.wait_for_function("(n) => MUSIC._WV.draws > n + 3 && window.__cw > 0", arg=d0[0], timeout=4000)
    S.close()


def test_switch_song_while_following_teammate_opens_picker(env):
    """跟队友放（queue.remote）：「换一首」不动本地列表（不发 scene_jump），改开这个场景的选歌面板。"""
    S = Stage(env, motion="off", remote=True)
    S.P.p.wait_for_function("() => MUSIC.queue().remote === true && MUSIC.queue().list.length === 3")
    assert S.js("() => MUSIC.queueNext()") is False
    S.js("() => document.querySelector('#st-sw').click()")
    S.P.p.wait_for_selector("#drawer.open")
    assert S.js("() => target") == "lobby"
    quiet(S.P.p, 400, "过了 --d-fast 也没有排着的跳歌")
    assert [a for n, a in S.P.calls if n == "scene_jump"] == []
    assert S.js("() => MUSIC.queue().cur") == "lobby-0"
    S.P.p.keyboard.press("Escape")
    S.close()


# ---------------- 动效底座（MOTION-DESIGN §10：PR-3 只有底座和测试钩子） ----------------
def test_timeline_base_on_frozen_clock(env):
    S = Stage(env, motion="full")
    r = S.js("""async () => { window.__moManual = true; __moLog.length = 0; const w = [];
        const n = document.createElement('i'); document.body.append(n);
        const x = MO.TL('scene', [{t: 0, d: 100, e: MO.E.out, fn: k => w.push(['a', +k.toFixed(3)])}, {t: 60, d: 40, fn: k => w.push(['b', +k.toFixed(3)])}], {nodes: [n]});
        const first = w.slice(); await __moAdv(48, 16); const mid = w.length;
        MO.TL('scene', [{t: 0, d: 50, fn: () => {}}]);            // 同类再来：旧的跳终态、删节点
        const after = {last: w.slice(-2), node: n.isConnected, live: MO.TL.live('scene')};
        await __moAdv(96, 16);
        return {first, mid, after, log: __moLog.map(l => [l.kind, Math.round(l.input - l.t0 - 16.7) === 0, l.end, l.how]), active: MO.activeCount(), live: MO.TL.live()}; }""")
    assert r["first"] == [["a", round(r["first"][0][1], 3)]] and r["first"][0][1] >= .4      # 事件里同步写出第 1 帧，--ease-out 第 1 帧 ≥ 40%
    assert r["mid"] > 1
    assert r["after"] == {"last": [["a", 1], ["b", 1]], "node": False, "live": True}
    assert r["log"][0][:2] == ["scene", True] and r["log"][0][3] == "finish"
    assert r["log"][1][3] == "end" and abs(r["log"][1][2] - 50) <= 17                    # 结束 = 时长 ±1 帧
    assert r["active"] == 0 and r["live"] is False
    assert S.js("() => [MO.G.base, MO.G.front]") == [1, 1]
    S.close()


# ---------------- 选歌面板盖住新骨架；qa I8 新类名不撞名 ----------------
def _new_names():
    """stage.js 建的节点：h(tag, 类, id) / btn(类, id) 里的类名和 id，加上按状态切的类、按场景 / 组拼出来的 id 前缀。"""
    src = open(os.path.join(UI, "stage.js"), encoding="utf-8").read()
    cls, ids = {"st-yield", "st-clip"}, {"lg-", "lg-gn-"}
    for m in re.finditer(r"\bh\(\s*'[a-z0-9]+'\s*,\s*'([^']*)'(?:\s*,\s*'([^']*)')?|\bbtn\(\s*'([^']*)'(?:\s*,\s*'([^']*)')?", src):
        c1, i1, c2, i2 = m.groups()
        cls |= set((c1 or c2 or "").split())
        ids |= {x for x in (i1, i2) if x}
    return cls, ids


def _strip_comments(s):
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    return re.sub(r"(?<![:'\"\\])//[^\n]*", "", s)


def test_i8_new_class_and_id_names_do_not_collide():
    """qa I8：新骨架给 DOM 加的每个类 / id，在 seamstress/ui 其他文件的 CSS 和选择器里都没有同名的（作用域内的也算；注释不算）；
    index.html 里只允许出现在 PR-3 灰盒那一段。id 前缀 lg- / lg-gn- 按前缀查（#lg-<场景>）。"""
    cls, ids = _new_names()
    assert {"st-eb", "st-name", "lg-card", "lg-act", "stg", "lkr", "lgs"} <= cls and {"stage", "lgroups", "lkr", "st-eb", "st-wave"} <= ids
    hits = []
    for f in sorted(os.listdir(UI)):
        if not f.endswith((".js", ".html")) or f in ("stage.js", "silk_fx.js"):   # silk_fx.js（round9 PR-6）= 新骨架自己的动效，按类名找自己的节点
            continue
        s = open(os.path.join(UI, f), encoding="utf-8").read()
        if f == "index.html":                                  # PR-3 灰盒那一段（从标记注释到下一段注释）不算
            i = s.index("/* round9 PR-3：配乐屏新骨架的灰盒")
            j = s.index("/* N-4：", i)
            s = s[:i] + s[j:]
        s = _strip_comments(s)
        for kind, names in ((".", cls), ("#", ids)):
            for n in names:
                tail = r"[\w-]" if n.endswith("-") else r"(?![\w-])"
                for m in re.finditer(re.escape(kind + n) + tail, s):
                    hits.append(f"{f}:{s[:m.start()].count(chr(10)) + 1} {kind}{n}")
    allowed = {"picker.js #lkr", "index.html #stage"}            # 我们自己的节点：picker 的 under() 挡 #lkr；LOOK.fallback 找 #stage
    hits = [x for x in hits if f"{x.split(':')[0]} {x.split()[-1]}" not in allowed]
    assert not hits, hits


def test_new_strings_exist_in_every_language(env):
    S = Stage(env, motion="off", playing="")
    src = open(os.path.join(UI, "stage.js"), encoding="utf-8").read()
    keys = sorted(set(re.findall(r"\btr\('(st_[a-z_]+)'", src)) | set(re.findall(r"'(st_why_[a-z]+)'", src)))
    assert len(keys) >= 20
    miss = S.js("(ks) => Object.keys(LANGS).flatMap(l => ks.filter(k => !(k in I18N[l])).map(k => l + ':' + k))", keys)
    assert miss == []
    S.close()
