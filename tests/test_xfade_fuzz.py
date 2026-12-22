"""PR D：切歌 / 单曲循环静音过渡的随机时序 fuzz（纯模拟时钟，不睡觉）。

模拟网易云（SimNetEase）：
- 收到「放 X」：X 就是它现在在放的这首（还没放完、或放完了还没跳走）→ 忽略；正在加载 X → 忽略；否则加载 0.2–3 秒后开始放 X；
  cut=True：接受新的一首时马上断声（加载期间没声，「网易云换歌加载时先断声」）；cut=False：加载期间旧的照样响；
- 一首放完后 0–0.3 秒：自己跳到队列里别的歌（「外面的歌」= 别的歌）/ 停下 / 自己从头再放这首（网易云自己的单曲循环）。
- 歌库时长 = 真正时长（复审 1(c)：网易云的 dt 按毫秒存，不再 int() 向下取整）。
模拟识别（SimProbe，代替 np_probe）：每次读延迟 0.05–0.7 秒（> 0.6 秒 = media_win 超时，读不到），失败率 0 / 0.3 / 1.0 三档；
一次只读一个（不叠）；进度按读的那一刻给出（± 0.05 秒抖动，模拟 timeline 不精确），pos_at = 读的那一刻。
frozen：timeline 卡住（位置停在某个旧值、last_updated_time 不更新）。title_only：只有窗口标题（停下时读不到）。
模拟 Windows：音量表读的是增益之后的值（静音时读不到声音）。模拟 Mac：音量表读 tap 增益之前的值，读不到识别。

单次过渡档（每档 800 个固定种子，每个种子一次过渡：歌单换下一首 / 单曲循环）断言：
- 不在 4 秒上限强制恢复的那些：别的歌的可闻时长 = 0（失败率 1.0 = 完全读不到识别时，只断言歌单）；
- 静音时长 ≤ 4 秒（+ 一轮的量化），打印 p50 / p95 / 最大；
- PM 要求 3：有可信的进度读数（两次对得上）时，淡出最早在真正结束前 0.6 秒开始，容差 POS_JITTER = 0.05 秒
  （= 模拟的进度抖动；0.5 秒淡出 + 0.1 秒余量 XF_MARGIN_POS，真正结束前 0.1 秒增益已经是 0）；
- 加载 > ~3 秒的「超时档」单列：打印触发 4 秒上限的次数，不参加「别的歌 = 0」的断言。
连续多首档（Mac 两种 × 歌单 / 循环、Windows 只有窗口标题）：每个种子连放 LOOPS 首，按整段听歌时间算别的歌的占比，
断言占比 ≤ 阈值（实测值 + 小余量，见 MAC_FOREIGN_MAX 等），结束时网易云在放要的那首（final_ok）。
另有确定性用例：加载 > 4 秒时别的歌会被放出来（规格允许，记「加载超时」日志）。
"""
import logging
import random

import pytest

from seamstress import audio, netease
from tests.test_engine import FakeLib, fake_clock, make

DUR = 30.0               # 歌库里的时长（秒，毫秒精度 = 真正时长）
DT = audio.TICK
POS_JITTER = 0.05        # PM 要求 3 的容差：模拟的进度抖动（± 0.05 秒）
TOL = POS_JITTER
SEEDS = 800


