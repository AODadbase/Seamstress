"""云端机器人入口（cloudbot/main.py）：隐私（没绑定的人的事件直接丢掉、不写日志）、调度一轮（假 Riot）、发战报（假中转）、
用常驻连接念语音（voice.play_in，假 discord）、绑定表缓存（links.py）、斜杠命令定义（register_commands.py）。不连 Discord / Riot。"""
import asyncio
import json
import logging
import os
import re
import sys
import time
import types

import pytest

from cloudbot import config as C, links as L, main as M, presence as PR, register_commands as RC

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
FIX = json.load(open(os.path.join(ROOT, "tests", "fixtures", "match_v5_sample.json"), encoding="utf-8"))
G, A, B = 111111111111111111, 300000000000000001, 300000000000000002
VC = 400000000000000001
PA = FIX["match"]["info"]["participants"][0]["puuid"]


class FakeClient:
    def __init__(self, intents=None, **kw):
        self.intents, self.kw = intents, kw
        self.user = types.SimpleNamespace(id=999)
        self.guilds = []

    def event(self, fn):
        setattr(self, fn.__name__, fn)
        return fn


def fake_lib():
    class Intents(types.SimpleNamespace):
        @classmethod
        def none(cls):
            return cls()
    return types.SimpleNamespace(Intents=Intents, Client=FakeClient)


class FakeLinks:
    def __init__(self, table):
        self.table, self.asked = table, []

    def peek(self, guild):
        self.asked.append(str(guild))
        return self.table.get(str(guild), {})

    def get(self, guild):
        return self.peek(guild)


class FakeRiot:
    def __init__(self):
        self.calls = []
        self.game = None
        self.match_ok = True

    def active_game(self, puuid, platform):
        self.calls.append(("spectator", puuid, platform))
        return self.game

    def match(self, mid, platform):
        self.calls.append(("match", mid, platform))
        return FIX["match"] if self.match_ok else None

    def timeline(self, mid, platform):
        self.calls.append(("timeline", mid, platform))
        return FIX["timeline"]

    def last_match_id(self, puuid, platform, start):
        self.calls.append(("ids", puuid, platform))
        return "NA1_5300000001"


def cfg(**kw):
    env = {"DISCORD_TOKEN": "t" * 30, "RELAY_URL": "https://relay.example.workers.dev", "CLOUD_SECRET": "s3", "RIOT_API_KEY": "RGAPI-x",
           "VOICE": "0"}
    env.update(kw)
    return C.load(env)


def member(uid, acts=(), bot=False):
    return types.SimpleNamespace(id=uid, bot=bot, guild=types.SimpleNamespace(id=G), activities=list(acts))


LOL = types.SimpleNamespace(name="League of Legends", type=types.SimpleNamespace(value=0), state=None, details=None,
                            application_id=None, timestamps={})


def make_bot(links=None, riot=None, poster=None):
    posted = []
    bot = M.CloudBot(cfg(), lib=fake_lib(), riot=riot or FakeRiot(),
                     links=links or FakeLinks({str(G): {str(A): {"riot_id": "Sona#NA1", "puuid": PA, "region": "na1"}}}),
                     poster=poster or (lambda rep, ch, gid="": posted.append((rep.game_id, ch)) or True))
    return bot, posted


def test_intents_and_privileged_flags():
    bot, _ = make_bot()
    it = bot.client.intents
    assert it.guilds and it.voice_states and it.presences and it.members
    off = M.CloudBot(cfg(MEMBERS_INTENT="0"), lib=fake_lib(), riot=FakeRiot(), links=FakeLinks({}))
    assert off.client.intents.members is False and off.client.kw["chunk_guilds_at_startup"] is False


def test_unlinked_users_are_dropped_without_logging(caplog):
    bot, _ = make_bot()
    caplog.set_level(logging.DEBUG)
    stranger = member(B, [LOL])
    asyncio.run(bot.client.on_presence_update(stranger, stranger))
    asyncio.run(bot.client.on_voice_state_update(stranger, None, types.SimpleNamespace(channel=types.SimpleNamespace(id=VC))))
    assert bot.machine.members == {}
    assert not [r for r in caplog.records if str(B) in r.getMessage()]
    # 机器人自己的事件也不看
    asyncio.run(bot.client.on_presence_update(member(A, [LOL], bot=True), member(A, [LOL], bot=True)))
    assert bot.machine.members == {}


