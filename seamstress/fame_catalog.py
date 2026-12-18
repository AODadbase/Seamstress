"""名人堂称号目录（E.10 v3：104 个，白银 46 / 黄金 36 / 棱彩 22）与解锁条件 DSL。

只放数据和解析：购买 / 装备 / 冲突判定 / 单挑在 `fame.py`，钱在 `coins.py`。

解锁条件 DSL（多个条件 = 全部满足；`req()` 展开成 A.4 #12 `fame_view.catalog[].req` 的人话行）：
- `a:<id>`                       解锁了某个成就（隐藏成就在触发前只显示"一个隐藏成就（解锁后显示）"）；
- `f:<family>:<silver|gold|prism>` 该族里**第一个**（门槛最低的）达到该档的成就；
- `n:<personal|team|champion|hidden|prism|all>:<k>` 已解锁的该类成就数 ≥ k；
- `own:<gold|prism>:<k>`         已拥有该档名人堂称号 ≥ k；
- `cs:<alias>`                   某英雄的彩蛋（`cs_secret@<cid>`，按 alias 找 cid；没有英雄目录时不满足）；
- `any(<条件>|<条件>[|…])`        任一组（主线 3 ①b，George 2026-12-18）：2–4 个上面的条件，满足任一即可；不嵌套。

长期目标规则（主线 3，George 2026-12-18）：成就目录里 `beyond` 的成就（ach_standard.BEYOND，预计 > 3,000 局）
不得作为单独条件出现；可以出现在任一组里，但同组至少一项不是 beyond；同组的可选项不能是同一族（同一条成就链）的不同档。
`check()` 逐条核对；`BEYOND_ALLOW` 是改条件之前暂时放过的旧引用（名人堂线程改 REGROUP.md 结论时删掉）。

位置族按 Amendment 7 / gate P4a 第 3 条用小写（`role_top` 等；E.10 表里写的是 `role_TOP`）。
import 时：数量 == `coins.FAME_TOTAL`、id 稳定且以 `hf_` 开头、条件逐条能解析、`achgen.check_unique(extra={"fame": …})`。
"""
from __future__ import annotations

from . import achgen as A
from .coins import FAME_TOTAL, MAX_STAKE

SIL, GLD, PRM = A.SIL, A.GLD, A.PRM
TIERS = (SIL, GLD, PRM)
PRICE = {SIL: 300, GLD: 800, PRM: 2400}          # E.10 / E.6c
DUEL_BASE = {SIL: 30, GLD: 80, PRM: 150}         # 强制单挑的基础注
REMATCH_CAP = MAX_STAKE                          # 重赛注封顶 300 = 单盘上限
COUNT_KINDS = ("personal", "team", "champion", "hidden", "prism", "all")

