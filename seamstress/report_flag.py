"""方向 D「拼旗」= 线上 Discord 横版整卡（r13，George 12-30 定稿；VL §1：战报图 = 一面由队友布带拼成的旗）。

r13 = r8（胜负两套情绪色的整幅横幅 + 游戏感标题字 + 去装饰）+ r9a（负局横幅 = 卡身同色相的暗藏青）+ r9c（雷达垫布对齐网格）
+ v1（横幅往下铺到第 1 名通栏上沿，没有暗带）+ v2a（胜局第 1 名金框四边等宽）+ u2fix（右栏一整块垫布，几何照 r11）；
第 1 名短评放不下一行就同宽断两行（有称号 + 两行时通栏往上加高），雷达叠放（charts.radar_order）和动效（report_motion）的钩子。
r5–r12 的设计稿变体（藏青 / 墨白 / live 色板、平面 / 斜面字标、本队最高 B 版、u1 / u3 / t3 / v3 / r10 等单项）已删掉。

刊头：整幅横幅（胜 = 亮金 / 负 = 暗藏青）+ 结果字标（左）+ 标题块（右：局面信息，或输局的全队一句话）。
第 1 名通栏（整宽）：名次 / 名字 / 分数 / 英雄 / 称号 / 短评 / 评分线，右边 8 维条放大。第 2–n 名：每人一块平的布带。
右栏：领先曲线 + 雷达，垫在一整块和布带同色的垫布上（动图逐帧照样垫：cv.ground_patch）。
钻石：页眉高 / 名牌位置写在画布上（cv.head_h / cv.plaque_at，report_skin.head_h 读），不改全局；钻石卡不进 v1 / v2a / u2fix。

只走 charts 的公开画法（_rows_rift / _plot / _team_radar / _dimbars / _capsule），不改它们。版式整体出错 → 返回 None，
charts 按原来的版式 + 原来的皮肤重画（_card_wide 里那一处）。仅 PIL。坐标全部用 u。"""
from __future__ import annotations

import functools
import hashlib
import logging
import math
import threading

from PIL import Image, ImageChops, ImageDraw

from . import charts as C
from . import report_skin as RS

log = logging.getLogger(__name__)


# ---------------------------------------------------------------- 色板（拼旗用到的所有颜色都在这张表里）
# 底、布带、雷达、曲线、身份色照线上卡（charts 默认主题 REPORT_STYLE 的顶层色值，不自己调色）；整张卡用 charts 默认主题。
# 第 1 名的布片面 = 线上 surface2 按 surface2_a .72 叠在 surface3 上；胜负情绪色在 R8 / R9A。
def _live(name):
    return C._rgb(dict.__getitem__(C.REPORT_STYLE, name))


def _live_mix(a, b, t):
    a = _live(a) if isinstance(a, str) else a
    b = _live(b) if isinstance(b, str) else b
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


PALETTE = {
    "ground": _live("bg"),                  # bg #0D1430：旗底
    "strip": _live("surface3"),             # surface3 #141D45：第 2–5 名布带 / 右栏垫布 = 线上卡的面
    "swatch": _live("surface3"),            # 雷达垫的布样（同布带）
    "patch": _live_mix("surface3", "surface2", .72),    # #242F5F：第 1 名布片
    "stage_win": (0xF7, 0xC5, 0x4A),        # 胜局横幅中间调（cv.face 用；横幅本身是 R8["win_bands"]）
    "first": _live("gold"),                 # 第 1 名名次 / 分数 = 线上卡的金 #E8C77A
    "lining_win": (0xE0, 0x9A, 0x2C),       # 胜：第 1 名通栏下面的暖金衬布（没计分的通栏 / 钻石卡不画；胜局画金框时换成 R13["frame_win"]）
    "hero_thread": _live("gwen"),           # gwen：第 1 名评分线
    "fray": _live("muted"),                 # muted：没计分那一行的左端色条（和布面混）
    "lace": _live("text"),                  # text：织唛布（「全队」）
    "lace_back": _live("silver"),           # silver：织唛背面
    "ink": _live("bg"),                     # bg：织唛字
    "glint": (0xFF, 0xFF, 0xFF),            # 评分线底轨（只带透明度用）
}
# [r8] 胜负两套情绪色（PM 12-28 r8 第 2 条）：
# 胜：横幅整幅亮金（线上金字标的金渐变去掉最亮 / 最暗两端），字标 = 金面 + 深墨描边 + 深墨立体厚度；横幅上的字是深墨。
# 负：字标灰白、不劈口；全队一句话 = 白色大字（输局的抓眼点）。负局横幅的颜色见 R9A。
R8 = {
    "H": 112,                                # 横幅高：一句话 30u 两行放得下
    # 横幅 = 三段平涂（上沿受光 / 布面 / 下沿背光），不用连续渐变：PNG 出图会量化成 256 色，连续渐变在 FASTOCTREE 下断成一条条色带
    "win_bands": ((0.0, (255, 232, 148)), (0.07, (247, 197, 74)), (0.80, (233, 166, 50))),   # 线上金字标渐变 MARK["gold"] 的中段
    "win_sheen": ((255, 250, 226), 52),      # 一道斜向亮带（整块大形状，不是纹样）：颜色、alpha
    "win_rule": (0x96, 0x60, 0x14),          # 横幅下沿 2u 暗金线（只有钻石卡画：其余卡的横幅一直铺到通栏，见 v1）
    "ink": (0x10, 0x16, 0x34),               # 胜局横幅上的字 / 字标描边和厚度（线上字标描边 MARK["ink"] 提亮一点）
    "ink2": (0x3A, 0x2C, 0x10),              # 胜局横幅上的小字（暗金褐，对横幅 ≥ 7）
    "lose_text": (0xFF, 0xFF, 0xFF), "lose_text2": (0xD9, 0xDC, 0xE3), "lose_muted": (0xA9, 0xAE, 0xBA),
    "mark_win": ((0, (255, 252, 226)), (0.45, (255, 222, 110)), (1, (236, 160, 30))),  # 字标金面（竖向渐变）
    "mark_lose": ((0, (0xE4, 0xE7, 0xEC)), (1, (0x9C, 0xA2, 0xAE))),
    "mark_u": {"zh": 80.0, "en": 66.0},       # zh = 得意黑；en = Chakra Petch Bold Italic（report-num，仓库已随包）
    "mark_max_w": {"zh": 200.0, "en": 262.0},
    "lose_mark": 0.78,                       # 负局字标 × .78：把位置让给一句话
    "outline": 1.5, "depth": 2.6,            # 描边 / 立体厚度（单位 = 字号 / 30）
    "roast_u": (32, 30, 28, 26, 23, 21, 19),  # 一句话字号阶梯
    "hero_sr": 240.0, "hero_dx": 256.0,      # 第 1 名：分数右线 240，8 维条起点 256
    "hero_dims": {"pitch": 19, "bw": 3.4, "val_w": 30, "colgap": 14},
}
# [r9a] 负局横幅 = 卡身同色相（228°）的暗藏青（中性炭灰「像两张图拼起来」）；第 1 名的负局衬布、横幅下沿线同一组色
R9A = {
    "lose_bands": ((0.0, (0x2C, 0x35, 0x5E)), (0.05, (0x1E, 0x25, 0x45)), (0.80, (0x18, 0x1E, 0x3A))),
    "stage_lose": (0x1E, 0x25, 0x45),
    "lose_rule": (0x07, 0x0B, 0x1A),        # 只有钻石卡画
    "lining_lose": (0x1E, 0x25, 0x45),       # 负：第 1 名通栏下面错位的衬布（右 3u、下 4u）
}
#   pad      = 右栏没有布带时（没有第 2 名）垫布左缘离曲线栏的距离
#   foot     = 垫布下沿包住右栏时，离右栏墨迹底留的距离
#   mark_top = 字标上移给金框让位时，墨迹顶离卡顶至少留的距离
R10 = {"pad": 13.0, "foot": 7.0, "mark_top": 8.0}
R12 = {"frame": 3.0,                    # v2a 金框外描边宽（u）
       "foot_min": 4.0}                 # u2fix：垫布下沿离卡底至少 4u（卡高照 r11 算，不为垫布加高）
