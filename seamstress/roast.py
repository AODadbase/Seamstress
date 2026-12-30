"""毒舌称号 + 全队一句话（2.1.0 R210 round 4）。

两个随包的文案文件（文案单独维护，代码里没有句子）：
- `roast_titles.json`：[{"id", "mode": sr | aram | arena | any, "trigger", "zh", "en", "requires"?}]——给**后段**玩家的本局称号。
  触发词就是短评后段的那一套（`commentary.BOTTOM_TRIGGERS`，不含 decent_but_last），判定也用短评的 `player_context`——
  同一份数据、同一套门槛，不另写一遍。后段 = 我们这一队最后 2 名，而且确实低于全场平均（`commentary.bands` +
  `_bottom_triggers` 的门槛）；打得不差只是垫底的人（decent_but_last）保留普通称号。称号的触发词尽量和他那句短评的不一样
  （短评说他送，称号就说他没输出），一局内称号不重复。只是**本局播报称号**（`p.btitle`）：不进称号收藏 / 名人堂 / 任何计数。
- `team_roast.json`：[{"id", "mode", "trigger", "zh", "en", "requires"?}]——**输了而且全队都打得差**的时候，结果字标旁边的一句话。
  触发词 all_bad / all_feed / no_damage_team / stomped / thrown / no_objectives（峡谷）/ arena_bottom。

`requires`：句子里写了绝对的事实（"一条龙都没摸到""一秒没领先过"）→ 列出必须成立的事实名（`TEAM_FACTS` / `TITLE_FACTS`），
本局不成立就不用这一句。事实算不出来（没有时间线 / 对局详情）= 不成立。

接口和短评一样：`TeamProvider.generate(team_ctx, lang) -> str`；现在只有句子池（`TeamPool`），`TeamAI` 是给以后模型生成留的
空实现（不联网，返回空串 → 退回句子池）。同一局永远是同一句（种子 = 对局 id）。结果写在 `rep.team_comment`
（{"zh", "en", "id", "trigger", "by"}；没有 = {}），存档里是 `game["team_comment"]`，以后的语音播报读同一句。
"""
from __future__ import annotations

import json
import logging
import os
import random

from . import commentary as C

log = logging.getLogger(__name__)

TITLES_FILE = "roast_titles.json"
TEAM_FILE = "team_roast.json"
MODES = ("sr", "aram", "arena", "any")
TITLE_TRIGGERS = tuple(t for t in C.BOTTOM_TRIGGERS if t != "decent_but_last")
TEAM_TRIGGERS = ("all_bad", "all_feed", "no_damage_team", "stomped", "thrown", "no_objectives", "arena_bottom")
TEAM_SR_ONLY = frozenset({"no_objectives"})
TEAM_ARENA_ONLY = frozenset({"arena_bottom"})
HIST_TITLE, HIST_TEAM = "title|", "team|"      # 短评历史文件（commentary.History）里的键前缀：这个人最近的毒舌称号 / 最近的全队一句话
TITLE_LEN = {"zh": (2, 6), "en": (1, 22)}
TEAM_MAX = {"zh": 16, "en": 34}
TITLE_FACTS = ("team_last", "arena_last", "enemy_baron", "enemy_soul") + C.FACTS
TEAM_FACTS = ("five", "never_ahead", "short", "long", "zero_dragons", "zero_objectives", "all_drakes_heralds", "dmg_far_behind", "grey_heavy")
# 泛泛的毒舌（没有具体毛病，只是"没存在感 / 躺 / 拖后腿"）要明显低于全场平均才发：内部分差这么多（显示上约 0.8）
GENERIC = frozenset({"invisible", "carried", "dragged_down"})
GENERIC_GAP = 6.0
ROAST_MAX = 43.0       # 内部分高于这个（显示约 8.6）= 绝对水平不差，不发毒舌称号
GENERIC_MAX = 40.0     # 泛泛的毒舌要到这个水平以下（显示约 8.2）
# 称号条件的说明（下拉回执 / 面板里称号下面那一行）：只说本局事实，不解释评分
HOW = {
    "feed": ("阵亡次数明显多于场上其他人", "Died far more often than anyone else"),
    "no_damage": ("对英雄的伤害在队里占比很低", "A very small share of the team's damage"),
    "no_farm": ("全队经济最低", "Lowest gold on the team"),
    "absent": ("队伍的击杀很少有你参与", "Missing from most of the team's kills"),
    "lane_lost": ("对线期落后对位很多", "Far behind the lane opponent early"),
    "no_vision_obj": ("视野和地图资源都很少参与", "Little vision and few objectives"),
    "useless_tank": ("扛了很多伤害，阵亡也多", "Soaked a lot of damage and still died a lot"),
    "invisible": ("这一局几乎没留下痕迹", "Barely left a mark on this game"),
    "carried": ("赢了，但自己的贡献很少", "Won, with very little of it yours"),
    "dragged_down": ("输了，而且在队里垫底", "Lost, at the bottom of the team"),
    "afk_like": ("参与度低得像没在打", "Participation so low it looked AFK"),
    "arena_early_out": ("小队早早出局", "Knocked out early"),
    "arena_passenger": ("名次靠队友，自己输出很少", "Placed on the teammates' damage"),
}


