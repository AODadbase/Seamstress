"""名人堂称号的视觉数据：唯一来源（R-004 / 名人堂战报换皮）。

战报（Pillow，report_skin）和软件（JS，ui/title_visual.js，由 tools/gen_title_visual.py 生成）都只读这张表，
同一个称号只有一张脸。档位、纹章、配色、族、胶囊形状、字体、特效、钻石材质都从这里来。

档位（REGROUP.md 定稿，George 2026-12-18）：T3 黑铁 / T2 铂金 / T1 钻石 / T0 宗师。
解锁条件和价格不在这里（fame_catalog）；这张表只管"长什么样"。
`palette` 和 ui/tfx_map.js 的 palette 必须一致（测试保证），等 tfx 改读本表后去掉重复。
"""
from __future__ import annotations

from collections import namedtuple

TIERS = ("T3", "T2", "T1", "T0")
TIER_ZH = {"T3": "黑铁", "T2": "铂金", "T1": "钻石", "T0": "宗师"}
FAMILIES = ("blade", "rally", "epic", "ward", "fortune", "bond", "arcane", "stitch", "hallowed", "weave")
FAMILY_ZH = {"blade": "锋刃", "rally": "集结", "epic": "史诗", "ward": "守护", "fortune": "财运", "bond": "羁绊",
             "arcane": "奥术", "stitch": "针线", "hallowed": "殿堂", "weave": "织网"}
# 织唛 /「我」那一行胶囊用的族字体（SHARED-DATA §7）
FONT = {"blade": "smiley", "rally": "smiley", "epic": "smiley", "ward": "serif", "fortune": "serif", "bond": "serif",
        "arcane": "kai", "stitch": "kai", "hallowed": "kai", "weave": "kai"}
# 胶囊形状（SHARED-DATA §4）：黑铁单切角 / 铂金双切角 / 钻石两端收尖 / 宗师收尖 + 棱彩边 + 侧标
BADGE = {"T3": "cut1", "T2": "cut2", "T1": "point", "T0": "point_prism"}
# 钻石族底板（页眉下沿）和外框角饰；殿堂、织网只有宗师称号，宗师各自设计
HEADER = {"blade": "slant", "ward": "rampart", "arcane": "ring", "rally": "swallowtail", "epic": "claw",
          "bond": "ribbons", "fortune": "stub", "stitch": "running", "hallowed": "arch", "weave": None}

Row = namedtuple("Row", "tier family palette emblem fx material story")


def R(tier, family, palette, emblem, fx=None, material=None, story=""):
    return Row(tier, family, tuple(palette), (emblem[0], dict(emblem[1])), fx, material, story)


