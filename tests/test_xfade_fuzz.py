"""PR D：切歌 / 单曲循环静音过渡的随机时序 fuzz（纯模拟时钟，不睡觉）。

模拟网易云（SimNetEase）：
- 收到「放 X」：X 就是它现在在放的这首（还没放完、或放完了还没跳走）→ 忽略；正在加载 X → 忽略；否则加载 0.2–3 秒后开始放 X；
- 一首放完后 0–0.3 秒：自己跳到队列里别的歌（「外面的歌」= 别的歌）/ 停下 / 自己从头再放这首（网易云自己的单曲循环）。
模拟识别（SimProbe，代替 np_probe）：每次读延迟 0.05–0.7 秒（> 0.6 秒 = media_win 超时，读不到），失败率 0 / 0.3 / 1.0 三档；
一次只读一个（不叠）；进度按读的那一刻给出（± 0.05 秒抖动，模拟 timeline 不精确），pos_at = 读的那一刻。
模拟 Windows：音量表读的是增益之后的值（静音时读不到声音）。

每档 1000 个固定种子，每个种子一次过渡（随机：歌单换下一首 / 单曲循环）。断言：
- 不在 4 秒上限强制恢复的那些：别的歌的可闻时长 = 0（失败率 1.0 = 完全读不到识别时，只断言歌单；单曲循环是已知限制，只打印）；
- 静音时长 ≤ 4 秒（+ 一轮的量化），打印 p95 / 最大；
- 有进度读数时，淡出最早在真正结束前 0.6 + 0.15 秒开始（0.15 = 0.1 秒安全余量 XF_MARGIN_POS + 0.05 秒进度抖动）；
- 加载 > ~3 秒的「超时档」单列：打印触发 4 秒上限的次数，不参加「别的歌 = 0」的断言。
另有一条确定性用例：加载 > 4 秒时别的歌会被放出来（规格允许，记「加载超时」日志）。
"""
import logging
import random

import pytest

from seamstress import audio, netease
from tests.test_engine import FakeLib, fake_clock, make

DUR = 30                 # 歌曲库里的时长（整数秒；真实时长 = DUR + [0, 1) 秒，模拟 int() 向下取整）
DT = audio.TICK
TOL = 0.15               # 有进度读数时淡出开始时间的容差：XF_MARGIN_POS（0.1）+ 进度抖动（0.05）
SEEDS = 1000


class SimNetEase:
    def __init__(self, rng, load=(0.2, 3.0), first_load=None, exact_dur=False, kinds=("foreign", "foreign", "stop", "selfloop")):
        self.rng, self.load, self.kinds = rng, load, kinds
        self.first_load = first_load
        self.exact_dur = exact_dur
        self.cur, self.playing, self.start = None, False, 0.0
        self.pending = None                     # (sid, ready_at)
        self.adv = None                         # (at, kind)
        self.real = {}
        self.n_foreign = 0
        self.cmds = []
        self.starts = []                        # (sid, 开始出声的时刻)

    def dur(self, sid):
        if sid not in self.real:
            self.real[sid] = 999.0 if sid.startswith("F") else DUR + (0.0 if self.exact_dur else self.rng.random() * 0.999)
        return self.real[sid]

    def cmd(self, t, sid):
        self.cmds.append((t, sid))
        if self.pending and self.pending[0] == sid:
            return
        if self.cur == sid and self.playing:
            return                              # 这首还没跳走：网易云忽略重放
        if self.first_load is not None:
            ld, self.first_load = self.first_load, None
        else:
            ld = self.rng.uniform(*self.load)
        self.pending = (sid, t + ld)

    def step(self, t):
        if self.pending and t >= self.pending[1]:
            self.cur, self.playing, self.start = self.pending[0], True, self.pending[1]
            self.starts.append((self.cur, self.start))
            self.pending, self.adv = None, None
        if self.playing and self.cur and self.adv is None and t >= self.start + self.dur(self.cur):
            self.adv = (self.start + self.dur(self.cur) + self.rng.uniform(0, 0.3),
                        self.rng.choice(self.kinds))
        if self.adv and t >= self.adv[0]:
            at, kind = self.adv
            self.adv = None
            if kind == "foreign":
                self.n_foreign += 1
                self.cur, self.start = "F%d" % self.n_foreign, at
            elif kind == "stop":
                self.playing = False
            else:
                self.start = at

    def audible(self, t):
        return bool(self.playing and self.cur and self.start <= t < self.start + self.dur(self.cur))

    def snapshot(self, t, lib):
        """系统媒体控制在 t 这一刻看到的状态。"""
        if not self.cur:
            return None
        from seamstress.np_probe import Reading
        name = lib.name(self.cur) if not self.cur.startswith("F") else "外面的歌" + self.cur
        d = self.dur(self.cur)
        pos = min(max(0.0, t - self.start), d) + self.rng.uniform(-0.05, 0.05)
        return Reading("gsmtc", title=name, artist="歌手", playing=self.playing, position=max(0.0, pos),
                       duration=d, pos_at=t, at=t)