class SimNetEase:
    def __init__(self, rng, load=(0.2, 3.0), first_load=None, exact_dur=True, kinds=("foreign", "foreign", "stop", "selfloop"),
                 cut=False, frozen=False, title_only=False, quiet=False):
        self.rng, self.load, self.kinds = rng, load, kinds
        # 第二轮复审 1 / 3：quiet = 每一遍（我们的歌）随机：开头 0–1.5 秒没声、2–9 秒处一段 0.1–0.5 秒没声、结尾 0–2 秒没声
        self.qrng = random.Random(rng.random()) if quiet else None
        self.passes = {}
        self.first_load = first_load
        self.exact_dur = exact_dur
        self.cut, self.frozen, self.title_only = cut, frozen, title_only
        self.cur, self.playing, self.start = None, False, 0.0
        self.pending = None                     # (sid, ready_at)
        self.adv = None                         # (at, kind)
        self.real = {}
        self.n_foreign = 0
        self.cmds = []
        self.starts = []                        # (sid, 开始出声的时刻)
        self.freeze = None                      # frozen：(位置, pos_at) 卡在这里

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
        if self.cut:
            self.playing = False                # 接受了新的一首：先断声再加载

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
        if not (self.playing and self.cur and self.start <= t < self.start + self.dur(self.cur)):
            return False
        if self.qrng is None or self.cur.startswith("F"):
            return True
        key = (self.cur, self.start)
        q = self.passes.get(key)
        if q is None:
            r = self.qrng
            q = self.passes[key] = (r.uniform(0, 1.5), r.uniform(2.0, 9.0), r.uniform(0.1, 0.5), r.uniform(0, 2.0))
        intro, gap_at, gap_len, outro = q
        pos = t - self.start
        return intro <= pos < self.dur(self.cur) - outro and not gap_at <= pos < gap_at + gap_len

    def snapshot(self, t, lib):
        """系统媒体控制（或窗口标题）在 t 这一刻看到的状态。"""
        if not self.cur:
            return None
        from seamstress.np_probe import Reading
        name = lib.name(self.cur) if not self.cur.startswith("F") else "外面的歌" + self.cur
        if self.title_only:
            if not self.playing:
                return None                     # 停下时窗口标题读不到有用的东西
            w = "%s - 歌手" % name
            return Reading("title", title=w, window=w, at=t)
        d = self.dur(self.cur)
        pos = min(max(0.0, t - self.start), d) + self.rng.uniform(-POS_JITTER, POS_JITTER)
        pos_at = t
        if self.frozen:
            # timeline 卡住：位置停在一个旧值（随机：歌开头 / 读到过的某处），last_updated_time 不更新或者每次都是「现在」
            if self.freeze is None:
                self.freeze = (self.rng.choice([0.0, 0.5, max(0.0, pos - 20)]), t - self.rng.uniform(0, 30),
                               self.rng.random() < 0.5)
            fpos, fat, now_stamp = self.freeze
            pos, pos_at = fpos, (t if now_stamp else fat)
        return Reading("gsmtc", title=name, artist="歌手", playing=self.playing, position=max(0.0, pos),
                       duration=d, pos_at=pos_at, at=t)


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
                self._last = r
                if r.source == "gsmtc":
                    self._last_g = r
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


class MacBackend(GainBackend):
    """Mac：音量表读 tap 增益之前的值（静音中也听得到网易云有没有声）。粗步时把这段时间按 0.03 秒补齐（真的 tap 也是一串采样）。"""
    METERS_PRE_GAIN = True

    def __init__(self, sim, clk):
        super().__init__(sim, clk)
        self.last = None

    def music_levels(self, external, now):
        t0 = now if self.last is None else self.last
        self.last = now
        n = max(1, int(round((now - t0) / DT)))
        ts = [now - DT * k for k in range(n - 1, -1, -1)]
        return [(t, 0.2 if self.sim.audible(t) else 0.0) for t in ts]


class Lib(FakeLib):
    def __init__(self):
        super().__init__()
        self.tracks = {"lobby": ["1", "2", "3", "4"], "rift": ["7"]}
        self.songs = {sid: {"artist": "歌手", "dur": DUR} for sid in ["1", "2", "3", "4", "7"]}

    def dur(self, sid):
        return DUR


def _setup(monkeypatch, rng, sim_kw, probe_fail=None, mac=False):
    eng, cfg, _ = make(monkeypatch)
    clk = fake_clock(monkeypatch, 1000.0)
    sim = SimNetEase(rng, **sim_kw)
    monkeypatch.setattr(netease, "play", lambda kind, id_: sim.cmd(clk.t, id_))
    lib = Lib()
    eng.library = lib
    if mac:
        monkeypatch.setattr(audio.sys, "platform", "darwin")
    eng.backend = (MacBackend if mac else GainBackend)(sim, clk)
    sp = SimProbe(sim, lib, rng, probe_fail, clk) if probe_fail is not None else None
    eng._probe = sp if sp else False
    return eng, cfg, clk, sim, lib, sp