# ---------------------------------------------------------------- 文案文件
def _path(name: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), name)


def valid_entry(o, triggers: tuple, facts: tuple) -> str:
    """一条文案的结构检查；合规 → ""，否则是原因（给测试和日志）。长度 / 重复在测试里查。"""
    if not isinstance(o, dict):
        return "not an object"
    for k in ("id", "mode", "trigger", "zh", "en"):
        if not isinstance(o.get(k), str) or not o[k].strip():
            return f"missing {k}"
    if o["mode"] not in MODES:
        return "bad mode"
    if o["trigger"] not in triggers:
        return "bad trigger"
    req = o.get("requires", [])
    if not isinstance(req, list) or any(r not in facts for r in req):
        return "bad requires"
    return ""


_CACHE: dict = {}


def _load(name: str, triggers: tuple, facts: tuple, path: str | None = None) -> list:
    key = path or name
    if key in _CACHE:
        return _CACHE[key]
    out, seen = [], set()
    try:
        with open(path or _path(name), encoding="utf-8") as f:
            raw = json.load(f)
        for o in raw if isinstance(raw, list) else []:
            why = valid_entry(o, triggers, facts)
            if why or o["id"] in seen:
                log.warning("%s: 跳过一条（%s）：%r", name, why or "duplicate id", (o or {}).get("id") if isinstance(o, dict) else o)
                continue
            seen.add(o["id"])
            out.append({"id": o["id"], "mode": o["mode"], "trigger": o["trigger"], "zh": o["zh"].strip(), "en": o["en"].strip(),
                        "requires": list(o.get("requires") or [])})
    except (OSError, ValueError):
        log.warning("%s 读不到，本局没有这类文案", name, exc_info=True)
    _CACHE[key] = out
    return out


def load_titles(path: str | None = None) -> list:
    return _load(TITLES_FILE, TITLE_TRIGGERS, TITLE_FACTS, path)


def load_team(path: str | None = None) -> list:
    return _load(TEAM_FILE, TEAM_TRIGGERS, TEAM_FACTS, path)


BREAK_MARK = "|"
_BREAKS: dict = {}


def team_breaks(path: str | None = None) -> dict:
    """[refresh r3] 全队一句话的手工断点表：{原句: 断开的下标}。来自 team_roast.json 每条可选的 "br"
    （{"zh": "这把不是对面赢的，|是你们送的。", "en": "They didn't win it.|You gave it."}，用 | 标一处断点；英文的 | 顶替断开处的空格）。
    去掉 | 和原句对不上、不是正好一处的，那一条不进表（记日志），排版退回按宽度平衡。AI 现生成的句子不在表里。"""
    key = path or TEAM_FILE
    if key in _BREAKS:
        return _BREAKS[key]
    out: dict = {}
    try:
        with open(path or _path(TEAM_FILE), encoding="utf-8") as f:
            raw = json.load(f)
        for o in raw if isinstance(raw, list) else []:
            br = o.get("br") if isinstance(o, dict) else None
            if not isinstance(br, dict):
                continue
            for lg in ("zh", "en"):
                m, t = br.get(lg), o.get(lg)
                if not (isinstance(m, str) and isinstance(t, str)) or m.count(BREAK_MARK) != 1:
                    continue
                i = m.index(BREAK_MARK)
                if lg == "en":
                    ok = m.replace(BREAK_MARK, " ") == t.strip()
                else:
                    ok = m.replace(BREAK_MARK, "") == t.strip()
                if not ok:
                    log.warning("%s: %s 的断点和原句对不上，跳过", TEAM_FILE, o.get("id"))
                    continue
                out[t.strip()] = i if lg != "en" else i + 1
    except (OSError, ValueError):
        log.warning("%s 读不到，全队一句话按宽度平衡断行", TEAM_FILE, exc_info=True)
    _BREAKS[key] = out
    return out


