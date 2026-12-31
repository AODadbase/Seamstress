"""2.2 UI 刷新 A（George 2026-12-16）：配乐屏主角条、选歌面板单击 / 双击、管理场景（画圈手势、开关即存、游戏声三档）。

画圈识别是纯几何（MANAGE.judge），直接喂点列测；真手势用 page.mouse 画。"""
import copy
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
from ui_wait import quiet, wait_until  # noqa: E402
import test_party_page as T  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

SONGS = {f"s{i}": {"id": f"s{i}", "name": f"Song {i}", "artist": "A", "dur": 200} for i in range(6)}
LIB = {"ok": True, "data": {"songs": SONGS, "playlists": {"p1": {"id": "p1", "name": "Mix", "kind": "custom", "songs": ["s0", "s1"]}},
                            "scenes": {"lobby": {"type": "song", "ref": "s0"}}}}
TAROT = {"ok": True, "data": {"playlist": "", "playlist_name": "", "playlist_count": 0, "day": "2026-12-16", "cards": [], "suits": [], "assign": {}}}


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def playing_state(scene="lobby", paused=False):
    st = T.fx("state.idle")
    st["data"] = dict(st["data"], party_rev=1, playing=scene, paused=paused, track="Song 0", bpm=120, pos=40, dur=200)
    return st


def open_page(env, w=1440, h=900, motion="full", state=None, lang="zh", **kw):
    b, port = env
    st = T.stubs(**{"tarot": TAROT, "library": copy.deepcopy(LIB), "preview": {"ok": True, "data": {}}, "pause": {"ok": True, "data": {}},
                    "scene_set": {"ok": True, "data": {}}, **kw})
    if state is not None:
        st["state"] = state
    P = E.Page(b, port, None, w=w, h=h, motion=motion, lang=lang, stub=st, page="music")
    S = P.S
    S["groups"] = [{"group": g["group"], "ids": [i["id"] for i in g["items"]]} for g in E.MOMENTS]
    S["hideable"] = ["solo_kill", "double_kill"]
    for g in E.MOMENTS:
        for it in g["items"]:
            S["moments"][it["id"]] = {"enabled": True, "game_volume": 1.0, "team": "any"}

    def save(a):                                   # 场景管理：settings_save {moments:{id:patch}} / {general:{...}} 合进 S
        for k, v in (a.get("moments") or {}).items():
            S["moments"].setdefault(k, {}).update(v)
        S["general"].update(a.get("general") or {})
        return {"ok": True, "data": S}
    P.stub["settings_save"] = save
    P.js("([g, h, m]) => { SET.groups = g; SET.hideable = h; SET.moments = m; }", [S["groups"], S["hideable"], S["moments"]])
    P.p.wait_for_timeout(300)
    return P


def ring(cx, cy, r, deg=360, n=40, dur=700, ccw=False, rx=None, grow=0.0):
    rx = rx or r
    pts = []
    for i in range(n + 1):
        a = math.radians(deg * i / n) * (-1 if ccw else 1)
        k = 1 + grow * i / n
        pts.append([cx + rx * k * math.cos(a), cy + r * k * math.sin(a), dur * i / n])
    return pts


# ---------------- 画圈识别（纯几何） ----------------
@pytest.mark.parametrize("ccw", [False, True])
def test_circle_accepts_cw_and_ccw(env, ccw):
    P = open_page(env)
    v = P.js("p => MANAGE.judge(p)", ring(700, 400, 70, ccw=ccw))
    assert v["ok"], v
    assert P.js("p => MANAGE.judge(p)", ring(700, 400, 60, rx=90, deg=330))["ok"]     # 椭圆、差一点闭合也算
    P.close()


@pytest.mark.parametrize("case, why", [
    ("arc240", "turn"), ("small", "size"), ("spiral", "open"), ("slow", "slow"), ("flat", "aspect"), ("line", "turn")])
def test_circle_rejects(env, case, why):
    P = open_page(env)
    pts = {"arc240": ring(700, 400, 70, deg=240),
           "small": ring(700, 400, 30),
           "spiral": ring(700, 400, 40, grow=3),
           "slow": ring(700, 400, 70, dur=2600),
           "flat": ring(700, 400, 50, rx=125, n=80),
           "line": [[300 + 8 * i, 400, 10 * i] for i in range(40)]}[case]
    v = P.js("p => MANAGE.judge(p)", pts)
    assert not v["ok"] and v["why"] == why, v
    P.close()


def draw(P, pts, button="left"):
    m = P.p.mouse
    m.move(pts[0][0], pts[0][1])
    m.down(button=button)
    for x, y, _ in pts[1:]:
        m.move(x, y, steps=1)
    m.up(button=button)


def test_mouse_circle_enters_and_second_circle_exits(env):
    P = open_page(env, motion="off")
    draw(P, ring(1200, 520, 80, n=32))
    P.p.wait_for_timeout(200)
    assert P.js("() => MANAGE.isOpen()"), P.js("() => MANAGE.lastVerdict")
    assert P.js("() => NAV.page") == "music"
    assert P.js("() => !document.querySelector('#manage').hidden")
    draw(P, ring(1200, 520, 80, n=32, ccw=True))
    P.p.wait_for_timeout(200)
    assert not P.js("() => MANAGE.isOpen()")
    P.close()


def test_horizontal_drag_is_not_a_circle(env):
    P = open_page(env, motion="off")
    draw(P, [[1000 - 12 * i, 520, 0] for i in range(30)])
    P.p.wait_for_timeout(200)
    assert not P.js("() => MANAGE.isOpen()")
    P.close()


def test_entry_points_button_key_settings(env):
    P = open_page(env, motion="off", state=playing_state())
    P.p.click("#mstrip .ms-mg")
    assert P.js("() => MANAGE.isOpen()")
    P.p.keyboard.press("Escape")
    assert not P.js("() => MANAGE.isOpen()")
    P.p.keyboard.press("Control+e")
    assert P.js("() => MANAGE.isOpen()")
    P.p.keyboard.press("Control+e")
    assert not P.js("() => MANAGE.isOpen()")
    P.p.click("#card-lobby", button="right")
    assert P.js("() => MANAGE.isOpen()")
    P.close()


# ---------------- 开关即存 / 游戏声 ----------------
def saves(P):
    return [a for n, a in P.calls if n == "settings_save"]


def test_toggle_and_game_sound_save_immediately(env):
    P = open_page(env, motion="off")
    P.js("() => MANAGE.open({how: 'button'})")
    P.p.wait_for_selector("#manage .mcard")
    P.p.click("#mc-lobby .sw")
    P.p.click("#mc-lobby [data-k=gs-mute]")
    quiet(P.p, 900, "每个场景 --d-slow 合并一次：等过合并窗口再数保存了几次")
    wait_until(P.p, lambda: saves(P))
    sv = saves(P)
    assert len(sv) == 1 and sv[0] == {"moments": {"lobby": {"enabled": False, "game_volume": 0}}}, sv   # 同一场景两次改动合成一次保存
    assert P.S["moments"]["lobby"]["enabled"] is False and P.S["moments"]["lobby"]["game_volume"] == 0
    assert not any(n == "settings_save" and "general" in a and "moments" in a for n, a in P.calls)
    # 关掉之后状态文字
    assert P.js("() => document.querySelector('#mc-lobby').classList.contains('off')")
    P.close()


def test_game_sound_mapping_and_custom_label(env):
    P = open_page(env, motion="off")
    assert P.js("() => [1, .4, 0, .7, 1.0001].map(MUSIC.gsKey)") == ["keep", "lower", "mute", "custom", "keep"]
    assert P.js("() => MUSIC.gsLabel(.65)") == "自定义 65%"
    assert P.js("() => MUSIC.GS.map(x => x[1])") == [1, 0.4, 0]
    P.js("() => { SET.moments.lobby.game_volume = .65; MANAGE.open({how: 'button'}); }")
    P.p.wait_for_selector("#mc-lobby")
    P.p.wait_for_timeout(300)
    assert "自定义 65%" in P.js("() => document.querySelector('#mc-lobby').innerText")
    P.p.click("#mc-lobby [data-k=gs-lower]")
    P.p.wait_for_timeout(900)
    assert P.S["moments"]["lobby"]["game_volume"] == 0.4
    P.close()