def _trusted_pos(sp, lib, sid, after, upto):
    """识别线程在 upto 之前交上来过两个对得上的这首的进度读数（引擎的 _pos_trusted 同一个条件）。"""
    rs = [r for d, r in sp.deliveries if d <= upto and r.source == "gsmtc" and r.title == lib.name(sid) and r.playing
          and r.at >= after and r.position is not None]
    for i, a in enumerate(rs):
        for b in rs[i + 1:]:
            if b.at > a.at + 0.05 and b.position - a.position >= 0.1 \
                    and abs((b.pos_at - b.position) - (a.pos_at - a.position)) <= audio.XF_POS_AGREE:
                return True
    return False


def run_one(monkeypatch, seed, fail, load=(0.2, 3.0), mode=None, first_load=None, exact_dur=True, probe=True, kinds=None,
            cut=False, frozen=False):
    rng = random.Random(seed)
    mode = mode or rng.choice(["playlist", "loop"])
    sim_kw = dict(load=load, first_load=first_load, exact_dur=exact_dur, cut=cut, frozen=frozen, **({"kinds": kinds} if kinds else {}))
    eng, cfg, clk, sim, lib, sp = _setup(monkeypatch, rng, sim_kw, fail if probe else None)
    scene = "lobby" if mode == "playlist" else "rift"
    eng._cmd_play(cfg.moments[scene])
    pb = eng.current
    S = pb.song
    sent0 = pb.sent_at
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

    # 开头几秒细步（出声时刻要按真正的音频线程节奏看），中间粗步（识别线程每秒读一次，0.5 秒一轮够），结尾前细步
    t_first = t + 5.0
    while t < t_first:
        tick(t, DT)
        t += DT
    while t < pb.track_end - audio.NETEASE_LOAD_SECS - 1.3:
        tick(t, 0.5)
        t += 0.5
    est = pb.track_end - audio.NETEASE_LOAD_SECS
    done_at = None
    while t < est + 20:
        tick(t, DT)
        g = eng.backend.g
        out["max_gain"] = max(out["max_gain"], g)
        if out["fade_at"] is None and eng.xf.value < 1.0:
            out["fade_at"] = t                      # 决定开始淡出的这一轮 xf 就已经往下走了
            if sp:
                out["pos_before_fade"] = _trusted_pos(sp, lib, S, sent0 + 0.1, t)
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


def run_long(monkeypatch, seed, mode, loops, mac=True, cut=False, title_only=False, quiet=False):
    """连放 loops 首（每首都经过一次过渡）。返回别的歌可闻秒数 / 听歌总时长 / 上限次数 / 每次静音时长 / 每次切掉的歌尾 / final_ok。
    歌尾切掉 = 淡出开始比「真正结束 - 淡出时长」早了多少（只算淡出开始时网易云在放要的那首的那些过渡）。"""
    rng = random.Random(seed)
    sim_kw = dict(cut=cut, title_only=title_only, quiet=quiet)
    eng, cfg, clk, sim, lib, sp = _setup(monkeypatch, rng, sim_kw, None if mac else 0.0, mac=mac)
    eng._cmd_play(cfg.moments["rift" if mode == "loop" else "lobby"])
    t0 = t = clk.t
    T = t + loops * (DUR + 1.5)
    foreign = 0.0
    cuts, mutes = [], []
    n_begin = 0
    prev_state = "idle"
    last_cmd = 0
    fine_until = t + 6.0
    while True:
        pb = eng.current
        if len(sim.cmds) != last_cmd:
            last_cmd = len(sim.cmds)
            fine_until = max(fine_until, t + 6.0)
        near_end = pb is not None and pb.track_end and t >= pb.track_end - audio.NETEASE_LOAD_SECS - 3.0
        fine = eng.xf_state != "idle" or near_end or t < fine_until or (pb is not None and pb.reloop_at) or sim.pending
        dt = DT if fine else 0.5
        clk.t = t
        sim.step(t)
        if sp:
            sp.step(t)
        eng._tick(dt, t)
        st = eng.xf_state
        if st != prev_state:                    # 过渡记录（xf_log 只留最近 50 条，这里自己数）
            if prev_state == "idle" and st != "idle":
                n_begin += 1
                if sim.audible(t) and not sim.cur.startswith("F"):
                    cuts.append(sim.start + sim.dur(sim.cur) - t - audio.XF_OUT_MS / 1000)
            if st == "fade_in" and eng._xf_mute_at is not None:
                mutes.append(t - eng._xf_mute_at)
            prev_state = st
        if sim.audible(t) and sim.cur.startswith("F") and eng.backend.g > 0:
            foreign += dt
        t += dt
        um = [e for e in eng.xf_log if e[0] == "unmute"]
        if t >= T and eng.xf_state == "idle" and (not um or t - um[-1][1] >= 8.0) and not sim.pending \
                and not (eng.current and eng.current.reloop_at):
            break
    want = sim.cmds[-1][1]
    return dict(foreign=foreign, total=t - t0, timeouts=eng.xf_timeouts, mutes=mutes, cuts=cuts,
                final_ok=sim.cur == want and sim.playing, n=n_begin)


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
    ("识别失败率 1.0（Windows 完全读不到，只靠时间；音量表读增益之后的值）", dict(fail=1.0)),
    ("估计结束比真正结束早 1 秒", dict(fail=0.3, first_load=1.0)),
    ("timeline 卡住（进度不动 / last_updated_time 不对）", dict(fail=0.0, frozen=True)),
    ("超时档：加载 3–5 秒", dict(fail=0.0, load=(3.0, 5.0))),
]


