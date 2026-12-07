"""旧针织成就窗口兼容（Amendment 7 / gate P4c 条件 1，PM 硬性条件；P4d 交，P9 随旧字段一起删）：

旧窗口（`ui/index.html` 的 renderHof / renderHofDetail，U4 换成 ach_list 之前）读的每个 `HOF.<键>` 在新安装、
2.0.1 升级、2,000 局三种存档下都存在且不是 null；hall_of_fame 输出里旧窗口会渲染的字段一个 null 都没有
（唯一例外：players[].achievements[].first 为 null = 卡片不可点）；所有非空的旧形状 first 都有 11 个键；
`hidden_total` 是 "?"；recent 里不出现拼不出英雄的成就；hidden[].first.key 不是 puuid；瘦身局的 hof_game → null。"""
import json
import math
import os
import random
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hof_fixtures as F  # noqa: E402

from seamstress import achgen as A  # noqa: E402
from seamstress import postgame  # noqa: E402
from seamstress.app import envelope  # noqa: E402
from seamstress.postgame import LEGACY_FIRST, HallOfFame  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, "seamstress", "ui", "index.html")
OLD_FIRST = set(LEGACY_FIRST) | {"t", "game", "mode", "win", "len"}
# 计分板（renderHofDetail）逐人读的字段
BOARD = ("name", "cid", "k", "d", "a", "dmg", "taken", "heal", "gold", "cs", "title", "hidden", "me", "party", "mvp")
NAMES = {887: "格温", 37: "娑娜", 222: "金克斯", 64: "李青", 86: "盖伦", 901: "Smolder", 1: "安妮"}


LEGACY = {"players", "recent", "ach_found", "ach_total", "party_found", "party_total", "hidden_total", "games", "wins"}


def hof_keys() -> set:
    """U4 起旧窗口删除；#10 的读者 = 针织成就整页（stitchwork.js 的 S.hof / H）与 recap.js 的名字查询（HOFv()）。
    它们读的键都必须在输出里、不是 null；#10 的旧字段（M4 删除）一个都不读（gate U3 → U4 条件 7.1 / 7.3）。"""
    sw = open(os.path.join(os.path.dirname(INDEX), "stitchwork.js"), encoding="utf-8").read()
    rc = open(os.path.join(os.path.dirname(INDEX), "recap.js"), encoding="utf-8").read()
    keys = set(re.findall(r"\bS\.hof\.([A-Za-z_]\w*)", sw)) | set(re.findall(r"\bH\.([A-Za-z_]\w*)", sw))
    keys |= set(re.findall(r"\(HOFv\(\) \|\| \{\}\)\.([A-Za-z_]\w*)", rc))
    assert {"ach", "hidden", "party", "titles"} <= keys                  # 正则确实取到了读点
    assert not (keys & (LEGACY - {"games", "wins"})), keys & LEGACY       # 新页面不读旧字段
    assert "hof_game" not in re.findall(r"api\('(\w+)'", open(INDEX, encoding="utf-8").read())
    assert not re.search(r"\bopenHof\s*\(|id=\"hof\"", open(INDEX, encoding="utf-8").read())   # 旧模态框的调用方已删
    return keys


def nulls(o, path="HOF") -> list:
    """输出里所有 null / NaN 的路径（players[].achievements[].first 为 null 是允许的：卡片不可点）。"""
    out = []
    if isinstance(o, dict):
        for k, v in o.items():
            p = f"{path}.{k}"
            if v is None and not re.fullmatch(r"HOF\.players\[\d+\]\.achievements\[\d+\]\.first", p):
                out.append(p)
            elif isinstance(v, float) and math.isnan(v):
                out.append(p)
            else:
                out += nulls(v, p)
    elif isinstance(o, list):
        for i, v in enumerate(o):
            if v is None or (isinstance(v, float) and math.isnan(v)):
                out.append(f"{path}[{i}]")
            else:
                out += nulls(v, f"{path}[{i}]")
    return out