def test_save_failure_rolls_back(env):
    P = open_page(env, motion="off")
    P.js("() => MANAGE.open({how: 'button'})")
    P.p.wait_for_selector("#mc-lobby")
    P.stub["settings_save"] = {"ok": False, "error": "disk"}
    P.p.click("#mc-lobby .sw")
    P.p.wait_for_timeout(1000)
    assert P.js("() => document.querySelector('#mc-lobby [role=switch]').checked") is True
    P.close()


# ---------------- 选歌面板：单击试听 / 双击使用 ----------------
def test_click_previews_double_click_uses(env):
    P = open_page(env, motion="off")
    P.js("() => openDrawer('lobby')")
    P.p.wait_for_selector("#drawer.open")
    P.p.fill("#q", "Song 3")
    row = P.p.wait_for_selector("#pk-main .pk-row[data-sid=s3]")
    row.click()
    quiet(P.p, 300, "单击只试听：这段时间里不该变成使用（没有 scene_set）、不该试听两次")
    wait_until(P.p, lambda: [n for n, _ in P.calls if n == "preview"])
    names = [n for n, _ in P.calls]
    assert names.count("preview") == 1 and "scene_set" not in names
    assert [a for n, a in P.calls if n == "preview"][0]["ref"] == "s3"
    P.calls.clear()
    P.p.fill("#q", "Song 4")
    P.p.wait_for_timeout(800)                       # 网易云那一段（--d-doherty 之后）回来、列表重画完
    P.p.locator("#pk-main .pk-row[data-sid=s4]").dblclick()
    quiet(P.p, 400, "双击只使用一次：这段时间里不该再发第二次 scene_set、不该 pause")
    wait_until(P.p, lambda: [n for n, _ in P.calls if n == "scene_set"])
    names = [n for n, _ in P.calls]
    assert names.count("scene_set") == 1 and "pause" not in names and names.count("preview") <= 1
    assert [a for n, a in P.calls if n == "scene_set"][0] == {"scene": "lobby", "type": "song", "ref": "s4"}
    P.close()


def test_plb_slot_hosts_basket(env):
    # 简化流程合进来后：plbasket.js 已加载，＋ 可见；#plb-slot 就是托盘宿主（只有这一个）
    P = open_page(env, motion="off")
    P.js("() => openDrawer('lobby')")
    P.p.wait_for_selector("#drawer.open")
    P.p.fill("#q", "Song")
    P.p.wait_for_selector("#pk-main .pk-row[data-sid]")
    assert P.js("() => [...document.querySelectorAll('.pk-plb-add')].every(b => !b.hidden)")
    assert P.js("() => !!document.querySelector('#plb-slot .plb')")
    assert P.js("() => document.querySelectorAll('.plb-host').length") == 1
    P.close()


# ---------------- 主角条 ----------------
def test_strip_shows_playing(env):
    P = open_page(env, motion="off", state=playing_state())
    P.p.wait_for_function("() => document.querySelector('#mstrip')?.dataset.state === 'play'")
    t = P.js("() => document.querySelector('#mstrip').innerText")
    assert "Song 0" in t and "120 BPM" in t and "游戏声" in t and "0:40" in t
    assert P.js("() => { const r = document.querySelector('#mstrip'); return [r.hidden, r.inert, r.getAttribute('aria-hidden'), r.classList.contains('on')]; }") == [False, False, None, True]
    P.close()


STRIP = """() => { const r = document.querySelector('#mstrip'), g = document.querySelector('#groups .group');
  return {hidden: r.hidden, inert: r.inert, aria: r.getAttribute('aria-hidden'), h: r.getBoundingClientRect().height,
          top: g.getBoundingClientRect().top, txt: r.innerText.trim()}; }"""
# 卡片入场（full 下有位移）落定后再量 #groups 的位置：并行满载时入场会拖过首次测量，读到的是中途值
SETTLED = "() => document.getAnimations().every(a => a.playState !== 'running')"


@pytest.mark.parametrize("motion", ["full", "off"])
def test_strip_hidden_when_idle(env, motion):
    """George 2026-12-17：没进大厅 / 没在试听 = 整条不出现（不再有"还没开始缝"）。首次加载直接收起、不播动画；不占位、不可聚焦。"""
    P = open_page(env, motion=motion)
    P.p.wait_for_function(SETTLED, timeout=3000)
    r = P.js(STRIP)
    assert r["hidden"] and r["inert"] and r["aria"] == "true" and r["h"] == 0 and r["txt"] == "", r
    assert P.js("() => document.getAnimations().filter(a => a.effect.target && a.effect.target.closest && a.effect.target.closest('#mstrip')).length") == 0
    P.js("() => document.querySelector('#mstrip').remove()")      # 收起 = 和没有这条完全一样（0 占位）
    assert abs(P.js("() => document.querySelector('#groups .group').getBoundingClientRect().top") - r["top"]) < .5
    assert "还没开始缝" not in P.text()
    P.close()


@pytest.mark.parametrize("motion", ["full", "lite", "off"])
def test_strip_hides_after_stop_and_goes_quiet(env, motion):
    """放歌 → 停：收起（R-007 B1 起主角条在右栏里：只做透明度，off 瞬时），收完 hidden + inert，右栏回到空闲说明；之后 3 秒零循环、零订阅（SKILL §3.5）。
    再放 = 重新出现。卡片区不跟着跳（主角条不在 #groups 里了）。"""
    import test_idle_f3 as I
    st = playing_state()
    P = open_page(env, motion=motion, state=st)
    P.p.wait_for_function("() => document.querySelector('#mstrip').classList.contains('on')")
    P.p.wait_for_function(SETTLED, timeout=3000)
    top_on = P.js(STRIP)["top"]
    st["data"].update(playing="")
    P.p.wait_for_function("() => document.querySelector('#mstrip').hidden", timeout=3000)
    r = P.js(STRIP)
    assert r["inert"] and r["aria"] == "true" and r["h"] == 0 and abs(r["top"] - top_on) < .5, r
    assert P.js("() => document.querySelector('#rail').classList.contains('playing')") is False
    assert I.idle(P, 3200) == I.QUIET          # 按共享时钟等够 3.2s（见 test_idle_f3.idle）
    st["data"].update(playing="lobby")
    P.p.wait_for_function("() => !document.querySelector('#mstrip').hidden && !document.querySelector('#mstrip').inert")
    P.p.wait_for_timeout(700)
    assert abs(P.js(STRIP)["top"] - top_on) < 1
    P.close()


def test_strip_show_hide_is_smooth_full(env):
    """R-007 B1：主角条在右栏里，出现 / 收起不推开任何东西，只做透明度：full 进 --d-slow（晚 --d-enter-page-delay）、出 --d-fast（进比出慢），
    逐 32ms 帧透明度单调；卡片区（#groups）一像素都不动；中途反向从当前透明度折返。（原来是行高 0fr ↔ 1fr，设计改了，测试随之改）
    review S-3：和旧版一样用手动时钟——状态一变就把全部动画（含 CSS 过渡）暂停，P.adv 逐帧推 currentTime，不等真实时间，结果确定。"""
    st = playing_state()
    st["data"]["playing"] = ""
    P = open_page(env, motion="full", state=st)
    P.js("() => { window.__moManual = true; }")
    # 状态只由测试喂（SKILL「测试喂状态时屏蔽轮询」，同 test_c_motion 的 OWN）：index.html 每 250ms 轮询也调 MUSIC.onState。
    # 手动时钟只冻住动画，冻不住轮询——收起那一步（playing=""）期间发出的一次轮询，回包在测试已折返（playing="lobby"）之后才到，
    # 又把主角条收起；新过渡建在 PAUSE 之后，adv(800) 把它推到 0（12-31 PR 183 CI：assert 0 > 0.99）。
    # 机器忙时 Python 两步之间夹进轮询更常见；fetch 回包延迟 300ms + 收起后等 300ms 真实时间可稳定复现（5/5 红）。
    P.js("() => { if (!window.__os) { window.__os = MUSIC.onState; MUSIC.onState = () => {}; } }")
    O = "() => +getComputedStyle(document.querySelector('#mstrip .ms-in')).opacity"
    G = "() => document.querySelector('#groups .group').getBoundingClientRect().top"
    PAUSE = "(d) => { window.__os(d); document.getAnimations().forEach(a => a.pause()); }"
    P.p.wait_for_function("() => document.getAnimations().every(a => a.playState !== 'running')", timeout=3000)   # 卡片自己的入场先落定
    g0 = P.js(G)
    st["data"]["playing"] = "lobby"
    P.js(PAUSE, st["data"])
    os_ = []
    for _ in range(16):
        os_.append(P.js(O))
        P.adv(32, 16)
    assert os_[0] < .05 and os_[-1] > .99, os_
    assert all(b >= a - .001 for a, b in zip(os_, os_[1:])), os_
    assert max(b - a for a, b in zip(os_, os_[1:])) < .6, os_         # 有中间帧，不是一帧跳满
    assert abs(P.js(G) - g0) < .5
    st["data"]["playing"] = ""
    P.js(PAUSE, st["data"])
    P.adv(48, 16)
    mid = P.js(O)
    assert .05 < mid < .95, mid
    st["data"]["playing"] = "lobby"                    # 收到一半又放：从当前透明度折返，不先跳回 0 / 1
    P.js(PAUSE, st["data"])
    P.adv(16, 16)
    assert abs(P.js(O) - mid) < .15
    P.adv(800, 16)
    assert P.js(O) > .99
    assert not P.js("() => document.querySelector('#mstrip').hidden")
    assert abs(P.js(G) - g0) < .5
    P.close()


