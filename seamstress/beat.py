"""实时节拍分析：根据正在播放的音乐的音量包络，估计节拍和小节，判断“现在是不是好的切换点”。

输入只是每 20~30 毫秒一个的音量峰值（Mac 由 lolduck 提供，Windows 来自系统音量表），
所以这是近似分析：对节奏清晰的电子、摇滚、管弦战歌效果较好，对自由节奏的音乐会判断为“不确定”。
"""
from __future__ import annotations

import collections
import math

DT = 0.025          # 重采样间隔（秒）
WINDOW = 10.0       # 分析最近 10 秒
MIN_DATA = 4.0      # 至少要有 4 秒数据才开始判断
BEATS_PER_BAR = 4


class BeatTracker:
    def __init__(self):
        self.samples: collections.deque = collections.deque()
        self._cache_t = -1.0
        self._cache = None

    def reset(self):
        self.samples.clear()
        self._cache = None

    def feed(self, t: float, level: float):
        self.samples.append((t, max(0.0, float(level))))
        while self.samples and self.samples[0][0] < t - WINDOW - 1:
            self.samples.popleft()

    # ---------- 分析 ----------
    def _grid(self, now: float):
        if not self.samples or now - self.samples[0][0] < MIN_DATA:
            return None, None
        t0 = max(self.samples[0][0], now - WINDOW)
        n = int((now - t0) / DT)
        env = [0.0] * n
        j = 0
        s = list(self.samples)
        last = 0.0
        for i in range(n):
            ti = t0 + i * DT
            peak = None
            while j < len(s) and s[j][0] <= ti + DT / 2:
                if s[j][0] >= ti - DT / 2:
                    peak = s[j][1] if peak is None else max(peak, s[j][1])
                last = s[j][1]
                j += 1
            env[i] = math.sqrt(peak if peak is not None else last)  # 压缩动态范围
        return t0, env

    def analyze(self, now: float):
        """返回 dict(period, downbeat_time, confidence, quiet) 或 None。每 0.2 秒最多算一次。"""
        if self._cache is not None and now - self._cache_t < 0.2:
            return self._cache
        self._cache_t = now
        t0, env = self._grid(now)
        if env is None or len(env) < 80:
            self._cache = None
            return None
        n = len(env)
        onset = [0.0] + [max(0.0, env[i] - env[i - 1]) for i in range(1, n)]
        energy = sum(o * o for o in onset)
        if energy <= 1e-9:
            self._cache = None
            return None
        lag_min, lag_max = int(0.33 / DT), int(1.0 / DT)     # 60~180 BPM
        scores = {}
        for lag in range(lag_min, lag_max + 1):
            scores[lag] = sum(onset[i] * onset[i - lag] for i in range(lag, n)) / energy
        best = max(scores, key=scores.get)
        vals = sorted(scores.values())
        median = vals[len(vals) // 2] or 1e-9
        confidence = scores[best] / median
        # 节拍相位
        phase_scores = [sum(onset[i] for i in range(p, n, best)) for p in range(best)]
        p = max(range(best), key=lambda k: phase_scores[k])
        # 小节相位：4 拍里哪一拍最重
        bar = best * BEATS_PER_BAR
        bar_scores = []
        for k in range(BEATS_PER_BAR):
            start = p + k * best
            bar_scores.append(sum(onset[i] for i in range(start % bar, n, bar)))
        k = max(range(BEATS_PER_BAR), key=lambda x: bar_scores[x])
        d0 = (p + k * best) % bar
        last_down = d0 + ((n - 1 - d0) // bar) * bar
        downbeat_time = t0 + last_down * DT
        recent = env[-12:]
        median_env = sorted(env)[n // 2] or 1e-9
        quiet = (sum(recent) / len(recent)) < 0.35 * median_env
        self._cache = {"period": best * DT, "bar": bar * DT, "downbeat": downbeat_time,
                       "confidence": confidence, "quiet": quiet}
        return self._cache

    def is_cut_point(self, now: float, tolerance: float = 0.09):
        """True = 现在是小节开头（或音乐停顿处）；False = 不是；None = 数据不足或节奏不清楚。"""
        a = self.analyze(now)
        if a is None:
            return None
        if a["quiet"]:
            return True
        if a["confidence"] < 1.6:
            return None
        bar = a["bar"]
        nxt = a["downbeat"] + bar * math.ceil((now - a["downbeat"]) / bar - 1e-9)
        prev = nxt - bar
        return min(abs(now - nxt), abs(now - prev)) <= tolerance
