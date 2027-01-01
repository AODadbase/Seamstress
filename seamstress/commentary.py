"""每人一句短评（2.1.0 R210 round 3，ui-spec v6 §2.6）。一局没有全队那一句：每位自家玩家各有一句，画在整卡里他自己那一行
的第三层；Discord 战报、App 战报面板、以后的语音播报读的是同一句。

**句子不在代码里**：全部在 `seamstress/commentary_pool.json`（随包文件；文案单独维护），一个 JSON 数组，每条
  {"id", "mode": sr | aram | arena | any, "band": top | bottom, "result": win | loss | any, "trigger", "zh", "en", "requires"?}
  （`requires` = 这句话成立的前提，见 `FACTS`：说"有人带"的句子要队里真有人明显高于全场平均，说补刀 / 野怪 / 单带的句子要位置对得上）。
这个模块只做三件事：
1. **分档**（`bands`）：我们这一队按名次，最后 2 名 = "bottom"（毒舌），其余 = "top"（正常评价）。队里 ≤ 2 人：只有最后
   一名、而且他的表现确实低于全场平均才是 bottom；单人 = top。斗魂 = 我的小队内同一规则（每队人数按数据）。挂机的人占着
   名次但没有短评。
2. **按这名玩家这一局的真实数据挑触发词**（`triggers_for`）：既看队内名次，也看绝对水平和本局事实——0/10/10 不会被当成
   MVP 夸，17/5/11 只是在强队里垫底的人拿到的是 decent_but_last，不会被说隐身 / 送；控制类只给真的控到人的；
   top 档里低于全场平均的人只拿 mediocre。峡谷专属的触发词（对线 / 视野 / 游走…）不会出现在大乱斗 / 斗魂。
3. **从池里挑一句**（`TemplateProvider.pick`）：模式、胜负、档位、触发词都对得上的句子里，按 (对局 id, 玩家) 定种子挑——
   同一局同一个人永远是同一句（整卡、面板、语音一致），不同对局会变；一局内句子不重复、触发词尽量不重复；
   同一个人最近 `HISTORY_N` 局用过的句子先避开（`History`，本机小文件，没有就不避）。

长度：中文 ≤ 18 字、英文 ≤ 36 字符（`MAX_LEN`）。谁有短评：峡谷 / 大乱斗 = 我们这一队；斗魂 = 我的小队；对面、电脑、
挂机、没评分的局都没有（`eligible`）。句子里**不写评分和名次数字**，也不解释评分口径。

接口：`generate(game_ctx, player_ctx, tone) -> str`（`Provider.generate` 同签名）。player_ctx 里带 `band`、`trigger`
（首选触发词）、`triggers`（全部成立的触发词，按贴切程度）和本局事实——以后的模型 provider（`AIProvider`，2.1.0 只有空实现：
不联网、不带任何 key，返回空串 → 退回句子池）用同一份上下文写提示词。慢的 provider（`slow = True`）在后台线程里出句：
`assign()` 先记 status = "pending"，发送方 `wait()` 最多等 8 秒；没等到先发不带短评的卡，120 秒内到了再编辑原消息一次。

文案边界：只说**这一局游戏里的表现**；不涉及现实身份、外貌、性别、地域，不用脏话和歧视性词汇。
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import re
import threading
import time

log = logging.getLogger(__name__)

MAX_LEN = {"zh": 18, "en": 36}        # 可见字符上限（ui-spec §2.6）；提示词按 16 / 32 留余量
PROMPT_LEN = {"zh": 16, "en": 32}
WAIT_S = 8.0                           # 发送前最多等短评这么久
EDIT_S = 120.0                         # 首发之后这么久内到了 → 编辑原消息一次；再晚就不补
TONES = ("roast",)
DIM_ORDER = ("kda", "dmg", "tank", "farm", "support", "cc", "map", "survive")
HISTORY_N = 20                         # 同一个人最近这么多局用过的句子先避开
CHANNEL_GAMES = 15                     # 同一个频道（桌面端 = 这台电脑；云端 = 这几个服务器）最近这么多局用过的句子先避开、再降权
SPECIFIC_W = 3.0                       # 说到这个人本局最强 / 最弱一维的句子（requires hi:* / lo:*）比泛泛的句子优先这么多倍
DIM_HI, DIM_LO = 60, 40                # hi:<维> = 本局最强的一维且 ≥ 60；lo:<维> = 最弱的一维且 ≤ 40（内部分）

# ---------------------------------------------------------------- 句子池的词表
POOL_FILE = "commentary_pool.json"
MODES = ("sr", "aram", "arena", "any")
BANDS = ("top", "bottom")
RESULTS = ("win", "loss", "any")
TOP_TRIGGERS = ("mvp", "carry_damage", "kda_clean", "frontline", "farm_lead", "roam_gank", "engage_cc", "vision_obj", "survivor",
                "lane_win", "support_enable", "solid", "lost_but_best", "mediocre", "arena_first", "arena_top_half")
BOTTOM_TRIGGERS = ("feed", "no_damage", "no_farm", "absent", "lane_lost", "no_vision_obj", "useless_tank", "invisible", "carried",
                   "dragged_down", "decent_but_last", "afk_like", "arena_early_out", "arena_passenger")
TRIGGER_BAND = {**{t: "top" for t in TOP_TRIGGERS}, **{t: "bottom" for t in BOTTOM_TRIGGERS}}
SR_ONLY = frozenset({"roam_gank", "vision_obj", "lane_win", "lane_lost", "no_vision_obj"})
ARENA_ONLY = frozenset({"arena_first", "arena_top_half", "arena_early_out", "arena_passenger"})
NOT_ARENA = frozenset({"absent", "farm_lead", "no_farm"})   # 斗魂每一轮全队都在场、经济人人一样：没有"不参团"和"发育"
WIN_ONLY = frozenset({"mvp", "carried"})              # 只在赢的时候成立
LOSS_ONLY = frozenset({"lost_but_best", "dragged_down"})
# 只有峡谷才说得通的词：大乱斗 / 斗魂的句子里不许出现（mode = any 的句子带了这些词 → 运行时只在峡谷用）
SR_WORDS_ZH = ("打野", "对线", "龙", "塔", "补刀", "兵线", "视野", "线上")
SR_WORDS_EN = re.compile(r"\b(jungl\w*|lan(?:e|es|ing|er|ers)|dragons?|drakes?|baron|towers?|turrets?|wards?|cs|vision)\b", re.I)
ARENA_BAN = ("你们俩", "duo", "双人")                 # 斗魂每队人数按数据，句子里不许写死两个人
# 句子的 `requires`（可选）：句子里写了只在某种情况下才成立的事（"带你的人""漏炮车"）→ 列出必须成立的事实；本局不成立就不用
# 这一句。has_carry = 队里（除了他自己）确实有人明显高于全场平均；role_* = 峡谷里的位置（读不到位置 = 不成立）。
# 名次 / 人数事实（`place_facts` 选句时按真实数据现算）：句子说到"队里垫底""伤害榜第一""差一口气登顶""四个人"之类，
# 而触发条件本身不保证时，句子用 requires 挂上对应的事实
PLACE_FACTS = ("place:last", "place:upper", "place:has_below", "dmg:top", "arena:2nd", "team:5")
FACTS = ("has_carry", "role_jungle", "role_laner", "role_in_lane") + tuple(f"{h}:{d}" for h in ("hi", "lo") for d in DIM_ORDER) \
    + PLACE_FACTS
DIM_FACT_RE = re.compile(r"^(hi|lo):")
CARRY_GAP = 6.0                        # "明显高于全场平均"：内部分（显示约 0.8）
PLACEHOLDERS = ("k", "d", "a", "kda", "share", "kp", "cs", "dead", "tshare", "cc", "min", "dmgk", "heal")
# 服务器自定义代称（2027-01-01，`comment_alias`）：句子池里一组单独的句子（trigger = "alias"，requires 里带 "alias"），
# 只在这一局配了代称时才可能用（`apply_alias`），平时的选句永远挑不到。占位符 {代称} = 那个词，{英雄} = 这个人的英雄名
# （按语言）；这两个占位符只许出现在这一组。alias:heavy = 他用的是加重英雄之一；alias:bard = 加重英雄里有巴德、他就在玩巴德；
# alias:feed = 他这局确实「送」（feed 触发词成立：「死得比兵还密」要它）。
ALIAS_TRIGGER = "alias"
ALIAS_FACTS = ("alias", "alias:heavy", "alias:bard", "alias:feed")
ALIAS_PH = ("代称", "英雄")
# 能用代称的「真毛病」（后段里打得不差只是垫底的 decent_but_last 不算）；斗魂：输 = 下半区出局，赢 = 被带着走
ALIAS_WEAK = {"sr": frozenset({"feed", "no_damage", "lane_lost", "invisible", "afk_like", "useless_tank"}),
              "aram": frozenset({"feed", "no_damage", "invisible", "afk_like", "useless_tank"}),
              "arena": {"loss": frozenset({"arena_early_out"}), "win": frozenset({"arena_passenger"})}}
ALIAS_RATE = 0.5                       # 有人够格时，这一局用代称的概率（按对局定种子；一半的局照常，不然每局都是同一个梗）
_PH_RE = re.compile(r"\{(\w*)\}")
# 池文件读不到 / 全坏（不该发生）时的保底：每档一句，保证战报照出
FALLBACK = (
    {"id": "fb_top", "mode": "any", "band": "top", "result": "any", "trigger": "solid", "zh": "中规中矩，该做的都做了。",
     "en": "Did the job. Nothing to add."},
    {"id": "fb_top2", "mode": "any", "band": "top", "result": "any", "trigger": "mediocre", "zh": "不功不过，下把再看。",
     "en": "Neither good nor bad. Next."},
    {"id": "fb_bottom", "mode": "any", "band": "bottom", "result": "any", "trigger": "invisible", "zh": "这局没找到你的镜头。",
     "en": "No highlights found this game."},
    {"id": "fb_bottom2", "mode": "any", "band": "bottom", "result": "any", "trigger": "decent_but_last",
     "zh": "打得不差，只是有人更猛。", "en": "Played fine. Someone was better."},
)


def sr_worded(zh: str, en: str = "") -> bool:
    """这句话里有没有只有峡谷才说得通的词。"""
    return any(w in (zh or "") for w in SR_WORDS_ZH) or bool(SR_WORDS_EN.search(en or ""))


def valid_line(o) -> str:
    """一条池句子合不合规格：合格 → ""，否则是原因（测试和加载都用它）。"""
    if not isinstance(o, dict):
        return "not an object"
    for k in ("id", "mode", "band", "result", "trigger", "zh", "en"):
        if not isinstance(o.get(k), str) or not o[k].strip():
            return f"missing {k}"
    if o["mode"] not in MODES or o["band"] not in BANDS or o["result"] not in RESULTS:
        return "bad mode / band / result"
    req = o.get("requires", [])
    if not isinstance(req, list):
        return "bad requires"
    if o["trigger"] == ALIAS_TRIGGER or any(r in ALIAS_FACTS for r in req):
        return _valid_alias(o, req)
    if TRIGGER_BAND.get(o["trigger"]) != o["band"]:
        return "trigger does not belong to this band"
    if o["trigger"] in SR_ONLY and o["mode"] != "sr":
        return "sr-only trigger outside sr"
    if o["trigger"] in ARENA_ONLY and o["mode"] != "arena":
        return "arena-only trigger outside arena"
    if any(ph not in PLACEHOLDERS for lg in ("zh", "en") for ph in _PH_RE.findall(o[lg])):
        return "unknown placeholder"
    if any(r not in FACTS for r in req):
        return "bad requires"
    return ""


def _valid_alias(o: dict, req: list) -> str:
    """代称那一组：trigger = alias、只在后段、requires 里有 alias；中英两句都得有 {代称}；{英雄} 只在加重那一档。"""
    if o["trigger"] != ALIAS_TRIGGER or "alias" not in req:
        return "alias lines need trigger alias + requires alias"
    if o["band"] != "bottom":
        return "alias lines are bottom band only"
    if any(r not in FACTS and r not in ALIAS_FACTS for r in req):
        return "bad requires"
    if "alias:bard" in req and "alias:heavy" not in req:
        return "bard line must be heavy"
    for lg in ("zh", "en"):
        phs = _PH_RE.findall(o[lg])
        if any(ph not in PLACEHOLDERS + ALIAS_PH for ph in phs):
            return "unknown placeholder"
        if phs.count("代称") != 1:
            return "alias line needs exactly one {代称}"
        if "英雄" in phs and "alias:heavy" not in req:
            return "{英雄} only in the heavy tier"
    return ""


def is_alias(line: dict) -> bool:
    return line.get("trigger") == ALIAS_TRIGGER


def pool_path() -> str:
    from . import config
    return os.path.join(config.resource_dir(), "seamstress", POOL_FILE)


_pool_cache: dict = {}


def load_pool(path: str | None = None) -> list:
    """句子池（只读，按文件缓存）。不合格的条目跳过并记日志；文件读不到 → `FALLBACK`。"""
    path = path or pool_path()
    try:
        key = (path, os.path.getmtime(path))
    except OSError:
        key = (path, 0)
    if key not in _pool_cache:
        lines, alias, seen = [], [], set()
        try:
            with open(path, encoding="utf-8") as f:
                raw = json.load(f)
            for o in raw if isinstance(raw, list) else []:
                why = valid_line(o)
                if why or o["id"] in seen:
                    log.warning("短评池里的一条不合格，已跳过：%s（%s）", (o or {}).get("id") if isinstance(o, dict) else o, why or "duplicate id")
                    continue
                seen.add(o["id"])
                (alias if is_alias(o) else lines).append(dict({k: o[k].strip() for k in ("id", "mode", "band", "result", "trigger", "zh", "en")},
                                                              requires=list(o.get("requires") or [])))
        except (OSError, ValueError) as e:
            log.warning("短评池读不到（%s），用保底句子", e)
        _pool_cache.clear()
        _pool_cache[key] = lines or [dict(o) for o in FALLBACK]
        _pool_cache[("alias",) + key] = alias
    return _pool_cache[key]


def alias_pool(path: str | None = None) -> list:
    """句子池里代称那一组（`load_pool` 不返回它们：平时的选句永远挑不到）。"""
    path = path or pool_path()
    load_pool(path)
    return next((v for k, v in _pool_cache.items() if k[0] == "alias"), [])


def usable(line: dict, profile: str, result: str) -> bool:
    """这条句子能不能用在这种模式 + 胜负上。模式严格：峡谷句只在峡谷，大乱斗 / 斗魂句只在各自模式；mode = any 的句子在
    峡谷以外还要过一遍词表（带峡谷专属词的不用；斗魂里不许写死两个人）。"""
    if line["result"] not in ("any", result):
        return False
    if line["mode"] != "any" and line["mode"] != profile:
        return False
    if profile != "sr" and line["mode"] == "any" and sr_worded(line["zh"], line["en"]):
        return False
    if profile == "arena" and any(w in line["zh"] or w in line["en"].lower() for w in ARENA_BAN):
        return False
    if profile == "arena" and line["mode"] == "any" and ARENA_PLACE_RE.search(line["zh"] + " " + line["en"]):
        return False            # 通用句里的"名次 / 排名"指队内名次；斗魂里读者会当成斗魂名次（第 1 名的人被说"名次不好看"）
    return True


ARENA_PLACE_RE = re.compile(r"名次|排名|位置倒|位置不|半区|上半|前半|垫底|倒数|末位|最后一名|中间|中游|出局|淘汰|placement|\brank|老末|吊车尾|当中|\bworst\b|mid-pack|\brear\b"
                            r"|(?<!to )\bfinish|top half|bottom half|upper half|\blast\b|mid-table|\bmiddle\b|went out|knocked out", re.I)


LAST_RE = re.compile(r"垫底|最后一名|末位|倒数|老末|吊车尾|\blast\b|bring(?:s|ing)? up the rear|brought up the rear|bottom of", re.I)


def says_last(line: dict) -> bool:
    """这句话说的是"最后一名"（只对后段的句子有意义；"经济垫底"这类说的是别的排名，不算）。"""
    return line.get("band") == "bottom" and line.get("trigger") == "decent_but_last" and bool(
        LAST_RE.search(line.get("zh", "")) or LAST_RE.search(line.get("en", "")))


MID_RE = re.compile(r"中间|中游|当中|mid-table|mid-pack|\bmiddle\b", re.I)


def says_mid(line: dict) -> bool:
    """这句话说"换个队伍能排中间"之类：暗含"你现在排在中间以下"（只看名次句 decent_but_last）。"""
    return line.get("band") == "bottom" and line.get("trigger") == "decent_but_last" and bool(
        MID_RE.search(line.get("zh", "")) or MID_RE.search(line.get("en", "")))


def place_ok(line: dict, pos: int, n: int) -> bool:
    """句子里说到的队内名次和这个人的真实名次对得上：写"垫底 / 最后一名"的只给真的最后一名；写"能排中间"的只给排在
    中间以下的人（3 人队的第 2 名本来就在中间，不能说）。"""
    if says_last(line) and pos < n - 1:
        return False
    if says_mid(line) and not 2 * pos > n - 1:
        return False
    return True


def place_facts(c: dict) -> set:
    """这名玩家本局成立的名次 / 人数事实（见 PLACE_FACTS）。只看队内名次、队伍人数、伤害名次、斗魂名次。"""
    pos, n = int(c.get("pos", 0)), int(c.get("n", 1))
    out = set()
    if n >= 2 and pos == n - 1:
        out.add("place:last")
    if pos < n - 1:
        out.add("place:has_below")
    if n == 1 or 2 * pos < n - 1:
        out.add("place:upper")             # 队里上半（5 人队前 2、3 人队第 1、2 人队第 1）：说"排名靠前""中上游"要它
    if n >= 2 and int(c.get("dmg_rank", 0) or 0) == 1:
        out.add("dmg:top")
    if c.get("profile") == "arena" and int(c.get("place", 0) or 0) == 2:
        out.add("arena:2nd")
    if n == 5:
        out.add("team:5")
    return out


def reachable(profile: str) -> dict:
    """{触发词: (可能的胜负…)}：这种模式下 `triggers_for` 可能给出的全部触发词（覆盖率测试按它查池子）。"""
    out = {}
    for t in TOP_TRIGGERS + BOTTOM_TRIGGERS:
        if (t in SR_ONLY and profile != "sr") or (t in ARENA_ONLY and profile != "arena") or (t in NOT_ARENA and profile == "arena"):
            continue
        out[t] = ("win",) if t in WIN_ONLY else ("loss",) if t in LOSS_ONLY else ("win", "loss")
    return out


# ---------------------------------------------------------------- 上下文
def _sub(p, mid):
    for rows in (getattr(p, "subs", None) or {}).values():
        for row in rows:
            if row[0] == mid:
                return float(row[1])
    return None


def _median(xs: list) -> float:
    xs = sorted(xs)
    n = len(xs)
    return 0.0 if not n else (xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0)


def _th(t3: float, profile: str) -> float:
    from . import playstyle
    return playstyle.th(t3, profile)


def _gap(g3: float, profile: str) -> float:
    from . import playstyle
    return playstyle.gap(g3, profile)


def _profile(rep) -> str:
    return str((rep.score8 or {}).get("profile") or ("arena" if rep.mode == "CHERRY" else "sr"))


def lobby_avg(rep) -> float:
    """本局全场计分玩家总分的平均（内部分）。"""
    xs = [float(q.total or 0) for q in rep.players if not getattr(q, "afk", False)]
    return sum(xs) / len(xs) if xs else 50.0


def bands(rep) -> dict:
    """{玩家 key: "top" | "bottom"}，我们这一队（斗魂 = 我的小队）每个人的档位。按 `postgame.squad` 的名次顺序：
    ≥ 3 人 → 最后 2 名 bottom；2 人 → 最后一名只有低于全场平均才 bottom；1 人 → top。挂机的人占名次。"""
    from . import postgame as P, score8
    team = P.squad(rep)
    n = len(team)
    avg = lobby_avg(rep)
    out = {}
    for i, p in enumerate(team):
        if n >= 3:
            b = "bottom" if i >= n - 2 else "top"
        elif n == 2:
            b = "bottom" if i == 1 and float(p.total or 0) < avg else "top"
        else:
            b = "top"
        out[p.key] = b
    # 带边上的并列：显示出来的评分和前段某个人一样（同分同名次）→ 也算前段，不能一个拿正常评价、一个挨毒舌
    shown = {score8.disp(p.total) for p in team if out[p.key] == "top" and not getattr(p, "afk", False)}
    for p in team:
        if out[p.key] == "bottom" and not getattr(p, "afk", False) and score8.disp(p.total) in shown:
            out[p.key] = "top"
    return out


def player_context(p, rep) -> dict:
    """PlayerLine + Report → 这名玩家这一局的事实（只有游戏内数据）+ 档位 + 成立的触发词。模板和以后的模型都读这一份。"""
    from . import postgame as P
    m = rep.score8 or {}
    na = set(m.get("na") or ())
    sq = P.squad(rep)
    team = sq if p in sq else [q for q in rep.players if q.team == p.team]
    dims = {k: int(v) for k, v in (p.six or {}).items() if k not in na}
    order = sorted(dims, key=lambda k: (-dims[k], DIM_ORDER.index(k) if k in DIM_ORDER else 9))
    td = sum(q.damage for q in team) or 1.0
    tt = sum(q.taken + q.mitigated for q in team) or 1.0
    tm = sum(q.mitigated for q in team) or 1.0
    tk = sum(q.kills for q in team)
    mins = max(1.0, float(rep.length or 0) / 60.0)
    rated = P.rated(rep)
    live = [q for q in rep.players if not getattr(q, "afk", False)]
    profile = _profile(rep)
    arena = profile == "arena"
    c = {
        "key": p.key, "name": p.name, "champion": p.champion, "role": getattr(p, "role", "") or "", "profile": profile,
        "win": bool(p.win), "mvp": bool(p.mvp), "afk": bool(getattr(p, "afk", False)), "rated": rated,
        "total": float(p.total or 0), "grank": int(getattr(p, "grank", 0) or 0), "n": len(team),
        "pos": team.index(p) if p in team else 0,
        "lobby_avg": lobby_avg(rep), "med_deaths": _median([q.deaths for q in live]) if live else 0.0,
        "k": p.kills, "d": p.deaths, "a": p.assists, "kda": (p.kills + p.assists) / max(1, p.deaths),
        "best": order[0] if order else "", "worst": order[-1] if len(order) > 1 else "", "dims": dims,
        "share": p.damage / td, "tshare": (p.taken + p.mitigated) / tt, "mshare": p.mitigated / tm,
        "kp": min(1.0, (p.kills + p.assists) / tk) if tk else 0.0,
        "team_kills": tk, "cs": p.cs / mins, "dead": P.dead_time(p, rep) / 60.0, "mins": mins,
        "damage": float(p.damage or 0), "heal": float(p.heal_team or 0), "cc": float(p.cc or 0),
        "pentas": p.pentas, "quadras": p.quadras, "triples": p.triples,
        "lane_cs": _sub(p, "lane_cs"), "lane_adv": _sub(p, "lane_adv"), "obj": _sub(p, "obj_part"),
        "vis": next((r[2] for r in (p.subs or {}).get("map", []) if r[0] == "vis_pm"), None),
        "ganks": sum(v for z, v in (getattr(p, "gank_lanes", None) or {}).items() if z != "OBJ"),
        "place": int(getattr(p, "place", 0) or 0),
        "gold_rank": 1 + sum(1 for q in team if q.gold > p.gold), "gold_last": all(q.gold >= p.gold for q in team),
        "teams": len({(q.sub or q.team) for q in rep.players}) if arena else 2,
    }
    mates = [q for q in team if q is not p and not getattr(q, "afk", False)]
    c["dmg_rank"] = 1 + sum(1 for q in team if q.damage > p.damage)
    c["taken_rank"] = 1 + sum(1 for q in team if q.taken + q.mitigated > p.taken + p.mitigated)
    facts = set()
    if mates and max(float(q.total or 0) for q in mates) >= c["lobby_avg"] + _gap(CARRY_GAP, profile):
        facts.add("has_carry")
    if profile == "sr" and c["role"]:
        if c["role"] == "JUNGLE":
            facts.add("role_jungle")
        if c["role"] in ("TOP", "MIDDLE", "BOTTOM"):
            facts.add("role_laner")
        if c["role"] in LANERS:
            facts.add("role_in_lane")
    if c["best"] and dims.get(c["best"], 0) >= DIM_HI:
        facts.add("hi:" + c["best"])
    if c["worst"] and dims.get(c["worst"], 100) <= DIM_LO:
        facts.add("lo:" + c["worst"])
    c["facts"] = facts
    c["band"] = bands(rep).get(p.key, "top") if p in sq else "top"
    c["triggers"] = triggers_for(c)
    c["trigger"] = c["triggers"][0] if c["triggers"] else ""
    return c


def game_context(rep, lang: str = "zh", history: dict | None = None, channel: dict | None = None,
                 prior: dict | None = None) -> dict:
    """history = {玩家 key: 最近用过的句子 id 集合}（`History.recent`）；channel = {句子 id: 这个频道最近用了几次}
    （`History.channel`）；prior = {玩家 key: 这一局当时挑的句子 id}（`History.prior`，重画沿用）。没有就不避。"""
    return {"lang": "zh" if str(lang).startswith("zh") else "en", "game_id": rep.game_id, "mode": rep.mode or "",
            "profile": _profile(rep), "win": bool(rep.win), "mins": float(rep.length or 0) / 60.0,
            "used": set(), "used_triggers": set(), "history": history or {}, "channel": channel or {},
            "prior": prior or {}}


def _values(c: dict) -> dict:
    """句子占位符的值（都是游戏内的原始数据；短评里不写评分和名次）。池里的句子可以不用占位符。"""
    return {"k": c["k"], "d": c["d"], "a": c["a"], "kda": f"{c['kda']:.1f}", "share": round(c["share"] * 100),
            "kp": round(c["kp"] * 100), "cs": f"{c['cs']:.1f}", "dead": round(c["dead"]),
            "heal": f"{c['heal'] / 1000:.1f}k" if c["heal"] >= 1000 else str(round(c["heal"])),
            "tshare": round(c["tshare"] * 100), "cc": round(c["cc"]), "min": round(c["mins"]),
            "dmgk": f"{c['damage'] / 1000:.1f}k"}


# ---------------------------------------------------------------- 触发词：按真实数据
# 下面的总分门槛都是 v3 总分口径；峡谷（v4 总分，playstyle.py）经 _th / _gap 按同百分位换算，其他模式原样。
HI = 58.0                    # 内部分：明显高于平均（MVP 夸奖的绝对门槛）
LANERS = ("TOP", "MIDDLE", "BOTTOM", "UTILITY")       # 有"对线"可言的位置（打野没有）
NEAR = 1.0                   # 和全场平均差不到这么多（显示上约 0.1）= 就在平均上，不算"低于平均"
DECENT = 55.0                # bottom 档里到这个水平 = 打得不差，只是队友更强
FEED_FLOOR = {"sr": 7, "aram": 11, "arena": 7}        # "送"的死亡数下限（大乱斗死十来次是常态）
# 大乱斗后段：伤害在队里前两名 / 占到这么多的人不是"隐身 / 躺 / 不参团 / 没输出"；扛伤最多的人不是"没输出 / 隐身"
ARAM_DMG_SHARE = 0.24
ARAM_NOT_FOR_DAMAGE = frozenset({"invisible", "carried", "absent", "no_damage", "dragged_down"})
ARAM_NOT_FOR_TANK = frozenset({"no_damage", "invisible"})


def _top_triggers(c: dict) -> list:
    """[(贴切程度, 触发词)]。低于全场平均的人只有 mediocre（斗魂第 1 名这个事实例外）。"""
    prof, n, total, avg = c["profile"], max(1, c["n"]), c["total"], c["lobby_avg"]
    sr, arena = prof == "sr", prof == "arena"
    dims, mins, role = c["dims"], c["mins"], c["role"]
    out = []
    if arena and c["place"] == 1:
        out.append((1.0, "arena_first"))
    if total < avg - _gap(NEAR, prof):
        return out + [(0.3, "mediocre")]
    if arena and c["place"] and 1 < c["place"] <= max(1, c["teams"] // 2):
        out.append((0.6, "arena_top_half"))
    first = c["pos"] == 0 and n >= 2
    if first and c["win"] and total >= _th(HI, prof) and c["kda"] >= 2.0:
        out.append((0.9 + (0.08 if total >= _th(68.0, prof) else 0.0), "mvp"))
    if first and not c["win"] and total >= max(_th(52.0, prof), avg):
        out.append((0.9, "lost_but_best"))
    thr = min(0.65, 1.5 / n)
    if n >= 2 and c["share"] >= thr and dims.get("dmg", 0) >= 60:
        out.append((0.6 + min(0.3, (c["share"] - thr) * 2), "carry_damage"))
    if c["kda"] >= 5 and c["d"] <= max(2, mins / 10) and c["k"] + c["a"] >= 8 and c["k"] >= 4:
        out.append((0.65 + (0.15 if c["d"] == 0 else 0.0), "kda_clean"))
    if n >= 2 and c["tshare"] >= min(0.6, 1.4 / n) and dims.get("tank", 0) >= 60 and c["d"] <= max(3.0, c["med_deaths"] * 1.3):
        out.append((0.6, "frontline"))
    if not arena and n >= 3 and c.get("gold_rank") == 1 and dims.get("farm", 0) >= 62 and not (sr and role == "UTILITY"):
        out.append((0.5, "farm_lead"))                       # 全队经济第一、发育维也确实高
    if sr:
        if role in ("JUNGLE", "MIDDLE", "UTILITY") and c["ganks"] >= 4 and dims.get("support", 0) >= 55:
            out.append((0.55 + min(0.2, (c["ganks"] - 4) * 0.05), "roam_gank"))
        if dims.get("map", 0) >= 65 and (c["obj"] or 0) >= 0.6 and (c["vis"] or 0) >= 0.6:       # 视野和资源都得好（句子两样都会说）
            out.append((0.5, "vision_obj"))
        if role in LANERS and ((c["lane_cs"] or 0) >= 20 or (c["lane_adv"] or 0) >= 1200):
            out.append((0.5 + min(0.2, max((c["lane_cs"] or 0) / 200.0, (c["lane_adv"] or 0) / 12000.0)), "lane_win"))
    if c["cc"] >= 25 and c["cc"] / mins >= 1.0 and dims.get("cc", 0) >= 62:
        out.append((0.55 + min(0.2, (c["cc"] / mins - 1.0) * 0.1), "engage_cc"))
    if mins >= (15 if sr else 10) and c["d"] <= max(1, mins / 12) and dims.get("survive", 0) >= 62 and c["k"] + c["a"] >= 5:
        out.append((0.5, "survivor"))
    healer = c["heal"] >= 8000 * max(0.6, mins / 25.0)
    helper = c["a"] >= 12 and c["a"] >= 2.5 * max(1, c["k"]) and c["kp"] >= 0.6
    if healer or ((helper or (sr and role == "UTILITY" and c["a"] >= 10)) and dims.get("support", 0) >= 55):
        out.append((0.55 + (0.1 if healer else 0.0), "support_enable"))
    out.append((0.3, "solid"))
    return out


def _bottom_triggers(c: dict) -> list:
    """[(贴切程度, 触发词)]。打得不差（高于全场平均 / 绝对水平不低）的垫底只有 decent_but_last，不拿任何"毛病"。"""
    prof, n, total, avg = c["profile"], max(1, c["n"]), c["total"], c["lobby_avg"]
    sr, arena = prof == "sr", prof == "arena"
    dims, mins, role = c["dims"], c["mins"], c["role"]
    if total >= min(avg - _gap(NEAR, prof), _th(DECENT, prof)):
        return [(0.9, "decent_but_last")]
    out = []
    if total <= _th(12.0, prof) or (mins >= 10 and c["kp"] <= 0.12 and c["share"] <= 0.06 and not arena):
        out.append((0.95, "afk_like"))
    med = max(1.0, c["med_deaths"])
    if (c["d"] >= FEED_FLOOR.get(prof, 8) and c["d"] >= 1.35 * med and c["kda"] < 1.6
            and (not sr or c["d"] / mins * 10 >= 2.8)):
        out.append((0.7 + min(0.2, (c["d"] / med - 1.35) * 0.3), "feed"))
    if n >= 2 and c["share"] <= 0.6 / n and dims.get("dmg", 100) <= 42 and not (sr and role == "UTILITY"):
        out.append((0.6 + min(0.2, (0.6 / n - c["share"]) * 3), "no_damage"))
    if not arena and n >= 3 and mins >= 12 and c.get("gold_last") and dims.get("farm", 100) <= 40 \
            and (not sr or role in ("TOP", "MIDDLE", "BOTTOM", "JUNGLE")):
        out.append((0.5, "no_farm"))                         # 全队最穷（峡谷不算辅助）、发育维也确实低
    if sr:
        if role in LANERS and ((c["lane_cs"] is not None and c["lane_cs"] <= -20)
                               or (c["lane_adv"] is not None and c["lane_adv"] <= -1200)):
            out.append((0.5 + min(0.2, max(-(c["lane_cs"] or 0) / 200.0, -(c["lane_adv"] or 0) / 12000.0)), "lane_lost"))
        low_vis = c["vis"] is not None and c["vis"] < 0.3
        low_obj = c["obj"] is None or c["obj"] <= 0.4
        if role in ("UTILITY", "JUNGLE") and low_vis and low_obj and dims.get("map", 100) <= 40:   # 该做视野的位置，视野和资源都差
            out.append((0.55, "no_vision_obj"))
    if not arena and c["team_kills"] >= 12 and c["kp"] <= (0.33 if sr else 0.45):
        out.append((0.6 + min(0.2, ((0.33 if sr else 0.45) - c["kp"])), "absent"))
    # "肉"：既扛得多、自身减免也高（刺客 / 战士挨打多但减免低，不算）；峡谷里还得是上 / 野 / 辅
    tanky = n >= 2 and c["tshare"] >= 1.3 / n and c["mshare"] >= 1.5 / n and (not sr or role in ("TOP", "JUNGLE", "UTILITY"))
    if tanky and total <= _th(45.0, prof) and (c["d"] > med or dims.get("tank", 100) <= 45):
        out.append((0.55, "useless_tank"))
    if arena and c["place"]:
        half = max(1, c["teams"] // 2)
        if c["place"] > half:
            out.append((0.75 if c["place"] >= c["teams"] - 1 else 0.6, "arena_early_out"))
        elif n >= 2 and c["share"] <= 0.75 / n:
            out.append((0.65, "arena_passenger"))
    if c["win"]:
        out.append((0.6 if total <= _th(40.0, prof) else 0.45, "carried"))
    elif total <= _th(42.0, prof):
        out.append((0.5, "dragged_down"))
    out.append((0.4 if total <= _th(42.0, prof) else 0.35, "invisible"))
    if prof == "aram" and n >= 3:
        drop = set()
        if c.get("dmg_rank", n) <= 2 or c["share"] >= ARAM_DMG_SHARE:
            drop |= ARAM_NOT_FOR_DAMAGE
        if c.get("taken_rank", n) == 1 or c["tshare"] >= 1.3 / n:
            drop |= ARAM_NOT_FOR_TANK
        if drop:
            out = [x for x in out if x[1] not in drop] + [(0.52, "decent_but_last")]
    return out


def triggers_for(c: dict) -> list:
    """这名玩家这一局成立的触发词，最贴切的在前（确定性的：同分按词表顺序）。挂机 / 未评分 → []。"""
    if c.get("afk") or not c.get("rated", True):
        return []
    cand = _bottom_triggers(c) if c.get("band") == "bottom" else _top_triggers(c)
    order = TOP_TRIGGERS + BOTTOM_TRIGGERS
    seen, out = set(), []
    for _s, t in sorted(cand, key=lambda x: (-x[0], order.index(x[1]))):
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def render(line: dict, c: dict, lang: str) -> str:
    """池里的一句 → 成品（填占位符；填不了 → ""）。"""
    s = line["zh" if lang == "zh" else "en"]
    if "{" not in s:
        return s
    try:
        return s.format(**_values(c))
    except (KeyError, IndexError, ValueError):
        return ""


# ---------------------------------------------------------------- 服务器自定义代称（2027-01-01）
def alias_weak(c: dict) -> bool:
    """这个人够不够格被说「打得像 {代称}」：后段、而且有一个真毛病（ALIAS_WEAK；斗魂按输赢分）。"""
    if c.get("band") != "bottom" or c.get("afk") or not c.get("rated", True):
        return False
    prof = c.get("profile") or "sr"
    weak = ALIAS_WEAK.get(prof, ALIAS_WEAK["sr"])
    if isinstance(weak, dict):
        weak = weak["win" if c.get("win") else "loss"]
    return bool(set(c.get("triggers") or ()) & weak)


def alias_facts(p, c: dict, alias: dict) -> set:
    from . import comment_alias as CA
    out = {"alias"}
    if CA.is_heavy(p, alias):
        out.add("alias:heavy")
        if CA.is_bard(p) and CA.heavy_bard(alias):
            out.add("alias:bard")
    if "feed" in (c.get("triggers") or ()):
        out.add("alias:feed")
    return out


def render_alias(line: dict, c: dict, lang: str, term: str, champ: dict) -> str:
    """代称句 → 成品（{代称} = 词，{英雄} = 这门语言的英雄名；填不了 → ""）。长度在填好以后查（`alias_line`）。"""
    s = line["zh" if lang == "zh" else "en"]
    hero = str((champ or {}).get(lang) or "")
    if "{英雄}" in s and not hero:
        return ""
    try:
        return s.format(**_values(c), **{"代称": term, "英雄": hero})
    except (KeyError, IndexError, ValueError):
        return ""


def alias_line(p, c: dict, alias: dict, game_id, chan: dict | None = None) -> tuple:
    """给这个人挑一句代称句 → (句子, {"zh", "en"}) / (None, None)。加重英雄 → 先在加重那一档里挑（巴德那句只给巴德），
    一句都放不下再退回普通档。中英两句都得在填好以后 ≤ MAX_LEN；放不下的句子跳过。"""
    from . import comment_alias as CA
    facts = alias_facts(p, c, alias) | set(c.get("facts") or ()) | place_facts(c)
    prof, result = c.get("profile") or "sr", "win" if c.get("win") else "loss"
    champ = CA.champ_names(p)
    rng = random.Random(f"{game_id}|{c.get('key')}|alias")
    chan = chan or {}
    ok = []
    for ln in alias_pool():
        if not usable(ln, prof, result) or not set(ln.get("requires") or ()) <= facts:
            continue
        got = {lg: render_alias(ln, c, lg, alias["term"], champ) for lg in ("zh", "en")}
        if all(0 < len(got[lg]) <= MAX_LEN[lg] for lg in ("zh", "en")):
            ok.append((ln, got))
    heavy = [x for x in ok if "alias:heavy" in x[0]["requires"]]
    cands = heavy or ok
    if not cands:
        return None, None
    ws = [weight(ln, chan, False) for ln, _g in cands]
    x = rng.random() * sum(ws)
    for (ln, got), w in zip(cands, ws):
        x -= w
        if x < 0:
            return ln, got
    return cands[-1]


def alias_gate(rep) -> bool:
    """这一局用不用代称（ALIAS_RATE，按对局定种子）：句子池和 AI 提示词同一个开关，重画同一局结果不变。"""
    return random.Random(f"alias|{getattr(rep, 'game_id', '')}").random() < ALIAS_RATE


def mark_alias(state: dict, ctxs: list) -> None:
    """meta 里记下每个人够不够格被说代称（alias_ok = `alias_weak`）：AI 那一路按它查（打得不差只是垫底的人不许用）。"""
    meta = state.setdefault("meta", {})
    for p, c in ctxs:
        meta[p.key] = dict(meta.get(p.key) or {}, alias_ok=alias_weak(c))


def apply_alias(rep, state: dict, ctxs: list, alias: dict | None, chan: dict | None = None) -> str:
    """一局最多一句代称句：够格的人（`alias_weak`）里先挑用加重英雄的，再挑分最低的，换掉他池里那一句。
    `alias_gate` 开着的局才用。原来那一句留在 state["pre_alias"]（语音只念它、官方机器人的服务器发它）。
    → 换了谁（玩家 key）/ ""。词不进日志。"""
    if not alias or not ctxs or not state.get("zh") or not state.get("en"):
        return ""
    mark_alias(state, ctxs)
    if not alias_gate(rep):
        return ""
    from . import comment_alias as CA
    cands = [(p, c) for p, c in ctxs if alias_weak(c) and p.key in state["zh"] and p.key in state["en"]]
    cands.sort(key=lambda pc: (not CA.is_heavy(pc[0], alias), pc[1]["total"], -int(pc[1].get("pos", 0))))
    for p, c in cands:
        ln, got = alias_line(p, c, alias, getattr(rep, "game_id", ""), chan)
        if ln is None:
            continue
        ids = state.get("ids") if isinstance(state.get("ids"), dict) else {}
        state["pre_alias"] = {"key": p.key, "zh": state["zh"][p.key], "en": state["en"][p.key], "id": ids.get(p.key, "")}
        state["zh"][p.key], state["en"][p.key] = got["zh"], got["en"]
        if isinstance(state.get("ids"), dict):
            state["ids"][p.key] = ln["id"]
        state["alias"] = p.key
        log.info("短评代称：这一局用了一次（%s）", "加重" if "alias:heavy" in ln["requires"] else "普通")
        return p.key
    return ""


def _copy_state(st: dict) -> dict:
    return {k: ({kk: (dict(vv) if isinstance(vv, dict) else vv) for kk, vv in v.items()} if isinstance(v, dict) else v)
            for k, v in st.items()}


def with_alias(rep, alias) -> object:
    """云端：同一局发到几个服务器，只有配了代称的那个服务器的战报里换句（rep 的浅拷贝 + 短评的拷贝；原来那一局不动、不记历史）。
    没配 / 不合格 / 这一局没有可换的 → 原样返回 rep。"""
    import copy
    from . import comment_alias as CA
    alias = CA.clean(alias)
    st = getattr(rep, "comments", None)
    if not alias or not isinstance(st, dict) or not st.get("zh") or not st.get("en") or st.get("alias"):
        return rep
    try:
        ps = eligible(rep)
        ctxs = [(p, player_context(p, rep)) for p in ps]
        new = _copy_state(st)
        if not apply_alias(rep, new, ctxs, alias):
            return rep
    except Exception:
        log.warning("短评代称出错，这个服务器的战报照常", exc_info=True)
        return rep
    out = copy.copy(rep)
    out.comments = new
    out.comment_alias = alias
    return out


def without_alias(rep) -> object:
    """这一局换过代称句 → 浅拷贝，换回原来那一句（官方机器人的服务器 / 不许用本机代称的地方）；没换过 → rep 本身。"""
    import copy
    st = getattr(rep, "comments", None)
    if not isinstance(st, dict) or not st.get("alias"):
        return rep
    new = _copy_state(st)
    pre, k = new.pop("pre_alias", None) or {}, new.pop("alias")
    for lg in ("zh", "en"):
        if isinstance(new.get(lg), dict):
            if pre.get("key") == k and pre.get(lg):
                new[lg][k] = pre[lg]
            else:
                new[lg].pop(k, None)                      # 没有原句可换（不该发生）：这个人这局不带短评，也不带代称
    if isinstance(new.get("ids"), dict):
        if pre.get("id"):
            new["ids"][k] = pre["id"]
        else:
            new["ids"].pop(k, None)
    out = copy.copy(rep)
    out.comments = new
    out.comment_alias = None
    return out


def for_discord(rep, g: dict | None) -> object:
    """发到 Discord 之前：官方机器人（Link 模式）的服务器不许用本机代称 → `without_alias`；其余原样。"""
    from . import comment_alias as CA
    return rep if CA.discord_allowed(g) else without_alias(rep)


def voice_line(rep, p, lang: str) -> str:
    """语音念的那一句：这个人这局拿了代称句 → 念原来那一句（语音永远不念代称）；原句没有 → ""。"""
    st = getattr(rep, "comments", None) or {}
    k = getattr(p, "key", p)
    if st.get("alias") and st.get("alias") == k:
        pre = st.get("pre_alias") or {}
        return str(pre.get(lang) or "").strip() if pre.get("key") == k else ""
    line = str((st.get(lang) or {}).get(k) or "").strip()
    from . import comment_alias as CA
    a = CA.of_rep(rep)
    return "" if a and CA.mentions(line, a["term"]) else line


def voice_line_id(rep, p) -> str:
    """语音素材里这个人的句子 id（同 `voice_line`：代称句换回原来那一句的 id）。"""
    st = getattr(rep, "comments", None) or {}
    k = getattr(p, "key", p)
    if st.get("alias") and st.get("alias") == k:
        pre = st.get("pre_alias") or {}
        return str(pre.get("id") or "") if pre.get("key") == k else ""
    return str((st.get("ids") or {}).get(k) or "")


# ---------------------------------------------------------------- 最近用过的句子（本机）
CHANNEL_KEEP = 200                     # 频道历史留这么多局（桌面端）：这些局重画时直接沿用当时挑的那一句
SALT_KEY = "salt:"                     # 每个安装自己的随机盐。盐默认和数据存在同一个文件：别人拿不到这个文件就没法把散列对上
                                       # 公开的对局号 / 服务器 id、也没法跨安装关联；文件本身泄露时，对局号可以枚举反推。
                                       # 云端可以用环境变量 SEAMSTRESS_COMMENT_SALT 把盐放进 secret，那样文件里就不存盐。


def _row_ok(r) -> bool:
    return isinstance(r, list) and len(r) in (2, 3) and all(isinstance(x, (str, int)) and not isinstance(x, bool) for x in r)


def _clean(d) -> dict:
    """读进来的历史逐行校验：坏行丢掉、坏键丢掉（文件被改坏也照常出句，下次写盘就修好了）。"""
    if not isinstance(d, dict):
        return {}
    out = {}
    for k, v in d.items():
        if not isinstance(k, str):
            continue
        if k == SALT_KEY:
            if isinstance(v, str) and 16 <= len(v) <= 256:
                out[k] = v
            continue
        if isinstance(v, list):
            rows = [r for r in v if _row_ok(r)]
            if rows:
                out[k] = rows
    return out


class History:
    """一个小 JSON 文件，两种记录：
    - 按玩家（只在桌面端）：{玩家 key: [[对局 id, 句子 id], …最近 HISTORY_N 条]}：同一个人别老是同一句；
    - 按频道：{"ch:<散列>": [[局的散列, 句子 id, 人的散列], …最近 CHANNEL_KEEP 局]}：同一个频道别老是同一句。频道记录里
      只有加了本机随机盐的散列，没有对局号、玩家、服务器 id。
    同一局重画：已经记过的人直接沿用当时那一句（`prior`）；其余的人只看这一局之前的记录。读写都在锁里、失败都不影响出句。"""
    KEYS_MAX = 300

    def __init__(self, path: str | None = None, keep: int = CHANNEL_KEEP, keys_max: int | None = None,
                 salt: str | None = None):
        """keep = 每个频道留几局；keys_max = 最多记多少个键（玩家 + 频道），超过按最久没用的先裁；salt = 外部给的盐
        （云端从 secret 读）：给了就不写进文件。"""
        self.path = path
        self.keep = max(CHANNEL_GAMES, int(keep))
        self.keys_max = int(keys_max or self.KEYS_MAX)
        self.ext_salt = bool(salt)
        self.data: dict = {}
        self.lock = threading.RLock()           # 云端机器人在线程池里出战报：所有读写串行
        if path:
            try:
                with open(path, encoding="utf-8") as f:
                    self.data = _clean(json.load(f))
            except (OSError, ValueError, RecursionError):
                self.data = {}
        stored = self.data.pop(SALT_KEY, None)
        self.salt = str(salt) if salt else stored or os.urandom(16).hex()
        self.key = hashlib.sha256(self.salt.encode("utf-8", "replace")).digest()   # 盐多长、什么字符都行：散列成 32 字节当密钥

    # 散列（加盐）
    def _h(self, *parts, n: int = 12) -> str:
        msg = "|".join(str(x) for x in parts).encode()
        return hashlib.blake2b(msg, key=self.key, digest_size=16).hexdigest()[:n]

    def token(self, game_id) -> str:
        return self._h("game", game_id)

    def chan_key(self, scope: str) -> str:
        scope = str(scope or "") or "local"
        return "ch:local" if scope == "local" else "ch:" + self._h("scope", scope)

    def _who(self, scope, key, game_id) -> str:
        return self._h("who", scope, key, game_id, n=8)

    # 按玩家
    def recent(self, game_id, keys) -> dict:
        """{key: 这个人最近用过的句子 id}。这一局已经记过 → 只看它**之前**的记录。"""
        with self.lock:
            return {k: set(_before(self.data.get(k) or [], str(game_id), lambda r: str(r[0]))) for k in keys}

    def last(self, game_id, key) -> list:
        """这个键最近用过的 id，旧的在前（同一局自己的不算）。毒舌称号 / 全队一句话用它挑"最久没用过的"。"""
        gid = str(game_id)
        with self.lock:
            return [r[1] for r in self.data.get(key) or [] if str(r[0]) != gid]

    def add(self, game_id, ids: dict) -> None:
        """记下这一局每个人用掉的句子。这一局已经记过的人原样不动（不挪到最后：否则以后重画会看到更晚的局、换句）。"""
        gid = str(game_id)
        with self.lock:
            for k, lid in ids.items():
                rows = self.data.pop(k, [])
                i = next((i for i, r in enumerate(rows) if str(r[0]) == gid), None)
                if i is None:
                    rows = rows + [[gid, lid]]
                else:
                    rows[i] = [rows[i][0], lid]                          # 重画时改抽了（当时那句不成立了）：原地改，不挪位置
                self.data[k] = rows[-HISTORY_N:]                         # pop + 重新放 = 最近用的键排最后（裁键时先裁久没出现的人）
            self._trim()
            self._save()

    # 按频道
    def channel(self, game_id, scopes) -> dict:
        """{句子 id: 次数}：这些频道在这一局**第一次出句之前**最近 CHANNEL_GAMES 局用过的句子（几个服务器的加起来）。"""
        tok = self.token(game_id)
        out: dict = {}
        with self.lock:
            for sc in _scopes(scopes):
                rows = self.data.get(self.chan_key(sc)) or []
                cut = next((i for i, r in enumerate(rows) if r[0] == tok), len(rows))
                games = []
                for r in rows[:cut]:
                    if not games or games[-1] != r[0]:
                        games.append(r[0])
                keep = set(games[-CHANNEL_GAMES:])
                for r in rows[:cut]:
                    if r[0] in keep:
                        out[r[1]] = out.get(r[1], 0) + 1
        return out

    def prior(self, game_id, scopes, keys) -> dict:
        """{key: 这一局当时给这个人挑的句子 id}（频道记录或按玩家的记录里有的话）。重画同一局 → 沿用。"""
        tok, gid = self.token(game_id), str(game_id)
        out: dict = {}
        with self.lock:
            for k in keys:
                for r in self.data.get(k) or []:
                    if str(r[0]) == gid:
                        out[k] = r[1]
                        break
            for sc in _scopes(scopes):
                rows = self.data.get(self.chan_key(sc)) or []
                who = {self._who(sc, k, game_id): k for k in keys if k not in out}
                for r in rows:
                    if r[0] == tok and len(r) == 3 and r[2] in who:
                        out.setdefault(who[r[2]], r[1])
        return out

    def add_channel(self, game_id, scopes, ids: dict) -> None:
        """记下这一局在这些频道用掉的句子。每行 = [局的散列, 句子 id, 人的散列]。这一局已经记过的人原样不动。"""
        tok = self.token(game_id)
        with self.lock:
            for sc in _scopes(scopes):
                k = self.chan_key(sc)
                rows = self.data.pop(k, [])
                mine = {self._who(sc, key, game_id): lid for key, lid in ids.items()}
                for r in rows:
                    if r[0] == tok and len(r) == 3 and r[2] in mine:
                        r[1] = mine.pop(r[2])                            # 这一局已经记过的人：原地改成这次的句子（通常就是同一句）
                add = [[tok, lid, w] for w, lid in mine.items()]
                if add:
                    at = max((i for i, r in enumerate(rows) if r[0] == tok), default=len(rows) - 1) + 1
                    rows = rows[:at] + add + rows[at:]                  # 同一局补记的人放在这一局的记录里，不排到后来的局后面
                toks = []
                for r in rows:
                    if not toks or toks[-1] != r[0]:
                        toks.append(r[0])
                keep = set(toks[-self.keep:])
                self.data[k] = [r for r in rows if r[0] in keep]
            self._trim()
            self._save()

    def _trim(self) -> None:
        while len(self.data) > self.keys_max:
            self.data.pop(next(iter(self.data)))

    def forget(self, game_id, keys, scopes="local") -> None:
        """撤回这一局给这些键记下的句子（最后没用上：AI 短评替换了池里的那一句，`ai_comments`）；频道记录里这些人的也撤回。"""
        gid, tok = str(game_id), self.token(game_id)
        hit = False
        with self.lock:
            for k in keys:
                rows = self.data.get(k)
                if not rows:
                    continue
                keep = [r for r in rows if str(r[0]) != gid]
                if len(keep) != len(rows):
                    hit = True
                    if keep:
                        self.data[k] = keep
                    else:
                        self.data.pop(k, None)
            for sc in _scopes(scopes):
                ck = self.chan_key(sc)
                rows = self.data.get(ck)
                if not rows:
                    continue
                who = {self._who(sc, k, game_id) for k in keys}
                keep = [r for r in rows if not (r[0] == tok and len(r) == 3 and r[2] in who)]
                if len(keep) != len(rows):
                    hit = True
                    self.data[ck] = keep
            if hit:
                self._save()

    def _save(self) -> None:
        if self.path:
            with self.lock:
                try:
                    tmp = self.path + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        json.dump(self.data if self.ext_salt else {SALT_KEY: self.salt, **self.data}, f, ensure_ascii=False, separators=(",", ":"))
                    os.replace(tmp, self.path)
                except (OSError, TypeError, ValueError):
                    log.debug("短评历史写不了", exc_info=True)


_history: History | None = None


def _scopes(scopes) -> list:
    if isinstance(scopes, str):
        return [scopes or "local"]
    out = sorted({str(x) for x in scopes or () if str(x)})
    return out or ["local"]


def _before(rows: list, gid: str, gid_of) -> list:
    """rows 里这一局第一条记录之前的句子 id；这一局还没记过 → 全部（不含这一局自己的）。"""
    cut = next((i for i, r in enumerate(rows) if gid_of(r) == gid), len(rows))
    return [r[1] for r in rows[:cut] if gid_of(r) != gid]


def ids_of_pool() -> set:
    return {ln["id"] for ln in load_pool()} | {ln["id"] for ln in alias_pool()} | {ln["id"] for ln in FALLBACK}


def scope_of(rep) -> list:
    """出句的「频道」：桌面端 = 这台电脑（local）；云端机器人 = 这一局要发去的每个服务器（`rep.comment_scope`，原始 id
    只在内存里，落盘的是加盐散列）。"""
    sc = getattr(rep, "comment_scope", None)
    return _scopes(sc if sc else "local")


def weight(line: dict, chan: dict, specific: bool) -> float:
    """加权抽句：这个频道最近用得越多越难抽到；说到这个人本局强 / 弱项的句子优先。"""
    return (SPECIFIC_W if specific else 1.0) / (1.0 + chan.get(line["id"], 0))


def specific(line: dict) -> bool:
    return any(DIM_FACT_RE.match(r) for r in line.get("requires") or ())


def fresh(cands: list, last: list) -> list:
    """候选里最近没用过的那些；全都用过 → 只留最久没用的那一条（last = `History.last`，旧的在前）。"""
    if not last:
        return cands
    seen = {lid: i for i, lid in enumerate(last)}
    new = [ln for ln in cands if ln["id"] not in seen]
    if new or not cands:
        return new
    return [min(cands, key=lambda ln: seen[ln["id"]])]


def recent_ids(game_id, key: str, rep=None) -> list:
    if _history is None or (rep is not None and (getattr(rep, "no_history", False) or getattr(rep, "channel_only", False))):
        return []
    return _history.last(game_id, key)


def _records(rep) -> bool:
    return _history is not None and bool(rep.game_id) and not getattr(rep, "sample", False) and not getattr(rep, "no_history", False)


def remember(rep, ids: dict) -> None:
    """记下这一局每个人用掉的句子 / 称号（示例数据、没有对局 id 的不记；云端 channel_only 不按玩家记）。"""
    if ids and _records(rep) and not getattr(rep, "channel_only", False):
        _history.add(rep.game_id, ids)


def forget(rep, keys) -> None:
    """`remember` 的反操作：这一局这些键最后没用池里的句子（AI 短评替换了）。"""
    if _history is not None and keys and rep.game_id:
        _history.forget(rep.game_id, list(keys), scope_of(rep))


def set_history(path: str | None, **kw) -> None:
    """PostGame 启动时给一个本机文件；None = 不记（测试 / 示例）。kw → History（云端：keep / keys_max / salt）。"""
    global _history
    _history = History(path, **kw) if path else None


class Provider:
    name = "base"
    slow = False            # True = 要联网 / 可能要等：assign() 放到后台线程里跑，发送方按 WAIT_S / EDIT_S 等

    def generate(self, game_ctx: dict, player_ctx: dict, tone: str = "roast") -> str:
        raise NotImplementedError


class TemplateProvider(Provider):
    """从句子池里挑。`pick` 返回池里的那一条（dict）。"""
    name = "template"

    def pick(self, game_ctx: dict, player_ctx: dict) -> dict:
        c, g = player_ctx, game_ctx
        used = g.setdefault("used", set())
        used_t = g.setdefault("used_triggers", set())
        prof = c.get("profile") or g.get("profile") or "sr"
        band = c.get("band") or "top"
        result = "win" if c.get("win") else "loss"
        trigs = list(c.get("triggers") or [])
        hist = (g.get("history") or {}).get(c.get("key")) or set()
        chan = g.get("channel") or {}
        rng = random.Random(f"{g.get('game_id')}|{c.get('key')}")
        facts = set(c.get("facts") or ()) | place_facts(c)
        pool = [ln for ln in load_pool() if ln["band"] == band and usable(ln, prof, result)
                and set(ln.get("requires") or ()) <= facts]
        pos, n = int(c.get("pos", 0)), int(c.get("n", 1))
        pool = [ln for ln in pool if place_ok(ln, pos, n)]      # 句子里说的队内名次要和真实名次对得上（垫底 / 能排中间）
        by_t: dict = {}
        for ln in pool:
            by_t.setdefault(ln["trigger"], []).append(ln)

        def free(t: str, skip_hist: bool, skip_chan: bool = False) -> list:
            # 中英两句都得放得下：这样两种语言挑到的是同一条（同一个种子、同一批候选）
            return [ln for ln in by_t.get(t, []) if ln["id"] not in used and ln["id"] not in held
                    and not (skip_hist and ln["id"] in hist)
                    and not (skip_chan and ln["id"] in chan)
                    and all(0 < len(render(ln, c, lg)) <= MAX_LEN[lg] for lg in ("zh", "en"))]

        def draw(cands: list) -> dict:
            # 加权：频道里最近用得多的降权，说到本局强 / 弱项的优先；同一个种子 + 同一批候选 + 同一份频道记录 → 同一句
            ws = [weight(ln, chan, specific(ln)) for ln in cands]
            x = rng.random() * sum(ws)
            for ln, w in zip(cands, ws):
                x -= w
                if x < 0:
                    return ln
            return cands[-1]

        chosen = None
        prior = g.get("prior") or {}
        was = prior.get(c.get("key"))
        held = set(prior.values()) - {was}           # 别人这一局当时的句子先留给他们（排在前面、没有记录的人不抢）
        if was:
            # 重画同一局：当时挑的那一句只要现在还成立（触发词还在、事实还满足、本局没被别人用掉），就原样沿用
            chosen = next((ln for t in trigs for ln in free(t, False) if ln["id"] == was), None)
        # ① 本局别人没用过的触发词、这个人和这个频道最近都没用过的句子 → ② 允许频道里最近用过（按次数降权）
        # → ③ 允许重复触发词 → ④ 允许这个人最近用过 → ⑤ 都允许
        for skip_t, skip_hist, skip_chan in () if chosen else ((True, True, True), (True, True, False), (False, True, False), (True, False, False),
                                             (False, False, False)):
            for t in trigs:
                if skip_t and t in used_t:
                    continue
                cands = free(t, skip_hist, skip_chan)
                if cands:
                    chosen = draw(cands)
                    break
            if chosen:
                break
        if chosen is None:
            # 这个人成立的触发词在池里都没有可用的句子（池子不全 / 全被用掉）：保底句。不借别的触发词的句子——
            # 那些句子说的事这个人不一定成立
            fb = [ln for ln in FALLBACK if ln["band"] == band]
            want = "decent_but_last" if "decent_but_last" in trigs else "mediocre" if "mediocre" in trigs else ""
            chosen = dict(next((ln for ln in fb if ln["trigger"] == want), fb[0]))
        used.add(chosen["id"])
        used_t.add(chosen["trigger"])
        g.setdefault("picked", {})[c.get("key")] = chosen["id"]
        return chosen

    def generate(self, game_ctx: dict, player_ctx: dict, tone: str = "roast") -> str:
        lang = game_ctx.get("lang") or "zh"
        line = self.pick(game_ctx, player_ctx)
        return render(line, player_ctx, lang)


class AIProvider(Provider):
    """给以后的模型生成留的接口。2.1.0 不联网、不读任何 key：永远返回空串，调用方退回句子池。
    实现时：把 game_ctx / player_ctx（都是游戏内数据；`player_ctx["band"]` = top 正常评价 / bottom 毒舌，
    `player_ctx["trigger"]` / `["triggers"]` = 按数据成立的评价角度，其余键 = 本局事实）和 tone 组织成提示词（`prompt()`），返回一句话；
    `game_ctx["retry"]` 为真 = 上一句超长，请重写得更短。超长 / 为空 / 出错都由 `generate()` 兜底。"""
    name = "ai"

    def generate(self, game_ctx: dict, player_ctx: dict, tone: str = "roast") -> str:
        return ""


def prompt(lang: str = "zh") -> str:
    """给模型的固定要求（ui-spec §2.6；宁可生成时就限长）。"""
    if str(lang).startswith("zh"):
        return (f"给每位队友各写一句不超过 {PROMPT_LEN['zh']} 个汉字的赛后短评，一句话、一个句号，不用 emoji、不用 @、不带网址、"
                "不写玩家名、不写分数和名次数字；损友语气，可以玩梗，不骂人、不涉及外貌 / 地域 / 性别 / 家人；只说本局表现；"
                "每人一句，返回 JSON 数组，顺序与输入的 puuid 一致。")
    return (f"Write one post-game line per teammate, at most {PROMPT_LEN['en']} characters each: one sentence, no emoji, no @, "
            "no URLs, no player names, no scores or rank numbers. Tone: a friend roasting a friend; no insults, nothing about "
            "looks, origin, gender or family; only this game's play. One per player, as a JSON array in input puuid order.")


PROVIDERS = {"template": TemplateProvider, "ai": AIProvider}
_provider_name = "template"


def set_provider(name: str) -> None:
    """设置里的 `commentary_provider`；认不出的名字按 template。"""
    global _provider_name
    _provider_name = name if name in PROVIDERS else "template"


CUT = "。！？；，.!?;,"                     # 分句标点：超长时在这里截
SENT_END = "。！？.!?"
_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.I)
_MENTION_RE = re.compile(r"@everyone|@here|<[@#][!&]?\d+>|<a?:\w+:\d+>|@")
_EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍\U000E0020-\U000E007F]")


def _lang(lang) -> str:
    return "zh" if str(lang or "").startswith("zh") else "en"


def scrub(s, name: str = "") -> str:
    """清洗（ui-spec §2.6，顺序固定）：① 换行 → 空格、连续空白合一；② 删除 emoji、URL、@ 提及、自定义表情；
    ③ 句首是这名玩家的名字 + 冒号 / 逗号 → 删掉（名字已经在同一行）。不截断、不转义。"""
    s = " ".join(str(s or "").split())
    s = _EMOJI_RE.sub("", _MENTION_RE.sub("", _URL_RE.sub("", s)))
    s = " ".join(s.split())
    nm = str(name or "").split("#")[0].strip()
    if nm and s.lower().startswith(nm.lower()):
        rest = s[len(nm):].lstrip()
        if rest[:1] in "：:，,、":
            s = rest[1:].lstrip()
    return s


def cut(s: str, limit: int) -> str:
    """超过 limit 个字符 → 在上限内最后一个分句标点处截（句末标点保留，逗号类去掉）；没有、或截完不足 5 个字 → 硬截到
    limit − 1 加 …。"""
    if len(s) <= limit:
        return s
    head = s[:limit]
    k = max(head.rfind(c) for c in CUT)
    if k >= 4:
        return head[:k + 1] if head[k] in SENT_END else head[:k].rstrip()
    return s[:limit - 1].rstrip() + "…"


def clean_comment(s, lang: str = "zh", name: str = "") -> str:
    """一句短评的清洗 + 限长（中文 18 / 其他 36）。Markdown 转义不在这里做（图里画原文；进 Discord 文字时由
    postgame.md_escape 转义）。"""
    lang = _lang(lang)
    s = scrub(s, name)
    if len(s) > MAX_LEN[lang]:
        log.warning("短评超过 %d 个字符，已截断", MAX_LEN[lang])
        s = cut(s, MAX_LEN[lang])
    return s


def generate(game_ctx: dict, player_ctx: dict, tone: str = "roast") -> str:
    """一句短评（已清洗，≤ MAX_LEN）。选中的 provider 超长 → 让它重写一次 → 仍超长 → 截断；给不出来（空 / 抛异常）→ 模板。"""
    tone = tone if tone in TONES else "roast"
    lang = _lang(game_ctx.get("lang"))
    name = player_ctx.get("name") or ""
    if _provider_name != "template":
        try:
            prov = PROVIDERS[_provider_name]()
            s = scrub(prov.generate(game_ctx, player_ctx, tone), name)
            if len(s) > MAX_LEN[lang]:
                s = scrub(prov.generate(dict(game_ctx, retry=True), player_ctx, tone), name) or s
        except Exception:
            log.info("短评 provider %s 出错，改用模板", _provider_name, exc_info=True)
            s = ""
        if s:
            game_ctx["by"] = _provider_name
            return clean_comment(s, lang)
    return clean_comment(TemplateProvider().generate(game_ctx, player_ctx, tone), lang, name)


def eligible(rep) -> list:
    """本局有短评的人：我们这一队（斗魂 = 我的小队）里计分的真人。重开 / 没评分的局 → []。按名次排（先挑句子的先后）。"""
    from . import postgame as P
    if not P.rated(rep) or (rep.score8 or {}).get("remake"):
        return []
    ps = [p for p in P.squad(rep) if not getattr(p, "afk", False) and not getattr(p, "bot", False)]
    return ps


def _fill(rep, tone: str, state: dict) -> None:
    ps = eligible(rep)
    ctxs = [(p, player_context(p, rep)) for p in ps]
    h = None if getattr(rep, "no_history", False) else _history
    keys = [p.key for p in ps]
    hist = h.recent(rep.game_id, keys) if h is not None and not getattr(rep, "channel_only", False) else {}
    chan = h.channel(rep.game_id, scope_of(rep)) if h is not None and rep.game_id else {}
    was = h.prior(rep.game_id, scope_of(rep), keys) if h is not None and rep.game_id else {}
    by = "template"
    for lang in ("zh", "en"):
        g = game_context(rep, lang, hist, chan, was)
        state[lang] = {p.key: s for p, s in ((p, generate(g, c, tone)) for p, c in ctxs) if s}
        by = g.get("by") or by
        if lang == "zh":
            state["ids"] = dict(g.get("picked") or {})          # 句子池里的 id（模型出的句子没有）
    state["by"] = by                     # 实际出句的 provider（只进读屏替代文字的前缀与日志；可见文字里不署名）
    state["meta"] = {p.key: {"band": c["band"], "trigger": c["trigger"]} for p, c in ctxs}
    from . import comment_alias as CA
    apply_alias(rep, state, ctxs, CA.of_rep(rep), chan)      # 配了代称（这台电脑的设置）：最多换一个人的句子
    have = min(len(state["zh"]), len(state["en"]))
    state["status"] = "ok" if have >= len(ps) else ("partial" if have else "failed")
    state["at"] = time.time()
    for p in rep.players:
        p.comment = state["zh"].get(p.key, "")
    remember(rep, state["ids"])
    if state["ids"] and _records(rep):
        _history.add_channel(rep.game_id, scope_of(rep), state["ids"])


_PENDING: dict = {}


def assign(rep, tone: str = "roast") -> dict:
    """给本局有短评的人（`eligible`）各生成中英一句，写到 `rep.comments`：
    {"zh": {key: 句}, "en": {key: 句}, "by": provider, "status": "ok" | "partial" | "pending" | "failed" | "late", "at": 到达时刻}
    和 `p.comment`（中文）。快的 provider 当场出句；慢的（`Provider.slow`）放后台线程，先返回 status = "pending"，
    发送方用 `wait()` 等。"""
    state: dict = {"zh": {}, "en": {}, "by": "template", "status": "pending", "at": 0.0}
    rep.comments = state
    for p in rep.players:
        p.comment = ""
    slow = bool(getattr(PROVIDERS.get(_provider_name, TemplateProvider), "slow", False))
    if not slow:
        try:
            _fill(rep, tone, state)
        except Exception:
            state["status"] = "failed"                 # 快的 provider 出错：不留 pending（没有人会来等它）
            raise
        return state
    done = threading.Event()
    _PENDING[id(state)] = done            # 事件不放进 rep.comments（那份字典会被复制 / 存盘）

    def run():
        try:
            _fill(rep, tone, state)
        except Exception:
            log.warning("短评生成出错", exc_info=True)
            state["status"] = "failed"
        finally:
            done.set()
            _PENDING.pop(id(state), None)
    threading.Thread(target=run, name="commentary", daemon=True).start()
    return state


def wait(rep, timeout: float = WAIT_S) -> bool:
    """等后台的短评最多 timeout 秒。返回 True = 已经有结果（成功或失败都算），False = 还在等。"""
    st = getattr(rep, "comments", None) or {}
    ev = _PENDING.get(id(st))
    if ev is None or st.get("status") != "pending":
        return True
    return bool(ev.wait(max(0.0, timeout)))


def status(rep, on: bool = True) -> str:
    """规格的 `comments.status`：off（设置关）/ ok / partial / pending / failed / late。"""
    if not on:
        return "off"
    return str((getattr(rep, "comments", None) or {}).get("status") or "failed")
