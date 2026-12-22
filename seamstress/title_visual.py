"""名人堂称号的视觉数据：唯一来源（R-004 / 名人堂战报换皮）。

战报（Pillow，report_skin）和软件（JS，ui/title_visual.js，由 tools/gen_title_visual.py 生成）都只读这张表，
同一个称号只有一张脸。档位、纹章、配色、族、胶囊形状、字体、特效、钻石材质都从这里来。

档位（REGROUP.md 定稿，George 2026-12-18）：T3 黑铁 / T2 铂金 / T1 钻石 / T0 宗师。
解锁条件和价格不在这里（fame_catalog）；这张表只管"长什么样"。
`palette` 和 ui/tfx_map.js 的 palette 必须一致（测试保证），等 tfx 改读本表后去掉重复；战报和名人堂界面的称号色
改读三色 token（`colors()`：enamel / accent / ink，由家族色相 + 称号偏移在 OKLCH 里算出），palette 只剩横幅特效在用。
"""
from __future__ import annotations

import math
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

# 钻石战报（③a 期试点，report_diamond）每个称号自己的两样东西：motif = 小母题（胶囊尖角 / 名字后记号 / 评分条端点 / 织唛方垫共用），
# metal = 外框金属（叫得出名字的一种金属，不拿金色和称号色取平均）。底布看 TITLES[…].material，页眉下沿 / 旗尾看 HEADER[族]。
# inlay（可选）= 外框内沿那道嵌线的颜色，不写 = 称号 accent。
# 只登记已经做了钻石画布的称号；画法在 report_diamond 的同名注册表里（有测试：这里登记的每一项那边都查得到）。
DIAMOND = {
    "hf_couture":     {"motif": "star",   "metal": "platinum", "inlay": (0xFF, 0xE6, 0xA8)},       # 峡谷之星：冷白金 + 淡金嵌线
    "hf_twin_souls":  {"motif": "knot",   "metal": "rose_gold"},      # 灵魂羁绊
    "hf_dragon_robe": {"motif": "scales", "metal": "bronze"},         # 远古之怒
}

# 宗师画布（③ 期第 4 轮起，report_diamond 同一个注册表 CANVAS 里登记）：每个宗师称号整张卡各自一套画法（卡底、刊头、外框都是
# 它自己的，不走钻石的页眉布 / 名牌 / 金属框）。只登记已经做了画布的称号；画法在 report_diamond/<称号 id>.py。
# 五杀之王：锻铁王座（R5f，George 12-22 定）
GRANDMASTER = {
    "hf_fleece": {"look": "forged_throne"},
}

Row = namedtuple("Row", "tier family palette emblem fx material story")


def R(tier, family, palette, emblem, fx=None, material=None, story=""):
    return Row(tier, family, tuple(palette), (emblem[0], dict(emblem[1])), fx, material, story)