# id: R(档位, 族, 色板[主色, 辅色, …], (纹章, 参数), fx=特效 id, material=钻石底布, story=名字讲的是)
# 黑铁 45 个的纹章是剪影冲章 ("path", {"src": "seam:… | gi:…"})，路径在 ui/assets/charges/（icon-pilot SPEC v0.3，T3 批 2026-12-18）；
# 其余档位仍是 emblem.py 的程序化纹章，等各自那一批换。
TITLES: dict[str, Row] = {
    "hf_thimble": R("T3", "rally", ["#4F8FC0", "#C7CFDF"], ("path", {"src": "seam:sprout-chevron"}), fx=None, material=None, story=""),  # 峡谷新兵
    "hf_basting": R("T3", "blade", ["#4FC4D0", "#EEF3FF"], ("path", {"src": "seam:tied-diploma"}), fx=None, material=None, story=""),  # 新锐
    "hf_spool": R("T3", "rally", ["#3F7FC8", "#A8C8F0"], ("path", {"src": "gi:chess-pawn"}), fx=None, material=None, story=""),  # 兵线行者
    "hf_patch": R("T3", "epic", ["#5CC48C", "#C9F0D8"], ("path", {"src": "seam:roly-poly"}), fx=None, material=None, story=""),  # 再起
    "hf_pin": R("T3", "ward", ["#8FAE3E", "#DDE8B8"], ("path", {"src": "seam:cut-ward"}), fx=None, material=None, story=""),  # 斥候
    "hf_hem": R("T3", "ward", ["#4CB3D6", "#B4CCFF"], ("path", {"src": "seam:shield-on-line"}), fx=None, material=None, story=""),  # 守线人
    "hf_button": R("T3", "ward", ["#2E9FC0", "#B8E8F0"], ("path", {"src": "seam:ward-on-river"}), fx=None, material=None, story=""),  # 河道哨兵
    "hf_tape": R("T3", "arcane", ["#C0B24A", "#EEF3C8"], ("path", {"src": "seam:stopwatch-early"}), fx=None, material=None, story=""),  # 计时者
    "hf_chalk": R("T3", "rally", ["#8FB08A", "#E6EEDD"], ("path", {"src": "seam:flag-by-tower"}), fx=None, material=None, story=""),  # 开路者
    "hf_knot": R("T3", "bond", ["#60B196", "#C9B8F0"], ("path", {"src": "gi:shaking-hands"}), fx=None, material=None, story=""),  # 战友
    "hf_lint": R("T3", "blade", ["#A770A5", "#E0D0EC"], ("path", {"src": "seam:broom-dots"}), fx=None, material=None, story=""),  # 清线手
    "hf_apron": R("T3", "rally", ["#D0607A", "#F1C8D2"], ("path", {"src": "seam:dagger-axe-moon"}), fx=None, material=None, story=""),  # 枕戈待旦
    "hf_tailor": R("T3", "rally", ["#4FB08A", "#2E6E8E"], ("path", {"src": "seam:dented-helm-chevrons"}), fx=None, material=None, story=""),  # 峡谷老兵
    "hf_shears": R("T3", "blade", ["#9E3A4A", "#C7CFDF"], ("path", {"src": "seam:broad-axe"}), fx=None, material=None, story=""),  # 行刑者
    "hf_silk": R("T3", "rally", ["#C25A9C", "#E9B3D8"], ("path", {"src": "seam:pine-in-rock"}), fx=None, material=None, story=""),  # 坚毅
    "hf_denim": R("T3", "ward", ["#5E7290", "#A8B4C8"], ("path", {"src": "seam:riveted-plate"}), fx=None, material=None, story=""),  # 铁壁
    "hf_velvet": R("T3", "arcane", ["#8E2E52", "#C07090"], ("path", {"src": "seam:palm-orb"}), fx=None, material=None, story=""),  # 奥术之手
    "hf_needle": R("T3", "blade", ["#D9465A", "#F0B0B8"], ("path", {"src": "seam:fang-cord"}), fx=None, material=None, story=""),  # 嗜血者
    "hf_seam": R("T3", "bond", ["#82972F", "#D0D8FF"], ("path", {"src": "seam:seesaw"}), fx=None, material=None, story=""),  # 团战支点
    "hf_loom": R("T1", "arcane", ["#A644A0", "#D8B8F0"], ("chain", {"n": 5}), fx=None, material=None, story="控制、锁链"),  # 束缚者
    "hf_lace": R("T3", "ward", ["#5FC8A8", "#DDF5EE"], ("path", {"src": "seam:lantern"}), fx=None, material=None, story=""),  # 掌灯人
    "hf_bobbin": R("T3", "rally", ["#7FCB4A", "#D9F0B0"], ("path", {"src": "seam:winged-boot"}), fx=None, material=None, story=""),  # 闪影
    "hf_seam_ripper": R("T3", "blade", ["#8C694E", "#C7CFDF"], ("path", {"src": "seam:ram-gate"}), fx=None, material=None, story=""),  # 破城者
    "hf_pincushion": R("T3", "epic", ["#6777D3", "#D6DCFF"], ("path", {"src": "seam:butterfly-cocoon"}), fx=None, material=None, story=""),  # 复生者
    "hf_overlock": R("T3", "blade", ["#5FB86A", "#CDE8C0"], ("path", {"src": "seam:blade-fan"}), fx=None, material=None, story=""),  # 千刃
    "hf_buttonhole": R("T3", "ward", ["#4E6FE0", "#B4CCFF"], ("path", {"src": "seam:spyglass"}), fx=None, material=None, story=""),  # 远见
    "hf_dart": R("T3", "blade", ["#7088B8", "#C7CFDF"], ("path", {"src": "seam:crossed-daggers"}), fx=None, material=None, story=""),  # 双刃
    "hf_selvage": R("T3", "ward", ["#9AA04A", "#D0D8A8"], ("path", {"src": "seam:peak-flag"}), fx=None, material=None, story=""),  # 上路守望
    "hf_weft": R("T3", "blade", ["#3F8F5A", "#9ED3A5"], ("path", {"src": "seam:leaves-arrow"}), fx=None, material=None, story=""),  # 丛林猎手
    "hf_warp": R("T3", "blade", ["#089AC7", "#A8D4F5"], ("path", {"src": "gi:eagle-head"}), fx=None, material=None, story=""),  # 鹰眼
    "hf_lining": R("T3", "ward", ["#B49CE8", "#E6D9FF"], ("path", {"src": "seam:round-shield-boss"}), fx=None, material=None, story=""),  # 执盾者
    "hf_snow_stitch": R("T3", "arcane", ["#A9D8F0", "#EEF3FF"], ("path", {"src": "gi:stone-bridge"}), fx=None, material=None, story=""),  # 深渊行者
    "hf_hexknit": R("T3", "arcane", ["#2BB3B1", "#E8C77A"], ("path", {"src": "seam:nested-hexes"}), fx=None, material=None, story=""),  # 海克斯狂徒
    "hf_arena_cuff": R("T3", "rally", ["#D04FB0", "#F0B8E0"], ("path", {"src": "seam:arena-arches"}), fx=None, material=None, story=""),  # 斗魂宿将
    "hf_dragon_thread": R("T3", "epic", ["#E0693A", "#F4B860"], ("path", {"src": "seam:dragon-claw"}), fx=None, material=None, story=""),  # 猎龙者
    "hf_baron_hem": R("T3", "epic", ["#7B4FB5", "#B794E0"], ("path", {"src": "seam:horn-spear"}), fx=None, material=None, story=""),  # 虚空猎手
    "hf_purse": R("T3", "fortune", ["#D0A848", "#8C6A3A"], ("path", {"src": "seam:coin-stack"}), fx=None, material=None, story=""),  # 聚金者
    "hf_bandage": R("T3", "ward", ["#8FCBB8", "#E3F2EC"], ("path", {"src": "seam:bandage-roll"}), fx=None, material=None, story=""),  # 战地医者
    "hf_bubble": R("T3", "ward", ["#6FD0F0", "#C9B8F0"], ("path", {"src": "seam:dome"}), fx=None, material=None, story=""),  # 神盾
    "hf_mender": R("T3", "rally", ["#2E8C8C", "#E39A6B"], ("path", {"src": "seam:anchor-wave"}), fx=None, material=None, story=""),  # 力挽狂澜
    "hf_quickstitch": R("T3", "stitch", ["#9DBA5A", "#E0ECC0"], ("path", {"src": "seam:bolt-dash"}), fx=None, material=None, story=""),  # 闪击
    "hf_long_thread": R("T3", "stitch", ["#6FA3E0", "#B4D0F5"], ("path", {"src": "seam:anvil-hammer"}), fx=None, material=None, story=""),  # 百炼
    "hf_friend_knot": R("T3", "bond", ["#E05A78", "#F4C0CC"], ("path", {"src": "seam:crossed-flags"}), fx=None, material=None, story=""),  # 百战之交
    "hf_dice": R("T3", "fortune", ["#3CB88A", "#E3F5EC"], ("path", {"src": "seam:coin-toss"}), fx=None, material=None, story=""),  # 豪赌客
    "hf_metronome": R("T3", "arcane", ["#86BC3E", "#D6E4FF"], ("path", {"src": "seam:war-horn"}), fx=None, material=None, story=""),  # 战歌
    "hf_tarot_pin": R("T3", "arcane", ["#4B3C8C", "#E8C77A"], ("path", {"src": "seam:moon-card"}), fx=None, material=None, story=""),  # 占卜师
    "hf_couture": R("T1", "rally", ["#077836", "#FFE6A8", "#F5F7FF"], ("bigstar", {}), fx="t1.couture", material="brocade", story="全场最亮的那个人"),  # 峡谷之星
    "hf_brocade": R("T2", "rally", ["#9A1C36", "#E8C77A", "#5E2A4F"], ("encircle", {}), fx="bolt", material=None, story=""),  # 合围
    "hf_embroider": R("T2", "fortune", ["#1F7A72", "#E8C77A", "#8A6420"], ("suits", {}), fx="bolt", material=None, story=""),  # 神算
    "hf_cape": R("T2", "rally", ["#7A3AA0", "#E8C77A", "#2A1A4A"], ("undying", {}), fx="bolt", material=None, story=""),  # 不灭
    "hf_runway": R("T2", "rally", ["#D44F82", "#F5F7FF", "#7BA4F0"], ("crown", {"pts": 3}), fx="bolt", material=None, story=""),  # 中路主宰
    "hf_tapestry": R("T2", "epic", ["#BF3957", "#7A2E5A", "#2A1830"], ("ace", {}), fx="bolt", material=None, story=""),  # 全歼
    "hf_scissor_dance": R("T2", "blade", ["#E0508A", "#C7CFDF", "#E8C77A"], ("blade", {"n": 5, "spread": 0.9}), fx="bolt", material=None, story=""),  # 五杀之刃
    "hf_quilt_wall": R("T2", "ward", ["#5A76B4", "#C96F5B", "#E8C77A"], ("shield", {"kind": "tower", "boss": True}), fx="bolt", material=None, story=""),  # 不破之壁
    "hf_archweaver": R("T2", "arcane", ["#5B4FD8", "#9DB8FF", "#E6D9FF"], ("runes", {"rings": 3}), fx="bolt", material=None, story=""),  # 奥术主宰
    "hf_steel_needle": R("T2", "blade", ["#7AB0D0", "#5E6A80", "#EEF3FF"], ("blade", {"n": 1}), fx="bolt", material=None, story=""),  # 致命锋刃
    "hf_lighthouse": R("T2", "ward", ["#F2C94C", "#1E2A5A", "#FFE6A8"], ("beacon", {}), fx="bolt", material=None, story=""),  # 烽火
    "hf_harvest": R("T2", "fortune", ["#C9A441", "#8DB05A", "#F3DFA2"], ("sickle", {}), fx="bolt", material=None, story=""),  # 收割者
    "hf_iron_thimble": R("T2", "ward", ["#4A7896", "#C7CFDF", "#2F4A60"], ("shield", {"kind": "round", "boss": True}), fx="bolt", material=None, story=""),  # 铁卫
    "hf_red_thread": R("T2", "bond", ["#C8404F", "#F4A0A8", "#7A1F33"], ("knot", {}), fx="bolt", material=None, story=""),  # 誓约
    "hf_convoy": R("T2", "bond", ["#C8B03A", "#E8C77A", "#B4CCFF"], ("pennants", {"n": 3}), fx="bolt", material=None, story=""),  # 战团
    "hf_five_spools": R("T2", "bond", ["#7BA4F0", "#E8C77A", "#7FB685", "#E39A6B", "#C9B8F0"], ("links", {"n": 5}), fx="bolt", material=None, story=""),  # 五人同心
    "hf_dragon_robe": R("T1", "epic", ["#D9653B", "#E8C77A", "#7A2E1F"], ("dragon", {}), fx=None, material=None, story="远古龙"),  # 远古之怒
    "hf_baron_mantle": R("T1", "epic", ["#6A3FA0", "#B794E0", "#2A1846"], ("mantle", {}), fx=None, material=None, story="同时压住大龙和远古龙"),  # 双龙之主
    "hf_vanguard": R("T2", "rally", ["#5FA82E", "#E8C77A", "#2E5A2A"], ("chevrons", {"n": 3}), fx="bolt", material=None, story=""),  # 先锋
    "hf_all_rounder": R("T2", "rally", ["#7BA4F0", "#7FB685", "#E8C77A", "#E39A6B", "#C9B8F0"], ("segments5", {}), fx="bolt", material=None, story=""),  # 五路全能
    "hf_one_trick": R("T2", "blade", ["#C84AA8", "#F5F7FF", "#7A1F5A"], ("signature", {}), fx="bolt", material=None, story=""),  # 看家本领
    "hf_hundred_faces": R("T2", "arcane", ["#B9A0F0", "#7BA4F0", "#F4C9A0"], ("masks", {}), fx="bolt", material=None, story=""),  # 千面
    "hf_sharpshooter": R("T2", "blade", ["#8A9A2A", "#E8C77A", "#F5F7FF"], ("arrow", {"n": 1}), fx="bolt", material=None, story=""),  # 神射
    "hf_magister": R("T2", "arcane", ["#9247D3", "#9DB8FF", "#E8C77A"], ("book", {}), fx="bolt", material=None, story=""),  # 法术宗师
    "hf_hidden_sleeve": R("T2", "blade", ["#4A3A80", "#8A6AC0", "#C7CFDF"], ("smoke", {}), fx="bolt", material=None, story=""),  # 影刃
    "hf_war_kilt": R("T2", "rally", ["#972E2F", "#C79A3A", "#3A1A22"], ("warpaint", {}), fx="bolt", material=None, story=""),  # 战将
    "hf_plate_lining": R("T2", "ward", ["#8C96A8", "#A03040", "#4A5468"], ("bastion", {}), fx="bolt", material=None, story=""),  # 堡垒
    "hf_heartguard": R("T2", "ward", ["#E07A8A", "#F5F7FF", "#7BA4F0"], ("shield_heart", {}), fx="bolt", material=None, story=""),  # 护心之盾
    "hf_bookmaker": R("T2", "fortune", ["#2E9E6A", "#E8C77A", "#0F3B33"], ("ledger", {}), fx="bolt", material=None, story=""),  # 庄家
    "hf_iou": R("T2", "fortune", ["#3E7FB8", "#E8C77A", "#8A6420"], ("incline", {}), fx="bolt", material=None, story=""),  # 借势
    "hf_dueling_glove": R("T2", "rally", ["#A32C2F", "#C7CFDF", "#E8C77A"], ("gauntlet", {}), fx="bolt", material=None, story=""),  # 决斗者
    "hf_night_owl": R("T2", "arcane", ["#3560D8", "#C9B8F0", "#FFE6A8"], ("moon", {}), fx="bolt", material=None, story=""),  # 夜行者
    "hf_streak_ribbon": R("T2", "rally", ["#D04A7A", "#E8C77A", "#B4CCFF"], ("surge", {}), fx="bolt", material=None, story=""),  # 势不可挡
    "hf_spark": R("T2", "rally", ["#ED803A", "#FFE6A8", "#D9465A"], ("flame", {"n": 3}), fx="bolt", material=None, story=""),  # 燎原
    "hf_secret_keeper": R("T2", "arcane", ["#2C9EA0", "#7D879C", "#C9B8F0"], ("veil", {}), fx="bolt", material=None, story=""),  # 知秘者
    "hf_collector": R("T2", "arcane", ["#8A6420", "#E8C77A", "#C7CFDF"], ("specimen", {}), fx="bolt", material=None, story=""),  # 功勋
    "hf_spindle": R("T0", "arcane", ["#9C2F45", "#C9B8F0", "#E8C77A", "#EEF3FF"], ("spiral", {}), fx=None, material=None, story="命运 / 塔罗"),  # 命运编织者
    "hf_fleece": R("T0", "fortune", ["#E8C77A", "#FFE6A8", "#F5F7FF", "#C79A3A"], ("penta", {"stars": True}), fx=None, material=None, story="五杀"),  # 五杀之王
    "hf_crowned": R("T1", "rally", ["#B0476A", "#E8C77A", "#7BA4F0", "#C9B8F0"], ("crown", {"pts": 5}), fx=None, material=None, story="在单挑里赢来的王冠"),  # 加冕者
    "hf_seamstress": R("T1", "hallowed", ["#7BA4F0", "#3FC4D8", "#C9B8F0", "#EEF3FF", "#F4A9C8"], ("shears", {}), fx=None, material=None, story="给整场比赛定稿的人"),  # 终裁之剪
    "hf_prism_thread": R("T1", "stitch", ["#D97ACF", "#3FB0C8", "#C9B8F0", "#E8C77A"], ("prism", {}), fx=None, material=None, story="收集所有的光"),  # 棱光
    "hf_hexweave": R("T0", "weave", ["#2B9FB8", "#7BA4F0", "#E8C77A", "#C9B8F0"], ("hexes", {"n": 1}), fx=None, material=None, story="八维全满"),  # 八维至臻（原名六维至臻）
    "hf_midnight": R("T0", "blade", ["#070B1C", "#2E4A9E", "#C9B8F0", "#EEF3FF"], ("midnight", {}), fx=None, material=None, story="深夜里的五杀"),  # 午夜之刃
    "hf_mind_reader": R("T1", "arcane", ["#8A4FD8", "#F4A9C8", "#EEF3FF", "#2BB3B1"], ("eye", {"rays": 7}), fx=None, material=None, story="读透对局，押什么中什么"),  # 读心者
    "hf_twin_souls": R("T1", "bond", ["#5AC0D0", "#E07AA0", "#EEF3FF", "#C9B8F0"], ("twinflame", {}), fx="t1.twin_souls", material="linen", story="我和一个固定搭档"),  # 灵魂羁绊
    "hf_round_table": R("T1", "bond", ["#E8C77A", "#7BA4F0", "#7FB685", "#C9B8F0", "#E39A6B"], ("round_table", {}), fx=None, material=None, story="五个位置各有其主"),  # 五王议会
    "hf_thousand_threads": R("T1", "bond", ["#3FB0A0", "#C9B8F0", "#D97ACF", "#EEF3FF"], ("ranks", {"rows": 3}), fx=None, material=None, story="和一大群人一起打"),  # 万军之心
    "hf_grandmaster": R("T1", "rally", ["#E8C77A", "#3E5FAE", "#EEF3FF", "#8A6420"], ("laurel_star", {}), fx=None, material=None, story="什么英雄都精通"),  # 百相（原名宗师）
    "hf_pantheon": R("T1", "arcane", ["#D8B860", "#EEF3FF", "#9DB8FF", "#C9B8F0"], ("columns", {"n": 4}), fx=None, material=None, story="守着彩蛋和秘密"),  # 秘闻守护者
    "hf_dragon_cloak": R("T0", "epic", ["#C8603A", "#2BB3B1", "#7FB685", "#9DB8FF"], ("soul_scales", {}), fx=None, material=None, story="元素龙"),  # 龙魂之主
    "hf_baron_crown": R("T0", "epic", ["#7B4FB5", "#E8C77A", "#B794E0", "#2A1846"], ("void_crown", {}), fx=None, material=None, story="大龙（虚空生物）"),  # 虚空之冠
    "hf_aram_king": R("T0", "arcane", ["#A9D8F0", "#3E6FA8", "#EEF3FF", "#1E3550"], ("snow", {"n": 5}), fx=None, material=None, story="冰原长桥上的王（大乱斗）"),  # 乱斗之王（分层版新称号；tfx_map 还没有它）
    "hf_tower_tailor": R("T1", "rally", ["#5A9AB8", "#E8C77A", "#8A7FD0", "#EEF3FF"], ("crenel", {}), fx="t1.tower_tailor", material="stone", story="推塔"),  # 塔陨
    "hf_eternal": R("T1", "arcane", ["#B57BE0", "#9DB8FF", "#EEF3FF", "#E8C77A"], ("infinity", {}), fx=None, material=None, story="时间"),  # 永恒
    "hf_quartet": R("T1", "arcane", ["#7FB685", "#E8C77A", "#C9B8F0", "#7BA4F0"], ("staff", {"notes": 4}), fx=None, material=None, story="四杀"),  # 四杀安魂曲
    "hf_vestments": R("T1", "ward", ["#6FC08A", "#E8C77A", "#9DB8FF", "#EEF3FF"], ("mend", {}), fx=None, material=None, story="治疗"),  # 圣愈
    "hf_unbroken": R("T1", "stitch", ["#3FA85A", "#7BA4F0", "#EEF3FF", "#C9B8F0"], ("medal", {}), fx=None, material=None, story="不倒下"),  # 不败
    "hf_sharkskin": R("T0", "fortune", ["#2E6E80", "#A8C4D8", "#2B9F9F", "#EEF3FF"], ("denticle", {}), fx=None, material=None, story="赌桌上的狠角色"),  # 赌桌之鲨
    "hf_little_seamstress": R("T0", "hallowed", ["#9CCB6B", "#7BA4F0", "#EEF3FF", "#C9B8F0", "#22377A"], ("mist", {}), fx=None, material=None, story="格温本人"),  # 圣雾之心
}


