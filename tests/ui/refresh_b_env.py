"""UI 刷新 2.2（dev B）浏览器测试 / 联系表共用的假数据：塔罗 78 张 + 四组花色、完整场景表（DESIGN §2 / §3）。不是测试文件。"""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_party_page as T  # noqa: E402

GROUPS = [("client", ["lobby", "matchmaking", "champ_select"]),
          ("rift", ["rift", "first_blood", "dragon", "voidgrubs", "baron"]),
          ("fight", ["pentakill", "last_alive", "ally_wipe", "enemy_wipe"]),
          ("result", ["victory", "defeat"])]
MOMENTS = [{"group": g, "items": [{"id": i, "enabled": True, "local": False, "phase": "", "type": "", "ref": "", "label": "",
                                   "count": 0, "tarot": None} for i in ids]} for g, ids in GROUPS]


def tarot(n=78, assign=None, suits=None):
    cards = [{"card": i} for i in range(min(n, 22))]
    sts = list(range(max(0, (n - 22) // 14))) if suits is None else suits
    for su in sts:
        cards += [{"card": 22 + su * 14 + k} for k in range(14)]
    return {"ok": True, "data": {"playlist": "pl1", "playlist_name": "解说", "playlist_count": 90, "day": "2026-12-16",
                                 "cards": cards, "suits": sts, "assign": dict(assign or {"lobby": 7, "dragon": 13, "rift": 2, "first_blood": 22 + 14 + 9})}}


LIB = {"ok": True, "data": {"songs": {}, "playlists": {"pl1": {"id": "pl1", "name": "解说", "songs": ["s%d" % i for i in range(10)], "kind": "custom"}},
                            "scenes": {}}}


def tarot_stubs(**kw):
    st = T.stubs(tarot=kw.pop("tarot", tarot()), library=LIB, moments={"ok": True, "data": copy.deepcopy(MOMENTS)})
    st.update(kw)
    return st


def open_tarot(browser, port, w=1280, h=800, motion="full", dpr=1, lang="zh", manual=True, dealt=True, **kw):
    """打开塔罗弹窗（默认：今天已经发过牌 → 不放洗牌仪式），冻结时钟。"""
    P = E.Page(browser, port, None, w=w, h=h, motion=motion, lang=lang, stub=tarot_stubs(**kw), dpr=dpr, manual=manual)
    if dealt:
        P.js("() => { for (let i = 0; i < localStorage.length; i++) {} localStorage.setItem('tarot-dealt:2026-12-16:pl1', '1'); }")
    P.js("() => openTarot()")
    P.p.wait_for_function("() => document.querySelector('#tarot.on .tsuits .tsuit')")
    P.p.wait_for_timeout(150)
    # 弹窗本身的入场（CSS 过渡 / 动画，走真实时钟）结束后再量几何：否则盒子还在往上浮，前后两次测量差几像素
    P.p.wait_for_function("() => !document.querySelector('#tarot .box').getAnimations().some(a => a.playState === 'running') && !document.querySelector('#tarot').getAnimations().some(a => a.playState === 'running')")
    return P
