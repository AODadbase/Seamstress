"""round9 PR-5：丝绸 960 / 720 两档 + 全部状态（LANDING-PLAN §3.1 / §4 / §7 PR-5；经典功能对照表 B1 / B2 / B3 / D3 / A12 / A17）。

- E2 / E3 截断：5 个尺寸 × 中 / 英 / 日 × 6 个场景在放，舞台和下半屏没有一个字被省略 / 裁掉（放不下先缩字），卡片不重叠、不出内容区、不出横向滚动，
  舞台各段互不相交、最下一排卡在页脚花边上面；各状态（没在放 / 空 / 没连客户端 / 暂停 / 跟队友放 / 读不出）同样查一遍；
- E4 状态：夹具构造空、读取中（接口挂起）、读不出（接口报错 → role=alert + 重试，重试成功回到正常）、没连上客户端、暂停、跟队友放；
- 读取中倒数 6 → 1（Playwright 假时钟按秒推进），等满还没回来 = 读不出；
- 在放 ↔ 没在放之间舞台不跳（眉标、大字、播放键的位置不变）；
- 「播放列表」「本局」弹层：内容就是经典那两份（点一行跳歌、↑↓、Esc 关、焦点回按钮、点外面关）；
- 管理场景的三个入口（画圈、Ctrl+E、设置里的跳转行）在新外观下照常（PR-3 只测了右键）；
- pr4c 盲比后续：团战四张排 2 × 2（第二列不留洞）、下一站三行的字号、日文卡片名在 1280 不截断。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_refresh_music as RM  # noqa: E402
import test_silk_static as SS  # noqa: E402
import test_stage_skeleton as SK  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

SIZES = [(720, 450), (960, 680), (1280, 800), (1440, 900), (1920, 1080)]
LANGS = ["zh", "en", "ja"]
SCENES = ["lobby", "matchmaking", "champ_select", "dragon", "enemy_wipe", "victory"]   # 6 个场景：四组都有


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


real = SS.real


@pytest.fixture(autouse=True)
def _close_left_pages(monkeypatch):
    """断言失败时 S.close() 走不到，旧页面还在轮询：下一条用例改 SK.SONGS（「空」状态）时，旧页面的 state 桩会 IndexError，
    错误挂到新页面的等待上，一条失败连带出一条假失败（PR-5 第一次 CI）。每条用例结束时把这条用例开的页面都关掉。"""
    made = []

    class Tracked(SK.Stage):
        def __init__(self, *a, **k):
            made.append(self)
            super().__init__(*a, **k)
    monkeypatch.setattr(SK, "Stage", Tracked)
    yield
    for s in made:
        p = getattr(s, "P", None)
        if p is not None:
            try:
                p.ctx.close()
            except Exception:
                pass


# 舞台 + 下半屏所有看得见的文字：自己没有溢出（scrollWidth ≤ clientWidth，没有省略号也没被裁）、不出自己的卡片 / 舞台；
# 舞台各段（眉标、大字、歌名行 / 说明、波形、播放控制）两两不相交；卡片两两不重叠、各组在下半屏内容区里；没有横向滚动；最下一排卡在页脚花边上面
AUDIT = r"""() => {
  const R = e => e.getBoundingClientRect(), vis = e => e && !e.closest('[hidden]') && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  const bad = [];
  const sel = '#st-eb .st-grp, #st-eb .st-kk, #st-eb .st-ord, #st-name, #st-title, #st-meta, #st-msg .st-mt, #st-msg .st-mn, #st-msg .st-me, #st-retry, #st-pp, #st-sw, '
    + '#st-nx .st-nxk, #st-nx .st-nxv, #st-ns .st-nsk, #st-ns .st-nsv, #st-ns .st-nsw, .st-pb, #st-wave .st-tl, .lg-gn, .lg-name, .lg-st, .lg-now, .lg-rem, .lg-act';
  for (const e of document.querySelectorAll(sel)) {
    if (!vis(e) || !e.textContent.trim()) continue;
    const cs = getComputedStyle(e); if (cs.fontSize === '0px') continue;
    const id = (e.id || e.className) + '@' + ((e.closest('.lg-card') || {dataset: {}}).dataset.scene || '');
    if (e.scrollWidth > e.clientWidth + 1 && cs.overflowX !== 'visible') bad.push('溢出 ' + id + ' 「' + e.textContent + '」 ' + e.scrollWidth + '>' + e.clientWidth);
    const rg = document.createRange(); rg.selectNodeContents(e); const tr = rg.getBoundingClientRect(), er = R(e);
    if (cs.overflowX !== 'visible' && (tr.right > er.right + 1.5 || tr.left < er.left - 1.5) && e.id !== 'st-name') bad.push('字出框 ' + id + ' 「' + e.textContent + '」');
    const box = e.closest('.lg-card') || e.closest('#stage');
    if (box && !e.classList.contains('lg-gn')) { const b = R(box); if (tr.right > b.right + 2 || tr.left < b.left - 2) bad.push('出卡片 / 舞台 ' + id); }
  }
  const st = [...document.querySelectorAll('#st-eb, #st-name, #st-song, #st-msg, #st-wave, #st-ctl')].filter(vis).map(e => [e.id, R(e)]);
  const hit = (a, b) => a.left < b.right - .5 && b.left < a.right - .5 && a.top < b.bottom - .5 && b.top < a.bottom - .5;
  for (let i = 0; i < st.length; i++) for (let j = i + 1; j < st.length; j++) if (hit(st[i][1], st[j][1])) bad.push('舞台相交 ' + st[i][0] + ' / ' + st[j][0]);
  const cards = [...document.querySelectorAll('#lgroups .lg-card')].map(c => [c.dataset.scene, R(c)]);
  for (let i = 0; i < cards.length; i++) for (let j = i + 1; j < cards.length; j++) if (hit(cards[i][1], cards[j][1])) bad.push('卡片重叠 ' + cards[i][0] + ' / ' + cards[j][0]);
  const lg = document.querySelector('#lgroups'), lr = R(lg), lcs = getComputedStyle(lg);
  const inL = lr.left + parseFloat(lcs.paddingLeft) - 1, inR = lr.left + lg.clientWidth - parseFloat(lcs.paddingRight) + 1;
  for (const g of lg.children) { const r = R(g); if (r.left < inL || r.right > inR) bad.push('组出界 ' + g.dataset.group + ' ' + Math.round(r.left) + '–' + Math.round(r.right)); }
  if (document.documentElement.scrollWidth > innerWidth) bad.push('横向滚动');
  const lkr = document.querySelector('#lkr'); if (lkr.scrollWidth > lkr.clientWidth || lkr.scrollHeight > lkr.clientHeight + 1) bad.push('#lkr 滚动 ' + [lkr.scrollWidth, lkr.clientWidth, lkr.scrollHeight, lkr.clientHeight]);
  const low = Math.max(...cards.map(c => c[1].bottom)), ft = R(document.querySelector('footer')).top;
  if (cards.length && low > ft - 10) bad.push('卡片压页脚花边 ' + low + ' > ' + (ft - 10));
  if (R(document.querySelector('#stage')).bottom > lr.top + 1) bad.push('舞台压下半屏');
  return bad;
}"""


def _goto(S, scene):
    S.cur.update(playing=scene, song=SK.sid(scene, 0), paused=False)
    S.wait_scene(scene)
    S.polls(2)
    S.js("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("lang", LANGS)
def test_no_truncation_six_scenes(env, real, w, h, lang):
    """E2 / E3：5 尺寸 × 中英日 × 6 个场景在放 × 两套主题，一个字都不省略、不裁切，版面不重叠。"""
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang=lang)
    out = []
    for sc in SCENES:
        _goto(S, sc)
        for th in ("navy", "ink"):
            S.js("(t) => { if (t === 'navy') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t; STAGE.commit(); }", th)
            out += [(sc, th, b) for b in S.js(AUDIT)]
    assert not out, out
    S.close()


def _state_page(env, state, w, h, lang):
    keep = {k: list(v) for k, v in SK.SONGS.items()}
    if state == "empty":
        for k in SK.SONGS:
            SK.SONGS[k] = []
    try:
        S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang=lang, playing="" if state in ("idle", "empty", "offline", "error") else "lobby",
                     paused=state == "pause", remote=state == "remote")
    finally:
        SK.SONGS.clear()
        SK.SONGS.update(keep)
    if state == "offline":
        orig = S.P.stub["state"]

        def off(a):
            d = orig(a)
            d["data"] = dict(d["data"], lcu=False, phase="None")
            return d
        S.P.stub["state"] = off
        S.polls(2)
    if state == "error":
        S.P.stub["moments"] = {"ok": False, "error": "timeout"}
        S.js("() => loadMoments().catch(() => {})")
        S.P.p.wait_for_function("() => STAGE._ST.last.state === 'error'")
    return S


STATES = ["idle", "empty", "offline", "pause", "remote", "error"]


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("state", STATES)
def test_no_truncation_states(env, real, w, h, state):
    """E2 / E3 各状态：同一套检查（中英日）。"""
    out = []
    for lang in LANGS:
        S = _state_page(env, state, w, h, lang)
        S.js("() => { STAGE.commit(); return new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); }")
        assert S.js("() => STAGE._ST.last.state") == {"pause": "pause", "remote": "play", "offline": "idle"}.get(state, state)
        out += [(lang, b) for b in S.js(AUDIT)]
        S.close()
    assert not out, out


TEXTS = """() => { const q = s => { const e = document.querySelector(s); return e && !e.closest('[hidden]') ? e.textContent : null; };
  return {state: document.querySelector('#stage').dataset.state, kk: q('#st-eb .st-kk'), name: q('#st-name'), mt: q('#st-msg .st-mt'), mn: q('#st-msg .st-mn'), me: q('#st-msg .st-me'),
          meRole: document.querySelector('#st-msg .st-me').getAttribute('role'), retry: q('#st-retry'), song: q('#st-song'), meta: q('#st-meta'),
          pp: document.querySelector('#st-pp').disabled, sw: q('#st-sw'), kkColor: getComputedStyle(document.querySelector('#st-eb .st-kk')).color}; }"""


@pytest.mark.parametrize("state", ["idle", "empty", "offline", "remote", "error"])
def test_state_texts(env, real, state):
    """E4：每种状态在舞台上写什么（中文）。"""
    S = _state_page(env, state, 1440, 900, "zh")
    r = S.js(TEXTS)
    chalk = S.js("() => { const d = document.createElement('i'); d.style.color = 'var(--chalk)'; document.body.append(d); const c = getComputedStyle(d).color; d.remove(); return c; }")
    if state == "idle":
        assert r["kk"] == "没在放" and r["mt"] == "到了这个场景会自动开始，也可以现在就放" and r["song"] is None and not r["pp"], r
    if state == "empty":
        assert r["name"] == "还没有配乐" and r["mt"] == "选好以后，到了那个场景就会自动放" and r["sw"] is None, r
    if state == "offline":
        assert r["state"] == "idle" and r["kk"] == "没连上英雄联盟客户端" and r["kkColor"] == chalk, r
        assert r["mt"].startswith("打开客户端后") and r["name"] == "大厅", r
        S.js("() => document.querySelector('#st-pp').click()")          # 没连客户端也能试听
        S.wait_scene("lobby")
    if state == "remote":
        assert r["meta"].startswith("跟着队友放 · "), r
    if state == "error":
        assert r["kk"] == "读不出来" and r["meRole"] == "alert" and r["me"].startswith("读不出场景和歌单") and r["retry"] == "重试" and r["pp"], r
        assert r["mt"] is None and r["song"] is None, r
        n0 = sum(1 for c in S.P.calls if c[0] == "moments")
        S.P.stub["moments"] = {"ok": True, "data": SK.moments()}          # 后台好了：点「重试」→ 回到正常（没在放）
        S.P.p.click("#st-retry")
        S.P.p.wait_for_function("() => STAGE._ST.last.state === 'idle'")
        assert sum(1 for c in S.P.calls if c[0] == "moments") == n0 + 1
        assert S.js(TEXTS)["retry"] is None
    S.close()


def test_loading_countdown_then_error(env, real):
    """读取中：前 400ms 不出字；之后「正在读歌单… 最多再等 N 秒」N = 6 → 1 每秒减一（假时钟推进）；等满 6 秒还没回来 = 读不出 + 重试。
    读取中大字先写本地就有的「大厅」，▶ 不能按；倒数的数字不进读屏（aria-hidden），说明那句是 role=status。"""
    S = SK.Stage(env, look="silk", w=960, h=680, motion="off", lang="zh", playing="")
    S.P.stub["moments"] = lambda a: None                                   # 挂起
    S.P.p.clock.install()
    S.js("() => { STAGE._ST.load.ever = false; GROUPS = []; STAGE.onCards(); loadMoments(); }")
    r = S.js(TEXTS)
    assert r["state"] == "load0" and r["mt"] is None and r["mn"] is None and r["name"] == "大厅" and r["pp"], r
    seen = []
    S.P.p.clock.run_for(450)
    for _ in range(6):
        r = S.js(TEXTS)
        seen.append(r["mn"])
        assert r["state"] == "load" and r["kk"] == "正在读取" and r["mt"] == "正在读歌单…", r
        S.P.p.clock.run_for(1000)
    assert seen == ["最多再等 %d 秒" % n for n in (6, 5, 4, 3, 2, 1)], seen
    assert S.js("() => [document.querySelector('#st-msg .st-mn').getAttribute('aria-hidden'), document.querySelector('#st-msg .st-mt').getAttribute('role')]") == ["true", "status"]
    S.P.p.clock.run_for(100)
    r = S.js(TEXTS)
    assert r["state"] == "error" and r["retry"] == "重试", r
    S.P.close()


@pytest.mark.parametrize("w,h", [(720, 450), (960, 680), (1440, 900)])
def test_stage_does_not_jump_between_idle_and_play(env, real, w, h):
    """没在放 ↔ 在放：眉标、大字、播放键的位置不变（波形盒没在放时照样占位、说明行和歌名行同高）。"""
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang="zh", playing="")
    pos = """() => ['#st-eb', '#st-name', '#st-pp', '#st-wave'].map(s => { const r = document.querySelector(s).getBoundingClientRect(); return [Math.round(r.top), Math.round(r.height)]; })"""
    a = S.js(pos)
    _goto(S, "lobby")
    b = S.js(pos)
    for (t0, h0), (t1, h1) in zip(a, b):
        assert abs(t0 - t1) <= 2, (a, b)
    S.close()


def test_pause_turns_playhead_glow_off(env, real):
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off", lang="zh", paused=True)
    S.P.p.wait_for_function("() => document.querySelector('#stage').dataset.state === 'pause'")
    assert S.js("() => getComputedStyle(document.querySelector('.st-ph'), '::before').opacity") == "0"
    S.cur["paused"] = False
    S.P.p.wait_for_function("() => document.querySelector('#stage').dataset.state === 'play'")
    assert S.js("() => getComputedStyle(document.querySelector('.st-ph'), '::before').opacity") == "1"
    S.close()


# ---------------- 「播放列表」「本局」弹层（经典功能对照表 B1 / B2） ----------------
@pytest.mark.parametrize("w,h", [(720, 450), (1440, 900)])
def test_queue_popover(env, real, w, h):
    """「播放列表」按钮 → 经典那份列表整块搬进 #st-pop：焦点落在正在放的那行，↓ 到下一行、Enter = 跳到这首（scene_jump）；
    Esc 关、焦点回按钮、列表放回经典主角条；点弹层外也关。弹层不出舞台、不压播放控制。"""
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang="zh")
    S.P.p.wait_for_function("() => !document.querySelector('#st-ql').hidden")
    assert S.js("() => document.querySelector('#st-ql').getAttribute('aria-label')") == "播放列表"
    S.P.p.click("#st-ql")
    r = S.js("""() => { const p = document.querySelector('#st-pop'), R = e => e.getBoundingClientRect(), pr = R(p), sr = R(document.querySelector('#stage')), cr = R(document.querySelector('#st-pp'));
        return {open: !p.hidden, has: p.contains(document.querySelector('#ms-queue')), exp: document.querySelector('#st-ql').getAttribute('aria-expanded'),
                focus: document.activeElement.className + ':' + document.activeElement.dataset.id, rows: p.querySelectorAll('.ms-qr').length,
                inStage: pr.left >= sr.left - 1 && pr.right <= sr.right + 1 && pr.top >= sr.top - 1, clearCtl: pr.bottom <= cr.top + 1}; }""")
    assert r == {"open": True, "has": True, "exp": "true", "focus": "ms-qr on:lobby-0", "rows": 3, "inStage": True, "clearCtl": True}, r
    S.P.p.keyboard.press("ArrowDown")
    assert S.js("() => document.activeElement.dataset.id") == "lobby-1"
    S.P.p.keyboard.press("Enter")
    S.wait_scene("lobby", track=SK.SONGS["lobby"][1])
    assert ("scene_jump", {"scene": "lobby", "id": "lobby-1"}) in [(c[0], {k: c[1].get(k) for k in ("scene", "id")}) for c in S.P.calls]
    S.P.p.keyboard.press("Escape")
    r = S.js("""() => ({open: !document.querySelector('#st-pop').hidden, focus: document.activeElement.id, home: !!document.querySelector('#mstrip #ms-queue'),
                       exp: document.querySelector('#st-ql').getAttribute('aria-expanded')})""")
    assert r == {"open": False, "focus": "st-ql", "home": True, "exp": "false"}, r
    S.P.p.click("#st-ql")
    S.P.p.mouse.click(5, h - 120)                                         # 点弹层外
    assert S.js("() => document.querySelector('#st-pop').hidden")
    assert S.js("() => !!document.querySelector('#mstrip #ms-queue')")
    S.close()


def test_game_popover(env, real):
    """「本局」按钮：只有这一局有过配乐段时出现；弹层里是经典的本局时间轴（同一份 #ms-game）；Esc 关、焦点回按钮。没在对局里 = 没有按钮。"""
    S = SK.Stage(env, look="silk", w=960, h=680, motion="off", lang="zh")
    assert S.js("() => document.querySelector('#st-gl').hidden")             # 大厅：不在对局里
    _goto(S, "dragon")
    S.P.p.wait_for_function("() => !document.querySelector('#st-gl').hidden")
    S.P.p.click("#st-gl")
    r = S.js("""() => { const p = document.querySelector('#st-pop'); return {open: !p.hidden, has: p.contains(document.querySelector('#ms-game')),
        segs: [...p.querySelectorAll('.ms-seg b')].map(b => b.textContent), label: p.getAttribute('aria-label'), focus: document.activeElement.id}; }""")
    assert r["open"] and r["has"] and r["segs"] == ["小龙"] and r["label"] == "本局" and r["focus"] == "st-pop", r
    S.P.p.keyboard.press("Escape")
    assert S.js("() => [document.querySelector('#st-pop').hidden, document.activeElement.id, !!document.querySelector('#mstrip #ms-game')]") == [True, "st-gl", True]
    S.js("() => LOOK.apply('', {instant: true})")                         # 换回经典：两份都在经典主角条里，音量也回去
    assert S.js("() => [!!document.querySelector('#mstrip #ms-game'), !!document.querySelector('#mstrip #ms-queue'), !!document.querySelector('#mstrip .ms-vol')]") == [True, True, True]
    S.close()