class SimProbe:
    """代替 np_probe：want() 续命；读一次要 0.05–0.7 秒（> 0.6 秒读不到）；一次只读一个。"""
    def __init__(self, sim, lib, rng, fail, clk):
        self.sim, self.lib, self.rng, self.fail, self.clk = sim, lib, rng, fail, clk
        self.until, self.fast = -1.0, False
        self.inflight = None                    # (deliver_at, reading or None, started_at)
        self.next_at = 0.0
        self._last = self._last_g = None
        self.ok_at = -1e9
        self.deliveries = []                    # (deliver_at, reading)

    def want(self, fast=True, now=None):
        self.until, self.fast = self.clk.t + 1.5, fast

    def latest(self):
        return self._last

    def latest_gsmtc(self):
        return self._last_g

    def ok_since(self, t):
        return self.ok_at >= t

    def step(self, t):
        if self.inflight and t >= self.inflight[0]:
            deliver_at, r, started = self.inflight
            self.inflight = None
            if r is not None:
                self._last = self._last_g = r
                self.ok_at = max(self.ok_at, r.at)
                self.deliveries.append((t, r))
            self.next_at = started + (0.25 if self.fast else 1.0)
        if self.inflight is None and t <= self.until and t >= self.next_at:
            lat = self.rng.uniform(0.05, 0.7)
            r = None if (self.rng.random() < self.fail or lat > 0.6) else self.sim.snapshot(t, self.lib)
            self.inflight = (t + min(lat, 0.6), r, t)


class GainBackend:
    """记下设下去的增益；音量表 = 增益之后的值（Windows）。"""
    player = "cloudmusic.exe"

    def __init__(self, sim, clk):
        self.sim, self.clk, self.g = sim, clk, 1.0
        self.sets = 0

    def ext_prepare(self, gain=0.0):
        self.g = gain
        return False

    def ext_play(self): pass
    def ext_pause(self): pass

    def ext_set_gain(self, g):
        self.g = g
        self.sets += 1
        return True

    def ext_restore(self):
        self.g = 1.0

    def apply_duck(self, v, settled): pass

    def music_levels(self, external, now):
        return [(now, 0.2 * self.g if self.sim.audible(now) else 0.0)]

    def shutdown(self): pass


class Lib(FakeLib):
    def __init__(self):
        super().__init__()
        self.tracks = {"lobby": ["1", "2", "3", "4"], "rift": ["7"]}
        self.songs = {sid: {"artist": "歌手", "dur": DUR} for sid in ["1", "2", "3", "4", "7"]}

    def dur(self, sid):
        return DUR


