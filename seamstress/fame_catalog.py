"""名人堂称号目录（分层版：105 个，黑铁 45 / 铂金 33 / 钻石 18 / 宗师 9；E.10 v3 是 104 个三档）与解锁条件 DSL。

只放数据和解析：购买 / 装备 / 冲突判定 / 单挑在 `fame.py`，钱在 `coins.py`。

解锁条件 DSL（多个条件 = 全部满足；`req()` 展开成 A.4 #12 `fame_view.catalog[].req` 的人话行）：
- `a:<id>`                       解锁了某个成就（隐藏成就在触发前只显示"一个隐藏成就（解锁后显示）"）；
- `f:<family>:<silver|gold|prism>` 该族里**第一个**（门槛最低的）达到该档的成就；
- `n:<personal|team|champion|hidden|gold|prism|all>:<k>` 已解锁的该类成就数 ≥ k（gold / prism 按原档位）；
- `own:<T3|T2|T1|T0>:<k>`        已拥有该档（或更高档）名人堂称号 ≥ k；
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
ACH_TIERS = (SIL, GLD, PRM)                      # 成就档位（`f:` 条件用）；名人堂称号自己的档位是下面四档
TIERS = ACH_TIERS                                # 旧名，`f:` 条件的档位
T3, T2, T1, T0 = "T3", "T2", "T1", "T0"          # 黑铁 / 铂金 / 钻石 / 宗师（名人堂分层，George 2026-12-18）
FAME_TIERS = (T3, T2, T1, T0)
# 每档基准价（econ_sim 第四档定，REGROUP.md「价格和免费称号」）：档内可以浮动，但不越过相邻档（_self_check 核对）
PRICE = {T3: 300, T2: 900, T1: 2400, T0: 4800}
PRICE_OF: dict = {}                              # 单个称号的价格（不填 = 档位基准价）
DUEL_BASE = {T3: 30, T2: 90, T1: 150, T0: 240}   # 强制单挑的基础注（单盘仍封顶 MAX_STAKE）
REMATCH_CAP = MAX_STAKE                          # 重赛注封顶 300 = 单盘上限
# 旧三档口径 rarity（E.10 白银 / 黄金 / 棱彩）：贷款额度 E.6b 的称号部分、横幅特效 tfx_map、名人堂界面在 R-004 换四档之前的
# 筛选和配色都还读它。老称号保持 E.10 原值（分层不改老用户的额度和横幅）；默认按档位推：黑铁 → 白银、铂金 → 黄金、钻石 / 宗师 → 棱彩
LEGACY = {T3: SIL, T2: GLD, T1: PRM, T0: PRM}
RARITY_E10 = {"hf_loom": SIL, "hf_couture": GLD, "hf_dragon_robe": GLD, "hf_baron_mantle": GLD}   # 升档的 4 个：E.10 原值
COUNT_KINDS = ("personal", "team", "champion", "hidden", "gold", "prism", "all")
# 免费黑铁 3 个（George 2026-12-18 08:38）：装上就有 / 走完新手教程（onboard_v ≥ 1，跳过不算）/ 记录到第 1 局。由 CoinHub.free_titles 发
FREE_INSTALL, FREE_TUTORIAL, FREE_FIRST_GAME = "hf_thimble", "hf_basting", "hf_spool"
FREE = (FREE_INSTALL, FREE_TUTORIAL, FREE_FIRST_GAME)

# (id, zh, en, 档位 T3 黑铁 / T2 铂金 / T1 钻石 / T0 宗师, (条件…))。名人堂分层（REGROUP.md，George 2026-12-18）：四档 45 / 33 / 18 / 9；
# id 和顺序不变（已拥有的称号、横幅特效和界面排序照旧对应；乱斗之王排最后）。★ 占位已于 2026-12-19 按 REGROUP.md「和成就线对齐」换成成就线 ④a 的真实成就（乱斗之王的海克斯任一组待海克斯图鉴）。
TITLES = (
    ("hf_thimble", "峡谷新兵", "Rift Recruit", T3, ()),
    ("hf_basting", "新锐", "Fresh Blade", T3, ()),
    ("hf_spool", "兵线行者", "Wave Walker", T3, ()),
    ("hf_patch", "再起", "Second Wind", T3, ("a:comebacks_1",)),
    ("hf_pin", "斥候", "The Scout", T3, ("a:wkill_50",)),
    ("hf_hem", "守线人", "Line Holder", T3, ("a:taken_100k",)),
    ("hf_button", "河道哨兵", "River Sentry", T3, ("a:vision_1000",)),
    ("hf_tape", "计时者", "Timekeeper", T3, ("a:quick_1",)),
    ("hf_chalk", "开路者", "Pathfinder", T3, ("a:ftower_1",)),
    ("hf_knot", "战友", "Comrade-in-Arms", T3, ("a:party_3",)),
    ("hf_lint", "清线手", "Wavebreaker", T3, ("a:cs_1000",)),
    ("hf_apron", "枕戈待旦", "Battle-Ready", T3, ("a:games_10",)),
    ("hf_tailor", "峡谷老兵", "Rift Veteran", T3, ("f:rift:gold",)),
    ("hf_shears", "行刑者", "Executioner", T3, ("f:kills:gold",)),
    ("hf_silk", "坚毅", "Indomitable", T3, ("f:spree:gold",)),
    ("hf_denim", "铁壁", "Ironclad", T3, ("f:taken:gold",)),
    ("hf_velvet", "奥术之手", "Arcane Hand", T3, ("f:magic:gold",)),
    ("hf_needle", "嗜血者", "Bloodletter", T3, ("f:fb:gold",)),
    ("hf_seam", "团战支点", "Linchpin", T3, ("f:kp:gold",)),
    ("hf_loom", "束缚者", "The Binder", T1, ("a:ccgame_50", "a:cc_36k", "a:tcc_50")),  # 控制类 3 个（成就线 2026-12-18 确认）
    ("hf_lace", "掌灯人", "Lightkeeper", T3, ("f:wards:gold",)),
    ("hf_bobbin", "闪影", "Flashpoint", T3, ("f:flash:gold",)),
    ("hf_seam_ripper", "破城者", "Siegebreaker", T3, ("f:turrets:gold",)),
    ("hf_pincushion", "复生者", "Revenant", T3, ("f:deaths:gold",)),
    ("hf_overlock", "千刃", "Myriad Blades", T3, ("f:cs:gold",)),
    ("hf_buttonhole", "远见", "Farsight", T3, ("f:vision:gold",)),
    ("hf_dart", "双刃", "Twin Blades", T3, ("f:double:gold",)),
    ("hf_selvage", "上路守望", "Top Lane Warden", T3, ("f:role_top:gold",)),
    ("hf_weft", "丛林猎手", "Wildstalker", T3, ("f:role_jungle:gold",)),
    ("hf_warp", "鹰眼", "Hawkeye", T3, ("f:role_bottom:gold",)),
    ("hf_lining", "执盾者", "Shieldbearer", T3, ("f:role_utility:gold",)),
    ("hf_snow_stitch", "深渊行者", "Abyss Walker", T3, ("f:aram:gold",)),
    ("hf_hexknit", "海克斯狂徒", "Hextech Maverick", T3, ("f:kiwi:gold",)),
    ("hf_arena_cuff", "斗魂宿将", "Arena Veteran", T3, ("f:arena:gold",)),
    ("hf_dragon_thread", "猎龙者", "Drakehunter", T3, ("f:drakes:gold",)),
    ("hf_baron_hem", "虚空猎手", "Voidhunter", T3, ("f:barons:gold",)),
    ("hf_purse", "聚金者", "Goldhoarder", T3, ("f:gold:gold",)),
    ("hf_bandage", "战地医者", "Field Medic", T3, ("f:hteam:gold",)),
    ("hf_bubble", "神盾", "Shieldwarden", T3, ("f:shield:gold",)),
    ("hf_mender", "力挽狂澜", "Tide-Turner", T3, ("f:comebacks:gold",)),
    ("hf_quickstitch", "闪击", "Blitz", T3, ("f:quick:gold",)),
    ("hf_long_thread", "百炼", "Tempered", T3, ("f:long:gold",)),
    ("hf_friend_knot", "百战之交", "Battle-Tested", T3, ("f:fr_games:gold",)),
    ("hf_dice", "豪赌客", "High Roller", T3, ("f:coin_bets:gold",)),
    ("hf_metronome", "战歌", "Warsong", T3, ("f:app_music:gold",)),
    ("hf_tarot_pin", "占卜师", "The Diviner", T3, ("f:app_tarot:gold",)),
    ("hf_couture", "峡谷之星", "Star of the Rift", T1, ("a:mvp_30", "a:top3six_50", "a:wins_50")),
    ("hf_brocade", "合围", "Encirclement", T2, ("f:pg_five_w:gold", "a:aces_10")),
    ("hf_embroider", "神算", "Sure Bet", T2, ("f:coin_won:gold", "a:coin_bets_1")),
    ("hf_cape", "不灭", "Unkillable", T2, ("f:deathless:gold", "a:alive_25")),
    ("hf_runway", "中路主宰", "Mid Lane Sovereign", T2, ("f:role_middle:gold", "a:share_10")),
    ("hf_tapestry", "全歼", "Annihilator", T2, ("f:aces:gold", "f:pg_aces:gold")),
    ("hf_scissor_dance", "五杀之刃", "Pentablade", T2, ("f:pentas:gold", "a:triples_10")),
    ("hf_quilt_wall", "不破之壁", "The Bulwark", T2, ("f:bulwark:gold", "f:taken:prism")),
    ("hf_archweaver", "奥术主宰", "Arcane Sovereign", T2, ("f:magic:gold", "f:truedmg:gold")),
    ("hf_steel_needle", "致命锋刃", "Lethal Edge", T2, ("f:phys:gold", "f:crit:gold")),
    ("hf_lighthouse", "烽火", "Beacon", T2, ("a:sp_lighthouse", "f:visgame:gold")),
    ("hf_harvest", "收割者", "Harvester", T2, ("a:sp_cs_machine", "a:cs_10k")),
    ("hf_iron_thimble", "铁卫", "Ironguard", T2, ("f:ttank:gold", "a:taken_1m")),
    ("hf_red_thread", "誓约", "Sworn Bond", T2, ("f:fr_aff:gold", "a:fr_games_10")),
    ("hf_convoy", "战团", "Warband", T2, ("f:pg_duo_w:gold", "f:pg_trio_w:gold")),
    ("hf_five_spools", "五人同心", "Five as One", T2, ("any(a:fr_five_1|a:fr_sync_20)", "f:pg_five:gold")),
    ("hf_dragon_robe", "远古之怒", "Elder's Wrath", T1, ("any(a:hx_elder_heist|a:sp_double_elder)", "a:elders_10", "a:objdmg_10m")),
    ("hf_baron_mantle", "双龙之主", "Lord of Both Pits", T1, ("f:barons:gold", "a:sp_double_dragon", "a:bsteal_1")),
    ("hf_vanguard", "先锋", "Vanguard", T2, ("f:ftower:gold", "f:heralds:gold")),
    ("hf_all_rounder", "五路全能", "Every Lane", T2, ("a:role_all_20", "a:champs_50")),
    ("hf_one_trick", "看家本领", "Signature Pick", T2, ("a:cm_open_5", "a:sp_one_trick5")),
    ("hf_hundred_faces", "千面", "Many-Faced", T2, ("f:champs:gold", "a:modes_5")),
    ("hf_sharpshooter", "神射", "Sharpshooter", T2, ("a:cm_tag_marksman_5", "a:role_bottom_20")),
    ("hf_magister", "法术宗师", "Magister", T2, ("a:cm_tag_mage_5", "a:magic_1m")),
    ("hf_hidden_sleeve", "影刃", "Shadowblade", T2, ("a:cm_tag_assassin_5", "a:kills_1000")),
    ("hf_war_kilt", "战将", "Warlord", T2, ("a:cm_tag_fighter_5", "a:role_top_20")),
    ("hf_plate_lining", "堡垒", "Bastion", T2, ("a:cm_tag_tank_5", "a:bulwark_10")),
    ("hf_heartguard", "护心之盾", "Heartguard", T2, ("a:cm_tag_support_5", "a:role_utility_20")),
    ("hf_bookmaker", "庄家", "The House", T2, ("f:coin_won:gold", "f:coin_gain:gold")),
    ("hf_iou", "借势", "Leverage", T2, ("a:loan_clean_10", "a:coin_won_10")),
    ("hf_dueling_glove", "决斗者", "The Duelist", T2, ("a:fame_duel_10", "a:wins_50")),
    ("hf_night_owl", "夜行者", "Nightwalker", T2, ("f:night:gold", "a:streak_3")),
    ("hf_streak_ribbon", "势不可挡", "Momentum", T2, ("f:streak:gold", "a:wins_50")),
    ("hf_spark", "燎原", "Wildfire", T2, ("f:pg_pentas:gold", "a:party_50")),
    ("hf_secret_keeper", "知秘者", "Keeper of Secrets", T2, ("n:hidden:15", "a:hidden_10")),
    ("hf_collector", "功勋", "Decorated", T2, ("f:ach_found:gold", "a:ptitles_10")),
    ("hf_spindle", "命运编织者", "Fateweaver", T0, ("a:hx_fated", "a:app_tarot_100", "n:hidden:20")),
    ("hf_fleece", "五杀之王", "Penta King", T0, ("any(a:hx_flawless_penta|a:hx_penta_no_ult)", "a:pentas_10")),
    ("hf_crowned", "加冕者", "The Crowned", T1, ("a:fame_hold_7", "own:T2:3", "a:fame_duel_10")),
    ("hf_seamstress", "终裁之剪", "The Final Cut", T1, ("a:sp_five_titles", "n:all:1000", "a:fame_buy_30")),
    ("hf_prism_thread", "棱光", "Prismlight", T1, ("n:prism:25", "n:gold:150", "a:ach_found_300")),
    ("hf_hexweave", "八维至臻", "The Eightfold", T0, ("a:sp_hexagon", "a:top3six_10", "a:mvp_100")),
    ("hf_midnight", "午夜之刃", "Midnight Blade", T0, ("any(a:sp_midnight_penta|a:hx_midnight_quadra)", "a:pentas_5", "a:night_10")),
    ("hf_mind_reader", "读心者", "Mind Reader", T1, ("a:coin_perfect", "f:coin_won:prism", "a:coin_gain_5k")),
    ("hf_twin_souls", "灵魂羁绊", "Bound Souls", T1, ("a:fr_aff_90", "f:fr_games:prism", "a:pwins_100")),
    ("hf_round_table", "五王议会", "Council of Five", T1, ("a:tx_every_lane", "f:pg_five_w:gold", "a:role_all_20")),
    ("hf_thousand_threads", "万军之心", "Heart of the Legion", T1, ("n:team:500", "a:party_500", "a:ptitles_30")),
    ("hf_grandmaster", "百相", "The Myriad", T1, ("a:cm_open_20", "a:champs_100", "a:mvp_100")),
    ("hf_pantheon", "秘闻守护者", "Lorekeeper", T1, ("a:cm_secret_1", "n:hidden:30", "a:hidden_30")),
    ("hf_dragon_cloak", "龙魂之主", "Dragonsoul Lord", T0, ("a:hx_dragonslayer", "a:drakes_100", "a:elders_10")),
    ("hf_baron_crown", "虚空之冠", "Crown of the Void", T0, ("a:barons_100", "a:bsteal_5", "any(a:hx_solo_baron|a:hx_double_baron)")),
    ("hf_tower_tailor", "塔陨", "Towerfall", T1, ("a:turrets_1000", "a:inhib_200", "a:towers3_50")),
    ("hf_eternal", "永恒", "Eternal", T1, ("a:app_launch_100", "a:sp_anniversary", "a:games_1000")),
    ("hf_quartet", "四杀安魂曲", "Quadra Requiem", T1, ("any(a:hx_double_quadra|a:sp_quadra_deathless)", "a:quadras_20", "a:triples_50")),
    ("hf_vestments", "圣愈", "Lifebinder", T1, ("f:heal:prism", "a:hteam_1m", "a:medic_50")),
    ("hf_unbroken", "不败", "Undefeated", T1, ("a:streak_7", "a:wins_300", "a:deathless_10")),
    ("hf_sharkskin", "赌桌之鲨", "The Shark", T0, ("a:loan_comeback", "a:loan_clean_10", "any(a:loan_comeback_3|a:coin_round_1k)")),
    ("hf_little_seamstress", "圣雾之心", "Heart of the Mist", T0, ("cs:Gwen", "a:cm_secret_5")),
    ("hf_aram_king", "乱斗之王", "Lord of the Abyss", T0, ("a:aram_mvp_10", "a:aram_ka_40", "a:hx_aram_pacifist")),  # 海克斯图鉴子族到位后再加任一组
)

# 条件待开放（PM 2026-12-18）：★ 里占位条件可能比最终条件容易的 5 个先锁住，界面显示「条件待开放」，成就线第 ④ 期新成就
# 到了、条件换成最终版后从这里删掉。另外 3 个 ★（五人同心、五杀之王、午夜之刃）占位条件不比最终容易（最终是在占位上加
# 任一组的另一条路），照常开放。已经拥有的不受影响。
PENDING: frozenset = frozenset()       # 2026-12-19 成就线 ④a 的新成就已到位，5 个全部换成最终条件、解锁

IDS = tuple(t[0] for t in TITLES)
BY_ID = {t[0]: {"id": t[0], "zh": t[1], "en": t[2], "tier": t[3], "rarity": RARITY_E10.get(t[0], LEGACY[t[3]]), "req": tuple(t[4]),
                "price": PRICE_OF.get(t[0], PRICE[t[3]]), "duel_base": DUEL_BASE[t[3]], "free": t[0] in FREE, "pending": t[0] in PENDING} for t in TITLES}


def get(tid: str) -> dict | None:
    return BY_ID.get(str(tid or ""))


def rarity(tid: str) -> str:
    """旧三档口径（silver / gold / prism）：贷款额度、单挑之外的旧界面用。"""
    e = BY_ID.get(str(tid or ""))
    return e["rarity"] if e else ""


def tier(tid: str) -> str:
    """名人堂档位 T3 / T2 / T1 / T0；不认识的 id → ""。"""
    e = BY_ID.get(str(tid or ""))
    return e["tier"] if e else ""


# ---------------------------------------------------------------- DSL
ANY_MIN, ANY_MAX = 2, 4

# 改条件之前暂时放过的 beyond 引用：(称号 id, 条件原文)。名人堂线程按 REGROUP.md 结论改条件后删掉对应行。
BEYOND_ALLOW: frozenset = frozenset()   # 2026-12-19：五人同心、午夜之刃已改成任一组，旧引用清空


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
    if head == "own" and len(parts) == 2 and parts[0] in FAME_TIERS and parts[1].isdigit():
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
        if t[3] not in FAME_TIERS:
            raise RuntimeError(f"{t[0]}: tier {t[3]!r}")
        for c in t[4]:
            parse(c)
    for tid, p in PRICE_OF.items():                # 档内浮动不越过相邻档
        i = FAME_TIERS.index(BY_ID[tid]["tier"])
        lo = PRICE[FAME_TIERS[i - 1]] if i else 0
        hi = PRICE[FAME_TIERS[i + 1]] if i + 1 < len(FAME_TIERS) else float("inf")
        if not lo < p < hi:
            raise RuntimeError(f"{tid}: price {p} crosses a neighbouring tier")
    A.check_unique(extra={"fame": list(IDS)})


_self_check()