@pytest.mark.parametrize("state", ["idle", "empty"])
def test_no_popover_buttons_when_not_playing(env, real, state):
    """没在放：没有「播放列表」「本局」按钮（经典没在放时不重画本局时间轴，不能拿它的旧 hidden 当依据）。"""
    S = _state_page(env, state, 960, 680, "zh")
    assert S.js("() => [document.querySelector('#st-ql').hidden, document.querySelector('#st-gl').hidden]") == [True, True]
    S.close()


# ---------------- 弹层的各条关闭路径（PM 变异测试补洞：Esc / 点外面 / 再点按钮 / 换页 / 状态变了 / 换回经典） ----------------
# 节点放回经典主角条原处：#ms-game、#ms-queue 都在 #mstrip .ms-in 里，次序 = 经典的「… 音量 → 本局 → 播放列表」（播放列表在最后，本局紧挨在它前面）
HOME = """() => { const q = document.querySelector('#ms-queue'), g = document.querySelector('#ms-game'), inn = document.querySelector('#mstrip .ms-in'),
    p = document.querySelector('#st-pop'), ql = document.querySelector('#st-ql'), gl = document.querySelector('#st-gl');
  return {open: p ? !p.hidden : null, pop: STAGE._ST.pop, exp: ql ? [ql.getAttribute('aria-expanded'), gl.getAttribute('aria-expanded')] : null,
          home: [!!q && q.parentNode === inn, !!g && g.parentNode === inn], order: !!inn && inn.lastElementChild === q && !!q && q.previousElementSibling === g}; }"""
