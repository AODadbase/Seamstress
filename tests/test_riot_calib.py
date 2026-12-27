"""评分校准抓取（tools/riot_calib_fetch.py）：去名白名单、扫描、还原后能评分、密钥检查与限速（假 Riot）。

公开仓库的 Action 会把输出推到 calib-data 分支，所以这里扫描输出的**每一个键和字符串**：没有名字、puuid、对局 id。
"""
from __future__ import annotations

import copy
import gzip
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import riot_calib_fetch as F  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures", "match_v5_sample.json")


@pytest.fixture(scope="module")
def sample():
    with open(FIX, encoding="utf-8") as f:
        d = json.load(f)
    return d["match"], d["timeline"]


def _strings(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from _strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from _strings(v)
    elif isinstance(o, str):
        yield o


def test_anonymize_drops_every_identifier(sample):
    match, tl = sample
    m = copy.deepcopy(match)
    for i, p in enumerate(m["info"]["participants"]):        # 真实接口还有这些字段：样例里补上，确认都被去掉
        p.update(riotIdGameName=f"RealName{i}", riotIdTagline="NA1", summonerName=f"Old{i}", summonerId="S" * 40,
                 profileIcon=1234, summonerLevel=321, perks={"styles": []}, missions={"playerScore0": 1})
        p.setdefault("challenges", {})["someString"] = "x" * 50
    row = F.anonymize(m, tl, "GOLD")
    assert F.scan(row) == []
    text = json.dumps(row, ensure_ascii=False)
    ids = {match["metadata"]["matchId"], str(match["info"]["gameId"]), *match["metadata"]["participants"]}
    ids |= {p.get("puuid") for p in match["info"]["participants"] if p.get("puuid")}
    for s in ids:
        assert s not in text, s
    for i in range(10):
        assert f"RealName{i}" not in text and f"Old{i}" not in text
    keys = set(_strings(row))
    assert not keys & F.DROP_KEYS
    assert "metadata" not in row["match"] and "participants" not in row["timeline"]["info"]
    # 评分要用的都在
    p0 = row["match"]["info"]["participants"][0]
    for k in ("kills", "deaths", "assists", "totalDamageDealtToChampions", "goldEarned", "visionScore", "teamPosition",
              "championId", "teamId", "win", "participantId"):
        assert k in p0, k
    assert row["timeline"]["info"]["frames"] and row["tier"] == "GOLD"


def test_scan_catches_leaks(sample):
    match, tl = sample
    row = F.anonymize(match, tl, "GOLD")
    bad = copy.deepcopy(row)
    bad["match"]["info"]["participants"][0]["puuid"] = "a" * 78
    assert F.scan(bad)
    bad = copy.deepcopy(row)
    bad["match"]["info"]["participants"][0]["teamPosition"] = "NA1_5300000001"
    assert F.scan(bad)
    bad = copy.deepcopy(row)
    bad["match"]["info"]["note"] = "hello"
    assert F.scan(bad)


def test_scan_files_and_exit_codes(tmp_path, sample):
    match, tl = sample
    good = tmp_path / "g.jsonl.gz"
    with gzip.open(good, "wt", encoding="utf-8") as f:
        f.write(json.dumps(F.anonymize(match, tl, "IRON")) + "\n")
    assert F.main(["--scan", str(good)]) == 0
    leak = tmp_path / "b.jsonl.gz"
    with gzip.open(leak, "wt", encoding="utf-8") as f:
        f.write(json.dumps(match) + "\n")                                   # 没去名的原样数据
    assert F.main(["--scan", str(leak)]) == 6


def test_restored_row_can_be_rated(sample):
    """去名 → 还原（假 puuid / 名字）→ cloudbot.adapter.build_report → 峡谷 v4 评分。"""
    from cloudbot import adapter
    match, tl = sample
    m, t = F.restore(F.anonymize(match, tl, "GOLD"))
    rep = adapter.build_report(m, t, [])
    assert rep is not None and len(rep.players) == 10
    assert rep.score8.get("profile") == "sr"
    assert all(3.0 <= __import__("seamstress.score8", fromlist=["disp"]).disp(p.total) <= 16.0 for p in rep.players)


class Resp:
    def __init__(self, code, body=None, headers=None):
        self.status_code, self._b, self.headers = code, body, headers or {}

    def json(self):
        return self._b


def test_key_check_expired_and_missing(monkeypatch, capsys):
    api = F.Riot("k", "na1", get=lambda url: Resp(403), sleep=lambda s: None)
    assert F.check_key(api) == 3 and "过期" in capsys.readouterr().out
    monkeypatch.delenv("RIOT_API_KEY", raising=False)
    assert F.main(["--out", "/tmp/x.gz"]) == 2


def test_fetch_with_fake_riot_logs_only_counts(tmp_path, sample, capsys):
    match, tl = sample
    t = [0.0]
    calls = []

    def get(url):
        calls.append(url)
        if "/status/" in url:
            return Resp(200, {})
        if "/league/v4/entries/" in url:
            return Resp(200, [{"puuid": f"secret-puuid-{len(calls)}-{i}"} for i in range(5)])
        if "/league/v4/" in url:
            return Resp(200, {"entries": [{"puuid": f"secret-apex-{i}"} for i in range(5)]})
        if url.endswith("/timeline"):
            return Resp(200, tl)
        if "/ids?" in url:
            return Resp(200, [f"NA1_{5300000000 + len(calls)}"])
        if len(calls) == 7:
            return Resp(429, headers={"Retry-After": "1"})
        return Resp(200, match)

    slept = []
    api = F.Riot("k", "na1", get=get, sleep=lambda s: (slept.append(s), t.__setitem__(0, t[0] + s)), clock=lambda: t[0])
    out = tmp_path / "o.jsonl.gz"
    got = F.fetch(api, {"GOLD": 2, "MASTER": 1}, str(out))
    assert got == {"GOLD": 2, "MASTER": 1}
    log = capsys.readouterr().out
    assert "secret" not in log and "NA1_" not in log and "puuid" not in log
    assert F.main(["--scan", str(out)]) == 0
    # 限速：相邻两次请求至少隔 SPACING（时钟是假的，看等待累计）
    assert sum(slept) >= F.SPACING * (len(calls) - 2) - 1e-6


class _BadJson(Resp):
    def json(self):
        raise ValueError("Expecting value: https://americas.api.riotgames.com/secret-body")


def test_network_errors_never_print_urls(tmp_path, sample, capsys, monkeypatch):
    """连接错误 / 坏 JSON 的异常文字里带 URL（puuid、对局 id）：日志只能出现异常类型名。"""
    match, tl = sample
    n = [0]

    def get(url):
        n[0] += 1
        if "/status/" in url:
            return Resp(200, {})
        if n[0] % 3 == 0:
            raise ConnectionError(f"HTTPSConnectionPool: Max retries exceeded with url: {url}?secret-puuid-xyz")
        if "/league/v4/entries/" in url:
            return Resp(200, [{"puuid": f"secret-puuid-{i}"} for i in range(4)])
        if "/ids?" in url:
            return _BadJson(200)
        return Resp(200, match)

    api = F.Riot("k", "na1", get=get, sleep=lambda s: None, clock=lambda: 0.0)
    F.fetch(api, {"GOLD": 1}, str(tmp_path / "o.jsonl.gz"))
    log = capsys.readouterr().out
    assert "ConnectionError" in log
    assert "secret" not in log and "riotgames.com" not in log

    # 总是抛错 → get 用完重试返回失败响应，不抛
    api2 = F.Riot("k", "na1", get=lambda url: (_ for _ in ()).throw(ConnectionError(url + "/secret-x")),
                  sleep=lambda s: None, clock=lambda: 0.0)
    assert api2.plat("/x").status_code == 599
    assert "secret" not in capsys.readouterr().out

    # 最外层兜底：main 里任何异常只打类型名，退出码 7
    def boom(argv=None):
        raise RuntimeError("https://americas.api.riotgames.com/lol/match/v5/matches/NA1_123?secret-z")
    monkeypatch.setattr(F, "main", boom)
    assert F.safe_main() == 7
    log = capsys.readouterr().out
    assert "RuntimeError" in log and "secret" not in log and "NA1_" not in log
