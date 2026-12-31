"""[refresh r3 草案] 方向 D「拼旗」：Discord 横版整卡的另一套版式（VL §1：战报图 = 一面由队友布带拼成的旗）。

刊头（0–MAST_H）：左边一块斜切舞台布（配乐屏舞台那一档亮度）+ 平面展示字标（zh 64u / en 60u，没有斜面 / 描边 / 外发光）；
右边「标题块」：输局有全队一句话 → 织唛「全队」+ 这一句（按句子池手工断点 / 宽度平衡折行）+ 信息条（和字标同基线）；
没有一句话（常态）→ 局面信息：一行对局类型 + 26u 时长 · 比分（信息条不再另写一遍）。不再写第 1 名（下面的布片已经写了）。
第 1 名主模块（整宽）：钉在衬布上的一块布片，右上 seam-kit 折角、一根针（[r5] 格温蓝针头；删掉右下角那段说不出含义的 L 形明线）；
左边名次 / 名字 18u + 分数 26u / 英雄 / 称号 / 短评 / 评分缝线，右边 8 维条放大。[r5] 金色只给「本队该维最高」。
第 2–n 名：[r5] 每人一块布带，缝法表达评分有效没有：计分 = 左端身份色包边 + 实线回针、右端花边剪口、下沿布厚，评分缝线是回针；
没计分 = 单层、疏缝、右端毛边。上下长边不加装饰。
右栏：领先曲线（时间轴是一条卷尺）+ 雷达（垫在一块布样上，动图逐帧照样垫：cv.ground_patch）。
钻石：页眉高 / 名牌位置写在画布上（cv.head_h / cv.plaque_at，report_skin.head_h 读），不改全局。

只走 charts 的公开画法（_rows_rift / _plot / _team_radar / _dimbars / _capsule），不改它们。版式整体出错 → 返回 None，
charts 按原来的版式 + 原来的皮肤重画（_card_wide 里那一处）。仅 PIL。坐标全部用 u。"""
from __future__ import annotations

import functools
import hashlib
import logging
import math
import random
import threading

from PIL import Image, ImageChops, ImageDraw

from . import charts as C
from . import report_skin as RS

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- 色板（[r4] D 用到的所有颜色都在这张表里；换色只改这张表）
# PALETTES[名字] = 一套完整的色值；FlagSkin(inner, palette="ink") 按次选用（线程安全：色板记在画布 cv.flag["P"] 上，不改全局）。
# "charts" = 这套色板要 charts 一起换的顶层 token（字 / 维度条 / 雷达 / 曲线）：None = 用 charts 默认主题（格温藏青）；
# 给了 → 在 import 时登记成 charts 的一个主题（C.REPORT_THEMES["flag-<名字>"]），render_card 按皮肤的 .theme 整张卡套用。
# 胜负靠结构 + 明度区分（不靠色相）：胜 = 亮一档的布 + 收口包边（hem）+ 实线明线；负 = 暗一档的布 + 毛边（fray）+ 没缝完的疏缝。
# [r6] 色值全部换成配乐屏 R7 定稿色板（ui-alive/round7/palette.json，提案，等 George 批）：每个键后面写 token 名；
# palette.json 里没有对应项的写「（palette.json 无）」，NOTES §1 逐条说明。映射表的唯一来源：drafts-r6/src/work/pmap.py（gen / check）。
# 墨白规则：分组靠布料（亚麻 / 毛毡 / 斜纹 / 素坯）不靠色相；线和字用骨白；蓝（--acc 系）只表示「正在放 / 我的」→ 战报里只给第 1 名
# （主角）和「我」；墨白里没有金（金属件 = 锡 / 珍珠）。「本队该维最高」的金色是数据语义，A / B 两版见 BEST_DIM。
PALETTES = {
    "navy": {
        "ground": (0x0D, 0x14, 0x30),       # --bg：旗底（行之间露出来的那 3u、右栏的底）
        "strip": (0x14, 0x1D, 0x45),        # --surface-3：第 2–5 名布带（= 默认卡的面，维度条 / 字的预混不变）
        "stage_win": (0x8A, 0x3D, 0x2E),    # result.--dye：胜：舞台布 = 结算组茜红（配乐屏「胜利 / 战败」场景同一块布）
        "stage_lose": (0x4C, 0x20, 0x18),   # result.--dye-lo：负：茜红的暗档（结算组布厚色），暗一档
        "stage_lin": (0xA6, 0x51, 0x3F),    # result.--rev：斜切边露出的布反面（和布色 35% 混）
        "mark_win": (0xF5, 0xF7, 0xFF),     # --text：字标面：胜
        "mark_lose": (0xC9, 0xD2, 0xEE),    # --text-2：字标面：负（暗一档）
        "hem": (0xC7, 0xCF, 0xDF),          # --silver：胜：收口包边 = 银灰（不用金、不用象牙白：GIF 里象牙白会并进金色那一格）
        "hem_lo": (0x9A, 0xA6, 0xCC),       # --muted：包边背光面
        "hem_thread": (0x1B, 0x23, 0x47),   # --ink：包边上的实线明线（深线压在浅包边上）
        "fray": (0xE2, 0xA0, 0x90),         # result.--hi：负：毛边纱线（茜红受光色，和负布混）
        "baste": (0xEF, 0xE8, 0xD6),        # --baste：负：没缝完的疏缝
        "patch": (0x24, 0x30, 0x6A),        # --btn-face：第 1 名布片面（布签面）
        "fold": (0x3E, 0x5F, 0xAE),         # --tape：折角露出的衬里（渐变暗端）
        "fold_hi": (0x7B, 0xA4, 0xF0),      # --gwen：折角衬里亮端
        "mist": (0xC9, 0xD2, 0xEE),         # --text-2：折痕 / 布带竖缝线
        "lining": (0x07, 0x0B, 0x1C),       # --bg-deep：衬布（第 1 名布片下面，锯齿剪边）
        "ledge": (0x0A, 0x10, 0x30),        # --chip-lo：布厚
        "lace": (0xEF, 0xE8, 0xD6),         # --ivory：织唛布（「全队」）；舞台布纹的亮线
        "lace_back": (0xB4, 0xA8, 0x87),    # --lbl-st：织唛背面包边（织唛线色）
        "ink": (0x1B, 0x23, 0x47),          # --ink：织唛字
        "tape": (0x18, 0x22, 0x4E),         # --chip：卷尺布
        "tape_edge": (0x24, 0x30, 0x6A),    # --btn-face：卷尺上沿
        "tape_tick": (0xC9, 0xD2, 0xEE),    # --text-2：卷尺刻度（× .45）
        "tape_cap": (0xC7, 0xCF, 0xDF),     # --silver：卷尺包头
        "tape_cap_lo": (0x9A, 0xA6, 0xCC),  # --muted：卷尺包头背光
        "swatch": (0x14, 0x1D, 0x45),       # --surface-3：雷达垫的布样
        "first": (0xB4, 0xCC, 0xFF),        # --gwen-hi：第 1 名：名次 / 分数（藏青的强调是金绳，但战报里金色已给「本队该维最高」，所以沿用 r5 的格温蓝）
        "hero_thread": (0xC7, 0xCF, 0xDF),  # --silver：第 1 名的评分回针（藏青不变）
        "pin_head": (0x7B, 0xA4, 0xF0),     # --gwen：针头
        "pin_head_lo": (0x3E, 0x5F, 0xAE),  # --tape：针头背光（珍珠渐变的位置；藏青用蓝）
        "pin_thread": (0x3E, 0x5F, 0xAE),   # --tape：针上的线
        "pin_shaft": (0xC7, 0xCF, 0xDF),    # --silver：针杆
        "shadow": (0x00, 0x00, 0x00),       # （palette.json 无）：影子（只带透明度用）
        "glint": (0xFF, 0xFF, 0xFF),        # （palette.json 无）：高光点（只带透明度用）
    },
    "ink": {
        "ground": (0x0C, 0x0D, 0x0F),       # --bg：旗底
        "strip": (0x1F, 0x20, 0x23),        # rift.--dye：第 2–5 名布带 = 黑华达呢斜纹（PALETTE 规则 5：卡用 cloth 的 --dye）
        "stage_win": (0x4B, 0x46, 0x3E),    # result.--dye：胜：舞台布 = 结算组烟灰亚麻
        "stage_lose": (0x26, 0x23, 0x1F),   # result.--dye-lo：负：亚麻的暗档（布厚色），暗一档、没收口
        "stage_lin": (0x5E, 0x58, 0x4E),    # result.--rev：斜切边露出的布反面
        "mark_win": (0xF2, 0xEF, 0xE8),     # --text：字标面：胜
        "mark_lose": (0xCF, 0xCA, 0xC0),    # --text-2：字标面：负
        "hem": (0xB1, 0xAA, 0x9C),          # --tape：胜：收口包边 = 本白斜纹带（配乐屏绷圈缠的那条带子；不再用蓝：蓝只表示正在放 / 我的）
        "hem_lo": (0x61, 0x5B, 0x52),       # --tape-lo：斜纹带背光 / 压痕
        "hem_thread": (0x2C, 0x28, 0x22),   # --bow：包边上的实线明线（深线，同主按钮缝线）
        "fray": (0x8A, 0x82, 0x73),         # result.--hi：负：毛边纱线（亚麻受光色）
        "baste": (0xEC, 0xE6, 0xD8),        # --baste：负：没缝完的疏缝
        "patch": (0x2A, 0x2B, 0x2E),        # --btn-face：第 1 名布片面（布签面；炭灰毛毡上 --muted 只有 3.92，不能当底）
        "fold": (0x2F, 0x30, 0x34),         # rift.--rev：折角露出的布反面
        "fold_hi": (0x55, 0x57, 0x5C),      # rift.--hi：折角上沿受光
        "mist": (0xD8, 0xD3, 0xC7),         # rift.--thr：折痕 / 布带竖缝线 = 斜纹卡缝线
        "lining": (0x0A, 0x0A, 0x0B),       # --bk：衬布 = 正在放的卡下面露出的丝绒衬布
        "ledge": (0x0A, 0x0A, 0x0B),        # rift.--dye-lo：布厚 = 斜纹布厚
        "lace": (0xEF, 0xE8, 0xD6),         # --ivory：织唛布；舞台布纹的亮线
        "lace_back": (0xCF, 0xC5, 0xAC),    # --ivory-lo：织唛背面
        "ink": (0x14, 0x14, 0x16),          # --ink：织唛上的墨字
        "tape": (0x1E, 0x1F, 0x22),         # --chip：卷尺布
        "tape_edge": (0x2F, 0x30, 0x34),    # rift.--rev：卷尺上沿
        "tape_tick": (0xCF, 0xC5, 0xAC),    # --ivory-lo：卷尺刻度 = 时间线线轴色（× .45）
        "tape_cap": (0xA3, 0xA6, 0xAB),     # pewter：卷尺包头 = 锡
        "tape_cap_lo": (0x5C, 0x5E, 0x62),  # （palette.json 无）：锡的暗端（palette.json 只在 pewter 的用途里写了渐变 #E8E8E6 → #A3A6AB → #5C5E62）
        "swatch": (0x1F, 0x20, 0x23),       # rift.--dye：雷达垫的布样（同布带）
        "first": (0xB4, 0xCC, 0xFF),        # --acc-hi：第 1 名：名次 / 分数 = 强调亮档（主角 = 我的 / 正在放）
        "hero_thread": (0x7B, 0xA4, 0xF0),  # --acc：第 1 名的评分回针 = 蓝线
        "pin_head": (0xEF, 0xE8, 0xD6),     # pearl：珍珠别针头
        "pin_head_lo": (0xA9, 0x9F, 0x8A),  # （palette.json 无）：珍珠暗端（palette.json pearl 的渐变 #FFFFFF → #EFE8D6 → #A99F8A）
        "pin_thread": (0x3E, 0x5F, 0xAE),   # --acc-lo：针上的线（配乐屏 --acc-lo 的用途原文就是「针上的线」）
        "pin_shaft": (0xA3, 0xA6, 0xAB),    # pewter：针杆 = 锡
        "shadow": (0x00, 0x00, 0x00),       # （palette.json 无）：影子（只带透明度用）
        "glint": (0xFF, 0xFF, 0xFF),        # （palette.json 无）：高光点 = 珍珠渐变的亮端 #FFFFFF
        # charts 一起换的 token（主题 flag-ink）。gold 没有 token：A 版沿用 charts 墨白主题 R-007 的 #E5BF6D；B 版不用金（见 BEST_DIM）
        "charts": {"bg": "#0C0D0F", "surface3": "#1F2023", "surface2": "#28292B", "text": "#F2EFE8", "text2": "#CFCAC0", "muted": "#9A968F", "faint": "#46484A", "gwen": "#7BA4F0", "gwen_hi": "#B4CCFF", "lavender": "#7BA4F0", "silver": "#BFC2C6", "silver_lo": "#7E8085", "gold": "#E5BF6D", "team_us": "#D6CAB2", "chalk": "#9A968F", "mist": "#F2EFE8"},
        "curve_fill": (0.50, 0.22),
    },
}


# [r7] 第三套色板「live」= 现在线上卡的蓝金配色（PM 12-28：r6 墨白发灰发闷、藏青茜红像失败；结构留下，颜色回到线上）。
# 每个值都从 charts 默认主题（REPORT_STYLE 顶层色值，线上 Discord 卡画的就是它）读出来，不自己调色；
# 少数几处要「比底再暗一档」的（衬布 / 布厚）= 线上 bg 和 shadow 黑按固定比例混（_live_mix，NOTES §1 逐条写）。
# 不给 "charts"：整张卡用 charts 默认主题（金 = #E8C77A，「我」= gwen_hi，身份色 p1–p5 不变）。
# 金色的含义照线上卡：胜利字标 + 本队该维最高；第 1 名不用金（靠 gwen_hi「我」的高亮色 + 大字号 + 衬布）。
def _live(name):
    return C._rgb(dict.__getitem__(C.REPORT_STYLE, name))


def _live_mix(a, b, t):
    a = _live(a) if isinstance(a, str) else a
    b = _live(b) if isinstance(b, str) else b
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


