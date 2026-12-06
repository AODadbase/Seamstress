"""名人堂称号目录（E.10 v3：104 个，白银 46 / 黄金 36 / 棱彩 22）与解锁条件 DSL。

只放数据和解析：购买 / 装备 / 冲突判定 / 单挑在 `fame.py`，钱在 `coins.py`。

解锁条件 DSL（多个条件 = 全部满足；`req()` 展开成 A.4 #12 `fame_view.catalog[].req` 的人话行）：
- `a:<id>`                       解锁了某个成就（隐藏成就在触发前只显示"一个隐藏成就（触发后揭晓）"）；
- `f:<family>:<silver|gold|prism>` 该族里**第一个**（门槛最低的）达到该档的成就；
- `n:<personal|team|champion|hidden|prism|all>:<k>` 已解锁的该类成就数 ≥ k；
- `own:<gold|prism>:<k>`         已拥有该档名人堂称号 ≥ k；
- `cs:<alias>`                   某英雄的彩蛋（`cs_secret@<cid>`，按 alias 找 cid；没有英雄目录时不满足）。

位置族按 Amendment 7 / gate P4a 第 3 条用小写（`role_top` 等；E.10 表里写的是 `role_TOP`）。
`hf_bookmaker` 中文名暂定"大庄家"：E.10 原文"庄家"与 B.9 成就 `coin_bets_200` 重名（E.10 要求不重名，gate P5 偏离，待 Reviewer 定名）。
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

# (id, zh, en, rarity, (条件…))；一句话文案（flavor）：v2 的 22 个沿用 v2 原表、新称号由 UI/UX 在 M1 写，
# 目录里先留空字符串（FLAVOR 表填上即可，接口字段已在）。
TITLES = (
    # ---- 白银 · 起步 12 个（无条件）
    ("hf_thimble", "顶针侠", "Thimble Knight", SIL, ()),
    ("hf_basting", "疏缝学徒", "Basting Apprentice", SIL, ()),
    ("hf_spool", "线轴守护者", "Spool Keeper", SIL, ()),
    ("hf_patch", "补丁英雄", "Patchwork Hero", SIL, ()),
    ("hf_pin", "大头针", "The Pin", SIL, ()),
    ("hf_hem", "锁边人", "Hemline", SIL, ()),
    ("hf_button", "纽扣收藏家", "Button Collector", SIL, ()),
    ("hf_tape", "量体师", "The Measurer", SIL, ()),
    ("hf_chalk", "粉笔画线", "Chalk Liner", SIL, ()),
    ("hf_knot", "打结专家", "Knot Expert", SIL, ()),
    ("hf_lint", "线头清道夫", "Lint Sweeper", SIL, ()),
    ("hf_apron", "围裙骑士", "Apron Knight", SIL, ()),
    # ---- 白银 · 有条件 34 个
    ("hf_tailor", "峡谷裁缝", "Rift Tailor", SIL, ("f:rift:gold",)),
    ("hf_shears", "金剪刀", "Golden Shears", SIL, ("f:kills:gold",)),
    ("hf_silk", "丝绸刺客", "Silk Assassin", SIL, ("f:spree:gold",)),
    ("hf_denim", "牛仔铁壁", "Denim Wall", SIL, ("f:taken:gold",)),
    ("hf_velvet", "天鹅绒之手", "Velvet Hand", SIL, ("f:magic:gold",)),
    ("hf_needle", "一针见血", "First-Stitch Blood", SIL, ("f:fb:gold",)),
    ("hf_seam", "无缝衔接", "Seamless", SIL, ("f:kp:gold",)),
    ("hf_loom", "织机指挥官", "Loom Commander", SIL, ("f:ccgame:gold",)),
    ("hf_lace", "蕾丝游侠", "Lace Ranger", SIL, ("f:wards:gold",)),
    ("hf_bobbin", "梭芯疾风", "Bobbin Gale", SIL, ("f:flash:gold",)),
    ("hf_seam_ripper", "拆线刀", "Seam Ripper", SIL, ("f:turrets:gold",)),
    ("hf_pincushion", "针插", "Pincushion", SIL, ("f:deaths:gold",)),
    ("hf_overlock", "包缝机", "Overlocker", SIL, ("f:cs:gold",)),
    ("hf_buttonhole", "扣眼哨兵", "Buttonhole Sentry", SIL, ("f:vision:gold",)),
    ("hf_dart", "省道", "The Dart", SIL, ("f:double:gold",)),
    ("hf_selvage", "布边守卫", "Selvage Guard", SIL, ("f:role_top:gold",)),
    ("hf_weft", "纬线猎手", "Weft Hunter", SIL, ("f:role_jungle:gold",)),
    ("hf_warp", "经线射手", "Warp Shooter", SIL, ("f:role_bottom:gold",)),
    ("hf_lining", "内衬", "The Lining", SIL, ("f:role_utility:gold",)),
    ("hf_snow_stitch", "雪地针脚", "Snow Stitch", SIL, ("f:aram:gold",)),
    ("hf_hexknit", "海克斯针织", "Hextech Knit", SIL, ("f:kiwi:gold",)),
    ("hf_arena_cuff", "竞技袖口", "Arena Cuff", SIL, ("f:arena:gold",)),
    ("hf_dragon_thread", "龙鳞线", "Dragonscale Thread", SIL, ("f:drakes:gold",)),
    ("hf_baron_hem", "男爵滚边", "Baron's Hem", SIL, ("f:barons:gold",)),
    ("hf_purse", "钱袋", "Coin Purse", SIL, ("f:gold:gold",)),
    ("hf_bandage", "绷带师", "Bandage Master", SIL, ("f:hteam:gold",)),
    ("hf_bubble", "气泡纱", "Bubble Gauze", SIL, ("f:shield:gold",)),
    ("hf_mender", "缝补匠", "The Mender", SIL, ("f:comebacks:gold",)),
    ("hf_quickstitch", "快针", "Quick Stitch", SIL, ("f:quick:gold",)),
    ("hf_long_thread", "长线", "Long Thread", SIL, ("f:long:gold",)),
    ("hf_friend_knot", "同心结", "Friendship Knot", SIL, ("f:fr_games:gold",)),
    ("hf_dice", "骰子扣", "Dice Button", SIL, ("f:coin_bets:gold",)),
    ("hf_metronome", "节拍器", "Metronome", SIL, ("f:app_music:gold",)),
    ("hf_tarot_pin", "塔罗别针", "Tarot Pin", SIL, ("f:app_tarot:gold",)),
    # ---- 黄金 36 个
    ("hf_couture", "高定大师", "Haute Couturier", GLD, ("f:mvp:gold", "f:wins:gold")),
    ("hf_brocade", "织锦将军", "Brocade General", GLD, ("f:pg_five_w:gold",)),
    ("hf_embroider", "金线刺绣师", "Gold Embroiderer", GLD, ("f:coin_won:gold",)),
    ("hf_cape", "披风之王", "King of Capes", GLD, ("f:deathless:gold",)),
    ("hf_runway", "峡谷 T 台", "Rift Runway", GLD, ("f:role_middle:gold",)),
    ("hf_tapestry", "战争挂毯", "War Tapestry", GLD, ("f:aces:gold", "f:pg_aces:gold")),
    ("hf_scissor_dance", "剪刀舞", "Scissor Dance", GLD, ("f:pentas:gold",)),
    ("hf_quilt_wall", "百衲墙", "Quilted Wall", GLD, ("f:bulwark:gold", "f:taken:prism")),
    ("hf_archweaver", "大织法师", "Archweaver", GLD, ("f:magic:gold", "f:truedmg:gold")),
    ("hf_steel_needle", "钢针", "Steel Needle", GLD, ("f:phys:gold", "f:crit:gold")),
    ("hf_lighthouse", "灯塔守夜人", "Lighthouse Keeper", GLD, ("a:sp_lighthouse", "f:visgame:gold")),
    ("hf_harvest", "丰收裁缝", "Harvest Tailor", GLD, ("a:sp_cs_machine",)),
    ("hf_iron_thimble", "铁顶针", "Iron Thimble", GLD, ("f:ttank:gold",)),
    ("hf_red_thread", "红线", "Red Thread", GLD, ("f:fr_aff:gold",)),
    ("hf_convoy", "车队旗", "Convoy Banner", GLD, ("f:pg_duo_w:gold", "f:pg_trio_w:gold")),
    ("hf_five_spools", "五线轴", "Five Spools", GLD, ("a:fr_five_1", "f:pg_five:gold")),
    ("hf_dragon_robe", "龙袍", "Dragon Robe", GLD, ("f:drakes:gold", "f:elders:gold")),
    ("hf_baron_mantle", "男爵斗篷", "Baron's Mantle", GLD, ("f:barons:gold", "a:sp_double_dragon")),
    ("hf_vanguard", "先锋臂章", "Vanguard Armband", GLD, ("f:ftower:gold", "f:heralds:gold")),
    ("hf_all_rounder", "全能裁缝", "All-Round Tailor", GLD, ("a:role_all_20",)),
    ("hf_one_trick", "一招鲜", "One-Trick", GLD, ("a:cm_open_5",)),
    ("hf_hundred_faces", "百面裁缝", "Hundred Faces", GLD, ("f:champs:gold",)),
    ("hf_sharpshooter", "神射手徽", "Sharpshooter's Crest", GLD, ("a:cm_tag_marksman_5",)),
    ("hf_magister", "法袍", "Magister's Robe", GLD, ("a:cm_tag_mage_5",)),
    ("hf_hidden_sleeve", "暗袖", "Hidden Sleeve", GLD, ("a:cm_tag_assassin_5",)),
    ("hf_war_kilt", "战裙", "War Kilt", GLD, ("a:cm_tag_fighter_5",)),
    ("hf_plate_lining", "板甲衬", "Plate Lining", GLD, ("a:cm_tag_tank_5",)),
    ("hf_heartguard", "护心镜", "Heartguard", GLD, ("a:cm_tag_support_5",)),
    ("hf_bookmaker", "大庄家", "The Bookmaker", GLD, ("f:coin_won:gold", "f:coin_gain:gold")),
    ("hf_iou", "欠条", "The IOU", GLD, ("a:loan_clean_10",)),
    ("hf_dueling_glove", "决斗手套", "Dueling Glove", GLD, ("a:fame_duel_10",)),
    ("hf_night_owl", "夜猫裁缝", "Night Owl Tailor", GLD, ("f:night:gold",)),
    ("hf_streak_ribbon", "连胜缎带", "Streak Ribbon", GLD, ("f:streak:gold",)),
    ("hf_spark", "火花", "Spark", GLD, ("f:pg_pentas:gold",)),
    ("hf_secret_keeper", "守秘人", "Secret Keeper", GLD, ("n:hidden:15",)),
    ("hf_collector", "收藏家", "The Collector", GLD, ("f:ach_found:gold",)),
    # ---- 棱彩 22 个
    ("hf_spindle", "命运纺锤", "Spindle of Fate", PRM, ("a:app_tarot_100", "n:hidden:20")),
    ("hf_fleece", "金羊毛", "The Golden Fleece", PRM, ("f:pentas:prism",)),
    ("hf_crowned", "加冕裁缝", "Crowned Tailor", PRM, ("a:fame_hold_7", "own:gold:3")),
    ("hf_seamstress", "首席裁缝", "The Seamstress", PRM, ("n:all:1000", "a:fame_buy_30")),
    ("hf_prism_thread", "棱彩丝线", "Prism Thread", PRM, ("n:prism:25",)),
    ("hf_hexweave", "六边形织物", "Hexagonal Weave", PRM, ("a:sp_hexagon",)),
    ("hf_midnight", "午夜剪影", "Midnight Silhouette", PRM, ("a:sp_midnight_penta",)),
    ("hf_mind_reader", "读心裁缝", "Mind-Reading Tailor", PRM, ("a:coin_perfect", "f:coin_won:prism")),
    ("hf_twin_souls", "灵魂双生", "Twin Souls", PRM, ("a:fr_aff_100", "f:fr_games:prism")),
    ("hf_round_table", "圆桌", "The Round Table", PRM, ("a:tx_every_lane", "f:pg_five_w:gold")),
    ("hf_thousand_threads", "千丝万缕", "Thousand Threads", PRM, ("n:team:500",)),
    ("hf_grandmaster", "宗师", "Grandmaster", PRM, ("a:cm_open_20",)),
    ("hf_pantheon", "万神殿", "Pantheon", PRM, ("a:cm_secret_5",)),
    ("hf_dragon_cloak", "龙魂披风", "Dragon Soul Cloak", PRM, ("f:drakes:prism",)),
    ("hf_baron_crown", "男爵之冠", "Baron's Crown", PRM, ("f:barons:prism",)),
    ("hf_tower_tailor", "千塔裁缝", "Thousand-Tower Tailor", PRM, ("a:turrets_1000",)),
    ("hf_eternal", "永恒织者", "Eternal Weaver", PRM, ("a:app_launch_100", "a:sp_anniversary")),
    ("hf_quartet", "四重奏", "Quartet", PRM, ("f:quadras:prism",)),
    ("hf_vestments", "圣衣", "Saintly Vestments", PRM, ("f:heal:prism", "f:hteam:prism")),
    ("hf_unbroken", "不断之线", "Unbroken Thread", PRM, ("f:streak:prism",)),
    ("hf_sharkskin", "鲨鱼皮", "Sharkskin", PRM, ("a:loan_comeback",)),
    ("hf_little_seamstress", "小裁缝", "Little Seamstress", PRM, ("cs:Gwen",)),
)
FLAVOR: dict = {}          # {id: (zh, en)}；UI/UX 在 M1 填（E.10）

IDS = tuple(t[0] for t in TITLES)
BY_ID = {t[0]: {"id": t[0], "zh": t[1], "en": t[2], "rarity": t[3], "req": tuple(t[4]), "price": PRICE[t[3]],
                "duel_base": DUEL_BASE[t[3]]} for t in TITLES}
_ORDER = {tid: i for i, tid in enumerate(IDS)}


def get(tid: str) -> dict | None:
    return BY_ID.get(str(tid or ""))


def rarity(tid: str) -> str:
    e = BY_ID.get(str(tid or ""))
    return e["rarity"] if e else ""


def flavor(tid: str) -> tuple[str, str]:
    return FLAVOR.get(tid, ("", ""))


# ---------------------------------------------------------------- DSL
def parse(cond: str) -> dict:
    """一条条件 → {"kind": ach|family|count|own|secret, …}。写错 → ValueError（import 时就报）。"""
    head, _sep, rest = str(cond).partition(":")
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
    """该族里第一个（门槛最低的）达到该档的成就定义。索引按目录对象缓存（目录只读，换英雄目录会换对象）。"""
    idx = getattr(cat, "_fame_first", None)
    if idx is None:
        idx = {}
        for e in cat.entries:
            k = (e["family"], e["rarity"])
            cur = idx.get(k)
            if cur is None or (e.get("need", 0), e["id"]) < (cur.get("need", 0), cur["id"]):
                idx[k] = e
        try:
            cat._fame_first = idx
        except AttributeError:
            pass
    return idx.get((family, tier))


def check(cat=None) -> list:
    """逐条解析并核对引用（id / family / 档位存在）；返回问题列表（空 = 全对）。cs: 只核对写法（英雄目录运行时才有）。"""
    cat = cat if cat is not None else A.build()
    bad = []
    for tid, _zh, _en, _r, conds in TITLES:
        for c in conds:
            try:
                q = parse(c)
            except ValueError as e:
                bad.append(f"{tid}: {e}")
                continue
            if q["kind"] == "ach" and cat.get(q["id"]) is None:
                bad.append(f"{tid}: unknown achievement {q['id']}")
            elif q["kind"] == "family" and family_first(cat, q["family"], q["tier"]) is None:
                bad.append(f"{tid}: no {q['tier']} tier in family {q['family']}")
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