# (id, zh, en, rarity, (条件…))。2.0.3 WS4：称号改为英雄联盟主题命名，去掉每个称号的一句话描述；id 不变（已拥有的称号与横幅特效照旧对应）。
TITLES = (
    # ---- 白银 · 起步 12 个（无条件）
    ("hf_thimble", "峡谷新兵", "Rift Recruit", SIL, ()),
    ("hf_basting", "新锐", "Fresh Blade", SIL, ()),
    ("hf_spool", "兵线行者", "Wave Walker", SIL, ()),
    ("hf_patch", "再起", "Second Wind", SIL, ()),
    ("hf_pin", "斥候", "The Scout", SIL, ()),
    ("hf_hem", "守线人", "Line Holder", SIL, ()),
    ("hf_button", "河道哨兵", "River Sentry", SIL, ()),
    ("hf_tape", "计时者", "Timekeeper", SIL, ()),
    ("hf_chalk", "开路者", "Pathfinder", SIL, ()),
    ("hf_knot", "战友", "Comrade-in-Arms", SIL, ()),
    ("hf_lint", "清线手", "Wavebreaker", SIL, ()),
    ("hf_apron", "枕戈待旦", "Battle-Ready", SIL, ()),
    # ---- 白银 · 有条件 34 个
    ("hf_tailor", "峡谷老兵", "Rift Veteran", SIL, ("f:rift:gold",)),
    ("hf_shears", "行刑者", "Executioner", SIL, ("f:kills:gold",)),
    ("hf_silk", "坚毅", "Indomitable", SIL, ("f:spree:gold",)),
    ("hf_denim", "铁壁", "Ironclad", SIL, ("f:taken:gold",)),
    ("hf_velvet", "奥术之手", "Arcane Hand", SIL, ("f:magic:gold",)),
    ("hf_needle", "嗜血者", "Bloodletter", SIL, ("f:fb:gold",)),
    ("hf_seam", "团战支点", "Linchpin", SIL, ("f:kp:gold",)),
    ("hf_loom", "束缚者", "The Binder", SIL, ("f:ccgame:gold",)),
    ("hf_lace", "掌灯人", "Lightkeeper", SIL, ("f:wards:gold",)),
    ("hf_bobbin", "闪影", "Flashpoint", SIL, ("f:flash:gold",)),
    ("hf_seam_ripper", "破城者", "Siegebreaker", SIL, ("f:turrets:gold",)),
    ("hf_pincushion", "复生者", "Revenant", SIL, ("f:deaths:gold",)),
    ("hf_overlock", "千刃", "Myriad Blades", SIL, ("f:cs:gold",)),
    ("hf_buttonhole", "远见", "Farsight", SIL, ("f:vision:gold",)),
    ("hf_dart", "双刃", "Twin Blades", SIL, ("f:double:gold",)),
    ("hf_selvage", "上路守望", "Top Lane Warden", SIL, ("f:role_top:gold",)),
    ("hf_weft", "丛林猎手", "Wildstalker", SIL, ("f:role_jungle:gold",)),
    ("hf_warp", "鹰眼", "Hawkeye", SIL, ("f:role_bottom:gold",)),
    ("hf_lining", "执盾者", "Shieldbearer", SIL, ("f:role_utility:gold",)),
    ("hf_snow_stitch", "深渊行者", "Abyss Walker", SIL, ("f:aram:gold",)),
    ("hf_hexknit", "海克斯狂徒", "Hextech Maverick", SIL, ("f:kiwi:gold",)),
    ("hf_arena_cuff", "斗魂宿将", "Arena Veteran", SIL, ("f:arena:gold",)),
    ("hf_dragon_thread", "猎龙者", "Drakehunter", SIL, ("f:drakes:gold",)),
    ("hf_baron_hem", "虚空猎手", "Voidhunter", SIL, ("f:barons:gold",)),
    ("hf_purse", "聚金者", "Goldhoarder", SIL, ("f:gold:gold",)),
    ("hf_bandage", "战地医者", "Field Medic", SIL, ("f:hteam:gold",)),
    ("hf_bubble", "神盾", "Shieldwarden", SIL, ("f:shield:gold",)),
    ("hf_mender", "力挽狂澜", "Tide-Turner", SIL, ("f:comebacks:gold",)),
    ("hf_quickstitch", "闪击", "Blitz", SIL, ("f:quick:gold",)),
    ("hf_long_thread", "百炼", "Tempered", SIL, ("f:long:gold",)),
    ("hf_friend_knot", "百战之交", "Battle-Tested", SIL, ("f:fr_games:gold",)),
    ("hf_dice", "豪赌客", "High Roller", SIL, ("f:coin_bets:gold",)),
    ("hf_metronome", "战歌", "Warsong", SIL, ("f:app_music:gold",)),
    ("hf_tarot_pin", "占卜师", "The Diviner", SIL, ("f:app_tarot:gold",)),
    # ---- 黄金 36 个
    ("hf_couture", "峡谷之星", "Star of the Rift", GLD, ("f:mvp:gold", "f:wins:gold")),
    ("hf_brocade", "合围", "Encirclement", GLD, ("f:pg_five_w:gold",)),
    ("hf_embroider", "神算", "Sure Bet", GLD, ("f:coin_won:gold",)),
    ("hf_cape", "不灭", "Unkillable", GLD, ("f:deathless:gold",)),
    ("hf_runway", "中路主宰", "Mid Lane Sovereign", GLD, ("f:role_middle:gold",)),
    ("hf_tapestry", "全歼", "Annihilator", GLD, ("f:aces:gold", "f:pg_aces:gold")),
    ("hf_scissor_dance", "五杀之刃", "Pentablade", GLD, ("f:pentas:gold",)),
    ("hf_quilt_wall", "不破之壁", "The Bulwark", GLD, ("f:bulwark:gold", "f:taken:prism")),
    ("hf_archweaver", "奥术主宰", "Arcane Sovereign", GLD, ("f:magic:gold", "f:truedmg:gold")),
    ("hf_steel_needle", "致命锋刃", "Lethal Edge", GLD, ("f:phys:gold", "f:crit:gold")),
    ("hf_lighthouse", "烽火", "Beacon", GLD, ("a:sp_lighthouse", "f:visgame:gold")),
    ("hf_harvest", "收割者", "Harvester", GLD, ("a:sp_cs_machine",)),
    ("hf_iron_thimble", "铁卫", "Ironguard", GLD, ("f:ttank:gold",)),
    ("hf_red_thread", "誓约", "Sworn Bond", GLD, ("f:fr_aff:gold",)),
    ("hf_convoy", "战团", "Warband", GLD, ("f:pg_duo_w:gold", "f:pg_trio_w:gold")),
    ("hf_five_spools", "五人同心", "Five as One", GLD, ("a:fr_five_1", "f:pg_five:gold")),
    ("hf_dragon_robe", "远古之怒", "Elder's Wrath", GLD, ("f:drakes:gold", "f:elders:gold")),
    ("hf_baron_mantle", "双龙之主", "Lord of Both Pits", GLD, ("f:barons:gold", "a:sp_double_dragon")),
    ("hf_vanguard", "先锋", "Vanguard", GLD, ("f:ftower:gold", "f:heralds:gold")),
    ("hf_all_rounder", "五路全能", "Every Lane", GLD, ("a:role_all_20",)),
    ("hf_one_trick", "看家本领", "Signature Pick", GLD, ("a:cm_open_5",)),
    ("hf_hundred_faces", "千面", "Many-Faced", GLD, ("f:champs:gold",)),
    ("hf_sharpshooter", "神射", "Sharpshooter", GLD, ("a:cm_tag_marksman_5",)),
    ("hf_magister", "法术宗师", "Magister", GLD, ("a:cm_tag_mage_5",)),
    ("hf_hidden_sleeve", "影刃", "Shadowblade", GLD, ("a:cm_tag_assassin_5",)),
    ("hf_war_kilt", "战将", "Warlord", GLD, ("a:cm_tag_fighter_5",)),
    ("hf_plate_lining", "堡垒", "Bastion", GLD, ("a:cm_tag_tank_5",)),
    ("hf_heartguard", "护心之盾", "Heartguard", GLD, ("a:cm_tag_support_5",)),
    ("hf_bookmaker", "庄家", "The House", GLD, ("f:coin_won:gold", "f:coin_gain:gold")),
    ("hf_iou", "借势", "Leverage", GLD, ("a:loan_clean_10",)),
    ("hf_dueling_glove", "决斗者", "The Duelist", GLD, ("a:fame_duel_10",)),
    ("hf_night_owl", "夜行者", "Nightwalker", GLD, ("f:night:gold",)),
    ("hf_streak_ribbon", "势不可挡", "Momentum", GLD, ("f:streak:gold",)),
    ("hf_spark", "燎原", "Wildfire", GLD, ("f:pg_pentas:gold",)),
    ("hf_secret_keeper", "知秘者", "Keeper of Secrets", GLD, ("n:hidden:15",)),
    ("hf_collector", "功勋", "Decorated", GLD, ("f:ach_found:gold",)),
    # ---- 棱彩 22 个
    ("hf_spindle", "命运编织者", "Fateweaver", PRM, ("a:app_tarot_100", "n:hidden:20")),
    ("hf_fleece", "五杀之王", "Penta King", PRM, ("f:pentas:prism",)),
    ("hf_crowned", "加冕者", "The Crowned", PRM, ("a:fame_hold_7", "own:gold:3")),
    ("hf_seamstress", "终裁之剪", "The Final Cut", PRM, ("n:all:1000", "a:fame_buy_30")),
    ("hf_prism_thread", "棱光", "Prismlight", PRM, ("n:prism:25",)),
    ("hf_hexweave", "六维至臻", "The Sixfold", PRM, ("a:sp_hexagon",)),
    ("hf_midnight", "午夜之刃", "Midnight Blade", PRM, ("a:sp_midnight_penta",)),
    ("hf_mind_reader", "读心者", "Mind Reader", PRM, ("a:coin_perfect", "f:coin_won:prism")),
    ("hf_twin_souls", "灵魂羁绊", "Bound Souls", PRM, ("a:fr_aff_100", "f:fr_games:prism")),
    ("hf_round_table", "五王议会", "Council of Five", PRM, ("a:tx_every_lane", "f:pg_five_w:gold")),
    ("hf_thousand_threads", "万军之心", "Heart of the Legion", PRM, ("n:team:500",)),
    ("hf_grandmaster", "宗师", "Grandmaster", PRM, ("a:cm_open_20",)),
    ("hf_pantheon", "秘闻守护者", "Lorekeeper", PRM, ("a:cm_secret_5",)),
    ("hf_dragon_cloak", "龙魂之主", "Dragonsoul Lord", PRM, ("f:drakes:prism",)),
    ("hf_baron_crown", "虚空之冠", "Crown of the Void", PRM, ("f:barons:prism",)),
    ("hf_tower_tailor", "塔陨", "Towerfall", PRM, ("a:turrets_1000",)),
    ("hf_eternal", "永恒", "Eternal", PRM, ("a:app_launch_100", "a:sp_anniversary")),
    ("hf_quartet", "四杀安魂曲", "Quadra Requiem", PRM, ("f:quadras:prism",)),
    ("hf_vestments", "圣愈", "Lifebinder", PRM, ("f:heal:prism", "f:hteam:prism")),
    ("hf_unbroken", "不败", "Undefeated", PRM, ("f:streak:prism",)),
    ("hf_sharkskin", "赌桌之鲨", "The Shark", PRM, ("a:loan_comeback",)),
    ("hf_little_seamstress", "圣雾之心", "Heart of the Mist", PRM, ("cs:Gwen",)),
)

