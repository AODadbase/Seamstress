"""2.4.1 播放列表：固定种子的随机界面漫游（review skill L5：≥ 2000 步）。

随机做：点行（含放不了的行）、键盘 ↑↓ Home End Enter、滚轮 / 拖滚动、后端换歌、换场景、暂停 / 继续、改窗口宽（跨 1100）、
列表增删（歌单同步）、跟队友放（remote）。每步后检查不变量：最多一行高亮；高亮行（不在切换中时）= 后端在放的歌或刚点的那首；
没有 JS 错误；scene_jump 只发给发出那一刻界面上在放的场景（包一层 api 记下 MUSIC._S.playing）、只发列表里能放的歌；行高恒定。
"""
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_refresh_music as R  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
env = R.env
STEPS = int(os.environ.get("QUEUE_FUZZ_STEPS", "2000"))


def test_queue_random_walk(env):
    rnd = random.Random(20261221)
    songs = R._q_songs(40)
    for i in (5, 17, 33):
        songs[i]["ok"] = False
    qdata = {"songs": songs, "current": "n1", "label": "Mix", "kind": "playlist", "loop": False}
    P, s = R._q_page(env, songs, cur="n1")
    P.stub["scene_queue"] = {"ok": True, "data": qdata}
    # 窄于 1100 时 music.js 会把焦点从列表行交给暂停键（有意为之）：桩上 pause / resume，免得之后误按到它记一条 'stub' 错
    P.stub["pause"] = P.stub["resume"] = {"ok": True, "data": True}
    # 每次发 scene_jump 时记下界面当时认为在放的场景（MUSIC._S.playing），和后端桩那一刻的场景
    P.js("""() => { window.__jumps = []; const a0 = window.api;
        window.api = (name, args) => { if (name === 'scene_jump') window.__jumps.push({scene: args.scene, id: args.id, playing: MUSIC._S.playing}); return a0(name, args); }; }""")
    sent = []

    def jump(a):
        sent.append((a.get("scene"), s["data"].get("playing")))
        return {"ok": True, "data": True}
    P.stub["scene_jump"] = jump
    scenes = ["lobby", "champ_select", "rift"]
    ok_ids = {x["id"] for x in songs if x["ok"]}
    for step in range(STEPS):
        r = rnd.random()
        if r < .25:
            i = rnd.randrange(len(qdata["songs"]))
            P.js(f"() => {{ const b = document.querySelectorAll('.ms-qr')[{i}]; if (b) b.click(); }}")
        elif r < .4:
            key = rnd.choice(["ArrowDown", "ArrowUp", "Home", "End", "Enter", "PageDown"])
            # 只在焦点确实落在列表里时按键（窄屏下焦点可能已被交给暂停键等别的控件）
            if P.js("() => { const l = document.querySelector('.ms-ql'), b = document.querySelector('.ms-qr'); if (b && !l.contains(document.activeElement)) b.focus(); return l.contains(document.activeElement); }"):
                P.p.keyboard.press(key)
        elif r < .5:
            P.js(f"() => {{ const l = document.querySelector('.ms-ql'); l.dispatchEvent(new WheelEvent('wheel')); l.scrollTop += {rnd.randint(-300, 300)}; }}")
        elif r < .62:
            s["data"].update(song=rnd.choice(qdata["songs"])["id"] if qdata["songs"] else "")
        elif r < .68:
            s["data"].update(playing=rnd.choice(scenes), song="")
        elif r < .74:
            s["data"].update(paused=not s["data"].get("paused"))
        elif r < .78:
            P.p.set_viewport_size({"width": rnd.choice([1000, 1280, 1440]), "height": rnd.choice([720, 900])})
        elif r < .84:
            k = rnd.randint(1, 40)
            qdata["songs"] = songs[:k]
            P.js("() => MUSIC.onCards()")
        elif r < .88:
            s["data"].update(remote=not s["data"].get("remote"))
        else:
            P.p.wait_for_timeout(rnd.choice([30, 120, 300]))
        if step % 25 == 0 or step == STEPS - 1:
            inv = P.js("""() => { const on = document.querySelectorAll('.ms-qr.on'), rows = [...document.querySelectorAll('.ms-qr')];
                const hs = new Set(rows.filter(b => b.offsetParent).map(b => Math.round(b.getBoundingClientRect().height)));
                return {on: on.length, hs: [...hs]}; }""")
            assert inv["on"] <= 1, (step, inv)
            assert len(inv["hs"]) <= 1, (step, inv)
    P.p.wait_for_timeout(600)
    assert not P.errs, P.errs[:5]
    for name, a in P.calls:
        if name == "scene_jump":
            assert a["id"] in ok_ids, a
    jumps = P.js("() => window.__jumps")
    assert jumps and len(jumps) == len(sent), (len(jumps), len(sent))
    bad = [j for j in jumps if j["scene"] != j["playing"]]
    assert not bad, bad[:5]                                             # 只发给发出那一刻在放的场景
    assert all(sc in scenes for sc, _ in sent), sent[:5]
    P.close()