# [r13] v1 × v2a 的交界（胜局）：
#   frame_win = 金框色：横幅自己的布面金 #F7C54A（衬布暖金 #E09A2C 和横幅底部背光档 #E9A632 几乎同色，框的上边贴着横幅就看不见了）。
#               布面金比背光档亮一档：上边读成横幅下沿的一道受光，不是暗缝；另外三边在旗底上一样醒目
#   mark_gap  = 字标墨迹（含描边和厚度）底边到金框外沿上边至少留 3u（= 框宽）：胜局字标整块上移，信息条跟着字标基线走
R13 = {"frame_win": (0xF7, 0xC5, 0x4A), "mark_gap": 3.0}
HERO_TRK = {"zh": "全场", "en": "Overall"}     # [r7] 第 1 名的全场名次前加一个词（「1 … #4/10」分不清队内还是全场）
MAST_H = 104         # 钻石卡的刊头高（钻石卡高紧：横幅不加到 R8["H"]）
DIA_GIVE = 8         # 钻石：刊头再让出 8u（钻石主角行 + 5 行都在左栏）
HERO_GAP = 8         # 横幅原高 → 第 1 名通栏（v1：横幅铺满这 8u）
HERO_H = 98          # 第 1 名通栏高：左边五层（名字 18u + 分数 26u / 英雄 + 全场名次 / 称号 / 短评 / 评分线）；右边 8 维 × 19u
#   [r13 短评两行，12-31] 88 → 98u：第 1 名短评槽只有 194u，一行放不下的句子（英文池 35%）以前被截掉后半句；现在同宽断两行
#   （字号不变 13u = 横版最小字），多出来的一行要 10u。每张卡都是 98u（卡高 720u = 横版上限），一行的卡左列整体居中
HERO_Y = {"name": 16, "champ": 36, "title": 53, "cm": 69, "bar": 81}   # 88u 时各层的中线（离布片上沿，u）；没有称号 / 短评时下面几层上移
HERO_GROW = 8        # [r13 胶囊间距，12-31] 有称号 + 两行短评：98u 里五层叠不开（胶囊上沿离「Champ · Sup」约 1u、第二行贴着缝线）。
#   墨迹合计约 84u（名字 / 分数 20 + 英雄行 14 + 胶囊 20 + 两行短评 28 + 缝线 2），六道空各 ≥ 3u 至少要 102u；这一种通栏加高 8u = 106u，
#   往上长进 v1 横幅铺到通栏上沿的那 8u（横幅里的字不动）：通栏下沿、第 2 名起、卡高都不变（仍 720u，仍 wide）
HERO_Y2 = {"name": 12.6, "champ": 33.4, "title": 55.0, "cm": 74.8, "bar": 101.4}  # 有称号 + 两行短评（106u）：各层墨迹之间、和上下沿都 ≥ 3u
HERO_Y2U = {"name": 20.5, "champ": 41.5, "title": 59.5, "cm": 59.5, "bar": 87.5}  # 没有称号 + 两行短评（98u）：同上 ≥ 3u（中文英雄行墨迹高）
HERO_CM_LH = 14                                                        # 两行短评的行距（u）
HERO_U = {"rank": 30, "name": 18, "score": 26}                         # 第 1 名放大（360 宽下名字 ≥ 11px、分数 ≥ 14px）
ROWS_GAP = 8         # 第 1 名通栏 → 第 2 名布带
SLOT_U = (26, 23, 21, 19, 17)          # text_fit_lines 默认的字号阶梯
DIA_MARK = 0.78                                                      # 钻石：字标 × 0.78，上面要挂称号名牌
BASTE = (3.0, 3.5)        # 疏缝：3u 针 / 3.5u 空 = 没缝死（没计分 / 数据缺失的评分线，charts 的 bar_style）
ROW_TITLE_X, ROW_NAME_R = 150.0, 142.0   # [r5] 第 2–n 名称号列 / 名字栏右界（默认几何 160 / 146）
CHIP = {"zh": {"roast": "全队"}, "en": {"roast": "TEAM"}}
KINSOKU_HEAD = set("，。、；：！？）」』》〉”’…—,.;:!?)]}")       # 不能放在行首
KINSOKU_TAIL = set("（「『《〈“‘([{")                              # 不能放在行尾


# ---------------------------------------------------------------- 小工具
def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


_MARKS: dict = {}
_MLOCK = threading.Lock()                # 字标缓存：线上 4 线程同时出图，写缓存 / 淘汰时加锁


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