IDS = tuple(t[0] for t in TITLES)
BY_ID = {t[0]: {"id": t[0], "zh": t[1], "en": t[2], "rarity": t[3], "req": tuple(t[4]), "price": PRICE[t[3]],
                "duel_base": DUEL_BASE[t[3]]} for t in TITLES}


def get(tid: str) -> dict | None:
    return BY_ID.get(str(tid or ""))


def rarity(tid: str) -> str:
    e = BY_ID.get(str(tid or ""))
    return e["rarity"] if e else ""


# ---------------------------------------------------------------- DSL
ANY_MIN, ANY_MAX = 2, 4

# 改条件之前暂时放过的 beyond 引用：(称号 id, 条件原文)。名人堂线程按 REGROUP.md 结论改条件后删掉对应行。
BEYOND_ALLOW = frozenset({
    ("hf_five_spools", "a:fr_five_1"),
    ("hf_midnight", "a:sp_midnight_penta"),
})


def parse(cond: str) -> dict:
    """一条条件 → {"kind": ach|family|count|own|secret|any, …}。写错 → ValueError（import 时就报）。"""
    cond = str(cond)
    if cond.startswith("any(") and cond.endswith(")"):
        items = cond[4:-1].split("|")
        if not ANY_MIN <= len(items) <= ANY_MAX:
            raise ValueError(f"bad fame condition (any needs {ANY_MIN}-{ANY_MAX} items): {cond!r}")
        subs = [parse(x) for x in items]
        if any(q["kind"] == "any" for q in subs):
            raise ValueError(f"bad fame condition (nested any): {cond!r}")
        return {"kind": "any", "items": subs, "conds": items}
    head, _sep, rest = cond.partition(":")
    parts = rest.split(":") if rest else []
    if head == "a" and len(parts) == 1 and parts[0]:
        return {"kind": "ach", "id": parts[0]}
    if head == "f" and len(parts) == 2 and parts[1] in TIERS:
        return {"kind": "family", "family": parts[0], "tier": parts[1]}
    if head == "n" and len(parts) == 2 and parts[0] in COUNT_KINDS and parts[1].isdigit():
        return {"kind": "count", "what": parts[0], "need": int(parts[1])}
    if head == "own" and len(parts) == 2 and parts[0] in (GLD, PRM) and parts[1].isdigit():
        return {"kind": "own", "tier": parts[0], "need": int(parts[1])}
    if head == "cs" and len(parts) == 1 and parts[0]:
        return {"kind": "secret", "alias": parts[0]}
    raise ValueError(f"bad fame condition: {cond!r}")