PALETTES["live"] = {
    "ground": _live("bg"),                  # bg #0D1430：旗底（线上卡外框那一圈的蓝黑）
    "strip": _live("surface3"),             # surface3 #141D45：第 2–5 名布带 = 线上卡的面
    "stage_win": _live("surface2"),         # surface2 #283668：胜：舞台布 = 线上蓝系亮一档
    "stage_lose": _live("surface3"),        # surface3：负：暗一档（和布带同布）、没收口
    "stage_lin": _live("team_us"),          # team_us #5A79B6：斜切边露出的布反面（和布色 35% 混）
    "mark_win": _live("gold"),              # gold #E8C77A：胜局字标 = 线上的金（live-a 平面金；live-b 用线上斜面金字，不读这一项）
    "mark_lose": _live("silver"),           # silver #C7CFDF：负局字标（live-a 平面；live-b = 线上大理石灰白斜面字）
    "hem": _live("silver"),                 # silver：胜：收口包边
    "hem_lo": _live("silver_lo"),           # silver_lo #7D879C：包边背光
    "hem_thread": _live("bg"),              # bg：包边上的实线明线（深线）
    "fray": _live("muted"),                 # muted #9AA6CC：负：毛边纱线
    "baste": _live("mist"),                 # mist #EEF3FF：负：没缝完的疏缝
    "patch": _live_mix("surface3", "surface2", .72),    # surface2 按线上 surface2_a .72 叠在 surface3 上 = #242F5F：第 1 名布片
    "fold": _live("team_us"),               # team_us：折角衬里暗端
    "fold_hi": _live("gwen"),               # gwen #7BA4F0：折角衬里亮端
    "mist": _live("text2"),                 # text2 #C9D2EE：折痕 / 布带竖缝线 / 下沿回针
    "lining": _live_mix("bg", (0, 0, 0), .45),          # bg × 黑 .45 = #070B1A：衬布（第 1 名布片下面）
    "ledge": _live_mix("bg", (0, 0, 0), .30),           # bg × 黑 .30 = #090E22：布厚
    "lace": _live("text"),                  # text #F5F7FF：织唛布（「全队」）；舞台布纹亮线
    "lace_back": _live("silver"),           # silver：织唛背面
    "ink": _live("bg"),                     # bg：织唛字
    "tape": _live("surface3"),              # surface3：卷尺布
    "tape_edge": _live("surface2"),         # surface2：卷尺上沿
    "tape_tick": _live("text2"),            # text2：卷尺刻度（× .45）
    "tape_cap": _live("silver"),            # silver：卷尺包头
    "tape_cap_lo": _live("silver_lo"),      # silver_lo：卷尺包头背光
    "swatch": _live("surface3"),            # surface3：雷达垫的布样
    "first": _live("gwen_hi"),              # gwen_hi #B4CCFF：第 1 名名次 / 分数 = 线上「我」的高亮色（不用金）
    "hero_thread": _live("gwen"),           # gwen：第 1 名评分回针
    "pin_head": _live("gwen"),              # gwen：针头
    "pin_head_lo": _live("team_us"),        # team_us：针头背光
    "pin_thread": _live("team_us"),         # team_us：针上的线
    "pin_shaft": _live("silver"),           # silver：针杆
    "shadow": (0x00, 0x00, 0x00),
    "glint": (0xFF, 0xFF, 0xFF),
}
# [r8] 第四套「r8」= live 的蓝金 + 胜负两套情绪色（PM 12-28 r8 第 2 条；品鉴 r6 盲比：三套新稿「哪张更像赢了」都输给线上卡）。
# 胜：横幅整幅亮金（线上金字标的金渐变 MARK["gold"] 去掉最亮 / 最暗两端），字标 = 金面 + 线上字标的深墨描边 + 深墨立体厚度；
#     横幅上的字是深墨；第 1 名通栏的衬布 = 暖金；第 1 名名次 / 分数回到线上的金（线上卡就是金）。亮度重心在卡顶。
# 负：横幅炭灰（中性灰，不带蓝，和蓝底分开），字标灰白、不劈口；全队一句话 = 白色大字（输局的抓眼点）。
# 底、布带、雷达、曲线、身份色照线上（live）。装饰全部去掉：毛边、布纹、包边明线、缝边虚线、剪口、别针、折角、卷尺。
PALETTES["r8"] = dict(
    PALETTES["live"],
    stage_win=(0xF7, 0xC5, 0x4A),           # 横幅中间调（cv.face 用；横幅本身是 R8["win_grad"] 渐变）
    stage_lose=(0x32, 0x34, 0x39),          # 炭灰横幅中间调
    first=_live("gold"),                    # 第 1 名名次 / 分数 = 线上卡的金 #E8C77A
    lining_win=(0xE0, 0x9A, 0x2C),          # 胜：第 1 名通栏下面的暖金衬布
    lining_lose=(0x26, 0x28, 0x2C),         # 负：炭灰衬布
)
R8 = {
    "H": 112,                                # 横幅高（r7 104u）：一句话 30u 两行放得下；布带去掉布厚省下的高度补在这里
    # 横幅 = 三段平涂（上沿受光 / 布面 / 下沿背光），不用连续渐变：PNG 出图会量化成 256 色，连续渐变在 FASTOCTREE 下断成一条条色带
    "win_bands": ((0.0, (255, 232, 148)), (0.07, (247, 197, 74)), (0.80, (233, 166, 50))),   # 线上金字标渐变 MARK["gold"] 的中段
    "win_sheen": ((255, 250, 226), 52),      # 一道斜向亮带（整块大形状，不是纹样）：颜色、alpha
    "win_rule": (0x96, 0x60, 0x14),          # 横幅下沿 2u 暗金线
    "lose_bands": ((0.0, (0x45, 0x47, 0x4D)), (0.05, (0x32, 0x34, 0x39)), (0.80, (0x2A, 0x2C, 0x31))),
    "lose_rule": (0x14, 0x15, 0x18),
    "ink": (0x10, 0x16, 0x34),               # 胜局横幅上的字 / 字标描边和厚度（线上字标描边 MARK["ink"] 提亮一点）
    "ink2": (0x3A, 0x2C, 0x10),              # 胜局横幅上的小字（暗金褐，对横幅 ≥ 7）
    "lose_text": (0xFF, 0xFF, 0xFF), "lose_text2": (0xD9, 0xDC, 0xE3), "lose_muted": (0xA9, 0xAE, 0xBA),
    "mark_win": ((0, (255, 252, 226)), (0.45, (255, 222, 110)), (1, (236, 160, 30))),  # 字标金面（竖向渐变）
    "mark_lose": ((0, (0xE4, 0xE7, 0xEC)), (1, (0x9C, 0xA2, 0xAE))),
    "mark_u": {"zh": 80.0, "en": 66.0},       # zh = 得意黑；en = Chakra Petch Bold Italic（report-num，仓库已随包）
    "mark_max_w": {"zh": 200.0, "en": 262.0},
    "lose_mark": 0.78,                       # 负局字标 × .78：把位置让给一句话
    "outline": 1.5, "depth": 2.6,            # 描边 / 立体厚度（单位 = 字号 / 30）
    "roast_u": (32, 30, 28, 26, 23, 21, 19),  # 一句话字号阶梯（r7 26 起）
    "hero_sr": 240.0, "hero_dx": 256.0,      # 第 1 名：分数右线 266 → 240，8 维条起点 292 → 256（条长 +50%）
    "hero_dims": {"pitch": 19, "bw": 3.4, "val_w": 30, "colgap": 14},
}
# [r9] 三个单项变体（相对 r8 只改一处，盲比各自单独判）：FlagSkin(inner, "r8", "A", "game", tweak)。tweak = "" 就是 r8 原样。
#   r9a = 负局横幅换成卡身同色相（228°）的暗藏青（r8 是中性炭灰，品鉴 5/5「像两张图拼起来」）；第 1 名的负局衬布、横幅下沿线同一组色
#   r9b = 并列名次「=2」→ 名次数字上方一枚小字「并列 / TIE」；雷达图例「2 2」→「并列2 / TIE 2」
#   r9c = 雷达垫布去掉斜切角，四边对齐卡片网格（左 = 布带右缘 + 栏距、右 = 第 1 名通栏右缘、下 = 最后一条布带下缘）
R9_TWEAKS = ("r9a", "r9b", "r9c")
# [r10] 整体感（George 12-28：「分层、有隔离感，不整体」）：r10 = r9a + r9b + r9c + 整体化；r10p = r10 + 字标 / 横幅细节放轻（单独可测）
R10_TWEAKS = ("r10", "r10p")
# [r11] 单项变体（盲比各自对 r8）：r11 = r8 + r9a + r9c（r9b 盲比 1/5 不收，并列回到 r8 的写法）；其余每项 = r11 + 只改一处
#   u1a = 横幅下沿融进卡身（去掉暗线和错位衬布，横幅底部渐变到旗底），胜局保留整条金
#   u1b = 同 u1a，胜局横幅换成暖调藏青，金色只留在字和细线上
#   u2  = 右栏一整块垫布（曲线 + 雷达同一块，和布带同色、对齐网格；从 r10 单独抽出来，不带受光线）
#   u3  = 第 1 名用同一种行：布带同色、没有衬布 / 金框，名字竖线和 2–5 名对齐，和第 2 名的间距 = 行距
#   u3b = 行距变细变浅：布带之间只露 1u，颜色是布带和旗底的中间档（不再像一块块砖）
#   t3  = 并列第三版：名次只写「2」，左边距里一道细括号把并列的行连起来；图例照 r8 只写「2」
# [r12] 单项变体（盲比各自对 r11 基线，不再对 r8）：每项 = r11 + 只改一处
#   v1    = 横幅下沿没有暗带：去掉 2u 暗线和 8u 旗底缝（横幅往下铺到第 1 名通栏上沿）；负局横幅不再有底部暗档
#           （#181E3A 在 PNG 量化时并进旗底色，和暗线、旗底缝连成一条 30u 的暗带）。胜局的金底部背光档保留（它是金，不是暗带）
#   v2a   = 第 1 名金框四边等宽（外描边 3u；原来只露在右 3u、下 4u，像错位的投影）
#   v2b   = 第 1 名金框改成内描边 3u（通栏外形不变，身份色左缘挪进描边里面）
#           框的颜色 = r11 的衬布色（胜暖金 / 负 r9a 暗藏青），只改几何
#   v3    = 并列「=N」：等号自己画，两道更粗的斜杠、中线对齐数字墨迹中线（字体的「=」落在数学轴上，偏低偏细，读起来像算式），
#           和数字之间留一道空；整格宽度和 r11 一样，居中不变
#   u2fix = u2 的垫布 + 右栏内容的几何和 r11 一模一样（u2 把曲线 / 雷达左右各收 13u，评委说右栏变窄、雷达变小）；卡高不变
R12_TWEAKS = ("v1", "v2a", "v2b", "v3", "u2fix")
R11_TWEAKS = ("r11", "u1a", "u1b", "u2", "u3", "u3b", "t3") + R12_TWEAKS
# [r13] 合成：r13 = r11 基线 + v1（头部没有暗带）+ v2a（第 1 名金框四边等宽，只在胜局；负局衬布照 r11）+ u2fix（右栏一整块垫布，几何照 r11）
#   v1 × v2a 的交界见 R13 和 _hero 里的 [r13]
R13_TWEAKS = ("r13", "v3b")
#   v3b（单项，对 r11 基线，不进 r13）= 并列「=N」只把等号加粗：字、字号、位置、和数字的间距都照 r11，两道杠原地上下各加厚 R13["eq_bold"] × 字号
#        （r12 的 v3 自己画等号并留空：空读成「= 2」显得松，并列第一那行的等号还撞上身份色条，0/5）
R13_UNITS = ("v1", "v2a", "u2fix")
TWEAKS = R9_TWEAKS + R10_TWEAKS + R11_TWEAKS + R13_TWEAKS


def _tw(F, name: str) -> bool:
    """[r10] 这张卡开了哪一项：r9x 单项只开自己；r10 = r9a + r9b + r9c + r10；r10p = r10 全部 + r10p。"""
    t = (F or {}).get("tweak") or ""
    if name in R11_TWEAKS[1:] + R13_TWEAKS and (F or {}).get("dia"):   # [r11] 钻石卡的版式由钻石层自己画：单项不进钻石卡
        return False
    if name.startswith("r10") and (F or {}).get("dia"):         # 钻石卡的版式由钻石层自己定，r10 的整体化不进钻石卡
        return False
    if t == name:
        return True
    if t in R10_TWEAKS:
        return name in R9_TWEAKS or name == "r10"
    if t == "v3b":                                               # [v3b] 单项：r11 + 只改等号粗细
        return name in ("r9a", "r9c", "r11", "v3b")
    if t == "r13":                                               # [r13] r11 + v1 + u2fix（胜负都开）+ v2a（只在胜局：负局读成「框里套框」0/5）
        if name == "v2a":
            return not (F or {}).get("lose")
        return name in ("r9a", "r9c", "r11") + R13_UNITS
    if t in R11_TWEAKS:                                          # [r11] 每个单项都站在 r11 上：r9a + r9c + 自己这一项
        return name in ("r9a", "r9c", "r11")
    return False
R9A = {
    "lose_bands": ((0.0, (0x2C, 0x35, 0x5E)), (0.05, (0x1E, 0x25, 0x45)), (0.80, (0x18, 0x1E, 0x3A))),
    "stage_lose": (0x1E, 0x25, 0x45),
    "lose_rule": (0x07, 0x0B, 0x1A),
    "lining_lose": (0x1E, 0x25, 0x45),
}
# [r10] 整体感：一套底色、一套光（光从横幅往下落：横幅最亮 → 第 1 名通栏亮一档 → 布带 / 右栏垫布 → 旗底）
#   over     = 横幅往下多铺 12u，第 1 名通栏的上沿压进横幅（通栏跨在横幅和卡身的交界上，把两块缝成一块；不再有 8u 旗底缝和暗线）
#   lit      = 每块面的上沿 1u 受光线（和面色混 glint 的比例）：横幅上沿那道受光的同一套光，往下每块面都有
#   hero_lit = 第 1 名通栏上沿受光线（负 = 横幅上沿那道藏青受光；胜 = 不画：通栏上沿贴着亮金横幅，受光线会把金边读成一条细缝）
#   name_x   = 第 1 名的名字 / 英雄 / 称号 / 短评 / 评分线和第 2–5 名同一条竖线（行几何的 name_x；r8 第 1 名比布带右 4u）
#   pad      = 右栏垫布：领先曲线 + 雷达是一整块，和左栏布带同色、上下对齐；内边距左右一样（13u）
R10 = {"over": 12.0, "lit": .10, "hero_lit": {"win": None, "lose": (0x3A, 0x45, 0x7A)}, "hero_lit_w": 1.5,
       "pad": 13.0, "foot": 7.0, "mark_gap": 6.0, "mark_top": 8.0}
# [r10p] 可选：字标和横幅细节放轻（品鉴 r8：胜利黑粗描边 + 阴影像廉价贴纸 3/5、斜亮带多余 3/5、战败银灰斜面发脏发塑料 3/5、
#        全队斜角标签粗糙 3/5）。只在 r10p 开，r10 的字标和 r8 一样。
#   胜：描边 1.5 → 1.0（同一深墨），厚度 2.6 → 1.8 并换成横幅背光那一档的暗金褐（压进金布里，不像贴上去的黑影）；横幅没有斜亮带
#   负：字面灰白渐变收窄并带一点卡身的蓝（不再是塑料银灰），描边 / 厚度换成卡身最深的藏青，厚度 .7 × 2.6 → 1.2
#   全队：直角小标（没有燕尾、包边）
# [r11] 单项的参数
#   melt_up / melt_dn = 横幅渐变到旗底的起止（离横幅下沿，u）：上 14u 在横幅里，下 8u 是原来的旗底缝（到第 1 名通栏上沿止，
#                       通栏两侧 8u 边距里不露渐变）；曲线 = smoothstep（中间那段混色停得短，不发脏）
#   u1b  = 胜局暖调藏青横幅（三段平涂），金只在字标、比分大字、横幅上沿 3u 金线和比分下面一道 1.5u 金线
#   hair = u3b 行缝：1u，颜色 = 布带 → 旗底 45%
#   brk  = t3 并列括号：竖线 x（u）、线宽、颜色 = 名次字色 → 旗底的比例
R11 = {"melt_up": 14.0, "melt_dn": 8.0,
       "u1b_bands": ((0.0, (0x5A, 0x48, 0x48)), (0.03, (0x38, 0x2E, 0x46)), (0.80, (0x2C, 0x27, 0x42))),
"u1b_rule": (0xF7, 0xC5, 0x4A), "u1b_rule_w": 3.0, "u1b_under": (10.0, 1.5),
       "u1b_ink": {"text": (0xF7, 0xC5, 0x4A), "text2": (0xF2, 0xEF, 0xE8), "muted": (0xD9, 0xDC, 0xE3)},
       "hair": .45, "brk_x": 3.0, "brk_w": 1.5, "brk_t": .12}
R12 = {"frame": 3.0,                    # v2a 外描边 / v2b 内描边宽（u）
       "eq": {"w": .38, "t": .135, "sep": .11, "gap": .20, "slant": .16},   # v3 等号：杠长 / 杠厚 / 两杠间距 / 到数字的空 / 斜度（× 字号）
       "foot_min": 4.0}                 # u2fix：垫布下沿离卡底至少 4u（卡高照 r11 算，不为垫布加高）
# [r13] v1 × v2a 的交界（胜局）：
#   frame_win = 金框色：横幅自己的布面金 #F7C54A（r11 衬布暖金 #E09A2C 和横幅底部背光档 #E9A632 几乎同色，框的上边贴着横幅就看不见了，
#               四边只剩三边）。布面金比背光档亮一档：上边读成横幅下沿的一道受光，不是暗缝；另外三边在旗底上和暖金一样醒目
#   mark_gap  = 字标墨迹（含描边和厚度）底边到金框外沿上边至少留 3u（= 框宽）。r11 字标的厚度一直垂到 119.7u，原来落在暗缝里看不见；
#               v1 铺满以后它会压到框上，所以胜局字标整块上移（同 r10 的做法，信息条跟着字标基线走）
R13 = {"frame_win": (0xF7, 0xC5, 0x4A), "mark_gap": 3.0,
       "eq_bold": .022}                 # v3b：等号两道杠上下各加厚 字号 × .022（自带杠厚约 .07 字号 → 约 .11，和数字笔画差不多粗）
R10P = {"win": {"outline": 1.0, "depth": 1.8, "ink": (0x10, 0x16, 0x34), "deep": (0x8A, 0x55, 0x10)},
        "lose": {"outline": 1.2, "depth": 1.2, "ink": (0x07, 0x0B, 0x1A), "deep": (0x07, 0x0B, 0x1A),
                 "face": ((0, (0xF1, 0xF3, 0xF8)), (1, (0xBF, 0xC7, 0xDA)))}}
# [r7] 字标画法：flat = D 的平面直立宋（live-a 用色板的金 / 银）；bevel = 线上那枚斜面金字 / 大理石字（charts.mark_layers，得意黑）
MARK_STYLES = ("flat", "bevel", "game")     # [r8] game = 胜负两套情绪色的整幅横幅 + 游戏感标题字（只配 r8 色板）
MARK_BEVEL = 0.9         # live-b 斜面字标字号 × .9：带描边 + 外发光，视觉上和平面字一样大；1.0 时钻石输 + 一句话 GIF 92.5%，.9 → 91.0%（gifexp7.py；.85 反而 92.5，调色板分格的偶然）
HERO_TRK = {"zh": "全场", "en": "Overall"}     # [r7] 第 1 名的全场名次前加一个词（品鉴 r2 必须改 ②：「1 … #4/10」分不清队内还是全场）
# [r6]「本队该维最高」两版（墨白；只给 George 比，不替他选）：A = 金色（charts 原画法）；B = 不用金：骨白 + 粗条 + 条尾打一个线结。
# B 只换 charts 主题（flag-ink-nogold：gold → --text，charts.BEST_MARK 登记加粗参数），代码路径和 A 相同。
BEST_DIM = {"A": None, "B": {"gold": "#F2EFE8"}}
# 数字字体只有一个字重（report-num.ttf 500/600 是同一个文件），所以 B 的数值不加粗，只换骨白；「加粗」指条：+0.8u（1.2u 时
# 峡谷输 zh 的 GIF 92.5%，0.8u 92.2%），条尾一个线结（不靠色相的第二个记号），其余条的填充压到 62%（拉开明度差）。
BEST_MARK_B = {"bw_add": 0.8, "weight": 500, "knot": 1.5, "rest_a": 0.62,
               "note": {"zh": "粗条 = 本队该维最高", "en": "thick bar = best on team"}}
PALETTE = PALETTES["navy"]           # 默认（不指定时）用的那一套
for _n, _p in PALETTES.items():      # 要 charts 一起换色的色板登记成 charts 主题（import 时一次，之后只读）
    if _p.get("charts"):
        C.REPORT_THEMES["flag-" + _n] = dict(_p["charts"])
        C.CURVE_FILL_A["flag-" + _n] = tuple(_p.get("curve_fill") or C.CURVE_FILL_A["gwen"])
        C.REPORT_THEMES["flag-" + _n + "-nogold"] = dict(_p["charts"], **BEST_DIM["B"])        # [r6] B 版
        C.CURVE_FILL_A["flag-" + _n + "-nogold"] = C.CURVE_FILL_A["flag-" + _n]
        C.BEST_MARK["flag-" + _n + "-nogold"] = BEST_MARK_B
MAST_H = 104         # 刊头高：字标 64u（墨迹约 50u）站在舞台布中间；右边「标题块」= 小字一行 + 26u 一到两行，底边和字标同基线
DIA_GIVE = 8         # 钻石：刊头让出 8u（钻石主角行 + 5 行都在左栏，104u 刊头时卡高 725 > 720）
HERO_GAP = 8         # 刊头 → 第 1 名布片
HERO_H = 98          # [r5] 第 1 名布片高（r4 78u，r5 88u）：左边五层（名字 18u + 分数 26u / 英雄 + 全场名次 / 称号 / 短评 / 评分缝线）；右边 8 维 × 19u
#   [r13 短评两行，12-31] 88 → 98u：第 1 名短评槽只有 194u，一行放不下的句子（英文池 35%）以前被截掉后半句；现在同宽断两行
#   （字号不变 13u = 横版最小字），多出来的一行要 10u。每张卡都是 98u（卡高 710 → 720u = 横版上限），一行的卡左列整体居中
HERO_Y = {"name": 16, "champ": 36, "title": 53, "cm": 69, "bar": 81}   # 88u 时各层的中线（离布片上沿，u）；没有称号 / 短评时下面几层上移
HERO_GROW = 8        # [r13 胶囊间距，12-31] 有称号 + 两行短评：98u 里五层叠不开（胶囊上沿离「Champ · Sup」约 1u、第二行贴着缝线）。
#   墨迹合计约 84u（名字 / 分数 20 + 英雄行 14 + 胶囊 20 + 两行短评 28 + 缝线 2），六道空各 ≥ 3u 至少要 102u；这一种通栏加高 8u = 106u，
#   往上长进 v1 横幅铺到通栏上沿的那 8u（横幅里的字不动）：通栏下沿、第 2 名起、卡高都不变（仍 720u，仍 wide）
HERO_Y2 = {"name": 12.6, "champ": 33.4, "title": 55.0, "cm": 74.8, "bar": 101.4}  # 有称号 + 两行短评（106u）：各层墨迹之间、和上下沿都 ≥ 3u
HERO_Y2U = {"name": 20.5, "champ": 41.5, "title": 59.5, "cm": 59.5, "bar": 87.5}  # 没有称号 + 两行短评（98u）：同上 ≥ 3u（中文英雄行墨迹高）
HERO_CM_LH = 14                                                        # 两行短评的行距（u）
HERO_U = {"rank": 30, "name": 18, "score": 26}                         # [r5] 第 1 名放大（品鉴 r1 必须改 ③：360 宽下名字 ≥ 11px、分数 ≥ 14px）
HERO_SR = 266.0                                                       # 分数右线
HERO_DX = 292.0                                                       # 8 维条起点：中间 26u 竖插一根针
ROWS_GAP = 8         # 布片 → 第 2 名布带
FOLD = 14.0          # [r3] 第 1 名布片右上折角（seam-kit 布片卡的折角，按卡的比例 22px → 14u）
SLOT_U = (26, 23, 21, 19, 17)          # 标题槽字号阶梯（先 26u，放不下两行再缩）
# [r4] 结果字标 = 直立的平面字（PM r3 第 4 条：得意黑带斜体感）。仓库里没有直立的粗展示字原版（tools/subset_font.py 的原版文件
# 都不在仓库里，只有随包子集），所以用随包字体里最直立、最粗的一款：report-serif.otf（思源宋 Noto Serif SC SemiBold 子集，OFL，
# 见 FONTS-NOTICE 第 4 条；胜利 / 战败 / VICTORY / DEFEAT 全在子集里），字形圆角外扩加粗到接近 Heavy。
# 缺的东西：一款直立的 Heavy / Black 展示字子集（例如思源宋 Heavy 或思源黑 Black，按 REPORT 表加一行、约 8 KB）。
# 字体文件不在 / 缺字 → 退回 report-display.ttf（r3 的得意黑）。
MARK_FONT = "report-serif.otf"
MARK_U = {"zh": 64.0, "en": 52.0}      # en：宋体大写比得意黑宽 ~30%，52u 时 VICTORY 墨迹约 200u
MARK_MAX_W = {"zh": 176.0, "en": 204.0}
DIA_MARK = 0.78                                                      # 钻石：字标 × 0.78（zh 50u），上面要挂称号名牌
MARK_BOLD = 0.55                                                     # 字形圆角外扩（单位 = 字号 / 30）：SemiBold → 接近 Heavy
HERO_DIMS = {"pitch": 19, "bw": 3.0, "val_w": 34, "colgap": 18}
# 动图档位：[r3] 平面字标比金色立体字标省得多 → 第 0 档回到默认节奏（sweeps 0 = 按一圈时长自动取，峡谷 5 人一圈扫两遍），
# 和 charts.SPIN["fallback"] 完全相同（不再单独给 cv.gif_tiers）
GIF_TIERS = None
BACKSTITCH = (4.6, .55)   # [r5] 回针（同 report_refresh.BACKSTITCH）：针长 4.6u、针眼 .55u，读成一根缝死的线 = 这名队友评分有效
BASTE = (3.0, 3.5)        # [r5] 疏缝：3u 针 / 3.5u 空 = 没缝死（没计分 / 数据缺失）；和输局舞台布那道没缝完的疏缝同一种针法
ROW_BIND = 6.0            # [r5] 左端身份色包边宽（r4 是 4u 色条）：包边上一道竖缝线
ROW_LEDGE = 2.0           # [r5] 第 2–n 名布带的布厚（下沿；计分的行才有，没计分 = 单层）
ROW_PINK = (8.0, 4.0)     # [r5] 布带右端花边剪口：剪好的布头；没计分的行右端是毛边。[r7] 齿距 6 → 8u、齿深 3 → 4u（品鉴 r2 必须改 ①：550 宽下 ≥ 3 px）
ROW_PINK_LIGHT = .42      # [r7] 剪口切边受光线（和布面混的比例）
ROW_SEAM = {"w": 1.6, "up": 2.4, "t": .62, "dash": (5.0, 1.4), "dash_dia": None}
#   计分 = 针距 5u、针眼 1.4u 的回针（550 宽下针眼 1.4 px，看得出是一针一针缝的，和 3/3.5 的疏缝分得开）；
#   钻石卡 = 连续实线（回针的正面本来就是一根不断的线）：虚线在钻石最坏卡上多 0.5–0.6 个点 GIF（gifexp7.py），钻石卡余量不够   # [r7] 每行下沿一整条回针（550 宽下 1.6 px）：计分 = 回针、没计分 = 疏缝；离下沿 2.4u，线色 = mist 和布面 62% 混
ROW_TITLE_X, ROW_NAME_R = 150.0, 142.0   # [r5] 第 2–n 名称号列 / 名字栏右界（默认几何 160 / 146）
CHIP = {"zh": {"roast": "全队"}, "en": {"roast": "TEAM"}}
KINSOKU_HEAD = set("，。、；：！？）」』》〉”’…—,.;:!?)]}")       # 不能放在行首
KINSOKU_TAIL = set("（「『《〈“‘([{")                              # 不能放在行尾


