"""云端机器人 · 审查第 2 轮（CLOUDBOT-REVIEW-2）的修复。

N1 unavailable 的服务器不重建 + on_guild_available；N2 "结束前 10 分钟"从最后一次确认还在打算起、进行中对局不清 last_channel；
N3 老安装的迁移（启动时报错、install.sh 清 safe.directory、README）；R4 属组 / 其他人可写也拒绝；R5 重连后 left_at 用最后一次看到
在语音的时刻；R6 scan_guild 没有 activity 不喂；R7 README 说明跨服务器两边各一份。中转那一侧（R1 / R2 / R3）在
tests/relay_cloud_test.mjs 里（test_relay_cloud.py 调起）。"""
import asyncio
import logging
import os
import subprocess
import sys
import time
import types

import pytest

POSIX_ONLY = pytest.mark.skipif(os.name != "posix", reason="Linux 服务器上的部署脚本 / 权限检查：需要 POSIX bash 和 os.geteuid，Windows runner 上不适用")

from cloudbot import main as M, presence as PR

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import test_cloudbot_main as TM  # noqa: E402
from test_cloudbot_review1 import G, A, B, VC1, LA, LB, LOL, UNK, cur, match, drive, in_voice, rich  # noqa: E402


def _bot(table=None, **cfg):
    links = TM.FakeLinks(table or {G: {A: LA, B: LB}})
    return M.CloudBot(TM.cfg(**cfg), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=links)


def _guild(members_in_vc, all_members=None, unavailable=False):
    all_members = all_members or {}
    return types.SimpleNamespace(id=int(G), unavailable=unavailable,
                                 voice_channels=[] if unavailable else [types.SimpleNamespace(id=int(VC1), members=members_in_vc)],
                                 stage_channels=[], get_member=lambda uid: all_members.get(uid))


# ======================================================================= N1
def test_n1_unavailable_guild_is_not_treated_as_everyone_leaving():
    """审查的复现（/tmp/cbqa2/s5_unavailable_guild.py）：READY 里的空壳服务器 → 以前 channel=''、eligible=False。"""
    bot = _bot({G: {A: LA}})
    now = time.monotonic()
    bot.machine.voice(G, A, VC1, LA, now)
    bot.machine.presence(G, A, LOL, LA, now)
    asyncio.run(bot.scan_guild(_guild([], unavailable=True)))
    m = bot.machine.members[(G, A)]
    assert m.channel == VC1 and m.eligible() and m.left_at is None


def test_n1_guild_available_rebuilds_the_guild():
    bot = _bot()
    assert hasattr(bot.client, "on_guild_available") and hasattr(bot.client, "on_guild_unavailable")
    now = time.monotonic()
    for u, l in ((A, LA), (B, LB)):
        bot.machine.voice(G, u, VC1, l, now)
        bot.machine.presence(G, u, LOL, l, now)
    asyncio.run(bot.client.on_guild_unavailable(types.SimpleNamespace(id=int(G))))
    lost = bot.unavailable_at[G]
    ma = types.SimpleNamespace(id=int(A), bot=False, activities=[TM.LOL])
    asyncio.run(bot.client.on_guild_available(_guild([ma])))       # 恢复了：A 还在，B 在故障期间走了
    sa, sb = bot.machine.members[(G, A)], bot.machine.members[(G, B)]
    assert sa.channel == VC1 and sb.channel == "" and sb.last_channel == VC1
    assert sb.left_at <= lost + 1e-6                               # R5：离开时刻 ≤ 服务器变 unavailable 的时刻（不是恢复的时刻）
    assert G not in bot.unavailable_at


def test_n1_on_ready_skips_unavailable_guilds(monkeypatch):
    bot = _bot({G: {A: LA}})
    now = time.monotonic()
    bot.machine.voice(G, A, VC1, LA, now)
    bot.machine.presence(G, A, LOL, LA, now)
    bot.client.guilds = [_guild([], unavailable=True)]
    monkeypatch.setattr(bot, "tick_loop", lambda: asyncio.sleep(0))
    asyncio.run(bot.client.on_ready())
    assert bot.machine.members[(G, A)].eligible()