def game_font(word: str, lang: str) -> str | None:
    """[r8] 标题字：英文 → report-num（Chakra Petch Bold Italic，机甲斜体；子集里有 VICTORY / DEFEAT 的大写字母）；
    中文或 report-num 缺字 → report-display（得意黑，线上「胜利」那枚字标的字）。"""
    import os
    if lang != "zh":
        p = C.font_path("num", 600)
        if p and os.path.exists(p) and _has_glyphs(p, word):
            return p
    return C.font_path("display", 400)


def game_layers(word: str, px: int, lose: bool, lang: str = "zh") -> dict | None:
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
    edge = C._grow(m, ow)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    solid = Image.new("RGBA", (w, h), ink + (255,))
    for i in range(dp, 0, -1):                       # 立体厚度：描边形状往右下逐像素平移叠出来（不模糊，GIF 友好）
        img.paste(solid, (0, 0), ImageChops.offset(edge, i, i))
    img.paste(Image.new("RGBA", (w, h), ink + (255,)), (0, 0), edge)
    face = C._grad((w, h), R8["mark_lose" if lose else "mark_win"]).convert("RGBA")
    face.putalpha(m)
    img.alpha_composite(face)
    if not lose:
        img.alpha_composite(C._streak(m, mu))
    asc = f.getmetrics()[0]
    box = ImageChops.lighter(edge, ImageChops.offset(edge, dp, dp)).getbbox() or (0, 0, w, h)
    return {"img": img, "mask": m, "ink": box, "mu": mu, "glow": False, "base": pad - t_ + asc}


def _mark_game(word: str, px: int, lose: bool, lang: str):
    """结果字标图层的进程级缓存（字只有 胜利 / 战败 / VICTORY / DEFEAT 几种，字号固定）。
    出错 → None 且不写缓存（charts 的规矩：兜底值不进常驻缓存）。图层只读：调用方不许改。"""
    key = (word, px, lose, game_font(word, lang), "game")
    got = _MARKS.get(key)
    if got is None:
        try:
            got = game_layers(word, px, lose, lang)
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
# 规则：一句话的墨迹离胶囊（含下沿 1u 的影）≥ CAP_CLEAR_PX 导出 px；第一行墨迹顶离「全队」那一行的墨迹 ≥ TEAM_GAP_PX（有没有胶囊都算，
# r13 原排法两行大字居中时只有 16 px，看着贴在标签上：UI 评审 report-capsule-fix-blind 5/5）。
# 字号不低于这张卡原排法字号的 ROAST_FLOOR（85%）：每一档字号先试完 1 → 2 → 3 行（每种行数先居中、再顶齐、再底齐），再降一档；
# 到了下限还放不下 → 胶囊挪到「全队」那一行的右端（和「全队」同高同中线，信息条本来就给它留了宽），一句话按原字号排满整块。
# 断点规矩同 text_fit_lines（句子池的手工断点留着，另一处按 _ok_split 找）。刊头不加高。
CAP_CLEAR_PX = 8                       # 规格：离胶囊 ≥ 8 导出 px（≈ 2.7u）
CAP_CLEAR_PAD = 3                      # 排版按画布墨迹量；导出缩一半（LANCZOS，支撑 3 导出 px）墨边最多外扩 3 导出 px，多留 3 px
CAP_SHADOW = 1.0                       # 织唛下沿的影（report_skin.TAG["shadow"][0]，1u）也算胶囊
ROAST_LINES_MAX = 3
TEAM_GAP_PX = 32                       # 规格：一句话第一行墨迹顶离「全队」那一行墨迹底 ≥ 32 导出 px（≈ 标签高的一半）。量法同评审：
#   导出图上墨迹边缘（覆盖 ≥ 50%）那一行；main 上评审量的 16 px（TEAM 底 y=71、评语顶 y=87）这样量是 15
ROAST_TOP_PX = TEAM_GAP_PX             # 排版用：第一行的墨迹框（_ink_box，外扩 1 画布 px）顶离 top（「全队」织唛下沿）32 px
ROAST_FLOOR = .85                      # 字号下限 = 原排法字号 × .85（评委 4/5「宁可换行，不要缩字」）
ROAST_BOTTOM_PAD = 9.0                 # 一句话那一块的下沿 = 横幅高 − 9u（_slot 的 bottom，r13 原样）
ROAST_FOOT_PX = 26                     # 换了排法的一句话：最后一行墨迹底离横幅下沿 ≥ 26 导出 px。动效（report_motion 负局块印）往下挤出
#   12 px 灰块、离障碍 ≥ 9 px，再加缩图墨边 3 + 2：离得更近的卡块印退化（真句子池 304 张里量过：21–24.5 px 的 27 张全退化，≥ 27 px 的 0 张）


def cap_keep(cv, F, x1) -> tuple | None:
    """这张卡的织唛外框放大安全距（u）：(x0, y0, x1, y1)；没有织唛（非铂金 / 钻石名牌）→ None。
    织唛在 frame 里才画（report_skin._tag：右缘 = 卡右边距 x1，中线 = cv.meta_cy），这里按同一套尺寸先算出来。"""
    if not F.get("fam") or F.get("dia"):
        return None
    bx0, by0, bx1, by1 = RS.tag_box(cv, F["fam"], x1, None)
    c = (CAP_CLEAR_PX + CAP_CLEAR_PAD) / C.SCALE
    return (bx0 - c, by0 - c, bx1 + c, by1 + CAP_SHADOW + c)