# ---------------------------------------------------------------- 小工具
def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def rgba(c, a=1.0):
    return tuple(c[:3]) + (round(255 * a),)


@functools.lru_cache(maxsize=8)
def weave_mask(w: float, h: float, k: float) -> tuple:
    """舞台布的平纹（静态、按尺寸缓存）：(hi, lo) 两张 L 遮罩，2u 一格的经纬，强度由调用方给。"""
    W_, H_ = math.ceil(w * k), math.ceil(h * k)
    hi, lo = Image.new("L", (W_, H_), 0), Image.new("L", (W_, H_), 0)
    dh, dl = ImageDraw.Draw(hi), ImageDraw.Draw(lo)
    p = 2 * k
    for i in range(int(H_ / p) + 1):                    # 纬：横向亮线（每格上半）
        y = i * p
        dh.rectangle([0, y, W_, y + k * .7 - 1], fill=255)
    for j in range(int(W_ / p) + 1):                    # 经：竖向暗线（错开半格）
        x = j * p + k
        dl.rectangle([x, 0, x + k * .7 - 1, H_], fill=255)
    return hi, lo


_MARKS: dict = {}
_MLOCK = threading.Lock()                # 字标缓存：线上 4 线程同时出图，写缓存 / 淘汰时加锁


def mark_font(word: str) -> tuple:
    """(字体文件, 是不是直立字)：report-serif.otf 在、而且 word 每个字都有字形 → 直立宋体；否则退回得意黑。"""
    import os
    p = os.path.join(C.font_dir(), MARK_FONT)
    if os.path.exists(p) and _has_glyphs(p, word):
        return p, True
    return C.font_path("display", 400), False


@functools.lru_cache(maxsize=16)
def _has_glyphs(path: str, word: str) -> bool:
    """子集里有没有这几个字（PIL 没有 cmap 接口：和 .notdef 的位图比）。"""
    from PIL import ImageFont
    f = ImageFont.truetype(path, 40)

    def bits(ch):
        im = Image.new("L", (56, 56), 0)
        ImageDraw.Draw(im).text((4, 4), ch, font=f, fill=255)
        return im.tobytes()
    tofu = bits("\uFFFF")
    return all(ch.isspace() or bits(ch) != tofu for ch in word)


def flat_layers(word: str, px: int, lose: bool, face=None) -> dict | None:
    """平面字标图层（同 charts.mark_layers 的返回格式）：字面一个颜色、没有描边 / 斜面 / 外发光 / 静态扫光。
    "glow": False → charts 的动图扫光不加外发光（只扫一道光）；"base" = 基线在图层里的 y（像素）。face = 字面颜色（色板给）。"""
    from PIL import ImageFilter, ImageFont
    font, upright = mark_font(word)
    if not font:
        return None
    face = tuple(face or PALETTE["mark_lose" if lose else "mark_win"])
    f = ImageFont.truetype(font, px)
    l_, t_, r_, b_ = f.getbbox(word)
    mu = px / 30
    pad = max(2, round(mu * 1.5))
    m = Image.new("L", (r_ - l_ + pad * 2, b_ - t_ + pad * 2), 0)
    ImageDraw.Draw(m).text((pad - l_, pad - t_), word, font=f, fill=255)
    if upright:                                       # 圆角外扩：模糊 + 提阈值（方形 MaxFilter 会把宋体的笔锋撑成方块）
        r = MARK_BOLD * mu
        m = m.filter(ImageFilter.GaussianBlur(r)).point(lambda v: max(0, min(255, (v - 34) * 5)))
    else:
        m = C._grow(m, max(1, round(.30 * mu)))
    img = Image.new("RGBA", m.size, face + (255,))
    img.putalpha(m)
    asc = f.getmetrics()[0]
    return {"img": img, "mask": m, "ink": m.getbbox() or (0, 0) + m.size, "mu": mu, "glow": False, "flat": True,
            "base": pad - t_ + asc}


def _mark_gold(word: str, px: int, lose: bool):
    """B'「舞台」（备选）仍用 charts 原来的金色 / 大理石字标：同一个缓存，键里记一下是哪种。"""
    key = (word, px, lose, C.font_path("display", 400), "gold")
    got = _MARKS.get(key)
    if got is None:
        try:
            got = C.mark_layers(word, px, lose)
        except Exception:
            log.warning("结果字标渲染出错，改用平涂", exc_info=True)
            return None
        if got is None:
            return None
        with _MLOCK:
            if len(_MARKS) >= 16:
                _MARKS.pop(next(iter(_MARKS)), None)
            _MARKS[key] = got
    return got


def _mark_bevel(word: str, px: int, lose: bool):
    """[r7] live-b：线上卡那枚字标（charts.mark_layers：得意黑 + 胜 = 斜面金 + 外发光 / 负 = 大理石灰白），同一个缓存。
    补一个 "base"（基线在图层里的 y），拼旗按它把信息条对齐到字标基线。"""
    got = _mark_gold(word, px, lose)
    if got is None or "base" in got:
        return got
    from PIL import ImageFont
    f = ImageFont.truetype(C.font_path("display", 400), px)
    _l, t_, _r, _b = f.getbbox(word)
    base = int(px * .35) - t_ + f.getmetrics()[0]
    # 外发光的长尾（alpha 个位数）在线上平涂的底上看不出，压在舞台布的布纹上会显出一个方框：alpha < 20 的像素清掉
    img = got["img"].copy()
    img.putalpha(img.getchannel("A").point(lambda v: 0 if v < 20 else v))
    # 动图：只扫光、不加呼吸外发光（"glow": False）。拼旗字标是线上的 1.7 倍大，呼吸光每帧改一大片 → 峡谷胜 GIF 掉到第 2 档、
    # 编码 2 次；关掉后 87.5% 第 0 档（gifexp7.py）。静态 PNG 里的外发光照旧
    got = dict(got, img=img, base=base, glow=False)
    key = (word, px, lose, C.font_path("display", 400), "gold")
    with _MLOCK:
        _MARKS[key] = got
    return got


def game_font(word: str, lang: str) -> str | None:
    """[r8] 标题字：英文 → report-num（Chakra Petch Bold Italic，机甲斜体；子集里有 VICTORY / DEFEAT 的大写字母）；
    中文或 report-num 缺字 → report-display（得意黑，线上「胜利」那枚字标的字）。"""
    import os
    if lang != "zh":
        p = C.font_path("num", 600)
        if p and os.path.exists(p) and _has_glyphs(p, word):
            return p
    return C.font_path("display", 400)


def game_layers(word: str, px: int, lose: bool, lang: str = "zh", soft: bool = False) -> dict | None:
    """[r8] 游戏感标题字标：字形加粗 →（胜）线上那道 Z 字闪电劈口 → 深墨立体厚度（右下 depth m，逐像素叠）→ 深墨描边 → 渐变字面
    （胜 = 金，负 = 灰白）→（胜）一道静态斜扫光。没有外发光（横幅本身是亮金，发光只会糊）。返回格式同 charts.mark_layers，
    另带 "base"（基线在图层里的 y）和 "glow": False（动图只扫光，不呼吸）。"""
    from PIL import ImageFont
    font = game_font(word, lang)
    if not font:
        return None
    mu = px / 30
    pad = int(px * .35)
    f = ImageFont.truetype(font, px)
    l_, t_, r_, b_ = f.getbbox(word)
    m = Image.new("L", (r_ - l_ + pad * 2, b_ - t_ + pad * 2), 0)
    ImageDraw.Draw(m).text((pad - l_, pad - t_), word, font=f, fill=255)
    m = C._grow(m, max(1, int(C.MARK["bold"] * mu)))
    if not lose and lang == "zh":                    # 闪电劈口只给中文（Chakra Petch 的方角字母劈开后像缺笔）
        m = C._zcut(m, mu)
    w, h = m.size
    ink = R8["ink"] if not lose else (0x12, 0x13, 0x16)
    ow, dp = max(2, int(R8["outline"] * mu)), max(1, int(R8["depth"] * mu * (.7 if lose else 1)))
    deep = ink
    if soft:                                         # [r10p] 描边细一档、厚度换成和底同色系的深色（压进底里，不像贴纸）
        S_ = R10P["lose" if lose else "win"]
        ink, deep = S_["ink"], S_["deep"]
        ow, dp = max(2, int(S_["outline"] * mu)), max(1, int(S_["depth"] * mu))
    edge = C._grow(m, ow)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    solid = Image.new("RGBA", (w, h), deep + (255,))
    for i in range(dp, 0, -1):                       # 立体厚度：描边形状往右下逐像素平移叠出来（不模糊，GIF 友好）
        img.paste(solid, (0, 0), ImageChops.offset(edge, i, i))
    img.paste(Image.new("RGBA", (w, h), ink + (255,)), (0, 0), edge)
    face = C._grad((w, h), R10P["lose"]["face"] if (soft and lose) else R8["mark_lose" if lose else "mark_win"]).convert("RGBA")
    face.putalpha(m)
    img.alpha_composite(face)
    if not lose:
        img.alpha_composite(C._streak(m, mu))
    asc = f.getmetrics()[0]
    box = ImageChops.lighter(edge, ImageChops.offset(edge, dp, dp)).getbbox() or (0, 0, w, h)
    return {"img": img, "mask": m, "ink": box, "mu": mu, "glow": False, "base": pad - t_ + asc}


def _mark_game(word: str, px: int, lose: bool, lang: str, soft: bool = False):
    key = (word, px, lose, game_font(word, lang), "game-soft" if soft else "game")
    got = _MARKS.get(key)
    if got is None:
        try:
            got = game_layers(word, px, lose, lang, soft)
        except Exception:
            log.warning("结果字标渲染出错，改用平涂", exc_info=True)
            return None
        if got is None:
            return None
        with _MLOCK:
            if len(_MARKS) >= 16:
                _MARKS.pop(next(iter(_MARKS)), None)
            _MARKS[key] = got
    return got


def _mark(word: str, px: int, lose: bool, face=None):
    """结果字标图层的进程级缓存（字只有 胜利 / 战败 / VICTORY / DEFEAT 几种，字号固定）。
    出错 → None 且不写缓存（charts 的规矩：兜底值不进常驻缓存）。图层只读：调用方不许改。"""
    face = tuple(face or PALETTE["mark_lose" if lose else "mark_win"])
    key = (word, px, lose, mark_font(word)[0], "flat", face)
    got = _MARKS.get(key)
    if got is None:
        try:
            got = flat_layers(word, px, lose, face)
        except Exception:
            log.warning("结果字标渲染出错，改用平涂", exc_info=True)
            return None
        if got is None:
            return None
        with _MLOCK:
            if len(_MARKS) >= 16:
                _MARKS.pop(next(iter(_MARKS)), None)
            _MARKS[key] = got
    return got


PUNCT_BREAK = set("，、；：。！？,;:.!?")          # 断在这些标点后面最自然
PUNCT_RATIO = 0.30                               # [r3] 标点处断的门槛：短行 ≥ 长行 × 0.3 就优先断在标点（r2 是 0.5）


def _isword(ch: str) -> bool:
    return ch.isascii() and (ch.isalnum() or ch in "'’-")


def _cjk(s: str) -> bool:
    return any(ord(ch) > 0x2E80 for ch in s)


def _ok_split(s: str, i: int) -> bool:
    """在 s[:i] | s[i:] 断开合不合规矩：拉丁文只断在空格；中文避头尾、不拆拉丁词、不留孤字。"""
    if not _cjk(s):
        return s[i - 1] == " "
    a, b = s[:i].rstrip(), s[i:].lstrip()
    if not a or not b or b[:1] in KINSOKU_HEAD or a[-1:] in KINSOKU_TAIL:
        return False
    if _isword(s[i - 1]) and _isword(s[i]):
        return False
    return len(b) >= 2 and len(a) >= 2


def _safe_lines(ty, s: str, u: float, maxw: float, weight: int) -> list:
    """兜底（最小字号也放不下两行）：第一行量过宽、尽量多放，断点合规矩；第二行放不下才在词边界截断加「…」。
    不把拉丁单词切开（整句只有一个比行还宽的词时除外：那只能按字截）。"""
    W = lambda t: ty.width(t, u, weight=weight)            # noqa: E731
    cut = None
    for i in range(len(s) - 1, 0, -1):
        if _ok_split(s, i) and W(s[:i].rstrip()) <= maxw:
            cut = i
            break
    if cut is None:
        return [ty.fit(s, u, maxw, weight=weight)]
    a, b = s[:cut].rstrip(), s[cut:].lstrip()
    if W(b) > maxw:
        if _cjk(b):
            while b and W(b + "…") > maxw:
                b = b[:-1]
                while b and _isword(b[-1]) and len(b) > 1 and _isword(b[-2]) and W(b + "…") > maxw:
                    b = b[:-1]
        else:
            ws = b.split(" ")
            while len(ws) > 1 and W(" ".join(ws) + "…") > maxw:
                ws.pop()
            b = " ".join(ws)
            if W(b + "…") > maxw:
                b = ty.fit(b, u, maxw, weight=weight)[:-1]
        b = b.rstrip(" ，、,;；:：") + "…"
    return [a, b]


def text_fit_lines(ty, s: str, maxw: float, lang: str, sizes=SLOT_U, weight=500) -> dict:
    """一句话在 maxw 宽里排一行或两行。返回 {"lines", "u", "ws", "how"}。顺序：
    1. 逐级字号，每一级：一行放得下 → 一行；句子池里这句有手工断点（roast.team_breaks，team_roast.json 的 "br"）且两半都放得下
       → 照断点断；没有手工断点（AI 现生成的句子）→ 这一级按宽度平衡断两行。都不行才降一级。
    2. 有手工断点但所有字号都放不下：逐级字号按宽度平衡找断点——中文避头尾、不拆拉丁词、不留孤字，
       短行 ≥ 长行 × 0.3 时优先断在标点后；拉丁文只断在空格。
    3. 最小字号也放不下：_safe_lines（第一行量宽，第二行按词截断加「…」）。"""
    s = " ".join(str(s or "").split())
    W = lambda t, u: ty.width(t, u, weight=weight)          # noqa: E731
    mark = None
    try:
        from . import roast
        mark = roast.team_break(s)
    except Exception:
        log.warning("句子池断点表读不到，按宽度平衡断行", exc_info=True)
    def balance(u):
        best = None
        for i in range(1, len(s)):
            if not _ok_split(s, i):
                continue
            a, b = s[:i].rstrip(), s[i:].lstrip()
            wa, wb = W(a, u), W(b, u)
            if max(wa, wb) > maxw:
                continue
            cost = abs(wa - wb)
            if a[-1:] in PUNCT_BREAK and min(wa, wb) >= PUNCT_RATIO * max(wa, wb):
                cost -= maxw
            if best is None or cost < best[0]:
                best = (cost, a, b, wa, wb)
        return best and {"lines": [best[1], best[2]], "u": u, "ws": [best[3], best[4]], "how": "balance"}

    # 每一级字号先试完「一行 → 断成两行」再降字号（复审 r3 P1：没有手工断点的短句以前先被压成最小字号一行，短句反而更小）。
    # 有手工断点的句子在这一级只按断点断；断点在所有字号都放不下才轮到按宽度平衡
    for u in sizes:
        if W(s, u) <= maxw:
            return {"lines": [s], "u": u, "ws": [W(s, u)], "how": "one"}
        if mark:
            a, b = s[:mark].rstrip(), s[mark:].lstrip()
            if max(W(a, u), W(b, u)) <= maxw:
                return {"lines": [a, b], "u": u, "ws": [W(a, u), W(b, u)], "how": "mark"}
        else:
            got = balance(u)
            if got:
                return got
    for u in sizes if mark else ():
        got = balance(u)
        if got:
            return got
    u = sizes[-1]
    lines = _safe_lines(ty, s, u, maxw, weight)
    return {"lines": lines, "u": u, "ws": [W(x, u) for x in lines], "how": "cut"}