# ======================================================================= N2
def test_n2_window_counts_back_from_the_last_confirmed_alive_moment():
    """审查场景 4：1800 秒结束，1810 秒全员挂断，spectator 1700–2500 秒一直出错 → 以前不发，现在发。"""
    m = PR.Machine()
    in_voice(m, (G, A, VC1, LA))

    def ans(j, t):
        if j.kind == "match":
            return match(7)
        if t >= 1700 and t < 2500:
            return UNK
        return cur(7) if t < 1800 else None
    out = []
    for t in range(0, 4000, 5):
        if t == 1810:
            m.voice(G, A, "", LA, t)
        for j in m.due(t):
            if j.kind == "match":
                r = m.on_match(j, ans(j, t), None, t)
                if r:
                    out.append((t, r))
            else:
                m.on_spectator(j, ans(j, t), t)
    assert len(out) == 1 and out[0][1].channels == {(G, VC1): [A]}
    assert out[0][0] > 2500                                        # 确实是很晚才发现结束的


def test_n2_last_channel_of_a_member_in_a_running_game_is_kept_past_fifteen_minutes():
    m = PR.Machine()
    in_voice(m, (G, A, VC1, LA))
    m.on_spectator(m.due(0)[0], cur(7), 0)
    m.voice(G, A, "", LA, 100)                                     # 对局中离开语音
    for t in range(100, 100 + 20 * 60, 30):
        for j in m.due(t):
            m.on_spectator(j, UNK, t)                              # Riot 一直出错
    a = m.members[(G, A)]
    assert a.last_channel == VC1 and a.left_at == 100 and a.game is not None
    # 对局结束（判定完）以后才按 15 分钟清掉
    g = m.games[a.game]
    m._end(g, 1400)
    m.due(1405)
    assert a.last_channel == "" and a.left_at is None


def test_n2_rich_mode_still_counts_back_from_the_end():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("In Game"), LA, 0)
    m.voice(G, A, "", LA, 1000)
    m.presence(G, A, rich("In Lobby"), LA, 1700)                   # 结束前 11 分钟多就离开了 → 不发
    assert not m.games


# ======================================================================= R5 / R6
def test_r5_reconnect_uses_the_moment_we_went_blind():
    bot = _bot()
    t0 = time.monotonic()
    for u, l in ((A, LA), (B, LB)):
        bot.machine.voice(G, u, VC1, l, t0)
        bot.machine.presence(G, u, LOL, l, t0)
    asyncio.run(bot.client.on_disconnect())
    blind = bot.disconnected_at
    ma = types.SimpleNamespace(id=int(A), bot=False, activities=[TM.LOL])
    asyncio.run(bot.scan_guild(_guild([ma])))
    sb = bot.machine.members[(G, B)]
    assert sb.channel == "" and t0 <= sb.left_at <= blind + 1e-6


def test_r5_machine_left_at_falls_back_to_last_seen_in_voice():
    m = PR.Machine()
    in_voice(m, (G, A, VC1, LA), t=10)
    m.presence(G, A, LOL, LA, 50)                                  # 50 秒时还收到他的在线状态（人在语音里）
    m.left_voice_except(G, set(), 900)
    a = m.members[(G, A)]
    assert a.left_at == 50 and a.last_channel == VC1
    in_voice(m, (G, B, VC1, LB), t=60)
    m.left_voice_except(G, set(), 900, blind_since=300)
    assert m.members[(G, B)].left_at == 300


def test_r6_scan_guild_does_not_feed_empty_activities():
    bot = _bot(MEMBERS_INTENT="0")
    now = time.monotonic()
    for u, l in ((A, LA), (B, LB)):
        bot.machine.voice(G, u, VC1, l, now)
        bot.machine.presence(G, u, rich("In Game"), l, now)
    games = dict(bot.machine.games)
    assert games
    ma = types.SimpleNamespace(id=int(A), bot=False, activities=[])           # 成员缓存里没有在线状态
    mb = types.SimpleNamespace(id=int(B), bot=False, activities=[])
    asyncio.run(bot.scan_guild(_guild([ma], {int(A): ma, int(B): mb})))
    assert all(g.ended is None for g in bot.machine.games.values()) and set(bot.machine.games) == set(games)
    assert bot.machine.members[(G, A)].rich == "ingame" and bot.machine.members[(G, B)].rich == "ingame"