def run_one(monkeypatch, seed, fail, load=(0.2, 3.0), mode=None, first_load=None, exact_dur=False, probe=True, kinds=None):
    rng = random.Random(seed)
    mode = mode or rng.choice(["playlist", "loop"])
    eng, cfg, _ = make(monkeypatch)
    clk = fake_clock(monkeypatch, 1000.0)
    sim = SimNetEase(rng, load=load, first_load=first_load, exact_dur=exact_dur,
                     **({"kinds": kinds} if kinds else {}))
    monkeypatch.setattr(netease, "play", lambda kind, id_: sim.cmd(clk.t, id_))
    lib = Lib()
    eng.library = lib
    eng.backend = GainBackend(sim, clk)
    sp = SimProbe(sim, lib, rng, fail, clk) if probe else None
    eng._probe = sp if probe else False
    scene = "lobby" if mode == "playlist" else "rift"
    eng._cmd_play(cfg.moments[scene])
    pb = eng.current
    S = pb.song
    est = pb.track_end - audio.NETEASE_LOAD_SECS
    t = clk.t
    out = {"mode": mode, "foreign": 0.0, "mute": 0.0, "timeout": False, "fade_at": None, "real_end": None,
           "pos_before_fade": False, "final": None, "max_zero": 0.0, "max_gain": 0.0}
    zero_since = None

    def tick(t, dt):
        clk.t = t
        sim.step(t)
        if sp:
            sp.step(t)
        eng._tick(dt, t)

    # 远离结尾：粗步（识别线程每秒读一次，0.5 秒一轮够）
    coarse_end = est - 1.3
    while t < coarse_end:
        tick(t, 0.5)
        t += 0.5
    done_at = None
    while t < est + 20:
        tick(t, DT)
        g = eng.backend.g
        out["max_gain"] = max(out["max_gain"], g)
        if out["fade_at"] is None and eng.xf.value < 1.0:
            out["fade_at"] = t                      # 决定开始淡出的这一轮 xf 就已经往下走了
            if sp:
                out["pos_before_fade"] = any(r.title == lib.name(S) and r.playing and r.at >= pb.sent_at + 0.1
                                             for d, r in sp.deliveries if d <= t)
        if g <= 0.0:
            zero_since = t if zero_since is None else zero_since
            out["max_zero"] = max(out["max_zero"], t - zero_since)
        else:
            zero_since = None
        if sim.audible(t) and sim.cur.startswith("F") and g > 0:
            out["foreign"] += DT
        if out["fade_at"] is not None and eng.xf_state == "idle" and eng.xf.value >= 1.0 and done_at is None:
            done_at = t
        if done_at is not None and t >= done_at + 1.0:
            break
        t += DT
    first = next(st for sid, st in sim.starts if sid == S)
    out["real_end"] = first + sim.dur(S)
    out["timeout"] = eng.xf_timeouts > 0
    um = [e for e in eng.xf_log if e[0] == "unmute"]
    out["mute"] = um[0][2]["muted"] if um else 0.0
    out["final"] = sim.cur
    out["S"] = S
    out["want"] = sim.cmds[-1][1]                  # 最后发给网易云的那首（歌单 = 下一首；单曲循环 = 同一首）
    out["final_ok"] = sim.cur == out["want"] and sim.playing
    out["eng"] = eng
    return out


@pytest.fixture
def quiet_logs(caplog):
    caplog.set_level(logging.WARNING, logger="seamstress.audio")
    yield


def _tier(monkeypatch, fail, seeds, **kw):
    res = []
    for seed in seeds:
        with monkeypatch.context() as mp:
            res.append(run_one(mp, seed, fail, **kw))
    return res


def _pctl(xs, q):
    xs = sorted(xs)
    if not xs:
        return 0.0
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def _report(name, res):
    mutes = [r["mute"] for r in res if r["mute"] > 0]
    to = sum(r["timeout"] for r in res)
    fl = [r for r in res if r["foreign"] > 0 and not r["timeout"]]
    print("\n[%s] n=%d  静音 p50=%.2f p95=%.2f max=%.2f 秒  4 秒上限触发=%d  别的歌可闻（没触发上限的）=%d（歌单 %d / 循环 %d）"
          "  触发上限的那些里别的歌最长可闻 %.2f 秒"
          % (name, len(res), _pctl(mutes, .5), _pctl(mutes, .95), max(mutes or [0]), to, len(fl),
             sum(r["mode"] == "playlist" for r in fl), sum(r["mode"] == "loop" for r in fl),
             max([r["foreign"] for r in res if r["timeout"]] or [0])))
    return mutes, to, fl