@pytest.mark.parametrize("name,kw", TIERS, ids=["fail0", "fail0.3", "fail1", "est_1s_early", "frozen", "timeout"])
def test_fuzz_tier(monkeypatch, quiet_logs, name, kw):
    kw = dict(kw)
    fail = kw.pop("fail")
    res = _tier(monkeypatch, fail, range(SEEDS), **kw)
    mutes, to, fl = _report(name, res)
    pos = [r for r in res if r["pos_before_fade"]]
    print("    有可信进度读数（两次对得上）的：%d / %d；其中淡出最早比真正结束早 %.3f 秒（下限 0.6 + %.2f）"
          % (len(pos), len(res), max([r["real_end"] - r["fade_at"] for r in pos] or [0]), TOL))
    srcs = {}
    for r in res:
        b = next((e for e in r["eng"].xf_log if e[0] == "begin"), None)
        if b:
            srcs[b[2]["src"]] = srcs.get(b[2]["src"], 0) + 1
        r.pop("eng")
    print("    淡出时间的来源：%s" % srcs)
    # 静音最长 4 秒（+ 两轮的量化）；增益从不超过基础增益
    assert max(r["max_zero"] for r in res) <= audio.XF_CAP + 2 * DT
    assert max(mutes) <= audio.XF_CAP + 2 * DT
    assert max(r["max_gain"] for r in res) <= 1.0
    # PM 要求 3：有可信进度读数时淡出不早于 真正结束 - 0.6 - 0.05（不会把正常的歌尾提前淡掉）
    early = [(r["fade_at"] - r["real_end"]) for r in pos if r["fade_at"] < r["real_end"] - 0.6 - TOL]
    assert not early, early[:5]
    if kw.get("frozen"):
        # timeline 卡住：进度一次都不信（不会因为卡住的进度晚淡出 / 误判网易云自己循环），别的歌 = 0
        assert not pos and "pos" not in srcs
        assert not fl, [(r["mode"], r["foreign"]) for r in fl[:5]]
        assert not [r for r in res if not r["timeout"] and not r["final_ok"]]
        return
    if fail < 1.0:
        assert len(pos) >= 0.9 * len(res)       # 绝大多数由进度读数决定（失败率 0.3 时偶尔整段都没读到）
    if "load" in kw:
        # 超时档：单列，打印触发次数；规格允许放出别的歌（不参加「别的歌 = 0」）
        assert to > 0
        print("    超时档触发 4 秒上限：%d 次" % to)
        return
    if fail >= 1.0:
        # 完全读不到识别、音量表读增益之后的值（Windows 读不到时）：歌单换下一首仍然听不到别的歌；单曲循环见连续多首档
        assert not [r for r in fl if r["mode"] == "playlist"]
        assert to == 0
        return
    assert not fl, [(r["mode"], r["foreign"]) for r in fl[:5]]
    bad = [r for r in res if not r["timeout"] and not r["final_ok"]]
    assert not bad, [(r["mode"], r["final"], r["want"]) for r in bad[:5]]