def test_full_cycle_with_fake_riot_and_relay():
    riot = FakeRiot()
    bot, posted = make_bot(riot=riot)

    async def go():
        me = member(A, [LOL])
        await bot.client.on_voice_state_update(me, None, types.SimpleNamespace(channel=types.SimpleNamespace(id=VC)))
        assert bot.machine.members[(str(G), str(A))].eligible()
        t = time.monotonic() + 10_000.0                    # 事件用的是 time.monotonic()（机器开机久了会大于 10000）
        assert await bot.tick(t) == [] and riot.calls == [("spectator", PA, "na1")]
        riot.game = {"gameId": 5300000001, "platformId": "NA1", "participants": [{"puuid": PA}]}
        await bot.tick(t + PR.SLOW_S)
        assert len(riot.calls) == 2
        riot.game = None
        await bot.tick(t + PR.SLOW_S + PR.FAST_S)          # 查不到了 = 结束
        ready = await bot.tick(t + PR.SLOW_S + 2 * PR.FAST_S)
        assert [c[0] for c in riot.calls[-2:]] == ["match", "timeline"] and riot.calls[-2][1] == "NA1_5300000001"
        assert len(ready) == 1
        for _ in range(200):
            if posted:
                break
            await asyncio.sleep(0.05)
    asyncio.run(go())
    assert posted == [(5300000001, str(VC))]


def test_post_uses_the_relay_with_the_official_bot_and_dedup(monkeypatch):
    from cloudbot import adapter
    from seamstress import discord_bot as D
    seen = {}

    def fake_post_info(g, data, timeout=20, session=None, players=None):
        seen.update(g=g, data=data)
        return True, "", {"key": "k" * 24, "message_id": "5" * 18, "v": 5, "late": False}
    monkeypatch.setattr(D, "post_info", fake_post_info)
    bot = M.CloudBot(cfg(), lib=fake_lib(), riot=FakeRiot(), links=FakeLinks({}))
    rep = adapter.build_report(FIX["match"], FIX["timeline"], [PA])
    assert bot._post(rep, str(VC)) == M.POSTED
    assert seen["data"]["match_id"] == "5300000001" and seen["data"]["channel_id"] == str(VC)
    assert D.auth_header(seen["g"]) == "Bot " + "t" * 30
    monkeypatch.setattr(D, "post_info", lambda *a, **k: (True, "duplicate", {}))
    assert bot._post(rep, str(VC)) == ""


def test_speak_reuses_the_gateway_connection():
    import test_r212_voice as RV
    from cloudbot import adapter
    from seamstress import tts, voice as V
    lib = RV.make_lib()
    ch = RV.FakeChannel(lib, VC)
    guild = RV.FakeGuild({A: ch})
    guild.id = G
    ch.members = [types.SimpleNamespace(bot=False)]
    guild.get_channel = lambda cid: ch if cid == VC else None
    bot = M.CloudBot(cfg(VOICE="1", VOICE_CLEAR_ONLY="0"), lib=fake_lib(), riot=FakeRiot(), links=FakeLinks({}))
    bot.lib = lib
    bot.client.get_guild = lambda gid: guild if gid == G else None
    rep = adapter.build_report(FIX["match"], FIX["timeline"], [PA])
    clip = tts.Clip(pcm=b"\0" * 3840, seconds=0.05, voice=tts.Voice("x", "x", "en-US", "fake"), text="hi")
    orig = V.cloud_clip
    claims, settled = [], []
    import seamstress.discord_bot as D
    orig_claim = D.voice_claim
    V.cloud_clip = lambda g, r, u: ({"text": "hi", "skip": ""}, clip, settled.append)
    D.voice_claim = lambda relay, token, ch_id, mid, **kw: claims.append((ch_id, mid, kw.get("guild_id"))) or True
    try:
        code = asyncio.run(bot.speak(rep, G, VC))
    finally:
        V.cloud_clip, D.voice_claim = orig, orig_claim
    assert code == "ok" and settled == ["ok"]
    assert [e[0] for e in lib.log] == ["join", "play", "leave"]       # 没有新开网关（没有 client / login）
    assert claims == [(str(VC), "5300000001", str(G))]