CLOSED = {"open": False, "pop": "", "exp": ["false", "false"], "home": [True, True], "order": True}
BTN = {"q": "#st-ql", "g": "#st-gl"}
NODE = {"q": "#ms-queue", "g": "#ms-game"}


def _open_pop(S, k):
    """在团战（小龙）里放着：两个按钮都在；点开 k 那个弹层，等节点搬进 #st-pop。"""
    S.P.p.wait_for_function("() => !document.querySelector('#st-ql').hidden && !document.querySelector('#st-gl').hidden")
    S.P.p.click(BTN[k])
    S.P.p.wait_for_function("(n) => !document.querySelector('#st-pop').hidden && document.querySelector('#st-pop').contains(document.querySelector(n))", arg=NODE[k])
    assert S.js("(b) => document.querySelector(b).getAttribute('aria-expanded')", BTN[k]) == "true"


@pytest.mark.parametrize("k", ["q", "g"])
@pytest.mark.parametrize("how", ["esc", "outside", "button"])
def test_popover_close_paths_focus_and_home(env, real, k, how):
    """三条手动关闭的路：Esc（焦点在弹层里）、点弹层外的空白、再点一次按钮。关上以后焦点回到打开它的按钮（不掉到 body），
    aria-expanded 回 false，节点放回经典主角条原处、次序不变；再点按钮照常打开。"""
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off", lang="zh", playing="dragon")
    _open_pop(S, k)
    assert S.js("() => document.querySelector('#st-pop').contains(document.activeElement)")   # 打开时焦点在弹层里
    if how == "esc":
        S.P.p.keyboard.press("Escape")
    elif how == "outside":
        S.P.p.mouse.click(5, 895)                                          # 页面最左下角：不是按钮、不是弹层
    else:
        S.P.p.click(BTN[k])
    S.P.p.wait_for_function("() => document.querySelector('#st-pop').hidden")
    S.P.p.wait_for_function("(b) => document.activeElement === document.querySelector(b)", arg=BTN[k], timeout=2000)   # 点空白：按下处理完才拉回（stage.js pointerdown）
    assert S.js(HOME) == CLOSED
    _open_pop(S, k)                                                        # 关过以后照常再开
    S.close()


