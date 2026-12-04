"""SS币测试共用：可拨的本地时钟。"""
import time


def at(y, m, d, hh=12, mm=0, ss=0) -> float:
    return time.mktime((y, m, d, hh, mm, ss, 0, 0, -1))


class Clock:
    def __init__(self, t: float):
        self.t = float(t)

    def __call__(self) -> float:
        return self.t

    def set(self, t: float) -> None:
        self.t = float(t)

    def add(self, sec: float) -> None:
        self.t += sec


def balance_log_ok(data: dict) -> bool:
    """会改余额的流水满足 bal == 上一条 bal + amount；只动欠款的流水 bal 不变。"""
    from seamstress import coins
    prev = None
    for e in data["log"]:
        if prev is not None:
            want = prev if e["kind"] in coins.DEBT_ONLY_KINDS else prev + e["amount"]
            if e["bal"] != want:
                return False
        prev = e["bal"]
    return True