# ======================================================================= N3 / R4 / R7
@POSIX_ONLY
def test_n3_startup_logs_an_error_when_the_code_dir_is_writable(monkeypatch, tmp_path, caplog):
    (tmp_path / "cloudbot").mkdir()
    (tmp_path / "cloudbot" / "update.sh").write_text("#!/bin/sh\n")
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    real_lstat = os.lstat
    monkeypatch.setattr(os, "lstat", lambda p: types.SimpleNamespace(st_uid=0, st_mode=real_lstat(p).st_mode))
    monkeypatch.setattr(os, "access", lambda p, mode: str(p) == str(tmp_path))
    assert "可以被服务用户写入" in M.code_dir_problem(str(tmp_path))
    monkeypatch.setattr(os, "access", lambda p, mode: False)
    assert M.code_dir_problem(str(tmp_path)) == ""
    monkeypatch.setattr(os, "lstat", lambda p: types.SimpleNamespace(st_uid=999, st_mode=real_lstat(p).st_mode))
    assert "不归 root" in M.code_dir_problem(str(tmp_path))
    # main() 启动时打 log.error，然后照常跑
    monkeypatch.undo()
    monkeypatch.setattr(M, "code_dir_problem", lambda root=None: "/opt/seamstress 不归 root")
    bad_cfg = TM.cfg(DISCORD_TOKEN="")
    monkeypatch.setattr(M.config_mod, "load", lambda: bad_cfg)
    monkeypatch.setattr(M, "scrub_env", lambda: None)
    monkeypatch.setattr(M, "setup_logging", lambda lvl: None)
    caplog.set_level(logging.INFO, logger="cloudbot")
    assert M.main() == 2                                           # 缺设置提前退出；那条 error 已经打了
    errs = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert any("代码目录可被服务用户写入" in e and "不要运行本地的 update.sh" in e for e in errs)


def _read(name):
    return open(os.path.join(ROOT, "cloudbot", name), encoding="utf-8").read()


@POSIX_ONLY
def test_n3_install_removes_only_our_old_safe_directory(tmp_path):
    ins = _read("install.sh")
    line = next(x.strip() for x in ins.splitlines() if "--unset-all safe.directory" in x)
    assert "--file /root/.gitconfig" in line and "'^/opt/seamstress/?$'" in line
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[safe]\n\tdirectory = /opt/seamstress\n\tdirectory = /srv/mine\n\tdirectory = /opt/seamstress\n"
                   "\tdirectory = /opt/seamstress-other\n[user]\n\tname = x\n")
    r = subprocess.run(["bash", "-c", line.replace("/root/.gitconfig", str(cfg))], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    out = subprocess.run(["git", "config", "--file", str(cfg), "--get-all", "safe.directory"], capture_output=True, text=True).stdout
    assert out.split() == ["/srv/mine", "/opt/seamstress-other"]
    # 没有这一条 / 文件里没有 [safe]：也不出错
    r = subprocess.run(["bash", "-c", "set -euo pipefail; " + line.replace("/root/.gitconfig", str(cfg))], capture_output=True, text=True)
    assert r.returncode == 0


FIND = '\\( ! -user root -o \\( ! -type l -perm /0022 \\) \\)'


@POSIX_ONLY
@pytest.mark.parametrize("name", ["install.sh", "update.sh", "register.sh"])
def test_r4_ownership_check_rejects_group_and_world_writable(name, tmp_path):
    src = _read(name)
    assert FIND in src
    if os.geteuid() != 0:
        pytest.skip("needs root to make root-owned files")
    d = tmp_path / "opt"
    (d / ".venv" / "bin").mkdir(parents=True)
    os.symlink("/usr/bin/python3", d / ".venv" / "bin" / "python")       # 符号链接本身永远是 777：不能因为它拒绝
    f = d / "a.py"
    f.write_text("x")
    subprocess.run(["chmod", "-R", "u+rwX,go+rX,go-w", str(d)], check=True)
    chk = lambda: subprocess.run(["bash", "-c", f'find "$1" -xdev {FIND} -print -quit', "_", str(d)],  # noqa: E731
                                 capture_output=True, text=True).stdout.strip()
    assert chk() == ""
    os.chmod(f, 0o664)
    assert chk() == str(f)                                         # 属组可写
    os.chmod(f, 0o646)
    assert chk() == str(f)                                         # 其他人可写
    os.chmod(f, 0o644)
    os.lchown(d / ".venv" / "bin" / "python", 65534, -1)
    assert chk() == str(d / ".venv" / "bin" / "python")            # 链接不归 root


def test_n3_and_r7_readme():
    rd = _read("README.zh-CN.md")
    assert "db44a06" in rd and "不要运行" in rd and "update.sh" in rd
    head = rd[: rd.index("db44a06") + 200]
    assert "还没有人" in head                                      # 醒目提示在前面，不是只写在修订记录里
    assert "两边各" in rd                                          # R7：跨服务器跳频道两边各一份