@pytest.mark.parametrize("k", ["q", "g"])
def test_popover_closes_on_page_switch(env, real, k):
    """弹层开着时换到组排页再回来：弹层关着、两个按钮 aria-expanded = false，节点在经典主角条原处；再换回经典，两份都在、次序对。"""
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off", lang="zh", playing="dragon")
    _open_pop(S, k)
    S.js("() => NAV.go('party', 'click')")
    S.P.p.wait_for_function("() => NAV.page === 'party' && document.querySelector('#scr-music').inert")
    S.js("() => NAV.go('music', 'click')")
    S.P.p.wait_for_function("() => NAV.page === 'music' && !document.querySelector('#scr-music').inert")
    assert S.js(HOME) == CLOSED
    S.js("() => LOOK.apply('', {instant: true})")
    r = S.js(HOME)
    assert r["home"] == [True, True] and r["order"], r
    _classic_home_ok(S)
    S.close()


def _classic_home_ok(S):
    """经典主角条里两份都看得见，音量在本局前面（经典原来的次序）。"""
    S.P.p.wait_for_function("() => document.querySelector('#mstrip')?.dataset.state === 'play'")
    r = S.js("""() => { const vis = n => !!n && !n.hidden && !n.closest('[hidden]') && n.getClientRects().length > 0;
        const q = document.querySelector('#mstrip #ms-queue'), g = document.querySelector('#mstrip #ms-game');
        return [vis(q), vis(g), !!g && g.previousElementSibling === document.querySelector('#mstrip .ms-vol'), !document.querySelector('#stage')]; }""")
    assert r == [True, True, True, True], r


