"""战报卡动效（实现 PR 2）：r13 拼旗卡的 Discord GIF 换成定稿的两种主拍（George 12-30 定稿 v6h，规格
hof-report-skins/refresh/motion-final-v6/MOTION.md）。只用 PIL。

胜 push：一道 55% 的扫光亮带从左卡框后面进来、扫出右卡框，只画在横幅内框里；「胜利」整组被它推着往右
（8 / 15 / 22 / 28 / 33 / 36 px，每帧 60 ms），亮带在卡里的时候停在 36，亮带走了才回位：28 / 21 / 14 / 8 / 4 / 1 / 0
（ease-out，360 ms）。信息条照样画在亮带上面。
负 c9 块印：全队一句话整句抬到约 1.14、顶点停 200 ms，一帧砸成 1.03 × 0.88 的深压扁（底边支点）+ 下沉 12 px，同一拍字下面
出现硬边深灰 #60677A 挤出块（沿 (0.5, 1) 挤出 1…18 px 的并集，标点不挤出），停住后 18 → 12 → 6 → 0 分三帧退回字里
（每帧 70 ms）。字面每帧都是静态白。

两边：第 0 帧和尾帧 = 静态卡；一圈 LOOP_MS，循环 LOOPS 次后停在静态卡上；只改横幅（内框以外、横幅以下每帧都是静态像素）；
雷达是 PR 1 的静态叠图，这里一个像素不动。

做法：动的东西不在导出图上「抠」，而是照静态卡的画法把横幅那一条重画（report_flag.banner_strip：横幅底 + 扫光亮带 + 字标
平移 + 标题块），再按 charts 出 PNG 的同一种缩放（LANCZOS 2×）缩到导出尺寸。静止状态重画出来的那一条逐像素就是静态卡
（画布上后画的织唛 / 外框明线那几个像素从静态图贴回，见 Motion.fixed）；重画对不上静态卡 → 这张卡不做动效（照 PR 1）。
负局的一句话单独画在一张 L 图上（字层），横幅上不画（底版），每帧把字层缩放 / 下沉后按白色压回底版。

不做动效（照 PR 1 原样）：经典卡 / 总开关关着（SEAMSTRESS_REPORT_FLAG=0 = main 逐字节）、钻石画布（F["dia"]，包括五杀之王
整卡）、没有全队一句话的负局、结果不是胜 / 负、SEAMSTRESS_REPORT_MOTION=0（只回滚动效）、出错（准备、出帧、编码都算）、
负局块印解出来太弱（Slam.weak：抬手 < 1.08、灰块 < 12 px，或者既不压扁也不下沉；真句子池中英 × 有没有胶囊 304 张里 0 张，
对抗文本 78 张里 4 张，都是灰块 < 12）、负局这一句在静态卡里离别的元素就不到 9 px（规格 §3.2 的 9 px 不放宽；真句子池 0 张）、几何求解超过工作量上限（WORK_MAX，数工作单位、不看钟；真句子池 0 张）、动效这一段（准备 + 解几何 + 出帧 + 编码）墙钟超过
WALL_S 秒（SEAMSTRESS_REPORT_MOTION_WALL 可改、0 / off 关；不确定，只是兜底）、两档都超预算（照 PR 1 的动图也放不下才只发静态 PNG）。

负局几何怎么退让（一句话太长、胶囊压在字上）：抬手 s 按「顶点 + 抬手两帧离障碍 ≥ 9 + 3（放不下再按 9）、看得见的字不进胶囊」在支点网格上
解（粗一档给上界的分支定界，结果和全部支点按导出 px 穷举相同），再按 271 下刊头 ΔY ≤ 14 % 封顶（封顶后的 s 照样量过几何）；砸下先保 18 px 灰块、少沉一点（12 → 9 → 6 → 3 → 0），都不行再按原来的下沉减薄灰块。
灰块变薄常常不是离障碍太近，而是刊头亮度：灰块帧（砸下 / 下沉 / 原位）也要 ≤ 14 %，字多、灰块面积大的卡先碰到这条。"""
from __future__ import annotations

import logging
import math
import os
import time

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import charts as C

log = logging.getLogger(__name__)

ENABLED = True                     # 代码常量：False = 动效全关（r13 卡照 PR 1 的扫光 + 停留）
MOTION_ENV = "SEAMSTRESS_REPORT_MOTION"   # 运维开关：0 / off / false / no = 只回滚动效（拼旗卡、叠放雷达照旧）
LOOP_MS = 7000                     # 一圈（规格 §2.1 / §3.3 的时间表就是按 7 000 ms 排的；盲评「每 7 秒一次共 3 次不烦」5/5）
LOOPS = 3                          # NETSCAPE 循环次数：放完停在静态卡上
DROP = 0.92                        # 第 0 档超过预算的 92 % → 第 1 档（lean）；再超 → 照 PR 1 出动图（规格 §5 降档规则；见 gif）
U, SS = C.SCALE, C.SS              # 导出 px / u；画布 px / 导出 px
CLIP = 9                           # 左卡框（x < 9）、上边框（y < 9：外金边 + 线 + 抗锯齿行）每帧是静态像素
CLIP_R = 8                         # 右卡框：x ≥ 导出宽 − 8（含抗锯齿列）每帧是静态像素
TRIM = 6                           # 按列裁着缩放时两侧不用的列数（LANCZOS 2× 的支撑 3 px，多留一倍）
STRAY_MAX = 0                      # 重画的横幅（静止）在内框里、织唛以外和静态卡差几个像素就不做动效
FIX_PAD = 5                        # 织唛（画布上后画的）贴回静态时四周多留几 px（同原型 keep 外扩 5）

WIN = {
    "lead_ms": 450, "step_ms": 60, "band_a": 140,             # 扫光亮带 55 %（140 / 255）；静态那道 20 % 全程不动
    # 每帧扫光亮带前缘（中线高度，导出 px；None = 已出右卡框）和整组位移（px，按 PUSH_MAX 写，推不满的卡按比例缩）
    "leads": (100, 330, 570, 810, 1050, 1290, 1530, 1790, None, None, None, None, None, None),
    "push": (8, 15, 22, 28, 33, 36, 36, 36, 28, 21, 14, 8, 4, 1),
    "push_max": 36, "meta_gap": 6.0,                          # 推到顶：字墨右沿离信息条至少 6u
    "lean": {"leads": (150, 560, 980, 1400, 1820, None, None, None, None, None),
             "push": (10, 20, 30, 37, 40, 31, 22, 14, 8, 3), "push_max": 40},
    "band_keep": 16, "band_min": 300,                         # 亮带画出来的颜色：最常见的 16 种（≥ 300 px）留格
}
PUSH_MAX = WIN["push_max"]
PUSH_PX = WIN["push"]

LOSE = {
    "lead_ms": 500, "ease": (0.4, 0.8), "lift_ms": 70, "apex_ms": 200, "slam_ms": 90, "sink_ms": 90, "home_ms": 200,
    "retract_ms": 70,
    "lean": {"apex_ms": 160, "home_ms": 160},
    "s_cap": 1.15, "lum": 0.14,                               # 抬手上限；顶点帧 271 下刊头 ΔY（编码前）≤ 14 %（硬线 15 %）
    "land": 12,                                               # 砸下 / 下沉往下落最多 12 px
    "squash": ((1.03, 0.88), (1.02, 0.90), (1.02, 0.92), (1.02, 0.94), (1.02, 0.96), (1.03, 0.98), (1.04, 1.0)),
    "block": 18, "block_dx": 0.5, "grey": (0x60, 0x67, 0x7A),  # 灰块：沿 (0.5, 1) 挤出 1 … 18 px，#60677A
    "clear": 9, "pad": 3,                                     # 改到的像素离别的元素 ≥ 9 px；解几何时墨迹再多留 3 px
    "bold_step": 0.05, "stroke_gain": 0.05,
    "punct_h": 0.31, "punct_low": 0.45,                       # 标点不挤出：贴着行底的小连通块（高、宽 < 0.31 行高，顶边在 45 % 以下）
    "grid": (21, 11),
    # 退化下限：解出来的块印太弱（抬不起来、砸不下去、灰块太薄）就不做动效，这张卡照 PR 1 出动图（雷达不动、字标扫光）。
    # 数是压测真句子池（team_roast.json 中英 × 有 / 没有胶囊）定的，见 Slam.weak。解几何改成分支定界以后真句子池 304 张全部
    # 过线（抬手最低 1.082，灰块都是 18 px）；下限留着给对抗文本（整句重复、超长句：灰块 11 px）
    "floor": {"smax": 1.08, "n": 12},
}
BLOCK_N = LOSE["block"]
GREY = LOSE["grey"]