def team_break(text: str) -> int | None:
    """这句在句子池断点表里的断开下标（text[:i] | text[i:]）；不在表里 → None。"""
    return team_breaks().get(" ".join(str(text or "").split()))


def _mode_ok(line: dict, profile: str) -> bool:
    """模式严格：峡谷的只在峡谷，大乱斗 / 斗魂的只在各自模式；mode = any 的在峡谷以外还要过一遍峡谷专属词。"""
    if line["mode"] != "any" and line["mode"] != profile:
        return False
    if profile not in ("sr", "aram", "arena") and line["mode"] != "any":
        return False
    if profile != "sr" and line["mode"] == "any" and C.sr_worded(line["zh"], line["en"]):
        return False
    if profile == "arena" and any(w in line["zh"] or w in line["en"].lower() for w in C.ARENA_BAN):
        return False
    return True


# ---------------------------------------------------------------- 本局事实
def _objectives(rep) -> tuple | None:
    """(我方, 敌方) 各 {"dragon", "baron", "herald", "tower"}；没有对局详情 → None。"""
    m = getattr(rep, "match", None) or {}
    teams = ((m.get("info") or {}).get("teams")) or m.get("teams") or []
    mine = next((p.team for p in rep.players if p.mine), None)
    if len(teams) != 2 or mine is None:
        return None
    out = {}
    for t in teams:
        if not isinstance(t, dict) or not isinstance(t.get("objectives"), dict):
            return None
        ob = t["objectives"]
        n = lambda k: int(((ob.get(k) or {}).get("kills")) or 0)          # noqa: E731
        out[int(t.get("teamId") or 0)] = {"dragon": n("dragon"), "baron": n("baron"), "herald": n("riftHerald"), "tower": n("tower")}
    if mine not in out:
        return None
    return out[mine], next(v for k, v in out.items() if k != mine)