@pytest.mark.parametrize("k", ["q", "g"])
def test_popover_closes_when_its_button_goes(env, real, k):
    """弹层开着时轮询报来「没在放」（比赛结束、播放停了）：按钮藏起来，弹层跟着关，节点放回经典主角条原处。"""
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off", lang="zh", playing="dragon")
    _open_pop(S, k)
    S.cur.update(playing="", song="")
    S.P.p.wait_for_function("(b) => document.querySelector(b).hidden && STAGE._ST.last.state === 'idle'", arg=BTN[k])
    assert S.js(HOME) == CLOSED
    S.close()


@pytest.mark.parametrize("k", ["q", "g"])
def test_popover_open_then_back_to_classic(env, real, k):
    """两个弹层各开过一次、最后开着 k 时换回经典：#ms-queue / #ms-game 都在经典主角条里、看得见、次序对；
    再换回丝绸，两个按钮照常打开（不残留上一副骨架的弹层状态）。"""
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off", lang="zh", playing="dragon")
    for x in ("g", "q") if k == "q" else ("q", "g"):
        _open_pop(S, x)
    S.js("() => LOOK.apply('', {instant: true})")
    _classic_home_ok(S)
    r = S.js(HOME)
    assert r["home"] == [True, True] and r["order"] and r["pop"] == "", r
    S.js("() => LOOK.apply('silk', {instant: true})")
    S.wait_scene("dragon")
    for x in ("q", "g"):
        _open_pop(S, x)
        S.P.p.keyboard.press("Escape")
        S.P.p.wait_for_function("() => document.querySelector('#st-pop').hidden")
        assert S.js(HOME) == CLOSED
    S.close()