def family_first(cat, family: str, tier: str) -> dict | None:
    """该族里第一个（门槛最低的）达到该档的成就定义。索引按目录对象缓存（目录只读，换英雄目录会换对象）。
    档位按 `rarity0`（主线 3 ① 改标签之前的原档位）：改标签不改变名人堂条件指向哪一条成就。"""
    idx = getattr(cat, "_fame_first", None)
    if idx is None:
        idx = {}
        for e in cat.entries:
            k = (e["family"], e.get("rarity0", e["rarity"]))
            cur = idx.get(k)
            if cur is None or (e.get("need", 0), e["id"]) < (cur.get("need", 0), cur["id"]):
                idx[k] = e
        try:
            cat._fame_first = idx
        except AttributeError:
            pass
    return idx.get((family, tier))


def target(cat, q: dict) -> dict | None:
    """一条（非 any）条件指向的成就定义：a: → 那条；f: → 族里第一个达到该档的；其余（计数 / 称号 / 彩蛋）→ None。"""
    if q["kind"] == "ach":
        return cat.get(q["id"])
    if q["kind"] == "family":
        return family_first(cat, q["family"], q["tier"])
    return None


def _beyond(cat, q: dict) -> bool:
    e = target(cat, q)
    return bool(e and e.get("beyond"))