# id: R(档位, 族, 色板[主色, 辅色, …], (纹章, 参数), fx=特效 id, material=钻石底布, story=名字讲的是)
TITLES: dict[str, Row] = {
    "hf_thimble": R("T3", "rally", ["#4F8FC0", "#C7CFDF"], ("thimble_star", {}), fx=None, material=None, story=""),  # 峡谷新兵
    "hf_basting": R("T3", "blade", ["#4FC4D0", "#EEF3FF"], ("comet", {}), fx=None, material=None, story=""),  # 新锐
    "hf_spool": R("T3", "rally", ["#3F7FC8", "#A8C8F0"], ("lanes_walk", {}), fx=None, material=None, story=""),  # 兵线行者
    "hf_patch": R("T3", "epic", ["#5CC48C", "#C9F0D8"], ("phoenix", {}), fx=None, material=None, story=""),  # 再起
    "hf_pin": R("T3", "ward", ["#8FAE3E", "#DDE8B8"], ("scope", {}), fx=None, material=None, story=""),  # 斥候
    "hf_hem": R("T3", "ward", ["#4CB3D6", "#B4CCFF"], ("shield", {"kind": "tower"}), fx=None, material=None, story=""),  # 守线人
    "hf_button": R("T3", "ward", ["#2E9FC0", "#B8E8F0"], ("sentry", {}), fx=None, material=None, story=""),  # 河道哨兵
    "hf_tape": R("T3", "arcane", ["#C0B24A", "#EEF3C8"], ("hourglass", {}), fx=None, material=None, story=""),  # 计时者
    "hf_chalk": R("T3", "rally", ["#8FB08A", "#E6EEDD"], ("path", {}), fx=None, material=None, story=""),  # 开路者
    "hf_knot": R("T3", "bond", ["#60B196", "#C9B8F0"], ("links", {"n": 2}), fx=None, material=None, story=""),  # 战友
    "hf_lint": R("T3", "blade", ["#A770A5", "#E0D0EC"], ("wavebreak", {}), fx=None, material=None, story=""),  # 清线手
    "hf_apron": R("T3", "rally", ["#D0607A", "#F1C8D2"], ("ready", {}), fx=None, material=None, story=""),  # 枕戈待旦
    "hf_tailor": R("T3", "rally", ["#4FB08A", "#2E6E8E"], ("lanes", {}), fx=None, material=None, story=""),  # 峡谷老兵
    "hf_shears": R("T3", "blade", ["#9E3A4A", "#C7CFDF"], ("axe", {}), fx=None, material=None, story=""),  # 行刑者
    "hf_silk": R("T3", "rally", ["#C25A9C", "#E9B3D8"], ("grit", {}), fx=None, material=None, story=""),  # 坚毅
    "hf_denim": R("T3", "ward", ["#5E7290", "#A8B4C8"], ("bricks", {}), fx=None, material=None, story=""),  # 铁壁
    "hf_velvet": R("T3", "arcane", ["#8E2E52", "#C07090"], ("hand", {}), fx=None, material=None, story=""),  # 奥术之手
    "hf_needle": R("T3", "blade", ["#D9465A", "#F0B0B8"], ("claws", {"n": 3}), fx=None, material=None, story=""),  # 嗜血者
    "hf_seam": R("T3", "bond", ["#82972F", "#D0D8FF"], ("compass", {}), fx=None, material=None, story=""),  # 团战支点
    "hf_loom": R("T1", "arcane", ["#A644A0", "#D8B8F0"], ("chain", {"n": 5}), fx=None, material=None, story="控制、锁链"),  # 束缚者
    "hf_lace": R("T3", "ward", ["#5FC8A8", "#DDF5EE"], ("lantern", {}), fx=None, material=None, story=""),  # 掌灯人
    "hf_bobbin": R("T3", "rally", ["#7FCB4A", "#D9F0B0"], ("bolt", {}), fx=None, material=None, story=""),  # 闪影
    "hf_seam_ripper": R("T3", "blade", ["#8C694E", "#C7CFDF"], ("tower", {}), fx=None, material=None, story=""),  # 破城者
    "hf_pincushion": R("T3", "epic", ["#6777D3", "#D6DCFF"], ("flame", {"n": 1}), fx=None, material=None, story=""),  # 复生者
    "hf_overlock": R("T3", "blade", ["#5FB86A", "#CDE8C0"], ("blade", {"n": 5, "spread": 0.55}), fx=None, material=None, story=""),  # 千刃
    "hf_buttonhole": R("T3", "ward", ["#4E6FE0", "#B4CCFF"], ("eye", {"rays": 5}), fx=None, material=None, story=""),  # 远见
    "hf_dart": R("T3", "blade", ["#7088B8", "#C7CFDF"], ("crossed", {}), fx=None, material=None, story=""),  # 双刃
    "hf_selvage": R("T3", "ward", ["#9AA04A", "#D0D8A8"], ("ridge", {}), fx=None, material=None, story=""),  # 上路守望
    "hf_weft": R("T3", "blade", ["#3F8F5A", "#9ED3A5"], ("leaves", {"n": 3}), fx=None, material=None, story=""),  # 丛林猎手
    "hf_warp": R("T3", "blade", ["#089AC7", "#A8D4F5"], ("reticle", {}), fx=None, material=None, story=""),  # 鹰眼
    "hf_lining": R("T3", "ward", ["#B49CE8", "#E6D9FF"], ("shield", {"kind": "heater", "boss": True}), fx=None, material=None, story=""),  # 执盾者
    "hf_snow_stitch": R("T3", "arcane", ["#A9D8F0", "#EEF3FF"], ("snow", {"n": 3}), fx=None, material=None, story=""),  # 深渊行者
    "hf_hexknit": R("T3", "arcane", ["#2BB3B1", "#E8C77A"], ("hexes", {"n": 7}), fx=None, material=None, story=""),  # 海克斯狂徒
    "hf_arena_cuff": R("T3", "rally", ["#D04FB0", "#F0B8E0"], ("arena", {}), fx=None, material=None, story=""),  # 斗魂宿将
    "hf_dragon_thread": R("T3", "epic", ["#E0693A", "#F4B860"], ("claws", {"n": 4}), fx=None, material=None, story=""),  # 猎龙者
    "hf_baron_hem": R("T3", "epic", ["#7B4FB5", "#B794E0"], ("void", {"n": 5}), fx=None, material=None, story=""),  # 虚空猎手
    "hf_purse": R("T3", "fortune", ["#D0A848", "#8C6A3A"], ("coins", {"n": 4}), fx=None, material=None, story=""),  # 聚金者
    "hf_bandage": R("T3", "ward", ["#8FCBB8", "#E3F2EC"], ("cross", {"pulse": True}), fx=None, material=None, story=""),  # 战地医者
    "hf_bubble": R("T3", "ward", ["#6FD0F0", "#C9B8F0"], ("bubble", {}), fx=None, material=None, story=""),  # 神盾
    "hf_mender": R("T3", "rally", ["#2E8C8C", "#E39A6B"], ("wave", {"n": 3, "amp": 0.22}), fx=None, material=None, story=""),  # 力挽狂澜
    "hf_quickstitch": R("T3", "stitch", ["#9DBA5A", "#E0ECC0"], ("stopwatch", {}), fx=None, material=None, story=""),  # 闪击
    "hf_long_thread": R("T3", "stitch", ["#6FA3E0", "#B4D0F5"], ("gear", {}), fx=None, material=None, story=""),  # 百炼
    "hf_friend_knot": R("T3", "bond", ["#E05A78", "#F4C0CC"], ("links", {"n": 3}), fx=None, material=None, story=""),  # 百战之交
    "hf_dice": R("T3", "fortune", ["#3CB88A", "#E3F5EC"], ("dice", {"faces": [6, 1]}), fx=None, material=None, story=""),  # 豪赌客
    "hf_metronome": R("T3", "arcane", ["#86BC3E", "#D6E4FF"], ("staff", {"notes": 3}), fx=None, material=None, story=""),  # 战歌
    "hf_tarot_pin": R("T3", "arcane", ["#4B3C8C", "#E8C77A"], ("tarot", {}), fx=None, material=None, story=""),  # 占卜师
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
    "hf_dragon_robe": R("T1", "epic", ["#D9653B", "#E8C77A", "#7A2E1F"], ("dragon", {}), fx=None, material="kesi", story="远古龙"),  # 远古之怒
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


# ---------------------------------------------------------------- 称号三色 token（icon-pilot SPEC §3 / §3.2，取代 SHARED-DATA §3 的旧规则）
# 家族定色相（OKLCH 色相锚点），同档同明度、同彩度；每个称号在本家族里按目录顺序均匀铺在 ±10° 内（确定性）。
# enamel = 大面积铺色（徽章底、页眉布、胶囊面）；accent = 面板上的字、细线、描边（界面"称号色"文字和线条只许用它）；
# ink = enamel 上的字（冲章、织唛字）。殿堂 / 织网不占色相，用低彩度的雾白 / 亚麻。负场在渲染时去饱和（C × LOSE_C，明度不变）。
HUE = {"blade": 25, "epic": 55, "fortune": 92, "stitch": 140, "ward": 190, "rally": 250, "arcane": 300, "bond": 350,
       "hallowed": 230, "weave": 70}
LOW_C = {"hallowed": .03, "weave": .03}                   # 不占色相的两族：彩度上限
TOKEN = {"enamel": (.44, .11), "accent": (.76, .11), "ink": (.95, .035)}     # (L, C)
SPREAD = 10                                               # 同族称号的色相偏移范围 ±10°
LOSE_C = .4
# --check 的对比度门槛：accent 对最亮的两个界面面板和战报底 ≥ 4.5，ink 对 enamel ≥ 4.5
PANELS = ("#28292B", "#2F2C2A", "#141D45")
NEED = 4.5


def from_oklab(L: float, a: float, b: float) -> tuple:
    """OKLab → sRGB (r, g, b)（Björn Ottosson 的矩阵）；超出色域的通道夹到 0–1。"""
    l_, m_, s_ = L + .3963377774 * a + .2158037573 * b, L - .1055613458 * a - .0638541728 * b, L - .0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    lin = (4.0767416621 * l - 3.3077115913 * m + .2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - .3413193965 * s,
           -.0041960863 * l - .7034186147 * m + 1.7076147010 * s)

    def enc(v):
        v = min(1.0, max(0.0, v))
        return round(255 * (12.92 * v if v <= .0031308 else 1.055 * v ** (1 / 2.4) - .055))
    return tuple(enc(v) for v in lin)


def to_oklab(c: tuple) -> tuple:
    """sRGB (r, g, b) → OKLab (L, a, b)。色差一律按它的欧氏距离量（report_skin / report_diamond / 测试共用这一份矩阵）。"""
    def lin(v):
        v /= 255
        return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4
    r, g, b = (lin(v) for v in c)
    l_ = (.4122214708 * r + .5363325363 * g + .0514459929 * b) ** (1 / 3)
    m_ = (.2119034982 * r + .6806995451 * g + .1073969566 * b) ** (1 / 3)
    s_ = (.0883024619 * r + .2817188376 * g + .6299787005 * b) ** (1 / 3)
    return (.2104542553 * l_ + .7936177850 * m_ - .0040720468 * s_, 1.9779984951 * l_ - 2.4285922050 * m_ + .4505937099 * s_,
            .0259040371 * l_ + .7827717662 * m_ - .8086757660 * s_)


def oklch(L: float, C: float, h: float) -> str:
    """OKLCH → sRGB 十六进制；超出色域的通道夹到 0–1。"""
    return "#%02X%02X%02X" % from_oklab(L, C * math.cos(math.radians(h)), C * math.sin(math.radians(h)))


def _rgb(h: str) -> tuple:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def luminance(hex_or_rgb) -> float:
    """WCAG 相对亮度。"""
    c = _rgb(hex_or_rgb) if isinstance(hex_or_rgb, str) else hex_or_rgb

    def ch(v):
        v = v / 255
        return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4
    return .2126 * ch(c[0]) + .7152 * ch(c[1]) + .0722 * ch(c[2])


def contrast(a, b) -> float:
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + .05) / (min(la, lb) + .05)