# ---------------- 场景表读取：先发后到的那次不算（onLoad 的序号） ----------------
HOLD = """() => { const real = window.__realApi || (window.__realApi = window.api); window.__mq = [];
  window.api = (n, a) => n === 'moments' ? new Promise((res, rej) => window.__mq.push({res, rej})) : real(n, a);
  loadMoments().catch(() => {}); loadMoments().catch(() => {}); return window.__mq.length; }"""
SETTLE = """async ([i, ok, data]) => { const d = window.__mq[i]; if (ok) d.res(data); else d.rej(new ApiError('timeout', null, 'timeout'));
  for (let k = 0; k < 3; k++) await new Promise(r => setTimeout(r, 0));
  return [STAGE._ST.last.state, document.querySelector('#stage').dataset.state]; }"""


@pytest.mark.parametrize("late", ["fail", "ok"])
def test_late_load_reply_does_not_win(env, real, late):
    """连着读两次场景表（换语言、设场景后的重读），第一次的回复晚到：
    late=fail：第二次先成功，第一次晚到的失败不能把舞台改成「读不出」；late=ok：第二次先失败（读不出），第一次晚到的成功不能把它盖回正常。"""
    S = SK.Stage(env, look="silk", w=960, h=680, motion="off", lang="zh", playing="")
    S.P.p.wait_for_function("() => STAGE._ST.last && STAGE._ST.last.state === 'idle'")
    data = SK.moments()
    want = "idle" if late == "fail" else "error"
    assert S.js(HOLD) == 2
    assert S.js(SETTLE, [1, late == "fail", data]) == [want, want]       # 第二次先回来
    assert S.js(SETTLE, [0, late == "ok", data]) == [want, want]         # 第一次晚到：不算
    S.js("() => { window.api = window.__realApi; }")
    if late == "ok":
        S.P.p.click("#st-retry")                                           # 重试照常
        S.P.p.wait_for_function("() => STAGE._ST.last.state === 'idle'")
    S.close()