# ---------- 连续多首（复审 1 / 2 / 3） ----------
LOOPS = 6
LONG_SEEDS = 80
# 实测（80 个种子 × 6 首，见 PR 描述；第二轮复审后）：Mac 单曲循环 不断声 0.50%、断声 0.01%，歌单两种都是 0；
# Windows 只有窗口标题：单曲循环 0.41%（4 秒上限 244 / 449 次），歌单 0（上限 8 / 480 次）。阈值 = 实测 + 小余量
MAC_FOREIGN_MAX = {("loop", False): 0.007, ("loop", True): 0.001, ("playlist", False): 0.0, ("playlist", True): 0.0}
TITLE_FOREIGN_MAX = {"loop": 0.006, "playlist": 0.0}
TITLE_CAP_MAX = {"loop": 0.6, "playlist": 0.03}       # 4 秒上限次数 / 过渡次数（第一轮：单曲循环 95%）


def _long_report(name, rs):
    tot = sum(r["total"] for r in rs)
    fr = sum(r["foreign"] for r in rs)
    mutes = [m for r in rs for m in r["mutes"]]
    cuts = [c for r in rs for c in r["cuts"]]
    to = sum(r["timeouts"] for r in rs)
    print("\n[%s] %d 个种子 × ~%d 首，过渡 %d 次：别的歌 %.0f 秒 = 听歌时间的 %.2f%%（有别的歌的种子 %d），4 秒上限 %d 次，"
          "静音 p50=%.2f p95=%.2f max=%.2f 秒，歌尾切掉 p50=%.2f p95=%.2f 秒，final_ok %d/%d"
          % (name, len(rs), LOOPS, sum(r["n"] for r in rs), fr, 100 * fr / tot, sum(r["foreign"] > 0 for r in rs), to,
             _pctl(mutes, .5), _pctl(mutes, .95), max(mutes or [0]), _pctl(cuts, .5), _pctl(cuts, .95),
             sum(r["final_ok"] for r in rs), len(rs)))
    return fr / tot, to, mutes


@pytest.mark.parametrize("cut", [False, True], ids=["noncut", "cut"])
@pytest.mark.parametrize("mode", ["loop", "playlist"])
def test_mac_multi_song(monkeypatch, quiet_logs, mode, cut):
    """Mac（读不到识别，音量表读 tap 增益之前的值）：连放 6 首、整段听歌时间里别的歌的占比。
    网易云「换歌加载时先断声」（cut）和「不断声」两种都测（George 真机确认是哪一种）。"""
    rs = []
    for seed in range(LONG_SEEDS):
        with monkeypatch.context() as mp:
            rs.append(run_long(mp, seed, mode, LOOPS, mac=True, cut=cut))
    share, to, mutes = _long_report("Mac %s %s" % (mode, "断声" if cut else "不断声"), rs)
    assert share <= MAC_FOREIGN_MAX[(mode, cut)]
    assert to == 0 and max(mutes) <= audio.XF_CAP + 2 * DT
    assert all(r["final_ok"] for r in rs)


@pytest.mark.parametrize("mode", ["loop", "playlist"])
def test_windows_title_only_multi_song(monkeypatch, quiet_logs, mode):
    """Windows 只有窗口标题（系统媒体控制读不到）：连放 6 首。复审 3：单曲循环不再每次都撞 4 秒上限。"""
    rs = []
    for seed in range(LONG_SEEDS):
        with monkeypatch.context() as mp:
            rs.append(run_long(mp, seed, mode, LOOPS, mac=False, title_only=True))
    share, to, mutes = _long_report("Windows 只有窗口标题 %s" % mode, rs)
    n = sum(r["n"] for r in rs)
    assert share <= TITLE_FOREIGN_MAX[mode]
    assert to <= TITLE_CAP_MAX[mode] * n and max(mutes) <= audio.XF_CAP + 2 * DT
    assert all(r["final_ok"] for r in rs)