def team_move(keep, dy: float, top: float) -> tuple:
    """胶囊挪到「全队」那一行的右端（中线从信息条 by 挪到 ym，dy = ym − by；右缘、宽都不变）→ (挪过去的 keep, 那一行墨迹的下沿)。
    下沿 = max(top =「全队」织唛下沿, 胶囊框下沿)：一句话离它 ≥ ROAST_TOP_PX（和「全队」同高，就是 top）。胶囊下沿那 1u 的影很淡
    （横幅色压暗 45%，导出图上墨迹边缘量不到），只算进 keep：离影 ≥ CAP_CLEAR_PX 由 keep 管。"""
    k2 = (keep[0], keep[1] + dy, keep[2], keep[3] + dy)
    return k2, max(top, k2[3] - (CAP_CLEAR_PX + CAP_CLEAR_PAD) / C.SCALE - CAP_SHADOW)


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
                    weight: int = 500, gap_top: float | None = None, foot: float | None = None) -> dict | None:
    """一句话在 [x0, x1] × [top, bottom] 里排，墨迹不进 keep（None = 没有胶囊），第一行墨迹顶离 gap_top（默认 top）≥ ROAST_TOP_PX。
    返回 {"lines", "u", "cys", "how", "anchor"}；排不下 → None。sizes = 调用方给的字号（已经按下限截过）。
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
        if keep is None:
            return full
        _l, t_, _r, b_ = box(t, u)
        return full if (cy + b_ <= keep[1] or cy + t_ >= keep[3]) else narrow

    def room(t, cy, u):
        """放得下：排版宽 ≤ 整条宽；碰到 keep 那几行的，墨迹右缘还要在 keep 左边。"""
        return W(t, u) <= full and (cap(t, cy, u) == full or x0 + box(t, u)[2] <= keep[0])
    if keep is None:
        hit = lambda t, cy, u: False                                # noqa: E731
    mark = None
    try:
        from . import roast
        mark = roast.team_break(s)
    except Exception:
        log.warning("句子池断点表读不到，按宽度平衡断行", exc_info=True)
    full = x1 - x0
    narrow = (keep[0] - x0) if keep else full
    gap = ROAST_TOP_PX / C.SCALE + ((top if gap_top is None else gap_top) - top)   # 都从 top 量：gap_top 更低就多让一截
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
                        elif anchor == "top":                 # 第一行的墨迹顶正好在 gap_top + ROAST_TOP_PX
                            c0 = top + gap - box(lines[0], u)[1]
                        else:
                            c0 = bottom - u * .55 - span
                        cys = [c0 + i * lh for i in range(n)]
                        if cys[0] - u * .55 < top - 1e-6 or cys[-1] + u * .55 > bottom + 1e-6:
                            continue
                        if cys[0] + box(lines[0], u)[1] < top + gap - 1e-6:
                            continue
                        if foot is not None and max(cy + box(t, u)[3] for t, cy in zip(lines, cys)) > foot + 1e-6:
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
    """拼旗 r13：版式 + 底布。inner = 本来要挂的名人堂皮肤（report_skin.Skin，铂金及以上第一名；None = 默认卡 / 黑铁）。
    铂金及以上：织唛 + 冷银细边（report_skin 原画法）。只有 r13 一种画法：旧的四个参数（色板 / 本队最高 / 字标 / 单项）
    仍然收，但只能是 r13 那一组 ARGS（旧调用不用改）；别的值（r5–r12 的设计稿变体，已删）→ ValueError，不静默换成别的卡。"""
    layout = "flag"
    ARGS = ("r8", "A", "game", "r13")
    palette, best, mark, tweak = ARGS
    theme = None                               # 整张卡用 charts 默认主题
    P = PALETTE

    def __init__(self, inner=None, *args, **kw):
        names = ("palette", "best", "mark", "tweak")
        if len(args) > len(names) or set(kw) - set(names):
            raise TypeError(f"FlagSkin(inner, palette, best, mark, tweak) 收到了 {args!r} {kw!r}")
        given = dict(zip(names, args))
        dup = set(given) & set(kw)
        if dup:
            raise TypeError(f"FlagSkin 参数重复：{sorted(dup)}")
        given.update(kw)
        bad = {k: v for k, v in given.items() if v != dict(zip(names, self.ARGS))[k]}
        if bad:
            raise ValueError(f"FlagSkin 只画 r13 {self.ARGS}：设计稿变体已删，不支持 {bad}")
        self.inner = inner
        self.tier = getattr(inner, "tier", None)
        self.tid = "flag:" + (getattr(inner, "tid", None) or "default")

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
        return FlagSkin(fb) if fb is not None else self.inner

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
    cv.gif_tiers = None                                        # 动图档位 = charts.SPIN["fallback"]
    P = PALETTE
    cv.flag = F = {"lose": lose, "fam": fam, "rows": [], "P": P}
    # 钻石（真实的钻石层，report_diamond）：主角行换成称号自己的主角行（D2），版式退成「全部行在左栏」；刊头让出 8u
    inner = getattr(skin, "inner", None)
    dia = bool(inner is not None and getattr(inner, "diamond", False) and inner.is_diamond(cv))
    F["dia"] = dia
    F["game"] = True
    F["tweak"] = "r13"
    H = MAST_H - DIA_GIVE if dia else R8["H"]                  # 钻石卡高紧：横幅不加高
    F["H"] = H
    F["hero_grow"] = hero_grow(F, hero, lang, cv.ty)            # 有称号 + 两行短评：通栏往上长 8u（横幅里的字不动）
    if dia:                                                    # 钻石层读这张画布的页眉高 / 名牌位置（report_skin.head_h、
        cv.head_h = H                                          # report_diamond.plaque_box），不改全局：线上 4 线程同时出图
        cv.plaque_at = (w["margin"][0], 5.0)                   # 名牌挂在横幅左上（字标上方），信息条不让位
    ty = cv.ty
    xs, sm = w["xs"], w["sm"]
    xl, xr = w["margin"]

    # ---- 底：旗底（--bg）
    cv.rect(0, 0, cv.w, cv.h, P["ground"])
    cv.face = P["ground"]
    reserve = 0.0
    if dia:                                                    # 钻石的底色 / 雷达底 / 名牌宽（report_diamond.ground，页眉高 = H）
        from . import report_diamond
        report_diamond.ground(cv, inner.tid, lose)          # 返回的名牌宽不用：名牌在横幅上，信息条不让位
        cv.skin = {"lose": lose, "band": RS.cloth_colors(inner.tid, lose)["band"], "diamond": True}
        F["base"] = tuple(cv.face)

    # ---- 刊头：结果字标量宽 → 横幅 → 字标 → 标题块（有全队一句话：织唛 + 这一句 + 信息条；没有：局面信息）
    word = C._result_word(head, lang)
    mu = R8["mark_u"][lang] * (DIA_MARK if dia else 1.0)       # 钻石：名牌挂在字标上方，字标小一档
    if lose and str(head.get("roast") or "").strip():
        mu *= R8["lose_mark"]                                  # 有一句话时负局字标让位（一句话是输局的标题）
    xk = xl + 10
    max_mark_w = R8["mark_max_w"][lang]
    lay = None
    for _ in range(6):
        lay = _mark_game(word, round(mu * cv.k), lose, lang) if head.get("result") in ("win", "lose") else None
        mw = (lay["ink"][2] - lay["ink"][0]) / cv.k if lay else ty.width(word, mu, "display", ls=1)
        if mw <= max_mark_w:
            break
        mu = max(24.0, mu * max_mark_w / mw * .98)
    F["mark_u"] = mu
    # 整幅横幅（胜 = 亮金 / 负 = 暗藏青），不斜切、不织纹
    xb = max(150.0, xk + mw + 14, (RD_plaque_w(cv, inner.tid) + 22) if dia else 0)
    F["banner_h"] = H                                          # 动效重画横幅那一条要同一个高（report_motion）
    band = _banner(cv, H, lose, P)
    F["band"] = band
    cv.face = band
    mark_cy = H / 2 + 1.0
    if lay:                                            # 左对齐 xk、墨迹垂直中心 mark_cy
        l_, t_, r_, b_ = lay["ink"]
        if dia:                                        # 钻石：墨迹顶在名牌底下 6u，墨迹底不低于横幅下沿上方 8u
            from . import report_diamond
            top = 5.0 + report_diamond.PLAQUE["h"] + 6.0
            mark_cy = min(top + (b_ - t_) / cv.k / 2, H - 8 - (b_ - t_) / cv.k / 2)
        pos = (max(0, round(xk * cv.k) - l_), max(0, round(mark_cy * cv.k - (t_ + b_) / 2)))
        seat = _r13_seat(F)
        if seat:                                               # [r13] 字标墨迹（含描边和厚度）底边留在金框外沿上边之上 3u
            bb = lay["img"].split()[3].getbbox()
            if bb:
                floor = H + HERO_GAP - F["hero_grow"] - seat - R13["mark_gap"]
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
    # 名人堂铂金及以上：织唛缝在信息条右边（同一中线）；钻石：称号名牌（report_diamond.plaque，挂在横幅上）
    if fam and not dia:
        cv.skin = {"lose": lose, "band": band}
        reserve = RS._tag_size(cv, fam, None)[0] + RS.TAG["gap"]
    xm = xr - reserve
    left = xb + 12                                             # 标题块写在横幅上：面色 = 横幅，一句话字号大一档
    cv.face = band
    F["ink"] = _banner_ink(lose)
    F["cap_keep"] = cap_keep(cv, F, xr) if lose else None          # 负局一句话让开织唛（胶囊在信息条中线上，压在一句话那一块里）
    F["slot_args"] = (left, xm, xr, by, base_y)                # 动效重画横幅那一条时原样再调一次 _slot（report_motion）
    _slot(cv, head, lang, left, xm, xr, by, base_y, F, R8["roast_u"])
    cv.face = F.get("base") or P["ground"]
    _r8_hooks(cv, rows)
    if dia:
        return _body_dia(cv, rows, head, lang, curve, d, F, H, compact)

    # ---- 第 1 名通栏
    y_h = H + HERO_GAP
    F["hero"] = (8, y_h - F["hero_grow"], C.WIDE_W - 8, y_h + HERO_H)   # 加高的那一种往上长（下沿不动）
    _hero(cv, hero, rows, d, lang, F, head)

    # ---- 第 2–n 名布带（左栏）
    cap = {"lose": lose} if any(r.get("fame") for r in rows) else None
    y0 = y_h + HERO_H + ROWS_GAP
    rest = [r for r in rows if r is not hero]
    col_r, cl = w["rank_col"][1], w["curve_col"][0]
    g = dict(C._geo_wide(xl, col_r, False), capsule=cap, dims=d, roles=C.ROLE_ABBR[lang], cap_gap=C.CAP_GAP_DIMS, strip=None)
    # [r5] 称号列 87u → 97u（BUGS #3：「Damage Leader in Victory」等 3 个英文称号两行要 87.3–94.3u，默认几何差 0.3–7u 就截断）：
    # 称号列左移 10u（同第 1 名的 150），名字栏右界 146 → 142（名字本来就按宽截断）
    g.update(title_x=ROW_TITLE_X, name_r=ROW_NAME_R, gap_add=R8_ROW_GAP)
    cv.bar_style = {"scored": None, "unscored": BASTE, "w": 2}   # 评分线 = 实线；没计分 = 疏缝
    cv.row_ground = _row_ground
    n_all = max((r.get("n_all") or 0) for r in rows) or 10
    ink_y = C._rows_rift(cv, rest, y0, g, lang, n_all) if rest else y0
    cv.row_ground = None
    F["rows_y"] = (y0, ink_y)
    # ---- 右栏：一整块垫布（和布带同色），曲线和雷达都在上面；几何照 r11（u2fix：不收左右边界，卡高不为垫布加高）
    c = C.curve_view(curve)
    tx = C._tx(lang, True)
    cv.radar_under = _radar_under
    px0 = max(r_[2] for r_ in F["rows"]) + R9C["gutter"] if F["rows"] else cl - R10["pad"]
    F["panel"] = [px0, y0 - 1, F["hero"][2], cv.h]
    cv.rect(px0, y0 - 1, F["hero"][2], cv.h, P["strip"])
    cv.face = P["strip"]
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
        C._plot(cv, c, pg, lang)
        ry = _r9c_snap(F, ybot + d["radar_gap"])               # [r9c] 雷达垫布的上沿落在某条布带的上沿上：雷达块整体挪到那一格
        right = C._team_radar(cv, mine, d["axes"], lang, cl, xr, ry)
    else:
        yy = C._team_radar(cv, mine, d["axes"], lang, cl, xr, y0 + 7)
        right = C._best_list(cv, mine, d["axes"], lang, cl, xr, yy + 30)
    cv.radar_under = None
    cv.col_ink = {"left": ink_y, "right": right}
    # 垫布下沿 = 最后一条布带下沿（右栏更长就包住右栏，留 7u）；卡高照 r11 算（不为垫布加高）：垫布下沿离卡底至少 4u
    bot = max([r_[3] for r_ in F["rows"]] + [right + R10["foot"]])
    bot = min(bot, math.ceil(max(ink_y, right) + 12) - R12["foot_min"])
    F["panel"][3] = bot
    cv.rect(F["panel"][0], bot, F["panel"][2], cv.h, P["ground"])
    F["panel"] = tuple(F["panel"])
    cv.face = P["ground"]                                      # 垫布只是右栏的面：卡外圈描边按旗底配色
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


R8_ROW_GAP = 1.0          # [r8] 布带之间的行距加量（没有布厚）


def _banner(cv, H, lose, P, sweep=None):
    """整幅横幅：三段平涂（胜 = 亮金，负 = r9a 暗藏青）+（胜）一道斜向亮带。返回布面色（cv.face 用）。
    [v1] 横幅往下铺到第 1 名通栏上沿（盖住 8u 旗底缝；胜局有金框时铺到金框外沿上边）：没有 2u 暗线，负局没有底部暗档。
    钻石卡不进 v1：横幅原高，下沿一道 2u 暗线。
    sweep = (dx u, alpha)：只给动效用（report_motion 重画横幅那一条）：静态亮带画完以后再画一道同形状的扫光亮带，平移 dx u、
    不透明度 alpha。None（静态卡）= 原样，一个像素不变。"""
    F = cv.flag
    k = cv.k
    W_, Hb = math.ceil(cv.w * k), math.ceil(H * k)
    bands = R9A["lose_bands"] if lose else R8["win_bands"]
    v1 = not F.get("dia")
    Hp = Hb
    if v1:
        v1_bot = H + HERO_GAP - F.get("hero_grow", 0) - _r13_seat(F)   # 通栏加高时跟着上沿
        Hp = math.ceil(v1_bot * k)
        v1_top = bands[-1][0] * H if lose else H - 2          # 改到的那一段从这里起（负：底部暗档上沿；胜：暗线上沿）
        if lose:
            bands = bands[:-1]
    g = Image.new("RGBA", (W_, Hp))
    for t, col in bands:
        ImageDraw.Draw(g).rectangle([0, round(t * Hb), W_, Hp], fill=col + (255,))
    if not lose:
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
    if not v1:
        cv.rect(0, H - 2, cv.w, H, R9A["lose_rule"] if lose else R8["win_rule"])
    F["banner"] = (0, 0, cv.w, H)
    if v1:
        F["v1"] = (0, v1_top, cv.w, v1_bot)                    # 改到的那一段（u）
    return R9A["stage_lose"] if lose else P["stage_win"]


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
    框和横幅对接；通栏两侧边距在这条线以下是旗底，框的四个外角都是直角、四边一样粗。负局 / 钻石卡 0。"""
    F = F or {}
    return R12["frame"] if not F.get("dia") and not F.get("lose") else 0.0