# ---------------------------------------------------------------- 派生值（规则写死在这里，JS 由生成器预先算好）
def _rgb(h: str) -> tuple:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(c) -> str:
    return "#%02X%02X%02X" % tuple(c)


def _mix(a, b, t: float) -> tuple:
    return tuple(round(a[i] * (1 - t) + b[i] * t) for i in range(3))


def _lum(c) -> float:
    return (.2126 * c[0] + .7152 * c[1] + .0722 * c[2]) / 255


def colors(tid: str) -> dict:
    """main：palette[0]，太暗（亮度 < .28）就向 palette[1] 混 .35；ink：palette[1] 够亮（> .55）直接用，否则混白 .45；
    hi：main 混白 .45。负场去饱和在渲染时做（report_skin.lose_color）。"""
    p = TITLES[tid].palette
    c1, c2 = _rgb(p[0]), _rgb(p[1])
    main = _mix(c1, c2, .35) if _lum(c1) < .28 else c1
    ink = c2 if _lum(c2) > .55 else _mix(c2, (255, 255, 255), .45)
    return {"main": _hex(main), "hi": _hex(_mix(main, (255, 255, 255), .45)), "ink": _hex(ink)}


def visual(tid: str) -> dict:
    """一个称号的完整视觉描述（生成器 / report_skin 用）。"""
    r = TITLES[tid]
    return {"tier": r.tier, "family": r.family, "color": colors(tid), "emblem": {"kind": r.emblem[0], "params": dict(r.emblem[1])},
            "badge": {"shape": BADGE[r.tier]}, "font": FONT[r.family], "fx": r.fx,
            "frame": r.family if r.tier == "T1" else None, "header": HEADER[r.family] if r.tier == "T1" else None,
            "material": r.material, "master": tid[3:] if r.tier == "T0" else None, "story": r.story}


def by_tier(tier: str) -> list[str]:
    return [t for t, r in TITLES.items() if r.tier == tier]