# ---------------------------------------------------------------- 负局一句话让开织唛（名人堂胶囊）
# 铂金及以上的负局卡：织唛缝在信息条那条中线上（cv.meta_cy = 字标基线那一档），正好在一句话那一块的右下；r13 的一句话按整条宽排，
# 长句的行尾压在胶囊下面（UI 评审 report-gif-impl-fidelity：「Sworn Bond」盖住 "ga(ve)" 和 "you."，英文最坏卡句点离胶囊 0–5 px）。
# 规则：一句话的墨迹离胶囊（含下沿 1u 的影）≥ CAP_CLEAR_PX 导出 px；版面排不下就先换竖向位置（居中 → 顶齐 → 底齐；
# 顶齐 = 第一行墨迹顶离「全队」那一行 ROAST_TOP_PX），
# 再多折一行（断点规矩同 text_fit_lines：句子池的手工断点留着，另一处按 _ok_split 找），都不行才降一档字号。胶囊不动、刊头不加高。
CAP_CLEAR_PX = 8                       # 规格：离胶囊 ≥ 8 导出 px（≈ 2.7u）
CAP_CLEAR_PAD = 3                      # 排版按画布墨迹量；导出缩一半（LANCZOS，支撑 3 导出 px）墨边最多外扩 3 导出 px，多留 3 px
CAP_SHADOW = 1.0                       # 织唛下沿的影（report_skin.TAG["shadow"][0]，1u）也算胶囊
ROAST_LINES_MAX = 3
ROAST_TOP_PX = 13                      # 换了位置的一句话：第一行墨迹顶离织唛「全队」那一行（top）≥ 13 导出 px（≈ 4.3u）。
#   r13 原排法（竖向居中）池里最近 4.26u；动效（report_motion）量静态余量要「外扩 2.5 px 后离别的墨迹 ≥ 9 px」= 11.5 px，再留 1.5 px


def cap_keep(cv, F, x1) -> tuple | None:
    """这张卡的织唛外框放大安全距（u）：(x0, y0, x1, y1)；没有织唛（非铂金 / 钻石名牌）→ None。
    织唛在 frame 里才画（report_skin._tag：右缘 = 卡右边距 x1，中线 = cv.meta_cy），这里按同一套尺寸先算出来。"""
    if not F.get("fam") or F.get("dia"):
        return None
    bx0, by0, bx1, by1 = RS.tag_box(cv, F["fam"], x1, None)
    c = (CAP_CLEAR_PX + CAP_CLEAR_PAD) / C.SCALE
    return (bx0 - c, by0 - c, bx1 + c, by1 + CAP_SHADOW + c)


def _ink_box(ty, s: str, u: float, weight: int = 500) -> tuple:
    """这一行的墨迹框（u，相对左端 x0 和墨迹中线 cy；画法同 _Type.draw）：(左, 上, 右, 下)，按字形的栅格框（getbbox）量，外扩 1 画布 px。"""
    k = ty.k
    px = 0.0
    base = u * C.REPORT_FONTS["ink"]["sans"] * k
    l_ = t_ = r_ = b_ = None
    for f, t, _r in ty.runs(s, u, weight=weight):
        bb = f.getbbox(t, anchor="ls")
        if bb[2] > bb[0]:
            l_ = px + bb[0] if l_ is None else min(l_, px + bb[0])
            r_ = px + bb[2] if r_ is None else max(r_, px + bb[2])
            t_ = bb[1] if t_ is None else min(t_, bb[1])
            b_ = bb[3] if b_ is None else max(b_, bb[3])
        px += f.getlength(t)
    if l_ is None:
        return (0.0, 0.0, 0.0, 0.0)
    return ((l_ - 1) / k, (t_ + base - 1) / k, (r_ + 1) / k, (b_ + base + 1) / k)


def _ink_hits(ty, x0, cy, s, u, keep, weight=500, box=None) -> bool:
    """这一行（左对齐 x0、墨迹中线 cy，画法同 cv.text）有没有墨迹落进 keep（u）。先按字形框粗判，框碰到了才真画一遍量。"""
    kx0, ky0, kx1, ky1 = keep
    l_, t_, r_, b_ = box or _ink_box(ty, s, u, weight)
    if cy + b_ <= ky0 or cy + t_ >= ky1 or x0 + r_ <= kx0 or x0 + l_ >= kx1:
        return False
    k = ty.k
    ox, oy = math.floor(kx0 * k) / k, math.floor(ky0 * k) / k      # 整画布 px 平移：和画在卡上的栅格逐位相同
    m = Image.new("L", (max(1, math.ceil((kx1 - ox) * k)), max(1, math.ceil((ky1 - oy) * k))), 0)
    ty.draw(ImageDraw.Draw(m), x0 - ox, cy - oy, s, u, 255, weight=weight)
    return m.getbbox() is not None


def _splits(s: str, n: int, mark):
    """s 断成 n 行的所有合规矩的断法（每一处都过 _ok_split；有手工断点时它必须是其中一处）。"""
    if n == 1:
        yield [s]
        return
    for i in range(1, len(s)):
        if not _ok_split(s, i):
            continue
        a, b = s[:i].rstrip(), s[i:].lstrip()
        rest_mark = None
        if mark is not None and i != mark:
            if mark < i or n == 2:
                continue
            rest_mark = mark - (len(s) - len(b))
            if rest_mark <= 0 or rest_mark >= len(b):
                continue
        for tail in _splits(b, n - 1, rest_mark):
            yield [a] + tail


def roast_fit_clear(ty, s: str, x0: float, x1: float, top: float, bottom: float, lang: str, sizes, keep,
                    weight: int = 500) -> dict | None:
    """一句话在 [x0, x1] × [top, bottom] 里排，墨迹不进 keep。返回 {"lines", "u", "cys", "how", "anchor"}；排不下 → None。
    顺序：字号从大到小；每一档先少折行（1 → 2 → 3 行），每种行数先试竖向居中（r13 原排法）、再顶齐、再底齐；
    同一种摆法里断法按「各行占可用宽度的比例尽量一样」排（标点后断、两边不太悬殊的优先，同 text_fit_lines）。
    有手工断点：先只用带它的断法，所有字号都不行再放开（同 text_fit_lines）。"""
    s = " ".join(str(s or "").split())
    memo: dict = {}

    def W(t, u):
        kk = (t, u)
        if kk not in memo:
            memo[kk] = ty.width(t, u, weight=weight)
        return memo[kk]
    boxes: dict = {}

    def box(t, u):
        kk = (t, u)
        if kk not in boxes:
            boxes[kk] = _ink_box(ty, t, u, weight)
        return boxes[kk]
    hits: dict = {}

    def hit(t, cy, u):
        kk = (t, cy, u)
        if kk not in hits:
            hits[kk] = _ink_hits(ty, x0, cy, t, u, keep, weight, box(t, u))
        return hits[kk]

    def cap(t, cy, u):
        """这一行在 cy 上可用的宽：墨迹的上下碰到 keep 那几行 → 只到 keep 左边；否则整条宽。"""
        _l, t_, _r, b_ = box(t, u)
        return full if (cy + b_ <= keep[1] or cy + t_ >= keep[3]) else narrow

    def room(t, cy, u):
        """放得下：排版宽 ≤ 整条宽；碰到 keep 那几行的，墨迹右缘还要在 keep 左边。"""
        return W(t, u) <= full and (cap(t, cy, u) == full or x0 + box(t, u)[2] <= keep[0])
    mark = None
    try:
        from . import roast
        mark = roast.team_break(s)
    except Exception:
        log.warning("句子池断点表读不到，按宽度平衡断行", exc_info=True)
    full = x1 - x0
    narrow = keep[0] - x0
    gap = ROAST_TOP_PX / C.SCALE
    for marks in ((mark, None) if mark else (None,)):
        for u in sizes:
            lh = round(u * 1.14, 1)
            for n in range(1, ROAST_LINES_MAX + 1):
                span = (n - 1) * lh
                if span + u * 1.1 > bottom - top:
                    break
                mid = (top + bottom) / 2 - span / 2
                for anchor in ("mid", "top", "bottom"):
                    best = []
                    for lines in _splits(s, n, marks if n > 1 else None):
                        if anchor == "mid":
                            c0 = mid
                        elif anchor == "top":                 # 第一行的墨迹顶正好在 top + ROAST_TOP_PX
                            c0 = top + gap - box(lines[0], u)[1]
                        else:
                            c0 = bottom - u * .55 - span
                        cys = [c0 + i * lh for i in range(n)]
                        if cys[0] - u * .55 < top - 1e-6 or cys[-1] + u * .55 > bottom + 1e-6:
                            continue
                        if cys[0] + box(lines[0], u)[1] < top + gap - 1e-6:
                            continue
                        if anchor != "mid" and abs(c0 - mid) < 1e-6:
                            continue
                        if not all(room(t, cy, u) for t, cy in zip(lines, cys)):
                            continue
                        ws = [W(t, u) for t in lines]
                        r = [min(1.0, w / max(1.0, cap(t, cy, u))) for t, w, cy in zip(lines, ws, cys)]
                        cost = max(r) - min(r)
                        for a, wa, wb in zip(lines, ws, ws[1:]):
                            if a[-1:] in PUNCT_BREAK and min(wa, wb) >= PUNCT_RATIO * max(wa, wb):
                                cost -= 1.0
                        best.append((cost, lines, cys))
                    best.sort(key=lambda t: t[0])
                    for _cost, lines, cys in best:
                        if not any(hit(t, cy, u) for t, cy in zip(lines, cys)):
                            how = "one" if n == 1 else ("mark" if marks else "balance") + ("3" if n == 3 else "")
                            return {"lines": lines, "u": u, "cys": cys, "how": how, "anchor": anchor,
                                    "ws": [W(t, u) for t in lines]}
    return None


# ---------------------------------------------------------------- 皮肤对象（charts 只认 layout / ground / frame / fallback）
class FlagSkin:
    """D「拼旗」：版式 + 底布。inner = 本来要挂的名人堂皮肤（report_skin.Skin，铂金及以上第一名；None = 默认卡 / 黑铁）。
    铂金及以上：舞台布换家族布 + 家族布纹 + 织唛 + 冷银细边、第 1 名衬布换家族色（台阶靠面积，不靠多加零件）。"""
    layout = "flag"

    def __init__(self, inner=None, palette: str | None = "r8", best: str = "A", mark: str = "game", tweak: str = "r13"):
        # 默认 = 线上定稿 r13（report_skin.FLAG_ARGS）；r5–r12 的设计稿变体要把四个参数都写明（palette=None → 藏青）
        self.inner = inner
        self.tweak = tweak if tweak in TWEAKS and mark == "game" else ""   # [r9] 单项变体（只配 r8 的 game 画法）
        self.mark = mark if mark in MARK_STYLES else "flat"     # [r7] live-a = flat（平面金）/ live-b = bevel（线上斜面金字）
        self.tier = getattr(inner, "tier", None)
        self.tid = "flag:" + (getattr(inner, "tid", None) or "default")
        self.palette = palette if palette in PALETTES else "navy"
        self.P = PALETTES[self.palette]
        self.best = best if best in BEST_DIM else "A"          # [r6]「本队该维最高」A = 金 / B = 骨白加粗（只对有 charts 主题的色板）

    @property
    def theme(self):
        """charts 要一起换色的色板 → 主题名（render_card 整张卡套用，ContextVar，线程安全）；藏青 = None（charts 默认）。"""
        if not self.P.get("charts"):
            return None
        return "flag-" + self.palette + ("-nogold" if self.best == "B" else "")

    @property
    def fam(self):
        return getattr(self.inner, "tid", None) if self.tier in ("T2", "T1", "T0") else None

    def whole(self) -> bool:
        if not self.diamond:
            return False
        from . import report_diamond
        return report_diamond.enabled() and report_diamond.whole_card(self.inner.tid)

    @property
    def diamond(self):
        return bool(getattr(self.inner, "diamond", False))

    def fallback(self):
        """出错退一级：钻石 → 拼旗 + 同一称号的铂金画法；其余 → 原来的版式 + 原来的皮肤（铂金照旧挂；默认卡 = None）。"""
        if self.whole():
            return self.inner                               # 宗师：整张卡自己画，拼旗不接管
        fb = self.inner.fallback() if self.inner is not None and self.diamond else None
        return FlagSkin(fb, self.palette, self.best, self.mark, self.tweak) if fb is not None else self.inner

    def ground(self, cv, rows, head):          # 版式自己铺底（card() 里调），charts 不再调这一层的 ground
        return None

    def frame(self, cv, w, h, cut):
        frame(cv, w, h, cut)


# ---------------------------------------------------------------- 版式
def card(rows, head, lang, curve, skin, dims=False, team=False, mark=True):
    """D 版式的整卡（返回 (cv, w, h, cut)，同 charts._card_wide）；不适用 / 出错 / 超高 → None（charts 按原版式重画）。
    超高时先去掉短评按拼旗再排一次（和 render_card 的去短评重画一样），还超高才退回原版式。"""
    if not (dims and team and mark) or head.get("profile") == "arena" or (skin is not None and skin.whole()):
        return None                                            # 斗魂 / 本机小窗 / 竖版：不换版式
    try:
        for _ in range(2):
            got = _card(rows, head, lang, curve, skin)
            if got == "compact":
                got = _card(rows, head, lang, curve, skin, compact=True)
            if got == "tall" and any(str(r.get("comment") or "").strip() for r in rows):
                log.info("拼旗版式超过高度上限，去掉短评再排一次")   # 同 charts.render_card 的去短评重画：先丢短评，不先丢版式
                rows = C._no_comments(rows)
                continue
            break
        return got if isinstance(got, tuple) else None
    except Exception:
        log.warning("拼旗版式出错，按原来的版式重画", exc_info=True)
        return None