TIERS = [
    ("识别失败率 0", dict(fail=0.0)),
    ("识别失败率 0.3", dict(fail=0.3)),
    ("识别失败率 1.0（完全读不到，只靠时间）", dict(fail=1.0)),
    ("估计结束比真正结束早 1 秒", dict(fail=0.3, first_load=1.0, exact_dur=True)),
    ("超时档：加载 3–5 秒", dict(fail=0.0, load=(3.0, 5.0))),
]


@pytest.mark.parametrize("name,kw", TIERS, ids=["fail0", "fail0.3", "fail1", "est_1s_early", "timeout"])
def test_fuzz_tier(monkeypatch, quiet_logs, name, kw):
    kw = dict(kw)
    fail = kw.pop("fail")
    res = _tier(monkeypatch, fail, range(SEEDS), **kw)
    mutes, to, fl = _report(name, res)
    pos = [r for r in res if r["pos_before_fade"]]
    print("    有进度读数决定淡出时间的：%d / %d；其中淡出最早比真正结束早 %.3f 秒（容差下限 %.2f）"
          % (len(pos), len(res), max([r["real_end"] - r["fade_at"] for r in pos] or [0]), 0.6 + TOL))
    for r in res:
        r.pop("eng")
    # 静音最长 4 秒（+ 两轮的量化）；增益从不超过基础增益
    assert max(r["max_zero"] for r in res) <= audio.XF_CAP + 2 * DT
    assert max(mutes) <= audio.XF_CAP + 2 * DT
    assert max(r["max_gain"] for r in res) <= 1.0
    # 有进度读数：淡出不早于 真正结束 - 0.6 - TOL（不会把正常的歌尾提前淡掉）
    early = [(r["fade_at"] - r["real_end"]) for r in pos if r["fade_at"] < r["real_end"] - 0.6 - TOL]
    assert not early, early[:5]
    if fail < 1.0:
        assert len(pos) >= 0.9 * len(res)       # 绝大多数由进度读数决定（失败率 0.3 时偶尔整段都没读到）
    if "load" in kw:
        # 超时档：单列，打印触发次数；规格允许放出别的歌（不参加「别的歌 = 0」）
        assert to > 0
        print("    超时档触发 4 秒上限：%d 次" % to)
        return
    if fail >= 1.0:
        # 完全读不到识别（= Mac）：歌单换下一首仍然听不到别的歌；单曲循环是已知限制（只打印）
        assert not [r for r in fl if r["mode"] == "playlist"]
        assert to == 0
        return
    assert not fl, [(r["mode"], r["foreign"]) for r in fl[:5]]
    bad = [r for r in res if not r["timeout"] and not r["final_ok"]]
    assert not bad, [(r["mode"], r["final"], r["want"]) for r in bad[:5]]


def test_load_over_cap_lets_foreign_song_through(monkeypatch, caplog):
    """确定性用例：网易云加载下一首超过 4 秒（又自己跳到了别的歌）→ 4 秒上限到了照样恢复音量，别的歌会被放出来（规格允许），
    并记一行 INFO「加载超时，可能放出别的歌」（带歌的 id 和名字）。"""
    caplog.set_level(logging.INFO, logger="seamstress.audio")
    r = run_one(monkeypatch, 7, 0.0, load=(4.5, 4.5), mode="playlist", first_load=0.5, kinds=("foreign",))
    assert r["timeout"] and r["foreign"] > 0
    assert r["mute"] == pytest.approx(audio.XF_CAP, abs=2 * DT)
    msgs = [m.getMessage() for m in caplog.records if "加载超时，可能放出别的歌" in m.getMessage()]
    assert len(msgs) == 1 and r["want"] in msgs[0] and ("song" + r["want"]) in msgs[0]
    assert caplog.records[[m.getMessage() for m in caplog.records].index(msgs[0])].levelno == logging.INFO
