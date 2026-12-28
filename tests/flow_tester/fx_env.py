"""flow simplify（CONTRACT §3）的界面桩：在 tests/ui/test_shell 的页面（真实 index.html + 夹具接口）上，
按契约 §2 的格式补 settings_patch / discord_* / relay_* / clip_peek / pl_* 的桩。不是测试文件。"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ui"))
sys.path.insert(0, os.path.join(HERE, ".."))
import sw_env as E  # noqa: E402,F401
import test_shell as TS  # noqa: E402

OFFICIAL = "https://seamstress-relay.example.workers.dev"
GUILDS = [{"id": "g1", "name": "Friday Squad", "channels": [{"id": "c1", "name": "post-game"}, {"id": "c2", "name": "general"},
                                                            {"id": "c3", "name": "clips"}]},
          {"id": "g2", "name": "Rift Tailors", "channels": [{"id": "c9", "name": "reports"}]}]
SONGS = {"s1": {"id": "s1", "name": "Legends Never Die", "artist": "Against The Current", "dur": 234},
         "s2": {"id": "s2", "name": "RISE", "artist": "The Glitch Mob, Mako, The Word Alive", "dur": 192},
         "s3": {"id": "s3", "name": "Warriors", "artist": "Imagine Dragons", "dur": 170},
         "s4": {"id": "s4", "name": "Phoenix (Worlds 2019 Orchestral Version With An Unusually Long Title)", "artist": "Cailin Russo, Chrissy Costanza", "dur": 236}}


def ok(d):
    return {"ok": True, "data": d}


def page(env, w=1440, h=900, lang="zh", official=True, general=None, clip=None, **stub):
    state = {"poll": 0, "clip": list(clip or []), "lib": {"songs": dict(SONGS), "playlists": {}, "scenes": {}}}

    def patch(a):
        path, value = a["path"].split("."), a["value"]
        o = P.S
        for k in path[:-1]:
            o = o.setdefault(k, {})
        o[path[-1]] = value
        return ok(P.S)

    def poll(a):
        state["poll"] += 1
        if state["poll"] < 3:
            return ok({"pending": True})
        return ok({"ok": True, "key": "k" * 64, "guild_id": "g1", "guild_name": "Friday Squad", "channels": GUILDS[0]["channels"]})

    def clip_peek(a):
        return ok(state["clip"].pop(0) if state["clip"] else {"kind": None, "value": ""})

    def pl_create(a):
        pid = "p%d" % (len(state["lib"]["playlists"]) + 1)
        p = {"id": pid, "name": a.get("name"), "kind": "custom", "songs": a.get("songs") or []}
        state["lib"]["playlists"][pid] = p
        if a.get("scene"):
            state["lib"]["scenes"][a["scene"]] = {"type": "playlist", "ref": pid}
        return ok(p)

    st = {"settings_patch": patch,
          # 2.2 fix B1：start 只回 verifier（链接里的 state 由后端算）；发给管理员用 discord_official_link
          "discord_official_start": ok({"ok": True, "verifier": "a" * 64}),
          "discord_official_link": lambda a: (state.__setitem__("pend", {"ok": True, "pending": True, "verifier": "b" * 64,
                                                                          "t0": int(__import__("time").time() * 1000)}),
                                              ok({"ok": True, "verifier": "b" * 64, "url": OFFICIAL + "/discord/official/start?state=" + "c" * 32}))[1],
          "discord_official_code": lambda a: (state.__setitem__("pend", {"ok": True, "pending": True, "verifier": "d" * 64,
                                                                          "t0": int(__import__("time").time() * 1000)}),
                                              ok({"ok": True, "verifier": "d" * 64, "code": "e" * 32}))[1],
          "discord_official_unlink": ok({"ok": True, "revoked": True}),
          "discord_official_poll": poll,
          # 2.2 fix R2-S4：等管理员的待办存在后端
          "discord_official_pending": lambda a: ok(dict(state.get("pend") or {"ok": True, "pending": False})),
          "discord_official_pending_drop": lambda a: (state.pop("pend", None), ok({"ok": True}))[1],
          "discord_official_channels": ok({"ok": True, "guild_name": "Friday Squad", "channels": GUILDS[0]["channels"]}),
          "discord_setup": ok({"ok": True, "app_id": "1234567890", "bot_name": "Gwen's Needle", "endpoint_set": True, "guilds": GUILDS}),
          "discord_bot_links": ok({"invite": "https://discord.com/oauth2/authorize?client_id=1234567890&scope=bot&permissions=52224",
                                   "invite_voice": "https://discord.com/oauth2/authorize?client_id=1234567890&scope=bot&permissions=3197952"}),
          "discord_bot_test": ok({"ok": True, "error": ""}),
          "relay_check": ok(True), "relay_open": ok(True), "relay_deploy": ok({"started": True}),
          "relay_state": ok({"active": False, "url": "https://seamstress-relay.george.workers.dev"}),
          "clip_peek": clip_peek,
          "library": lambda a: ok(state["lib"]),
          "pl_suggest_name": lambda a: ok(("小龙歌单" if lang == "zh" else "Dragon mix") if a.get("scene") == "dragon" else None),
          "pl_create": pl_create, "scene_set": ok({}), "lib_add_song": lambda a: ok(a),
          "search": ok([{"type": "song", "id": "n1", "name": "Awaken", "sub": "League of Legends", "artist": "League of Legends", "duration": 201},
                        {"type": "song", "id": "s3", "name": "Warriors", "sub": "Imagine Dragons", "artist": "Imagine Dragons", "duration": 170},
                        {"type": "song", "id": "n2", "name": "Take Over", "sub": "Jeremy McKinnon, MAX, Henry", "artist": "Jeremy McKinnon", "duration": 194}]),
          "voice_status": ok({"on": False, "ready": False, "missing": ["token"], "deps": {}, "voices": [], "voice": None, "lang": "zh",
                              "invite_perms": 3197952, "last": {}, "running": False}),
          "fame_cloud_view": ok({"enabled": True, "status": "ok", "code": ""}),
          "state": ok({"seq": 0, "logs": []})}
    st.update(stub)
    def init(S):
        # 打开页面之前就设好（12-28 查明）：原来页面打开后才补 official_relay / relay_mode，页面先读到的设置里没有官方中转，
        # 「官方中转上线了」这一问被跳过、也没记成问过；点「加入」落盘的回包把 official_relay 带回来，下一次状态轮询就弹这一问，
        # 约 6ms 后顶掉「已加入」（test_clipboard_relay_offers_join_and_patches 并行加压约 40 次红 3 次）。
        S["official_relay"] = OFFICIAL if official else ""
        S["general"].update({"relay_mode": "official", "party_sync": True, "discord_mode": "webhook", "discord_hooks": [], "discord_report": True})
        S["general"].update(general or {})
    P = TS.page(env, w=w, h=h, lang=lang, init=init, **st)
    P.state = state
    return P