def check(cat=None) -> list:
    """逐条解析并核对引用（id / family / 档位存在）和长期目标规则；返回问题列表（空 = 全对）。
    cs: 只核对写法（英雄目录运行时才有；彩蛋不是 beyond）。"""
    cat = cat if cat is not None else A.build()
    bad = []
    for tid, _zh, _en, _r, conds in TITLES:
        for c in conds:
            try:
                q = parse(c)
            except ValueError as e:
                bad.append(f"{tid}: {e}")
                continue
            for sub in (q["items"] if q["kind"] == "any" else [q]):
                if sub["kind"] == "ach" and cat.get(sub["id"]) is None:
                    bad.append(f"{tid}: unknown achievement {sub['id']}")
                elif sub["kind"] == "family" and family_first(cat, sub["family"], sub["tier"]) is None:
                    bad.append(f"{tid}: no {sub['tier']} tier in family {sub['family']}")
            if q["kind"] == "any":
                if all(_beyond(cat, sub) for sub in q["items"]):
                    bad.append(f"{tid}: every option of {c} is a long-term (beyond) achievement")
                fams = [e["family"] for e in (target(cat, sub) for sub in q["items"]) if e]
                if len(fams) != len(set(fams)):
                    bad.append(f"{tid}: options of {c} are tiers of the same achievement chain")
            elif _beyond(cat, q) and (tid, c) not in BEYOND_ALLOW:
                bad.append(f"{tid}: {c} is a long-term (beyond) achievement; put it in any(...) with a reachable option")
    return bad


def _self_check() -> None:
    if len(TITLES) != FAME_TOTAL or len(BY_ID) != FAME_TOTAL:
        raise RuntimeError(f"fame catalog has {len(TITLES)} titles, coins.FAME_TOTAL = {FAME_TOTAL}")
    if any(not t.startswith("hf_") for t in IDS):
        raise RuntimeError("fame ids must start with hf_")
    for t in TITLES:
        for c in t[4]:
            parse(c)
    A.check_unique(extra={"fame": list(IDS)})


_self_check()