def test_classic_clip_uses_the_system_voice():
    import test_r212_voice as RV
    from cloudbot import adapter
    from seamstress import voice as V
    rep = adapter.build_report(FIX["match"], FIX["timeline"], [PA])
    script, clip = V.classic_clip(cfg(VOICE="1").report_settings(str(VC)), rep, engine=RV.FakeEngine())
    assert script["text"] and clip is not None and clip.seconds > 0
    s2, c2 = V.classic_clip({}, rep, engine=RV.FakeEngine(vs=[]))
    assert c2 is None and s2["skip"] == "no_voice"


def test_link_cache_ttl_and_stale_on_error():
    class S:
        def __init__(self):
            self.n, self.fail = 0, False

        def get(self, url, params=None, timeout=None, headers=None):
            self.n += 1
            assert url == "https://relay.example.workers.dev/cloud/links" and headers == {"Authorization": "Bearer s3"}
            if self.fail:
                raise L.requests.ConnectionError("down")
            return types.SimpleNamespace(status_code=200, json=lambda: {"ok": True, "links": [
                {"user_id": str(A), "riot_id": "Sona#NA1", "puuid": PA, "region": "na1", "via": "oauth"},
                {"user_id": "bad", "puuid": "x"}]})
    now = [0.0]
    s = S()
    lc = L.LinkCache("https://relay.example.workers.dev/", "s3", session=s, clock=lambda: now[0])
    assert lc.peek(G) is None
    assert set(lc.get(G)) == {str(A)} and lc.user(G, A)["puuid"] == PA
    lc.get(G)
    assert s.n == 1                                     # 60 秒内用缓存（建议 5：/解绑 最多 1 分钟生效）
    assert L.TTL_S == 60.0
    now[0] = 61
    s.fail = True
    assert set(lc.get(G)) == {str(A)} and s.n == 2       # 中转连不上：继续用旧表
    assert lc.get(G) and s.n == 2                        # 1 分钟后再试
    now[0] = 122
    lc.get(G)
    assert s.n == 3


def test_slash_command_definitions():
    cmds = RC.commands()
    names = [c["name"] for c in cmds]
    assert names == ["link", "绑定", "unlink", "解绑", "connect", "连接软件", "recent", "最近对战", "download", "下载", "voice", "语音",
                     "nickname", "代称"]
    name_re = re.compile(r"^[-_\w]{1,32}$", re.U)
    for c in cmds:
        assert name_re.match(c["name"]) and 1 <= len(c["description"]) <= 100
        assert c["contexts"] == [0]
        for loc in (c.get("description_localizations") or {}).values():
            assert len(loc) <= 100
        for o in c.get("options") or []:
            assert name_re.match(o["name"]) and len(o["description"]) <= 100
            if c["name"] in ("voice", "语音"):
                assert o["required"] is (o["name"] == "action")           # /语音：只有动作必填
            elif c["name"] in ("nickname", "代称"):                          # /代称：子命令（设置 / 查看 / 关闭 / 试一句），设置里只有词必填
                assert o["type"] == 1 and "required" not in o
                for x in o.get("options") or []:
                    assert name_re.match(x["name"]) and len(x["description"]) <= 100 and x["required"] is (x["name"] == "term")
                    assert all(name_re.match(v) for v in (x.get("name_localizations") or {}).values())
                assert [bool(x["required"]) for x in o.get("options") or []] == sorted([bool(x["required"]) for x in o.get("options") or []], reverse=True)
            elif c["name"] not in ("recent", "最近对战"):
                assert o["required"] is (o["name"] in ("riot_id", "code"))
            else:
                assert o["required"] is (o["name"] == "mode")             # /最近对战：只有模式必填
            for loc in (o.get("description_localizations") or {}).values():
                assert len(loc) <= 100
            assert len(o.get("choices") or []) <= 25
        req = [bool(o.get("required")) for o in c.get("options") or []]
        assert req == sorted(req, reverse=True)                               # 必填的在前面（Discord 要求）
    region = next(o for o in cmds[0]["options"] if o["name"] == "region")
    from cloudbot import riot
    assert {ch["value"] for ch in region["choices"]} == set(riot.PLATFORMS)