# ---------- 第二轮复审 1 / 3：歌里有安静段、开头 / 结尾安静 ----------
# 每一遍（我们的歌）随机：开头 0–1.5 秒没声、2–9 秒处一段 0.1–0.5 秒没声、结尾 0–2 秒没声（SimNetEase quiet=True）。
# 实测（80 个种子 × 6 首，见 PR 描述「第二轮复审」）：Mac 单曲循环 不断声 0.57% / 断声 0.22%，歌单 0.04% / 0.00%；
# Windows 只有窗口标题 单曲循环 0.96% / 歌单 0.05%；Windows 系统媒体控制 0 / 0。第二轮之前：Mac 单曲循环 5.1%，歌单 0.5%，
# 窗口标题单曲循环 2.2%。阈值 = 实测 + 小余量。final_ok：Mac 单曲循环有 1–2 个种子结束时网易云在放别的歌（结尾安静、估计又早了 3 秒以上，
# 恢复后的没声监视已经关了），允许 ≤ 3 个
QUIET_FOREIGN_MAX = {("mac", "loop", False): 0.007, ("mac", "loop", True): 0.003, ("mac", "playlist", False): 0.0007,
                     ("mac", "playlist", True): 0.0003, ("title", "loop", False): 0.011, ("title", "playlist", False): 0.001,
                     ("win", "loop", False): 0.0, ("win", "playlist", False): 0.0}


@pytest.mark.parametrize("which,mode,cut", [("mac", "loop", False), ("mac", "loop", True), ("mac", "playlist", False),
                                            ("mac", "playlist", True), ("title", "loop", False), ("title", "playlist", False),
                                            ("win", "loop", False), ("win", "playlist", False)],
                         ids=["mac-loop-noncut", "mac-loop-cut", "mac-pl-noncut", "mac-pl-cut", "title-loop", "title-pl",
                              "win-loop", "win-pl"])
def test_quiet_gaps_multi_song(monkeypatch, quiet_logs, which, mode, cut):
    rs = []
    for seed in range(LONG_SEEDS):
        with monkeypatch.context() as mp:
            rs.append(run_long(mp, seed, mode, LOOPS, mac=which == "mac", cut=cut, title_only=which == "title", quiet=True))
    share, to, mutes = _long_report("安静段 %s %s %s" % (which, mode, "断声" if cut else "不断声"), rs)
    assert share <= QUIET_FOREIGN_MAX[(which, mode, cut)]
    assert max(mutes) <= audio.XF_CAP + 2 * DT
    if which == "mac":
        assert to == 0
    assert sum(not r["final_ok"] for r in rs) <= (3 if mode == "loop" else 0)


@pytest.mark.parametrize("mode", ["loop", "playlist"])
def test_mac_onset_unmute_flag(monkeypatch, quiet_logs, mode):
    """第二轮复审 9：XF_MAC_ONSET_UNMUTE（默认关）。网易云换歌加载时先断声（cut）：开着时歌单换下一首的静音 p50 3.03 → 1.62 秒，
    别的歌仍是 0；单曲循环几乎不变（多半是网易云停下 / 自己从头放，看不到「有声 → 没声」）。不断声时开着会放出别的歌（歌单 0.14%），
    所以要 George 真机确认后才打开。"""
    res = {}
    for flag in (False, True):
        for cut in (True, False):
            monkeypatch.setattr(audio, "XF_MAC_ONSET_UNMUTE", flag)
            rs = []
            for seed in range(LONG_SEEDS):
                with monkeypatch.context() as mp:
                    rs.append(run_long(mp, seed, mode, LOOPS, mac=True, cut=cut))
            res[(flag, cut)] = _long_report("Mac %s 出声即恢复=%s %s" % (mode, flag, "断声" if cut else "不断声"), rs)
    (s_off, _, m_off), (s_on, to_on, m_on) = res[(False, True)], res[(True, True)]
    assert to_on == 0 and s_on <= s_off + 0.0002
    if mode == "playlist":
        assert s_on == 0.0 and _pctl(m_on, .5) < 2.0 < _pctl(m_off, .5)
        assert res[(True, False)][0] > 0.0          # 不断声时开着会放出别的歌：默认关的原因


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