# ---------------- 管理场景的三个入口（经典功能对照表 D3） ----------------
def test_manage_entries_in_silk(env, real):
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off", lang="zh")
    P = S.P
    P.p.keyboard.press("Control+e")
    assert P.js("() => MANAGE.isOpen()")
    P.p.keyboard.press("Control+e")
    assert not P.js("() => MANAGE.isOpen()")
    RM.draw(P, RM.ring(1200, 300, 80, n=32))                              # 画圈（在舞台上）
    P.p.wait_for_timeout(200)
    assert P.js("() => MANAGE.isOpen()"), P.js("() => MANAGE.lastVerdict")
    P.p.keyboard.press("Escape")
    assert not P.js("() => MANAGE.isOpen()")
    P.js("() => openSettings('scenes')")
    P.p.wait_for_selector("#settings.on")
    P.js("() => [...document.querySelectorAll('#settings button')].find(b => b.textContent === t('scenes_go')).click()")   # 设置 › 场景 里的跳转行
    P.p.wait_for_function("() => MANAGE.isOpen()")
    assert P.js("() => !document.querySelector('#settings').classList.contains('on')")
    S.close()


# ---------------- pr4c 盲比后续 ----------------
@pytest.mark.parametrize("w,h", [(960, 680), (1440, 900)])
def test_fight_four_cards_two_by_two(env, real, w, h):
    """团战四张：排成 2 × 2，第二列不在第二行留一个洞（3/5 评委提到）。"""
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang="zh")
    r = S.js("""() => [...document.querySelectorAll('.lg-grp[data-group=fight] .lg-card')].map(c => { const b = c.getBoundingClientRect(); return [Math.round(b.left), Math.round(b.top)]; })""")
    xs, ys = sorted({x for x, _ in r}), sorted({y for _, y in r})
    assert len(r) == 4 and len(xs) == 2 and len(ys) == 2, r
    S.close()


def test_next_stop_lines_not_cramped(env, real):
    """左下「下一站 / 匹配中 / 开始匹配时」（4/5 评委：太小太挤）：站名 ≥ --fs-2xl（1440），三行行距 ≥ 3px。"""
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off", lang="zh")
    r = S.js("""() => { const g = s => document.querySelector(s), f = e => parseFloat(getComputedStyle(e).fontSize), R = e => e.getBoundingClientRect();
        const k = g('#st-ns .st-nsk'), v = g('#st-ns .st-nsv'), w = g('#st-ns .st-nsw');
        return {v: f(v), k: f(k), w: f(w), t2: parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--fs-2xl')), gaps: [R(v).top - R(k).bottom, R(w).top - R(v).bottom]}; }""")
    assert r["v"] >= r["t2"] and r["k"] >= 14 and r["w"] >= 14 and min(r["gaps"]) >= 3, r
    S.close()


@pytest.mark.parametrize("w,h", [(720, 450), (960, 680)])
def test_narrow_tiers_layout(env, real, w, h):
    """960 / 720 两档（§3.1）：960 幕布两条、音量收成喇叭（不再占 220px）、下一首不写时长、卡片状态只留「N 首」；
    720 不画幕布（只留下摆）、下一首收进「换一首」的 title、每张卡一行、试听圆钮 ≥ 24px。"""
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang="zh")
    r = S.js("""() => { const g = s => document.querySelector(s), vis = e => !!e && e.getClientRects().length > 0 && getComputedStyle(e).display !== 'none';
        const R = e => e.getBoundingClientRect();
        return {l1: vis(g('.sk-l1')), l3: vis(g('.sk-l3')), lip: vis(g('.sk-lip')), vol: Math.round(R(g('#st-ctl .ms-vol')).width), nxd: vis(g('#st-nx .st-nxd')), nx: vis(g('#st-nx')),
                swTitle: g('#st-sw').title, stp: vis(g('#lg-matchmaking .lg-stp')), stc: g('#lg-matchmaking .lg-stc').textContent, st: vis(g('#lg-matchmaking .lg-st')),
                act: Math.round(Math.min(R(g('#lg-matchmaking .lg-act')).width, R(g('#lg-matchmaking .lg-act')).height)), cardH: Math.round(R(g('#lg-matchmaking')).height)}; }""")
    if w == 960:
        assert r["l1"] and not r["l3"] and r["vol"] <= 40 and r["nx"] and not r["nxd"] and not r["stp"] and r["stc"] == "2 首", r
    else:
        assert not r["l1"] and r["lip"] and not r["nx"] and r["swTitle"] == "下一首 · Glass Harbor · 2:51" and not r["st"] and r["cardH"] <= 26 and r["act"] >= 24, r
    S.close()


@pytest.mark.parametrize("w,h", [(1100, 700), (1200, 750), (1280, 800), (1360, 850), (1440, 900), (1920, 1080)])
@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
def test_volume_parts_do_not_overlap(env, real, w, h, lang):
    """给「下一站」让宽时音量条不能被挤坏：喇叭、「音量」小字、滑轨、百分比在音量组件里依次排开、互不相交（PR-5 自查时出现过百分比压在滑轨上）。"""
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang=lang)
    r = S.js("""() => { const R = s => { const r = document.querySelector('#st-ctl ' + s).getBoundingClientRect(); return [r.left, r.right]; };
        const cap = document.querySelector('#st-ctl .ms-vcap'), vis = getComputedStyle(cap).display !== 'none';
        return [R('.ms-vol'), R('.ms-mute'), ...(vis ? [R('.ms-vcap')] : []), R('.ms-vtr'), R('.ms-vpct')]; }""")
    vol, parts = r[0], r[1:]
    assert parts[-2][1] - parts[-2][0] >= 96, r                                    # 滑轨本身不能被挤成一小截
    for a, b in zip(parts, parts[1:]):
        assert a[1] <= b[0] + .5, r
    assert parts[0][0] >= vol[0] - .5 and parts[-1][1] <= vol[1] + .5, r
    S.close()