def check(hof: HallOfFame) -> dict:
    r = envelope(hof.to_json)
    assert r["ok"] is True
    j = r["data"]
    text = json.dumps(j, ensure_ascii=False)
    assert "undefined" not in text and "NaN" not in text
    for k in hof_keys():                                                    # 旧窗口读的每个 HOF.<键>
        assert k in j and j[k] is not None, k
    assert j["hidden_total"] == "?"                                         # B.0.9：不给分母，旧窗口显示 "9 / ?"
    assert not nulls(j), nulls(j)[:5]
    # 旧形状 first：成就卡（players[].achievements）与最近解锁里的成就条目
    for p in j["players"]:
        for a in p["achievements"]:
            assert {"id", "zh", "en", "dzh", "den", "count", "need", "unlocked", "t", "rarity"} <= set(a)
            if a["first"] is not None:
                assert set(a["first"]) == OLD_FIRST and a["unlocked"], a["id"]
    for h in j["recent"]:
        assert {"id", "zh", "en", "rarity", "first"} <= set(h)
        if h["kind"] == "ach":
            assert set(h["first"]) == OLD_FIRST and h["first"]["champion"] and h["first"]["game"]
            assert isinstance(h["count"], int) and isinstance(h["need"], int) and h["owner"]
        elif h["kind"] == "party":
            assert h["first"]["members"] and all(OLD_FIRST <= set(m) for m in h["first"]["members"])
        else:
            assert OLD_FIRST <= set(h["first"]) and h["first"]["champion"]
    for h in j["hidden"]:                                                   # 只返回已触发的；key 是 pid 不是 puuid
        assert h["unlocked"] and OLD_FIRST <= set(h["first"])
        assert not str(h["first"].get("key", "")).startswith("pu-")
    for h in j["party"]:
        if h["unlocked"]:
            assert all(OLD_FIRST <= set(m) for m in h["first"]["members"])
    # 旧窗口点开详情会调 hof_game(first.game)：非空 → 计分板每列都有值；瘦身局 → null
    gids = {a["first"]["game"] for p in j["players"] for a in p["achievements"] if a["first"]}
    gids |= {h["first"]["game"] for h in j["recent"] if h["kind"] == "ach"}
    for gid in gids:
        g = envelope(hof.game, gid)["data"]
        assert g is not None and not g.get("slim"), gid
        for q in postgame.detail_players(g):
            assert all(q.get(k) is not None for k in BOARD), (gid, [k for k in BOARD if q.get(k) is None])
    for gid, g in hof.data["detail"].items():
        if g.get("slim"):
            assert envelope(hof.game, gid) == {"ok": True, "data": None}
    return j


def test_fresh_install():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        j = check(HallOfFame(os.path.join(d, "hall_of_fame.json")))
        assert j["players"] == [] and j["recent"] == [] and j["hidden"] == []


def test_fresh_install_after_startup_no_placeholder_player(tmp_path):
    """gate P4d 条件 3：新安装先跑完启动（礼包、launch、META），再有 META 解锁挂在占位键 "k:" 下，
    #10 的 players[] 里也没有空名字的"（我）"条目；新接口照常显示这些解锁；第一局后并进"我"。"""
    from coin_clock import Clock, at
    from seamstress import coins
    from seamstress.app import CoinHub
    hof = HallOfFame(str(tmp_path / "hall_of_fame.json"))
    hub = CoinHub(coins.Coins(str(tmp_path / "coins.json"), clock=Clock(at(2026, 12, 4, 12))), hof,
                  str(tmp_path / "friends.json"))
    hub.start()
    j = check(hof)
    assert j["players"] == [] and all(p["name"] for p in j["players"])
    # 再来一个非对局解锁（听歌满 10 小时 → app_music_10），确实挂在占位键下
    new = hof.check_meta({"coins": dict(hub.coins.meta_view(), music_sec=36000)})
    assert "app_music_10" in new and postgame.ME_PENDING in hof.data["players"]
    j = check(hof)
    assert j["players"] == [] and j["games"] == 0
    assert any(x["id"] == "app_music_10" for x in hof.ach_list({"status": "got", "collapse": False})["items"])