WAVE = """() => { const c = document.querySelector('#ms-wave'); if (!c || !c.width) return null;
  const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data, W = c.width, H = c.height;
  const col = []; for (let x = 0; x < W; x++) { let n = 0; for (let y = 0; y < H; y++) if (d[(y * W + x) * 4 + 3]) n++; col.push(n); }
  return {w: W, h: H, cw: c.clientWidth, ch: c.clientHeight, cols: col, draws: MUSIC._WV.draws}; }"""
# 停掉 index.html 的 rAF（flowGate 见到 window.__flowHold 就不再排帧），由测试自己按 16.7ms 喂 MUSIC.tick：确定性的"1 秒音乐"
HOLD = "() => { window.__flowHold = true; }"
DRIVE = """([n, en]) => { const fr = []; window.__t = Math.max(window.__t || 0, performance.now() - n * 16.7);
  for (let i = 0; i < n; i++) { const t = (window.__t += 16.7), ph = t / 1000 * 2 * Math.PI * 2;      // 120 BPM
    MUSIC.tick(t, {energy: en, pulse: .5 + .5 * Math.pow(Math.max(0, Math.cos(ph)), 8), accent: '#E8C77A'}); fr.push(Array.from(MUSIC._WV.h)); }
  return fr; }"""
# 按色相分桶（30°/桶），只数不透明的像素；返回 {桶: 像素数}、平均 alpha
HUES = """([x0, x1]) => { const c = document.querySelector('#ms-wave'), W = c.width, H = c.height; x0 = Math.max(0, Math.round(x0 * W)); x1 = Math.min(W, Math.round(x1 * W));
  const d = c.getContext('2d').getImageData(x0, 0, Math.max(1, x1 - x0), H).data, bins = {}; let n = 0, a = 0;
  for (let i = 0; i < d.length; i += 4) { if (!d[i + 3]) continue; n++; a += d[i + 3]; if (d[i + 3] < 200) continue;
    const r = d[i] / 255, g = d[i + 1] / 255, b = d[i + 2] / 255, mx = Math.max(r, g, b), mn = Math.min(r, g, b);
    if (mx - mn < .12) continue; let h = mx === r ? ((g - b) / (mx - mn)) % 6 : mx === g ? (b - r) / (mx - mn) + 2 : (r - g) / (mx - mn) + 4;
    h = (h * 60 + 360) % 360; const k = Math.floor(h / 30); bins[k] = (bins[k] || 0) + 1; }
  return {bins, n, alpha: n ? a / n : 0}; }"""


def wave_page(env, motion="full", **st):
    s = playing_state()
    s["data"].update(st)
    P = open_page(env, motion=motion, state=s)
    P.p.wait_for_function("() => document.querySelector('#mstrip').classList.contains('on')")
    P.p.wait_for_timeout(500)
    return P, s


def test_wave_on_seam_follows_music(env):
    """DJ 音浪（George 2026-12-17）：缝线 60px（镜像柱，中线 30px），放歌（full）时每帧在变（index.html 那一个 rAF 驱动）；暂停 = 落定成一排平静短针（2.4.1 George），落定后不再重画。"""
    P, st = wave_page(env)
    a = P.js(WAVE)
    assert a and a["w"] == round(a["cw"]) and a["h"] == a["ch"] == 60, {k: a[k] for k in "w h cw ch".split()}
    lit = [n for n in a["cols"] if n]
    assert len(lit) > .5 * a["w"] and max(lit) >= 24, (len(lit), a["w"], max(lit))   # 一排粗柱（≥ 3px 宽），放歌时够高
    assert 50 <= P.js("() => MUSIC._WV.n") <= 110        # R-007 B1：音浪在右栏里（1440 宽时约 352px ≈ 58 根），原来横跨整屏 60–110 根
    P.p.wait_for_timeout(300)
    b = P.js(WAVE)
    assert a["cols"] != b["cols"] and b["draws"] > a["draws"]
    h0 = max(P.js("() => Array.from(MUSIC._WV.h)"))
    st["data"].update(paused=True)
    P.p.wait_for_function("() => MUSIC._S.paused")
    # 2.4.1（George 12-21："按住暂停后音浪应该归于平静而非僵住"）：暂停后 --d-seam 内从当前高度落定成一排短针，之后不再重画
    P.p.wait_for_timeout(150)
    mid = P.js("() => Array.from(MUSIC._WV.h)")
    assert P.js("() => MUSIC._WV.settling"), "暂停后在落定（不是一帧跳到终态）"
    P.p.wait_for_timeout(800)
    c = P.js(WAVE)
    P.p.wait_for_timeout(400)
    d = P.js(WAVE)
    assert c["cols"] == d["cols"] and c["draws"] == d["draws"], "落定后不再重画"
    hs = P.js("() => Array.from(MUSIC._WV.h)")
    assert max(hs) <= .1 and min(hs) >= .04, (min(hs), max(hs))          # 平静：一排 4–10% 的短针
    assert max(mid) > max(hs) or h0 <= .1, (max(mid), max(hs), h0)      # 中间帧还没落到底
    P.close()


