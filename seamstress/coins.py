"""SS币（E.6）、手续费、贷款（E.6b）与定稿常量（E.6c）。`coins.json`，原子写，线程锁。

- 一天以本地 07:00 为界：`day = (now − 7h).date()`，每次读写前检查换日（换日时清零今日计数、补算利息、
  运行中跨过 07:00 补发当天启动币）。
- 余额是整数、永不为负；欠款单独记在 `loan`。无账本、无签名（用户确认不需要防作弊）。
- 内部流水 `log` 最多 200 条；会改余额的条目满足 `bal == 上一条 bal + amount`；`loan_interest` / `loan_debt`
  只改欠款，`bal` 不变（`DEBT_ONLY_KINDS`）；押注 / 借款条目带 `round`。界面用的是 `display_rows()` 生成的
  显示行（净输赢，E.6 Amendment 7 / gate P2 第 2 条），`coin_events` 同一口径。
- 业务错误抛 `CoinError(code, **extra)`，`app.envelope` 与 `ApiError` 一样包成 `{ok:false,error,extra}`。

押注结算算法（bets.py）、名人堂目录与单挑（fame.py，P5）、接口接线（app.py，P4d）不在本文件；
本文件给它们提供：`take_stake` / `settle_round`（escrow + 借款）、`bet_fee`、`buy_title`、`meta_view`。
"""
from __future__ import annotations

import copy
import datetime as _dt
import json
import logging
import math
import os
import threading
import time

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- E.6c 定稿常量（tests/test_econ_p2.py 断言）
RESET_HOUR = 7
START = 1200                      # 新安装开张礼
LEGACY_BASE = 1200                # 老裁缝礼包底数
LEGACY_CAP = 2000                 # 老裁缝礼包封顶
LAUNCH = 10                       # 每日启动
TAROT = 5                         # 塔罗发牌
MUSIC = 2                         # 每满 10 分钟真实播放
MUSIC_SEC = 600
MUSIC_CAP = 10
PARTY_GAME = 8                    # 开黑打完一局
PARTY_GAME_CAP = 40
TAROT_MAJORS = 22                 # 牌号 0–21 = 大阿卡纳（library.ARCANA）
RAGS_LOW, RAGS_HIGH = 10, 2000    # B.12.4 hx_rags_riches
DAILY = {"launch": (LAUNCH, LAUNCH), "tarot": (TAROT, TAROT), "music": (MUSIC, MUSIC_CAP),
         "party_game": (PARTY_GAME, PARTY_GAME_CAP)}          # id -> (每次数额, 每日上限)
TIERS = ("silver", "gold", "prism")
UNLOCK = {"personal": {"silver": 2, "gold": 6, "prism": 30},  # 含首次隐藏称号、首次组排称号、英雄收集静态 23 个
          "team": {"silver": 1, "gold": 4, "prism": 20},
          "champion": {"silver": 0, "gold": 2, "prism": 12},
          "hidden": {"silver": 5, "gold": 15, "prism": 60},   # B.0.10 手写隐藏，不论种类
          "friend": {"silver": 0, "gold": 0, "prism": 0}}     # 每好友里程碑（B.13.8）
FLAGSHIP = 100
FLAGSHIP_IDS = ("games_2000", "pentas_50", "champs_150", "role_all_100", "ach_found_3000", "fr_games_300",
                "coin_perfect", "app_launch_100", "sp_anniversary", "fame_buy_all")
MIN_STAKE = 10
MAX_STAKE = 300                   # 单盘本金上限
ROUND_NET_1K = 1000              # 主线 3 ④a coin_round_1k：一局（押注 + 单挑）净赢门槛
MARKETS = ("dmg", "tank", "both")
BET_FEE = 0.05                    # 每个赢家每个盘口净赢的 5%，向下取整，最少 1，不超过净赢（单挑共用）
BET_FEE_MIN = 1
LOAN_BASE = 200
LOAN_PER_TITLE = (20, 60, 150)    # 白银 / 黄金 / 棱彩 名人堂称号
LOAN_PER_ACH = (0.2, 0.5, 2)      # 白银 / 黄金 / 棱彩 已解锁成就
LOAN_CAP = 1500
LOAN_FEE = 1                      # 同局赢回的象征性手续费
LOAN_RATE = 0.10                  # 单利 / 天，07:00
LOAN_INTEREST_CAP = 0.5           # × 原始本金 orig
LOAN_GRACE_SEC = 3600             # 欠款形成不足 1 小时的那次换日不计息
AUTO_REPAY = 0.5                  # 正收入的 50% 先还欠款
ONE_LOAN = True                   # 有欠款不能再借
FAME_TOTAL = 105                  # 名人堂称号总数（分层版加了乱斗之王；fame_catalog 数量一致性在 import 时核对）
LOG_MAX = 200
EVENTS_MAX = 50

DEBT_ONLY_KINDS = ("loan_interest", "loan_debt")   # 只动欠款、不动余额的流水

# 整数化的比例（避免浮点误差）：LOAN_PER_ACH × 10、LOAN_RATE × 100、BET_FEE × 100
_ACH_X10 = tuple(int(round(x * 10)) for x in LOAN_PER_ACH)
_RATE_PCT = int(round(LOAN_RATE * 100))
_FEE_PCT = int(round(BET_FEE * 100))


class CoinError(Exception):
    """业务错误，形状与 `app.ApiError` 相同：`code` + `extra`（app.envelope 两者都接）。"""

    def __init__(self, code: str, **extra):
        super().__init__(code)
        self.code = str(code)
        self.extra = extra


# ---------------------------------------------------------------- 纯函数

def day_key(t: float | None = None) -> str:
    """本地 07:00 为界的日期键（06:59 还算前一天）。按本地**墙钟**相减（E.6 Amendment 7 / gate P2 第 8 条）：
    `datetime.fromtimestamp(t) − 7 小时` 的日期，夏令时切换那天也在本地 07:00 换日。friends.day_key 复用本函数。"""
    t = time.time() if t is None else t
    return (_dt.datetime.fromtimestamp(t) - _dt.timedelta(hours=RESET_HOUR)).date().isoformat()


def boundary_t(day: str) -> float:
    """`day` 这一天开始的时刻（本地墙钟 day 07:00）的 unix 秒，与 day_key 同口径。"""
    y, m, d = (int(x) for x in day.split("-"))
    return _dt.datetime(y, m, d, RESET_HOUR).timestamp()


def next_boundary_t(t: float) -> float:
    d = _dt.date.fromisoformat(day_key(t)) + _dt.timedelta(days=1)
    return boundary_t(d.isoformat())