def _card(rows, head, lang, curve, skin, compact=False):
    w = C.S["wide"]
    d = C.dims_cfg(rows, head, lang)
    if not d:
        return None
    mine = [r for r in rows if r["mine"]]
    hero = next((r for r in rows if r["scored"]), None) or (mine[0] if mine else None)   # 没人计分：本队第一行当通栏（名次 / 分数写「–」）
    if hero is None or not mine:
        return None
    lose = RS.lost(head)
    fam = skin.fam if skin is not None else None
    cv = C._Cv(C.WIDE_W, d["max_h"] + 120, "surface3")
    cv.lang, cv.head, cv.team = lang, head, True
    cv.dims, cv.has_mark = True, True
    cv.row_slots, cv.team_rows = [], rows
    cv.compact = cv.no_grow = False
    cv.skin_used = skin
    cv.gif_tiers = GIF_TIERS
    P = getattr(skin, "P", None) or PALETTE
    cv.flag = F = {"lose": lose, "fam": fam, "rows": [], "P": P}
    # 钻石（真实的钻石层，report_diamond）：主角行换成称号自己的主角行（D2），版式退成「全部行在左栏」；刊头让出 8u
    inner = getattr(skin, "inner", None)
    dia = bool(inner is not None and getattr(inner, "diamond", False) and inner.is_diamond(cv))
    F["dia"] = dia
    game = getattr(skin, "mark", "flat") == "game"             # [r8] 情绪色横幅 + 游戏感标题字 + 去装饰
    F["game"] = game
    F["tweak"] = getattr(skin, "tweak", "") if game else ""     # [r9] r9a / r9b / r9c：相对 r8 只改一处
    H = (R8["H"] if game and not dia else MAST_H) - (DIA_GIVE if dia else 0)     # 钻石卡高紧：横幅不加高
    F["H"] = H
    F["hero_grow"] = hero_grow(F, hero, lang, cv.ty)            # 有称号 + 两行短评：通栏往上长 6u（横幅里的字不动）
    if dia:                                                    # 钻石层读这张画布的页眉高 / 名牌位置（report_skin.head_h、
        cv.head_h = H                                          # report_diamond.plaque_box），不改全局：线上 4 线程同时出图
        cv.plaque_at = (w["margin"][0], 5.0)                   # 名牌挂在舞台布左上（字标上方），信息条不让位
    ty = cv.ty
    xs, sm = w["xs"], w["sm"]
    xl, xr = w["margin"]

    # ---- 底：旗底（--bg）
    cv.rect(0, 0, cv.w, cv.h, P["ground"])
    cv.face = P["ground"]
    reserve = 0.0
    if dia:                                                    # 钻石的底色 / 雷达底 / 名牌宽（report_diamond.ground，页眉高 = H）
        from . import report_diamond
        report_diamond.ground(cv, inner.tid, lose)          # 返回的名牌宽不用：名牌在舞台布上，信息条不让位
        cv.skin = {"lose": lose, "band": RS.cloth_colors(inner.tid, lose)["band"], "diamond": True}
        F["base"] = tuple(cv.face)

    # ---- 刊头：结果字标量宽 → 舞台布 → 字标 → 标题块（有全队一句话：织唛 + 这一句 + 信息条；没有：局面信息）
    word = C._result_word(head, lang)
    F["mark_face"] = _mark_face(P, lose, fam, head)
    mu = (R8["mark_u"][lang] if game else MARK_U[lang]) * (DIA_MARK if dia else 1.0)   # 钻石：名牌挂在字标上方，字标小一档
    if game and lose and str(head.get("roast") or "").strip():
        mu *= R8["lose_mark"]                                  # [r8] 有一句话时负局字标让位（一句话是输局的标题）
    if getattr(skin, "mark", "flat") == "bevel":
        mu *= MARK_BEVEL                                       # [r7] live-b：线上斜面字带描边 + 外发光，视觉上比平面字大一圈
    xk = xl + 10
    max_mark_w = (R8["mark_max_w"] if game else MARK_MAX_W)[lang]
    lay = None
    for _ in range(6):
        if head.get("result") not in ("win", "lose"):
            lay = None
        elif game:
            lay = _mark_game(word, round(mu * cv.k), lose, lang, _tw(F, "r10p"))
        elif getattr(skin, "mark", "flat") == "bevel":
            lay = _mark_bevel(word, round(mu * cv.k), lose)
        else:
            lay = _mark(word, round(mu * cv.k), lose, F["mark_face"])
        mw = (lay["ink"][2] - lay["ink"][0]) / cv.k if lay else ty.width(word, mu, "display", ls=1)
        if mw <= max_mark_w:
            break
        mu = max(24.0, mu * max_mark_w / mw * .98)
    F["mark_u"] = mu
    if game:                                                   # [r8] 整幅横幅（胜 = 亮金 / 负 = 炭灰），不斜切、不织纹、没有包边 / 毛边
        xb = xt = max(150.0, xk + mw + 14, (RD_plaque_w(cv, inner.tid) + 22) if dia else 0)
        F["stage"] = (xt, xb)
        F["banner_h"] = H + (R10["over"] if _tw(F, "r10") else 0)      # 动效重画横幅那一条要同一个高（report_motion）
        band = _banner(cv, F["banner_h"], lose, P)
        F["band"] = band
    else:
        xb = max(196.0, xk + mw + 34, (RD_plaque_w(cv, inner.tid) + 22) if dia else 0)                  # 舞台布下沿右端
        xt = xb + 24                                   # 上沿右端（「/」斜切）
        F["stage"] = (xt, xb)
        # [r4] 胜负靠结构 + 明度（PM r3 第 1 条；不靠色相，换色板也成立）：
        # 胜 = 亮一档的布 + 下沿和斜切边「收口」（包边 + 实线明线 + 角上打结）；负 = 暗一档的布、单层没收口（没有布厚）+ 毛边 + 没缝完的疏缝
        if fam:
            cc = RS.cloth_colors(fam, lose)
            band = mix(cc["band"], P["ground"], .30) if lose else mix(cc["band"], P["lace"], .14)
        else:
            band = P["stage_lose" if lose else "stage_win"]
        lo = mix(band, P["ledge"], .65)
        F["band"] = band
        if not lose:
            cv.poly([(0, 0), (xt + 3, 0), (xb + 3, H + 3), (0, H + 3)], fill=lo)            # 布厚（右、下各 3u）
        cv.poly([(0, 0), (xt, 0), (xb, H), (0, H)], fill=band)
        if not dia:                                         # 钻石：布纹由 report_diamond.canvas 织（RS._weave）
            _stage_weave(cv, xt, xb, H, band, fam, lose, P)
        if lose:
            _fray(cv, xt, xb, H, band, P)
        else:
            _hem(cv, xt, xb, H, band, P)
    cv.face = band
    mark_cy = H / 2 + 1.0
    if lay:                                            # 左对齐 xk、墨迹垂直中心 mark_cy
        l_, t_, r_, b_ = lay["ink"]
        if dia:                                        # 钻石：墨迹顶在名牌底下 6u，墨迹底不低于舞台下沿上方 8u
            from . import report_diamond
            top = 5.0 + report_diamond.PLAQUE["h"] + 6.0
            mark_cy = min(top + (b_ - t_) / cv.k / 2, H - 8 - (b_ - t_) / cv.k / 2)
        pos = (max(0, round(xk * cv.k) - l_), max(0, round(mark_cy * cv.k - (t_ + b_) / 2)))
        seat = _r13_seat(F)
        if _tw(F, "r10") or seat:                              # [r10] 第 1 名通栏压进横幅：字标（含描边和厚度）整块留在通栏上方 6u
            bb = lay["img"].split()[3].getbbox()               # [r13] 字标墨迹底边留在金框外沿上边之上 3u
            if bb:
                floor = (H + HERO_GAP - F["hero_grow"] - seat - R13["mark_gap"]) if seat else (H - R10["mark_gap"])
                need = (pos[1] + bb[3]) / cv.k - floor
                room = (pos[1] + bb[1]) / cv.k - R10["mark_top"]
                up = max(0.0, min(need, room))
                pos = (pos[0], round(pos[1] - up * cv.k))
                F["mark_box"] = tuple(round((v + pos[i % 2]) / cv.k, 2) for i, v in enumerate(bb))
        cv.img.alpha_composite(lay["img"], pos)
        cv.mark = dict(lay, pos=pos, lose=lose)
        ww = (r_ - l_) / cv.k
        base_y = (pos[1] + lay["base"]) / cv.k                      # 字标基线
    else:
        ww = C._result_mark(cv, xk, mark_cy, head, lang, mu)
        base_y = mark_cy + mu * C.REPORT_FONTS["ink"]["display"]
    cv.mark_span = (xk, xk + ww)
    F["base_y"] = base_y
    by = base_y - xs * C.REPORT_FONTS["ink"]["num"]                 # 信息条（13u 数字字体）的中线：基线和字标基线对齐
    F["by"] = by
    cv.face = F.get("base") or P["ground"]
    cv.meta_cy = by
    # 名人堂铂金及以上：织唛缝在信息条右边（同一中线）；钻石：称号名牌（report_diamond.plaque，挂在舞台布上）
    if fam and not dia:
        cv.skin = {"lose": lose, "band": band}
        reserve = RS._tag_size(cv, fam, None)[0] + RS.TAG["gap"]
    xm = xr - reserve
    left = xt + 16
    if game:                                                   # [r8] 标题块写在横幅上：面色 = 横幅，一句话字号大一档
        left = xb + 12
        cv.face = band
        F["ink"] = _banner_ink(lose, _tw(F, "u1b"))
        F["cap_keep"] = cap_keep(cv, F, xr) if lose else None      # 负局一句话让开织唛（胶囊在信息条中线上，压在一句话那一块里）
        F["slot_args"] = (left, xm, xr, by, base_y)            # 动效重画横幅那一条时原样再调一次 _slot（report_motion）
        _slot(cv, head, lang, left, xm, xr, by, base_y, F, R8["roast_u"])
        if not lose and _tw(F, "u1b") and (F.get("slot") or {}).get("kind") == "match":   # [u1b] 金细线：比分大字下面一道，到卡右边距
            dy, lw = R11["u1b_under"]
            ux1 = C.WIDE_W - 8                                 # 右端 = 第 1 名通栏 / 右栏垫布的右缘（同一条网格线）
            cv.rect(F["slot"]["x0"], base_y + dy, ux1, base_y + dy + lw, R11["u1b_rule"])
            F["u1b_under"] = (F["slot"]["x0"], base_y + dy, ux1, base_y + dy + lw)
        cv.face = F.get("base") or P["ground"]
        _r8_hooks(cv, rows, mine)
    else:
        _slot(cv, head, lang, left, xm, xr, by, base_y, F)
    if dia:
        return _body_dia(cv, rows, head, lang, curve, d, F, H, compact)

    # ---- 第 1 名布片
    y_h = H + (0 if _tw(F, "r10") else HERO_GAP)                  # [r10] 通栏上沿 = 横幅原来的下沿，横幅再往下铺 12u 托住它
    F["hero"] = (8, y_h - F["hero_grow"], C.WIDE_W - 8, y_h + HERO_H)   # 加高的那一种往上长（下沿不动）
    _hero(cv, hero, rows, d, lang, F, head)

    # ---- 第 2–n 名布带（左栏）
    cap = {"lose": lose} if any(r.get("fame") for r in rows) else None
    y0 = y_h + HERO_H + (R8_ROW_GAP + w["row_gap"] - 1 if _tw(F, "u3") else ROWS_GAP)   # [u3] 第 1 名和第 2 名之间 = 行距
    rest = [r for r in rows if r is not hero]
    col_r, cl = w["rank_col"][1], w["curve_col"][0]
    g = dict(C._geo_wide(xl, col_r, False), capsule=cap, dims=d, roles=C.ROLE_ABBR[lang], cap_gap=C.CAP_GAP_DIMS, strip=None)
    # [r5] 称号列 87u → 97u（BUGS #3：「Damage Leader in Victory」等 3 个英文称号两行要 87.3–94.3u，默认几何差 0.3–7u 就截断）：
    # 称号列左移 10u（同第 1 名的 150），名字栏右界 146 → 142（名字本来就按宽截断）
    g.update(title_x=ROW_TITLE_X, name_r=ROW_NAME_R, gap_add=(R8_ROW_GAP if game else ROW_LEDGE + .5))
    cv.bar_style = {"scored": None if game else BACKSTITCH, "unscored": BASTE, "w": 2}   # [r8] 评分线 = 实线（去掉虚线下划线）
    cv.row_ground = _row_ground
    n_all = max((r.get("n_all") or 0) for r in rows) or 10
    ink_y = C._rows_rift(cv, rest, y0, g, lang, n_all) if rest else y0
    cv.row_ground = None
    F["rows_y"] = (y0, ink_y)
    if _tw(F, "t3") and F.get("tied"):                        # [t3] 并列：左边距里一道细括号连起同名次的行
        _t3_brackets(cv, F)
    # ---- 右栏
    arena = False
    c = C.curve_view(curve) if not arena else None
    tx = C._tx(lang, True)
    cv.face = P["ground"]
    cv.radar_under = _radar_under
    xr0 = xr
    u2fix = _tw(F, "u2fix")
    if _tw(F, "r10") or _tw(F, "u2") or u2fix:                 # [r10] 右栏 = 一整块垫布（和布带同色、同一套受光线），曲线和雷达都在上面
        px0 = max(r_[2] for r_ in F["rows"]) + R9C["gutter"] if F["rows"] else cl - R10["pad"]
        F["panel"] = [px0, y0 - 1, F["hero"][2], cv.h]
        cv.rect(px0, y0 - 1, F["hero"][2], cv.h, P["strip"])
        if _tw(F, "r10"):                                      # [u2] 只要「一整块」，不带 r10 的受光线
            _lit(cv, px0, y0 - 1, F["hero"][2], P["strip"], P)
        cv.face = P["strip"]
        if not u2fix:                                          # [u2fix] 曲线 / 雷达的左右边界照 r11（u2 收了 13u，右栏变窄、图例变短）
            cl, xr = px0 + R10["pad"], F["hero"][2] - R10["pad"]
    if c:
        curve_h = 210
        ybot = y0 + curve_h
        y_us = y0 + 27
        y_axis = ybot - 9
        y_them = y_axis - 21
        cv.text(cl, y0 + 7, tx["curve_seam"], xs, cv.c("muted"), "num")
        pg = {"xs": xs, "sm": sm, "x_gut": cl + 26, "x0": cl + 32, "x_right": xr, "y_us": y_us, "y0": y_us + 17,
              "y1": y_them - 17, "y_them": y_them, "y_axis": y_axis, "needle": w["needle"], "end_gap": 6, "tick": 6,
              "lw": (2.4, 2), "short_ev": lang != "zh", "unit_x": None, "lane_gap": 6, "team": True}
        if not F.get("game"):                                  # [r8] 卷尺去掉（时间轴照 charts 默认画）
            _tape(cv, c, pg)
        C._plot(cv, c, pg, lang)
        ry = ybot + d["radar_gap"]
        if _tw(F, "r9c"):                                      # [r9c] 雷达垫布的上沿落在某条布带的上沿上：雷达块整体挪到那一格
            ry = _r9c_snap(F, ry)
        rb = C._team_radar(cv, mine, d["axes"], lang, cl, xr, ry)
        right = rb
    else:
        yy = C._team_radar(cv, mine, d["axes"], lang, cl, xr, y0 + 7)
        right = C._best_list(cv, mine, d["axes"], lang, cl, xr, yy + 30)
    cv.radar_under = None
    cv.col_ink = {"left": ink_y, "right": right}
    if F.get("panel"):                                         # [r10] 垫布下沿 = 最后一条布带下沿（右栏更长就包住右栏，留 7u）
        bot = max([r_[3] for r_ in F["rows"]] + [right + R10["foot"]])
        if u2fix:                                              # [u2fix] 卡高照 r11 算（不为垫布加高）：垫布下沿离卡底至少 4u
            bot = min(bot, math.ceil(max(ink_y, right) + 12) - R12["foot_min"])
        F["panel"][3] = bot
        cv.rect(F["panel"][0], bot, F["panel"][2], cv.h, P["ground"])
        F["panel"] = tuple(F["panel"])
        if not u2fix:
            ink_y = max(ink_y, bot - 1)
    xr = xr0
    if _tw(F, "u2") or u2fix:                                  # [u2] 垫布只是右栏的面：卡外圈描边照 r11 按旗底配色（r10 不动，保持可复现）
        cv.face = P["ground"]
    h = math.ceil(max(ink_y, right) + 12)
    if h > d["max_h"]:
        log.info("拼旗版式 %du 超过上限 %du", h, d["max_h"])
        return "tall"                                          # card：有短评先去掉短评再排，还超高才按原来的版式重画
    return cv, C.WIDE_W, h, 6


R9C = {"pad_top": 12.0, "snap": 6.0, "gutter": 8.0, "note_pad": 4.0, "note_reach": 24.0}
#   [r9c] 垫布上沿 = 标题中线 + 12u（同 r8）；只在 ±6u 以内找得到布带上沿时才挪；左缘 = 布带右缘 + 8u（= 卡边距 8u）；
#   右缘 = 第 1 名通栏右缘；下缘 = 最后一条布带的下缘（「金色 = 本队该维最高」收进垫布，底下至少留 4u）


def _r9c_snap(F, ry):
    top = ry + R9C["pad_top"]
    cand = [r[1] for r in F.get("rows") or ()]
    best = min(cand, key=lambda t: abs(t - top), default=None)
    if best is None or abs(best - top) > R9C["snap"]:
        return ry
    return ry + (best - top)


def _r9c_box(F, x0, x1, y0, y1, note_y, u):
    """[r9c] 垫布对齐卡片网格（直角，没有斜切）；对不上就退回 r8 的位置（仍去掉斜切）。"""
    strips = F.get("rows") or ()
    hero = F.get("hero")
    if strips:
        x0 = max(r[2] for r in strips) + R9C["gutter"]
        bot = max(r[3] for r in strips)
        if note_y + u / 2 + R9C["note_pad"] <= bot <= note_y + u / 2 + R9C["note_reach"]:   # 雷达块是这一栏最后一块才往下接
            y1 = bot
    if hero:
        x1 = hero[2]
    return x0, x1, y0, y1


def _t3_brackets(cv, F):
    """[t3] 并列：左边距（卡边 → 布带左缘 8u）里一道细竖线，连起同名次的各行；每行一根短横线指到名次那一格的中线。
    颜色 = 名次字色（第 1 名金 / 其余 text2）往旗底退 12%：看得见，但不抢名次数字。"""
    P = F["P"]
    marks = []
    hero = F.get("hero")
    if hero and F.get("hero_rank") is not None:
        marks.append((F["hero_rank"], hero[1] + F["hero_y"]["name"] + 4, hero[0]))
    marks += [(rk, cy, 8) for rk, cy in F.get("row_rank", ()) if rk is not None]
    xa, lw = R11["brk_x"], R11["brk_w"]
    F["brackets"] = []
    for rk in F["tied"]:
        ys = sorted((cy, xe) for r_, cy, xe in marks if r_ == rk)
        if len(ys) < 2:
            continue
        col = mix(cv.c("gold") if rk == 1 else cv.c("text2"), P["ground"], R11["brk_t"])
        cv.rect(xa, ys[0][0] - lw / 2, xa + lw, ys[-1][0] + lw / 2, col)
        for cy, xe in ys:
            cv.rect(xa, cy - lw / 2, xe, cy + lw / 2, col)
        F["brackets"].append((rk, xa, ys[0][0], ys[-1][0]))


R8_ROW_GAP = 1.0          # [r8] 布带之间的行距加量（r7 = 布厚 2u + .5；r8 没有布厚）


def _lit(cv, x0, y0, x1, face, P, col=None, w=1.0):
    """[r10] 面的上沿受光线（横幅上沿那道受光的同一套光）。"""
    cv.rect(x0, y0, x1, y0 + w, col or mix(face, P["glint"], R10["lit"]))


def _banner(cv, H, lose, P, sweep=None):
    """[r8] 整幅横幅：三段平涂（胜 = 亮金，负 = 炭灰）+（胜）一道斜向亮带 + 下沿 2u 暗线。返回布面色（cv.face 用）。
    sweep = (dx u, alpha)：只给动效用（report_motion 重画横幅那一条）：静态亮带画完以后再画一道同形状的扫光亮带，平移 dx u、
    不透明度 alpha。None（静态卡）= 原样，一个像素不变。"""
    k = cv.k
    W_, Hp = math.ceil(cv.w * k), math.ceil(H * k)
    g = Image.new("RGBA", (W_, Hp))
    T = R9A if (lose and _tw(cv.flag, "r9a")) else R8          # [r9a] 负局横幅 = 卡身同色相的暗藏青
    u1b = not lose and _tw(cv.flag, "u1b")                     # [u1b] 胜局横幅 = 暖调藏青，金只在字和细线上
    melt = _tw(cv.flag, "u1a") or _tw(cv.flag, "u1b")
    bands = R11["u1b_bands"] if u1b else T["lose_bands" if lose else "win_bands"]
    v1 = _tw(cv.flag, "v1")
    Hb = Hp
    if v1:                                                     # [v1] 横幅往下铺到第 1 名通栏上沿（盖住 8u 旗底缝）；负局没有底部暗档
        Hp = math.ceil((H + HERO_GAP - cv.flag.get("hero_grow", 0) - _r13_seat(cv.flag)) * k)   # [r13] 胜局有金框：横幅下沿 = 金框外沿上边（两者对接，不重叠）；通栏加高时跟着上沿
        g = Image.new("RGBA", (W_, Hp))
        v1_top = bands[-1][0] * H if lose else H - 2          # 改到的那一段从这里起（负：底部暗档上沿；胜：暗线上沿）
        if lose:
            bands = bands[:-1]
    for t, col in bands:
        ImageDraw.Draw(g).rectangle([0, round(t * Hb), W_, Hp], fill=col + (255,))
    if melt:                                                   # [u1] 横幅下沿融进卡身：最后 14u 起 smoothstep 渐变到旗底，一直铺到第 1 名通栏上沿
        g = _melt(g, bands[-1][1], P["ground"], H, k)
    if not lose and not u1b and not _tw(cv.flag, "r10p"):              # [r10p] 去掉横幅上的斜亮带
        col, a = R8["win_sheen"]
        sh = Image.new("L", (W_, Hp), 0)
        x0 = cv.w * .50
        ImageDraw.Draw(sh).polygon([((x0 + 30) * k, 0), ((x0 + 74) * k, 0), ((x0 + 44) * k, Hb), (x0 * k, Hb)], fill=a)
        if Hp > Hb:                                            # [v1] 亮带顺着同一条斜线接到加长的那 8u（原来那一块不重画）
            e = 30 * k * (Hp - Hb) / Hb
            ImageDraw.Draw(sh).polygon([((x0 + 44) * k, Hb), (x0 * k, Hb), (x0 * k - e, Hp), ((x0 + 44) * k - e, Hp)], fill=a)
        g.paste(col + (255,), (0, 0), sh)
        if sweep is not None:                                  # 动效：扫光亮带（同一条斜线，平移 sweep[0] u）
            x2, a2 = x0 + sweep[0], sweep[1]
            sh = Image.new("L", (W_, Hp), 0)
            ImageDraw.Draw(sh).polygon([((x2 + 30) * k, 0), ((x2 + 74) * k, 0), ((x2 + 44) * k, Hb), (x2 * k, Hb)], fill=a2)
            if Hp > Hb:
                e = 30 * k * (Hp - Hb) / Hb
                ImageDraw.Draw(sh).polygon([((x2 + 44) * k, Hb), (x2 * k, Hb), (x2 * k - e, Hp), ((x2 + 44) * k - e, Hp)], fill=a2)
            g.paste(col + (255,), (0, 0), sh)
    cv.img.paste(g, (0, 0))
    cv.d = ImageDraw.Draw(cv.img)
    if not _tw(cv.flag, "r10") and not melt and not v1:                 # [r10] 横幅下沿没有暗线：交界被第 1 名通栏压住；[u1] 融进卡身；[v1]
        cv.rect(0, H - 2, cv.w, H, T["lose_rule" if lose else "win_rule"])
    if u1b:                                                             # [u1b] 金细线：横幅上沿 2u
        cv.rect(0, 0, cv.w, R11["u1b_rule_w"], R11["u1b_rule"])
    cv.flag["banner"] = (0, 0, cv.w, H)
    if melt:
        cv.flag["melt"] = (H - R11["melt_up"], H + R11["melt_dn"])
    if v1:
        cv.flag["v1"] = (0, v1_top, cv.w, H + HERO_GAP - cv.flag.get("hero_grow", 0) - _r13_seat(cv.flag))   # 改到的那一段（u）
    if u1b:
        return R11["u1b_bands"][1][1]
    if T is R9A:
        return R9A["stage_lose"]
    return P["stage_lose" if lose else "stage_win"]