def test_upgrade_201(tmp_path):
    """2.0.1 升级后第一次打开：补解锁全是 game:0 → 成就卡 first = null、recent 里不放（以前 12 条全是 "George · undefined"）。"""
    path = str(tmp_path / "hall_of_fame.json")
    F.old_hof_201(path)
    hof = HallOfFame(path)
    assert hof.backfill
    j = check(hof)
    assert [h for h in j["recent"] if h["kind"] == "ach"] == []                    # 没有完整引用局 → 不放
    assert {h["id"] for h in j["recent"]} == {"penta", "comeback"}
    me = next(p for p in j["players"] if p["me"])
    got = [a for a in me["achievements"] if a["unlocked"]]
    assert got and all(a["first"] is None for a in got)                           # 2.0.1 的局没有 detail → 不可点
    assert next(h for h in j["hidden"] if h["id"] == "penta")["first"]["key"] == postgame._hx_pid("pu-me", {"name": "x"})
    # 升级后打一局：本局解锁的成就有完整引用局 → 旧形状 first，recent 里出现，hof_game 能打开
    rep = F.report(5001, party=("sona",), kills=30, champ_names=NAMES)
    hof.record(rep)
    j = check(hof)
    mine = next(p for p in rep.players if p.me)
    assert mine.unlocked and len(j["recent"]) == 12
    st = next(v for v in hof.data["players"].values() if v.get("me"))
    for aid in mine.unlocked:                                                     # 本局解锁的每个成就都能拼出旧形状
        f = hof._old_first(st["ach"][aid], "pu-me", st)
        assert set(f) == OLD_FIRST and f["name"] == "me" and f["champion"] == "格温" and f["game"] == 5001
    for h in j["recent"]:
        if h["kind"] == "ach":
            assert h["id"] in mine.unlocked and h["first"]["champion"] == "格温"
    mate = next(p for p in j["players"] if p["name"] == "sona")
    firsts = [a["first"] for a in mate["achievements"] if a["first"]]
    assert all(f["name"] == "sona" and f["champion"] == "娑娜" for f in firsts)


@pytest.fixture(scope="module")
def big(tmp_path_factory):
    """2,000 局（N=170、我 + 4 个队友、随机英雄），文件按 B.0.13 有 100 完整 + 瘦身保留局。"""
    rnd = random.Random(11)
    cat = A.synthetic_champs(170)
    hof = HallOfFame(str(tmp_path_factory.mktemp("legacy") / "hall_of_fame.json"), champs=cat)
    hof._save = lambda: None
    pool = [F.report(10 + i, seed=i, win=i % 3 != 0, party=("sona", "jinx", "lee", "garen"), kills=40,
                     me_penta=1 if i % 11 == 0 else 0) for i in range(16)]
    t0 = F.ts(2025, 1, 1, 12)
    for i in range(2000):
        rep = pool[i % len(pool)]
        rep.game_id, rep.t, rep.new_party = 100_000 + i, t0 + i * 2400, []
        for p in rep.players:
            p.unlocked, p.new_hidden = [], []
            if p.mine:
                p.champion_id = rnd.randint(1, 170)
                p.champion = cat.name(p.champion_id)
        hof.record(rep)
    return hof


def test_two_thousand_games(big):
    det = big.data["detail"]
    assert [g for g in det.values() if g.get("slim")]                            # 确实有瘦身局
    j = check(big)
    assert [h for h in j["recent"] if h["kind"] == "ach"]
    me = next(p for p in j["players"] if p["me"])
    assert [a for a in me["achievements"] if a["unlocked"] and not a["first"]]   # 引用局已瘦身 / 已清理 → null（不可点）
    for h in j["recent"]:
        if h["kind"] == "ach":
            assert h["first"]["name"] == "me" and str(h["first"]["game"]) in big.data["detail"]


def test_slim_hof_game_is_null(big):
    gid, g = next((k, v) for k, v in big.data["detail"].items() if v.get("slim"))
    assert big.game(gid) is None and big.game(int(gid)) is None
    full = next(k for k, v in big.data["detail"].items() if not v.get("slim"))
    assert big.game(full)["teams"]