def _banner_ink(lose):
    if lose:
        return {"text": R8["lose_text"], "text2": R8["lose_text2"], "muted": R8["lose_muted"]}
    return {"text": R8["ink"], "text2": R8["ink"], "muted": R8["ink2"]}


def _r8_hooks(cv, rows):
    """charts 的名次钩子：名次并列写成「=2」（行里和雷达图例同一个写法）。雷达叠放以后每个人都看得见（charts.radar_order）。"""
    seen: dict = {}
    for r in rows:
        if r["scored"] and r.get("rank"):
            seen[r["rank"]] = seen.get(r["rank"], 0) + 1
    tied = {k for k, n in seen.items() if n > 1}
    cv.rank_label = lambda r: f"={r['rank']}" if r.get("rank") in tied else None
    cv.flag["tied"] = sorted(tied)


def RD_plaque_w(cv, tid):
    from . import report_diamond
    return report_diamond.plaque_size(cv, tid)[0]


def _body_dia(cv, rows, head, lang, curve, d, F, H, compact):
    """钻石：所有行在左栏（主角行 = 称号自己的版式，report_diamond.row_hero / row_under / row_deco），其余行照样是布带；
    右栏 = 曲线 + 布样垫雷达（钻石卡不进 u2fix 的整块垫布）。超高 → 主角行不加高（compact）再排一次；还超 → None（按原来的版式 + 钻石画布）。"""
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
    cv.bar_style = {"scored": None, "unscored": BASTE, "w": 2}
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