def _hues() -> dict:
    """称号 → 色相：家族锚点 + 按 fame_catalog 目录顺序均匀铺开的偏移（只有一个 = 0）。"""
    from . import fame_catalog as F
    fams: dict = {}
    for t in F.IDS:
        fams.setdefault(TITLES[t].family, []).append(t)
    out = {}
    for fam, ids in fams.items():
        n = len(ids)
        for i, t in enumerate(ids):
            out[t] = HUE[fam] + (0 if n == 1 else -SPREAD + 2 * SPREAD * i / (n - 1))
    return out


HUES = _hues()


def colors(tid: str, lose: bool = False) -> dict:
    """{"enamel", "accent", "ink"}（#RRGGBB）。lose = 负场：彩度 × LOSE_C，明度不变。"""
    fam = TITLES[tid].family
    k = LOSE_C if lose else 1
    return {name: oklch(L, min(C, LOW_C.get(fam, C)) * k, HUES[tid]) for name, (L, C) in TOKEN.items()}


def check_colors() -> list[str]:
    """生成器 --check 的对比度门槛（胜负两种都量）。"""
    bad = []
    for tid in TITLES:
        for lose in (False, True):
            c = colors(tid, lose)
            bad += [f"{tid} accent {c['accent']} : {p} = {contrast(c['accent'], p):.2f}" for p in PANELS if contrast(c["accent"], p) < NEED]
            if contrast(c["ink"], c["enamel"]) < NEED:
                bad.append(f"{tid} ink {c['ink']} : enamel {c['enamel']} = {contrast(c['ink'], c['enamel']):.2f}")
    return bad


def visual(tid: str) -> dict:
    """一个称号的完整视觉描述（生成器 / report_skin 用）。"""
    r = TITLES[tid]
    return {"tier": r.tier, "family": r.family, "color": colors(tid), "emblem": {"kind": r.emblem[0], "params": dict(r.emblem[1])},
            "badge": {"shape": BADGE[r.tier]}, "font": FONT[r.family], "fx": r.fx,
            "frame": r.family if r.tier == "T1" else None, "header": HEADER[r.family] if r.tier == "T1" else None,
            "material": r.material, "master": tid[3:] if r.tier == "T0" else None, "story": r.story}


def by_tier(tier: str) -> list[str]:
    return [t for t, r in TITLES.items() if r.tier == tier]