def test_register_puts_the_whole_list():
    class S:
        def __init__(self):
            self.put_url = self.body = None

        def get(self, url, headers=None, timeout=None):
            return types.SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"id": "500000000000000001"})

        def put(self, url, headers=None, json=None, timeout=None):
            self.put_url, self.body = url, json
            return types.SimpleNamespace(status_code=200, json=lambda: json, text="")
    s = S()
    RC.register("tok", session=s)
    assert s.put_url == "https://discord.com/api/v10/applications/500000000000000001/commands" and len(s.body) == 14
    RC.register("tok", guild="111111111111111111", session=s)
    assert s.put_url.endswith("/guilds/111111111111111111/commands")


def test_install_scripts_are_safe():
    d = os.path.join(ROOT, "cloudbot")
    ins = open(os.path.join(d, "install.sh"), encoding="utf-8").read()
    assert "chmod 600" in ins and "/etc/seamstress-cloudbot.env" in ins and 'systemctl enable "${SVC}"' in ins
    for pkg in ("ffmpeg", "libopus0", "espeak-ng", "python3-venv"):
        assert pkg in ins
    assert "< /dev/tty" in ins                             # curl | bash 时从终端读密钥
    assert "journalctl -u" in ins
    for f in ("install.sh", "update.sh", "register.sh"):
        assert os.access(os.path.join(d, f), os.X_OK), f
    req = open(os.path.join(d, "requirements.txt"), encoding="utf-8").read()
    lines = [x for x in req.splitlines() if x.strip() and not x.startswith("#")]
    assert any(x.startswith("discord.py") for x in lines) and any(x.startswith("davey") for x in lines)
    assert not any(x.startswith(("pygame", "psutil")) for x in lines)


def test_install_adds_swap_on_small_memory():
    """Google Cloud e2-micro（1 GB）：内存不到 2 GB 且 swap 不够时建 2 GB /swapfile，写 fstab，且在装依赖之前。"""
    d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cloudbot")
    ins = open(os.path.join(d, "install.sh"), encoding="utf-8").read()
    assert "/proc/meminfo" in ins and "/proc/swaps" in ins
    assert "fallocate -l 2G /swapfile" in ins and "mkswap /swapfile" in ins and "swapon /swapfile" in ins
    assert "grep -qE '^/swapfile[[:space:]]' /etc/fstab" in ins
    assert ins.index("mkswap /swapfile") < ins.index('"${APT[@]}" install')


def test_install_waits_for_apt_lock():
    """新开的云主机开机时 unattended-upgrades 占着 apt 锁：先等锁，apt-get 也带 Lock::Timeout。"""
    d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cloudbot")
    ins = open(os.path.join(d, "install.sh"), encoding="utf-8").read()
    assert "DPkg::Lock::Timeout=" in ins and "/var/lib/apt/lists/lock" in ins
    body = ins[ins.index("main() {"):]
    assert "\n  apt-get " not in body and "\n    apt-get " not in body   # 都走 "${APT[@]}"
    assert body.index("wait_apt\n") < body.index('"${APT[@]}" update')


def test_update_sh_auto_update_and_short_sha():
    """2026-12-18：update.sh --enable-auto 装每日 timer（跟 main）；--auto 远端没变就不动；短 SHA 先在 main 里解析成完整的；
    更新后顺手重新注册斜杠命令。"""
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = open(os.path.join(root, "cloudbot", "update.sh"), encoding="utf-8").read()
    for s in ("--enable-auto)", "--disable-auto)", "seamstress-cloudbot-update.timer", "Persistent=true",
              "Environment=SEAMSTRESS_REF=main", "ExecStart=${DIR}/cloudbot/update.sh --auto"):
        assert s in src, s
    assert '[ "$MODE" = "--auto" ] && [ "$NEW" = "$OLD" ]' in src
    assert "^[0-9a-f]{7,39}$" in src and 'rev-parse -q --verify "${REF}^{commit}"' in src
    assert src.index('cloudbot/register.sh"') < src.index('systemctl restart "$SVC"')
    if os.name != "nt":                      # Windows 上的 bash（WSL 启动器）不能直接读 Windows 路径：语法检查只在 POSIX 上做
        r = subprocess.run(["bash", "-n", os.path.join(root, "cloudbot", "update.sh")], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