def _chip(cv, x0, cy, chip):
    """织唛（seam-kit 布标）：lace 布，左端 3u 背面包边、右端燕尾，字 ink 13u。返回 (x0, y0, x1, y1)。"""
    P = cv.flag["P"]
    cu = 13
    cw = cv.ty.width(chip, cu, weight=500) + 14
    y0c, y1c = cy - 10, cy + 10
    cv.poly([(x0, y0c), (x0 + cw, y0c), (x0 + cw - 5, cy), (x0 + cw, y1c), (x0, y1c)], fill=P["lace"])
    cv.rect(x0, y0c, x0 + 3, y1c, P["lace_back"])
    cv.text(x0 + 6, cy, chip, cu, P["ink"], weight=500)
    return x0, y0c, x0 + cw, y1c


def _meta_parts(head):
    return list(head.get("l1") or []), list(head.get("l2") or [])


def roast_layout(ty, roast, lang, tx0, x1, top, bottom, sizes, keep=None, move=None) -> dict:
    """横幅上的一句话（game 负局）：排在 [tx0, x1] × [top, bottom] 里，返回 text_fit_lines 的结果 + "cys"（每行墨迹中线）。
    r13 原排法：逐级字号 text_fit_lines，竖向居中，上下放得下就用。keep = 织唛外框放大安全距（cap_keep；没有织唛 = None）。
    原排法的墨迹碰不到 keep、第一行离「全队」那一行（top）≥ ROAST_TOP_PX → 照原样（逐位不变）。否则按顺序（换了排法的都要
    最后一行墨迹底离横幅下沿 ≥ ROAST_FOOT_PX，给动效的块印留地方）：
    1. 同样几行、同样字号整块往下挪到离 top 正好 ROAST_TOP_PX（只差这一条、又不碰 keep 时）；
    2. roast_fit_clear，字号 = 原排法字号往下到 ROAST_FLOOR（每档先多折行再缩）；
    3. 有胶囊：胶囊挪到「全队」那一行右端（move = (挪过去的 keep, 那一行墨迹的下沿)），一句话同样从原字号排起 → "moved"；
    4. 都不行（句子池里没有，AI 现生成的超长句）：下限以下的字号（胶囊不挪）→ _roast_clear 的兜底。
    结果带 "u0"（原排法字号）；挪了胶囊带 "moved" = True。"""
    for cut in range(len(sizes)):
        fit = text_fit_lines(ty, roast, x1 - tx0, lang, sizes[cut:])
        u = fit["u"]
        lh = round(u * 1.14, 1)
        n = len(fit["lines"])
        cys = [(top + bottom) / 2 + (i - (n - 1) / 2) * lh for i in range(n)]
        if cys[0] - u * .55 >= top and cys[-1] + u * .55 <= bottom:
            break
    gap = ROAST_TOP_PX / C.SCALE
    foot = bottom + ROAST_BOTTOM_PAD - ROAST_FOOT_PX / C.SCALE   # 最后一行墨迹底的下限（只管换了排法的）
    hits = lambda cs, kp: kp and any(_ink_hits(ty, tx0, cy, ln, u, kp) for ln, cy in zip(fit["lines"], cs))   # noqa: E731
    ink_top = _ink_box(ty, fit["lines"][0], u)[1]
    if cys[0] + ink_top >= top + gap - 1e-6 and not hits(cys, keep):
        return dict(fit, cys=cys)
    u0 = u
    if not hits(cys, keep):                                    # 只是离「全队」太近：整块往下挪，字号、断行都不动
        down = [cy + top + gap - (cys[0] + ink_top) for cy in cys]
        if (down[-1] + u * .55 <= bottom + 1e-6 and not hits(down, keep)
                and max(cy + _ink_box(ty, ln, u)[3] for ln, cy in zip(fit["lines"], down)) <= foot + 1e-6):
            return dict(fit, cys=down, anchor="top", u0=u0)
    floor = [v for v in sizes if v <= u0 and v >= ROAST_FLOOR * u0 - 1e-6]
    got = roast_fit_clear(ty, roast, tx0, x1, top, bottom, lang, floor, keep, foot=foot)
    if got:
        return dict(got, u0=u0)
    if keep and move:
        got = roast_fit_clear(ty, roast, tx0, x1, top, bottom, lang, floor, move[0], gap_top=move[1], foot=foot)
        if got:
            return dict(got, u0=u0, moved=True)
    fit = _roast_clear(ty, roast, tx0, x1, top, bottom, lang, [v for v in sizes if v <= u0], keep)
    return dict(fit, u0=u0)