def test_wave_dj_dynamics(env):
    """起伏要剧烈（review 2026-12-17 r2）：energy .8 时柱高中位数 ≥ 45%、P10 ≥ 15%、低频踩拍砸到 ≥ 85%；1 秒内每柱极差（中位数）≥ 40%；
    柱子不齐步（同帧相邻柱差得开）；包络在走（隔 4 帧整排形状明显变）；安静段明显更低。"""
    P, _ = wave_page(env)
    P.js(HOLD)
    P.p.wait_for_timeout(100)
    P.js(DRIVE, [60, .8])
    fr = P.js(DRIVE, [60, .8])
    n = len(fr[0])
    rng = sorted(max(f[i] for f in fr) - min(f[i] for f in fr) for i in range(n))
    assert rng[n // 2] >= .4, rng[n // 2]
    spread = [max(f) - min(f) for f in fr]                                 # 同一帧里柱与柱差得开（不是整排一起涨落）
    assert min(spread) >= .25, min(spread)
    allv = sorted(v for f in fr for v in f)
    assert allv[len(allv) // 2] >= .45 and allv[len(allv) // 10] >= .15, (allv[len(allv) // 2], allv[len(allv) // 10])
    assert max(max(f[: n // 4]) for f in fr) >= .85                        # 底鼓那一下低频砸到顶
    adj = sum(abs(f[i] - f[i - 1]) for f in fr for i in range(1, n)) / (len(fr) * (n - 1))
    assert adj >= .06, adj                                                 # 不是一把整齐的梳子
    d4 = sum(abs(fr[k][i] - fr[k - 4][i]) for k in range(4, len(fr), 4) for i in range(n)) / (n * len(range(4, len(fr), 4)))
    assert d4 >= .07, d4                                                   # 形状每几帧就变
    p90 = lambda frs: sorted(v for f in frs for v in f)[int(.9 * n * len(frs))]
    loud = p90(fr)
    P.js(DRIVE, [60, .2])
    quiet = p90(P.js(DRIVE, [60, .2]))
    assert loud >= .6 and quiet <= loud * .5, (loud, quiet)
    P.close()


def test_wave_colors_played_vs_unplayed(env):
    """颜色：已缝部分 ≥ 3 种色相（横向色带 金→热粉→紫→格温蓝→青）；未缝 = 同样的柱子但明显更暗（alpha）。"""
    P, _ = wave_page(env, pos=110)
    P.js(HOLD)
    P.p.wait_for_timeout(100)
    P.js(DRIVE, [90, .85])
    k = P.js("() => MUSIC._S.k")
    done = P.js(HUES, [0, k - .02])
    todo = P.js(HUES, [k + .02, 1])
    big = [b for b, v in done["bins"].items() if v >= .02 * done["n"]]
    assert len(big) >= 3, done["bins"]
    assert todo["n"] > 0 and todo["alpha"] < done["alpha"] * .6, (todo["alpha"], done["alpha"])
    P.close()


def test_wave_unknown_duration_full_colour(env):
    """不知道时长（dur = 0）：整排全彩，不分已缝 / 未缝，针不画。"""
    P, _ = wave_page(env, dur=0, pos=0)
    P.js(HOLD)
    P.p.wait_for_timeout(100)
    P.js(DRIVE, [60, .8])
    l, r = P.js(HUES, [0, .5]), P.js(HUES, [.5, 1])
    assert r["alpha"] > l["alpha"] * .8 and r["alpha"] > 200, (l["alpha"], r["alpha"])
    assert P.js("() => getComputedStyle(document.querySelector('.ms-needle')).visibility") == "hidden"
    P.close()


def test_wave_lite_runs_at_12fps_while_playing(env):
    """R-007 PR C（LANDING-PLAN C 节 / V4.1 §7）：lite 放歌时音浪在走，但只按 12fps 画（index.html 那一个 rAF，每 1/12 秒一帧）；暂停 = 定格。"""
    P, st = wave_page(env, motion="lite")
    a = P.js(WAVE)
    P.p.wait_for_timeout(1000)
    b = P.js(WAVE)
    n = b["draws"] - a["draws"]
    assert 6 <= n <= 13, n                                               # 1 秒 ≈ 12 帧（headless 计时有抖动，给下限）
    assert a["cols"] != b["cols"]
    st["data"].update(paused=True)
    P.p.wait_for_function("() => MUSIC._S.paused")
    P.p.wait_for_timeout(300)
    c = P.js(WAVE)
    P.p.wait_for_timeout(400)
    assert P.js(WAVE)["draws"] == c["draws"]
    P.close()


@pytest.mark.parametrize("motion", ["off"])
def test_wave_static_when_reduced(env, motion):
    P, _ = wave_page(env, motion=motion)
    a = P.js(WAVE)
    P.p.wait_for_timeout(400)
    b = P.js(WAVE)
    assert sum(1 for n in a["cols"] if n) > .5 * a["w"] and a["cols"] == b["cols"] and a["draws"] == b["draws"]   # R-007 B1：右栏里的音浪变窄，按画布宽度比
    assert max(a["cols"]) >= 8                                           # 定格频谱，不是低平针脚
    P.close()


def test_wave_dpr_and_pixel_aligned(env):
    b, port = env
    st = T.stubs(**{"tarot": TAROT, "library": copy.deepcopy(LIB)})
    st["state"] = playing_state(paused=True)
    P = E.Page(b, port, None, w=1280, h=720, motion="full", stub=st, page="music", dpr=1.25)
    P.p.wait_for_function("() => document.querySelector('#mstrip').classList.contains('on')")
    P.p.wait_for_timeout(400)
    a = P.js(WAVE)
    assert a["w"] == round(a["cw"] * 1.25) and a["h"] == 75
    # 已缝那段：每一列要么全空，要么有整块不透明的柱身（柱子落在整数设备像素上，没有半透明的左右抗锯齿边）
    edge = P.js("""() => { const c = document.querySelector('#ms-wave'), W = c.width, H = c.height, d = c.getContext('2d').getImageData(0, 0, W, H).data;
        const x1 = Math.floor(MUSIC._S.k * W) - 20, bad = []; for (let x = 0; x < x1; x++) { let m = 0; for (let y = 0; y < H; y++) m = Math.max(m, d[(y * W + x) * 4 + 3]);
        if (m && m < 230) bad.push([x, m]); } return bad; }""")
    assert edge == [], edge[:8]
    P.close()


def test_wave_labels_and_needle_clear(env):
    """时间字和针：字不压柱子；R-007 B1 起音浪占满右栏整宽，时间字在音浪下面两端（V4.1）；针在缝线（音浪中线 y = 30）上。"""
    P, _ = wave_page(env)
    r = P.js("""() => { const s = document.querySelector('.ms-seam').getBoundingClientRect(), p0 = document.querySelector('.ms-pos').getBoundingClientRect(),
        p1 = document.querySelector('.ms-dur').getBoundingClientRect(), n = document.querySelector('.ms-needle').getBoundingClientRect();
        return {s: [s.left, s.right, s.top], p0: [p0.right, (p0.top + p0.bottom) / 2], p1: p1.left, ny: (n.top + n.bottom) / 2}; }""")
    s = P.js("() => { const s = document.querySelector('.ms-seam').getBoundingClientRect(), p0 = document.querySelector('.ms-pos').getBoundingClientRect(), p1 = document.querySelector('.ms-dur').getBoundingClientRect(); return [s.bottom, p0.top, p0.left, s.left, p1.right, s.right]; }")
    assert s[1] >= s[0] and abs(s[2] - s[3]) <= 1 and abs(s[4] - s[5]) <= 1, s      # 时间在音浪下面，左右对齐音浪两端
    assert abs(r["ny"] - (r["s"][2] + 30)) <= 2, r
    P.close()


def test_scene_change_handoff_still_runs(env):
    st = playing_state()
    P = open_page(env, motion="full", state=st)
    P.p.wait_for_function("() => document.querySelector('#mstrip').classList.contains('on')")
    P.p.wait_for_timeout(500)
    st["data"].update(playing="matchmaking", track="Song 1")
    P.p.wait_for_function("() => MUSIC._S.playing === 'matchmaking'")
    assert P.js("() => !!MUSIC._S.job")
    # 接棒按共享时钟（MO.wait）收尾：等共享时钟走够 1.5s，而不只是墙上时间（同 test_idle_f3.idle：MO 每帧最多走 50ms，
    # CI runner 慢时虚拟时间比墙上时间慢，固定等 1.5s 真实时间接棒还没收尾 —— 12-28 PR-3 的 CI 上 job 仍在、.ms-ghost 还有 1 个）
    t0 = P.js("() => MO.now()")
    P.p.wait_for_timeout(1500)
    P.p.wait_for_function("t => MO.now() >= t", arg=t0 + 1500, timeout=30000)
    assert P.js("() => [MUSIC._S.job, document.querySelectorAll('.ms-ghost, .ms-thread').length, document.querySelector('#mstrip .ms-title').textContent]") == [None, 0, "Song 1"]
    P.close()


@pytest.mark.parametrize("motion", ["full", "lite", "off"])
def test_music_screen_quiet_when_paused(env, motion):
    import test_idle_f3 as I
    P = open_page(env, motion=motion, state=playing_state(paused=True))
    assert I.idle(P, 3200) == I.QUIET          # 按共享时钟等够 3.2s（见 test_idle_f3.idle）
    P.close()


@pytest.mark.parametrize("kind", ["back", "jitter", "zigzag"])
def test_swipe_like_strokes_never_claimed_as_circle(env, kind):
    """横划往回拉 / 手抖来回 / 之字：是尖角（折返），不是画圈的弯 —— 画圈识别永远不从划屏手里抢。"""
    P = open_page(env)
    x, y = 300, 400
    pts = {"back": [[x + 10 * i, y, 0] for i in range(40)] + [[x + 400 - 10 * i, y, 0] for i in range(1, 34)],
           "jitter": [[x, y, 0]] + [[x + 60 + (110 if i % 2 else 0) + i * 12, y + (i % 3) * 4, 0] for i in range(26)],
           "zigzag": [[x + 20 * i, y + (60 if i % 2 else 0), 0] for i in range(30)]}[kind]
    assert not P.js("p => MANAGE.claimable(MANAGE.analyze(p))", pts)
    assert not P.js("p => MANAGE.judge(p).ok", pts)
    P.close()


@pytest.mark.parametrize("when", ["between_clicks", "during_second_press"])
def test_double_click_survives_netease_results_arriving(env, when):
    """网易云结果在 --d-doherty 之后异步回来、整表重画：落在两下点击之间、或第二下按住还没松开时，双击都不能丢；结果随后照常画出来。"""
    P = open_page(env, motion="full", search=lambda a: {"ok": True, "data": [{"id": "ne1", "name": "Song NE", "sub": "X", "duration": 100}]})
    P.js("""() => { const o = window.api; window.__hold = [];
                    window.api = (n, a) => n === 'search' ? new Promise(r => window.__hold.push(() => r(o(n, a)))) : o(n, a); }""")
    P.js("() => openDrawer('lobby')")
    P.p.wait_for_selector("#drawer.open")
    P.p.fill("#q", "Song 3")
    P.p.wait_for_function("() => window.__hold.length >= 1")
    P.p.wait_for_timeout(500)                       # "正在搜"已经出来（--d-doherty）
    r = P.p.locator("#pk-main .pk-row[data-sid=s3]").bounding_box()
    x, y = r["x"] + 60, r["y"] + r["height"] / 2
    P.calls.clear()
    m = P.p.mouse
    m.click(x, y)
    if when == "between_clicks":
        P.js("() => window.__hold.forEach(f => f())")
        P.p.wait_for_timeout(50)
        m.down(click_count=2)
    else:
        m.down(click_count=2)
        P.js("() => window.__hold.forEach(f => f())")
        P.p.wait_for_timeout(50)
    m.up(click_count=2)
    quiet(P.p, 200, "双击之后不该再多出 preview / pause")
    wait_until(P.p, lambda: [n for n, _ in P.calls if n == "scene_set"])
    names = [n for n, _ in P.calls if n in ("preview", "scene_set", "pause")]
    assert names == ["preview", "scene_set"], names
    P.p.wait_for_selector("#pk-main .pk-row[data-key='ne:ne1']", timeout=2000)   # 推迟的重画随后照常画出网易云结果
    P.close()


@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
@pytest.mark.parametrize("w,h", [(960, 680), (1920, 1080)])
def test_game_sound_labels_fit_every_language(env, lang, w, h):
    """游戏声三档、"自定义 NN%"、标签在 5 种语言、最窄的卡（1920 下 7 列）里都不截断。"""
    P = open_page(env, w=w, h=h, motion="off", lang=lang)
    P.js("() => { SET.moments.lobby.game_volume = .6; MANAGE.open({how: 'button'}); }")
    P.p.wait_for_selector("#mc-lobby .gs-cu")
    cut = P.js("""() => [...document.querySelectorAll('#manage .gs-b, #manage .gs-cu, #manage .mc-k')]
        .filter(b => b.scrollWidth > b.clientWidth + 1).map(b => b.textContent)""")
    assert not cut, cut
    P.close()


@pytest.mark.parametrize("what", ["manage", "picker"])
def test_switching_screens_closes_manage_and_picker(env, what):
    """切屏即关：管理模式里接缝把手仍在最上面、点了照常切屏；选歌面板开着时切屏会把它关掉
    （不然 nav.js 把 .drawer.open 当成浮层，组排页上的横划全部失效）。"""
    P = open_page(env, motion="off")
    P.js("() => MANAGE.open({how: 'button'})" if what == "manage" else "() => openDrawer('lobby')")
    P.p.wait_for_timeout(300)
    hit = P.js("""() => { const h = document.querySelector('#scr-music .seam-handle'), r = h.getBoundingClientRect();
        return !!document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2).closest('.seam-handle'); }""")
    if what == "manage":
        assert hit
    P.js("() => NAV.go('party', 'click')")
    P.p.wait_for_timeout(500)
    assert P.js("() => [NAV.page, MANAGE.isOpen(), document.querySelector('#drawer').classList.contains('open')]") == ["party", False, False]
    P.close()


# ---------- 2.4.1：按下暂停 / 继续（stopMusic 乐观生效，音浪在共享时钟上落定）----------
def _btn_page(env, motion="full"):
    s = playing_state()
    P = open_page(env, motion=motion, state=s, resume={"ok": True, "data": {}})
    P.p.wait_for_function("() => document.querySelector('#mstrip').classList.contains('on')")
    P.p.wait_for_timeout(500)
    return P, s


def test_pause_button_settles_on_frozen_clock(env):
    """按 ❚❚：不等轮询，音浪从当前高度在 --d-seam 内落定成平静短针（冻结时钟逐段检查）；后端还没确认前，在路上的旧轮询（paused:false）不能把暂停撤回。"""
    P, s = _btn_page(env)
    P.js("() => { window.__flowHold = true; window.__moManual = true; }")
    P.js(DRIVE, [30, .9])                                                    # 先跳得高
    h0 = P.js("() => Array.from(MUSIC._WV.h)")
    assert max(h0) > .5
    P.js("() => stopMusic({clientX: 0, clientY: 0})")                        # 状态桩一直是 paused:false = 旧轮询
    assert P.js("() => MUSIC._S.paused && MUSIC._WV.settling")
    half = P.js("() => MO.D.seam / 2")
    P.js(f"() => __moAdv({half}, 20)")
    mid = P.js("() => Array.from(MUSIC._WV.h)")
    calm = P.js("() => Array.from(MUSIC._WV.h, (_, i) => MUSIC._WV.base[i] * (.05 + .045 * MUSIC._WV.hv[i]))")
    k = P.js("() => MO.E.out(.5)")                                           # 半程按 --ease-out 已落下大半，但还没到底
    err = max(abs(m - (a + (c - a) * k)) for a, m, c in zip(h0, mid, calm))
    assert err < .03 and k < .99 and max(mid) > max(calm) + .01, (err, k, max(mid), max(calm))
    P.p.wait_for_timeout(600)                                                # 期间有两三次 paused:false 的轮询
    assert P.js("() => MUSIC._S.paused && MUSIC._WV.settling"), "旧轮询撤回了暂停"
    P.js(f"() => __moAdv({half + 100}, 20)")
    hs = P.js("() => Array.from(MUSIC._WV.h)")
    assert max(hs) <= .1 and not P.js("() => MUSIC._WV.settling"), max(hs)
    s["data"].update(paused=True)
    P.close()


def test_resume_mid_settle_is_live_next_tick(env):
    """落定途中按 ▶：落定作废，下一次 tick 音浪就从当前高度接着跳（不等轮询，也不再往下落）。"""
    P, s = _btn_page(env)
    P.js("() => { window.__flowHold = true; window.__moManual = true; }")
    P.js(DRIVE, [30, .9])
    P.js("() => stopMusic({clientX: 0, clientY: 0})")
    P.js("() => __moAdv(200, 20)")
    P.js("() => stopMusic({clientX: 0, clientY: 0})")                        # 继续
    assert P.js("() => !MUSIC._S.paused && !MUSIC._WV.settling")
    P.js("() => { MUSIC._WV.h.fill(.5); }")                                 # 作废的落定不能再往下写
    P.js("() => __moAdv(400, 20)")
    assert min(P.js("() => Array.from(MUSIC._WV.h)")) > .3
    fr = P.js(DRIVE, [20, .9])
    assert max(fr[-1]) > .5
    P.close()


def test_pause_button_lite_jumps_to_calm(env):
    """lite：不做位移动画，按下暂停直接画平静帧。"""
    P, s = _btn_page(env, motion="lite")
    P.js("() => stopMusic({clientX: 0, clientY: 0})")
    assert P.js("() => MUSIC._S.paused && !MUSIC._WV.settling")
    assert max(P.js("() => Array.from(MUSIC._WV.h)")) <= .1
    s["data"].update(paused=True)
    P.close()


def test_pause_hold_released_on_scene_change(env):
    """按下暂停后 1.2 秒内换了场景（后端开始新音乐时会取消暂停）：新场景不能顶着「暂停」进场。"""
    P, s = _btn_page(env)
    P.js("() => stopMusic({clientX: 0, clientY: 0})")
    assert P.js("() => MUSIC._S.paused")
    assert P.js("() => document.querySelector('#mstrip .ms-pp').textContent") == "▶"     # 按钮也乐观地换
    s["data"].update(playing="champ_select", paused=False, track="Other")
    P.p.wait_for_function("() => MUSIC._S.playing === 'champ_select' && !MUSIC._S.paused", timeout=900)
    assert P.js("() => PAUSED") is False
    P.close()


# ---------- 2.4.1 播放列表（PR C；PM 设计评审 12-21）----------
QNAMES = [("Awaken", "Valerie Broussard"), ("Legends Never Die", "Against The Current"),
          ("一首非常非常非常长的歌名用来测试省略号会不会把行撑高以及悬停时能不能看到全名 ・ 日本語のとても長いタイトル 한국어 제목도 길게", "很长很长的歌手名 / Another Artist / 第三位歌手 / 四人目")]


def _q_songs(n, ok=True):
    out = []
    for i in range(n):
        nm, ar = QNAMES[i % len(QNAMES)]
        out.append({"id": f"n{i}", "name": f"{nm} {i}", "artist": ar, "dur": 180 + i, "ok": ok})
    return out


def _q_page(env, songs, cur="n1", w=1440, h=900, **st):
    s = playing_state()
    s["data"].update(song=cur, **st)
    P = open_page(env, w=w, h=h, state=s, scene_queue={"ok": True, "data": {"songs": songs, "current": cur, "label": "Mix", "kind": "playlist", "loop": len(songs) == 1}},
                  scene_jump={"ok": True, "data": True})
    P.p.wait_for_function("() => document.querySelectorAll('.ms-qr').length > 0")
    P.p.wait_for_timeout(300)
    return P, s


def test_queue_rows_current_and_fixed_row_height(env):
    """200 首、超长中日韩混排歌名：每行等高（单行省略），悬停有全名；正在放的行高亮、在视野里；底部渐隐，滚到底去掉。"""
    songs = _q_songs(200)
    songs[7]["artist"] = ""                                                   # 没有歌手的行：不能变矮
    P, s = _q_page(env, songs, cur="n150")
    hs = P.js("() => [...document.querySelectorAll('.ms-qr')].map(b => b.getBoundingClientRect().height)")
    assert len(hs) == 200 and max(hs) - min(hs) < .5, (min(hs), max(hs))
    assert P.js("() => document.querySelector('.ms-qr[data-id=n7] .ms-qa').textContent") == ""
    assert P.js("() => document.querySelector('.ms-qr[data-id=n2]').title").startswith(QNAMES[2][0])
    on = P.js("""() => { const b = document.querySelector('.ms-qr.on'), l = document.querySelector('.ms-ql'), r = b.getBoundingClientRect(), lr = l.getBoundingClientRect();
        return [b.dataset.id, b.getAttribute('aria-current'), r.top >= lr.top - 1 && r.bottom <= lr.bottom + 1]; }""")
    assert on == ["n150", "true", True], on
    assert P.js("() => document.querySelector('.ms-ql').classList.contains('more')")
    P.js("() => { const l = document.querySelector('.ms-ql'); l.scrollTop = l.scrollHeight; }")
    # 渐隐由列表的 scroll 事件去掉；scroll 事件在下一个渲染帧才派发。原来固定等 100ms，CI runner 慢时这 100ms 里还没轮到渲染帧（12-28 PR 161 CI）。
    # 等到去掉为止（3 秒上限，永远不去掉照样红）
    P.p.wait_for_function("() => !document.querySelector('.ms-ql').classList.contains('more')", timeout=3000)
    P.close()


def test_queue_rapid_clicks_send_only_last(env):
    """快速连点 10 行：高亮跟手，只发一次 scene_jump（最后点的那首）。"""
    P, s = _q_page(env, _q_songs(12))
    P.js("() => { for (const i of [3, 4, 5, 6, 7, 8, 9, 10, 11, 2]) document.querySelector(`.ms-qr[data-id=n${i}]`).click(); }")
    assert P.js("() => document.querySelector('.ms-qr.on').dataset.id") == "n2"
    quiet(P.p, 500, "--d-fast 防抖：连点只该发最后一次，等过防抖再数")
    wait_until(P.p, lambda: [a for n, a in P.calls if n == "scene_jump"])
    jumps = [a for n, a in P.calls if n == "scene_jump"]
    assert jumps == [{"scene": "lobby", "id": "n2"}], jumps
    P.close()


def test_queue_keyboard_and_disabled_rows(env):
    """↑↓ 在行间移焦点、Enter 播放；放不了的行不可点、有说明；全部放不了 = 一句说明。"""
    songs = _q_songs(6)
    songs[3]["ok"] = False
    P, s = _q_page(env, songs)
    P.p.focus(".ms-qr[data-id=n1]")
    P.p.keyboard.press("ArrowDown")
    assert P.js("() => document.activeElement.dataset.id") == "n2"
    P.p.keyboard.press("ArrowDown")                                          # n3 放不了：焦点能到（读屏能听到原因），按 Enter 不发
    assert P.js("() => [document.activeElement.dataset.id, document.activeElement.getAttribute('aria-disabled')]") == ["n3", "true"]
    P.p.keyboard.press("Enter")
    quiet(P.p, 300, "放不了的行按 Enter 不该发 scene_jump")
    assert not [a for n, a in P.calls if n == "scene_jump"]
    P.p.keyboard.press("ArrowDown")
    P.p.keyboard.press("Enter")
    quiet(P.p, 400, "--d-fast 防抖：Enter 只发一次，等过防抖再数")
    wait_until(P.p, lambda: [a for n, a in P.calls if n == "scene_jump"])
    assert [a["id"] for n, a in P.calls if n == "scene_jump"] == ["n4"]
    P.js("() => document.querySelector('.ms-qr[data-id=n3]').click()")
    quiet(P.p, 400, "点放不了的行不该再发 scene_jump")
    assert [a["id"] for n, a in P.calls if n == "scene_jump"] == ["n4"]
    P.close()
    P, s = _q_page(env, _q_songs(3, ok=False))
    assert P.js("() => !document.querySelector('.ms-qnote').hidden && document.querySelector('.ms-qnote').textContent.length > 5")
    P.close()


def test_queue_follows_backend_song_and_hidden_when_narrow(env):
    """网易云自己换了歌：高亮跟着 state.song 走；窄于 1100（底栏）不显示播放列表。"""
    P, s = _q_page(env, _q_songs(8), cur="n1")
    s["data"].update(song="n5")
    P.p.wait_for_function("() => document.querySelector('.ms-qr.on') && document.querySelector('.ms-qr.on').dataset.id === 'n5'")
    P.close()
    P, s = _q_page(env, _q_songs(8), w=1000, h=720)
    assert P.js("() => getComputedStyle(document.querySelector('#ms-queue')).display") == "none"
    P.close()


def test_queue_unsynced_note_stays_and_scene_change_drops_pending_click(env):
    """歌单还没同步（空列表）：说明一直在，不是只闪一次；点了一行还没发出去就换了场景：这次点击作废，不发给新场景。"""
    s = playing_state()
    P = open_page(env, state=s, scene_queue={"ok": True, "data": {"songs": [], "current": "", "label": "Mix", "kind": "playlist", "loop": False}})
    P.p.wait_for_function("() => !document.querySelector('#ms-queue').hidden")
    P.p.wait_for_timeout(800)                                                # 三次轮询之后
    assert P.js("() => !document.querySelector('#ms-queue').hidden && !document.querySelector('.ms-qnote').hidden")
    P.close()
    P, s = _q_page(env, _q_songs(6))
    s["data"].update(playing="champ_select", song="")
    # 点完立刻换场景（直接喂 onState，不等 250ms 轮询：确定性地落在 --d-fast 防抖之内）
    P.js("""() => { document.querySelector('.ms-qr[data-id=n4]').click();
        MUSIC.onState({playing: 'champ_select', paused: false, song: '', track: 'Other', bpm: 0, pos: 0, dur: 0}); }""")
    quiet(P.p, 700, "换了场景：那次还在防抖里的点击作废，不该发 scene_jump")
    assert not [a for n, a in P.calls if n == "scene_jump"]
    P.close()


def test_queue_hidden_for_non_playlist_empty_scene(env):
    """本地文件夹 / 只有音效 / 没设歌的场景（列表空、不是歌单）：不出播放列表，也不说「歌单没同步」。"""
    s = playing_state()
    P = open_page(env, state=s, scene_queue={"ok": True, "data": {"songs": [], "current": "", "label": "", "kind": "", "loop": False}})
    P.p.wait_for_timeout(900)
    assert P.js("() => document.querySelector('#ms-queue').hidden")
    P.close()


def _toasts(P):
    P.js("() => { window.__toasts = []; const t = window.toast; window.toast = (m, e, a) => { window.__toasts.push([String(m), !!e]); return t(m, e, a); }; }")


def test_queue_roving_tabindex_one_tab_stop(env):
    """整张列表只占一个 Tab 位：正在放的行 tabindex=0、其余 -1；↑↓ 后落点跟着焦点走；从行里按一次 Tab 就离开列表。"""
    P, s = _q_page(env, _q_songs(30), cur="n4")
    tabs = P.js("() => [...document.querySelectorAll('.ms-qr')].filter(b => b.tabIndex === 0).map(b => b.dataset.id)")
    assert tabs == ["n4"], tabs
    P.p.focus(".ms-qr[data-id=n4]")
    P.p.keyboard.press("ArrowDown")
    P.p.keyboard.press("ArrowDown")
    assert P.js("() => [document.activeElement.dataset.id, [...document.querySelectorAll('.ms-qr')].filter(b => b.tabIndex === 0).map(b => b.dataset.id)]") == ["n6", ["n6"]]
    P.p.wait_for_timeout(600)                                                # 几次轮询重画：焦点行仍是唯一的 Tab 落点
    assert P.js("() => [...document.querySelectorAll('.ms-qr')].filter(b => b.tabIndex === 0).map(b => b.dataset.id)") == ["n6"]
    P.p.keyboard.press("Tab")
    assert P.js("() => !document.querySelector('.ms-ql').contains(document.activeElement)")
    P.p.wait_for_timeout(400)                                                # 焦点离开：落点回到正在放的行
    assert P.js("() => [...document.querySelectorAll('.ms-qr')].filter(b => b.tabIndex === 0).map(b => b.dataset.id)") == ["n4"]
    P.p.keyboard.press("Shift+Tab")
    assert P.js("() => document.activeElement.dataset.id") == "n4"
    P.p.keyboard.press("Shift+Tab")
    assert P.js("() => !document.querySelector('.ms-ql').contains(document.activeElement)")
    P.close()


def test_queue_expected_song_timeout_toasts_and_returns(env):
    """点了一行、后端没换过去（忽略了这次切歌）：--idle-after 后提示一句，高亮回到真正在放的歌。"""
    P, s = _q_page(env, _q_songs(8), cur="n1")
    _toasts(P)
    P.js("() => document.querySelector('.ms-qr[data-id=n4]').click()")
    quiet(P.p, 600, "期望窗口内（--idle-after 之前）：只发一次、轮询里的旧歌不把高亮拉回、不提示")
    wait_until(P.p, lambda: [a for n, a in P.calls if n == "scene_jump"])
    assert [a["id"] for n, a in P.calls if n == "scene_jump"] == ["n4"]
    assert P.js("() => document.querySelector('.ms-qr.on').dataset.id") == "n4"      # 期望内：轮询里的旧歌不算数
    assert P.js("() => window.__toasts") == []
    P.p.wait_for_function("() => window.__toasts.length > 0", timeout=6000)
    assert P.js("() => window.__toasts") == [["没切过去，稍后再试。", True]]
    P.p.wait_for_function("() => document.querySelector('.ms-qr.on').dataset.id === 'n1'")
    P.close()


def test_queue_jump_failure_shows_fixed_message(env):
    """scene_jump 报错：提示固定一句（不把后端原文给用户看），高亮回到在放的歌。"""
    P, s = _q_page(env, _q_songs(8), cur="n1")
    P.stub["scene_jump"] = {"ok": False, "error": "Traceback: KeyError 'n4'"}
    _toasts(P)
    P.js("() => document.querySelector('.ms-qr[data-id=n4]').click()")
    P.p.wait_for_function("() => window.__toasts.length > 0")
    assert P.js("() => window.__toasts") == [["没切过去，稍后再试。", True]]
    P.p.wait_for_function("() => document.querySelector('.ms-qr.on').dataset.id === 'n1'")
    P.close()


def test_queue_failed_fetch_retries(env):
    """scene_queue 第一次取失败：不把整段藏到换场景，过一会儿自己重取，取到就出来。"""
    n = {"c": 0}
    songs = _q_songs(5)

    def sq(a):
        n["c"] += 1
        return {"ok": False, "error": "boom"} if n["c"] == 1 else {"ok": True, "data": {"songs": songs, "current": "n1", "label": "Mix", "kind": "playlist", "loop": False}}
    s = playing_state()
    s["data"].update(song="n1")
    P = open_page(env, state=s, scene_queue=sq)
    P.p.wait_for_timeout(600)
    assert n["c"] == 1 and P.js("() => document.querySelector('#ms-queue').hidden")   # 失败后不连着重试（不是每次轮询都打）
    P.p.wait_for_function("() => document.querySelectorAll('.ms-qr').length === 5", timeout=6000)
    assert n["c"] == 2 and not P.js("() => document.querySelector('#ms-queue').hidden")
    P.close()


def test_queue_focus_survives_oncards_refetch(env):
    """歌曲库变了（onCards）重取：同一份列表不动 DOM；列表真的变了重建，焦点都留在原来那一行。"""
    songs = _q_songs(10)
    P, s = _q_page(env, songs, cur="n1")
    P.p.focus(".ms-qr[data-id=n6]")
    P.js("() => { window.__row6 = document.querySelector('.ms-qr[data-id=n6]'); MUSIC.onCards(); }")
    P.p.wait_for_timeout(500)
    assert P.js("() => document.activeElement === window.__row6 && window.__row6.isConnected")
    P.stub["scene_queue"]["data"]["songs"] = songs + _q_songs(12)[10:]       # 歌单同步多了两首
    P.js("() => MUSIC.onCards()")
    P.p.wait_for_function("() => document.querySelectorAll('.ms-qr').length === 12")
    assert P.js("() => [document.activeElement.dataset.id, document.activeElement !== window.__row6, document.activeElement.tabIndex]") == ["n6", True, 0]
    P.close()


def test_queue_remote_disables_all_rows(env):
    """跟着队友放：每一行都不可点、读屏名字说明原因（跟队友），列表下有说明；点了不发。"""
    songs = _q_songs(5)
    P, s = _q_page(env, songs, cur="n1", remote=True)
    P.stub["scene_queue"]["data"]["remote"] = True
    P.js("() => MUSIC.onCards()")
    P.p.wait_for_function("() => [...document.querySelectorAll('.ms-qr')].every(b => b.getAttribute('aria-disabled') === 'true')")
    st = P.js("""() => ({note: document.querySelector('.ms-qnote').hidden ? '' : document.querySelector('.ms-qnote').textContent,
        labels: [...document.querySelectorAll('.ms-qr:not(.on)')].map(b => b.getAttribute('aria-label'))})""")
    assert st["note"] == "正在跟着队友放，这里不能点歌", st
    assert st["labels"] and all(l.endswith("正在跟着队友放，不能点歌") for l in st["labels"]), st
    on = P.js("() => [document.querySelector('.ms-qr.on').dataset.id, document.querySelector('.ms-qr.on').getAttribute('aria-label')]")
    assert on[0] == "n1" and "正在播放" in on[1] and on[1].endswith("跟着队友放），不能点歌"), on   # 在放的行：「正在播放」和不能点都要读出来
    P.js("() => document.querySelector('.ms-qr[data-id=n3]').click()")
    quiet(P.p, 400, "跟着队友放：点了不该发 scene_jump")
    assert not [a for n, a in P.calls if n == "scene_jump"]
    P.close()


def test_queue_singular_count_en(env):
    """英文只有一首 / 藏了一首：不说「1 songs」「1 more songs」。"""
    s = playing_state()
    s["data"].update(song="n0")
    P = open_page(env, state=s, lang="en", scene_queue={"ok": True, "data": {"songs": _q_songs(2), "current": "n0", "label": "Mix", "kind": "playlist",
                                                                              "loop": False, "tarot": True, "hidden": 1}})
    P.p.wait_for_function("() => document.querySelectorAll('.ms-qr').length === 2")
    assert P.js("() => document.querySelector('.ms-qc').textContent") == "2 songs"
    assert P.js("() => document.querySelector('.ms-qnote').textContent").startswith("1 more song is ")
    P.stub["scene_queue"]["data"].update(songs=_q_songs(3)[2:], current="n2", hidden=2, loop=False)
    s["data"].update(song="n2")
    P.js("() => MUSIC.onCards()")
    P.p.wait_for_function("() => document.querySelectorAll('.ms-qr').length === 1")
    assert P.js("() => document.querySelector('.ms-qc').textContent") == "1 song"
    assert P.js("() => document.querySelector('.ms-qnote').textContent").startswith("2 more songs ")
    P.close()


def test_queue_refetch_same_list_does_not_scroll(env):
    """重取到同一份列表（onCards）：不把列表滚回正在放的那行；行重建 / 在放的行换了才滚。"""
    P, s = _q_page(env, _q_songs(80), cur="n60")
    P.js("() => { document.querySelector('.ms-ql').scrollTop = 0; }")          # 不经过滚轮（不算"用户刚滚过"）
    P.p.wait_for_timeout(300)
    P.js("() => MUSIC.onCards()")
    P.p.wait_for_timeout(800)
    assert P.js("() => document.querySelector('.ms-ql').scrollTop") == 0
    s["data"].update(song="n70")                                             # 在放的行换了：滚过去
    P.p.wait_for_function("() => { const b = document.querySelector('.ms-qr.on'), l = document.querySelector('.ms-ql'); return b && b.dataset.id === 'n70' && l.scrollTop > 0; }")
    P.close()


def test_queue_disabled_current_row_label_and_removed_focus_row(env):
    """在放的行放不了：读屏名字既说正在播放又说不能点播；重建时聚焦的那一行没了：焦点交给在放的行，不掉回 <body>。"""
    songs = _q_songs(6)
    songs[1]["ok"] = False
    P, s = _q_page(env, songs, cur="n1")
    assert P.js("() => document.querySelector('.ms-qr.on').getAttribute('aria-label')") == f"{songs[1]['name']} · {songs[1]['artist']}，正在播放，现在的播放器不能点播"
    P.close()
    songs = _q_songs(10)
    P, s = _q_page(env, songs, cur="n2")
    P.p.focus(".ms-qr[data-id=n8]")
    P.stub["scene_queue"]["data"]["songs"] = songs[:5]                       # 歌单同步少了后半截：聚焦的 n8 没了
    P.js("() => MUSIC.onCards()")
    P.p.wait_for_function("() => document.querySelectorAll('.ms-qr').length === 5")
    assert P.js("() => [document.activeElement.dataset.id, document.activeElement.tabIndex]") == ["n2", 0]
    P.close()


def test_queue_rebuilt_empty_moves_focus_to_pause_button(env):
    """重建后列表一首都不剩、聚焦的那一行也没了：焦点交给暂停键，不掉回 <body>。"""
    songs = _q_songs(6)
    P, s = _q_page(env, songs, cur="n2")
    P.p.focus(".ms-qr[data-id=n4]")
    P.stub["scene_queue"]["data"]["songs"] = []                              # 歌单同步后空了
    P.js("() => MUSIC.onCards()")
    P.p.wait_for_function("() => !document.querySelector('.ms-qr')")
    assert P.js("() => document.activeElement.classList.contains('ms-pp')"), P.js("() => document.activeElement.outerHTML.slice(0, 120)")
    P.close()


def test_queue_hidden_with_focus_inside_moves_focus_to_pause(env):
    """第六轮 nit：焦点在列表里时整段播放列表藏起来（场景变成不出列表的那种 / 停了）：焦点交给暂停键（停了 = 场景卡），不掉回 <body>。"""
    P, s = _q_page(env, _q_songs(6), cur="n2")
    P.p.focus(".ms-qr[data-id=n4]")
    P.stub["scene_queue"] = {"ok": True, "data": {"songs": [], "current": "", "label": "", "kind": "", "loop": False}}
    P.js("() => MUSIC.onCards()")
    P.p.wait_for_function("() => document.querySelector('#ms-queue').hidden")
    assert P.js("() => document.activeElement.classList.contains('ms-pp')"), P.js("() => document.activeElement.outerHTML.slice(0, 120)")
    P.close()
    P, s = _q_page(env, _q_songs(6), cur="n2")
    P.p.focus(".ms-qr[data-id=n4]")
    s["data"].update(playing="", song="", track="")                         # 停了：主角条收起（inert），焦点交给场景卡
    P.p.wait_for_function("() => document.querySelector('#mstrip').inert")
    assert P.js("() => document.activeElement && document.activeElement !== document.body && !document.querySelector('#mstrip').contains(document.activeElement)")
    P.close()


LONG_JA = "夜に駆ける・群青・アイドル・祝福・怪物・ハルジオン・たぶん・もう少しだけ・三原色・ツバメ・優しい彗星・セブンティーン・あの夢をなぞって"
LONG_JA2 = "残響散歌・紅蓮華・炎・朝が来る・明け星・白銀・逆光・新時代・ウタカタララバイ・私は最強・風のゆくえ・世界のつづき・トットムジカ"


def _title_lines(P, sel):
    return P.js("""s => { const t = document.querySelector(s); if (!t) return null; const lh = parseFloat(getComputedStyle(t).lineHeight);
        return Math.round(t.getBoundingClientRect().height / lh * 100) / 100; }""", sel)


@pytest.mark.parametrize("w, h", [(1280, 800), (1100, 720)])
def test_long_title_clamped_two_lines_queue_keeps_room(env, w, h):
    """PM 第六轮：超长日文歌名最多两行（省略号），播放列表的可见高度仍 ≥ 168px；同场景换歌的歌名交接（旧歌名 ghost 退、新歌名揭开）期间也不超过两行。"""
    assert len(LONG_JA) >= 60
    P, s = _q_page(env, _q_songs(20), cur="n3", w=w, h=h, track=LONG_JA, dur=261)
    st = P.js("""() => { const t = document.querySelector('.ms-title'), l = document.querySelector('.ms-ql');
        return {txt: t.textContent, full: t.title, clipped: t.scrollHeight > t.clientHeight + 1, ql: l.clientHeight}; }""")
    assert st["txt"] == LONG_JA and st["full"] == LONG_JA and st["clipped"], st
    assert _title_lines(P, ".ms-title") <= 2.01
    assert st["ql"] >= 168, st
    s["data"].update(track=LONG_JA2)                                          # 同一场景换歌：歌名交接
    P.p.wait_for_function("() => document.querySelector('.ms-ghost')")
    P.p.wait_for_timeout(100)
    assert P.js("() => document.querySelector('.ms-title').textContent") == LONG_JA2
    assert _title_lines(P, ".ms-ghost") <= 2.01 and _title_lines(P, ".ms-title") <= 2.01
    assert P.js("() => document.querySelector('.ms-ql').clientHeight") >= 168
    P.p.wait_for_function("() => !document.querySelector('.ms-ghost')")       # 交接走完：ghost 清掉，揭开的裁切归零
    assert P.js("() => getComputedStyle(document.querySelector('.ms-title')).clipPath") in ("none", "inset(0px)")
    assert _title_lines(P, ".ms-title") <= 2.01 and P.js("() => document.querySelector('.ms-ql').clientHeight") >= 168
    P.close()


@pytest.mark.parametrize("scene", ["lobby", "rift"])
def test_queue_current_row_uses_scene_colour(env, scene):
    """PM 第六轮：正在放的行（左边针脚 / 音柱 / 薄纱）用当前场景色——和右栏「正在播放」菱形同一个颜色，不是 --gwen；蓝白浅底往深字色压（≥ 3:1）。"""
    s = playing_state(scene=scene)
    s["data"].update(song="n1")
    P = open_page(env, state=s, scene_queue={"ok": True, "data": {"songs": _q_songs(6), "current": "n1", "label": "Mix", "kind": "playlist", "loop": False}})
    P.p.wait_for_function("() => document.querySelector('.ms-qr.on')")
    col = """() => { const on = document.querySelector('.ms-qr.on'), cs = getComputedStyle(on);
        return {bar: getComputedStyle(on, '::before').backgroundColor, eq: getComputedStyle(on.querySelector('.ms-qeq i')).backgroundColor,
                dia: getComputedStyle(document.querySelector('.ms-dia')).backgroundColor, bg: cs.backgroundColor,
                gwen: getComputedStyle(document.documentElement).getPropertyValue('--gwen').trim()}; }"""
    c = P.js(col)
    assert c["bar"] == c["eq"] == c["dia"], c
    assert c["bg"] not in ("rgba(0, 0, 0, 0)", "transparent"), c
    P.js("() => document.documentElement.setAttribute('data-theme', 'blue-white')")
    c2 = P.js(col)
    assert c2["bar"] == c2["eq"] and c2["bar"] != c2["dia"], c2                # 浅底：压深过的场景色
    P.close()