@pytest.mark.parametrize("w,h", [(960, 680), (1280, 800), (1440, 900)])
def test_next_stop_reason_shrinks_then_wraps(env, real, w, h):
    """下一站第三行（原因）不省略：先让音量条让宽（≥ 1100），再缩字到最小，还放不下才折行；折了也留在「下一站」那一栏里、不碰音量条（真实文案在常见尺寸下不折行，见 test_silk_static 幕布线检查）。"""
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang="zh")
    S.cur.update(playing="champ_select", song=SK.sid("champ_select", 0), paused=False)
    S.polls(2)
    r = S.js("""() => { I18N.zh.st_unset_stay = '那里还没配歌，所以这一站不换歌，继续放现在这首，等下一个配了歌的场景'; STAGE.commit();
        const g = s => document.querySelector(s), R = e => e.getBoundingClientRect(), w = g('#st-ns .st-nsw'), ns = R(g('#st-ns')), pp = R(g('#st-pp')), v = g('#st-ctl .ms-vol');
        const vr = v.getClientRects().length ? R(v) : null, wr = R(w);
        return {t: w.textContent, wrap: w.classList.contains('st-wrap'), ws: getComputedStyle(w).whiteSpace, sw: w.scrollWidth, cw: w.clientWidth, fs: parseFloat(getComputedStyle(w).fontSize),
                nsx: g('#st-ctl').classList.contains('st-nsx'), w: [wr.left, wr.right, wr.top, wr.bottom], ns: [ns.left, ns.right], ppB: pp.bottom, vol: vr && [vr.left, vr.right]}; }""")
    assert "等下一个配了歌的场景" in r["t"] and r["wrap"] and r["ws"] == "normal" and r["sw"] <= r["cw"] and r["fs"] >= 12, r
    assert r["w"][1] <= r["ns"][1] + .5, r
    if r["vol"]:
        assert r["w"][1] <= r["vol"][0], r
    if w >= 1100:
        assert r["nsx"], r
    S.close()


@pytest.mark.parametrize("state", ["pause", "idle", "error", "load"])
def test_play_button_keeps_play_glyph(env, real, state):
    """载入中 / 载入失败时播放键是禁用的，但圆钮里仍画 ▶（不是一个空圆：PR-5 自查截图里出现过空圆钮）。"""
    S = _state_page(env, "error" if state == "load" else state, 1440, 900, "zh")
    if state == "load":                                                    # 失败后重试、请求挂着 → 过了 400ms 停在「载入中」
        S.P.stub["moments"] = None
        S.js("() => { loadMoments().catch(() => {}); }")
        S.P.p.wait_for_function("() => STAGE._ST.last.state === 'load'", timeout=3000)
    r = S.js("""() => { const s = getComputedStyle(document.querySelector('#st-pp'), '::after');
        return {state: STAGE._ST.last.state, w: parseFloat(s.width), h: parseFloat(s.height), clip: s.clipPath, bg: s.backgroundColor}; }""")
    assert r["state"] == state and r["w"] > 10 and r["h"] > 10 and r["clip"] != "none" and r["bg"] not in ("rgba(0, 0, 0, 0)", "transparent"), r
    S.close()


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_title_fit_verified_by_measuring(env, real, lang):
    """大字按比例缩完要再量一次：宽度和字号不成正比时（字距里的固定 px、字形宽度按字号取整——PR-5 CI 的 Chromium 160 日文大字就多出 3–4px）
    也不能溢出。这里用固定 px 字距造出「不成正比」，旧算法会多出好几 px。"""
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off", lang=lang)
    S.cur.update(playing="matchmaking", song=SK.sid("matchmaking", 0), paused=False)
    S.polls(2)
    r = S.js("""() => { const st = document.createElement('style'); st.textContent = 'html[data-look=silk] .st-name{letter-spacing:5px!important}'; document.head.append(st);
        STAGE._ST.fit.key = ''; STAGE.commit(); const n = document.querySelector('#st-name');
        return {t: n.textContent, sw: n.scrollWidth, cw: n.clientWidth, clip: n.classList.contains('st-clip'), fs: n.style.fontSize}; }""")
    assert r["fs"] and not r["clip"] and r["sw"] <= r["cw"], r
    S.close()