def _roast_clear(ty, roast, tx0, x1, top, bottom, lang, sizes, keep) -> dict:
    """roast_fit_clear（不设下限）；整句怎么都排不下 → 每一行都按胶囊左边的宽排（最小字号，放不下照 _safe_lines 截断），竖向居中。"""
    fit = roast_fit_clear(ty, roast, tx0, x1, top, bottom, lang, sizes, keep)
    if fit is None:
        log.info("一句话排不下（让开织唛 / 离「全队」那一行），按最小字号排：%s", roast)
        right = (keep[0] - tx0) if keep else (x1 - tx0)
        fit = dict(text_fit_lines(ty, roast, right - sizes[-1] * .25, lang, sizes[-1:]), anchor="mid")
        lh = round(fit["u"] * 1.14, 1)
        n = len(fit["lines"])
        fit["cys"] = [(top + bottom) / 2 + (i - (n - 1) / 2) * lh for i in range(n)]
    return fit


def _slot(cv, head, lang, x0, xm, x1, by, base_y, F, sizes=SLOT_U):
    """标题块（写在横幅上，字色 F["ink"]：胜 = 深墨 / 负 = 白）。
    有全队一句话（只在输局）：一句话 = 横幅的标题：织唛「全队」+ 局面信息挪到横幅顶上一行，一句话占满下面（至多两行，
    断点见 text_fit_lines），字号尽量大。
    没有（常态）：局面信息 —— 上一行 15u 对局类型（l1），下一行 26u 时长 · 比分（l2），基线压在字标基线上。
    by = 信息条中线（slot_args 原样带着，这里不用）。"""
    ty = cv.ty
    xs = C.S["wide"]["xs"]
    roast = str(head.get("roast") or "").strip()
    text, text2, muted = F["ink"]["text"], F["ink"]["text2"], F["ink"]["muted"]
    l1, l2 = _meta_parts(head)
    if roast:
        chip = CHIP[lang]["roast"]
        cw = ty.width(chip, 13, weight=500) + 14
        ym = 14.0
        F["chip"] = _chip(cv, x0, ym, chip)                 # 织唛「全队」在这一行最前面，后面是局面信息
        mx = x0 + cw + 8
        meta = ty.fit(" · ".join(l1 + l2), xs, xm - mx, "num", keep=6)
        cv.text(mx, ym, meta, xs, muted, "num")
        F["meta"] = (mx, ym, mx + ty.width(meta, xs, "num"))
        tx0 = x0
        top, bottom = ym + 10.0, F["H"] - ROAST_BOTTOM_PAD
        keep = F.get("cap_keep")
        fit = roast_layout(ty, roast, lang, tx0, x1, top, bottom, sizes, keep, keep and team_move(keep, ym - by, top))
        if fit.get("moved"):
            cv.meta_cy = ym                                # report_skin._tag 在 frame 里按 cv.meta_cy 画织唛
            F["cap_moved"] = True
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
    """这张卡的第 1 名通栏要不要加高（HERO_GROW）：有称号 + 短评两行（通栏往上长，只吃 v1 横幅铺到通栏上沿的那 8u）。钻石卡不加。"""
    if F.get("dia") or not r.get("title"):
        return 0.0
    cm = str(r.get("comment") or "").strip()
    nx, sr = hero_x(F)
    return float(HERO_GROW) if cm and len(hero_cm_lines(ty, cm, lang, sr - nx)) == 2 else 0.0


def hero_x(F=None) -> tuple:
    """第 1 名通栏左列的名字竖线 nx、分数右线 sr（u）。"""
    return 8 + 38, R8["hero_sr"]