COARSE = 3                         # 解几何时先在 ÷ 3 的粗一档上筛支点


COARSE_R = 2                       # 粗一档量障碍时半径少算几格（「有墨就算」墨迹、障碍各多一圈 + 缩放取整）
# （PR 189 第三轮审查：改成 3 出来的卡逐位相同，粗一档只用来剪枝，少算一格只是更乐观、剪得少；现在 3 会让 r = 9 那一遍的粗一档
# 半径变成 0 格，coarse_sound 不让用，那一遍就不剪枝，结果照样相同，只是工作量（WORK_MAX 数的）多一些。留 2 是推得出来的安全值。）
# 粗一档半径 r / COARSE − COARSE_R 必须 ≥ 1 格：更小时
# max(1, …) 会把半径抬高，粗一档就可能错杀，上界不成立（第三轮审查：need 1 的卡解出 1.085、穷举 1.095）。
# 现在 need 恒为 9（静态卡的余量 < 9 直接退 PR 1），r0 = 12 / 9 → 2 / 1 格；coarse_sound 守着，万一不满足就不剪枝。
COARSE_N = 4                       # 粗一档的 s 二分几次（1 格 = 3 px，再细没有意义；导出 px 那一遍二分 8 次）
# 粗一档的胶囊：整格在胶囊里的格再往里收几格。要收的量（粗格）：看得见的墨迹「有墨就算」最多外扩 (Q − 1) / Q 格、再被放大
# ≤ s_cap 倍（≤ 0.77）+ 粗一档摆位取整 0.5 + 粗一档 BILINEAR 按 127 取的采样 0.5 + 导出 px 那一遍的取整和采样（2 × 0.5 px = 0.33 格）
# ≈ 2.1 格。收 1 格不够（PR 189 第二轮审查：胶囊卡 138 841 次粗拒里 147 次导出 px 放得下）；收 2 格，四项同时顶满的那 0.1 格
# 实际不会凑齐：密扫（tests/test_report_motion 的不变量测试、压测脚本 200 张卡、15 万次粗拒，其中胶囊卡 13.8 万次）0 次错杀。粗一档只会放过、不会错杀是
# solve_lift / drop 能剪枝的前提（剪掉的支点导出 px 也一定不更好）。
KEEP_IN = 2
# 几何求解的工作量上限（确定性：数工作单位，不看钟）。1 单位 = 一次导出 px 的摆放量距离（fits）或一次整帧合成（compose）。
# 真句子池 304 张最多 3 681 单位（几何求解 3 673，中位 370，Linux；PR 193 一句话让开胶囊以前 3 157）；Windows / macOS 光栅化差
# 一两 px，同一张卡能多数 35 %（4 969 也还在下面），所以 WORK_MAX 留 1.6 倍，池里没有一张碰到（逐字节同不限的时候）。超过就不做
# 动效，照 PR 1 出动图（Slam.why = "work …"）。上限只管几何求解：出帧（build）的合成照样记进 self.work（上面的 3 681 / 测试钉的数都含出帧），
# 但出帧阶段超过上限不报错（self._built 之后 spend 不再抛 WorkBudget）；self.work_solve = 解完几何那一刻的数，拿来和 WORK_MAX 比。
WORK_MAX = 6000
# 墙钟上限（秒）：动效这一段（Motion 开始准备 → 解几何 → 出帧 → 编码 GIF）从开始算超过 WALL_S 就不发动效，照 PR 1 出动图
# （PR 183 的扫光 + 停留），记日志。和 WORK_MAX 并存：WORK_MAX 确定、只数几何求解；墙钟不确定（机器忙就慢），兜住出帧、编码和
# 机器本身慢这些 WORK_MAX 数不到的。检查点：每次 spend（量距离 / 合成）、胜局每一帧、每一档出帧前、准备完、每次编码完
# （编码完超了也不发，规则是「整段 ≤ WALL_S 才发」）。PM：p95 超过 6 秒就退回。实测（开发沙盒，4 核 Xeon 2.1 GHz，一次一张）：
# 真句子池 304 张负局动效这一段均值 3.04 s、p95 5.36 s、最长 9.17 s，14 张（都是带胶囊的）会超 6 秒退回；胜局最长 3.91 s。
# 云上机器人那台机器没量。
# 运维开关 SEAMSTRESS_REPORT_MOTION_WALL = 秒数（小数可以）；0 / off / false / no = 不限；没设或认不出 = WALL_S。
WALL_S = 6.0
WALL_ENV = "SEAMSTRESS_REPORT_MOTION_WALL"
_clock = time.monotonic            # 测试换成假钟
LADDER = (1.15, 1.125, 1.1, 1.075, 1.05, 1.025, 1.01)   # 抬手 s 先按这几档从大往小找第一个放得下的，再往上一档二分（放不放得下对 s 不单调）


class WorkBudget(Exception):
    """几何求解超过 WORK_MAX 工作单位。"""


class WallBudget(Exception):
    """动效这一段的墙钟超过 wall_s() 秒。"""


def wall_s() -> float | None:
    """这张卡的墙钟上限（秒；None = 不限）：SEAMSTRESS_REPORT_MOTION_WALL 设了正数就用它，0 / off / false / no → 不限，
    没设或认不出 → WALL_S（WALL_S 也可以是 None / 0 = 不限）。"""
    v = os.environ.get(WALL_ENV)
    if v is not None:
        if C.env_switch(WALL_ENV) is False:
            return None
        try:
            x = float(v.strip())
        except ValueError:
            x = None
        if x is not None and math.isfinite(x):
            return x if x > 0 else None
    return WALL_S if WALL_S and WALL_S > 0 else None


def coarse_sound(r: float) -> bool:
    """粗一档半径 r / COARSE − COARSE_R ≥ 1 格：粗一档只会放过、不会错杀（上界成立）的前提。"""
    return r / COARSE - COARSE_R >= 1