def banner_strip(cv, rows_px: int, sweep=None, mark_dx: int = 0, roast_to=None, plain: bool = False):
    """动效用（report_motion）：照静态卡的画法把横幅那一条（画布第 0 … rows_px 行，整宽）重画一遍，返回 RGBA 画布像素
    （alpha 取 cv.img 原来的，剪口照旧）。横幅以下的行原样是静态画布。
    sweep = (dx u, alpha)：多画一道扫光亮带（_banner），并在字标金面上盖同一道亮带（只盖金面，描边 / 厚度不冲淡）。
    mark_dx：结果字标整组右移多少画布 px（字距不变）。roast_to = 一张 L 图的 ImageDraw：全队一句话画到它上面（255），横幅上不画。
    plain = True：只画横幅底（不画字标、标题块）。画布上后画的东西（织唛、外框明线）不在这一条里：调用方从静态图贴回。"""
    import copy
    F = cv.flag
    src = cv.img.crop((0, 0, cv.img.width, rows_px))
    c2 = copy.copy(cv)
    c2.img = src.copy()
    c2.d = ImageDraw.Draw(c2.img)
    c2.flag = F2 = dict(F)
    _banner(c2, F["banner_h"], F["lose"], F["P"], sweep=sweep)
    if not plain:
        mk = getattr(cv, "mark", None)
        if mk:
            pos = (mk["pos"][0] + mark_dx, mk["pos"][1])
            c2.img.alpha_composite(mk["img"], pos)
            if sweep is not None:                              # 扫光亮带压在字标金面上（同 _banner 的形状，只到横幅原高）
                k = c2.k
                Hb = math.ceil(F["banner"][3] * k)
                x2 = cv.w * .50 + sweep[0]
                bm = Image.new("L", c2.img.size, 0)
                ImageDraw.Draw(bm).polygon([((x2 + 30) * k, 0), ((x2 + 74) * k, 0), ((x2 + 44) * k, Hb), (x2 * k, Hb)], fill=255)
                wa = Image.new("L", c2.img.size, 0)
                wa.paste(mk["mask"], pos)
                m = ImageChops.multiply(bm, wa).point(lambda v, a=sweep[1]: v * a // 255)
                c2.img.paste(R8["win_sheen"][0] + (255,), (0, 0), m)
                c2.d = ImageDraw.Draw(c2.img)
        c2.face = F["band"]
        if roast_to is not None:
            F2["roast_to"] = roast_to
        left, xm, xr, by, base_y = F["slot_args"]
        _slot(c2, cv.head, cv.lang, left, xm, xr, by, base_y, F2, R8["roast_u"])
    c2.img.putalpha(src.getchannel("A"))
    return c2.img


def _r13_seat(F) -> float:
    """[r13] v1 × v2a：胜局金框的外沿上边比通栏上沿高 3u（伸进 v1 铺满的那 8u）。横幅只铺到金框外沿上边，
    框和横幅对接；通栏两侧边距在这条线以下是旗底，框的四个外角都是直角、四边一样粗。其他情况 0（v1 原样）。"""
    return R12["frame"] if (F or {}).get("tweak") == "r13" and _tw(F, "v1") and _tw(F, "v2a") else 0.0


def _melt(g, top, ground, H, k):
    """[u1] 横幅底部渐变到旗底：从 H − melt_up 到 H + melt_dn（第 1 名通栏上沿）。返回加高后的横幅图。"""
    W_ = g.width
    y0, y1 = round((H - R11["melt_up"]) * k), round((H + R11["melt_dn"]) * k)
    out = Image.new("RGBA", (W_, y1))
    out.paste(g.crop((0, 0, W_, min(g.height, y1))), (0, 0))
    d = ImageDraw.Draw(out)
    for y in range(y0, y1):
        t = (y - y0 + .5) / (y1 - y0)
        t = t * t * (3 - 2 * t)
        d.line([(0, y), (W_, y)], fill=mix(top, ground, t) + (255,))
    return out


def _banner_ink(lose, u1b=False):
    if u1b and not lose:                                       # [u1b] 暖调藏青横幅上：比分大字金、小字骨白
        return dict(R11["u1b_ink"])
    if lose:
        return {"text": R8["lose_text"], "text2": R8["lose_text2"], "muted": R8["lose_muted"]}
    return {"text": R8["ink"], "text2": R8["ink"], "muted": R8["ink2"]}


def _r8_hooks(cv, rows, mine):
    """[r8] charts 的名次钩子：名次并列写成「=2」（行里和雷达图例同一个写法）。雷达不再只描前三 + 我：叠放以后每个人都看得见
    （charts.radar_order，George 12-30），r8 的 keep / 淡化已删掉。"""
    seen: dict = {}
    for r in rows:
        if r["scored"] and r.get("rank"):
            seen[r["rank"]] = seen.get(r["rank"], 0) + 1
    tied = {k for k, n in seen.items() if n > 1}
    cv.rank_label = lambda r: f"={r['rank']}" if r.get("rank") in tied else None
    if _tw(cv.flag, "t3"):                          # [t3] 名次只写数字；并列靠左边距里的细括号（_t3_brackets）
        cv.rank_label = lambda r: None
    if _tw(cv.flag, "v3") and tied:                 # [v3] 并列照写「=N」，等号自己画：更粗、对齐数字中线、和数字之间留空
        cv.rank_draw = lambda cv_, cx, cy, r, u, col: r.get("rank") in tied and _v3_rank(cv_, cx, cy, r, u, col)
    if _tw(cv.flag, "v3b") and tied:                # [v3b] 并列照写「=N」（同 r11 一笔不差），只把等号原地加粗
        cv.rank_draw = lambda cv_, cx, cy, r, u, col: r.get("rank") in tied and _v3b_rank(cv_, cx, cy, r, u, col)
    if _tw(cv.flag, "r9b") and tied:                # [r9b] 并列 = 数字上方一枚小字「并列 / TIE」；图例「并列2 / TIE 2」
        tag = R9B["tag"][cv.lang]
        cv.rank_label = lambda r: None
        cv.rank_draw = lambda cv_, cx, cy, r, u, col: r.get("rank") in tied and _r9b_rank(cv_, cx, cy, r, u, col, tag, hero=u > 24)
        cv.radar_rank_tag = {"tags": {i: tag for i, r in enumerate(mine) if r["scored"] and r.get("rank") in tied},
                             "u": R9B["legend_u"][cv.lang], "gap": R9B["legend_gap"][cv.lang],
                             "font": ("num", 600) if cv.lang == "en" else ("sans", 500)}      # 和行里的小字同一款
    cv.flag["tied"] = sorted(tied)


R9B = {"tag": {"zh": "并列", "en": "TIE"},
       "u": {"zh": 12.0, "en": 12.0},          # 小字字号（行里，12u = 名次列 24u 刚好放两个汉字）；第 1 名通栏 × hero
       "hero": 1.0,                            # 第 1 名通栏同一号小字（放大会顶到通栏上沿）
       "drop": .30,                            # 数字下移（× 数字字号）：给上方的小字让位
       "gap": 2.5,                             # 小字墨迹底 → 数字墨迹顶
       "legend_u": {"zh": 10.5, "en": 10.5}, "legend_gap": {"zh": .8, "en": 2.4}}   # 图例一格 36u：「并列2」和下一格留出 ≥ 6u


def _r9b_rank(cv, cx, cy, r, u, col, tag, hero=False):
    """[r9b] 并列名次：数字照原字号、略下移；正上方一枚小字「并列」（英文 TIE），同一个颜色。返回 True = 已画。"""
    lang = cv.lang
    tu = R9B["u"][lang] * (R9B["hero"] if hero else 1.0)
    dy = u * R9B["drop"]
    cv.text(cx, cy + dy, str(r["rank"]), u, col, "num", 600, "m")
    ink_top = cy + dy - u * C.REPORT_FONTS["ink"]["num"]          # 数字墨迹顶（数字字体的 cap 高）
    t_half = tu * (C.REPORT_FONTS["ink"]["num"] if lang == "en" else .44)
    font, wt = ("num", 600) if lang == "en" else ("sans", 500)
    cv.text(cx, ink_top - R9B["gap"] - t_half, tag, tu, col, font, wt, "m")
    cv.flag.setdefault("tie_tags", []).append((cx, cy, r["rank"]))
    return True


def _v3_rank(cv, cx, cy, r, u, col):
    """[v3] 并列名次「=N」：数字照 r11 的字号 / 字重 / 颜色；等号 = 两道斜杠（斜度跟数字字体的斜体走），
    两杠的中线 = 数字墨迹中线 cy（字体自带的「=」落在数学轴上，比数字中线低 0.1 个字号，杠也细）；整格宽度和「=N」一样、居中。"""
    E = R12["eq"]
    ds = str(r["rank"])
    dw = cv.ty.width(ds, u, "num", 600)
    bw, gap = u * E["w"], u * E["gap"]
    xl = cx - (bw + gap + dw) / 2
    cv.text(xl + bw + gap, cy, ds, u, col, "num", 600, "l")
    t, sep, sl = u * E["t"], u * E["sep"], E["slant"]
    bars = []
    for yc in (cy - (sep + t) / 2, cy + (sep + t) / 2):
        ya, yb = yc - t / 2, yc + t / 2
        pts = [(xl + sl * (cy - ya), ya), (xl + bw + sl * (cy - ya), ya), (xl + bw + sl * (cy - yb), yb), (xl + sl * (cy - yb), yb)]
        cv.poly(pts, fill=col)
        bars.append((round(xl - sl * t, 2), round(ya, 2), round(xl + bw + sl * t * 2, 2), round(yb, 2)))
    cv.flag.setdefault("v3_eq", []).append({"cx": cx, "cy": cy, "rank": r["rank"], "u": u, "bars": bars, "digit_x": xl + bw + gap})
    return True


def _v3b_rank(cv, cx, cy, r, u, col):
    """[v3b] 并列名次「=N」：先照 r11 原样写「=N」（同一个 cv.text 调用：位置、字距、颜色一样），再把等号那一个字形
    在同一个 x 上下各错开 1…sw 像素重写几遍（sw = R13["eq_bold"] × 字号）：两道杠各上下加厚 sw，中线不动；
    杠长、左端（离身份色条）、右端（离数字）都不变。不加空，也不挪位置。"""
    lab = f"={r['rank']}"
    cv.text(cx, cy, lab, u, col, "num", 600, "m")
    ty, k = cv.ty, cv.k
    w = ty.width(lab, u, "num", 600)
    px = (cx - w / 2) * k
    base = (cy + u * C.REPORT_FONTS["ink"]["num"]) * k
    f = ty.runs("=", u, "num", 600)[0][0]
    sw = max(1, round(u * R13["eq_bold"] * k))
    ink0 = f.getbbox("=", anchor="ls")
    for dy in range(-sw, sw + 1):                       # 只上下加厚：杠长、左端（离身份色条）、右端（离数字）都照 r11
        if dy:
            cv.d.text((px, base + dy), "=", font=f, fill=col, anchor="ls")
    box = tuple(round(v, 2) for v in ((px + ink0[0]) / k, (base + ink0[1] - sw) / k, (px + ink0[2]) / k, (base + ink0[3] + sw) / k))
    cv.flag.setdefault("v3b_eq", []).append({"cx": cx, "cy": cy, "rank": r["rank"], "u": u, "sw_u": sw / k,
                                             "ink_r11": tuple(round(v, 2) for v in ((px + ink0[0]) / k, (base + ink0[1]) / k, (px + ink0[2]) / k, (base + ink0[3]) / k)),
                                             "ink": box})
    return True


def RD_plaque_w(cv, tid):
    from . import report_diamond
    return report_diamond.plaque_size(cv, tid)[0]


def _body_dia(cv, rows, head, lang, curve, d, F, H, compact):
    """钻石：所有行在左栏（主角行 = 称号自己的版式，report_diamond.row_hero / row_under / row_deco），其余行照样是布带；
    右栏同 D（卷尺 + 布样垫雷达）。超高 → 主角行不加高（compact）再排一次；还超 → None（按原来的版式 + 钻石画布）。"""
    w = C.S["wide"]
    xl, xr = w["margin"]
    xs, sm = w["xs"], w["sm"]
    mine = [r for r in rows if r["mine"]]
    cap = {"lose": F["lose"]}
    y0 = H + HERO_GAP
    col_r, cl = w["rank_col"][1], w["curve_col"][0]
    g = dict(C._geo_wide(xl, col_r, False), capsule=cap, dims=d, roles=C.ROLE_ABBR[lang], cap_gap=C.CAP_GAP_DIMS, strip=None,
             motif=True, deco=C._row_plan(rows))
    g.update(title_x=ROW_TITLE_X, name_r=ROW_NAME_R)          # [r5] 同非钻石（称号列 97u）；钻石卡高紧，行距不加（布厚压在 3u 行距里）
    cv.bar_style = {"scored": None if F.get("game") else BACKSTITCH, "unscored": BASTE, "w": 2}
    if g["deco"]:
        g["hero"] = "compact" if compact else True
    cv.diamond_layers = True
    cv.compact = compact
    base = F["base"]

    def rg(cv_, spec):
        if spec["row"].get("fame") == cv_.ground["tid"] and spec["first"]:
            return None                                       # 主角行：称号自己铺面
        return _row_ground(cv_, spec)
    cv.row_ground = rg
    n_all = max((r.get("n_all") or 0) for r in rows) or 10
    ink_y = C._rows_rift(cv, rows, y0, g, lang, n_all)
    cv.row_ground = None
    cv.face = base
    c = C.curve_view(curve)
    tx = C._tx(lang, True)
    cv.radar_under = _radar_under
    if c:
        ybot = y0 + d["curve_h"]
        y_us, y_axis = y0 + 27, ybot - 9
        y_them = y_axis - 21
        cv.text(cl, y0 + 7, tx["curve_seam"], xs, cv.c("muted"), "num")
        pg = {"xs": xs, "sm": sm, "x_gut": cl + 26, "x0": cl + 32, "x_right": xr, "y_us": y_us, "y0": y_us + 17,
              "y1": y_them - 17, "y_them": y_them, "y_axis": y_axis, "needle": w["needle"], "end_gap": 6, "tick": 6,
              "lw": (2.4, 2), "short_ev": lang != "zh", "unit_x": None, "lane_gap": 6, "team": True}
        if not F.get("game"):                                  # [r8] 卷尺去掉（时间轴照 charts 默认画）
            _tape(cv, c, pg)
        C._plot(cv, c, pg, lang)
        right = C._team_radar(cv, mine, d["axes"], lang, cl, xr, ybot + d["radar_gap"])
    else:
        yy = C._team_radar(cv, mine, d["axes"], lang, cl, xr, y0 + 7)
        right = C._best_list(cv, mine, d["axes"], lang, cl, xr, yy + 30)
    cv.radar_under = None
    cv.col_ink = {"left": ink_y, "right": right}
    h = math.ceil(max(ink_y, right) + 12)
    if h > d["max_h"]:
        if not compact and getattr(cv, "hero_grow", 0):
            return None if F.get("retry") else "compact"
        log.info("拼旗 + 钻石 %du 超过上限 %du", h, d["max_h"])
        return "tall"
    foot = getattr(cv, "foot", 0)
    if foot:
        if h + foot <= d["max_h"]:
            h += math.ceil(foot)
        else:
            cv.foot = 0
    return cv, C.WIDE_W, h, 6


def _stage_weave(cv, xt, xb, H, band, fam, lose, P):
    """舞台布的布纹：默认 = 平纹（经纬各 2u、亮 5% / 暗 8%）；铂金及以上 = 家族布纹（report_skin.cloth_masks，不新造）。
    只织在布面上（斜切衬里不织），静态，遮罩按尺寸缓存。"""
    k = cv.k
    Wb = xt + 4
    shape = Image.new("L", (math.ceil(Wb * k), math.ceil(H * k)), 0)
    ImageDraw.Draw(shape).polygon([(0, 0), ((xt - 4) * k, 0), ((xb - 4) * k, H * k), (0, H * k)], fill=255)
    if fam:
        from . import title_visual as V
        hi, lo = RS.cloth_masks(V.TITLES[fam].family, cv.w, H, k)
        cc = RS.cloth_colors(fam, lose)
        pairs = ((cc["lo"], lo), (cc["hi"], hi))
    else:
        hi, lo = weave_mask(round(cv.w), H, k)
        pairs = ((mix(band, P["ledge"], .5), lo.point(lambda v: v * 16 // 100)),
                 (mix(band, P["lace"], .5), hi.point(lambda v: v * 10 // 100)))
    region = cv.img.crop((0, 0, shape.width, shape.height))
    for col, m in pairs:
        m = m.crop((0, 0, shape.width, shape.height))
        region.paste(col + (255,), (0, 0), ImageChops.multiply(m, shape))
    cv.img.paste(region, (0, 0))
    cv.d = ImageDraw.Draw(cv.img)



def _lum(c) -> float:
    f = [v / 255 for v in c[:3]]
    f = [v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4 for v in f]
    return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]


def _contrast(a, b) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + .05) / (lb + .05)


def _mark_face(P, lose, fam, head):
    """字标面色：色板给的胜 / 负字色；铂金及以上（家族布色不是色板的布）按对比度在两种字色里挑高的那个。"""
    face = P["mark_lose" if lose else "mark_win"]
    if fam:
        cc = RS.cloth_colors(fam, lose)
        band = mix(cc["band"], P["ground"], .30) if lose else mix(cc["band"], P["lace"], .14)
        face = max((P["mark_win"], P["mark_lose"], P["lace"]), key=lambda c: _contrast(c, band))
    return face


def _hem(cv, xt, xb, H, band, P):
    """胜：舞台布收口。下沿和斜切边各包一条 6u 的包边（hem：上沿 1u 受光、下沿 1.2u 背光），包边上一道实线明线。
    在 291 宽下包边 ≈ 3.2 px，是一条连续的亮边。[r5] 转角打结删了（550 宽下看不见）。"""
    hb = 6.0                                           # [r5] 5u → 6u：墨白胜局不再靠整块亮布，靠这道包边分胜负
    hem, lo_, hi_ = P["hem"], P["hem_lo"], P["hem_thread"]
    # 斜切边：沿边一条平行四边形
    cv.poly([(xt - hb, 0), (xt + 1, 0), (xb + 1, H + 1), (xb - hb, H + 1)], fill=hem)
    cv.poly([(xt, 0), (xt + 1, 0), (xb + 1, H + 1), (xb, H + 1)], fill=lo_)
    # 下沿
    cv.rect(0, H - hb, xb - hb * .6, H + 1, hem)
    cv.rect(0, H - .2, xb, H + 1.2, lo_)
    cv.rect(0, H - hb, xb - hb * .9, H - hb + .8, mix(hem, hi_, .6))
    # 实线明线：包边正中一道（.75u），先垫一道影子
    sh = mix(hem, P["shadow"], .45)
    yb = H - hb / 2
    cv.line(2, yb + .45, xb - hb - 1.2, yb + .45, sh, .75)
    cv.line(2, yb, xb - hb - 1.2, yb, hi_, .75)
    sx = lambda y: xt - hb / 2 + (xb - xt) * y / H          # noqa: E731
    cv.line(sx(0) + .45, 0, sx(yb) + .45, yb + .45, sh, .75)
    cv.line(sx(0), 0, sx(yb), yb, hi_, .75)
    # [r5] 删掉转角打结（品鉴 r1：550 宽下看不见，不依赖它）
    cv.flag["hem"] = (0, H - hb, xt + 1, H + 1.2)


def _fray(cv, xt, xb, H, band, P):
    """负：舞台布没收口。没有布厚，下沿和斜切边是剪开以后散出来的纬纱（毛边，2–6u 长、每 1.3u 一根，偶尔一根长线头），
    离边 7u 一道没缝完的疏缝虚线（缝到 60% 停下，线头垂着）。确定性的伪随机（同一张卡每次一样，线程安全：局部 Random）。"""
    rng = random.Random(9173 + round(xb * 10))
    yarn = P["fray"]
    # 下沿：每根纱从布里 1u 处伸出来
    x = 1.0
    while x < xb - 2:
        L_ = rng.uniform(1.6, 5.6)
        dx = rng.uniform(-.9, .9)
        col = mix(band, yarn, rng.uniform(.18, .45))
        cv.line(x, H - 1, x + dx, H + L_, col, rng.uniform(.45, .7))
        if rng.random() < .07:                                  # 长线头（卷一下）
            ex, ey = x + dx, H + L_
            cv.line(ex, ey, ex + rng.uniform(-3, 3), ey + rng.uniform(3, 6), mix(band, yarn, .55), .5)
        x += rng.uniform(1.0, 1.6)
    # 斜切边：纱沿外法线方向散出去
    import math as _m
    ex_, ey_ = xb - xt, H
    n = _m.hypot(ex_, ey_)
    ux, uy = ex_ / n, ey_ / n
    nx_, ny_ = -uy, ux                                          # 指向布外（右）
    if nx_ < 0:
        nx_, ny_ = -nx_, -ny_
    t = 1.0
    while t < n - 1:
        px, py = xt + ux * t, uy * t
        L_ = rng.uniform(1.6, 5.2)
        col = mix(band, yarn, rng.uniform(.18, .45))
        j = rng.uniform(-.5, .5)
        cv.line(px - nx_, py - ny_, px + nx_ * L_ + ux * j, py + ny_ * L_ + uy * j, col, rng.uniform(.45, .7))
        t += rng.uniform(1.0, 1.6)
    # 没缝完的疏缝：虚线 3u 针 / 3u 空，离边 7u，从左缝到 60% 停下，线头垂下来
    bc = C._mix(P["baste"], .55, band)
    yb = H - 7
    xe = (xb - 10) * .6
    xx = 6.0
    while xx < xe:
        cv.line(xx, yb, min(xx + 3, xe), yb, bc, .8)
        xx += 6
    pts = [(xe + 1, yb), (xe + 4, yb + 2.5), (xe + 5, yb + 6), (xe + 3.5, yb + 10)]
    for a_, b_ in zip(pts, pts[1:]):
        cv.line(a_[0], a_[1], b_[0], b_[1], bc, .7)
    cv.flag["fray"] = (0, H - 8, xt + 6, H + 7)

def _chip(cv, x0, cy, chip):
    """织唛（seam-kit 布标）：lace 布，左端 3u 背面包边、右端燕尾，字 ink 13u。返回 (x0, y0, x1, y1)。"""
    P = cv.flag["P"]
    if _tw(cv.flag, "r10p"):                                  # [r10p] 干净的直角小标：和布带 / 第 1 名通栏同一种直角，没有燕尾和包边
        cu = 12
        cw = cv.ty.width(chip, cu, weight=500) + 12
        y0c, y1c = cy - 9, cy + 9
        cv.rect(x0, y0c, x0 + cw, y1c, P["lace"])
        cv.text(x0 + 6, cy, chip, cu, P["ink"], weight=500)
        return x0, y0c, x0 + cw, y1c
    cu = 13
    cw = cv.ty.width(chip, cu, weight=500) + 14
    y0c, y1c = cy - 10, cy + 10
    cv.poly([(x0, y0c), (x0 + cw, y0c), (x0 + cw - 5, cy), (x0 + cw, y1c), (x0, y1c)], fill=P["lace"])
    cv.rect(x0, y0c, x0 + 3, y1c, P["lace_back"])
    cv.text(x0 + 6, cy, chip, cu, P["ink"], weight=500)
    return x0, y0c, x0 + cw, y1c


def _meta_parts(head):
    return list(head.get("l1") or []), list(head.get("l2") or [])


def roast_layout(ty, roast, lang, tx0, x1, top, bottom, sizes, keep=None) -> dict:
    """横幅上的一句话（game 负局）：排在 [tx0, x1] × [top, bottom] 里，返回 text_fit_lines 的结果 + "cys"（每行墨迹中线）。
    r13 原排法：逐级字号 text_fit_lines，竖向居中，上下放得下就用。keep = 织唛外框放大安全距（cap_keep；没有织唛 = None）：
    原排法的墨迹碰不到 keep 就照原样（逐位不变）；碰到 → _roast_clear。"""
    for cut in range(len(sizes)):
        fit = text_fit_lines(ty, roast, x1 - tx0, lang, sizes[cut:])
        u = fit["u"]
        lh = round(u * 1.14, 1)
        n = len(fit["lines"])
        cys = [(top + bottom) / 2 + (i - (n - 1) / 2) * lh for i in range(n)]
        if cys[0] - u * .55 >= top and cys[-1] + u * .55 <= bottom:
            break
    if keep and any(_ink_hits(ty, tx0, cy, ln, u, keep) for ln, cy in zip(fit["lines"], cys)):
        return _roast_clear(ty, roast, tx0, x1, top, bottom, lang, sizes, keep)
    return dict(fit, cys=cys)


def _roast_clear(ty, roast, tx0, x1, top, bottom, lang, sizes, keep) -> dict:
    """一句话（r13 横幅）让开织唛：roast_fit_clear；整句怎么都排不下（句子池里没有这种句子，AI 现生成的超长句）→ 每一行都按
    胶囊左边的宽排（最小字号两行，放不下照 _safe_lines 截断），竖向居中。"""
    fit = roast_fit_clear(ty, roast, tx0, x1, top, bottom, lang, sizes, keep)
    if fit is None:
        log.info("一句话让开织唛排不下，整句按胶囊左边的宽排：%s", roast)
        fit = dict(text_fit_lines(ty, roast, keep[0] - tx0 - sizes[-1] * .25, lang, sizes[-1:]), anchor="mid")
        lh = round(fit["u"] * 1.14, 1)
        n = len(fit["lines"])
        fit["cys"] = [(top + bottom) / 2 + (i - (n - 1) / 2) * lh for i in range(n)]
    return fit


def _slot(cv, head, lang, x0, xm, x1, by, base_y, F, sizes=SLOT_U):
    """标题块（舞台布右边）。
    有全队一句话（只在输局）：织唛「全队」+ 这一句（26u 起，至多两行，断点见 text_fit_lines）+ 信息条（右对齐、和字标同基线）。
    没有（常态）：局面信息 —— 上一行 13u 对局类型（l1），下一行 26u 时长 · 比分（l2），基线压在字标基线上；信息条不再另写一遍。
    [r3] 不再写第 1 名（下面的第 1 名布片已经写了，审查 r2 第 2 条）。"""
    ty = cv.ty
    xs = C.S["wide"]["xs"]
    roast = str(head.get("roast") or "").strip()
    text, text2, muted = cv.c("text"), cv.c("text2"), cv.c("muted")
    if F.get("ink"):                                           # [r8] 横幅上的字色（胜 = 深墨 / 负 = 白）
        text, text2, muted = F["ink"]["text"], F["ink"]["text2"], F["ink"]["muted"]
    l1, l2 = _meta_parts(head)
    if roast:
        if not F.get("game"):
            parts = l1 + l2
            meta = " · ".join(parts)
            while len(parts) > 1 and xm - ty.width(meta, xs, "num") < x0:
                parts.pop(1)
                meta = " · ".join(parts)
            meta = ty.fit(meta, xs, xm - x0, "num", keep=6)
            cv.text(xm, by, meta, xs, muted, "num", anchor="r")
            F["meta"] = (xm - ty.width(meta, xs, "num"), by, xm)
        chip = CHIP[lang]["roast"]
        cw = ty.width(chip, 13, weight=500) + 14
        if F.get("game"):                              # [r8] 一句话 = 横幅的标题：信息条挪到横幅顶上一行，一句话占满下面，字号尽量大
            ym = 14.0
            F["chip"] = _chip(cv, x0, ym, chip)                 # 织唛「全队」在这一行最前面，后面是局面信息
            mx = x0 + cw + 8
            meta = ty.fit(" · ".join(l1 + l2), xs, xm - mx, "num", keep=6)
            cv.text(mx, ym, meta, xs, muted, "num")
            F["meta"] = (mx, ym, mx + ty.width(meta, xs, "num"))
            tx0 = x0
            top, bottom = ym + 10.0, F["H"] - 9.0
            fit = roast_layout(ty, roast, lang, tx0, x1, top, bottom, sizes, F.get("cap_keep"))
            u, cys = fit["u"], fit["cys"]
            ink = F.get("roast_to")                            # 动效（report_motion）：这几行画到另一张图层上，横幅上不画
            for ln, cy in zip(fit["lines"], cys):
                if ink is None:
                    cv.text(tx0, cy, ln, u, text, weight=500)
                else:
                    ty.draw(ink, tx0, cy, ln, u, 255, weight=500)
            cv.roast = True
            F["slot"] = {"kind": "roast", "lines": fit["lines"], "u": u, "cys": cys, "x0": tx0, "fit": fit}
            return
        tx0 = x0 + cw + 10
        bottom = by - 6.5 - 8                          # 信息条墨迹顶上留 8u
        top_min = 8.0                                  # 第一行墨迹顶离卡顶 ≥ 8u（两行 26u 放不下就逐级缩字）
        for cut in range(len(sizes)):
            fit = text_fit_lines(ty, roast, x1 - tx0, lang, sizes[cut:])
            u = fit["u"]
            lh = round(u * 1.16, 1)
            n = len(fit["lines"])
            cy_last = bottom - u * .45
            cys = [cy_last - (n - 1 - i) * lh for i in range(n)]
            if cys[0] - u * .5 >= top_min:
                break
        for ln, cy in zip(fit["lines"], cys):
            cv.text(tx0, cy, ln, u, text, weight=500)
        cv.roast = True
        F["slot"] = {"kind": "roast", "lines": fit["lines"], "u": u, "cys": cys, "x0": tx0, "fit": fit}
        F["chip"] = _chip(cv, x0, cys[0], chip)
        return
    # 常态：局面信息（不重复：信息条这一张卡不再写）。铂金及以上的织唛挪到小字那一行的右端（cv.meta_cy 跟过去）
    u2 = 26
    big = " · ".join(l2)
    while big and ty.width(big, u2, "num", 600) > x1 - x0 and u2 > 17:
        u2 -= 1
    big = ty.fit(big, u2, x1 - x0, "num", keep=6) if big else ""
    cy2 = base_y - u2 * C.REPORT_FONTS["ink"]["num"]
    if big:
        cv.text(x0, cy2, big, u2, text, "num", 600)
    kick = " · ".join(l1)
    cy1 = cy2 - u2 * .5 - 15
    if kick:
        cv.text(x0, cy1, ty.fit(kick, 15, xm - x0 - 8, keep=4), 15, text2)
    cv.meta_cy = cy1
    F["meta"] = (x0, cy1, xm)
    F["slot"] = {"kind": "match", "lines": [kick, big], "u": u2, "cys": [cy1, cy2], "x0": x0}


HERO_CM_U = 13                                  # 第 1 名短评字号（横版最小字，不再往下缩）
HERO_CM_W = R8["hero_sr"] - (8 + 38)           # r13 第 1 名短评槽宽 194u = 分数右线 240 − 名字竖线 46（_hero 里 sr − nx）


def hero_cm_lines(ty, s: str, lang: str = "zh", maxw: float = HERO_CM_W, u: float = HERO_CM_U) -> list:
    """第 1 名短评：一行放得下 → 一行；否则同宽断两行（中文避头尾、不留孤字，英文只断在空格，优先断在句中标点后、两行尽量等宽）。
    整句只有比行还宽的词才在词中断；两行仍放不下（字数上限内不会发生）才在第二行末尾加 …。"""
    s = " ".join(str(s or "").split())
    W = lambda t: ty.width(t, u)                          # noqa: E731
    if W(s) <= maxw:
        return [s]
    got = text_fit_lines(ty, s, maxw, lang, sizes=(u,), weight=400)
    if got["how"] != "cut":
        return got["lines"]
    best = None                                           # 没有合规的断点（超长的词）：按字断，两行尽量等宽
    for i in range(1, len(s)):
        a, b = s[:i].rstrip(), s[i:].lstrip()
        if not a or not b or b[:1] in KINSOKU_HEAD:
            continue
        wa, wb = W(a), W(b)
        if max(wa, wb) <= maxw and (best is None or abs(wa - wb) < best[0]):
            best = (abs(wa - wb), a, b)
    return [best[1], best[2]] if best else got["lines"]


def hero_grow(F, r: dict, lang: str, ty) -> float:
    """这张卡的第 1 名通栏要不要加高（HERO_GROW）：有称号 + 短评两行，而且横幅铺到通栏上沿（v1：通栏往上长、只吃横幅）。"""
    if not (_tw(F, "v1") and not F.get("dia") and r.get("title")):
        return 0.0
    cm = str(r.get("comment") or "").strip()
    nx, sr = hero_x(F)
    return float(HERO_GROW) if cm and len(hero_cm_lines(ty, cm, lang, sr - nx)) == 2 else 0.0


def hero_x(F) -> tuple:
    """第 1 名通栏左列的名字竖线 nx、分数右线 sr（u）。"""
    game = F.get("game")
    nx, sr = 8 + 38, (R8["hero_sr"] if game else HERO_SR)
    if _tw(F, "r10") or (game and _tw(F, "u3")):              # [r10] 名字竖线和第 2–5 名对齐（同一套行结构，只是放大）
        nx = C._geo_wide(C.S["wide"]["margin"][0], C.S["wide"]["rank_col"][1], False)["name_x"]
    return nx, sr


def hero_ys(titled: bool, n_cm: int, grown: bool = False) -> dict:
    """第 1 名布片左列各层的中线（离布片上沿，u）。n_cm = 短评行数（0 / 1 / 2）；grown = 通栏加高了（HERO_GROW，有称号 + 两行）。"""
    if titled and n_cm == 2 and grown:
        return dict(HERO_Y2)
    if titled and n_cm == 2:                              # 没加高（不是 v1 的旧变体）：五层挤进 98u（旧排法）
        return {"name": 15, "champ": 33.5, "title": 50, "cm": 68, "bar": 92}
    if not titled and n_cm == 2:
        return dict(HERO_Y2U)
    ys = dict(HERO_Y)
    if not titled:                                        # 没有称号：短评 / 评分缝线上移一层
        ys["cm"], ys["bar"] = ys["title"], ys["title"] + 12
    if not n_cm:
        ys["bar"] = ys["cm"] - 2
    dy = (HERO_H - 88) / 2                                # 88u 那一套在 98u 布片里整体居中（和右边 8 维条同一条中线）
    return {k: v + dy for k, v in ys.items()}


def _hero(cv, r, rows, d, lang, F, head):
    """第 1 名布片：衬布（锯齿剪边）→ 布厚 → 布面，然后写字；折角 / 针在 frame 里（定高之后）。
    [r5] 第 1 名靠「尺寸 + 衬布 + 格温蓝」突出，不用金色（金色只给本队该维最高）：名字 18u、分数 26u、名次 30u（格温蓝）。
    左边五层：名字 | 分数 / 英雄 · 分路 | 全场名次 / 称号（整行宽，放得下一行）/ 短评 / 评分缝线；没有称号或短评时下面几层上移。"""
    x0, y0, x1, y1 = F["hero"]
    fam = F["fam"]
    P = F["P"]
    lining = mix(RS.tokens(fam, F["lose"])["enamel"], P["lining"], .45) if fam else P["lining"]
    game = F.get("game")
    if game:                                                  # [r8] 衬布 = 情绪色（胜暖金 / 负炭灰），直边、不剪锯齿、没有折角
        lining = P["lining_lose" if F["lose"] else "lining_win"]
        if F["lose"] and _tw(F, "r9a"):
            lining = R9A["lining_lose"]
    F["lining"] = lining
    fz = FOLD
    u3 = game and _tw(F, "u3")
    scored = bool(r.get("scored"))
    if game and not scored:                                   # 没人计分（通栏是没计分的人）：没有第 1 名，不画金框 / 衬布
        cv.rect(x0, y0, x1, y1, P["patch"])
    elif u3:                                                    # [u3] 第 1 名 = 放大的同一种行：布带同色、没有衬布 / 金框
        cv.rect(x0, y0, x1, y1, P["strip"])
    elif game and (_tw(F, "u1a") or _tw(F, "u1b")):           # [u1] 没有错位衬布（通栏直接落在融进卡身的横幅下面）
        cv.rect(x0, y0, x1, y1, P["patch"])
    elif game and _tw(F, "r10"):                                # [r10] 没有错位的衬布（像贴纸）：通栏跨在横幅交界上，上沿一道暖金受光
        cv.rect(x0, y0, x1, y1, P["patch"])
        hl = R10["hero_lit"]["lose" if F["lose"] else "win"]
        if hl:
            _lit(cv, x0, y0, x1, P["patch"], P, hl, R10["hero_lit_w"])
    elif game and _tw(F, "v2a"):                                 # [v2a] 金框四边等宽（外描边），不再只露右、下两边
        o = R12["frame"]
        if F.get("tweak") == "r13":                               # [r13] 框的上边贴着金横幅：换成横幅里没有的那一档金，四边都读得出
            lining = F["lining"] = R13["frame_win"]
        cv.rect(x0 - o, y0 - o, x1 + o, y1 + o, lining)
        cv.rect(x0, y0, x1, y1, P["patch"])
        F["frame"] = (x0 - o, y0 - o, x1 + o, y1 + o)
    elif game and _tw(F, "v2b"):                                 # [v2b] 金框 = 内描边（通栏外形不变）
        o = R12["frame"]
        cv.rect(x0, y0, x1, y1, lining)
        cv.rect(x0 + o, y0 + o, x1 - o, y1 - o, P["patch"])
        F["frame"] = (x0, y0, x1, y1)
    elif game:
        cv.rect(x0 + 4, y0 + 4, x1 + 3, y1 + 4, lining)
        cv.rect(x0, y0, x1, y1, P["patch"])
    else:
        cv.poly(_pinked(x0 + 4, y0 + 5, x1 + 2, y1 + 6), fill=lining)
        cv.rect(x0, y1, x1, y1 + 3, P["ledge"])
        cv.poly([(x0, y0), (x1 - fz, y0), (x1, y0 + fz), (x1, y1), (x0, y1)], fill=P["patch"])   # 右上角折下去（折片在 frame 里画）
    face = P["strip"] if u3 else P["patch"]
    cv.face = face
    ty, tx = cv.ty, C.TEXT[lang]
    xs = 13
    U = HERO_U
    text, text2, muted, first = cv.c("text"), cv.c("text2"), cv.c("muted"), P["first"]
    nwt = C.REPORT_FONTS["name_weight"]
    rank_cx = x0 + 18
    nx, sr = hero_x(F)                                        # [r10] / [u3] 名字竖线和第 2–5 名对齐（同一套行结构，只是放大）
    hdx = R8["hero_dx"] if game else HERO_DX
    title = r.get("title") or ""
    cm = str(r.get("comment") or "").strip()
    cml = hero_cm_lines(cv.ty, cm, lang, sr - nx) if cm else []
    ys = hero_ys(bool(title), len(cml), y1 - y0 > HERO_H)
    F["hero_y"] = ys
    F["hero_rank"] = r.get("rank")
    rl = getattr(cv, "rank_label", None)
    rdraw = getattr(cv, "rank_draw", None)
    if not scored:                                            # 没人计分（通栏是没计分的人）：名次 / 分数「–」，没有评分缝线
        cv.text(rank_cx, y0 + ys["name"] + 4, "–", U["rank"], muted, "num", 600, "m")
    elif not (rdraw is not None and rdraw(cv, rank_cx, y0 + ys["name"] + 4, r, U["rank"], first)):
        cv.text(rank_cx, y0 + ys["name"] + 4, (rl and rl(r)) or str(r["rank"]), U["rank"], first, "num", 600, "m")
    sc = C._sc(r["total"]) if scored else "–"
    scw = ty.width(sc, U["score"], "num", 600)
    trk = f"#{r['trank']}/{r.get('n_all') or 10}" if r.get("trank") and scored else ""
    pre = HERO_TRK[lang] if trk else ""                        # [r7]「全场 #4/10」：前缀用正文字体（数字字体没有中文字形）
    prw = ty.width(pre, xs) + 4 if pre else 0
    trw = (ty.width(trk, xs, "num") + prw) if trk else 0
    name, alt = ty.name(r["name"], r["champion"], lang)
    if r.get("bot"):
        name, alt = r["champion"] or name, False
    name = ty.fit(name, U["name"], sr - nx - scw - 12, weight=nwt)
    if r.get("color"):
        if game and _tw(F, "v2b"):                              # [v2b] 身份色左缘在内描边里面（框四边都看得见）
            o = R12["frame"]
            cv.rect(x0 + o, y0 + o, x0 + o + 4, y1 - o, cv.c(r["color"]))
        else:
            cv.rect(x0, y0, x0 + 4, y1, cv.c(r["color"]))           # 身份色布边（整条左缘）
    wn = cv.text(nx, y0 + ys["name"], name, U["name"], muted if alt else text, weight=nwt)
    role = C.ROLE_ABBR[lang].get(r["role"], "") if not r.get("bot") else tx["bot"]
    cmax = sr - nx - trw - 12
    champ = ty.fit(r["champion"] or "", xs, cmax - ty.width(" · " + role, xs), keep=2)
    champ_s = champ + (" · " + role if role else "")
    cv.text(nx, y0 + ys["champ"], champ_s, xs, muted)
    # 分数和名字同一条基线（大字 26u 的中线比名字低一点）
    cv.text(sr, y0 + ys["name"] + (U["score"] - U["name"]) * .18, sc, U["score"], first if scored else muted, "num", 600, "r")
    if trk:
        tw_ = cv.text(sr, y0 + ys["champ"], trk, xs, muted, "num", anchor="r")
        cv.text(sr - tw_ - 4, y0 + ys["champ"], pre, xs, muted, anchor="r")
        F["hero_trk"] = (sr - trw, sr, pre + " " + trk)
    F["hero_text"] = {"name": (nx, y0 + ys["name"], nx + wn, U["name"]), "score": (sr - scw, y0 + ys["name"], sr, U["score"])}
    # 称号 / 胶囊：自己一层（整行宽，一行放得下：最长的英文称号 147u < 220u）
    F["hero_title"] = None
    if title:
        tw = sr - nx
        cy_t = y0 + ys["title"]
        g = {"capsule": {"lose": F["lose"]} if r.get("fame") else None}
        capl = C._capsule_layout(cv, g, r, title, xs, tw)
        ok = bool(capl) and C._capsule(cv, capl, nx + capl["left"], [cy_t] * len(capl["lines"])
                                       if len(capl["lines"]) == 1 else [cy_t - 8, cy_t + 8], F["lose"], (y0 + 2, y1 - 2))
        if not ok:
            cv.text(nx, cy_t, ty.fit(title, xs, tw), xs, text2)
        F["hero_title"] = (nx, cy_t)
    if cm:
        if len(cml) == 1:
            C._comment(cv, nx, y0 + ys["cm"], cml[0], HERO_CM_U, sr - nx, 17)
        else:                                                 # 两行：悬挂引号只挂第一行，第二行同一条左线
            cv.text(nx - 3, y0 + ys["cm"] + HERO_CM_U * 0.22, "“", 17, cv.c("silver"), weight=500, anchor="r")
            for i, ln in enumerate(cml):
                cv.text(nx, y0 + ys["cm"] + i * HERO_CM_LH, ln, HERO_CM_U, cv.c("text2"))
            cv.cm_rows += 1
        F["hero_cm"] = cml
    # 评分缝线（回针，长度 = 评分；同第 2–5 名）
    a, b, sy = nx, sr, y0 + ys["bar"]
    track = C._mix(P["glint"], C.S["line_strong_a"], face)
    cv.line(a, sy, b, sy, track, 1)
    xe = a + (b - a) * (C._disp(r["total"]) - 3.0) / 13.0 if scored else a
    if xe > a:
        cv.line(a, sy, xe, sy, P["hero_thread"], 2, dash=None if game else BACKSTITCH)     # [r6] 墨白 = 蓝线（--acc）；藏青 = 银（不变）
    # 8 维条放大（右半）
    HD = R8["hero_dims"] if game else HERO_DIMS
    hd = dict(d, pitch=HD["pitch"], bw=HD["bw"], w=x1 - (12 if game else 20) - hdx, colgap=HD["colgap"], val_w=HD["val_w"])
    bars = C._dimbars(cv, r, hd, hdx, y0 + (y1 - y0 - 4 * HD["pitch"]) / 2 - 1, face, lang)
    cv.row_slots.append({"row": r, "box": (x0, y0, x1, y1), "info": (y0, y0 + ys["cm"] - 8), "name_end": nx + wn,
                         "dims": bars["box"], "spare": bars["spare"], "first": True, "hero": True})
    cv.cm_rows += 0
    cv.face = P["ground"]


def _pinked(x0, y0, x1, y1, tw=6.0, td=2.2):
    pts = []

    def edge(ax, ay, bx, by, ox, oy):
        L_ = math.hypot(bx - ax, by - ay)
        n = max(1, round(L_ / tw))
        for i in range(n):
            t, t2 = i / n, (i + .5) / n
            pts.append((ax + (bx - ax) * t, ay + (by - ay) * t))
            pts.append((ax + (bx - ax) * t2 + ox * td, ay + (by - ay) * t2 + oy * td))
    edge(x0, y0, x1, y0, 0, -1)
    edge(x1, y0, x1, y1, 1, 0)
    edge(x1, y1, x0, y1, 0, 1)
    edge(x0, y1, x0, y0, -1, 0)
    return pts


def _row_ground(cv, spec):
    """[r5] 第 2–n 名：每人一块布带，缝法表达「这名队友评分有效没有」（品鉴 r1 必须改 ①：换掉平面圆角块 + 色条）。
    计分的行 = 收好的布：左端身份色布边、右端花边剪口（剪好的布头）、下沿 2u 布厚；行里那道评分缝线是实线回针（缝死了，长度 = 评分）。
    没计分的行（数据缺失 / 没计分）= 没缝上的布：单层（没有布厚）、没有身份色、右端毛边，评分缝线换成整条疏缝。
    上下两条长边不加任何缝线 / 花边（干净）；装饰只在两条短边和行里那一道缝线上。行之间露出旗底。"""
    F = cv.flag
    P = F["P"]
    _x0, y0, x1, y1 = spec["box"]
    r = spec["row"]
    tw, td = ROW_PINK
    X0, X1 = 8, x1 + 1 + td                            # [r7] 剪口内侧（齿根）留在数字右线外 1u（齿深 4u 时不再贴着数字）
    Y0, Y1 = y0 - 1, y1 + 1
    ok = bool(r["scored"])
    # [r6] 钻石卡：布带的面 = 钻石画布的底（称号自己的布；色板的斜纹 / 藏青布带不再叠在钻石底上，两套色并存是 r5 墨白 GIF 超标的
    # 主因之一：最坏卡 94.4% → 91.7%）。布带的结构（包边、剪口、布厚、缝线）不变，靠剪口 + 布厚分出一块一块
    face = F["base"] if F.get("dia") else P["strip"]
    if F.get("game"):                                  # [r8] 一块平的布带 + 左端 4u 身份色（没计分 = 灰）；没有剪口 / 布厚 / 缝线 / 毛边
        prev = F["rows"][-1] if F["rows"] else None
        if prev is not None and _tw(F, "u3b") and prev[3] < Y0:   # [u3b] 行缝只留 1u，颜色是布带和旗底的中间档（不像一块块砖）
            cv.rect(X0, prev[3], x1 + 1, prev[3] + 1, mix(face, P["ground"], R11["hair"]))
            ya = prev[3] + 1                           # 只往上铺到缝线下面；记下的布带框（F["rows"]）仍是原来的，雷达对齐网格不动
        else:
            ya = Y0
        cv.rect(X0, ya, x1 + 1, Y1, face)
        cv.rect(X0, ya, X0 + 4, Y1, cv.c(r["color"]) if (ok and r.get("color")) else mix(face, P["fray"], .35))
        F.setdefault("row_rank", []).append((r.get("rank") if ok else None, spec["y"] + (18 if spec.get("three") else 20)))
        if _tw(F, "r10"):
            _lit(cv, X0 + 4, Y0, x1 + 1, face, P)
        cv.flag["rows"].append((X0, Y0, x1 + 1, Y1, ok))
        return {"face": face}
    if ok:
        cv.rect(X0 + 1, Y1, X1 - 1, Y1 + ROW_LEDGE, P["ledge"])                       # 布厚（下沿）
    # 右端：计分 = 花边剪口（齿朝外）；没计分 = 平剪 + 毛边纱线
    pts = [(X0, Y0), (X1 - td, Y0)]
    if ok:
        n = max(2, round((Y1 - Y0) / tw))
        for q in range(n):
            ya, ym = Y0 + (Y1 - Y0) * q / n, Y0 + (Y1 - Y0) * (q + .5) / n
            pts += [(X1 - td, ya), (X1, ym)]
    pts += [(X1 - td, Y1), (X0, Y1)]
    cv.poly(pts, fill=face)
    if ok and not F.get("dia"):                        # 剪口的切边受一点光（只在右端短边上），550 宽下读得出齿
        #                                                [r7] 钻石卡不画（布面 = 钻石画布的底；GIF 最坏卡 −0.6 个点）
        zz = [p for p in pts[1:-2]]
        for (ax, ay), (bx, by) in zip(zz, zz[1:]):
            cv.line(ax, ay, bx, by, mix(face, P["lace"], ROW_PINK_LIGHT), .8)
    # [r7] 下沿一整条缝线（品鉴 r2 必须改 ①）：从包边右边缝到剪口前；计分 = 回针（缝死），没计分 = 疏缝
    ys_ = Y1 - ROW_SEAM["up"]
    cv.line(X0 + ROW_BIND + 3, ys_, X1 - td - 2.5, ys_, mix(face, P["mist"], ROW_SEAM["t"]), ROW_SEAM["w"],
            dash=ROW_SEAM["dash_dia" if F.get("dia") else "dash"] if ok else BASTE)
    # 左端包边（身份色布条包住布头，r4 是一根 4u 色条）+ 包边正中一道竖缝线：计分 = 实线回针（缝死了）；没计分 = 疏缝、没有身份色
    bind = cv.c(r["color"]) if (ok and r.get("color")) else mix(face, P["fray"], .22)
    cv.rect(X0, Y0, X0 + ROW_BIND, Y1, bind)
    cv.rect(X0 + ROW_BIND - .8, Y0, X0 + ROW_BIND, Y1, mix(bind, P["ledge"], .45))    # 包边的折口（背光）
    thr = P["mist"]                                    # 线 = 中性浅色（不跟身份色走：橙色包边 + 提亮的线会读成金色）
    cv.line(X0 + ROW_BIND / 2 - .2, Y0 + 3, X0 + ROW_BIND / 2 - .2, Y1 - 3, thr, .9, dash=BACKSTITCH if ok else BASTE)
    if not ok:
        rng = random.Random(4211 + round(y0 * 10))
        yy = Y0 + 1
        while yy < Y1 - 1:
            L_ = rng.uniform(1.4, 4.2)
            cv.line(X1 - td - .5, yy, X1 - td + L_, yy + rng.uniform(-.8, .8), mix(face, P["fray"], rng.uniform(.25, .5)),
                    rng.uniform(.45, .65))
            yy += rng.uniform(1.1, 1.7)
    cv.flag["rows"].append((X0, Y0, X1, Y1, ok))
    return {"face": face}


def _tape(cv, c, g):
    """领先曲线的时间轴 = 一条卷尺：布尺（seam-kit --tape）+ 每分钟短刻度、每 5 分钟长刻度（真数据），左端一个银色包头。
    刻度数字由 charts._plot 照常写在尺上。"""
    ty = cv.ty
    P = cv.flag["P"]
    lab_end = C._signed(c["lead"][-1])
    x0 = g["x0"]
    x1 = g["x_right"] - ty.width(lab_end, g["sm"], "num", 600) - g["end_gap"] - 11 * g["needle"] - 2
    ts = c["ts"]
    yc = g["y_axis"]
    a, b = x0 - 12, g["x_right"]
    cv.rect(a, yc - 9, b, yc + 9, P["tape"])
    cv.rect(a, yc - 9, b, yc - 8, P["tape_edge"])
    cv.rect(a, yc + 8, b, yc + 9, P["ledge"])
    cv.rect(a - 4, yc - 10, a + 2, yc + 10, P["tape_cap"])           # 包头：--silver（金色只给第 1 名）
    cv.rect(a - 4, yc + 8, a + 2, yc + 10, P["tape_cap_lo"])
    X = lambda t: x0 + (x1 - x0) * (t - ts[0]) / max(1e-6, ts[-1] - ts[0])      # noqa: E731
    tick = C._mix(P["tape_tick"], .45, P["tape"])
    for m in range(math.ceil(ts[0]), int(ts[-1]) + 1):
        L = 3.4 if m % 5 == 0 else 2.0
        cv.line(X(m), yc - 8, X(m), yc - 8 + L, tick, .6 if m % 5 else 1.0)
    cv.flag["tape"] = (a - 4, yc - 10, b, yc + 10)


def _radar_under(cv, spec):
    """雷达垫在一块布样上（--surface-3，右上单角剪口）。垫好以后把这一块的像素记下来：动图逐帧重画雷达的小画布照样铺
    （cv.ground_patch），框边上和首帧逐像素一致；cv.ground_key = 这块像素的摘要（雷达状态缓存不和默认卡串）。"""
    P = cv.flag["P"]
    bx0, by0, bx1, by1 = spec["box"]
    x0, x1 = spec["x0"] - 10, spec["x1"] + 2
    y0, y1 = spec["title"][0] + 12, spec["note"][0] - 12
    cut = 8
    if _tw(cv.flag, "r9c"):
        end = spec.get("end", spec["note"][0] + spec["u"] / 2)            # 雷达块占到哪：叠放时说明上移 20u，块高不变，网格照旧对齐
        x0, x1, y0, y1 = _r9c_box(cv.flag, x0, x1, y0, y1, end - spec["u"] / 2, spec["u"])
        cv.rect(x0, y0, x1, y1, P["swatch"])
    else:
        cv.poly([(x0, y0), (x1 - cut, y0), (x1, y0 + cut), (x1, y1), (x0, y1)], fill=P["swatch"])
    k = cv.k
    px = (round(bx0 * k), round(by0 * k), round(bx1 * k), round(by1 * k))
    snap = cv.img.crop(px)
    face = P["swatch"]
    digest = hashlib.md5(snap.tobytes()).hexdigest()

    def patch(sub, sx0, sy0, snap=snap):
        sub.img.paste(snap, (0, 0))
        sub.face = face
    cv.ground_patch = patch
    cv.ground_key = ("flag", digest)
    cv.flag["swatch"] = (x0, y0, x1, y1)
    return {"face": face}


# ---------------------------------------------------------------- frame：定高之后（缝线圈、线结、金头针、舞台明线、铂金织唛 / 细边）
def frame(cv, w, h, cut):
    F = cv.flag
    pal = F["P"]
    k = cv.k
    yb = (F["hero"][3] + 16) if "hero" in F else F["H"] + 6        # 叠层只建到第 1 名布片下面（不建整张图大小）
    L = Image.new("RGBA", (cv.img.width, math.ceil(yb * k)), (0, 0, 0, 0))
    d = ImageDraw.Draw(L)
    P = lambda x, y: (x * k, y * k)                    # noqa: E731

    def ln(pts, col, wd):
        d.line([P(*p) for p in pts], fill=col, width=max(1, round(wd * k)), joint="curve")

    def dot(x, y, r, col):
        d.ellipse([(x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k], fill=col)
    # [r4] 舞台布的明线 / 疏缝在 _hem / _fray 里（和布一起画，胜负两种结构）
    if F.get("dia"):                                    # 钻石：页眉构造 / 名牌 / 金属外框 / 贯穿线 / 主角行组合全部由 report_diamond 画
        cv.img.alpha_composite(L)
        cv.d = ImageDraw.Draw(cv.img)
        from . import report_diamond
        tid = cv.ground["tid"]
        report_diamond.canvas(cv, w, h, cut, tid, RS.tokens(tid, F["lose"]), F["lose"])
        cv.line_blend = 0
        return
    if F.get("game"):                                   # [r8] 没有折角 / 别针
        if F.get("fam"):
            tok = RS.tokens(F["fam"], F["lose"])
            RS._tag(cv, F["fam"], tok, C.S["wide"]["margin"][1], None)
            RS._metal(cv, w, h, cut)
            cv.line_blend = 0
        return
    # 第 1 名布片（seam-kit 布片卡）：右上折角 = 镜像三角的折片（衬里渐变 + 折痕 + 下面一层软影）
    _x0, y0, x1, y1 = F["hero"]
    fz = FOLD
    sh = Image.new("L", L.size, 0)
    ImageDraw.Draw(sh).polygon([P(x1 - fz + .6, y0 + 1.2), P(x1 + .6, y0 + fz + 1.2), P(x1 - fz + .6, y0 + fz + 1.2)], fill=110)
    from PIL import ImageFilter
    L.alpha_composite(Image.merge("RGBA", (sh.point(lambda v: 0),) * 3 + (sh.filter(ImageFilter.GaussianBlur(1.2 * k)),)))
    d = ImageDraw.Draw(L)
    flap = [(x1 - fz, y0), (x1, y0 + fz), (x1 - fz + .8, y0 + fz - .4)]
    n_ = 6
    for q in range(n_):                                    # 衬里渐变：折线（--fold-hi）→ 折片尖（--fold）
        t0, t1 = q / n_, (q + 1) / n_
        A, B, Cc = flap
        pa = [(A[0] + (Cc[0] - A[0]) * t0, A[1] + (Cc[1] - A[1]) * t0), (B[0] + (Cc[0] - B[0]) * t0, B[1] + (Cc[1] - B[1]) * t0),
              (B[0] + (Cc[0] - B[0]) * t1, B[1] + (Cc[1] - B[1]) * t1), (A[0] + (Cc[0] - A[0]) * t1, A[1] + (Cc[1] - A[1]) * t1)]
        d.polygon([P(*p) for p in pa], fill=rgba(mix(pal["fold_hi"], pal["fold"], (q + .5) / n_)))
    ln([(x1 - fz, y0), (x1, y0 + fz)], rgba(pal["mist"], .38), .75)
    # [r5] 删掉右下角那段 L 形明线 + 线结（品鉴 r1：说不出含义）
    # 针（只给第 1 名，钉住这块布片）：竖插在分数列和 8 维条之间那 26u 里，针头在布片上沿下 6u，针尖朝下，整根在布片里。
    # [r5] 针头 = 格温蓝（不用金色）；位置 / 几何两套色板完全相同（只读色板的颜色）
    hx, hy = (HERO_SR + HERO_DX) / 2 + 1, y0 + 6.0
    ang = math.radians(97)
    ca, sa = math.cos(ang), math.sin(ang)
    ln([(hx + ca * 3 + .5, hy + sa * 3 + 1.0), (hx + ca * 24 + .5, hy + sa * 24 + 1.0)], rgba(pal["shadow"], .43), 1.1)
    ln([(hx + ca * 2, hy + sa * 2), (hx + ca * 24, hy + sa * 24)], rgba(pal["pin_shaft"], .95), 1.0)
    dot(hx + .7, hy + 1.1, 3.0, rgba(pal["shadow"], .47))
    # [r6] 针头 = 两层（暗端整圆 + 亮面偏左上）+ 高光：墨白 = 珍珠（#A99F8A → #EFE8D6 → #FFFFFF），藏青 = 蓝。
    # 针眼穿一段线（墨白 --acc-lo「针上的线」）：从针头下 4u 垂到右下，整段在针的外框里（不压字）
    dot(hx, hy, 3.0, rgba(pal["pin_head_lo"]))
    dot(hx - .45, hy - .45, 2.45, rgba(pal["pin_head"]))
    dot(hx - .9, hy - 1.0, .9, rgba(pal["glint"], .78))
    ex, ey = hx + ca * 4.2, hy + sa * 4.2
    ln([(ex, ey), (hx + 2.6, hy + 8.5), (hx + 2.9, hy + 12.5), (hx + 1.6, hy + 16.0)], rgba(pal["pin_thread"], .95), .7)
    F["pin"] = (hx - 3.0, hy - 3.0, hx + 3.7, hy + sa * 24 + 1.6)      # 针的外框（u；量「针不压字」用）
    base = cv.img
    base.alpha_composite(L)
    cv.d = ImageDraw.Draw(cv.img)
    if F.get("fam"):                                    # 铂金及以上：织唛 + 冷银细边（report_skin 原画法）
        tok = RS.tokens(F["fam"], F["lose"])
        RS._tag(cv, F["fam"], tok, C.S["wide"]["margin"][1], None)
        RS._metal(cv, w, h, cut)
        cv.line_blend = 0