def hero_ys(titled: bool, n_cm: int, grown: bool = False) -> dict:
    """第 1 名布片左列各层的中线（离布片上沿，u）。n_cm = 短评行数（0 / 1 / 2）；grown = 通栏加高了（HERO_GROW，有称号 + 两行）。"""
    if titled and n_cm == 2 and grown:
        return dict(HERO_Y2)
    if titled and n_cm == 2:                              # 没加高（HERO_GROW = 0 时）：五层挤进 98u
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
    """第 1 名通栏：胜局 = 金框四边等宽（v2a，外描边 3u）；负局 = 右 3u、下 4u 错位的暗藏青衬布（r9a）；没人计分 = 只有布片。
    然后写字。名字 18u、分数 26u、名次 30u（金）。
    左边五层：名字 | 分数 / 英雄 · 分路 | 全场名次 / 称号（整行宽，放得下一行）/ 短评 / 评分线；没有称号或短评时下面几层上移。"""
    x0, y0, x1, y1 = F["hero"]
    P = F["P"]
    lining = F["lining"] = R9A["lining_lose"] if F["lose"] else P["lining_win"]
    scored = bool(r.get("scored"))
    if not scored:                                            # 没人计分（通栏是没计分的人）：没有第 1 名，不画金框 / 衬布
        cv.rect(x0, y0, x1, y1, P["patch"])
    elif not F["lose"]:                                       # [v2a] 金框四边等宽；[r13] 框色 = 横幅里没有的那一档金，上边贴着金横幅也读得出
        o = R12["frame"]
        lining = F["lining"] = R13["frame_win"]
        cv.rect(x0 - o, y0 - o, x1 + o, y1 + o, lining)
        cv.rect(x0, y0, x1, y1, P["patch"])
        F["frame"] = (x0 - o, y0 - o, x1 + o, y1 + o)
    else:
        cv.rect(x0 + 4, y0 + 4, x1 + 3, y1 + 4, lining)
        cv.rect(x0, y0, x1, y1, P["patch"])
    face = P["patch"]
    cv.face = face
    ty, tx = cv.ty, C.TEXT[lang]
    xs = 13
    U = HERO_U
    text, text2, muted, first = cv.c("text"), cv.c("text2"), cv.c("muted"), P["first"]
    nwt = C.REPORT_FONTS["name_weight"]
    rank_cx = x0 + 18
    nx, sr = hero_x(F)
    hdx = R8["hero_dx"]
    title = r.get("title") or ""
    cm = str(r.get("comment") or "").strip()
    cml = hero_cm_lines(cv.ty, cm, lang, sr - nx) if cm else []
    ys = hero_ys(bool(title), len(cml), y1 - y0 > HERO_H)
    F["hero_y"] = ys
    rl = getattr(cv, "rank_label", None)
    if not scored:                                            # 没人计分（通栏是没计分的人）：名次 / 分数「–」，没有评分缝线
        cv.text(rank_cx, y0 + ys["name"] + 4, "–", U["rank"], muted, "num", 600, "m")
    else:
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
    # 评分线（实线，长度 = 评分；同第 2–5 名）
    a, b, sy = nx, sr, y0 + ys["bar"]
    track = C._mix(P["glint"], C.S["line_strong_a"], face)
    cv.line(a, sy, b, sy, track, 1)
    xe = a + (b - a) * (C._disp(r["total"]) - 3.0) / 13.0 if scored else a
    if xe > a:
        cv.line(a, sy, xe, sy, P["hero_thread"], 2, dash=None)
    # 8 维条放大（右半）
    HD = R8["hero_dims"]
    hd = dict(d, pitch=HD["pitch"], bw=HD["bw"], w=x1 - 12 - hdx, colgap=HD["colgap"], val_w=HD["val_w"])
    bars = C._dimbars(cv, r, hd, hdx, y0 + (y1 - y0 - 4 * HD["pitch"]) / 2 - 1, face, lang)
    cv.row_slots.append({"row": r, "box": (x0, y0, x1, y1), "info": (y0, y0 + ys["cm"] - 8), "name_end": nx + wn,
                         "dims": bars["box"], "spare": bars["spare"], "first": True, "hero": True})
    cv.cm_rows += 0
    cv.face = P["ground"]


def _row_ground(cv, spec):
    """第 2–n 名：每人一块平的布带 + 左端 4u 身份色（没计分 = 灰）；没有剪口 / 布厚 / 缝线 / 毛边。行之间露出旗底。
    钻石卡：布带的面 = 钻石画布的底（称号自己的布，色板的布带不再叠在钻石底上）。"""
    F = cv.flag
    P = F["P"]
    _x0, y0, x1, y1 = spec["box"]
    r = spec["row"]
    X0 = 8
    Y0, Y1 = y0 - 1, y1 + 1
    ok = bool(r["scored"])
    face = F["base"] if F.get("dia") else P["strip"]
    cv.rect(X0, Y0, x1 + 1, Y1, face)
    cv.rect(X0, Y0, X0 + 4, Y1, cv.c(r["color"]) if (ok and r.get("color")) else mix(face, P["fray"], .35))
    F["rows"].append((X0, Y0, x1 + 1, Y1, ok))
    return {"face": face}


def _radar_under(cv, spec):
    """[r9c] 雷达垫在一块布样上：直角，四边对齐卡片网格（_r9c_box）。垫好以后把这一块的像素记下来：动图逐帧重画雷达的小画布照样铺
    （cv.ground_patch），框边上和首帧逐像素一致；cv.ground_key = 这块像素的摘要（雷达状态缓存不和默认卡串）。"""
    P = cv.flag["P"]
    bx0, by0, bx1, by1 = spec["box"]
    x0, x1 = spec["x0"] - 10, spec["x1"] + 2
    y0, y1 = spec["title"][0] + 12, spec["note"][0] - 12
    end = spec.get("end", spec["note"][0] + spec["u"] / 2)            # 雷达块占到哪：叠放时说明上移 20u，块高不变，网格照旧对齐
    x0, x1, y0, y1 = _r9c_box(cv.flag, x0, x1, y0, y1, end - spec["u"] / 2, spec["u"])
    cv.rect(x0, y0, x1, y1, P["swatch"])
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


# ---------------------------------------------------------------- frame：定高之后（钻石画布 / 铂金及以上的织唛和冷银细边）
def frame(cv, w, h, cut):
    F = cv.flag
    if F.get("dia"):                                    # 钻石：页眉构造 / 名牌 / 金属外框 / 贯穿线 / 主角行组合全部由 report_diamond 画
        from . import report_diamond
        tid = cv.ground["tid"]
        report_diamond.canvas(cv, w, h, cut, tid, RS.tokens(tid, F["lose"]), F["lose"])
        cv.line_blend = 0
        return
    if F.get("fam"):                                    # 铂金及以上：织唛 + 冷银细边（report_skin 原画法）
        tok = RS.tokens(F["fam"], F["lose"])
        RS._tag(cv, F["fam"], tok, C.S["wide"]["margin"][1], None)
        RS._metal(cv, w, h, cut)
        cv.line_blend = 0