def _pool(m):
    """L 二值图按 COARSE 格「有墨就算」缩小。"""
    q = COARSE
    return _bin(m.resize((max(1, -(-m.width // q)), max(1, -(-m.height // q))), Image.BOX))


def enabled() -> bool:
    return bool(ENABLED) and C.env_switch(MOTION_ENV) is not False


# ---------------------------------------------------------------- 小工具（L 二值图）
def _shift(m, dx: int, dy: int):
    out = Image.new(m.mode, m.size, 0)
    out.paste(m, (dx, dy))
    return out


def grow(m, r: float):
    """L 二值图按欧氏距离 < r 膨胀（离 m 的像素中心距离 < r 的像素都点亮）。r ≤ 0 → 原样。
    「改到的像素离障碍 ≥ r」⇔ 改到的像素 ∧ grow(障碍, r) 为空。按行分解：每一行偏移 dy 是一段横向膨胀，横向膨胀用倍增。"""
    if r <= 0:
        return m.copy()
    r2 = r * r
    R = math.ceil(r)
    cache: dict = {}

    def hgrow(w):
        if w not in cache:
            n, span, cur = 2 * w + 1, 1, m
            while span * 2 <= n:
                cur = ImageChops.lighter(cur, _shift(cur, span, 0))
                span *= 2
            if span < n:
                cur = ImageChops.lighter(cur, _shift(cur, n - span, 0))
            cache[w] = _shift(cur, -w, 0)
        return cache[w]
    out = m.copy()
    for dy in range(-R, R + 1):
        if dy * dy >= r2:
            continue
        w = 0
        while (w + 1) ** 2 + dy * dy < r2:
            w += 1
        out = ImageChops.lighter(out, _shift(hgrow(w), 0, dy))
    return out


_BIN: dict = {}
_LUT_NZ = [255 if v else 0 for v in range(256)]
_LUT_12 = [255 if v > 12 else 0 for v in range(256)]
_LUT_HARD = [255 if v >= 128 else 0 for v in range(256)]        # 灰块：字形 alpha ≥ 128 算实心（硬边）


def _bin(m, t: int = 0):
    if t not in _BIN:
        _BIN[t] = [255 if v > t else 0 for v in range(256)]
    return m.point(_BIN[t])


def _hits(a, b) -> bool:
    """两张同样大的 L 二值图有没有同时点亮的像素。"""
    return ImageChops.multiply(a, b).getbbox() is not None


def _count(m) -> int:
    return m.histogram()[255]


def _cross(m, n: int = 1):
    """L 二值图按十字（4 邻域）膨胀 n 次。"""
    for _ in range(n):
        m = ImageChops.lighter(ImageChops.lighter(m, ImageChops.lighter(_shift(m, 1, 0), _shift(m, -1, 0))),
                               ImageChops.lighter(_shift(m, 0, 1), _shift(m, 0, -1)))
    return m


def _components(m) -> list:
    """L 二值图的 4 连通块：[([(y, x0, x1) 每行的一段], (x0, y0, x1, y1) 框)]。按行取连续段，上下两行的段 x 有重叠就并（并查集）。"""
    import re
    w = m.width
    raw = m.point(_LUT_NZ).tobytes()
    runs, parent, prev = [], [], []
    run_re = re.compile(rb"\xff+")

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for y in range(m.height):
        cur = []
        for mt in run_re.finditer(raw, y * w, (y + 1) * w):
            i = len(runs)
            xa, xb = mt.start() - y * w, mt.end() - y * w
            runs.append((y, xa, xb))
            parent.append(i)
            for j in prev:
                if runs[j][1] < xb and xa < runs[j][2]:
                    ri, rj = find(i), find(j)
                    if ri != rj:
                        parent[ri] = rj
            cur.append(i)
        prev = cur
    groups: dict = {}
    for i in range(len(runs)):
        groups.setdefault(find(i), []).append(runs[i])
    out = []
    for g in groups.values():
        out.append((g, (min(r[1] for r in g), min(r[0] for r in g), max(r[2] for r in g), max(r[0] for r in g) + 1)))
    return sorted(out, key=lambda t: (t[1][1], t[1][0]))


LIN = [((i / 255) / 12.92) if i / 255 <= .04045 else (((i / 255) + .055) / 1.055) ** 2.4 for i in range(256)]


def mean_y(im) -> float:
    """平均相对亮度 Y（线性 sRGB，按直方图算）。"""
    r, g, b = im.convert("RGB").split()
    n = im.width * im.height
    return sum(w * sum(LIN[i] * c for i, c in enumerate(ch.histogram())) for w, ch in ((.2126, r), (.7152, g), (.0722, b))) / n


def head_y(full, head_px: int, w: int = 271) -> float:
    """浏览器式缩放到 271 宽以后刊头（第 1 名卡上沿以上，整宽）的平均 Y。full = 导出尺寸的整帧（至少到 head_px + 40 行）。"""
    hc = min(full.height, head_px + 40)
    sm = full.crop((0, 0, full.width, hc)).resize((w, max(1, round(hc * w / full.width))), Image.LANCZOS)
    return mean_y(sm.crop((0, 0, w, max(1, round(head_px * w / full.width)))))


def boxes_of(diff, gap: int = 24) -> list:
    """改到的像素（L，非 0）→ 几块横条（相邻行隔不到 gap 就并成一块），每块取自己的 x 范围。"""
    bb = diff.getbbox()
    if not bb:
        return []
    w = diff.width
    col = diff.crop((0, bb[1], w, bb[3])).resize((1, bb[3] - bb[1]), Image.BOX)
    spans, y0, last = [], None, None
    for i, v in enumerate(col.tobytes()):
        y = bb[1] + i
        if v:
            if y0 is None:
                y0 = y
            elif y - last > gap:
                spans.append((y0, last + 1))
                y0 = y
            last = y
    if y0 is not None:
        spans.append((y0, last + 1))
    out = []
    for a, b in spans:
        sb = diff.crop((0, a, w, b)).getbbox()
        if sb:
            out.append((sb[0], a, sb[2], b))
    return out


def patches_of(static, frame) -> list:
    """一帧相对静态卡改到的几块：[((x, y), RGB 小图)]（charts._gif_encode 的标志性瞬间协议）。"""
    d = ImageChops.difference(static, frame).convert("L").point(_LUT_NZ)
    return [((x0, y0), frame.crop((x0, y0, x1, y1))) for x0, y0, x1, y1 in boxes_of(d)]


# ---------------------------------------------------------------- 共用
class Motion:
    """一张 r13 卡的动效。kind = "win" / "lose"。frames(tier) → [(导出尺寸 RGB 帧 | None = 静态, ms)]。"""
    kind = ""
    work = 0                                                       # 工作单位（负局几何求解 + 出帧记的数；胜局不记 = 0）

    def __init__(self, cv):
        from . import report_flag as RF
        self.t0 = _clock()
        self.wall = wall_s()
        self.RF = RF
        self.cv = cv
        self.F = F = cv.flag
        self.static = cv.out.convert("RGBA").convert("RGB")       # 同 charts._gif_encode 的 rgb（第 0 帧）
        self.W, self.H = self.static.size
        self.v1_b = round(F["v1"][3] * U) if F.get("v1") else round(F["banner"][3] * U)   # 横幅铺到哪（刊头亮度量到这里）
        # 能改到哪一行：胜 = 横幅铺到的地方（金框外沿上边，字标的厚度和扫光亮带都画到这里）；负 = 横幅原高（下面那 8u 是通栏的托底）
        self.ban_b = self.v1_b if self.kind == "win" else round(F["banner"][3] * U)
        self.rows = SS * (self.v1_b + 8)                            # 重画那一条：画布行数（下面多 8 导出 px，缩放的支撑不碰边）
        self.region = (CLIP, CLIP, self.W - CLIP_R, self.ban_b)
        rest = self.export(RF.banner_strip(cv, self.rows))
        # 画布上后画的东西（织唛 / 外框明线的抗锯齿）：重画那一条里没有 → 这几个像素每帧从静态图贴回
        fixed = ImageChops.difference(rest, self.static.crop((0, 0, self.W, rest.height))).convert("L").point(
            lambda v: 255 if v else 0)
        inner = Image.new("L", fixed.size, 0)                     # 外框明线的抗锯齿只在内框边上 3 px 和右上剪口附近
        inner.paste(255, (CLIP + 3, CLIP + 3, self.W - CLIP_R - 24, self.ban_b))
        self.stray = _count(ImageChops.multiply(fixed, inner))   # 别处对不上 = 重画不忠实（织唛框里的除外，见下）
        tag = getattr(cv, "skin_tag", None)
        self.keep = [] if not tag else [(round(tag["box"][0] * U) - FIX_PAD, round(tag["box"][1] * U) - FIX_PAD,
                                         round(tag["box"][2] * U) + FIX_PAD, round((tag["box"][3] + 2) * U) + FIX_PAD)]
        for kb in self.keep:                                       # 织唛框里对不上的不算（先减、再把整框记成后画的：原来先涂满
            self.stray -= _count(ImageChops.multiply(fixed.crop(kb), inner.crop(kb)))   # 再减，减掉整框面积，胶囊卡 stray < 0）
            fixed.paste(255, kb)
        self.fixed = fixed
        self.fixed_px = _count(fixed.crop(self.region))
        m = Image.new("L", (self.W, rest.height), 0)              # 能改的地方 = 内框 ∧ 不是后画的
        m.paste(255, self.region)
        self.live = ImageChops.subtract(m, fixed)
        self.gif_colors: list = []

    def elapsed(self) -> float:
        return _clock() - self.t0

    def check_wall(self) -> None:
        """墙钟超过 self.wall 秒 → WallBudget（这张卡照 PR 1）。正好等于不算超。"""
        if self.wall is not None and self.elapsed() > self.wall:
            raise WallBudget(f"wall {self.elapsed():.2f} s > {self.wall:g} s")

    def export(self, strip, x0: int = 0, x1: int | None = None):
        """画布那一条（或它的 x0 … x1 画布列，偶数对齐）→ 导出尺寸 RGB（和 charts 出 PNG 同一种缩放）。"""
        x1 = strip.width if x1 is None else x1
        sub = strip if (x0, x1) == (0, strip.width) else strip.crop((x0, 0, x1, strip.height))
        return sub.resize(((x1 - x0) // SS, strip.height // SS), Image.LANCZOS).convert("RGB")

    def put(self, part, x: int = 0):
        """part（导出尺寸、从第 0 行起、从 x 列起的一块）按 live 贴到静态卡上 → 整帧。part 不是从整幅的边起的那一侧
        去掉 TRIM 列（缩放的支撑碰到了裁边，那几列和整幅缩放不一样）。"""
        fr = self.static.copy()
        a = 0 if x == 0 else TRIM
        b = part.width if x + part.width >= self.W else part.width - TRIM
        b = min(b, self.W - x)
        fr.paste(part.crop((a, 0, b, self.ban_b)), (x + a, 0), self.live.crop((x + a, 0, x + b, self.ban_b)))
        return fr

    def plan(self, tier: int) -> list:
        """charts 的时间线：[(None, None | ("sig", "x", i), ms)]，一圈 LOOP_MS；首尾是静态卡。self.seq[tier] 和 i 对应。"""
        seq = self.tier_seq(tier)
        out, used = [], 0
        for i, (fr, d) in enumerate(seq):
            out.append((None, None if fr is None else ("sig", "x", i), d))
            used += d
        out.append((None, None, LOOP_MS - used))
        return out

    def patches(self, i: int) -> list:
        return self.parts[self.tier][i]

    def tier_seq(self, tier: int) -> list:
        """这一档的帧（第 1 档只在第 0 档放不下时才画）。"""
        if tier not in self.seq:
            self.check_wall()
            self.seq[tier] = self.frames(tier)
            self.parts[tier] = [patches_of(self.static, fr) if fr is not None else [] for fr, _d in self.seq[tier]]
        return self.seq[tier]

    def build(self) -> None:
        self.seq, self.parts = {}, {}
        self.tier_seq(0)
        self.tier = 0


# ---------------------------------------------------------------- 胜 push
class Push(Motion):
    kind = "win"

    def __init__(self, cv):
        super().__init__(cv)
        F, mk = self.F, cv.mark
        bb = mk["img"].getchannel("A").getbbox()
        self.ink = tuple(v / SS for v in (mk["pos"][0] + bb[0], mk["pos"][1] + bb[1], mk["pos"][0] + bb[2], mk["pos"][1] + bb[3]))
        meta_l = F["meta"][0] * U
        self.gap_r = int(meta_l - WIN["meta_gap"] * U - math.floor(self.ink[2]))
        self.P = max(0, min(PUSH_MAX, self.gap_r))
        self.lead0 = (cv.w * .50 + 59) * U                         # 静态亮带前缘（中线高度，导出 px）
        self.mx = (mk["pos"][0], mk["pos"][0] + mk["img"].width)   # 字标图层的画布列
        self.build()
        self.gif_colors = self.band_colors()

    def schedule(self, tier: int) -> list:
        """[(扫光亮带前缘 | None, 整组 dx px, ms)]（不含首尾的静态卡）。"""
        t = WIN if tier == 0 else WIN["lean"]
        k = min(1.0, self.P / t["push_max"])
        return [(L, int(round(g * k)), WIN["step_ms"]) for L, g in zip(t["leads"], t["push"])]

    def band_poly(self, lead: float, k: float = U) -> list:
        """扫光亮带（横幅原高那一段）的平行四边形，坐标 × k（U = 导出 px，cv.k = 画布 px）。"""
        x2 = self.cv.w * .50 + (lead - self.lead0) / U
        Hb = self.F["banner"][3] * k
        return [((x2 + 30) * k, 0), ((x2 + 74) * k, 0), ((x2 + 44) * k, Hb), (x2 * k, Hb)]

    def frame(self, lead, dx: int):
        if lead is None and not dx:
            return None
        self.check_wall()
        sweep = None if lead is None else ((lead - self.lead0) / U, WIN["band_a"])
        cv, k = self.cv, self.cv.k
        cols = [self.mx[0], self.mx[1] + SS * dx]
        if lead is not None:
            xs = [x for x, _y in self.band_poly(lead, k)]
            cols += [min(xs) - 4 * k, max(xs)]
        x0 = max(0, (int(min(cols)) - 24) // 2 * 2)
        x1 = min(cv.img.width, (int(math.ceil(max(cols))) + 25) // 2 * 2)
        strip = self.RF.banner_strip(cv, self.rows, sweep=sweep, mark_dx=SS * dx)
        return self.put(self.export(strip, x0, x1), x0 // SS)

    def frames(self, tier: int) -> list:
        return [(None, WIN["lead_ms"])] + [(self.frame(L, g), d) for L, g, d in self.schedule(tier)]

    def band_colors(self) -> list:
        """扫光亮带画出来的颜色（横幅底 / 金面 / 描边 / 信息条被亮带提亮后的颜色）：第 0 档每一帧亮带形状里、和静态不同的像素，
        最常见的 band_keep 种（≥ band_min px）。不留格时共用调色板里挤不进去，亮带被量化成暗一档的金色（原型 G1）。"""
        cnt: dict = {}
        for (fr, _d), (L, _g, _d2) in zip(self.seq[0][1:], self.schedule(0)):
            if fr is None or L is None:
                continue
            m = Image.new("L", (self.W, self.ban_b), 0)
            ImageDraw.Draw(m).polygon(self.band_poly(L), fill=255)
            d = ImageChops.difference(fr.crop((0, 0, self.W, self.ban_b)), self.static.crop((0, 0, self.W, self.ban_b)))
            m = ImageChops.multiply(m, d.convert("L").point(_LUT_NZ))
            bb = m.getbbox()
            if not bb:
                continue
            c = fr.crop(bb).convert("RGBA")
            c.putalpha(m.crop(bb))
            for n, col in c.getcolors(1 << 22) or []:
                if col[3] == 255:
                    cnt[col[:3]] = cnt.get(col[:3], 0) + n
        top = sorted(cnt.items(), key=lambda t: (-t[1], t[0]))[:WIN["band_keep"]]
        return [c for c, n in top if n >= WIN["band_min"]]


# ---------------------------------------------------------------- 负 c9 块印
class Slam(Motion):
    kind = "lose"

    def __init__(self, cv):
        super().__init__(cv)
        F = self.F
        self.fg = tuple(F["ink"]["text"])
        self.bg = tuple(F["band"])
        k = cv.k
        # 字层：一句话画在 L 图上（画布 px）→ 缩到导出尺寸；底版 = 同一条横幅不画这一句
        lay = Image.new("L", (cv.img.width, self.rows), 0)
        plate = self.RF.banner_strip(cv, self.rows, roast_to=ImageDraw.Draw(lay))
        self.plate = self.static.copy()
        self.plate.paste(self.export(plate).crop((0, 0, self.W, self.ban_b)), (0, 0), self.live.crop((0, 0, self.W, self.ban_b)))
        a = lay.resize((self.W, self.rows // SS), Image.LANCZOS)
        a.paste(0, (0, self.ban_b, self.W, a.height))
        bb = a.getbbox()
        if not bb:
            raise ValueError("一句话的字层是空的")
        sl = F["slot"]
        top_u = sl["cys"][0] - .64 * sl["u"]
        self.box = (max(0, bb[0] - 6), max(0, min(bb[1] - 6, math.floor(top_u * U))), min(self.W, bb[2] + 6),
                    max(bb[3] + 6, self.ban_b - 4 * U))
        self.box = (self.box[0], self.box[1], self.box[2], min(self.box[3], self.ban_b))
        self.A = a.crop(self.box)                                  # 字面 alpha（导出 px，box 坐标）
        pm, self.punct = self._punct(cv, k)
        self.Anp = ImageChops.subtract(self.A, pm.crop(self.box))  # 不含标点：只拿来做灰块
        self.pm = pm.crop(self.box)
        # 障碍：横幅里除了这一句以外的所有墨迹（字标、织唛「全队」、信息条、卡框线）+ 横幅下沿以下 + 卡右内沿以右 + 第 1 名卡
        base = self.export(self.RF.banner_strip(cv, self.rows, plain=True)).crop((0, 0, self.W, self.ban_b))
        other = self.plate.crop((0, 0, self.W, self.ban_b))
        ink = ImageChops.difference(other, base).convert("L").point(_LUT_12)
        for kb in self.keep:                                       # 胶囊（织唛）：不当障碍，但看得见的字不许进去
            ink.paste(0, kb)
        hy = round(F["hero"][2] * U)
        obs = Image.new("L", (self.W, self.ban_b + 40), 255)
        obs.paste(ink, (0, 0))
        obs.paste(255, (hy, 0, self.W, obs.height))
        self.obs = obs
        self.keep_m = Image.new("L", obs.size, 0)
        for kb in self.keep:
            self.keep_m.paste(255, kb)
        self.ink_m = _bin(self.A, 8)
        vis = self.ink_m.copy()
        for kb in self.keep:
            vis.paste(0, (kb[0] - self.box[0], kb[1] - self.box[1], kb[2] - self.box[0], kb[3] - self.box[1]))
        self.vis_m = vis
        self._g: dict = {}
        self._last = None
        self.work = 0
        # 这一句（外扩 2 px：抗锯齿边，字一动这些像素就变）静止时离障碍多远。规格 §3.2：改到的像素离障碍 ≥ 9 px，
        # 静态卡里就不到 9 px 的卡（字一挪开原位就改了）不做动效，照 PR 1（PR 189 第三轮审查：原来 need = min(9, 余量)
        # 悄悄放宽到 5 px / 1 px，还让粗一档的上界失效）。clear0 = 1 … 9（9 = 够）；need 恒为 9。
        er = grow(_bin(self.A, 8), 2.5)
        erf = Image.new("L", obs.size, 0)
        erf.paste(er, self.box[:2])
        self.need = LOSE["clear"]
        self.clear0 = self.need
        while self.clear0 > 0 and _hits(erf, self.grown(self.clear0)):
            self.clear0 -= 1
        self.r0 = self.need + LOSE["pad"]
        if self.clear0 < self.need:
            self.why = f"static clearance {self.clear0} < {self.need}"
            return
        self.y0 = head_y(self.static, self.v1_b)
        try:
            self.solve()
        except WorkBudget:
            self.why = f"work {self.work} > {WORK_MAX}"
            return
        self.why = self.weak()
        if self.why:                                               # 太弱：不出帧（prepare 照 PR 1）
            return
        self.work_solve = self.work                                # 几何求解用了多少（和 WORK_MAX 比的就是它）
        self._built = True                                         # 出帧（build）的合成照样记数，但不再因为 WORK_MAX 抛错
        self.build()
        self.gif_colors = self.colors()

    # ---------------- 标点
    def _punct(self, cv, k):
        """贴着行底的小标点（规格 §3.2）：整句字层（alpha > 40，十字膨胀 1 px）里的 4 连通块，高、宽都 < punct_h 行高、顶边在
        所在那一行 punct_low 高度以下的才算（「。，、. ,」，以及「！？!?：;」下面那一点；英文小写 o、u 约 0.34 行高不算）。
        它的像素（十字膨胀 2 px 再和墨迹取交，再整体膨胀 2 px 和字层取交：整块标点含抗锯齿边）→ L 图（导出 px，整幅坐标，
        到横幅底）。另返回找到的块（导出 px）。"""
        sl = self.F["slot"]
        u = sl["u"]
        lines = [((cy - .64 * u) * U, (cy + .62 * u) * U) for cy in sl["cys"]]       # 行框：cy − .64u … cy + .62u
        bx, by = self.box[:2]
        a40 = self.A.point(_BIN.setdefault(40, [255 if v > 40 else 0 for v in range(256)]))
        found, pm = [], Image.new("L", self.A.size, 0)
        for comp, (x0, y0, x1, y1) in _components(_cross(a40)):
            cy = (y0 + y1) / 2 + by
            top, bot = min(lines, key=lambda t: 0 if t[0] <= cy < t[1] else min(abs(cy - t[0]), abs(cy - t[1])))
            lh = bot - top
            if (y1 - y0) < LOSE["punct_h"] * lh and (x1 - x0) < LOSE["punct_h"] * lh and y0 + by > top + LOSE["punct_low"] * lh:
                m = Image.new("L", self.A.size, 0)
                for y, xa, xb in comp:
                    m.paste(255, (xa, y, xb, y + 1))
                pm = ImageChops.lighter(pm, ImageChops.lighter(ImageChops.multiply(_cross(m, 2), a40), m))
                found.append((x0 + bx, y0 + by, x1 + bx, y1 + by))
        pm = ImageChops.multiply(_cross(pm, 2), _bin(self.A))
        out = Image.new("L", (self.W, self.ban_b), 0)
        out.paste(pm, self.box[:2])
        return out, found

    # ---------------- 几何
    def spend(self, n: int = 1) -> None:
        """记工作量（导出 px 的一次量距离 / 一次整帧合成）。几何求解阶段超过 WORK_MAX（正好等于不算超）→ WorkBudget（这张卡照
        PR 1）；出帧阶段（self._built）照样记进 self.work，但不抛。墙钟每次都查（两个阶段都算，超了 → WallBudget）。"""
        self.work += n
        if self.work > WORK_MAX and not getattr(self, "_built", False):
            raise WorkBudget(self.work)
        self.check_wall()

    def grown(self, r: float):
        if r not in self._g:
            self._g[r] = grow(self.obs, r)
        return self._g[r]

    def placed(self, m, sx, sy, P, dy=0, resample=Image.BILINEAR, box=None):
        """m（box 坐标的 L 图）以 P 为支点缩放 (sx, sy)、下移 dy → (缩放后的图, 左上角导出 px)。"""
        b = self.box if box is None else box
        if abs(sx - 1) > 1e-4 or abs(sy - 1) > 1e-4:
            m = m.resize((max(1, round(m.width * sx)), max(1, round(m.height * sy))), resample)
            pos = (round(P[0] + (b[0] - P[0]) * sx), round(P[1] + (b[1] - P[1]) * sy))
        else:
            pos = (b[0], b[1])
        return m, (pos[0], pos[1] + round(dy))

    def coarse_init(self) -> None:
        """粗一档（÷ Q，按格「有墨就算」）的墨迹 / 障碍 / 胶囊：支点网格先在这一档上筛，选中的再按导出 px 验。
        胶囊反过来按「整格都在胶囊里」取，再往里收 KEEP_IN 格：看得见的墨迹「有墨就算」多出来的那一圈、缩放取整的误差都抵掉，
        粗一档撞到胶囊 ⇒ 导出 px 也撞到（粗一档只会放过、不会错杀，tests/test_report_motion 逐支点逐 s 量过）。"""
        q = COARSE
        self.box_c = tuple(v / q for v in self.box)
        self.ink_c, self.vis_c = _pool(self.ink_m), _pool(self.vis_m)
        self.obs_c = _pool(self.obs)
        self.keep_c = Image.new("L", self.obs_c.size, 0)
        for x0, y0, x1, y1 in self.keep:
            c = (-(-x0 // q) + KEEP_IN, -(-y0 // q) + KEEP_IN, x1 // q - KEEP_IN, y1 // q - KEEP_IN)
            if c[2] > c[0] and c[3] > c[1]:
                self.keep_c.paste(255, c)

    def fits(self, sx, sy, P, dy=0, r=None, coarse=False) -> bool:
        """墨迹（缩放 / 下沉后）离障碍 ≥ r（默认 need + pad），看得见的墨迹不进胶囊。coarse：在粗一档上量
        （半径少算两格，抵掉「有墨就算」两边各多出来的那一圈：粗一档只会放过、不会错杀；最后都按导出 px 再验一遍）。"""
        r = self.r0 if r is None else r
        if coarse:
            q = COARSE
            ink, vis, keep, box = self.ink_c, self.vis_c, self.keep_c, self.box_c
            if not coarse_sound(r):                             # 守着：半径不到 1 格，粗一档可能错杀（调用方应该先看 coarse_sound）
                raise AssertionError(f"coarse radius {r} / {q} - {COARSE_R} < 1")
            key = ("c", r)
            if key not in self._g:
                self._g[key] = grow(self.obs_c, r / q - COARSE_R)
            g = self._g[key]
            P, dy = (P[0] / q, P[1] / q), dy / q
        else:
            ink, vis, keep, box = self.ink_m, self.vis_m, self.keep_m, None
            g = self.grown(r)
            self.spend()
        tk = (sx, sy, P, dy, coarse)                           # 同一个变换换几个 r 连着量（余量）：缩放后的墨迹 / 胶囊判定只算一次
        last = self._last
        if last is None or last[0] != tk:
            last = self._last = [tk, None, None, None]
        if self.keep:                                          # 胶囊先量（和 r 无关，一个变换只量一次）：贴着胶囊的卡，粗一档放过、
            if last[3] is None:                                # 导出 px 拒掉的几乎都是胶囊，先量它省一次缩放
                v, vp = self.placed(vis, sx, sy, P, dy, box=box)
                v = _bin(v, 127)
                last[3] = not _hits(v, keep.crop((vp[0], vp[1], vp[0] + v.width, vp[1] + v.height)))
            if not last[3]:
                return False
        if last[1] is None:
            m, pos = self.placed(ink, sx, sy, P, dy, box=box)
            last[1], last[2] = _bin(m, 127), pos               # 缩放后的二值墨迹：按像素中心取（同原型的逐点变换，不多一圈）
        m, (x0, y0) = last[1], last[2]
        if x0 < 0 or y0 < 0 or x0 + m.width > g.width or y0 + m.height > g.height:
            return False
        return not _hits(m, g.crop((x0, y0, x0 + m.width, y0 + m.height)))

    def grid(self):
        bb = self.ink_m.getbbox()
        x0, y0, x1, y1 = (bb[0] + self.box[0], bb[1] + self.box[1], bb[2] + self.box[0], bb[3] + self.box[1])
        nx, ny = LOSE["grid"]
        for i in range(nx):
            for j in range(ny):
                f = (i / (nx - 1), j / (ny - 1))
                yield f, (x0 + f[0] * (x1 - x0), y0 + f[1] * (y1 - y0))

    def lift(self, P, hi: float, coarse: bool, n: int = 8, bound: bool = False) -> float:
        """这个支点上最大的 s（≤ hi；顶点和抬手两帧都要放得下）。放不放得下对 s 不单调（胶囊、凹进去的障碍：s 大一点反而
        放得下），所以不从 1 往上二分：先按 LADDER 从大往小找第一个放得下的档，再在它和上一档之间二分；返回的 s 一定量过、
        放得下。哪一档都放不下 → 1.0（这个支点不抬）。
        bound：返回的不是 s，而是同一个支点、同一个 hi 按导出 px 解出来的 s 的上界（粗一档用：粗一档只会放过、不会错杀 ⇒
        导出 px 放得下的档粗一档也放得下，所以导出 px 停的档不会比粗一档高；同一档里两边二分的中点一样，直到导出 px 第一次
        说放不下，此后它的区间整个在粗一档的下界以下；粗一档少分几次，导出 px 的结果也落在粗一档最后那个区间里 ⇒ 上界 =
        粗一档最后的区间上沿，第一档 hi 就放得下时 = hi，哪一档都放不下时 = 1.0）。"""
        ease = LOSE["ease"]
        ok = lambda s: self.fits(s, s, P, coarse=coarse) and all(                       # noqa: E731
            self.fits(1 + e * (s - 1), 1 + e * (s - 1), P, coarse=coarse) for e in ease)
        up = None
        for v in [hi] + [v for v in LADDER if v < hi - 1e-9]:
            if ok(v):
                lo = v
                break
            up = v
        else:
            return 1.0
        if up is None:
            return lo
        for _ in range(n):
            mid = (lo + up) / 2
            lo, up = (mid, up) if ok(mid) else (lo, mid)
        if bound:
            return up
        s = math.floor(lo * 1000) / 1000
        return s if s >= lo or ok(s) else math.floor(v * 1000) / 1000

    def solve(self) -> None:
        self.coarse_init()
        best = None
        for r0 in (self.need + LOSE["pad"], self.need):              # 先留 pad 的余量；静止时就贴着 need 的卡只按 need 量
            self.r0 = r0
            best = self.solve_lift()
            if best is not None:
                break
        if best is None:                                           # 哪个支点都放不大：不抬（s = 1，支点取墨迹框中心），照样砸下
            bb = self.ink_m.getbbox()
            best = ((1.0, 0, 0), (self.box[0] + (bb[0] + bb[2]) / 2, self.box[1] + (bb[1] + bb[3]) / 2))
        self.pivot, s = best[1], best[0][0]
        self.smax_geo = s
        self.smax = self.lum_cap(s) if s > 1.0 else 1.0
        fl = LOSE["floor"]
        if fl and self.smax < fl["smax"]:                          # 抬不起来：反正不做动效（weak），砸下那几拍不用解
            self.sq, self.sq_pivot, self.land, self.n = (1.0, 1.0), self.pivot, 0, 0
            return
        self.solve_drop()

    def room(self, s, P, coarse: bool = False) -> int:
        """顶点帧（s，支点 P）的余量：r0 + room 放得下、r0 + room + 1 放不下（0 … 16；r0 都放不下 = −1）。r 越大越难放（单调），
        按 1 px 二分。coarse：粗一档量（只会放过 ⇒ 粗一档的余量 ≥ 导出 px 的余量，是它的上界）。"""
        base, lo, hi = self.r0, 0, 16
        if not self.fits(s, s, P, r=base, coarse=coarse):
            return -1
        if self.fits(s, s, P, r=base + hi, coarse=coarse):
            return hi
        while hi - lo > 1:
            mid = (lo + hi) // 2
            lo, hi = (mid, hi) if self.fits(s, s, P, r=base + mid, coarse=coarse) else (lo, mid)
        return lo

    def solve_lift(self):
        """抬手：支点取墨迹框里 21 × 11 个点，每点解最大的 s（封顶 s_cap，抬手两帧也要放得下），取 (s, 余量, 居中, 网格序) 最大的
        支点。分支定界：先在粗一档上给每个支点算 s 的上界（lift(bound=True)）和这个上界处余量的上界，按上界从大往小逐个按
        导出 px 解，上界已经比解到的最好还差就停。粗一档只会放过、不会错杀 ⇒ 剪掉的支点导出 px 也不会更好：结果和 231 个支点
        全按导出 px 解（fine-only 穷举）逐位相同（PR 189 第二轮审查：只验前 12 + 6 个粗一档候选时，真句子池 8 张卡错过了
        1.10–1.13 的支点，最好的那个排在粗一档第 62 名）。"""
        cap = LOSE["s_cap"]
        cand = []
        sound = coarse_sound(self.r0)                              # need 恒为 9 → 一定成立；不成立就不剪枝（上界 = 封顶、余量 16）
        for i, (f, P) in enumerate(self.grid()):
            if not sound:
                cand.append(((cap, 16, -abs(f[0] - .5) - abs(f[1] - .5), -i), P))
                continue
            ub = self.lift(P, cap, True, COARSE_N, bound=True)
            if ub <= 1.0 + 1e-3:                                   # 粗一档都抬不起来 ⇒ 导出 px 也抬不起来
                continue
            # 余量的上界只在 s = ub 处成立；导出 px 的 s < ub 时反正比上界那一档差，不影响按字典序剪枝
            cand.append(((ub, self.room(ub, P, coarse=True), -abs(f[0] - .5) - abs(f[1] - .5), -i), P))
        cand.sort(key=lambda t: t[0], reverse=True)
        best = None
        self.fine_n = 0                                            # 按导出 px 解了几个支点（压测 / 测试看剪枝）
        for key, P in cand:
            if best is not None and key < best[0]:                 # 上界已经不如解到的最好：后面的只会更差
                break
            self.fine_n += 1
            s = self.lift(P, cap, False)
            if s <= 1.0 + 1e-3 or (best is not None and s < best[0][0]):
                continue
            k2 = (s, self.room(s, P), key[2], key[3])
            if best is None or k2 > best[0]:
                best = (k2, P)
        return best

    def solve_drop(self) -> None:
        # 下沉：12, 11, … 0 里第一个放得下的（整句平移）；压扁：按表依次取第一个有支点放得下的（底边优先、再水平居中）
        bx = (self.box[0], self.box[1])
        land0 = next(d for d in range(LOSE["land"], -1, -1) if self.fits(1.0, 1.0, bx, d))
        self.w0 = self.stroke(self.static)
        # 灰块（George 选的 18 px）优先：带灰块的三帧放不下 → 先少沉一点（12 → 9 → 6 → 3 → 0），都不行再按原来的下沉减薄灰块
        for land in sorted({land0} | {d for d in (9, 6, 3, 0) if d < land0}, reverse=True):
            self.drop(land)
            if self.block_ok(BLOCK_N):
                self.n = BLOCK_N
                return
        self.drop(land0)
        self.n = BLOCK_N
        low = LOSE["floor"]["n"] if LOSE["floor"] else 1          # 薄过退化下限就不做动效（weak），不用再往下试
        while self.n >= low and not self.block_ok(self.n):
            self.n -= 1

    def drop(self, land: int) -> None:
        """下沉 land px 的砸下 / 下沉两帧：压扁按表依次取第一个有支点放得下的；支点按规格的「底边支点」优先（网格最下一排
        先，再水平居中，同原型 solve_squash 的 key），这一排都放不下才往上一排找。每个支点先过粗一档（只会放过、不会错杀），
        过了再按导出 px 验，按顺序第一个放得下的就是（PR 189 第二轮审查：原来只验粗一档放过的前 12 个）。两帧各解加粗。
        已知的限制（只影响最优，不影响安全）：压扁 sy < 1 时粗一档按 BILINEAR 缩、再按 127 取，一格宽的细笔画可能被摊开到
        相邻格里，粗一档偶尔会拒掉导出 px 其实放得下的支点（第三轮审查找到过）。这时选中的是顺序靠后的支点或者浅一档的压扁；
        选中的那个一定按导出 px 量过，灰块帧还要过 block_ok（改到的像素 ≥ 9 px），出去的帧照样合规。"""
        self.land = land
        pts = sorted(self.grid(), key=lambda t: (-t[0][1], abs(t[0][0] - .5)))
        self.sq, self.sq_pivot = None, None
        sound = coarse_sound(self.r0)
        for sq in LOSE["squash"]:
            hit = next((P for f, P in pts if (not sound or self.fits(sq[0], sq[1], P, land, coarse=True)) and self.fits(sq[0], sq[1], P, land)), None)
            if hit is not None:
                self.sq, self.sq_pivot = sq, hit
                break
        if self.sq is None:
            self.sq, self.sq_pivot = (1.0, 1.0), self.pivot
        self.bold_sq = self.solve_bold(dict(sx=self.sq[0], sy=self.sq[1], P=self.sq_pivot, dy=land))
        self.bold_sink = self.solve_bold(dict(sx=1.0, dy=land))

    def weak(self) -> str | None:
        """块印弱到没意思（→ 这张卡不做动效，照 PR 1）：抬手 < floor smax、灰块 < floor n px，或者既没有压扁也没有下沉
        （砸下那一拍只剩灰块）。→ 原因 | None。"""
        fl = LOSE["floor"]
        if not fl:
            return None
        if self.smax < fl["smax"]:
            return f"smax {self.smax:.3f} < {fl['smax']}"
        if self.n < fl["n"]:
            return f"n {self.n} < {fl['n']}"
        if self.sq == (1.0, 1.0) and not self.land:
            return "no squash, land 0"
        return None

    def lum_dy(self, **p) -> float:
        return head_y(self.compose(**p) or self.static, self.v1_b) / self.y0 - 1

    def lum_cap(self, s: float) -> float:
        """白字整块放大会让刊头变亮：顶点帧 271 下刊头 ΔY 超过 lum 就把 s 往下二分到亮度的上限，再在这个上限以下按同一条
        量过的路（lift：顶点 + 抬手两帧都放得下）重解（放不放得下对 s 不单调：亮度压下来的 s 不一定放得下）。返回的 s 一定
        量过几何、亮度也 ≤ lum；一档都放不下 → 1.0。"""
        lim = LOSE["lum"]
        if self.lum_dy(sx=s, P=self.pivot) <= lim:
            return s
        hi = s
        while hi > 1.0 + 1e-3:
            lo, up = 1.0, hi
            for _ in range(9):
                mid = (lo + up) / 2
                lo, up = (mid, up) if self.lum_dy(sx=mid, P=self.pivot) <= lim else (lo, mid)
            hi = math.floor(lo * 1000) / 1000
            got = self.lift(self.pivot, hi, False) if hi > 1.0 + 1e-3 else 1.0
            if got <= 1.0 + 1e-3 or self.lum_dy(sx=got, P=self.pivot) <= lim:
                return got if got > 1.0 + 1e-3 else 1.0
            hi = got - 0.001                                       # 亮度对 s 也不一定单调：重解出来的又亮了 → 再往下
        return 1.0

    def stroke(self, im) -> float:
        """笔画宽（导出 px）= 2 × 面积 / 周长；面积 = 这一句框里离字面色比离底版近的像素（胶囊、别的墨迹不算）。"""
        b = (max(0, self.box[0] - 40), max(0, self.box[1] - 10), min(self.W, self.box[2] + 40), self.ban_b)
        g = im.crop(b).getchannel("G")
        p = self.plate.crop(b).getchannel("G")
        d = ImageChops.subtract(g, p)
        t = ImageChops.subtract(Image.new("L", g.size, self.fg[1]), p)
        from PIL import ImageMath
        m = ImageMath.lambda_eval(lambda a: (a["d"] * 2 > a["t"]) * 255, d=d, t=t).convert("L")
        o = self.obs.crop(b)
        m = ImageChops.subtract(m, o)
        for kb in self.keep:
            m.paste(0, (kb[0] - b[0], kb[1] - b[1], kb[2] - b[0], kb[3] - b[1]))
        edge = ImageChops.subtract(m, m.filter(ImageFilter.MinFilter(3)))
        return 2 * _count(m) / max(1, _count(edge))

    def solve_bold(self, p: dict) -> float:
        """笔画宽 ≥ 静止 + stroke_gain 的最小加粗（0 … 1，步 bold_step；压扁 / 缩小让笔画变细时补回来）。"""
        steps = [round(i * LOSE["bold_step"], 2) for i in range(int(round(1 / LOSE["bold_step"])) + 1)]
        ok = lambda b: self.stroke(self.compose(**p, bold=b) or self.static) >= self.w0 + LOSE["stroke_gain"]  # noqa: E731
        if ok(0.0):
            return 0.0
        lo, hi = 0, len(steps) - 1
        if not ok(steps[hi]):
            return 1.0
        while hi - lo > 1:
            mid = (lo + hi) // 2
            lo, hi = (lo, mid) if ok(steps[mid]) else (mid, hi)
        return steps[hi]

    def block_ok(self, n: int) -> bool:
        """带灰块的三帧（砸下 / 下沉 / 原位）：改到的像素离障碍 ≥ need，看得见的字不进胶囊，刊头 ΔY（编码前）≤ lum。"""
        g = self.grown(self.need)
        for p in self.geo(n):
            fr = self.compose(**p)
            ch = ImageChops.difference(fr, self.static).convert("L").point(_LUT_NZ).crop((0, 0, self.W, g.height))
            if _hits(ch, g) or head_y(fr, self.v1_b) / self.y0 - 1 > LOSE["lum"]:
                return False
        return True

    def geo(self, n: int) -> list:
        Q = self.sq_pivot
        return [dict(sx=self.sq[0], sy=self.sq[1], P=Q, dy=self.land, bold=self.bold_sq, block=n),
                dict(sx=1.0, dy=self.land, bold=self.bold_sink, block=n),
                dict(sx=1.0, block=n)]

    # ---------------- 画
    def compose(self, sx=1.0, sy=None, P=None, dy=0, bold=0.0, block=0):
        """整句以 P 为支点缩放 (sx, sy)、下移 dy；bold = 分数加粗（0 … 1 px）；block = 灰块挤出深度 px。字面永远是静态白。
        静止（原大、不动、不加粗、没有灰块）→ None（= 静态卡）。"""
        sy = sx if sy is None else sy
        if abs(sx - 1) < 1e-4 and abs(sy - 1) < 1e-4 and not dy and not bold and not block:
            return None
        self.spend()
        P = self.pivot if P is None else P
        a, pos = self.placed(self.A, sx, sy, P, dy, Image.LANCZOS)
        n = int(block)
        pad = 6 + n + int(math.ceil(n * LOSE["block_dx"]))
        A = Image.new("L", (a.width + 2 * pad, a.height + 2 * pad), 0)
        A.paste(a, (pad, pad))
        pos = (pos[0] - pad, pos[1] - pad)
        if bold:
            A = Image.blend(A, A.filter(ImageFilter.MaxFilter(3)), min(1.0, bold))
        im = self.plate.copy()
        if n:
            s, _ = self.placed(self.Anp, sx, sy, P, dy, Image.LANCZOS)
            S = Image.new("L", A.size, 0)
            S.paste(s, (pad, pad))
            if bold:
                S = Image.blend(S, S.filter(ImageFilter.MaxFilter(3)), min(1.0, bold))
            im.paste(GREY, pos, self.extrude(S.point(_LUT_HARD), n))
        im.paste(self.fg, pos, A)
        out = self.static.copy()
        out.paste(im.crop((0, 0, self.W, self.ban_b)), (0, 0), self.live.crop((0, 0, self.W, self.ban_b)))
        return out

    @staticmethod
    def extrude(hard, n: int):
        """硬边字形沿 (block_dx, 1) 从 1 挤到 n px 的并集（实心块，和字之间没有缝）。"""
        ext = Image.new("L", hard.size, 0)
        for k in range(1, n + 1):
            ext = ImageChops.lighter(ext, _shift(hard, int(round(k * LOSE["block_dx"])), k))
        return ext

    def schedule(self, tier: int) -> list:
        """[(compose 的参数 | None, ms)]（不含尾帧）。"""
        s, d, P = self.smax, self.smax - 1, self.pivot
        n = self.n
        sq, sink, home = self.geo(n)
        tail = [(dict(sx=1.0, block=int(round(n * 2 / 3))), LOSE["retract_ms"]),
                (dict(sx=1.0, block=int(round(n / 3))), LOSE["retract_ms"])]
        if tier:
            L = LOSE["lean"]
            seq = [(dict(sx=s, P=P), L["apex_ms"]), (sq, LOSE["slam_ms"]), (sink, LOSE["sink_ms"]), (home, L["home_ms"])] + tail
        else:
            e = LOSE["ease"]
            seq = [(dict(sx=1 + e[0] * d, P=P), LOSE["lift_ms"]), (dict(sx=1 + e[1] * d, P=P), LOSE["lift_ms"]),
                   (dict(sx=s, P=P), LOSE["apex_ms"]), (sq, LOSE["slam_ms"]), (sink, LOSE["sink_ms"]), (home, LOSE["home_ms"])] + tail
        return [(None, LOSE["lead_ms"])] + [(p, ms) for p, ms in seq if ms > 0]

    def frames(self, tier: int) -> list:
        return [(None if p is None else self.compose(**p), ms) for p, ms in self.schedule(tier)]

    def colors(self) -> list:
        """灰块、白字和底的过渡色留格：灰本身 + 字面色 / 灰和底色 25 / 50 / 75 % + 灰和白 25 / 50 / 75 %。"""
        out = [GREY]
        for c in (self.fg, GREY):
            for k in (0.25, 0.5, 0.75):
                e = tuple(round(b + (f - b) * k) for f, b in zip(c, self.bg))
                if e not in out:
                    out.append(e)
        for k in (0.25, 0.5, 0.75):
            e = tuple(round(g + (w - g) * k) for g, w in zip(GREY, self.fg))
            if e not in out:
                out.append(e)
        return out


# ---------------------------------------------------------------- 入口
def applies(cv) -> str | None:
    """这张卡做哪一种动效："win" / "lose" / None（照 PR 1）。"""
    F = getattr(cv, "flag", None)
    mk = getattr(cv, "mark", None)
    if not enabled() or not F or not mk or getattr(cv, "out", None) is None:
        return None
    if not F.get("game") or F.get("tweak") != "r13" or F.get("dia") or "slot_args" not in F or "banner_h" not in F:
        return None
    rd = getattr(cv, "radar", None)
    if rd and not rd.get("stack"):                                 # 雷达轮换开着（SEAMSTRESS_RADAR_SPIN 回滚）：照 PR 1 逐人轮换，不叠动效
        return None
    head = getattr(cv, "head", None) or {}
    if head.get("result") not in ("win", "lose"):
        return None
    if mk.get("lose"):
        return "lose" if (F.get("slot") or {}).get("kind") == "roast" else None
    return "win"


def prepare(cv):
    """→ Push / Slam | None。重画的那一条静止时对不上静态卡、几何解不出来、墙钟超了、出错 → None（照 PR 1，记日志）。"""
    kind = applies(cv)
    if kind is None:
        return None
    t0 = _clock()
    cls = Push if kind == "win" else Slam
    mo = cls.__new__(cls)                                          # 先有对象再 __init__：准备中途抛了也量得到用了多少工作单位
    try:
        mo.__init__(cv)
        mo.check_wall()
    except WallBudget as e:
        log.info("战报动效：墙钟超过上限（%s），这张卡照原来的扫光出动图", e)
        return _outcome("wall fallback", mo, t0)
    except Exception:
        log.warning("战报动效准备出错：这张卡照原来的扫光出动图", exc_info=True)
        return _outcome("error fallback", mo, t0)
    if mo.stray > STRAY_MAX:
        log.warning("战报动效：重画的横幅和静态卡对不上（%d px），这张卡照原来的扫光出动图", mo.stray)
        return _outcome("stray fallback", mo, t0)
    why = getattr(mo, "why", None)
    if why:
        if why.startswith("static clearance"):
            log.info("战报动效：静态卡里这一句离别的元素就不到 9 px（%s），这张卡照原来的扫光出动图", why)
            res = "clearance fallback"
        elif why.startswith("work"):
            log.info("战报动效：几何求解超过工作量上限（%s），这张卡照原来的扫光出动图", why)
            res = "work fallback"
        else:
            log.info("战报动效：块印太弱（%s），这张卡照原来的扫光出动图", why)
            res = "weak fallback"
        return _outcome(res, mo, t0)
    return mo


def _outcome(result: str, mo, t0: float | None = None) -> None:
    """每张做动效的卡一行（INFO）：结果 + 动效用了多少毫秒 + 工作单位。只有这几个数，不带名字、文字、id。
    result = shipped / wall fallback / work fallback / stray fallback / clearance fallback / weak fallback / error fallback
    （另有 budget fallback：两档都超预算）。→ None（prepare / gif 的退路直接 return 它）。"""
    t0 = getattr(mo, "t0", None) if t0 is None else t0
    ms = round((_clock() - t0) * 1000) if t0 is not None else 0
    log.info("战报动效 result=%s ms=%d work=%d", result, ms, getattr(mo, "work", 0) or 0)


def gif(cv, mo, budget: int):
    """按定稿时间线出 GIF：第 0 档 → 超过 budget × DROP → 第 1 档（lean）→ 再超 → None（charts 照 PR 1 出动图，PR 1 也放不下
    才只发静态 PNG；规格 §5 写的是直接发 PNG，PR 189 审查改成先退回 PR 1 那张更小的动图）。
    → (bytes | None, info)。info 同 charts._motion_gif（"plan" = 档，"encodes" = 编码次数），另带 "motion" / "loops"。"""
    prev = list(getattr(cv, "gif_colors", None) or ())
    cv.gif_colors = prev + [c for c in mo.gif_colors if c not in prev]
    cv.motion_fx = mo
    info = None
    try:
        for tier in (0, 1):
            mo.tier = tier
            plan = mo.plan(tier)
            kinds: list = []
            data = C._gif_encode(cv, plan, [], C.SCALE, kinds, loop=LOOPS)
            size = len(data) if data else 0
            info = {"frames": None, "loop_ms": sum(d for _e, _t, d in plan), "scale": C.SCALE, "plan": tier, "bytes": size,
                    "encodes": tier + 1, "motion": mo.kind, "loops": LOOPS}
            mo.check_wall()                                        # 编码完超了也不发（整段 ≤ 上限才发）
            if data and size <= budget * DROP:
                info["frames"] = getattr(Image.open(__import__("io").BytesIO(data)), "n_frames", 1)
                _outcome("shipped", mo)
                return data, info
            log.info("战报动效第 %d 档 %d B 超过预算的 %d%%", tier, size, round(DROP * 100))
        _outcome("budget fallback", mo)
        return None, info
    except WallBudget as e:
        log.info("战报动效：墙钟超过上限（%s），这张卡照原来的扫光出动图", e)
        _outcome("wall fallback", mo)
        return None, dict(info or {}, wall=str(e))
    except Exception:                                              # charts 照 PR 1 出（它记 warning）
        _outcome("error fallback", mo)
        raise
    finally:
        cv.motion_fx = None
        cv.gif_colors = prev