def team_context(rep) -> dict:
    """我们这一队这一局的事实 + 是否够得上"全队挨喷" + 成立的触发词。模板和以后的模型读同一份。"""
    from . import postgame as P, score8
    prof = C._profile(rep)
    arena = prof == "arena"
    sq = [p for p in P.squad(rep) if not getattr(p, "afk", False) and not getattr(p, "bot", False)]
    them = [p for p in rep.players if not p.mine and not getattr(p, "afk", False)]
    avg = C.lobby_avg(rep)
    mins = max(1.0, float(rep.length or 0) / 60.0)
    tot = [float(p.total or 0) for p in sq]
    c = {"profile": prof, "n": len(sq), "game_id": rep.game_id, "mins": mins, "lobby_avg": avg,
         "team_avg": sum(tot) / len(tot) if tot else avg, "below": sum(1 for v in tot if v < avg - C._gap(C.NEAR, prof)),
         "kills": sum(p.kills for p in sq), "deaths": sum(p.deaths for p in sq),
         "kills_them": sum(p.kills for p in them), "dmg": sum(p.damage for p in sq), "dmg_them": sum(p.damage for p in them),
         "place": 0, "teams": 2, "win_cut": 1, "lost": False, "roast": False, "triggers": [], "facts": set()}
    me = next((p for p in rep.players if p.me), None)
    if arena:
        grp: dict = {}
        for p in rep.players:
            grp.setdefault(p.sub or p.team, []).append(p)
        c["teams"] = len(grp)
        cut = sum(1 for v in grp.values() if any(q.win for q in v))
        c["win_cut"] = cut if 0 < cut < c["teams"] else max(1, c["teams"] // 2)
        c["place"] = int(getattr(me, "place", 0) or 0)
        c["lost"] = bool(c["place"]) and c["place"] > c["win_cut"]
    else:
        c["lost"] = not rep.win
    if not P.rated(rep) or (rep.score8 or {}).get("remake") or not c["lost"] or c["n"] < 2:
        return c
    gap = avg - c["team_avg"]
    c["gap"] = gap
    facts = c["facts"]
    if c["n"] == 5 and len(P.squad(rep)) == 5:
        facts.add("five")
    if arena:
        # 斗魂：最后一名，而且小队每个人都明显低于全场平均
        last = c["place"] >= c["teams"]
        c["roast"] = c["teams"] >= 4 and last and c["below"] == c["n"] and gap >= ARENA_GAP
        if c["roast"]:
            c["triggers"] = ["arena_bottom"]
        return c
    # 峡谷 / 大乱斗：每个人都低于全场平均，而且全队平均明显低（差得不多的局不喷）
    # 大乱斗两队分数挨得近：门槛低一些，允许有一个人不在平均以下
    c["roast"] = (c["below"] == c["n"] and gap >= TEAM_GAP) if prof != "aram" else (c["below"] >= c["n"] - 1 and gap >= ARAM_GAP)
    if not c["roast"]:
        return c
    sr = prof == "sr"
    curve = None
    try:
        curve = P.curve_of(rep) if sr else None
    except Exception:
        log.debug("全队一句话：领先曲线算不出来", exc_info=True)
    lead = [float(v) for v in (curve or {}).get("lead") or []]
    trig = []
    peak = max(lead) if lead else None
    if lead and peak <= 0:
        facts.add("never_ahead")
    if mins <= (SHORT_MIN["sr"] if sr else SHORT_MIN["aram"]):
        facts.add("short")
    if mins >= (LONG_MIN["sr"] if sr else LONG_MIN["aram"]):
        facts.add("long")
    ob = _objectives(rep) if sr else None
    if ob:
        us, en = ob
        if us["dragon"] == 0 and en["dragon"] >= 1:
            facts.add("zero_dragons")
        if us["dragon"] + us["baron"] + us["herald"] == 0 and en["dragon"] + en["baron"] + en["herald"] >= 1:
            facts.add("zero_objectives")
            if en["dragon"] >= 1 and en["herald"] >= 1:
                facts.add("all_drakes_heralds")
    if c["dmg_them"] > 0 and c["dmg"] <= 0.6 * c["dmg_them"]:
        facts.add("dmg_far_behind")
    try:
        dead = sum(P.dead_time(p, rep) for p in sq) / (len(sq) * max(1.0, float(rep.length or 0)))
        if dead >= 0.25:
            facts.add("grey_heavy")
    except Exception:
        pass
    # 触发词（都建立在"输了 + 全队都差"之上）
    late = [v for t_, v in zip((curve or {}).get("minutes") or [], lead) if t_ >= THROWN_FROM]
    held = sum(1 for v in late if v >= THROWN_LEAD / 2)
    if (late and max(late) >= THROWN_LEAD and held >= 4) or (peak is None and c["kills"] >= c["kills_them"] * 1.15 + 3):
        trig.append("thrown")
    if ob and ob[0]["dragon"] + ob[0]["baron"] + ob[0]["herald"] == 0 and ob[1]["dragon"] + ob[1]["baron"] + ob[1]["herald"] >= 3:
        trig.append("no_objectives")
    if "thrown" not in trig and ("short" in facts or c["kills_them"] >= max(2 * c["kills"], c["kills"] + 12)
                                 or ("never_ahead" in facts and float((curve or {}).get("final") or 0) <= -STOMP_FINAL)):
        trig.append("stomped")
    floor = C.FEED_FLOOR.get(prof, 8)
    fed = sum(1 for p in sq if p.deaths >= floor)
    if fed >= max(2, c["n"] - 1) and c["deaths"] >= 1.5 * max(1, c["kills"]):
        trig.append("all_feed")
    if c["dmg_them"] > 0 and c["dmg"] <= 0.8 * c["dmg_them"]:
        trig.append("no_damage_team")
    trig.append("all_bad")
    c["triggers"] = trig
    c["display_gap"] = round(gap * score8.DISP_K, 2)
    return c


TEAM_GAP = 12.0         # 全队平均比全场平均低这么多（内部分；显示上两队平均差约 3 分）才算"全队都差"——差距不大的局不喷
ARAM_GAP = 6.5
ARENA_GAP = 12.0
THROWN_LEAD = 1.2       # 10 分钟以后领先曲线到过 +1.2（显示量纲）、而且领先了好几分钟，还输了 = 送掉的优势
THROWN_FROM = 10.0
STOMP_FINAL = 1.5
SHORT_MIN = {"sr": 20.0, "aram": 12.0}
LONG_MIN = {"sr": 25.0, "aram": 16.0}


def title_facts(p, c: dict, rep) -> set:
    """毒舌称号的 `requires`：这名玩家身上成立的事实。"""
    out = set(c.get("facts") or ())                       # has_carry / role_*：和短评同一份（commentary.player_context）
    if c.get("pos", 0) == c.get("n", 1) - 1 and c.get("n", 1) >= 2:
        out.add("team_last")
    if c.get("profile") == "arena" and c.get("place") and c.get("place") >= c.get("teams", 0):
        out.add("arena_last")
    ob = _objectives(rep) if c.get("profile") == "sr" else None
    if ob:
        if ob[1]["baron"] >= 1:
            out.add("enemy_baron")
        if ob[1]["dragon"] >= 4:
            out.add("enemy_soul")
    return out


# ---------------------------------------------------------------- 毒舌称号
def title_triggers(c: dict) -> list:
    """这名玩家够得上的毒舌角度（最贴切的在前）；[] = 保留普通称号。c = `commentary.player_context`。"""
    if c.get("band") != "bottom" or c.get("afk") or not c.get("rated", True):
        return []
    trigs = [t for t in c.get("triggers") or [] if t in TITLE_TRIGGERS]
    if "decent_but_last" in (c.get("triggers") or []):
        return []
    prof = c.get("profile", "")
    if c["total"] > C._th(ROAST_MAX, prof):                                # 绝对水平不算差（只是比这一局的人低）→ 保留普通称号
        return []
    if c["total"] > C._th(GENERIC_MAX, prof) or c["total"] > c["lobby_avg"] - C._gap(GENERIC_GAP, prof):
        trigs = [t for t in trigs if t not in GENERIC]        # 没到"很差"：有具体毛病才给，没有就保留普通称号
    return trigs


def _comment_trigger(rep, key: str) -> str:
    """他那句短评实际用的触发词（按池里的句子 id 查；模型出的句子 / 还没到 → 首选触发词）。"""
    cm = getattr(rep, "comments", None) or {}
    lid = (cm.get("ids") or {}).get(key)
    if lid:
        for ln in C.load_pool():
            if ln["id"] == lid:
                return ln["trigger"]
    return str(((cm.get("meta") or {}).get(key) or {}).get("trigger") or "")


def assign_titles(rep) -> dict:
    """给够得上的后段玩家把本局称号换成毒舌称号（`p.btitle = 文案 id`）。返回 {玩家 key: {"id", "trigger"}}。
    要在 `broadcast.assign` 和 `commentary.assign` 之后调（要知道短评用了哪个触发词）。"""
    out: dict = {}
    prof = C._profile(rep)
    pool = [ln for ln in load_titles() if _mode_ok(ln, prof)]
    used = {getattr(p, "btitle", "") for p in rep.players}
    used_t: set = set()
    for p in C.eligible(rep):
        c = C.player_context(p, rep)
        trigs = title_triggers(c)
        if not trigs:
            continue
        said = _comment_trigger(rep, p.key)
        facts = title_facts(p, c, rep)
        rng = random.Random(f"{rep.game_id}|{p.key}|title")
        # 顺序：和短评不同的角度、本局别人没用过的角度优先；实在没有再放宽
        order = ([t for t in trigs if t != said and t not in used_t] + [t for t in trigs if t != said and t in used_t]
                 + [t for t in trigs if t == said])
        for t in order:
            cands = [ln for ln in pool if ln["trigger"] == t and ln["id"] not in used and set(ln["requires"]) <= facts]
            cands = C.fresh(cands, C.recent_ids(rep.game_id, HIST_TITLE + p.key, rep))     # 这个人最近拿过的称号先避开
            if cands:
                ln = cands[rng.randrange(len(cands))]
                p.btitle = ln["id"]
                used.add(ln["id"])
                used_t.add(t)
                out[p.key] = {"id": ln["id"], "trigger": t}
                break
    C.remember(rep, {HIST_TITLE + k: v["id"] for k, v in out.items()})
    return out


# ---------------------------------------------------------------- 全队一句话
class TeamProvider:
    name = "base"

    def generate(self, team_ctx: dict, lang: str = "zh") -> str:
        raise NotImplementedError


class TeamPool(TeamProvider):
    """从 `team_roast.json` 里挑。`pick` 返回池里的那一条。具体的角度（送 / 没伤害 / 被碾 / 浪输 / 没资源）比泛泛的
    all_bad 优先（权重 3 : 1）；同一局同一句。"""
    name = "template"

    def pick(self, team_ctx: dict) -> dict | None:
        c = team_ctx
        if not c.get("roast"):
            return None
        prof = c.get("profile") or "sr"
        facts = set(c.get("facts") or ())
        trigs = list(c.get("triggers") or [])
        cands = [ln for ln in load_team() if ln["trigger"] in trigs and _mode_ok(ln, prof) and set(ln["requires"]) <= facts]
        if not cands:
            return None
        rng = random.Random(f"{c.get('game_id')}|team")
        specific = [t for t in trigs if t != "all_bad" and any(ln["trigger"] == t for ln in cands)]
        bag = [t for t in specific for _ in range(3)] + (["all_bad"] if any(ln["trigger"] == "all_bad" for ln in cands) else [])
        t = bag[rng.randrange(len(bag))]
        lines = C.fresh([ln for ln in cands if ln["trigger"] == t], list(c.get("recent") or ()))   # 最近用过的先避开
        return lines[rng.randrange(len(lines))]

    def generate(self, team_ctx: dict, lang: str = "zh") -> str:
        ln = self.pick(team_ctx)
        return ln["zh" if lang == "zh" else "en"] if ln else ""


class TeamAI(TeamProvider):
    """给以后的模型生成留的接口。2.1.0 不联网、不读任何 key：永远返回空串，调用方退回句子池。
    实现时：team_ctx（`team_context`：模式、人数、两队击杀 / 伤害、成立的触发词 `triggers`、成立的事实 `facts`）组织成提示词，
    返回一句（中文 ≤ 16 字 / 英文 ≤ 34 字符）；只说这一局的表现，不写评分和名次数字。"""
    name = "ai"

    def generate(self, team_ctx: dict, lang: str = "zh") -> str:
        return ""


TEAM_PROVIDERS = {"template": TeamPool, "ai": TeamAI}


def assign_team(rep) -> dict:
    """算出这一局的全队一句话，写到 `rep.team_comment`（没有 = {}）并返回。只在输了而且全队都打得差的时候有。"""
    rep.team_comment = {}
    try:
        c = team_context(rep)
    except Exception:
        log.warning("全队一句话：上下文算不出来", exc_info=True)
        return {}
    if not c.get("roast"):
        return {}
    c["recent"] = C.recent_ids(rep.game_id, HIST_TEAM, rep)
    ln = TeamPool().pick(c)
    out = {"zh": "", "en": "", "id": "", "trigger": "", "by": "template"}
    name = C._provider_name if C._provider_name in TEAM_PROVIDERS else "template"
    if name != "template":
        try:
            prov = TEAM_PROVIDERS[name]()
            got = {lg: C.cut(C.scrub(prov.generate(c, lg)), TEAM_MAX[lg]) for lg in ("zh", "en")}
            if got["zh"] and got["en"]:
                out.update(got, by=name, trigger=(c.get("triggers") or [""])[0])
        except Exception:
            log.info("全队一句话 provider %s 出错，改用句子池", name, exc_info=True)
    if not out["zh"] and ln:
        out.update(zh=ln["zh"], en=ln["en"], id=ln["id"], trigger=ln["trigger"])
    if not out["zh"]:
        return {}
    rep.team_comment = out
    if out["id"]:
        C.remember(rep, {HIST_TEAM: out["id"]})
    return out