def bet_fee(net_win: int) -> int:
    """E.6 / E.7：赢家在一个盘口的净赢（Σ pairs）的 5%，向下取整，最少 1 枚，不超过净赢；没赢到币 → 0。"""
    net_win = int(net_win or 0)
    if net_win <= 0:
        return 0
    return min(net_win, max(BET_FEE_MIN, net_win * _FEE_PCT // 100))


def unlock_reward(kind: str, rarity: str, *, handwritten: bool = False, ach_id: str = "") -> int:
    """解锁奖励表（E.6 v3）：旗舰棱彩 100 取代档位奖励；手写隐藏 5/15/60 不论种类；其余按 种类 × 档。"""
    if ach_id and ach_id in FLAGSHIP_IDS:
        return FLAGSHIP
    if rarity not in TIERS:
        return 0
    if handwritten:
        return UNLOCK["hidden"][rarity]
    return UNLOCK.get(kind, {}).get(rarity, 0)


def legacy_amount(backfill_total: int) -> int:
    """老裁缝礼包 = 1200 + 迁移补解锁折算的一半（向下取整），封顶 2000。"""
    return min(LEGACY_CAP, LEGACY_BASE + max(0, int(backfill_total)) // 2)


def loan_limit(titles=(0, 0, 0), achs=(0, 0, 0)) -> tuple[int, dict]:
    """E.6b 额度：min(1500, 200 + 20·白银称号 + 60·黄金称号 + 150·棱彩称号
    + floor(0.2·白银成就 + 0.5·黄金成就 + 2·棱彩成就))。返回 (limit, parts)，parts 给 UI 分项。"""
    t = [max(0, int(x or 0)) for x in (tuple(titles) + (0, 0, 0))[:3]]
    a = [max(0, int(x or 0)) for x in (tuple(achs) + (0, 0, 0))[:3]]
    pt = sum(n * w for n, w in zip(t, LOAN_PER_TITLE))
    pa = sum(n * w for n, w in zip(a, _ACH_X10)) // 10
    return min(LOAN_CAP, LOAN_BASE + pt + pa), {"base": LOAN_BASE, "titles": pt, "achievements": pa}


def interest_cap(orig: int) -> int:
    """这笔欠款最多计多少利息：floor(原始本金 × 50%)。"""
    return int(orig * LOAN_INTEREST_CAP)


def interest_charge(principal: int, interest_total: int, orig: int) -> int:
    """一次 07:00 计息：剩余本金的 10% 向上取整，受"这笔欠款**累计计过的利息** interest_total ≤ 原始本金 × 50%"
    封顶（E.6b Amendment 7 / gate P2 第 1 条；还掉利息不减 interest_total，所以自动还款不会让封顶失效）。"""
    if principal <= 0:
        return 0
    add = -(-principal * _RATE_PCT // 100)
    return max(0, min(add, interest_cap(orig) - interest_total))


def loan_settle(pending: int, back: int, net: int, void: bool = False) -> dict:
    """E.6b 同局结算（纯函数）。pending = 本局借款；back = 本局返还给我的币（Σ stake + delta，含单挑）；
    net = Σ delta（已扣手续费）。返回 {kind, repay, fee, debt, to_bal}：
      1. 退还 / 作废 → loan_void：用返还的币注销借款，0 手续费；
      2. net > 0 → loan_clean：从 back 扣本金 + 1 枚手续费；
      3. 其它 → back 先还本金（能还多少还多少），剩余本金转欠款（loan_debt；全还上了记 loan_repay）。"""
    L, back, net = max(0, int(pending)), max(0, int(back)), int(net)
    if L <= 0:
        return {"kind": "", "repay": 0, "fee": 0, "debt": 0, "to_bal": back}
    if void:
        r = min(back, L)
        return {"kind": "loan_void", "repay": r, "fee": 0, "debt": 0, "to_bal": back - r}
    if net > 0:
        pay = min(back, L + LOAN_FEE)
        r = min(pay, L)
        rest = L - r            # back ≥ stake + net > L，正常不会有剩余
        return {"kind": "loan_clean", "repay": r, "fee": pay - r, "debt": rest, "to_bal": back - pay}
    r = min(back, L)
    rest = L - r
    return {"kind": "loan_debt" if rest else "loan_repay", "repay": r, "fee": 0, "debt": rest, "to_bal": back - r}


# ---------------------------------------------------------------- 显示行（E.6 Amendment 7 / gate P2 第 2 条）

_ROW_KEYS = ("t", "kind", "amount", "bal", "zh", "en")
_CLOSE = {"bet": ("bet_settle", "bet_refund"), "duel": ("duel_settle", "duel_refund")}


def _row(e: dict, **over) -> dict:
    r = {k: e[k] for k in _ROW_KEYS if k in e}
    if e.get("round"):
        r["round"] = e["round"]
    r.update(over)
    return r


def _grp(kind: str) -> str:
    if kind.startswith("duel_"):
        return "duel"
    if kind.startswith("loan_"):
        return "loan"
    return "bet"


def display_rows(log: list) -> list:
    """内部流水（旧 → 新）→ 界面 / Discord 用的显示行（旧 → 新）。界面一律显示净输赢，不把退回的本金算成收入：
    - 已结算的 round 合成一行 `bet_settle`：amount = 本局各盘 Σ(delta + fee)（押 50 毛赢 80 → +80；全输 → −50），
      `fee` = Σ手续费，`bal` = 这个 round 最后一条内部流水之后的余额，带 `round`；不单独显示 `bet_fee`。
    - 整局退还 / 作废 → 一行 `bet_refund`，amount 0（数字只在文案里）。
    - 还没结算的 round：`bet` 行照常 −本金，加 `pending: true`。
    - 同 round 的 `loan_take` / `loan_void` / 还本金的 `loan_repay` 不显示；`loan_clean` 只显示手续费 −1；
      `loan_debt` 照常显示为欠款行（不改余额）。
    - 单挑（P5）同理：一行 `duel_settle`（毛利或输掉的注，`fee` = `duel_fee`）/ `duel_refund`（amount 0）；
      没结算的 `duel_stake` 带 `pending: true`。同一 round 里押注与单挑各自一行，round 最后一行的 `bal` 是收尾后的余额。"""
    last_of, close_of, last_r = {}, {}, {}
    for i, e in enumerate(log):
        r = e.get("round")
        if not r:
            continue
        g = _grp(e["kind"])
        last_of[(r, g)] = i
        last_r[r] = i
        if g != "loan" and e["kind"] in _CLOSE[g]:
            close_of[(r, g)] = i
    closed_r: dict = {}
    for (r, _g), i in close_of.items():
        closed_r[r] = max(closed_r.get(r, -1), i)
    out = []
    for i, e in enumerate(log):
        r, k = e.get("round"), e["kind"]
        if not r:
            out.append(_row(e))
            continue
        g = _grp(k)
        if g == "loan":
            closed = r in closed_r
            if k == "loan_take" or (closed and k in ("loan_void", "loan_repay")):
                continue
            out.append(_row(e, amount=-int(e.get("fee", LOAN_FEE))) if closed and k == "loan_clean" else _row(e))
            continue
        key = (r, g)
        if key in close_of and i <= last_of[key]:
            if i == close_of[key]:
                bal = log[last_r[r]]["bal"] if i == closed_r[r] else log[last_of[key]]["bal"]
                if k in ("bet_settle", "duel_settle"):
                    out.append(_row(e, amount=int(e.get("gross", e["amount"])), fee=int(e.get("fee", 0)), bal=bal))
                else:
                    out.append(_row(e, amount=0, bal=bal))
        elif k in ("bet", "duel_stake"):
            out.append(_row(e, pending=True))
        else:
            out.append(_row(e))
    return out


# ---------------------------------------------------------------- 存储结构

def _empty_escrow() -> dict:
    return {"round": "", "dmg": 0, "tank": 0, "both": 0, "t": 0}


def _empty_loan() -> dict:
    return {"pending": None, "principal": 0, "interest": 0, "interest_total": 0, "orig": 0, "since": 0, "last_charge_day": "",
            "stats": {"loans": 0, "clean": 0, "max_hits": 0, "capped": 0, "comeback": 0}}


def _empty_today() -> dict:
    return {"launch": 0, "tarot": 0, "music_sec": 0, "music": 0, "party_game": 0, "unlock": 0}


def _empty(day: str) -> dict:
    return {"v": 1, "balance": 0, "peak": 0, "day": day,
            "gift": 0,                 # P5（Amendment 7 / gate P4d）：welcome() 实际发的礼包金额
            "peak_earned": 0,          # P5：历史最高的（余额 − 当前欠款 − gift），下限 0（coin_peak_* 用）
            "today": _empty_today(),
            "streaks": {"launch_last": "", "launch_run": 0, "tarot_last": "", "tarot_run": 0, "tarot_days": 0,
                        # P4b（B.12.4 hx_fated / hx_midnight_tarot）：最近 3 天发到的大阿卡纳、00:00–04:00 发牌次数
                        "tarot_cards": {}, "tarot_midnight": 0},
            "rags": {"low": False, "done": False},      # P4b（hx_rags_riches）：余额被花到 ≤ 10 过 / 之后无欠款回到 ≥ 2000
            "music_total_sec": 0,
            "escrow": _empty_escrow(),
            "stats": {"bets": 0, "won": 0, "gain": 0, "both_won": 0, "refunds": 0, "fees": 0},
            "today_net": {"day": day, "bets": 0, "duels": 0},
            # 主线 3 ④a（coin_round_1k）：当前 round 的押注 + 单挑净额（扣手续费后），round 收尾时 ≥ 1,000 记一次
            "round_net": {"round": "", "net": 0, "hit": False, "n1k": 0},
            "log": [],
            "legacy_done": False,
            "loan": _empty_loan(),
            "fame": {"owned": [], "equipped": "", "holds": {}, "escrow": None,
                     "stats": {"won": 0, "lost": 0, "hold_days": [], "bought": 0}}}


def _fill(d: dict, base: dict) -> dict:
    """缺键按默认补（嵌套 dict 一层层补），不覆盖已有值。"""
    for k, v in base.items():
        if k not in d:
            d[k] = copy.deepcopy(v)
        elif isinstance(v, dict) and isinstance(d[k], dict) and k not in ("holds", "pending"):
            _fill(d[k], v)
    return d


def _gift_from(d: dict) -> int:
    """缺 gift 字段时：流水里 start / legacy 行的金额；流水已被截掉但记着发过开张礼 → START；都没有 → 0。"""
    for e in d.get("log") or ():
        if isinstance(e, dict) and e.get("kind") in ("start", "legacy"):
            return max(0, int(e.get("amount", 0) or 0))
    return START if d.get("welcome") == "start" else 0


class Coins:
    """`coins.json`（`config.app_dir()`）。所有公开方法：加锁 → 换日检查 → 改 → 原子写。

    clock：可注入的时钟（测试用）；limit_source：返回 ((白银, 黄金, 棱彩) 名人堂称号数, (白银, 黄金, 棱彩) 已解锁成就数)
    的回调，由 app 接上（P4c / P5）；没接时按新人 200 算。"""

    def __init__(self, path: str, clock=time.time, limit_source=None):
        self.path = path
        self.clock = clock
        self.limit_source = limit_source
        self.lock = threading.RLock()
        self.seq = 0                      # 币事件序号（state.coin_seq，只在内存）
        self.events: list[dict] = []
        self._launched = False            # 本进程调用过 launch()：运行中跨 07:00 自动补发
        self._music_dirty = 0             # 上次落盘以来只在内存里累加的听歌秒数
        self._saved_t = clock()           # 上次落盘的时刻（music_tick 满 60 秒落盘）
        self.meta_due = False             # P4d：落盘过（币事件 / 发牌 / 听歌秒数落盘）→ App 要跑一次 META（take_meta）
        self.roll_snaps: list[dict] = []  # P4d：07:00 换日清零 today 之前的 meta_view（用旧一天的值跑 META，gate P4b）
        self.fresh = not os.path.exists(path)
        with self.lock:
            self.data = self._load()
            if self._roll():
                self._save()

    # ---- 存储 ----
    def _load(self) -> dict:
        now_day = day_key(self.clock())
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict) or not isinstance(d.get("balance"), int) or d["balance"] < 0:
                raise ValueError("bad coins.json")
        except FileNotFoundError:
            return _empty(now_day)
        except Exception:
            log.warning("coins.json 读不了，备份后重建", exc_info=True)
            try:
                os.replace(self.path, self.path + f".bad-{int(time.time())}")
            except OSError:
                pass
            return _empty(now_day)
        no_gift = "gift" not in d
        d = _fill(d, _empty(d.get("day") or now_day))
        if no_gift:                    # 2.0.2 早期的 coins.json 没有 gift：从流水的 start / legacy 行补（P5）
            d["gift"] = _gift_from(d)
        return d

    def _peak(self) -> None:
        """peak_earned = max(peak_earned, 余额 − 当前欠款 − gift)，下限 0（Amendment 7 / gate P4d）。
        在每次落盘时取：同一操作里的借款与下注都已算完，借来的币没有被算成"赚到"。round 级收尾（P5）把一局拆成
        押注 / 单挑两次落盘，中间那次本局借款（pending）已回到余额却还不是欠款，所以也一并减掉。"""
        d = self.data
        p = d["loan"].get("pending") or {}
        lent = int(p.get("amount", 0) or 0)       # 还没收尾的本局借款（押注已结算、单挑未结算时它在余额里）
        d["peak_earned"] = max(0, int(d.get("peak_earned", 0) or 0),
                               d["balance"] - self._debt() - lent - int(d.get("gift", 0) or 0))

    def _save(self) -> None:
        self._peak()
        self._music_dirty = 0
        self.meta_due = True
        self._saved_t = self.clock()
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, separators=(",", ":"))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except OSError:
            log.warning("保存 SS币失败", exc_info=True)

    # ---- 流水与余额 ----
    def _log(self, kind: str, amount: int, zh: str, en: str, t: float | None = None, *, rnd: str = "",
             extra: dict | None = None, event: bool = True) -> None:
        """内部流水（E.6 Amendment 7 / gate P2 第 1 条）：amount = 余额变化；押注 / 借款相关条目带 `round`。
        event=False：不发 coin_events（同局借款、注销、还本金、结算的内部条目，结算另发一条合并事件）。"""
        d = self.data
        e = {"t": int(self.clock() if t is None else t), "kind": kind, "amount": int(amount),
             "bal": d["balance"], "zh": zh, "en": en}
        if rnd:
            e["round"] = rnd
        if extra:
            e.update(extra)
        d["log"].append(e)
        if len(d["log"]) > LOG_MAX:
            d["log"] = d["log"][-LOG_MAX:]
        if event and kind not in DEBT_ONLY_KINDS and amount:
            self._event(kind, int(amount))

    def _event(self, kind: str, amount: int, **extra) -> None:
        self.seq += 1
        self.events = (self.events + [{"seq": self.seq, "amount": int(amount), "kind": kind, **extra}])[-EVENTS_MAX:]

    def _move(self, amount: int, kind: str, zh: str, en: str, *, rnd: str = "", extra: dict | None = None,
              event: bool = True) -> None:
        """改余额并写一条流水。调用方保证余额不会变负。"""
        d = self.data
        nb = d["balance"] + int(amount)
        if nb < 0:                         # 防御：余额永不为负
            raise CoinError("insufficient", need=-nb)
        d["balance"] = nb
        d["peak"] = max(d.get("peak", 0), nb)
        if amount < 0 and nb <= RAGS_LOW:       # 只认"花掉 / 输掉"到 ≤ 10；新安装开张礼之前的 0 不算
            d["rags"]["low"] = True
        self._log(kind, amount, zh, en, rnd=rnd, extra=extra, event=event)
        self._rags_check()

    def _rags_check(self) -> None:
        r = self.data["rags"]
        if r["low"] and not r["done"] and self.data["balance"] >= RAGS_HIGH and self._debt() == 0:
            r["done"] = True

    def _debt(self) -> int:
        ln = self.data["loan"]
        return ln["principal"] + ln["interest"]

    def _repay(self, r: int, kind: str, zh: str, en: str) -> int:
        """从余额还欠款 r：先利息后本金（interest_total 不减）。还清后清空 orig / since / interest_total。返回实还数。"""
        ln = self.data["loan"]
        r = max(0, min(int(r), self._debt(), self.data["balance"]))
        if r <= 0:
            return 0
        ri = min(r, ln["interest"])
        ln["interest"] -= ri
        ln["principal"] -= r - ri
        self._move(-r, kind, zh, en)
        if self._debt() <= 0:
            ln.update(principal=0, interest=0, interest_total=0, orig=0, since=0, last_charge_day="")
        return r

    def _income(self, amount: int, kind: str, zh: str, en: str) -> int:
        """正收入：先全额入账，再把 50%（向上取整，不超过欠款）自动还欠款（E.6b）。"""
        amount = int(amount)
        if amount <= 0:
            return 0
        self._move(amount, kind, zh, en)
        if self._debt() > 0:
            self._auto_repay(amount)
        return amount

    def _auto_repay(self, income: int) -> int:
        r = min(self._debt(), int(math.ceil(income * AUTO_REPAY)))
        return self._repay(r, "loan_repay", f"自动还款 {r}", f"Auto-repaid {r}")

    # ---- 换日 / 计息 ----
    def _roll(self) -> bool:
        """换日检查：清零今日计数、补算错过的每一个 07:00 的利息、运行中跨 07:00 补发启动币。返回是否有改动。"""
        d = self.data
        now = self.clock()
        today = day_key(now)
        changed = self._charge_interest(today)
        if d.get("day") != today:
            if d.get("day"):
                self.roll_snaps = (self.roll_snaps + [self._meta_view()])[-8:]
            d["day"] = today
            d["today"] = _empty_today()
            d["today_net"] = {"day": today, "bets": 0, "duels": 0}
            changed = True
            if self._launched:
                self._earn_daily("launch")
        return changed

    def _charge_interest(self, today: str) -> bool:
        ln = self.data["loan"]
        if ln["principal"] <= 0 or not ln.get("last_charge_day"):
            return False
        last = _dt.date.fromisoformat(ln["last_charge_day"])
        end = _dt.date.fromisoformat(today)
        if end <= last:
            return False
        total, days, hit_cap = 0, 0, False
        cap = interest_cap(ln["orig"])
        day = last
        while day < end:
            day += _dt.timedelta(days=1)
            b = boundary_t(day.isoformat())
            if b - ln["since"] < LOAN_GRACE_SEC:          # 欠款形成不足 1 小时的那次换日不计（只可能是第一次）
                continue
            add = interest_charge(ln["principal"], ln.get("interest_total", 0), ln["orig"])
            if add > 0:
                ln["interest"] += add
                ln["interest_total"] = ln.get("interest_total", 0) + add
                total += add
                days += 1
                if ln["interest_total"] >= cap:            # 从未到顶 → 到顶：每笔欠款最多一次
                    hit_cap = True
        ln["last_charge_day"] = today
        if total:
            if days > 1:
                self._log("loan_interest", total, f"离线 {days} 天利息 +{total}", f"Interest for {days} days +{total}")
            else:
                self._log("loan_interest", total, f"借款利息 +{total}", f"Loan interest +{total}")
        if hit_cap:
            ln["stats"]["capped"] += 1
            self._log("loan_capped", 0, "利息已到封顶", "Interest reached its cap")
        return True

    def _begin(self) -> None:
        """每次读写前：换日检查；有改动（换日、补算利息、跨 07:00 补发）立即落盘。"""
        if self._roll():
            self._save()

    # ---- 每日规则 ----
    def _earn_daily(self, rule: str, times: int = 1) -> int:
        amount, cap = DAILY[rule]
        t = self.data["today"]
        add = min(amount * times, cap - t[rule])
        if add <= 0:
            return 0
        t[rule] += add
        zh, en = {"launch": ("每日启动", "Daily launch"), "tarot": ("塔罗发牌", "Tarot reading"),
                  "music": ("听歌时长", "Listening time"), "party_game": ("组排一局", "Party game")}[rule]
        if rule == "launch":
            self._streak("launch")
        return self._income(add, rule, zh, en)

    def _streak(self, what: str) -> None:
        s, today = self.data["streaks"], self.data["day"]
        last = s.get(f"{what}_last", "")
        if last == today:
            return
        y = (_dt.date.fromisoformat(today) - _dt.timedelta(days=1)).isoformat()
        s[f"{what}_run"] = s.get(f"{what}_run", 0) + 1 if last == y else 1
        s[f"{what}_last"] = today
        if what == "tarot":
            s["tarot_days"] = s.get("tarot_days", 0) + 1

    def launch(self) -> int:
        """App 启动（每次启动都调用）：当天第一次 +10；之后运行中跨过 07:00 自动再发。"""
        with self.lock:
            self._launched = True
            self._begin()
            got = self._earn_daily("launch")
            self._save()
            return got

    def tarot(self, cards=None) -> int:
        """`tarot_deal` 成功发牌：+5，每日上限 5。

        cards（P4b，可选）= 这次发出的牌号；只记大阿卡纳（0–21），每天一组，保留最近 3 天（hx_fated）。
        本地 00:00–04:00 发牌记一次 `tarot_midnight`（hx_midnight_tarot）。"""
        with self.lock:
            self._begin()
            sk = self.data["streaks"]
            majors = sorted({int(c) for c in (cards or ()) if isinstance(c, int) and 0 <= c < TAROT_MAJORS})
            if majors:
                tc = dict(sk.get("tarot_cards") or {})
                tc[self.data["day"]] = sorted(set(tc.get(self.data["day"]) or []) | set(majors))
                sk["tarot_cards"] = {k: tc[k] for k in sorted(tc)[-3:]}
            if time.localtime(self.clock()).tm_hour < 4:
                sk["tarot_midnight"] = int(sk.get("tarot_midnight", 0) or 0) + 1
            self._streak("tarot")
            got = self._earn_daily("tarot")
            self._save()
            return got

    def music_tick(self, seconds: float) -> int:
        """真正在播放的秒数（App 每秒调用一次，暂停时不调）。今日每满 600 秒 +2，上限 10；按秒累加不重复发。

        只改内存（E.6 Amendment 7 / gate P2 第 9 条）：发币时、距上次落盘满 60 秒时、换日时（_begin）、
        `flush()`（退出时）才落盘，崩溃最多丢 59 秒听歌时长。"""
        with self.lock:
            self._begin()
            sec = max(0, int(seconds))
            t = self.data["today"]
            t["music_sec"] += sec
            self.data["music_total_sec"] = self.data.get("music_total_sec", 0) + sec
            self._music_dirty += sec
            due = min(MUSIC_CAP, (t["music_sec"] // MUSIC_SEC) * MUSIC) - t["music"]
            got = self._earn_daily("music", due // MUSIC) if due > 0 else 0
            if got or self._music_dirty >= 60 or (self._music_dirty and self.clock() - self._saved_t >= 60):
                self._save()
            return got

    def flush(self) -> None:
        """退出时调用（P4d）：把内存里还没落盘的听歌秒数写盘。"""
        with self.lock:
            if self._music_dirty:
                self._save()

    def party_game(self, party_size: int, early_surrender: bool = False) -> int:
        """开黑（≥ 2 人）打完一局：+8，上限 40；提前投降重开（GAME_ENDED_IN_EARLY_SURRENDER）不算。"""
        with self.lock:
            self._begin()
            if int(party_size or 0) < 2 or early_surrender:
                self._save()
                return 0
            got = self._earn_daily("party_game")
            self._save()
            return got

    # ---- 解锁奖励 ----
    def unlocks(self, items, source: str = "game") -> int:
        """一局内"我"的全部首次解锁，合并成一条流水"本局解锁 N 个成就 +X"（不限额）。
        source="meta"（Amendment 7 / gate P4d）：非对局解锁，文案"解锁 N 个成就 +X"，不写"本局"。

        items：[{"id", "kind": personal|team|champion|friend, "rarity", "handwritten": bool}]；
        首次隐藏称号 / 首次组排称号按 personal 传入。迁移时补解锁的不走这里（见 welcome）。"""
        items = list(items or [])
        total = sum(unlock_reward(it.get("kind", ""), it.get("rarity", ""), handwritten=bool(it.get("handwritten")),
                                  ach_id=it.get("id", "")) for it in items)
        with self.lock:
            self._begin()
            if total > 0:
                self.data["today"]["unlock"] += total
                n = len(items)
                zh = f"解锁 {n} 个成就 +{total}" if source == "meta" else f"本局解锁 {n} 个成就 +{total}"
                en = f"{n} achievements unlocked +{total}"
                self._income(total, "unlock", zh, en)
                self._save()
            return total

    # ---- 开张礼 / 老裁缝礼包 ----
    def welcome(self, legacy_backfill=None) -> int:
        """首次启动的一次性礼包，二选一：
        - legacy_backfill is None（新安装）→ 开张礼 +1200（kind start）；
        - 否则（2.0.1 老用户升级）→ 1200 + 迁移补解锁项目按奖励表折算的一半，封顶 2000（kind legacy）；
          补解锁的成就**不再逐个发币**。legacy_backfill = 与 unlocks() 同格式的条目列表。
        已领过（legacy_done）返回 0。"""
        with self.lock:
            self._begin()
            if self.data.get("legacy_done"):
                return 0
            if legacy_backfill is None:
                amount, kind, zh, en = START, "start", "初始赠礼", "Welcome gift"
            else:
                back = sum(unlock_reward(it.get("kind", ""), it.get("rarity", ""),
                                         handwritten=bool(it.get("handwritten")), ach_id=it.get("id", ""))
                           for it in legacy_backfill)
                amount, kind = legacy_amount(back), "legacy"
                zh, en = "老玩家礼包", "Returning player gift"
            self.data["legacy_done"] = True
            self.data["welcome"] = kind
            self.data["gift"] = amount
            self._income(amount, kind, zh, en)
            self._save()
            return amount

    # ---- 额度 ----
    def limit(self) -> tuple[int, dict]:
        titles, achs = (0, 0, 0), (0, 0, 0)
        if self.limit_source:
            try:
                titles, achs = self.limit_source()
            except Exception:
                log.warning("贷款额度来源出错，按新人额度算", exc_info=True)
        return loan_limit(titles, achs)

    def _pending_for(self, rnd: str) -> int:
        p = self.data["loan"].get("pending")
        return int(p["amount"]) if p and p.get("round") == rnd else 0

    def loan_room(self, rnd: str = "") -> int:
        """现在还能借多少：有欠款为 0；否则 limit − 本局已借。"""
        with self.lock:
            self._begin()
            return self._room(rnd)

    def _room(self, rnd: str) -> int:
        if ONE_LOAN and self._debt() > 0:
            return 0
        return max(0, self.limit()[0] - self._pending_for(rnd))

    # ---- 押注 escrow（押注 / 重赛共用的扣款路径）----
    def _debit(self, rnd: str, amount: int, borrow: bool, kind: str, zh: str, en: str) -> int:
        """从余额扣 amount；不够时按 E.6b 借差额。返回本次借了多少。"""
        d = self.data
        bal = d["balance"]
        borrowed = 0
        if bal < amount:
            short = amount - bal
            room = self._room(rnd)
            if not borrow:
                raise CoinError("insufficient", need=short, loan_room=room)
            if ONE_LOAN and self._debt() > 0:
                raise CoinError("in_debt", need=short, loan_room=0)
            if short > room:
                raise CoinError("loan_limit", need=short, loan_room=room)
            ln = d["loan"]
            p = ln.get("pending")
            if not p or p.get("round") != rnd:
                p = {"round": rnd, "amount": 0}
                ln["stats"]["loans"] += 1
            p["amount"] += short
            ln["pending"] = p
            if p["amount"] >= self.limit()[0]:
                ln["stats"]["max_hits"] += 1
            borrowed = short
            self._move(short, "loan_take", f"借款 {short}", f"Borrowed {short}", rnd=rnd, event=False)
        self._move(-amount, kind, zh, en, rnd=rnd)          # 下注照常发负数事件（余额确实减少了）
        return borrowed

    def take_stake(self, rnd: str, market: str, add: int, borrow: bool = False) -> dict:
        """下注 / 加注：把 add 扣进 escrow[market]。余额不够且 borrow=False → insufficient（附 need / loan_room）；
        borrow=True → 只借差额，同局合并成一笔 pending；有欠款 → in_debt；超额度 → loan_limit。
        escrow 里还留着别的 round 的注（没结算的旧局）→ 先整笔退还（借款注销）。"""
        if market not in MARKETS or isinstance(add, bool) or not isinstance(add, int) or add <= 0:
            raise CoinError("bad_amount")
        rnd = str(rnd or "")
        if not rnd:
            raise CoinError("closed")
        with self.lock:
            self._begin()
            esc = self.data["escrow"]
            fe = self.data["fame"].get("escrow") or {}
            for old in {x for x in (esc.get("round"), fe.get("round")) if x and x != rnd}:
                self._void_round(old)
            esc = self.data["escrow"]
            p = self.data["loan"].get("pending")
            if p and p.get("round") != rnd:            # 孤儿借款（对应的注已不在 escrow）：注销
                self.data["loan"]["pending"] = None
            total = esc.get(market, 0) + add
            if total < MIN_STAKE:
                raise CoinError("bad_amount")
            if total > MAX_STAKE:
                raise CoinError("max_stake")
            borrowed = self._debit(rnd, add, borrow, "bet", f"押注 −{add}", f"Bet −{add}")
            esc["round"], esc[market], esc["t"] = rnd, total, int(self.clock())
            self._save()
            return {"balance": self.data["balance"], "borrowed": borrowed,
                    "loan": {"round": rnd, "amount": self._pending_for(rnd)}}

    def settle_round(self, rnd: str, deltas: dict | None, fees: dict | None = None, *, void: bool = False,
                     finish: bool = True) -> dict:
        """结算本机押注 escrow（bets.settle 的输出 → 余额）：deltas = {market: delta（已扣手续费）}，
        fees = {market: fee}；void=True 或 deltas=None → 整局退还。escrow 里有、deltas 里没有的盘口按退还。

        借款按 round 收尾（P5，A.2b Amendment 7 / gate P2）：本局的押注和单挑（含重赛）都结算完以后才做一次
        loan_settle，back / net 取两者之和。finish=True（默认，没有单挑的局）= 结算完立刻收尾；
        有单挑时传 finish=False，再由 settle_duel(…, finish=True) 或 finish_round() 收尾。"""
        with self.lock:
            self._begin()
            out = self._settle(str(rnd or ""), deltas, fees, void=void)
            if finish:
                out["loan"] = self._finish(str(rnd or ""))
                out["balance"] = self.data["balance"]
            self._save()
            return out

    def _settle(self, rnd: str, deltas, fees, void: bool) -> dict:
        d = self.data
        esc = d["escrow"]
        out = {"round": rnd, "back": 0, "net": 0, "fee": 0, "loan": None, "balance": d["balance"]}
        if not rnd or esc.get("round") != rnd:
            return out
        void = void or deltas is None
        deltas, fees = deltas or {}, fees or {}
        back = net = fee_sum = 0
        refunded = 0
        for m in MARKETS:
            s = int(esc.get(m, 0) or 0)
            if s <= 0:
                continue
            dl = 0 if void else max(-s, int(deltas.get(m, 0) or 0))
            fe = 0 if void else max(0, int(fees.get(m, 0) or 0))
            back += s + dl
            net += dl
            fee_sum += fe
            st = d["stats"]
            st["bets"] += 1
            if dl == 0 and fe == 0:
                refunded += 1
                st["refunds"] += 1
            if dl > 0:
                st["won"] += 1
                st["gain"] += dl
                if m == "both":
                    st["both_won"] += 1
            st["fees"] += fe
        void = void or (back > 0 and refunded == sum(1 for m in MARKETS if int(esc.get(m, 0) or 0) > 0))
        gross = net + fee_sum                      # 从输家那里赢到的毛利 / 输掉的本金（显示行的 amount）
        if void:                                   # 整局退还（各盘都无人押中 / 都退）= 作废
            fee_sum = gross = 0
            self._move(back, "bet_refund", f"押注退还 {back}", f"Bets refunded {back}", rnd=rnd,
                       extra={"refund": back}, event=False)
        else:                                      # 结算行总是写（全输时 amount 0），显示行由它合成
            self._move(back + fee_sum, "bet_settle", "押注结算", "Bets settled", rnd=rnd,
                       extra={"gross": gross, "fee": fee_sum}, event=False)
            if fee_sum:
                self._move(-fee_sum, "bet_fee", f"押注手续费 −{fee_sum}", f"Bet fee −{fee_sum}", rnd=rnd, event=False)
        if void:                                   # 每个 round 一条合并事件（A.4 #1 Amendment 7）
            self._event("bet_refund", 0)
        else:
            self._event("bet_settle", gross, fee=fee_sum)
        self._acc(rnd, back, net, void)
        d["today_net"]["bets"] += net
        d["escrow"] = _empty_escrow()
        out.update(back=back, net=net, fee=fee_sum, balance=d["balance"])
        return out

    # ---- round 级借款收尾（P5）----
    def _acc(self, rnd: str, back: int, net: int, void: bool) -> None:
        """本 round 的一部分（押注 / 单挑）结算完：有借款时累加 back / net，等 _finish 一次收尾；
        没有借款时，净赢照常按 50% 自动还旧欠款（有欠款就不可能有本局借款，ONE_LOAN）。"""
        rn = self.data["round_net"]
        if rn.get("round") != rnd:
            rn.update(round=rnd, net=0, hit=False)
        if not void:
            rn["net"] = int(rn.get("net", 0) or 0) + int(net)
        if self._pending_for(rnd):
            a = self.data.get("round_acc")
            if not isinstance(a, dict) or a.get("round") != rnd:
                a = {"round": rnd, "back": 0, "net": 0, "void": True}
            a["back"] += int(back)
            a["net"] += int(net)
            a["void"] = bool(a["void"] and void)
            self.data["round_acc"] = a
        elif net > 0 and self._debt() > 0:
            self._auto_repay(net)

    def finish_round(self, rnd: str) -> dict | None:
        """round 级收尾（押注与单挑都结算完以后调用；没有借款时什么都不做）。返回 loan_settle 的结果或 None。"""
        with self.lock:
            self._begin()
            res = self._finish(str(rnd or ""))
            self._save()
            return res

    def _finish(self, rnd: str) -> dict | None:
        d = self.data
        rn = d["round_net"]
        if rn.get("round") == rnd and not rn.get("hit") and int(rn.get("net", 0) or 0) >= ROUND_NET_1K:
            rn["hit"] = True                       # 同一 round 只记一次（finish_round 可能被叫两次）
            rn["n1k"] = int(rn.get("n1k", 0) or 0) + 1
        a = d.get("round_acc")
        L = self._pending_for(rnd)
        if not L or not isinstance(a, dict) or a.get("round") != rnd:
            return None
        d.pop("round_acc", None)
        back, net, void = int(a["back"]), int(a["net"]), bool(a["void"])
        res = loan_settle(L, back, net, void=void)
        ln = d["loan"]
        if not void and net >= 5 * L:              # B.12.3 loan_comeback：借款那一局（押注 + 单挑）净赢 ≥ 5 × 借款额
            ln["stats"]["comeback"] = ln["stats"].get("comeback", 0) + 1
        pay = res["repay"] + res["fee"]
        if res["kind"] == "loan_void":
            self._move(-pay, "loan_void", f"借款注销 {res['repay']}", f"Loan voided {res['repay']}", rnd=rnd,
                       event=False)
        elif res["kind"] == "loan_clean":
            ln["stats"]["clean"] += 1
            self._move(-pay, "loan_clean", f"借款当局赢回，还本金 {res['repay']} + 手续费 {res['fee']}",
                       f"Loan repaid on the spot: {res['repay']} + {res['fee']} fee", rnd=rnd,
                       extra={"fee": res["fee"]}, event=False)
            if res["fee"]:
                self._event("loan_clean", -res["fee"])
        elif pay:
            self._move(-pay, "loan_repay", f"还借款 {res['repay']}", f"Loan repaid {res['repay']}", rnd=rnd,
                       event=False)
        if res["debt"]:
            now = self.clock()
            if self._debt() <= 0:                  # 新的一笔欠款：累计利息从 0 起
                ln["interest_total"] = 0
            ln["principal"] += res["debt"]
            ln["orig"] = ln["principal"]
            ln["since"] = int(now)
            ln["last_charge_day"] = day_key(now)
            self._log("loan_debt", res["debt"], f"借款 {res['debt']} 转为欠款", f"{res['debt']} of the loan became debt",
                      rnd=rnd)
        ln["pending"] = None
        return res

    def _void_round(self, rnd: str) -> None:
        """兜底：换 round 时旧 round 还有没结算的注（押注 / 单挑）→ 整笔退还并收尾（借款注销）。"""
        if self.data["escrow"].get("round") == rnd:
            self._settle(rnd, None, None, void=True)
        fe = self.data["fame"].get("escrow")
        if isinstance(fe, dict) and fe.get("round") == rnd:
            self._settle_duel(rnd, 0, 0, void=True)
        self._finish(rnd)

    # ---- P6：取消 / 对账 / rebind（E.7 取消规则、M5 对账、B1 round_alias）----
    def escrow_view(self) -> dict:
        """本机 escrow 的只读拷贝：{"round", "dmg", "tank", "both", "duel": {"round","title","amount","rematch"} | None}。"""
        with self.lock:
            self._begin()
            e = dict(self.data["escrow"])
            fe = self.data["fame"].get("escrow")
            e["duel"] = dict(fe) if isinstance(fe, dict) else None
            return e

    def cancel_round(self, rnd: str) -> dict:
        """E.7 取消（锁定前阶段离开窗口 / 中转快照换了 round）：退还该 round 的押注 + 单挑注，借款 pending 注销。
        这是正常取消路径（中转那边由调用方发 amount:0），不经过 take_stake 的换 round 兜底 `_void_round`。
        返回 {"round","bets":{market: 本金},"duel": {"title","amount"} | None}（调用方据此发 amount:0）。"""
        rnd = str(rnd or "")
        with self.lock:
            self._begin()
            esc = self.data["escrow"]
            fe = self.data["fame"].get("escrow")
            out = {"round": rnd, "bets": {}, "duel": None}
            if not rnd:
                return out
            if esc.get("round") == rnd:
                out["bets"] = {m: int(esc.get(m, 0) or 0) for m in MARKETS if int(esc.get(m, 0) or 0) > 0}
                self._settle(rnd, None, None, void=True)
            if isinstance(fe, dict) and fe.get("round") == rnd:
                out["duel"] = {"title": fe.get("title", ""), "amount": int(fe.get("amount", 0) or 0)}
                self._settle_duel(rnd, 0, 0, void=True)
            self._finish(rnd)
            p = self.data["loan"].get("pending")
            if p and p.get("round") == rnd:            # 没有注、只剩借款（不该发生）：直接注销
                self.data["loan"]["pending"] = None
            self._save()
            return out

    def unstake(self, rnd: str, market: str, amount: int) -> int:
        """`bet_unsynced`（M5）：本机已扣、中转没有回显（2 秒）或锁定快照里比本机少 → 把差额从 escrow 退回。
        本局有借款时先注销借款（退回的币先抵 pending），余下回到余额。返回实际退回的本金。"""
        rnd = str(rnd or "")
        with self.lock:
            self._begin()
            esc = self.data["escrow"]
            if not rnd or esc.get("round") != rnd or market not in MARKETS:
                return 0
            amount = max(0, min(int(amount or 0), int(esc.get(market, 0) or 0)))
            if amount <= 0:
                return 0
            esc[market] -= amount
            self._move(amount, "bet_unsynced", f"押注未送达，已退回 {amount}", f"Bet not delivered, {amount} returned",
                       rnd=rnd)
            p = self.data["loan"].get("pending")
            if p and p.get("round") == rnd and p.get("amount", 0) > 0:
                r = min(int(p["amount"]), amount, self.data["balance"])
                if r > 0:
                    p["amount"] -= r
                    self._move(-r, "loan_void", f"借款注销 {r}", f"Loan voided {r}", rnd=rnd, event=False)
                if p["amount"] <= 0:
                    self.data["loan"]["pending"] = None
            if not any(int(esc.get(m, 0) or 0) > 0 for m in MARKETS):
                fe = self.data["fame"].get("escrow")
                if not (isinstance(fe, dict) and fe.get("round") == rnd):
                    self._finish(rnd)
                self.data["escrow"] = _empty_escrow()
            self._save()
            return amount

    def rebind(self, old: str, new: str) -> bool:
        """临时 round `cs-…` 换成真实 gameId（中转 bet_rebind / 本机 round_alias，E.7 v6）：escrow、单挑 escrow、
        本局借款 pending、round 级收尾累加器、流水里的 round 一并改名。"""
        old, new = str(old or ""), str(new or "")
        if not old or not new or old == new:
            return False
        with self.lock:
            self._begin()
            hit = False
            esc = self.data["escrow"]
            if esc.get("round") == old:
                esc["round"], hit = new, True
            fe = self.data["fame"].get("escrow")
            if isinstance(fe, dict) and fe.get("round") == old:
                fe["round"], hit = new, True
            p = self.data["loan"].get("pending")
            if p and p.get("round") == old:
                p["round"], hit = new, True
            a = self.data.get("round_acc")
            if isinstance(a, dict) and a.get("round") == old:
                a["round"], hit = new, True
            rn = self.data.get("round_net")
            if isinstance(rn, dict) and rn.get("round") == old:
                rn["round"], hit = new, True
            for e in self.data["log"]:
                if e.get("round") == old:
                    e["round"] = new
            lh = self.data["fame"].get("lock_holds")
            if isinstance(lh, dict) and old in lh:      # P7 条件 2：锁定时的占有记录随 round 改名
                lh[new] = lh.pop(old)
                hit = True
            if hit:
                self._save()
            return hit

    # ---- P7 条件 2（E.11 裁定 3）：锁定那一刻的今日占有记录落盘，重启后单挑判定仍用它 ----
    LOCK_HOLDS_KEEP = 2

    def lock_holds_put(self, rnd: str, holds: dict) -> bool:
        """第一次看到 round 的锁定快照时写 `fame.lock_holds[round]`（已有就不覆盖；最多 2 个 round）。"""
        rnd = str(rnd or "")
        if not rnd:
            return False
        with self.lock:
            self._begin()
            lh = self.data["fame"].setdefault("lock_holds", {})
            if rnd in lh:
                return False
            lh[rnd] = copy.deepcopy(dict(holds or {}))
            while len(lh) > self.LOCK_HOLDS_KEEP:
                lh.pop(next(iter(lh)))
            self._save()
            return True

    def lock_holds_get(self, rnd: str) -> dict | None:
        with self.lock:
            self._begin()
            h = (self.data["fame"].get("lock_holds") or {}).get(str(rnd or ""))
            return copy.deepcopy(h) if isinstance(h, dict) else None

    def lock_holds_drop(self, *rnds) -> None:
        """结算或退还以后删掉（rebind / eog gameId 的两个名字都可以传）。"""
        with self.lock:
            self._begin()
            lh = self.data["fame"].get("lock_holds")
            if not isinstance(lh, dict):
                return
            hit = [r for r in rnds if r and r in lh]
            for r in hit:
                lh.pop(r, None)
            if hit:
                self._save()

    def fees_today(self) -> int:
        """今天（07:00 界）付掉的押注 + 单挑手续费（币榜卡底"今日手续费"，E.7b）。"""
        with self.lock:
            self._begin()
            t0 = boundary_t(self.data["day"])
            return sum(-int(e.get("amount", 0)) for e in self.data["log"]
                       if e.get("kind") in ("bet_fee", "duel_fee") and float(e.get("t", 0)) >= t0)

    # ---- 单挑（E.11；P5：与押注同一条扣款 / 借款路径，escrow 在 fame.escrow）----
    def duel_stake(self, rnd: str, title: str, amount: int, *, borrow: bool = False, rematch: bool = False) -> dict:
        """把单挑注扣进 fame.escrow（本 round 的总注 = amount，只能加不能减）。强制单挑的自动注由调用方按
        min(基础注, 余额) 算好、borrow=False；重赛注 = rematch_cost，可以借（E.6b，同 take_stake）。
        amount = 0 = 参加争夺但不押币。escrow 里还留着别的 round 的注 → 先整笔退还（兜底，同 take_stake）。"""
        if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
            raise CoinError("bad_amount")
        if amount > MAX_STAKE:
            raise CoinError("max_stake")
        rnd = str(rnd or "")
        if not rnd:
            raise CoinError("closed")
        with self.lock:
            self._begin()
            f = self.data["fame"]
            fe = f.get("escrow")
            for old in {x for x in (self.data["escrow"].get("round"), (fe or {}).get("round")) if x and x != rnd}:
                self._void_round(old)
            fe = f.get("escrow")
            have = int(fe["amount"]) if isinstance(fe, dict) and fe.get("round") == rnd else 0
            if isinstance(fe, dict) and fe.get("round") == rnd and fe.get("title") != title:
                raise CoinError("locked")
            add = amount - have
            borrowed = 0
            if add > 0:
                borrowed = self._debit(rnd, add, borrow, "duel_stake", f"单挑押注 −{add}", f"Duel stake −{add}")
            f["escrow"] = {"round": rnd, "title": str(title), "amount": max(have, amount),
                           "rematch": bool(rematch or (fe or {}).get("rematch") and have)}
            self._save()
            return {"balance": self.data["balance"], "borrowed": borrowed, "amount": f["escrow"]["amount"],
                    "loan": {"round": rnd, "amount": self._pending_for(rnd)}}

    def settle_duel(self, rnd: str, delta: int = 0, fee: int = 0, *, void: bool = False, finish: bool = True) -> dict:
        """单挑结算（fame.duel_settle 里我这一行的 delta / fee → 余额）。void = 作废 / 我弃权：整笔退还。
        finish=True：之后做 round 级借款收尾（押注已先以 finish=False 结算过）。"""
        with self.lock:
            self._begin()
            out = self._settle_duel(str(rnd or ""), delta, fee, void=void)
            if finish:
                out["loan"] = self._finish(str(rnd or ""))
                out["balance"] = self.data["balance"]
            self._save()
            return out

    def _settle_duel(self, rnd: str, delta: int, fee: int, *, void: bool) -> dict:
        d = self.data
        f = d["fame"]
        fe = f.get("escrow")
        out = {"round": rnd, "back": 0, "net": 0, "fee": 0, "loan": None, "balance": d["balance"]}
        if not rnd or not isinstance(fe, dict) or fe.get("round") != rnd:
            return out
        s = int(fe.get("amount", 0) or 0)
        dl = 0 if void else max(-s, int(delta or 0))
        fe_ = 0 if void else max(0, int(fee or 0))
        back = s + dl
        if s > 0 or dl > 0:
            if void or (dl == 0 and fe_ == 0):
                void = True
                self._move(back, "duel_refund", f"单挑退还 {back}", f"Duel stake refunded {back}", rnd=rnd,
                           extra={"refund": back}, event=False)
                self._event("duel_refund", 0)
            else:
                gross = dl + fe_
                self._move(back + fe_, "duel_settle", "单挑结算", "Duel settled", rnd=rnd,
                           extra={"gross": gross, "fee": fe_}, event=False)
                if fe_:
                    self._move(-fe_, "duel_fee", f"单挑手续费 −{fe_}", f"Duel fee −{fe_}", rnd=rnd, event=False)
                self._event("duel_settle", gross, fee=fe_)
            self._acc(rnd, back, dl, void)
        d["today_net"]["duels"] += dl
        f["escrow"] = None
        out.update(back=back, net=dl, fee=fe_, balance=d["balance"])
        return out

    def fame_tx(self, fn):
        """在币的锁里改 coins.json.fame（装备 / 占有记录 / 单挑统计）并落盘；fn(fame_dict) 的返回值原样返回。"""
        with self.lock:
            self._begin()
            out = fn(self.data["fame"])
            self._save()
            return out

    def fame_state(self) -> dict:
        with self.lock:
            self._begin()
            return copy.deepcopy(self.data["fame"])

    # ---- 手动还款 / 购买 ----
    def repay(self, amount=None) -> dict:
        """`loan_repay {"amount"}`（省略 = 全部）。错误码 nothing_owed / insufficient / bad_amount。"""
        with self.lock:
            self._begin()
            debt = self._debt()
            if debt <= 0:
                raise CoinError("nothing_owed")
            if amount is None:
                amount = debt
            if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
                raise CoinError("bad_amount")
            amount = min(amount, debt)
            if self.data["balance"] < amount:
                raise CoinError("insufficient", need=amount - self.data["balance"])
            self._repay(amount, "loan_repay", f"还款 {amount}", f"Repaid {amount}")
            self._save()
            return {"balance": self.data["balance"], "loan": self._loan_view()}

    def buy_title(self, title_id: str, price: int, zh_name: str = "", en_name: str = "") -> int:
        """名人堂称号购买的扣款原语（fame.py 在 P5 先校验目录与解锁条件再调用）：有欠款 → in_debt；
        已拥有 → owned；余额不够 → insufficient（附 need，购买不能借款）。扣款 + owned + 流水一次落盘。"""
        with self.lock:
            self._begin()
            f = self.data["fame"]
            if title_id in f["owned"]:
                raise CoinError("owned")
            if self._debt() > 0:
                raise CoinError("in_debt")
            price = int(price)
            if self.data["balance"] < price:
                raise CoinError("insufficient", need=price - self.data["balance"])
            self._move(-price, "fame_buy", f"购买名人堂称号「{zh_name or title_id}」",
                       f'Bought Hall of Fame title "{en_name or title_id}"')
            f["owned"].append(title_id)
            f["stats"]["bought"] = f["stats"].get("bought", 0) + 1
            self._save()
            return self.data["balance"]

    def grant_titles(self, title_ids, names: dict | None = None) -> list:
        """免费名人堂称号（名人堂分层：装上就有 / 走完教程 / 第 1 局）：没有的加进 owned 并记进 fame.gifts，0 币流水，
        不动余额。已有的跳过（幂等；以前花钱买的照旧算买的）；返回这次新发的 id。names = {id: (zh, en)}（流水文字）。
        发的称号不算"买的"：不计入称号数成就（fame_bought）和贷款额度（CoinHub.limit_source），"拥有全部"照算。"""
        names = names or {}
        with self.lock:
            self._begin()
            f = self.data["fame"]
            new = [t for t in dict.fromkeys(title_ids or ()) if t and t not in f["owned"]]
            for t in new:
                zh, en = names.get(t, (t, t))
                f["owned"].append(t)
                f.setdefault("gifts", []).append(t)
                self._log("fame_gift", 0, f"获得名人堂称号「{zh}」", f'Received Hall of Fame title "{en}"', event=False)
            if new:
                self._save()
            return new

    def fame_migrated(self) -> int:
        """名人堂存档版本：缺省 = 1（三档时代）；分层迁移做完写 2。"""
        with self.lock:
            self._begin()
            return int(self.data["fame"].get("v", 1) or 1)

    def mark_fame_migrated(self, v: int = 2) -> None:
        with self.lock:
            self._begin()
            self.data["fame"]["v"] = int(v)
            self._save()

    # ---- 读接口 ----
    @property
    def balance(self) -> int:
        with self.lock:
            self._begin()
            return self.data["balance"]

    def day(self) -> str:
        """当前的 07:00 日（fame holds 的 day 键）。"""
        with self.lock:
            self._begin()
            return self.data["day"]

    def debt(self) -> int:
        with self.lock:
            self._begin()
            return self._debt()

    def today_net(self) -> dict:
        """今日押注 + 单挑净额（E.7b 的 bal 消息带出）。"""
        with self.lock:
            self._begin()
            return dict(self.data["today_net"])

    def _next_charge_t(self) -> int:
        """下一个**真的会计息**的 07:00（E.6b Amendment 7 / gate P2 第 3 条）：落在 1 小时宽限内的那次跳过；
        没有本金、或这笔欠款的累计利息已到顶时为 0。"""
        ln = self.data["loan"]
        if ln["principal"] <= 0 or ln.get("interest_total", 0) >= interest_cap(ln["orig"]):
            return 0
        b = next_boundary_t(self.clock())
        while b - ln["since"] < LOAN_GRACE_SEC:
            b = next_boundary_t(b + 1)
        return int(b)

    def _loan_view(self) -> dict:
        ln = self.data["loan"]
        lim, parts = self.limit()
        debt = self._debt()
        return {"limit": lim, "debt": debt, "principal": ln["principal"], "interest": ln["interest"],
                "interest_total": ln.get("interest_total", 0) if debt else 0,
                "interest_cap": interest_cap(ln["orig"]) if debt else 0, "rate": LOAN_RATE,
                "next_charge_t": self._next_charge_t() if debt else 0,
                "pending": copy.deepcopy(ln.get("pending")), "parts": parts}

    def loan_view(self) -> dict:
        with self.lock:
            self._begin()
            return self._loan_view()

    def view(self) -> dict:
        """A.4 #5 `coins` 的 data。log 新的在前。"""
        with self.lock:
            self._begin()
            t = self.data["today"]
            tn = self.data["today_net"]
            # UI 刷新 2.2 §3.7：今日净额 = 今日各项赚币 + 押注 / 单挑净输赢（已扣手续费；借款本金不算）。没连中转时组排页账本也能写"今日 ±N"
            today_net = sum(int(t.get(k, 0) or 0) for k in ("launch", "tarot", "music", "party_game", "unlock")) \
                + int(tn.get("bets", 0) or 0) + int(tn.get("duels", 0) or 0)
            return {"balance": self.data["balance"], "day": self.data["day"], "reset_hour": RESET_HOUR, "today_net": today_net,
                    "rules": [{"id": "launch", "amount": LAUNCH, "cap": LAUNCH, "earned": t["launch"]},
                              {"id": "tarot", "amount": TAROT, "cap": TAROT, "earned": t["tarot"]},
                              {"id": "music", "amount": MUSIC, "per_min": MUSIC_SEC // 60, "cap": MUSIC_CAP,
                               "earned": t["music"]},
                              {"id": "party_game", "amount": PARTY_GAME, "cap": PARTY_GAME_CAP, "earned": t["party_game"]},
                              {"id": "unlock", "amounts": {**{k: dict(UNLOCK[k]) for k in ("personal", "team", "champion", "hidden")},
                                                           "flagship": FLAGSHIP}, "earned": t["unlock"]}],
                    "loan": self._loan_view(),
                    "log": display_rows(self.data["log"])[::-1]}

    def state_view(self, cseq: int | None = None) -> dict:
        """A.4 #1 `state` 的轻量字段：coins / debt / coin_seq / coin_events（> cseq 的事件）。"""
        with self.lock:
            self._begin()
            ev = [e for e in self.events if cseq is not None and e["seq"] > int(cseq)]
            return {"coins": self.data["balance"], "debt": self._debt(), "coin_seq": self.seq, "coin_events": ev}

    def meta_view(self) -> dict:
        """META 成就（P4a，B.9）用的只读接口：余额、loan.stats、已购称号数。"""
        with self.lock:
            self._begin()
            return self._meta_view()

    def take_meta(self) -> tuple[list, bool]:
        """P4d：取走"换日前的快照"列表和"落盘过、该跑 META 了"标记（取走即清空）。"""
        with self.lock:
            self._begin()
            snaps, due = self.roll_snaps, self.meta_due
            self.roll_snaps, self.meta_due = [], False
            return snaps, due

    def _meta_view(self) -> dict:
        """meta_view 的锁内版本（不做换日检查）：_roll 在清零 today 之前用它留快照。"""
        self._rags_check()
        f, sk = self.data["fame"], self.data.get("streaks", {})
        return {"balance": self.data["balance"], "peak": self.data.get("peak", 0),
                "peak_earned": int(self.data.get("peak_earned", 0) or 0),
                "loan": dict(self.data["loan"]["stats"]),
                "fame_bought": len(set(f["owned"]) - set(f.get("gifts") or ())),     # 发的免费称号不算
                "fame_owned": len(f["owned"]),
                # P4a（B.9 / B.12.3 META）：单挑胜场、占有天数、陪伴类计数
                "fame_won": int(f["stats"].get("won", 0)), "fame_hold_days": len(f["stats"].get("hold_days") or []),
                "music_sec": int(self.data.get("music_total_sec", 0)),
                "tarot_days": int(sk.get("tarot_days", 0)), "tarot_run": int(sk.get("tarot_run", 0)),
                "launch_run": int(sk.get("launch_run", 0)),
                # P4b（B.12.4 手写隐藏的 META）
                "music_today_sec": int(self.data["today"].get("music_sec", 0)),
                "tarot_fated": int(self._fated()), "tarot_midnight": int(sk.get("tarot_midnight", 0) or 0),
                "rags": int(bool(self.data["rags"]["done"])),
                # 主线 3 ④a：一局押注 + 单挑净赢 ≥ 1,000 的局数（coin_round_1k）
                "round_1k": int(self.data["round_net"].get("n1k", 0) or 0)}

    def _fated(self) -> bool:
        """连续 3 天（07:00 界，截至今天）都发到过同一张大阿卡纳。"""
        tc = self.data["streaks"].get("tarot_cards") or {}
        d = _dt.date.fromisoformat(self.data["day"])
        sets = [set(tc.get((d - _dt.timedelta(days=i)).isoformat()) or ()) for i in range(3)]
        return bool(sets[0] & sets[1] & sets[2])
