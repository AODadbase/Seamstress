"""云端机器人的 Riot 客户端（cloudbot/riot.py）：区域路由、个人密钥限流（20 次 / 1 秒、100 次 / 2 分钟）、429 Retry-After 退避。
不连 Riot：假时钟 + 假 session。"""
import pytest
import requests

from cloudbot import riot as R


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.slept = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(round(s, 3))
        self.t += s


class Resp:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self.body, self.headers = status, body, headers or {}

    def json(self):
        if self.body is None:
            raise ValueError
        return self.body


class Session:
    def __init__(self, clock, script):
        self.clock, self.script, self.calls = clock, list(script), []

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append((round(self.clock.t, 3), url, dict(headers or {}), params))
        r = self.script.pop(0) if self.script else Resp(200, {})
        if isinstance(r, Exception):
            raise r
        return r


def client(script, limits=R.PERSONAL_LIMITS):
    ck = Clock()
    s = Session(ck, script)
    lim = R.RateLimiter(limits, clock=ck, sleep=ck.sleep)
    return R.RiotClient("RGAPI-test", session=s, limiter=lim, sleep=ck.sleep), s, ck


def test_routing_hosts_and_match_ids():
    c, s, _ = client([Resp(404), Resp(200, {"info": {}}), Resp(200, {"info": {}}), Resp(200, ["EUW1_9"])])
    assert c.active_game("pu/id", "euw1") is None
    c.match("EUW1_9", "euw1")
    c.timeline("EUW1_9", "euw1")
    assert c.last_match_id("pu", "euw1", start_time=1765900000.5) == "EUW1_9"
    urls = [u for _t, u, _h, _p in s.calls]
    assert urls[0] == "https://euw1.api.riotgames.com/lol/spectator/v5/active-games/by-summoner/pu%2Fid"
    assert urls[1] == "https://europe.api.riotgames.com/lol/match/v5/matches/EUW1_9"
    assert urls[2].endswith("/lol/match/v5/matches/EUW1_9/timeline")
    assert urls[3] == "https://europe.api.riotgames.com/lol/match/v5/matches/by-puuid/pu/ids"
    assert s.calls[3][3] == {"start": 0, "count": 1, "startTime": 1765900000}
    assert all(h == {"X-Riot-Token": "RGAPI-test"} for _t, _u, h, _p in s.calls)
    assert R.regional_of("kr") == "asia" and R.regional_of("oc1") == "sea" and R.regional_of("br1") == "americas"
    assert R.platform_of("EUW1") == "euw1" and R.platform_of("nope", "kr") == "kr"
    assert R.match_id_of("na1", 5300000001) == "NA1_5300000001"


def test_personal_key_limits_100_per_two_minutes_and_20_per_second():
    c, s, ck = client([Resp(404)] * 130)
    for _ in range(101):
        c.active_game("p", "na1")
    times = [t for t, *_ in s.calls]
    # 每秒最多 20 次
    for i in range(len(times)):
        assert sum(1 for x in times if times[i] <= x < times[i] + 1.0) <= 20
    # 2 分钟最多 100 次：第 101 次要等到第 1 次之后 120 秒
    assert times[100] - times[0] >= 120.0 - 1e-6
    assert sum(1 for x in times if x < times[0] + 120) == 100


def test_429_honours_retry_after_for_everyone():
    c, s, ck = client([Resp(429, None, {"Retry-After": "7", "X-Rate-Limit-Type": "application"}), Resp(200, {"gameId": 1}),
                       Resp(200, {"gameId": 2})])
    t0 = ck.t
    assert c.active_game("p", "na1") == {"gameId": 1}
    assert s.calls[1][0] - t0 >= 7.0                   # 等满 Retry-After 才重试
    assert c.active_game("p", "na1") == {"gameId": 2}
    assert c.calls == 3


def test_429_without_header_backs_off_exponentially_then_gives_up():
    c, s, ck = client([Resp(429)] * 10)
    with pytest.raises(R.RiotUnavailable):                 # B1：重试用完 ≠ 404
        c.active_game("p", "na1")
    ts = [t for t, *_ in s.calls]
    assert len(ts) == R.MAX_RETRIES + 1
    gaps = [round(b - a, 3) for a, b in zip(ts, ts[1:])]
    assert gaps == [1.0, 2.0, 4.0]


def test_server_errors_and_network_retry_then_none():
    c, s, ck = client([Resp(503), requests.ConnectionError("x"), Resp(200, {"ok": 1})])
    assert c.match("NA1_1", "na1") == {"ok": 1}
    c2, s2, _ = client([Resp(500)] * 10)
    with pytest.raises(R.RiotUnavailable):
        c2.match("NA1_1", "na1")
    assert len(s2.calls) == R.MAX_RETRIES + 1
    c3, s3, _ = client([requests.ConnectionError("x")] * 10)
    with pytest.raises(R.RiotUnavailable):
        c3.active_game("p", "na1")


def test_only_404_means_not_found():
    c, _s, _ = client([Resp(404)])
    assert c.active_game("p", "na1") is None
    c, _s, _ = client([Resp(200, None), Resp(200, {"gameId": 3})])      # 200 但不是 JSON：重试，不当 404
    assert c.active_game("p", "na1") == {"gameId": 3}


def test_bad_key_raises():
    c, _s, _ = client([Resp(403)])
    with pytest.raises(R.RiotAuthError):
        c.active_game("p", "na1")


def test_parse_limits():
    assert R.parse_limits("500:10,30000:600") == ((500, 10.0), (30000, 600.0))
    assert R.parse_limits("garbage") == R.PERSONAL_LIMITS
    assert R.parse_limits("") == R.PERSONAL_LIMITS
