"""R210 战报图（按 r210/ui-spec.md；round 2 = v5）。PNG，全部用 Pillow 画（用户机器上没有 cairo）。

- **整卡 `render_card`**（Discord 首屏唯一的图）：`layout="wide"` 横版 550 × ≤ 350u（页眉 → 左栏排名 | 右栏领先曲线 → 底部一句话），
  `layout="tall"` 竖版 400 × ≤ 720u（页眉 → 排名 → 一句话 → 领先曲线）。一个外框、一个底色，段与段只用缝线和留白分开。
- **分图**（400u 宽；embed 降级、整卡失败兜底、"仅你可见"回执）：`render_rank` / `render_arena` / `render_curve` /
  `render_radar_card`（单人雷达卡）/ `render_matrix`（维度对比；斗魂 = 我方 2 人 + 第 1 名队 2 人）。
- 单位 u = 逻辑像素，导出 ×3。尺寸、字号阶梯、颜色 token 全在 `REPORT_STYLE`；字体全在 `REPORT_FONTS`
  （随包的三套 OFL 子集：展示字 / 正文 / 数字，Win 和 Mac 画出来一样；换字体 = 改这张表 + 重新跑 tools/subset_font.py）。
- **评分显示量纲只在 `score8.disp` 一处换算**（内部 0–100 → 3.0–16.0 一位小数）；这里的行数据存内部分，画的时候才换。
  名次按显示值算并列（同分同名次），顺序按内部分。图里不出现任何评分口径说明（范围、基线、权重、平均线）。
- 颜色只用 `ui/index.html` `:root` 的 token：金色只给第 1 名，格温蓝 + 薰衣草标记条只给"我"，队友银色；不用红色、emoji。
- 输入是**纯数据**（不是 Report）：`rank_rows_from_report` / `rank_rows_from_game` + `head_from_report` / `head_from_game`，
  所以 Discord（刚结束的 Report）和 App 回顾页（debriefs.json 的 game 记录）画出来是同一张图。
- 所有 `render_*`：画不出来（没 Pillow / 没数据 / 超过 1 MB）→ None，调用方少一张图、文字照发。
"""
from __future__ import annotations

import bisect
import contextlib
import contextvars
import functools
import io
import logging
import math
import os
import sys
import threading

from . import palette as _pal

log = logging.getLogger(__name__)

SCALE = 3                      # 导出像素 = u × 3
SS = 2                         # 超采样（画 ×6，缩到 ×3）
MAX_BYTES = 1024 * 1024
PALETTE_OVER = 400 * 1024
W = 400                        # 分图 / 竖版整卡的逻辑宽
WIDE_W = 550                   # 横版整卡的逻辑宽（Discord 桌面单图框 550 × 350）

# ---------------------------------------------------------------- 主题（图的底色跟本机小窗的主题走，第 2 个 PR）
# 默认 "gwen" = 格温深蓝（Discord 发出去的图永远是它）。"ink" = R-007 墨白（tokens/PR2-PLAN.md 的 17 个语义色）：只有本机小窗
# 按主题传进来（overlay.build_report → charts.use_theme()）。主题只覆盖顶层色值，几何 / 字号不变；玩家身份色 p1–p5 是内容色，不换。
# 用 ContextVar 而不是改全局：桌面端 Discord 出卡和小窗出图可能在两条线程上同时画，云端机器人并发出卡。
# 墨白主题里领先曲线「本队」那条线的颜色 = R-007 token `--chart-ours`（PM 12-19 定：墨白 #4F86D9，对卡底 surface-1 #151618
# 4.95:1；蓝白 #2159C7；格温沿用 team_us 现值）。之前用的 `--brand-lo` #2460B7 实测只有 2.96:1，不到图形 3:1。线宽 ≥ 2px（2.4u / 3u）。
# George 12-21：墨白主色由蓝改白金 → 本队线跟着改 #D6CAB2（= 墨白 --gwen；对 #151618 11.4:1）。战报线 12-21 同意。
CHART_TEAM_INK = "#D6CAB2"
REPORT_THEMES = {
    "gwen": {},
    "ink": {"bg": "#0C0D0F", "surface3": "#151618", "surface2": "#28292B", "text": "#F0F2F4", "text2": "#C8CBCE",
            "muted": "#8F9297", "faint": "#46484A", "gwen": "#D6CAB2", "gwen_hi": "#EADFC8", "lavender": "#EADFC8",
            "silver": "#C8CBCE", "silver_lo": "#8F9297", "gold": "#E5BF6D", "team_us": CHART_TEAM_INK, "chalk": "#8F9297",
            "mist": "#F0F2F4"},
}
# 领先曲线「本队 / 敌方」两块填充的透明度（按主题；主题表只放色值，透明度放这里）。PM 12-22：墨白原来 0.26 / 0.22，
# 两块填充亮度比只有 1.35:1 → 本队 0.50、敌方不动 0.22：公式 2.64:1（≥ 2:1），敌方那块对卡底不比原来更淡。
# 格温不动（默认主题，要 George 看图）。
CURVE_FILL_A = {"gwen": (0.26, 0.22), "ink": (0.50, 0.22)}
# [refresh r6]「本队该维最高」不靠金色的画法（按主题登记；没登记 = 原画法，默认卡 / 本机小窗都不登记）：
# {"bw_add": 条加粗 u, "weight": 数值字重, "knot": 条尾线结半径 u, "rest_a": 其余条填充透明度 × 系数, "note": {lang: 图例那句话}}
BEST_MARK: dict = {}
_THEME = contextvars.ContextVar("report_theme", default="gwen")
_TINT = contextvars.ContextVar("report_tint", default=None)       # 一小段里临时换几个色值（钻石主角行的字画在浅色标上，见 use_tint）


def theme_name() -> str:
    return _THEME.get()


@contextlib.contextmanager
def use_theme(name: str | None):
    """with charts.use_theme("ink"): … —— 这段里画的图用该主题的色值（本线程 / 本上下文有效）。未知主题 → gwen。"""
    tok = _THEME.set(name if name in REPORT_THEMES else "gwen")
    try:
        yield
    finally:
        _THEME.reset(tok)


@contextlib.contextmanager
def use_tint(colors: dict | None):
    """with charts.use_tint({"text": "#…", …}): … —— 这一段里这几个色值临时换掉（不是主题：只给钻石主角行用，
    report_diamond 的称号自己给色值；None = 不换）。"""
    tok = _TINT.set(dict(colors) if colors else None)
    try:
        yield
    finally:
        _TINT.reset(tok)


class _Style(dict):
    """REPORT_STYLE：普通 dict，只是顶层色值先看当前主题的覆盖表。"""

    def __getitem__(self, k):
        o = _TINT.get()
        if o and k in o:
            return o[k]
        t = REPORT_THEMES.get(_THEME.get())
        if t and k in t:
            return t[k]
        return dict.__getitem__(self, k)

    def get(self, k, default=None):
        return self[k] if k in self else default


REPORT_STYLE = _Style({
    "w": W, "xs": 17, "sm": 20, "md": 26, "lg": 34,
    # 横版整卡的字号阶梯（1u = 桌面 1 px）
    # （ui-spec v6 §4 `REPORT_STYLE.card_wide`；"wide" 是同一张表的旧名字）
    "card_wide": {"w": WIDE_W, "max_h": 350, "scale": SCALE, "xs": 13, "sm": 15, "md": 21, "lg": 30, "sizes": (13, 15, 21, 30),
                  "margin": (14, 536), "content_x": 42, "head_y": 23, "body_y": 50, "row": 42, "row_gap": 3,
                  # 不画结果字标（本机小窗：头条已有胜负）：信息条墨迹中心 by、正文起点 body_y
                  "nomark": {"by": 17, "body_y": 34},
                  "rank_col": (14, 304), "seam_x": 315, "curve_col": (326, 536), "col_r": 304, "curve_l": 326,
                  # 每人短评：有短评的行 = 三层（row3），引号右对齐 quote_x，与短评同一中线
                  "comment": {"size": 13, "row3": 54, "row3_gap": 3, "quote_x": 39, "quote": 17, "max": {"zh": 18, "en": 36}},
                  "seam_dash": (5, 4), "needle": 1.0,
                  # 斗魂（v6.1，队数 / 每队人数按数据）：我方每人一条排名行（三层 52u / 两层 42u），其他队每队一行 22u
                  "arena": {"row3": 52, "y_cm": 41, "y_seam": 50.5, "other_h": 22, "gap": 2, "cell_gap": 14, "pair_gap": 20},
                  # 维度条版（报告反馈 1218 方案乙，Discord 整卡）：每人总评分条下面两列维度条（8 维 4 + 4，7 维 4 + 3，6 维 3 + 3），
                  # 列优先；条 = 1u 底槽 + 2u 填充（和总评分条同粗），金色 = 本队该维最高。pitch = 维度条行距（DIM_PITCH，唯一常量）。
                  # 右栏：领先曲线定高 curve_h（= 5 人全有短评时的排名栏高），下面接本队雷达叠图；没有曲线 → 雷达 + 「各维本队最高」。
                  "dims": {"max_h": 720, "u": 13, "bw": 2.0, "dy": 6, "pad": 3, "w": 262, "colgap": 16, "lab_w": {"zh": 31, "en": 34},
                           "val_w": 28, "fill_a": 0.72, "curve_h": 282, "radar_gap": 24,
                           "radar": {"R": 62, "lab_gap": 9, "ring": (0.25, 0.5, 0.75, 1.0), "top_w": 2.4, "rest_w": 1.0,
                                     "rest_mix": 0.52, "fill": (0.05, 0.22), "gold_r": (3.3, 2.3), "tie_gap": 5.6},
                           "best_lh": 19}},
    # 竖版整卡
    "card": {"max_h": 720, "margin": (10, 390), "gutter": (10, 44), "content_x": 50, "head_h": 56, "row": 52, "row_gap": 4,
             "seam_gap": 16, "seam_dash": (5, 4), "needle": 1.4,
             "comment": {"size": 17, "row3": 74, "row3_gap": 4, "quote_x": 47, "quote": 21, "line": 20},
             "arena": {"other_h": 46, "gap": 4, "cell_gap": 12, "y1": 13, "y2": 34},
             # 维度条版竖卡（第 2 个 PR，Discord 竖版 = 手机优先）：和横版同样两列（4 + 4 / 4 + 3 / 斗魂 3 + 3），块宽 = 名字栏到
             # 评分右缘 340u；字 = 竖版最小字 17u（reviewer 1219：原 15u 低于竖版最小字），行距 = DIM_PITCH + 4。
             # 雷达在曲线下面（大乱斗：排名下面）：左雷达 R 86u + 右栏单行图例（色签 + 名次，同横版；名字只写置顶的那一个——
             # 五个人上面排名里已经列过，不再竖排重复）+「金色 = 本队该维最高」也收进右栏。
             "dims": {"max_h": 1500, "u": 17, "bw": 2.0, "dy": 8, "pad": 5, "w": 340, "colgap": 18, "lab_w": {"zh": 40, "en": 45},
                      "val_w": 36, "fill_a": 0.72, "radar_gap": 22,
                      "radar": {"R": 86, "lab_gap": 9, "lab_u": 17, "sub_u": 17, "lab_w": {"zh": 34, "en": 32}, "leg_gap": 12,
                                "chip_w": 22, "line": 21}}},
    # 分图：排名图
    "head_h": 44, "row_h": 52, "row_gap": 3, "row_x": (6, 394), "rank_cx": 23, "name_x": 42, "name_r": 194,
    "title_x": 208, "score_x": 390, "cut": 5,
    # 斗魂分图
    "arena_head_h": 44,
    # 领先曲线分图
    "curve_h": 262, "plot_x": 50, "plot_y": (68, 194), "lane_us_y": 44, "lane_them_y": 218, "axis_y": 246,
    "halves": (2, 3, 4, 6, 8, 10, 13),
    # 雷达卡 / 维度对比
    "radar": {"h": 300, "cx": 200, "cy": 168, "r": 72, "label": 12},
    # 每人走势（v6.2 §3.7）/ 维度明细（§3.3.5）：与横版整卡同宽、同字号阶梯（13 / 15 / 21）
    "trends": {"w": WIDE_W, "h": 323, "plot": (50, 372, 60, 298), "lanes": (30, 46), "axis_y": 310,
               "legend": {"lead_x": 388, "mark_x": 395, "name_x": 403, "lh": 15.5, "row_x": 385, "me_bar": 386, "top": 58, "bottom": 300},
               "width": {"us": 1.8, "me": 3.0, "them": 1.6, "avg": 3.6}, "dash": {"them": (5, 3), "avg": (8, 5)}, "colors": 128},
    "subdims": {"w": WIDE_W, "max_h": 350, "head": 32, "title": 22, "gap": 6, "pitch": (19, 18, 17), "cols": ((14, 268), (282, 536)),
                "bar": 40, "raw_r": 78, "bar_x": (68, 28), "colors": 128},
    "mx_head_h": 56, "mx_row_h": 29.5, "mx_col_x": 60, "mx_col_w": 66, "mx_group_gap": 16,
    # 颜色
    "bg": "#0D1430", "surface3": "#141D45", "surface2": "#283668", "text": "#F5F7FF", "text2": "#C9D2EE", "muted": "#9AA6CC",
    "faint": "#5B6378", "gwen": "#7BA4F0", "gwen_hi": "#B4CCFF", "lavender": "#C9B8F0", "silver": "#C7CFDF",
    "silver_lo": "#7D879C", "gold": "#E8C77A", "team_us": "#5A79B6", "chalk": "#9AA6CC", "mist": "#EEF3FF",
    "line_a": 0.08, "line_strong_a": 0.16, "surface2_a": 0.72,
    # 玩家色板（v6.3 §3.0.1；值登记在 palette.py）：身份色条 3u、系列线；金色 / 格温蓝不作线色
    "p1": _pal.PLAYER["p1"], "p2": _pal.PLAYER["p2"], "p3": _pal.PLAYER["p3"], "p4": _pal.PLAYER["p4"], "p5": _pal.PLAYER["p5"],
    "pavg": _pal.AVG, "id_strip": 3,
    "palette": {"p1": "--p-1", "p2": "--p-2", "p3": "--p-3", "p4": "--p-4", "p5": "--p-5", "avg": "--p-avg",
                "lane": {"top": 5, "jungle": 3, "mid": 4, "bot": 2, "support": 1}, "arena": [1, 2, 4]},
    "tok": {"bg": "--bg", "surface3": "--surface-3", "surface2": "--surface-2", "text": "--text", "text2": "--text-2",
            "muted": "--muted", "faint": "--faint", "gwen": "--gwen", "gwen_hi": "--gwen-hi", "lavender": "--lavender",
            "silver": "--silver", "silver_lo": "--silver-lo", "gold": "--gold", "team_us": "--team-us", "chalk": "--chalk",
            "mist": "--mist", "p1": "--p-1", "p2": "--p-2", "p3": "--p-3", "p4": "--p-4", "p5": "--p-5", "pavg": "--p-avg"},
})
REPORT_STYLE["wide"] = REPORT_STYLE["card_wide"]
S = REPORT_STYLE
# 维度条的行距（u）。13 / 14 / 15 三档对比见 report-feedback-1218/impl/spacing-compare.png；PM 定档后只改这一个数。
DIM_PITCH = 14
DIM_GOLD_MIN = 3       # 维度条金条：本队计分人数 ≥ 3 才标「本队该维最高」（reviewer 1219：两人队几乎每维都金）
S["wide"]["dims"]["pitch"] = DIM_PITCH
S["card"]["dims"]["pitch"] = DIM_PITCH + 4     # 竖版字 17u（竖版最小字），行距跟着同一个常量走

# ---------------------------------------------------------------- 字体表（唯一登记处）
# 角色 → {字重: 文件}（文件在 ui/assets/fonts/，tools/subset_font.py 生成，许可见 ui/assets/licenses/FONTS-NOTICE.txt）。
#   display：结果字标（胜利 / 失利 / 第 n 名 / VICTORY…）—— 得意黑 Smiley Sans 的子集
#   sans   ：称号、英雄、一句话、标签 —— Noto Sans SC 400 的子集（GB2312 + 假名 + 拉丁）；
#            500 = 名字 —— 得意黑的子集（report-name，GB2312 一级字 + 拉丁；2.2.x 战报字体 P1）
#   num    ：数字与数字标点（评分、名次、刻度、时长、比分），以及正文里的 `·` `…` —— Chakra Petch Bold Italic 的子集
#            （2.2.x P1：机甲斜体；500 / 600 同一个文件）
# ink = 墨迹中心在基线上方的 em 比例（y 参数是墨迹的垂直中心）。名字里子集没有的字逐字符回退到 system（各平台的系统字体）。
REPORT_FONTS = {
    "display": {400: "report-display.ttf"},
    "sans": {400: "report-sans-400.ttf", 500: "report-name.ttf"},
    "num": {500: "report-num.ttf", 600: "report-num.ttf"},
    "ink": {"display": 0.36, "sans": 0.37, "num": 0.36},
    "name_weight": 500,                # 名字的字重
    "system": {"win32": [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\malgun.ttf",
                         r"C:\Windows\Fonts\YuGothR.ttc", r"C:\Windows\Fonts\LeelawUI.ttf", r"C:\Windows\Fonts\seguisym.ttf"],
               "darwin": ["/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc",
                          "/System/Library/Fonts/AppleSDGothicNeo.ttc", "/System/Library/Fonts/Supplemental/Thonburi.ttc",
                          "/System/Library/Fonts/GeezaPro.ttc", "/System/Library/Fonts/Helvetica.ttc"],
               "linux": ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
                         "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                         "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "/usr/share/fonts/opentype/unifont/unifont.otf"]},
}

DISPLAY_KEYS = ("win", "lose", "end", "place", "remake")       # TEXT 里用展示字画的键（子集工具据此收字）
TEXT = {
    "zh": {"win": "胜利", "lose": "战败", "end": "结束", "place": "第 {n} 名", "remake": "重开", "me": "我", "unscored": "未计分",
           "eog": "仅结算", "kills": "人头 {a} : {b}",
           "curve": "领先曲线", "curve_note": "我方 − 敌方 · 每分钟", "curve_seam": "领先曲线 · 我方 − 敌方",
           "us": "我方", "them": "敌方", "min": "分",
           "ev": {"first_tower": "一塔", "dragon": "龙", "herald": "先锋", "baron": "大龙", "elder": "远古"},
           "ev_short": {"first_tower": "一塔", "dragon": "龙", "herald": "先锋", "baron": "大龙", "elder": "远古"},
           "teams": "{n} 队", "team_size": "每队 {n} 人", "top_half": "横线以上 = 前 {n}", "player": "{c}玩家", "bot": "电脑",
           "trends": "每人走势", "trends_title": "每人走势 · 每分钟评分", "key_avg": "队伍平均", "avg_us": "我方平均", "avg_them": "敌方平均",
           "subdims": "维度明细", "trends_alt": "每人走势（每分钟评分，同一坐标系）。", "tr_low": "最低 {v}（{t} 分钟）",
           "tr_high": "最高 {v}（{t} 分钟）", "sd_alt": "{n} 维度明细{pg}。",
           "underline": "下划线 = 队内该维最高", "mx_mine": "我方 · 第 {n} 名", "mx_place": "第 {n} 名", "mx_us": "我方",
           "cm_alt_ai": "短评（AI 生成）：", "cm_alt": "短评：", "cm_q": "「{s}」", "curve_alt": "领先曲线终点 {f}，最大 {m}（{t} 分钟）", "curve_alt0": "领先曲线终点 {f}",
           "radar_stack": "{n}维叠图 · 本队", "n_dims": {8: "八", 7: "七", 6: "六"}, "gold_note": "金色 = 本队该维最高", "best_team": "各维本队最高"},
    "en": {"win": "VICTORY", "lose": "DEFEAT", "end": "GAME OVER", "place": "#{n}", "remake": "REMAKE", "me": "me",
           "unscored": "not rated", "eog": "end screen only", "kills": "Kills {a} : {b}",
           "curve": "Lead", "curve_note": "us − them · per minute", "curve_seam": "Lead · us − them",
           "us": "Us", "them": "Opp", "min": "min",
           "ev": {"first_tower": "1st Twr", "dragon": "Drag", "herald": "Herald", "baron": "Baron", "elder": "Elder"},
           "ev_short": {"first_tower": "Twr", "dragon": "Drg", "herald": "Hrld", "baron": "Baron", "elder": "Elder"},
           "teams": "{n} teams", "team_size": "{n} per team", "top_half": "above the line = top {n}", "player": "{c} player", "bot": "Bot",
           "trends": "Rating by minute", "trends_title": "Rating by minute", "key_avg": "Team avg", "avg_us": "Our avg", "avg_them": "Opp avg",
           "subdims": "Breakdown", "trends_alt": "Rating by minute, one shared scale. ", "tr_low": "low {v} (min {t})",
           "tr_high": "high {v} (min {t})", "sd_alt": "{n} breakdown{pg}. ",
           "underline": "underline = best on team", "mx_mine": "Us · #{n}", "mx_place": "#{n}", "mx_us": "Us",
           "cm_alt_ai": "Comments (AI-generated): ", "cm_alt": "Comments: ", "cm_q": " “{s}”", "curve_alt": "Lead curve ends at {f}, peak {m} (minute {t})", "curve_alt0": "Lead curve ends at {f}",
           "radar_stack": "Team radar · {n} axes", "n_dims": {}, "gold_note": "gold = best on team", "best_team": "Best on team"},
}
# 发到 Discord 的图不出现第一人称（me_mark = False）：曲线栏 / 走势图里的「我方」一律改「本队」。本机小窗（me_mark = True）照旧。
TEAM_TEXT = {"zh": {"us": "本队", "curve_note": "本队 − 敌方 · 每分钟", "curve_seam": "领先曲线 · 本队 − 敌方", "avg_us": "本队平均"},
             "en": {"us": "Team", "curve_note": "team − opp · per minute", "curve_seam": "Lead · team − opp", "avg_us": "Team avg"}}


def _tx(lang: str, team: bool = False) -> dict:
    """TEXT[lang]；team = True（me_mark 关）→ 换上 TEAM_TEXT 的「本队」说法。"""
    return dict(TEXT[lang], **TEAM_TEXT[lang]) if team else TEXT[lang]


ROLE_SHORT = {"zh": {"TOP": "上单", "JUNGLE": "打野", "MIDDLE": "中单", "BOTTOM": "下路", "UTILITY": "辅助"},
              "en": {"TOP": "Top", "JUNGLE": "Jungle", "MIDDLE": "Mid", "BOTTOM": "Bot", "UTILITY": "Support"}}
ROLE_ABBR = {"zh": ROLE_SHORT["zh"], "en": {"TOP": "Top", "JUNGLE": "Jg", "MIDDLE": "Mid", "BOTTOM": "Bot", "UTILITY": "Sup"}}   # 维度条版（列更窄）
AXIS_SHORT = {"zh": {"kda": "KDA", "dmg": "输出", "tank": "承伤", "farm": "发育", "support": "支援", "cc": "控制", "map": "地图",
                     "survive": "存活", "vision": "视野"},
              "en": {"kda": "KDA", "dmg": "DMG", "tank": "TANK", "farm": "ECON", "support": "SUP", "cc": "CC", "map": "MAP",
                     "survive": "SURV", "vision": "VIS"}}
DIM_LABEL = {"zh": AXIS_SHORT["zh"],                                   # 维度条 / 雷达的维度名：英文统一三个字母
             "en": {"kda": "KDA", "dmg": "DMG", "tank": "TNK", "farm": "ECO", "support": "SUP", "cc": "CC", "map": "MAP",
                    "survive": "SRV", "vision": "VIS"}}
MONO_CH = frozenset("0123456789#/:+−-–.%")
LATIN_PUNCT = frozenset("·…")          # 正文字体里 · 和 … 是全角字形（" · " 会变成很宽的空）→ 一律走数字字体的西文字形
SENT_END = "。！？.!?"
CM_CUT = "。！？；，.!?;,"                 # 短评按宽度截断时可以断开的分句标点
EV_KINDS = ("first_tower", "dragon", "herald", "baron", "elder")       # 曲线上只标这几种（规格 §3.2）
EV_LINES = ("first_tower", "baron")                                     # 画全高竖线的


def _lang(lang: str) -> str:
    return "zh" if str(lang or "").startswith("zh") else "en"


def _rgb(h: str) -> tuple:
    return tuple(bytes.fromhex(h.lstrip("#")))


def _mix(c, a: float, base) -> tuple:
    return tuple(round(c[i] * a + base[i] * (1 - a)) for i in range(3))


def _plat() -> str:
    return "win32" if sys.platform == "win32" else "darwin" if sys.platform == "darwin" else "linux"


def font_dir() -> str:
    from . import radar
    return os.path.join(radar.ui_dir(), "assets", "fonts")


def font_path(role: str, weight: int = 400) -> str | None:
    """REPORT_FONTS 里这个角色最接近 weight 的文件（不存在 → None）。"""
    table = REPORT_FONTS.get(role) or {}
    if not table:
        return None
    w = min(sorted(table), key=lambda k: (abs(k - weight), k))
    p = os.path.join(font_dir(), table[w])
    return p if os.path.exists(p) else None


def fonts_ok() -> bool:
    return all(font_path(r, w) for r in ("display", "sans", "num") for w in REPORT_FONTS[r])


_FONT_TL = threading.local()
_MISSING: dict = {}
_FONTS_WARNED: set = set()                 # 已经记过「字体子集缺失」的字体目录


@functools.lru_cache(maxsize=4)
def _system_fonts_for(plat: str) -> tuple:
    return tuple(f for f in REPORT_FONTS["system"][plat] if os.path.exists(f))


def _system_fonts() -> list:
    return list(_system_fonts_for(_plat()))


class _Type:
    """文字排版：按字段切字体（数字 → num，其余 → sans），逐字符回退，按实测像素宽截断。所有尺寸传 u；y = 墨迹垂直中心。"""

    # 记下往某一张图上写的每一串字（rec = (那张图, 列表)；None = 不记）。只有带钻石行装饰的那一行写字时开着（_rows_rift）：
    # 行装饰据此量「离这一行的字 ≥ 1u」（report_diamond.core.cm_drop）。开关关着时永远是 None，画法不变
    rec = None

    def __init__(self, k: float):
        from PIL import ImageFont
        self.IF, self.k = ImageFont, k
        self.system = _system_fonts()
        # 字体对象 / 缺字表跨画布共用（动图每个雷达状态都新建一张小画布，每次重新载字体、重测缺字约 0.3 s）：
        # 字体对象按线程各一份（FreeType 的 face 不保证线程安全），缺字表是纯数据、全局共用
        tl = _FONT_TL.__dict__
        self._fonts: dict = tl.setdefault("fonts", {})
        self._miss: dict = _MISSING
        if not fonts_ok():                                   # 包坏了（不该发生）：全部退到系统字体，图照出
            where = font_dir()
            if where not in _FONTS_WARNED:                   # 每个字体目录只记一次：一张卡要建 20 多张小画布，每张都记会刷屏
                _FONTS_WARNED.add(where)
                log.warning("战报图字体子集缺失（%s），改用系统字体", where)
            if not self.system:
                from . import radar
                f = radar.system_font() or radar.bundled_font()[0]
                self.system = [f] if f else []

    def _path(self, role: str, weight: int) -> str | None:
        key = (role, weight)
        pc = self.__dict__.setdefault("_pc", {})               # 每个字段都要查一次：同一张画布里记住（省掉上千次 stat）
        if key not in pc:
            pc[key] = font_path(role, weight) or (self.system[0] if self.system else None)
        return pc[key]

    def font(self, path, u: float):
        """字体对象（按线程缓存）。载入出错（偶发 I/O 等）→ 这一次退到 Pillow 默认字体，**不写进缓存**：
        缓存是进程级常驻的，一次偶发异常不能让之后每张卡都用默认字体（reviewer 1219）。"""
        key = (path, round(u * self.k))
        f = self._fonts.get(key)
        if f is None:
            try:
                f = self.IF.truetype(path, key[1]) if path else self.IF.load_default(key[1])
            except Exception:
                log.warning("战报图字体载入失败：%s %s", path, key[1], exc_info=True)
                return self.IF.load_default()
            self._fonts[key] = f
        return f

    def missing(self, path, ch: str) -> bool:
        """这个字体缺不缺这个字（缺字表全局缓存）。测的时候出错、或者字体对象这次没载成（退到了默认字体）→ 当缺字处理
        这一次（逐字符回退，图照出），**不写进缓存**，下次重测。"""
        if ch.isspace():
            return False
        key = (path, ch)
        hit = self._miss.get(key)
        if hit is not None:
            return hit
        try:
            from PIL import Image, ImageDraw
            f = self.font(path, 24 / self.k)
            if (path, round(24 / self.k * self.k)) not in self._fonts:       # 字体没载成：结果不可信，不缓存
                return True

            def g(c):
                im = Image.new("L", (48, 48))
                ImageDraw.Draw(im).text((4, 4), c, font=f, fill=255)
                return im.tobytes()
            a = g(ch)
            res = a == g("\U0010FFFD") or not any(a)
        except Exception:
            return True
        self._miss[key] = res
        return res

    def runs(self, s: str, u: float, font: str = "sans", weight: int = 400) -> list:
        """[(字体对象, 文字, 角色)]。font = sans / num / display。"""
        nw = 600 if weight >= 600 else 500
        sw = 400 if weight < 450 else 500
        num = self._path("num", nw)
        sans = self._path("sans", sw)
        sans_lo = self._path("sans", 400)
        disp = self._path("display", 400)
        need = [ch for ch in str(s or "") if ch not in MONO_CH and ch not in LATIN_PUNCT and not ch.isspace()
                and not (font == "display" and not self.missing(disp, ch))]
        if any(self.missing(sans, ch) for ch in need):
            # 整串回退（George 2026-12-18「无瑕」）：缺一个字 → 这一串整体换成第一个字字都有的字体（正文字体，再系统字体），
            # 不在一串中间换字形；哪个都不全 → 才逐字回退
            sans = next((f for f in [sans_lo] + self.system if f and not any(self.missing(f, ch) for ch in need)), sans)
        out: list = []
        for ch in str(s or ""):
            if font == "display" and not self.missing(disp, ch):
                path, role = disp, "display"
            elif (font == "num" and ch in MONO_CH) or ch in LATIN_PUNCT:
                path, role = num, "num"
            elif ch == " " and font == "num" and out and out[-1][2] == "num":
                path, role = num, "num"
            elif not self.missing(sans, ch):
                path, role = sans, "sans"
            elif not self.missing(sans_lo, ch):
                path, role = sans_lo, "sans"
            else:
                path = next((f for f in self.system if not self.missing(f, ch)), None)
                role = "sans"
                if path is None:
                    path, ch = num, "·"
            if out and out[-1][0] == path:
                out[-1][1] += ch
            else:
                out.append([path, ch, role])
        return [(self.font(p, u), t, r) for p, t, r in out]

    def width(self, s: str, u: float, font: str = "sans", weight: int = 400, ls: float = 0) -> float:
        """宽度（u）。"""
        s = str(s or "")
        return sum(f.getlength(t) for f, t, _r in self.runs(s, u, font, weight)) / self.k + ls * len(s)

    def fit(self, s: str, u: float, maxw: float, font: str = "sans", weight: int = 400, keep: int = 4) -> str:
        s = str(s or "")
        if self.width(s, u, font, weight) <= maxw:
            return s
        while len(s) > keep and self.width(s + "…", u, font, weight) > maxw:
            s = s[:-1]
        return s.rstrip() + "…"

    def draw(self, d, x: float, y: float, s: str, u: float, fill, font: str = "sans", weight: int = 400, anchor: str = "l",
             ls: float = 0) -> float:
        """在 (x, y) 画一行字，y = 墨迹的垂直中心（u）；anchor l / r / m。同一行所有字段共用一条基线。返回宽度（u）。"""
        s = str(s or "")
        if self.rec is not None and getattr(d, "im", None) is self.rec[0]:
            self.rec[1].append((x, y, s, u, font, weight, anchor, ls))
        w = self.width(s, u, font, weight, ls)
        px = (x - (w if anchor == "r" else w / 2 if anchor == "m" else 0)) * self.k
        base = (y + u * REPORT_FONTS["ink"]["display" if font == "display" else "num" if font == "num" else "sans"]) * self.k
        for f, t, _r in self.runs(s, u, font, weight):
            if ls:
                for ch in t:
                    d.text((px, base), ch, font=f, fill=fill, anchor="ls")
                    px += f.getlength(ch) + ls * self.k
            else:
                d.text((px, base), t, font=f, fill=fill, anchor="ls")
                px += f.getlength(t)
        return w

    def name(self, s: str, champion: str, lang: str) -> tuple[str, bool]:
        """(显示名, 是否代替名)：回退之后仍有 > 30% 的字画不出 → "<英雄名>玩家"。Riot ID 的 #tag 不显示。"""
        s = str(s or "").split("#")[0].strip() or "?"
        paths = [self._path("sans", 500), self._path("sans", 400)] + self.system
        bad = sum(1 for ch in s if all(self.missing(f, ch) for f in paths))
        if bad / max(1, len(s)) > 0.3:
            return TEXT[lang]["player"].format(c=champion or "?"), True
        return s, False


class _Cv:
    """画布：坐标全部用 u。face = 当前底色（半透明线 / 面按它预混）。"""

    def __init__(self, w: float, h: float, face: str = "bg"):
        from PIL import Image, ImageDraw
        self.k = SCALE * SS
        self.w, self.h = w, h
        self.face = _rgb(S[face])
        self.img = Image.new("RGBA", (round(w * self.k), round(h * self.k)), self.face + (255,))
        self.d = ImageDraw.Draw(self.img)
        self.ty = _Type(self.k)
        self.cm_rows = 0                                       # 画了短评的行数（规格 `card.comment_rows`）

    def c(self, name: str) -> tuple:
        return _rgb(S[name])

    def a(self, name: str, alpha: float, base=None) -> tuple:
        """token 色按 alpha 预混到底色上；name = "white" 取白。"""
        col = (255, 255, 255) if name == "white" else _rgb(S[name])
        return _mix(col, alpha, base or self.face)

    def line(self, x1, y1, x2, y2, fill, w=1.0, dash=None):
        k = self.k
        wd = max(1, round(w * k))
        if not dash:
            self.d.line([(x1 * k, y1 * k), (x2 * k, y2 * k)], fill=fill, width=wd)
            return
        on, off = dash
        ln = math.hypot(x2 - x1, y2 - y1)
        if ln <= 0:
            return
        ux, uy = (x2 - x1) / ln, (y2 - y1) / ln
        t = 0.0
        while t < ln:
            e = min(ln, t + on)
            self.d.line([((x1 + ux * t) * k, (y1 + uy * t) * k), ((x1 + ux * e) * k, (y1 + uy * e) * k)], fill=fill, width=wd)
            t += on + off

    def rect(self, x1, y1, x2, y2, fill):
        k = self.k
        self.d.rectangle([x1 * k, y1 * k, x2 * k - 1, y2 * k - 1], fill=fill)

    def poly(self, pts, fill=None, outline=None, w=1.0):
        k = self.k
        p = [(x * k, y * k) for x, y in pts]
        if fill is not None:
            self.d.polygon(p, fill=fill)
        if outline is not None:
            self.d.line(p + [p[0]], fill=outline, width=max(1, round(w * k)), joint="curve")

    def dot(self, x, y, r, fill):
        k = self.k
        self.d.ellipse([(x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k], fill=fill)

    def glaze(self, polys, color, alpha: float):
        """半透明面（盖在已经画好的网格上）。polys = 一个或多个多边形：先并成一张遮罩再一次合成，相邻两块之间不留接缝。"""
        from PIL import Image, ImageDraw
        k = self.k
        if polys and not isinstance(polys[0][0], (list, tuple)):
            polys = [polys]
        polys = [p for p in polys if len(p) >= 3]
        if not polys:
            return
        # 只在多边形的外接框里合成（整张画布大小的遮罩 + 色块每次要分配、合成几十 MB；平移整数像素，栅格化逐像素不变）
        xs_ = [x * k for pts in polys for x, _y in pts]
        ys_ = [y * k for pts in polys for _x, y in pts]
        W_, H_ = self.img.size
        bx0, by0 = max(0, math.floor(min(xs_)) - 2), max(0, math.floor(min(ys_)) - 2)
        bx1, by1 = min(W_, math.ceil(max(xs_)) + 3), min(H_, math.ceil(max(ys_)) + 3)
        if bx1 <= bx0 or by1 <= by0:
            return
        mask = Image.new("L", (bx1 - bx0, by1 - by0), 0)
        md = ImageDraw.Draw(mask)
        for pts in polys:
            md.polygon([(x * k - bx0, y * k - by0) for x, y in pts], fill=round(255 * alpha))
        self.img.paste(Image.new("RGBA", mask.size, tuple(color) + (255,)), (bx0, by0), mask)

    def text(self, x, y, s, u, fill, font="sans", weight=400, anchor="l", ls=0) -> float:
        return self.ty.draw(self.d, x, y, s, u, fill, font, weight, anchor, ls)

    def cloth(self, x1, y1, x2, y2, cut=None, transparent_corner=False):
        """行 / 卡片的"布"：--surface-3 面 + 内侧 2u 处 1u 明线 + 右上角单角剪口。"""
        cut = S["cut"] if cut is None else cut
        face = _rgb(S["surface3"])
        self.poly([(x1, y1), (x2 - cut, y1), (x2, y1 + cut), (x2, y2), (x1, y2)], fill=face)
        self.poly([(x1 + 2, y1 + 2), (x2 - cut - 1, y1 + 2), (x2 - 2, y1 + cut + 1), (x2 - 2, y2 - 2), (x1 + 2, y2 - 2)],
                  outline=_mix((255, 255, 255), S["line_a"], face), w=1)
        return face

    def png(self, clip=None, colors: int = 0, defer: bool = False):
        """导出 PNG。defer = True：缩到导出尺寸（self.out，动图要用）之后，编码放到旁边一条线程里做，返回一个无参函数，
        调用它等编码完拿到同样的字节（出卡提速：PNG 编码和动图编码同时进行，结果不变）。"""
        if defer:
            box: dict = {"out": threading.Event()}

            def run():
                try:
                    box["v"] = self._png(clip, colors, box["out"])
                except BaseException as e:                     # 原样交给调用方（和不 defer 时一样往外抛）
                    box["e"] = e
                finally:
                    box["out"].set()
            th = threading.Thread(target=run, name="card-png", daemon=True)
            th.start()
            box["out"].wait()                                  # 等缩放做完（self.out 就位），编码继续在线程里跑

            def get():
                th.join()
                if "e" in box:
                    raise box["e"]
                return box.get("v")
            return get
        return self._png(clip, colors)

    def _png(self, clip=None, colors: int = 0, ready=None) -> bytes | None:
        from PIL import Image
        img = self.img
        if clip:                                               # 外框剪口：剪掉的角透明
            mask = Image.new("L", img.size, 0)
            from PIL import ImageDraw
            ImageDraw.Draw(mask).polygon([(x * self.k, y * self.k) for x, y in clip], fill=255)
            img.putalpha(mask)
        else:
            img = img.convert("RGB")
        out = img.resize((round(self.w * SCALE), round(self.h * SCALE)), Image.LANCZOS)
        self.out = out                                         # 导出尺寸的全彩图（动态字标在它上面逐帧叠扫光）
        if ready is not None:
            ready.set()
        buf = io.BytesIO()
        out.save(buf, "PNG", compress_level=6)
        data = buf.getvalue()
        if colors or len(data) > PALETTE_OVER:               # colors > 0：文字为主的图直接出调色板 PNG（小很多，颜色够用）
            buf = io.BytesIO()
            if out.mode == "RGBA":
                out.quantize(colors or 256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save(buf, "PNG", optimize=True)
            else:
                out.quantize(colors or 256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(buf, "PNG", optimize=True)
            data = buf.getvalue()
        return data if len(data) <= MAX_BYTES else None


# ---------------------------------------------------------------- 行数据
def _disp(v) -> float:
    from . import score8
    return score8.disp(v)


def _sc(v) -> str:
    from . import score8
    return score8.disp_text(v)


def _team_ranks(rows: list) -> None:
    """队内名次按**显示值**算并列（ui-spec §3.1：一位小数评分相同 = 同名次，`1 1 3 4 5`，所有第 1 名都是金色）；行的先后
    仍是 `team_order`（内部精确分），所以并列的人顺序稳定。未计分的名次 0。斗魂 = 小队内。"""
    from . import score8
    groups: dict = {}
    for r in rows:
        groups.setdefault(r["group"], []).append(r)
    for rs in groups.values():
        for r, k in zip(rs, score8.rank_display([r["total"] for r in rs], [r["scored"] for r in rs])):
            r["rank"] = k


def _row(name, champion, role, title, total, trank, n_all, me, mvp, scored, six, ranks, group=0, place=0, mine=True,
         how="", bot=False, fame=None) -> dict:
    """fame = 这名玩家装备的名人堂称号 id（只有"我"和开黑队友有）：有才带 "fame" 键，整卡上这一行的本局称号画成胶囊。"""
    row = {"name": name, "champion": champion, "role": role or "", "title": title or "", "how": how or "",
           "total": float(total or 0), "trank": int(trank or 0), "n_all": n_all, "me": bool(me), "mvp": bool(mvp),
           "scored": bool(scored), "mine": bool(mine), "six": dict(six or {}), "ranks": dict(ranks or {}), "group": group,
           "place": int(place or 0), "rank": 0, "bot": bool(bot), "comment": "", "color": ""}
    if fame:
        row["fame"] = fame
    return row


def rank_rows_from_report(rep, scope: str = "mine", lang: str = "zh", fame: dict | None = None) -> list:
    """scope = "mine"（我们这一队，`postgame.squad` 的顺序）/ "all"（全场，按总分）。
    fame = rep.fame（{pid: 名人堂称号 id}，只有"我"和开黑队友）：传了才给自家行带上称号（整卡胶囊）；不传 = 和以前一样。"""
    from . import bets, broadcast, postgame as P
    lang = _lang(lang)
    ok = P.rated(rep)
    arena = rep.mode == "CHERRY"
    ps = P.squad(rep) if scope in ("mine", "squad") else sorted(rep.players, key=P.team_order_key)
    mine = {id(p) for p in P.squad(rep)}
    rows = [_row(p.name, p.champion, getattr(p, "role", ""), broadcast.text(p.btitle, lang), p.total, p.trank, len(rep.players),
                 p.me, p.mvp, ok and not getattr(p, "afk", False), p.six, p.ranks,
                 group=(p.sub if arena and p.sub else p.team), place=getattr(p, "place", 0), mine=id(p) in mine,
                 how=broadcast.how(p.btitle, lang) if p.btitle else "",
                 fame=(fame or {}).get(bets.default_pid_of(p)) if fame and id(p) in mine else None) for p in ps]
    for r, p in zip(rows, ps):
        r["key"] = p.key
        if r["mine"] and r["scored"]:                        # 短评只给自家人（斗魂 = 我方小队）；对面 / 挂机没有
            r["comment"] = P.comment_of(p, rep, lang)
    _team_ranks(rows)
    _pal.assign(rows, "arena" if arena else "")
    return rows


def rank_rows_from_game(game: dict, scope: str = "mine", slots: dict | None = None, lang: str = "zh") -> list:
    """game = postgame.game_detail（sv 3）。slots 是旧接口留下的参数（线色序号），现在不用。"""
    from . import broadcast, postgame as P, score8
    lang = _lang(lang)
    s8 = (game or {}).get("s8") or {}
    ok = not s8.get("unrated")
    teams = (game or {}).get("teams") or []
    n_all = sum(len(t.get("players") or []) for t in teams)
    rows = []
    every = [p for t in teams for p in t.get("players") or []]
    field = dict(zip(map(id, every), score8.rank_display([p.get("tot") or 0 for p in every], [ok and not p.get("afk") for p in every])))
    for ti, t in enumerate(teams):
        if scope != "all" and ti != 0:
            continue
        for p in t.get("players") or []:
            ns = type("N", (), {"afk": bool(p.get("afk")), "total": p.get("tot") or 0, "mvp": bool(p.get("mvp")),
                                "six": p.get("six") or {}, "name": p.get("name", "")})
            rows.append((P.team_order_key(ns), _row(p.get("name", ""), p.get("champion", ""), p.get("role") or "",
                                                     broadcast.text(p.get("bt") or "", lang), p.get("tot"), field.get(id(p)) if p.get("trk") else 0, n_all,
                                                     p.get("me"), p.get("mvp"), ok and not p.get("afk"), p.get("six"), p.get("ranks"),
                                                     group=t.get("team", ti), place=p.get("place", 0), mine=ti == 0)))
            rows[-1][1]["key"] = p.get("key") or ""
            if ti == 0 and ok and not p.get("afk"):
                rows[-1][1]["comment"] = str((p.get("cm") or {}).get(lang) or "")
    rows = [r for _k, r in sorted(rows, key=lambda x: x[0])]
    _team_ranks(rows)
    _pal.assign(rows, "arena" if (game or {}).get("mode") == "CHERRY" else "")
    return rows


def arena_teams(rows: list) -> list:
    """斗魂：[(队伍名次, [行…队内按总分])]，按队伍名次排。读不到名次的按队内最高分排在后面。"""
    teams: dict = {}
    for r in rows:
        teams.setdefault(r["group"], []).append(r)
    order = sorted(teams.values(), key=lambda rs: (min((r["place"] or 99) for r in rs), -max(r["total"] for r in rs)))
    out = []
    for i, rs in enumerate(order):
        place = min((r["place"] or 0) for r in rs) or i + 1
        out.append((place, sorted(rs, key=lambda r: (not r["scored"], -r["total"], r["name"]))))
    return out


def list_order(rows: list, arena: bool = False) -> list:
    """所有列表的唯一顺序（规格 `players[].list_order`）：峡谷 / 大乱斗 = 传入顺序（squad）；斗魂 = 队伍名次 → 队内名次。"""
    if not arena:
        return list(rows)
    return [r for _place, rs in arena_teams(rows) for r in rs]


def _clock(sec: float) -> str:
    return f"{int(sec) // 60}:{int(sec) % 60:02d}"


def _head(result, place, queue, rank, clock, kills, eog, profile, axes, teams, lang, size: int = 0, cut: int = 0) -> dict:
    tx = TEXT[lang]
    l1 = [x for x in (queue, rank) if x]
    l2 = [clock] + ([tx["kills"].format(a=kills[0], b=kills[1])] if kills else []) + ([tx["eog"]] if eog else [])
    if profile == "arena":
        cut = cut if 0 < cut < teams else max(1, teams // 2)          # 前几名算胜：有 win 标志按它数，否则一半
        l1 = [x for x in (queue, tx["teams"].format(n=teams) if teams else "",
                          tx["team_size"].format(n=size) if size else "", clock) if x]
        l2 = [tx["top_half"].format(n=cut)] if teams >= 2 else []
    return {"result": result, "place": place, "l1": l1, "l2": l2, "profile": profile, "axes": axes, "teams": teams,
            "team_size": size if profile == "arena" else 0, "win_cut": cut if profile == "arena" else 0,
            "info": " · ".join(l1 + l2)}


def head_from_report(rep, lang: str = "zh") -> dict:
    from . import matchdata, postgame as P
    lang = _lang(lang)
    m = rep.score8 or {}
    src = m.get("src") or {}
    prof = m.get("profile") or "sr"
    me = next((p for p in rep.players if p.me), None)
    place = int(getattr(me, "place", 0) or 0) if rep.mode == "CHERRY" else 0
    rank = ""
    if rep.avg_rank and int(rep.avg_rank.get("n") or 0) >= 3 and prof == "sr":
        rank = matchdata.rank_text(rep.avg_rank, lang)
    kills = None
    if rep.mode != "CHERRY" and rep.mine and rep.others:
        kills = (sum(p.kills for p in rep.mine), sum(p.kills for p in rep.others))
    eog = not src.get("match") and not src.get("timeline") and prof == "sr"
    teams = size = cut = 0
    if rep.mode == "CHERRY":                                  # 队数 / 每队人数 / 前几名算胜：都从数据数，不写死
        grp: dict = {}
        for p in rep.players:
            grp.setdefault(p.sub or p.team, []).append(p)
        teams, size = len(grp), max(len(v) for v in grp.values()) if grp else 0
        cut = sum(1 for v in grp.values() if any(q.win for q in v))
    axes = [k for k in (m.get("axes") or P.SIX) if k not in set(m.get("na") or ())]
    head = _head("place" if place else ("win" if rep.win else "lose"), place, P.queue_label(rep, lang), rank, _clock(rep.length),
                 kills, eog, prof, axes, teams, lang, size, cut)
    tc = getattr(rep, "team_comment", None) or {}
    head["roast"] = str(tc.get(lang) or "")                   # round 4：全队一句话（输了而且全队都差才有）；画不画由调用方决定
    return head


def head_from_game(game: dict, lang: str = "zh") -> dict:
    from . import matchdata, postgame as P
    lang = _lang(lang)
    game = game or {}
    s8 = game.get("s8") or {}
    mode = game.get("mode", "")
    teams_ = game.get("teams") or []
    place = next((int(p.get("place") or 0) for t in teams_ for p in t.get("players") or [] if p.get("me")), 0)
    prof = s8.get("profile") or "sr"
    rk = s8.get("rank")
    rank = matchdata.rank_text(rk, lang) if isinstance(rk, dict) and int(rk.get("n") or 0) >= 3 and prof == "sr" else ""
    sc_ = game.get("score") or []
    kills = (sc_[0], sc_[1]) if len(sc_) == 2 and mode != "CHERRY" else None
    na = set(s8.get("na") or ())
    arena = place and mode == "CHERRY"
    head = _head("place" if arena else ("win" if game.get("win") else "lose"), place if arena else 0,
                 P.MODE_NAMES[lang].get(mode, mode or "?"), rank, _clock(game.get("len") or 0), kills, False, prof,
                 [k for k in (game.get("axes") or P.SIX) if k not in na], len(teams_) if mode == "CHERRY" else 0, lang,
                 max((len(t.get("players") or []) for t in teams_), default=0) if mode == "CHERRY" else 0,
                 sum(1 for t in teams_ if t.get("win") or any(q.get("win") for q in t.get("players") or [])) if mode == "CHERRY" else 0)
    head["roast"] = str((game.get("team_comment") or {}).get(lang) or "")
    return head


def _result_word(head: dict, lang: str) -> str:
    tx = TEXT[lang]
    if head.get("result") == "place":
        n = head.get("place") or "?"
        if lang == "en" and isinstance(n, int):
            return f"{n}{'TH' if 10 <= n % 100 <= 20 else {1: 'ST', 2: 'ND', 3: 'RD'}.get(n % 10, 'TH')}"
        return tx["place"].format(n=n)
    return tx.get(head.get("result") or "", tx["end"])


# ---------------------------------------------------------------- 结果字标（2.2.x 战报字体 P1）
# 胜利：得意黑加粗 + 一道 Z 字闪电劈开错位 + 亮金渐变（中间一条折光）+ 暖金外发光 + 一道斜向扫光；
# 战败 / DEFEAT：同一字形，灰白渐变 + 大理石纹（George 2026-12-18："失败延续胜利的灵感，灰白渐变，闪电质感换成大理石"）。
# 其余（结束 / 第 n 名 / 重开）仍是平涂展示字。全部按字号的 1/30 当单位（m），所以任何字号比例都一样；随机纹理用固定种子，
# 同样的输入出同样的像素。机器人发的整卡另出一份动图（render_card(motion=…)）：只有字标在动，扫光 + 外发光呼吸。
MARK = {
    "size": 1.12,                    # 字标字号 = 展示字字号 × size（效果描边会吃掉一点视觉大小）
    "bold": 0.45, "outline": 0.8, "shadow": 1.1,                       # 单位 m = 字号 / 30
    "cut": {"y0": 0.60, "y1": 0.40, "off": (1.8, 0.7), "w": 1.8},     # Z 字劈口：左右高度（字高比例）、下半截错开、切口宽
    "gold": ((0, (255, 251, 214)), (0.22, (255, 230, 96)), (0.46, (255, 201, 24)), (0.50, (255, 247, 196)),
             (0.55, (255, 188, 0)), (1, (226, 132, 0))),
    "glow": ((255, 196, 20), 0.59, 1.0, 2.2),                         # 颜色、强度、外扩 m、模糊 m
    "marble": ((0, (250, 250, 252)), (0.55, (214, 217, 224)), (1, (150, 154, 166))),
    "vein": (92, 98, 116),
    "ink": (7, 11, 28),
    # 动图：扫一遍 18 帧 × 40 ms（GIF 帧时长只能精确到 10 ms，45 写出去也是 40），扫完停 10 s（报告反馈 1218：和雷达轮换同图，
    # 字标不再每 2.5 s 抢一次戏）。lead = 首帧（静态 PNG 那一帧）先停多久再扫。
    "frames": 18, "frame_ms": 40, "hold_ms": 10000, "lead_ms": 300,
}
# 本机小窗（App 的 webp，_motion）的节奏独立于 Discord GIF：保持 ② 期原值（扫一遍 18 × 45 ms、停 1.8 s）。
# MARK 的 frame_ms / hold_ms 只管 Discord 整卡 GIF（spin_plan），改它不许动到本机（reviewer 1219）。
MARK_LOCAL = {"frame_ms": 45, "hold_ms": 1800}
# 雷达叠图轮换（Discord 整卡 GIF，方案乙）：每人置顶停 seg ms（只写 1 帧、用帧延时停留，不写重复帧）；换人 = tr 帧 × step ms 的短过渡
# （tr − 1 帧中间态 + 1 帧落定），缓动 --ease-sew。一圈 = 人数 × seg。字标在一圈里扫 sweeps 次（按「扫完停约 10 s」算），
# 都落在某个人的停留段里、不和换人同时发生（ui-skill §3.3 同一时刻只让一个东西当主角）。
# 超过 1 MB：fallback 档从省帧到 ×2 导出依次变小（过渡 4 → 2 帧、扫光 2 → 1 次、扫光 18 → 9 帧、×2）；按第 0 档的逐帧字节估算
# 直接跳到放得下的档，最多编码 3 次（_motion_gif）；都不行才只发静态图。
SPIN = {"seg": 5000, "tr": 4, "step": 60, "ease": (.6, .1, .3, 1),
        "fallback": ({"tr": 4, "sweeps": 0, "sweep_n": 18, "scale": 3}, {"tr": 2, "sweeps": 0, "sweep_n": 18, "scale": 3},
                     {"tr": 2, "sweeps": 1, "sweep_n": 18, "scale": 3}, {"tr": 2, "sweeps": 1, "sweep_n": 9, "scale": 3},
                     {"tr": 4, "sweeps": 0, "sweep_n": 18, "scale": 2}, {"tr": 2, "sweeps": 1, "sweep_n": 9, "scale": 2}),
        # 竖版带雷达（第 2 个 PR，约 1,060–1,290u 高）：×3 的第 0 帧就占了大半个 1 MB，英文峡谷胜在 ×3 下要减帧才放得下 →
        # 竖版 GIF 默认 ×2 导出（800 px 宽，手机 280 pt × 3 ≈ 840 px），不减帧；静态 PNG 仍是 ×3。
        "fallback_tall": ({"tr": 4, "sweeps": 0, "sweep_n": 18, "scale": 2}, {"tr": 2, "sweeps": 0, "sweep_n": 18, "scale": 2},
                          {"tr": 2, "sweeps": 1, "sweep_n": 9, "scale": 2})}
# 雷达叠放（George 12-30：「大的在最下面，越小的越在上面，每个雷达都看得见」）：静态卡和 Discord GIF 都画同一张叠图，GIF 里雷达
# 不再轮换。叠放次序 = radar_order（多边形实际面积从大到小，面积相同按队内名次：名次好的压在上面）。每一层：身份色原色描边，
# 最上面一层 w u、往下每层粗 step u（两条线重合时下面那条从两边露一道边）；面 fill（每层一样，中心最多被五层叠到约 1 − (1 − fill)^5
# ≈ 27%）；顶点不打点（只有接缝的圆头）。
# 评审修正（盲评 12-30）：读不到的维（n/a）不画顶点，也不拉到圆心：两边在场的顶点之间用一条细点线跨过去（na = "dot"，na_w u 宽、
# na_dash = (实, 空) u；"gap" = 断开不画；"thin" = 细实线），面只铺在场的顶点。每一维都在最低分（显示 3.0 → 半径 0）的人
# 不再缩成圆心一个点：在场的顶点最远都不到 min_r u 时，每个在场的顶点画在 min_r u（一个很小的同色多边形）。一维都读不到
# （计分了但全 n/a）的人：圆心一个 zero_r 的身份色实心点。RADAR_SPIN = True 回到旧的「置顶第一名 + GIF 轮换」（见 NOTES：建议这一 PR 之后删掉）。
# 运维开关（环境变量，出卡时现读，整个进程生效，不是按请求的开关）：
#   SEAMSTRESS_REPORT_FLAG=0 / off / false / no → 整卡回到 main（report_skin.card_skin 退回 skin_for，雷达也回到轮换），一个开关就是全部回滚；
#   SEAMSTRESS_RADAR_SPIN=1 / on / true / yes → 只把雷达回到轮换（拼旗卡照旧）；=0 / off / false / no → 强制叠放（压过上面那一条）。
# 两个都没设 → 看模块常量 RADAR_SPIN（测试用 conftest.spin_on 改它）。
RADAR_SPIN = False
RADAR_SPIN_ENV = "SEAMSTRESS_RADAR_SPIN"
REPORT_FLAG_ENV = "SEAMSTRESS_REPORT_FLAG"
_ENV_ON, _ENV_OFF = ("1", "on", "true", "yes"), ("0", "off", "false", "no")


def env_switch(name: str) -> bool | None:
    """环境变量开关：1 / on / true / yes → True，0 / off / false / no → False（不分大小写、去空白），没设或别的值 → None。"""
    v = os.environ.get(name)
    v = v.strip().lower() if v is not None else None
    return True if v in _ENV_ON else False if v in _ENV_OFF else None


def radar_spin() -> bool:
    """这一张卡的雷达走不走旧的轮换（每张卡读一次）：SEAMSTRESS_RADAR_SPIN 设了就听它；没设、SEAMSTRESS_REPORT_FLAG 关着 →
    轮换（总开关 = 整卡回到 main）；都没设 → RADAR_SPIN。"""
    v = env_switch(RADAR_SPIN_ENV)
    if v is not None:
        return v
    if env_switch(REPORT_FLAG_ENV) is False:
        return True
    return bool(RADAR_SPIN)
RADAR_STACK = {"w": 1.6, "step": 0.3, "fill": 0.06, "zero_r": 2.2, "min_r": 3.0, "na": "dot", "na_w": 1.3, "na_dash": (2.0, 2.0)}
# 两个人的形状重合（或几乎重合）时，271 px 下下面那条线被上面那条整个盖住（粗一档的「露边」只有 0.15u ≈ 0.07 px）。只在测到重合时
# 处理上面那一层（radar_coincide）：平均每个顶点半径差 < t u（t = 最上层线宽 1.6u；样张里正常卡最近的一对是 3.4u）。
# how: "dash" = 上层描边改虚线 dash = (实, 空) u，空当里露出下层的颜色；None = 不处理。上层的面、金圈都不动。
RADAR_COINCIDE = {"t": 1.6, "how": "dash", "dash": (5.0, 4.0)}


def _grad(size, stops):
    from PIL import Image
    w, h = size
    col = Image.new("RGB", (1, max(1, h)))
    for y in range(h):
        t = y / max(1, h - 1)
        for (a, ca), (b, cb) in zip(stops, stops[1:]):
            if a <= t <= b:
                f = (t - a) / ((b - a) or 1)
                col.putpixel((0, y), tuple(int(ca[i] + (cb[i] - ca[i]) * f) for i in range(3)))
                break
    return col.resize(size)


def _grow(m, r: int):
    from PIL import ImageFilter
    return m.filter(ImageFilter.MaxFilter(r * 2 + 1)) if r > 0 else m


def _zcut(m, mu: float):
    """一道 Z 字闪电把字劈开：切口透明，下半截错开。"""
    from PIL import Image, ImageChops, ImageDraw
    c = MARK["cut"]
    w, h = m.size
    y0, y1 = c["y0"], c["y1"]
    pts = [(-4, h * y0), (w * .36, h * (y0 - .05)), (w * .30, h * (y1 + .14)), (w * .70, h * (y1 + .08)),
           (w * .64, h * (y1 - .04)), (w + 4, h * (y1 - .10))]
    below = Image.new("L", m.size, 0)
    ImageDraw.Draw(below).polygon(pts + [(w + 4, h), (-4, h)], fill=255)
    lower = ImageChops.multiply(m, below)
    upper = ImageChops.subtract(m, lower)
    lower = ImageChops.offset(lower, int(c["off"][0] * mu), int(c["off"][1] * mu))
    cut = Image.new("L", m.size, 0)
    ImageDraw.Draw(cut).line(pts, fill=255, width=max(2, int(c["w"] * mu)))
    return ImageChops.subtract(ImageChops.lighter(upper, lower), cut)


def _marble(size, mu: float):
    """大理石纹理（L：0 = 无纹，255 = 纹心）。半分辨率算、再放大（纹理本来就是软的）；固定种子。"""
    import random
    from PIL import Image, ImageFilter
    w, h = max(2, size[0] // 2), max(2, size[1] // 2)
    rnd = random.Random(7)
    u = mu / 2

    def noise(sc):
        sc = max(2, int(sc))
        n = Image.new("L", (max(2, w // sc), max(2, h // sc)))
        n.putdata([rnd.randrange(256) for _ in range(n.size[0] * n.size[1])])
        return n.resize((w, h), Image.BICUBIC).filter(ImageFilter.GaussianBlur(sc / 3))
    a, b = noise(9 * u).load(), noise(3 * u).load()
    out = Image.new("L", (w, h))
    px = out.load()
    for y in range(h):
        for x in range(w):
            t = (x * .9 + y * 1.6) / (7.5 * u) + a[x, y] / 255 * 5.5 + b[x, y] / 255 * 1.2
            v = abs(math.sin(t))
            px[x, y] = 0 if v > .16 else int(255 * (1 - v / .16) ** 1.6)
    return out.resize(size, Image.BICUBIC)


def _streak(m, mu: float, t: float = 0.0, a: int = 200):
    """斜向扫光（RGBA，只在字面上）。t = 0 → 停在左侧的那一道（静态图）；动图里 t 从 0 走到 1 扫过整个字。"""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    w, h = m.size
    x0 = w * (.18 if t <= 0 else -.3 + t * 1.6)
    band = Image.new("L", m.size, 0)
    ImageDraw.Draw(band).polygon([(x0, 0), (x0 + w * .12, 0), (x0 + w * .12 - h * .35, h), (x0 - h * .35, h)], fill=255)
    band = ImageChops.multiply(band.filter(ImageFilter.GaussianBlur(1.4 * mu)), m)
    o = Image.new("RGBA", m.size, (255, 255, 240, 255))
    o.putalpha(band.point(lambda v: v * a // 255))
    return o


def _glow(m, mu: float, k: float = 1.0, cache: dict | None = None):
    """外发光层。cache（同一张遮罩逐帧调用时传同一个 dict）：外扩 + 模糊只做一次，逐帧只改强度 k（结果逐像素相同）。"""
    from PIL import Image, ImageFilter
    col, a, grow, blur = MARK["glow"]
    g = cache.get("g") if cache is not None else None
    if g is None:
        g = _grow(m, int(grow * mu)).filter(ImageFilter.GaussianBlur(blur * mu))
        if cache is not None:
            cache["g"] = g
    o = Image.new("RGBA", m.size, col + (255,))
    o.putalpha(g.point(lambda v: int(v * a * k)))
    return o


def mark_layers(word: str, px: int, lose: bool, font: str | None = None) -> dict | None:
    """结果字标 → {"img": RGBA（静态成品）, "mask": L（字面，动图扫光用）, "ink": (左, 上, 右, 下) 墨迹框, "mu": 单位像素}。
    px = 字号像素。画不出来（没有 PIL / 字体）→ None。"""
    try:
        from PIL import Image, ImageChops, ImageDraw, ImageFont
    except ImportError:
        return None
    font = font or font_path("display", 400)
    if not font:
        return None
    mu = px / 30
    pad = int(px * .35)
    f = ImageFont.truetype(font, px)
    l, t, r, b = f.getbbox(word)
    m = Image.new("L", (r - l + pad * 2, b - t + pad * 2), 0)
    ImageDraw.Draw(m).text((pad - l, pad - t), word, font=f, fill=255)
    m = _grow(m, max(1, int(MARK["bold"] * mu)))
    if not lose:
        m = _zcut(m, mu)
    w, h = m.size
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if not lose:
        img.alpha_composite(_glow(m, mu))
    ow, sh = max(2, int(MARK["outline"] * mu)), int(MARK["shadow"] * mu)
    edge = _grow(m, ow)
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    shadow.putalpha(ImageChops.offset(edge, sh, sh).point(lambda v: v * 150 // 255))
    img.alpha_composite(shadow)
    ink = Image.new("RGBA", (w, h), MARK["ink"] + (255,))
    ink.putalpha(edge)
    img.alpha_composite(ink)
    if lose:
        fill = Image.composite(Image.new("RGB", (w, h), MARK["vein"]), _grad((w, h), MARK["marble"]),
                               _marble((w, h), mu).point(lambda v: v * 170 // 255))
    else:
        fill = _grad((w, h), MARK["gold"])
    face = fill.convert("RGBA")
    face.putalpha(m)
    img.alpha_composite(face)
    if not lose:
        img.alpha_composite(_streak(m, mu))
    box = edge.getbbox() or (0, 0, w, h)
    return {"img": img, "mask": m, "ink": box, "mu": mu}


def _result_mark(cv: "_Cv", x: float, y: float, head: dict, lang: str, u: float, shift: tuple = (0.0, 0.0)) -> float:
    """页眉的结果字标：胜 / 负 → mark_layers（左对齐 x、墨迹垂直中心 y）；其余 → 平涂展示字。返回宽度（u）。
    shift = (dx, dy) u：在默认位置上整体平移（皮肤的页眉版式，HEAD_LAYOUT 的 mark_dx / mark_dy）。默认位置的字标图层上缘会被
    钳在画布顶上（软光比页眉高），所以平移加在钳之后：挪多少就是多少，不会被钳吃掉一截。"""
    word = _result_word(head, lang)
    res = head.get("result")
    if res in ("win", "lose"):
        lay = None
        try:
            lay = mark_layers(word, round(u * MARK["size"] * cv.k), res == "lose")
        except Exception:
            log.warning("结果字标渲染出错，改用平涂", exc_info=True)
        if lay:
            l, t, r, b = lay["ink"]
            px, py = round(x * cv.k) - l, round(y * cv.k - (t + b) / 2)
            pos = (max(0, px) + round(shift[0] * cv.k), max(0, py) + round(shift[1] * cv.k))
            cv.img.alpha_composite(lay["img"], pos)
            cv.mark = dict(lay, pos=pos, lose=res == "lose")
            return (r - l) / cv.k
    cv.text(x + shift[0], y + shift[1], word, u, cv.c("text2" if res == "lose" else "text"), "display", ls=1)
    return cv.ty.width(word, u, "display", ls=1)


def _semantic_rgb() -> list:
    """承担含义的颜色（REPORT_STYLE 里所有色 token：位置色 p1–p5 / 平均、"我"的薰衣草、金色、正文白…，再加纯白）。
    GIF 调色板必须给它们各留一格：小面积色块（位置色条）在中位切分里会被并进大色块，变成灰褐 / 灰蓝（PM 审 PR 42）。"""
    out = []
    for k in S:
        v = S[k]
        if isinstance(v, str) and v.startswith("#") and len(v) == 7 and _rgb(v) not in out:
            out.append(_rgb(v))
    return out + [(255, 255, 255)] if (255, 255, 255) not in out else out


def _radar_keep(rd, imgs: list, scale: float) -> list:
    """雷达图例色签 + 叠图线这张卡上实际画出来的颜色（线上 GIF 里没置顶的人的色签 / 线被并成邻近色，最坏 ΔE2000 12；
    测试 tests/test_report_diamond.py::test_gif_keeps_legend_mixes）。
    _semantic_rgb 只给纯身份色留了格；没置顶的人的色签是 _mix(身份色, .7, 底)、线是 _mix(身份色, rest_mix, 底)，面积小，
    排不进首帧前 48 种常见色，中位切分又把它们和邻近的大色块并成一格。imgs = 这张动图用到的每个雷达状态（导出像素的小图，
    原点 = rd["box"] 左上）：按图例几何取每个色签内部的实色（众数），线色按同一张小图里两枚色签之间的底预混。各留一格。"""
    g, rows = rd["geo"], rd["rows"][:5]
    bx, by = rd["box"][:2]
    cw = g["chip_w"] if g.get("legend") == "side" else g["lw"] / 5
    gap = 5 if g.get("legend") == "side" else 6
    rest = S["wide"]["dims"]["radar"]["rest_mix"]

    def mode(im, x0, y0, x1, y1):
        c = im.crop((round((x0 - bx) * scale), round((y0 - by) * scale), round((x1 - bx) * scale), round((y1 - by) * scale)))
        c = c.getcolors(1 << 16)
        return tuple(max(c)[1][:3]) if c else None
    out: list = []
    for im in imgs:
        face = mode(im, g["lx"] + cw - gap * .7, g["ly"] - .5, g["lx"] + cw - gap * .3, g["ly"] + .5)
        for i, r in enumerate(rows):
            col = _rgb(S[r.get("color") or "p1"])
            x = g["lx"] + i * cw
            line = col if rd.get("stack") else face and _mix(col, rest, face)          # 叠放：线是身份色原色
            for c in (mode(im, x + 1, g["ly"] - .5, x + cw - gap - 1, g["ly"] + .5), line):
                if c and c not in out:
                    out.append(c)
    return out


# 叠放：GIF 的线色要和发出去的 PNG 一样。PNG 是整卡 FASTOCTREE 256 色（_Cv._png），GIF 是自己的中位切分：线压在上层面底下的
# 那些预混色两边各并各的格，名人堂卡上 GIF 和 PNG 的线色差到 ΔE 5–6（评审 PR 183：hf_lighthouse 负局 p3）。这里在 GIF 里照 PNG
# 同样的算法把整卡量化一次（30 ms 级，结果和 PNG 逐像素相同），雷达块里离某个身份色 ΔE ≤ de 的 PNG 颜色按像素数从多到少
# 每个身份色留 per 格：GIF 量化时这些像素就落在 PNG 的同一个颜色上。
STACK_TONES = {"de": 2.0, "per": 6}


def _stack_png_tones(cv, rd) -> list:
    from PIL import Image
    from .palette import _lin, de2000, lab
    out = getattr(cv, "out", None)
    if out is None:
        return []
    x0, y0, x1, y1 = rd["box"]
    q = out.quantize(256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE) if out.mode == "RGBA" else \
        out.quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    crop = q.crop((round(x0 * SCALE), round(y0 * SCALE), round(x1 * SCALE), round(y1 * SCALE))).convert("RGB")
    got = sorted(((n, tuple(c[:3])) for n, c in crop.getcolors(1 << 16) or []), key=lambda t: (-t[0], t[1]))
    L = {}

    def lab8(c):
        if c not in L:
            L[c] = lab(tuple(_lin(v / 255) for v in c))
        return L[c]
    keep: list = []
    for r in rd["rows"][:5]:
        if not r.get("scored"):
            continue
        col = _rgb(S[r.get("color") or "p1"])
        near = [c for _n, c in got if c != col and de2000(lab8(c), lab8(col)) <= STACK_TONES["de"]]
        keep += [c for c in near[:STACK_TONES["per"]] if c not in keep]
    return keep


def _ident_regions(cv, scale: float) -> list:
    """承担身份的区域（导出像素）：每行左边的队员色条那一竖条 + 雷达框（含图例色签、叠图线）。"""
    out = []
    rows = getattr(cv, "row_slots", None) or []
    if rows:
        x0 = min(r["box"][0] for r in rows)
        out.append((round((x0 - 2) * scale), round(min(r["box"][1] for r in rows) * scale),
                    round((x0 + 6) * scale), round(max(r["box"][3] for r in rows) * scale)))
    rd = getattr(cv, "radar", None)
    if rd:
        out.append(tuple(round(v * scale) for v in rd["box"]))
    return out


def _ident_keep(rgb, cv, scale: float, have=(), sel: float = 8.0, per: int = 3, min_px: int = 8) -> list:
    """[战报动效 · v6e 调色板补丁] 身份元素实际画出来的颜色各留一格：队员色条（身份色）、图例色签（_mix(身份色, .7 + .3e, 底)）、
    雷达线（_mix(身份色, rest_mix + (1 − rest_mix)e, 底)，e = 0 / 1 两种都算）。在静态帧的身份区域里，取离每个预期色
    ΔE2000 ≤ sel 的像素里面积最大的 per 种颜色（≥ min_px 像素）和这一组像素的平均色。
    为什么要：动效帧多、动效颜色（cv.gif_colors）也要留格，中位切分剩下的格数变少，压在面底下 / 抗锯齿的身份色就被并狠了。
    只给定稿动效的卡用（_gif_encode 里 cv.motion_fx）：别的卡（经典卡、总开关关着）一个字节不变。"""
    from .palette import lab, _lin, de2000
    regs = _ident_regions(cv, scale)
    rd = getattr(cv, "radar", None)
    exp = []
    for r in getattr(cv, "row_slots", None) or []:
        exp.append(_rgb(S[r["row"].get("color") or "p1"]))
    if rd:
        R = S["wide"]["dims"]["radar"]
        for r in rd["rows"][:5]:
            col = _rgb(S[r.get("color") or "p1"])
            for e in (0.0, 1.0):
                exp += [_mix(col, .7 + .3 * e, cv.face), _mix(col, R["rest_mix"] + (1 - R["rest_mix"]) * e, cv.face)]
    # 不留进程级缓存（PR 189 第二轮审查：没有上限的模块级 dict、别的线程 clear 时读到一半会 KeyError）。量过：16 张卡
    # 跨卡缓存能省掉 47 % 的 ΔE2000，每张卡只快约 70 ms（_ident_keep 0.17 → 0.24 s，整卡出图约 4–5 s），不值得一把锁。
    # 一次调用里 (颜色, 预期色) 本来就不重复（预期色去过重），Lab 按颜色算一次。
    def lab8(c):
        return lab(tuple(_lin(v / 255) for v in c[:3]))

    def de(c, e_, le):
        return de2000(labs[c], le)
    cnt: dict = {}
    for box in regs:
        for n, col in rgb.crop(box).getcolors(1 << 20) or []:
            cnt[col[:3]] = cnt.get(col[:3], 0) + n
    labs = {c: lab8(c) for c in cnt}
    byL = sorted(cnt, key=lambda c: labs[c][0])
    Ls = [labs[c][0] for c in byL]
    out = []
    have = {tuple(c[:3]) for c in have}
    for e_ in dict.fromkeys(exp):
        le = lab8(e_)
        # ΔE2000 ≥ |ΔL| / S_L，S_L ≤ 1.75（L 在 0…100）：L 差超过 sel × 1.75 的颜色不可能 ≤ sel，不用算（结果不变，只是快）
        lo, hi = bisect.bisect_left(Ls, le[0] - sel * 1.75), bisect.bisect_right(Ls, le[0] + sel * 1.75)
        near = sorted((c for c in byL[lo:hi] if de(c, e_, le) <= sel), key=lambda c: (-cnt[c], c))
        tot = sum(cnt[c] for c in near)
        if tot < min_px:
            continue
        mean = tuple(round(sum(c[i] * cnt[c] for c in near) / tot) for i in range(3))   # 细线的抗锯齿芯分散在很多相近色上
        for c in [mean] + [c for c in near[:per] if cnt[c] >= min_px]:
            if c not in out and c not in have:
                out.append(c)
    return out


GIF_KEEP_CAP = 200          # 动效卡：留格（语义色 + extra）最多 200 格，给中位切分剩 ≥ 55 格（不封顶时超过 255 直接抛错）


def _gif_palette(sheet, first, extra=(), cap: int | None = None):
    """GIF 用的一张固定调色板（所有帧共用，帧间不闪色）：语义色 → 首帧里最常见的平涂色 → 其余交给中位切分，共 255 色（255 号留给透明）。
    extra：这张卡另外要原样保住的颜色（钻石画布 / 行装饰的称号 accent：细线面积小，不留格会被并成邻近的橙 / 灰）。
    cap：留格（语义色 + extra）最多几格（动效卡传 GIF_KEEP_CAP；None = 不封顶，别的卡原样）。"""
    from PIL import Image
    cols = _semantic_rgb()
    for c in extra:
        if tuple(c[:3]) not in cols:
            cols.append(tuple(c[:3]))
    if cap is not None:
        cols = cols[:cap]
    common = sorted(first.getcolors(first.width * first.height) or [], reverse=True)
    for _, c in common[:48]:
        if c not in cols:
            cols.append(c)
    # 中位切分只要颜色分布：采样图按 NEAREST 缩成一半再切（不混出新颜色；整卡出图 7.25 s → 4.5 s，第 0 帧误差不变，reviewer 1219）
    small = sheet.resize((max(1, sheet.width // 2), max(1, sheet.height // 2)), Image.NEAREST)
    rest = small.quantize(255 - len(cols), method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).getpalette()[:3 * (255 - len(cols))]
    flat = [v for c in cols for v in c] + rest
    flat += list(cols[0]) * ((768 - len(flat)) // 3)          # 空位（含透明的 255 号）重复第一色：最近色永远先落到前面
    pal = Image.new("P", (1, 1))
    pal.putpalette(flat)
    return pal


def _motion(cv: "_Cv", fmt: str) -> bytes | None:
    """整卡动图：导出尺寸的整卡（cv.out）上逐帧叠字标扫光（+ 胜利的外发光呼吸）。fmt = gif（Discord）/ webp（App 小窗）。"""
    from PIL import Image
    mk, base = getattr(cv, "mark", None), getattr(cv, "out", None)
    if not mk or base is None:
        return None
    f = 1 / SS
    mask = mk["mask"].resize((max(1, round(mk["mask"].width * f)), max(1, round(mk["mask"].height * f))), Image.LANCZOS)
    mu = mk["mu"] * f
    pos = (round(mk["pos"][0] * f), round(mk["pos"][1] * f))
    base = base.convert("RGBA")
    n = MARK["frames"]
    gc: dict = {}
    frames = []
    for i in range(n):
        t = i / (n - 1)
        fr = base.copy()
        if not mk["lose"]:
            fr.alpha_composite(_glow(mask, mu, .5 * max(0.0, 1 - abs(t - .5) * 2), gc), pos)
        fr.alpha_composite(_streak(mask, mu, max(t, 1e-3), 230), pos)
        frames.append(fr)
    durs = [MARK_LOCAL["frame_ms"]] * (n - 1) + [MARK_LOCAL["hold_ms"]]
    buf = io.BytesIO()
    if fmt == "webp":
        frames[0].save(buf, "WEBP", save_all=True, append_images=frames[1:], duration=durs, loop=0, quality=88, method=4)
        return buf.getvalue()
    alpha = base.getchannel("A").point(lambda v: 255 if v < 128 else 0)      # 外框剪口：GIF 只有一位透明
    # 调色板：整卡大片是几种平涂色，金色渐变 + 扫光要的颜色多 → 把字标区域（几帧的）拼在整卡下面一起取 255 色，
    # 字标区域重复几遍，中位切分才会把颜色分给它（否则金色出色带）
    box = (pos[0], pos[1], min(base.width, pos[0] + mask.width), min(base.height, pos[1] + mask.height))
    crops = [frames[i].convert("RGB").crop(box) for i in (0, n // 4, n // 2, 3 * n // 4) for _ in range(3)]
    cw, ch = box[2] - box[0], box[3] - box[1]
    sheet = Image.new("RGB", (max(base.width, cw), base.height + ch * len(crops)))
    sheet.paste(frames[0].convert("RGB"), (0, 0))
    for j, c in enumerate(crops):
        sheet.paste(c, (0, base.height + j * ch))
    pal = _gif_palette(sheet, frames[0].convert("RGB"))
    q = []
    for fr in frames:
        im = fr.convert("RGB").quantize(palette=pal, dither=Image.Dither.NONE)
        im.paste(255, mask=alpha)
        q.append(im)
    q[0].save(buf, "GIF", save_all=True, append_images=q[1:], duration=durs, loop=0, transparency=255, disposal=1)
    return buf.getvalue()


def trans_t(j: int, tr: int) -> float:
    """换人过渡第 j 帧（1 … tr − 1）的进度：时间均匀取 j / tr，进度 = 线性和 --ease-sew 各半。
    纯缓动在 4 档里是 0.06 / 0.63 / 0.98（首帧、末帧几乎看不出变化），各半后 0.19 / 0.57 / 0.85：
    每帧（含落定那一帧）都比上一帧多走 ≥ 0.15，仍是慢起慢收（reviewer 1219）。"""
    x = j / tr
    return (x + _ease(x)) / 2


def spin_plan(n: int, tr: int, sweeps: int, sweep_n: int, mark: bool) -> list:
    """动图的时间线：[(置顶 {行序号: 0–1} | None, 扫光进度 | None, 时长 ms)]。n = 轮换的人数（按置顶顺序 0..n−1）。
    n ≥ 2：每人一段 SPIN["seg"]——进场 tr − 1 帧中间态（每帧 step ms）+ 1 帧落定、用帧延时停到段尾；最后一次过渡（回到第 0 个人）
    放在末尾，首帧就是静态 PNG，循环无缝，一圈正好 n × seg。字标在一圈里等距扫 sweeps 遍（每遍先停 lead_ms 再扫，可落在某段停留的中间）。
    n < 2（没有雷达）：首帧停 lead_ms → 扫一遍 → 停 hold_ms。sweeps = 0 → 按一圈时长自动取（扫完停约 10 s）。"""
    seg, step = SPIN["seg"], SPIN["step"]
    fm, lead = MARK["frame_ms"], MARK["lead_ms"]
    sweep = [(i + 1) / sweep_n for i in range(sweep_n)] if mark else []
    if n < 2:
        out = [(None, None, lead)] + [(None, t, fm) for t in sweep]
        out[-1] = (out[-1][0], out[-1][1], out[-1][2] + MARK["hold_ms"])
        return out
    sweeps = sweeps or max(1, round(n * seg / (MARK["hold_ms"] + sweep_n * fm + lead)))
    # 扫光在一圈里等距：第 i 遍从 i × 一圈 / sweeps 开始（落在哪一段就在那段的停留里插进去），两遍之间停得一样久
    sw_len = lead + fm * len(sweep)
    at: dict = {}
    for i in range(sweeps if sweep else 0):
        t0 = i * n * seg / sweeps
        k = min(n - 1, int(t0 // seg))
        off = t0 - k * seg
        lo = (tr - 1) * step if k else 0
        at.setdefault(k, round(min(max(off, lo), seg - sw_len)))

    def trans(a: int, b: int) -> list:
        out = []
        for j in range(1, tr):
            t = trans_t(j, tr)
            out.append(({a: 1 - t, b: t}, None, step))
        return out
    out: list = []
    for k in range(n):
        if k:
            out += trans(k - 1, k)
        hold = seg - (tr - 1) * step
        if k in at:
            pre = at[k] - (seg - hold)                         # 落定后先停多久再扫（0 = 落定即扫）
            if pre > 0:
                out.append(({k: 1.0}, None, pre))
            out.append(({k: 1.0}, None, lead))
            out += [({k: 1.0}, t, fm) for t in sweep]
            hold -= max(pre, 0) + sw_len
        out.append(({k: 1.0}, None, hold))
    out += trans(n - 1, 0)
    return out


def _gif_frame_bytes(data: bytes) -> list | None:
    """GIF 里每一帧占多少字节（图形控制扩展 + 图像描述 + 局部色表 + LZW 数据；第 0 帧另含文件头和全局色表）。解析失败 → None。"""
    try:
        i = 13
        flags = data[10]
        if flags & 0x80:
            i += 3 * (2 << (flags & 7))
        out, start = [], 0
        while i < len(data):
            b = data[i]
            if b == 0x3B:
                break
            if b == 0x21:                                      # 扩展块：标签 + 子块链
                i += 2
                while data[i]:
                    i += data[i] + 1
                i += 1
            elif b == 0x2C:                                    # 图像：描述 10 B（+ 局部色表）+ LZW 最小码长 + 子块链
                fl = data[i + 9]
                i += 10 + (3 * (2 << (fl & 7)) if fl & 0x80 else 0) + 1
                while data[i]:
                    i += data[i] + 1
                i += 1
                out.append(i - start)
                start = i
            else:
                return None
        return out or None
    except IndexError:
        return None


def _plan_kinds(plan: list) -> list:
    """plan 会写出的帧（按键去掉相邻重复）各换了什么：第 0 帧 "head"，之后 "radar"（雷达换状态）/ "sigm" "sige" "sigr"（钻石
    画布的标志性瞬间在动：主瞬间 / 呼应 / 行内小动效）/ "mark"（只有字标变）。逐像素相同、键不同的帧（扫光末尾）这里不去重 → 估算偏大一点（偏保守）。"""
    out, prev = [], None
    for e, t, _d in plan:
        key = (tuple(sorted((e or {}).items())), t)
        if prev is None:
            out.append("head")
        elif key != prev:
            out.append(_frame_kind(key, prev))
        prev = key
    return out


def _frame_kind(key: tuple, prev: tuple) -> str:
    if key[0] != prev[0]:
        return "radar"
    sk = _sig_key(key[1]) or _sig_key(prev[1])
    # 标志性瞬间的三种帧分开记（"sigm" 主瞬间 / "sige" 呼应 / "sigr" 行内小动效）：主瞬间的帧比另两种大几倍，
    # 混在一起取平均会把「只留主瞬间」那一档估小，挑中以后实际放不下、瞬间就整个丢了
    return "sig" + sk[0] if sk is not None else "mark"


def _sig_key(t) -> tuple | None:
    """时间线条目的第二项是 ("sig", kind, p[, who]) → (kind, p[, who])：钻石画布标志性瞬间的进度（kind "m" = 主瞬间，
    "e" = 雷达转回第一名时的呼应，"r" = 雷达轮到 who 这个持有者时他那一行的小动效；③ 期）。否则 None（字标扫光进度 / 没有）。"""
    return t[1:] if isinstance(t, tuple) else None


def _sig_events(plan: list) -> dict:
    """一圈里各种事件各播了几次（连着的同一种算一次）：{"m", "e", "r"}。"""
    out = {"m": 0, "e": 0, "r": 0}
    prev = None
    for _e, t, _d in plan:
        k = _sig_key(t)
        tag = (k[0],) + tuple(k[2:]) if k else None
        if tag and tag != prev:
            out[tag[0]] += 1
        prev = tag
    return out


class SigError(Exception):
    """标志性瞬间的某一帧画不出来（_motion_gif：这张卡不播瞬间，雷达轮换和字标扫光照常）。"""


def sig_plan(plan: list, cfg: dict | None, sg, order: list | None = None) -> list:
    """把钻石画布的标志性瞬间排进时间线。cfg = 这一档怎么播（{"m", "step", "echo"}，见 report_diamond.SIG）；None → 原样
    （不播，卡停在静态图上的落定状态）。首帧永远是静态图，动的东西都作用在落定状态上、播完回到落定状态：
    - 主瞬间：第一名那一段里字标扫完之后先停 sg.gap ms，再播 m 帧（每帧 step ms，进度 j / (m + 1)）。同一时刻只让一个
      东西当主角：扫光 → 瞬间 → 雷达换人。
    - 呼应（echo = "owner"）：雷达转回第一名的过渡帧之前紧挨着播 sg.echo_n 帧（不和过渡帧叠在同一帧里：两块离得远，
      叠在一起时一帧要写的矩形横跨整张卡）；"every" = 每次换人之前都呼应（只在放宽预算时量过，默认不用）。
    时长都从所在那一段的停留里扣，一圈时长不变；停留不够长（< 要用的时长 + sg.tail）→ 那一项不排。没有雷达轮换的卡
    （本队计分的不到两人）不排。"""
    if not cfg or not plan:
        return plan
    if all(e is None for e, _t, _d in plan):                   # 雷达不动（叠放）：只排主瞬间——放在字标扫完之后的那段停留里
        return _sig_static(plan, cfg, sg)                      # （呼应 / 行内小动效都挂在雷达换人上，没有换人就不排）
    if any(e is None for e, _t, _d in plan):
        return plan
    own = {0: 1.0}
    out = list(plan)
    m, step = cfg["m"], cfg["step"]
    rows_ = set(getattr(sg, "rows", ()) or ()) if cfg.get("rows") else set()
    if rows_ and order:                                        # 行内小动效：雷达落到某个持有者身上之后，他那一行动 sg.row_n 帧
        rn, j = sg.row_n, 0
        while j < len(out):
            e, t, d = out[j]
            if (t is None and len(e) == 1 and e != own and (j == 0 or out[j - 1][0] != e)
                    and order[next(iter(e))] in rows_ and d >= 2 * step + rn * step + sg.tail):
                who = order[next(iter(e))]
                out[j:j + 1] = ([(e, None, 2 * step)] + [(e, ("sig", "r", q / (rn + 1), who), step) for q in range(1, rn + 1)]
                                + [(e, None, d - (2 + rn) * step)])
                j += rn + 1
            j += 1
    main = getattr(sg, "main", True)
    i = next((i for i, (e, t, _d) in enumerate(out) if e == own and t is None and (i + 1 == len(out) or out[i + 1][0] != own)), None)
    if not main:
        return out
    if i is not None and m > 0:
        d = out[i][2]
        if d >= sg.gap + m * step + sg.tail:
            out[i:i + 1] = ([(own, None, sg.gap)] + [(own, ("sig", "m", j / (m + 1)), step) for j in range(1, m + 1)]
                            + [(own, None, d - sg.gap - m * step)])
    echo, n = cfg.get("echo"), sg.echo_n
    if echo:
        j = len(out) - 1
        while j > 0:                                           # 从后往前找每一组过渡帧（改前面的不影响已经找过的下标）
            if len(out[j][0]) < 2:
                j -= 1
                continue
            i1 = j
            while j > 0 and len(out[j - 1][0]) > 1:
                j -= 1
            i0 = j                                             # out[i0 … i1] = 一次换人的过渡帧；out[i0 − 1] = 换人之前的停留
            to_owner = i1 == len(out) - 1 or out[i1 + 1][0] == own
            e, t, d = out[i0 - 1]
            if (echo == "every" or to_owner) and t is None and d >= n * step + sg.tail:
                out[i0 - 1:i0] = [(e, None, d - n * step)] + [(e, ("sig", "e", q / (n + 1)), step) for q in range(1, n + 1)]
            j = i0 - 1
    return out


def _sig_static(plan: list, cfg: dict, sg) -> list:
    """sig_plan 的叠放版：时间线最后一条是扫完以后的长停留（spin_plan n < 2）。主瞬间排在它里面：先停 sg.gap，播 m 帧，
    剩下的停在落定状态。停留不够长（< gap + m × step + tail）或这张卡没有主瞬间 → 原样。"""
    m, step = cfg["m"], cfg["step"]
    if m <= 0 or not getattr(sg, "main", True):
        return plan
    e, t, d = plan[-1]
    keep = 0 if t is None else MARK["frame_ms"]              # 扫光最后一帧（t = 1，亮带已出字面）只留一帧的时长
    d -= keep
    if d < sg.gap + m * step + sg.tail:
        return plan
    head = plan[:-1] + ([(e, t, keep)] if keep else [])
    return head + [(None, None, sg.gap)] + [(None, ("sig", "m", j / (m + 1)), step) for j in range(1, m + 1)] + \
        [(None, None, d - sg.gap - m * step)]


def gif_estimate(kinds0: list, sizes: list | None, total: int, scale0: int, plan: list, scale: int) -> float:
    """按已经出过的那一档（实际写出的帧种类 kinds0、逐帧字节 sizes、总字节 total、倍率 scale0）估另一档（plan / scale）的字节数：
    每类帧（第 0 帧 / 换雷达 / 只换字标）取实测平均，按新档的帧种类加总；换导出倍率按面积比的 GIF_SCALE_EXP 次方。
    逐帧对不上（解析失败）→ 按帧数比例粗估。"""
    f1 = _plan_kinds(plan)
    if sizes and len(sizes) == len(kinds0):
        by: dict = {}
        for k, b in zip(kinds0[1:], sizes[1:]):
            by.setdefault(k, []).append(b)
        avg = {k: sum(v) / len(v) for k, v in by.items()}
        any_avg = sum(sizes[1:]) / max(1, len(sizes) - 1)
        est = sizes[0] + sum(avg.get(k, any_avg) for k in f1[1:])
        n0, n1 = len(by.get("sigm", ())), f1.count("sigm")
        if 0 < n1 < n0:                                        # 主瞬间减帧不减时长：每帧走得更远、改到的像素更多，
            est += avg["sigm"] * n1 * ((n0 / n1) ** GIF_SIG_EXP - 1)        # 总字节 ≈ 帧数的 (1 − GIF_SIG_EXP) 次方（实测）
    else:
        est = total * len(f1) / max(1, len(kinds0))
    return est * ((scale / scale0) ** 2) ** GIF_SCALE_EXP


GIF_SCALE_EXP = 0.55       # 导出倍率 3 → 2 时 GIF 字节数 ≈ 面积比的 0.55 次方（实测峡谷 0.64×、斗魂 0.66×，面积比 0.44）
GIF_EST_MARGIN = 0.97      # 估算跳档时留 3 % 余量
GIF_SIG_MARGIN = 0.99      # 只减钻石「标志性瞬间」帧数的档：其余帧不变，估算误差只来自调色板微调（实测 < 0.5 %）
GIF_SIG_EXP = 0.4          # 主瞬间 16 帧 → 12 / 8 帧（时长不变）：字节数实测是 16 帧的 0.83 / 0.66 倍 ≈ 帧数比的 0.6 次方
GIF_SIG_LAST = 1.01        # 主瞬间帧数最少的两档（8 帧 / 1.2 秒）：估计超出不到 1 % 也实际编一次（放得下就留住了瞬间）
GIF_SIG_TRY = 1.02         # 「只留末帧」那一档的估计超出不到 2 %：实际编一次再说（放得下就不用减雷达过渡帧）


def _motion_gif(cv: "_Cv", budget: int = MAX_BYTES, plain=None):
    """Discord 整卡 GIF：字标扫光（胜 / 负）+ 雷达叠图轮换置顶（有 cv.radar 时）。所有帧共用一张固定调色板；帧 0 = 静态 PNG。
    每帧只重画雷达框和字标框，其余像素直接用导出图（量化一次）。
    超过 budget：不一档一档重编码，而是按第 0 档的逐帧字节估出每一档的大小，直接跳到第一个估计放得下的档；
    估错了（仍超）→ 第 3 次编码固定用最省的一档。最坏 3 次编码（第 0 档 → 估算档 → 最省档），
    都超 → None（调用方发静态 PNG）。→ (gif bytes | None, {"frames", "loop_ms", "scale", "plan", "bytes", "encodes"})。
    钻石画布（cv.sig）：前面多几档「只减标志性瞬间」（report_diamond.core.SIG["tiers"]：瞬间 + 呼应 → 只有瞬间 → 瞬间的帧数
    再减两次、时长不变 → 同一个动作的 1.2 秒版 → 不播），这几档试完才轮到上面的档；这几档里最多实际编 3 次（按估计挑一档 →
    仍超、下面还有更省的瞬间档就试最省的那一档 → 再超试「不播」），所以带瞬间的卡最坏 6 次编码（第五轮多了 1.2 秒那一档以后
    从 5 次变成 6 次；扫 360 张最坏卡，挑中的档放不下的不到 2 %）。info 另带 "sig"（主瞬间播了几帧，0 = 没播）、"echo"、
    "tr"（雷达过渡帧数）；瞬间的某一帧画不出来 → 这张卡不播瞬间，其余照常（"sig_error" = True）。budget ≥ cv.sig.rich_at（1.5 MB）时最前面再多一档更密的
    （SIG["rich"]；只用来量放宽预算能换来什么，线上预算仍是 MAX_BYTES = 1 MB）。
    plain（带称号层的卡，render_card 给）：() → 同一张卡不带称号层出一遍的 (png, info) | None。这张卡第一次要掉出默认档时
    先问它：不带层的那一张留在默认档 → 硬线反正要用那一张，这里不再往下一档一档编（返回 None，info["yield"] = True，
    省 1–2 次编码）；不带层的也掉档 → 照常往下走，最后由 render_card 比两边的档。
    一张卡最坏编多少次：上面的「6 次」（没有瞬间的卡 3 次）只算这一次调用自己，info["encodes"] 记的也是它。走到硬线时
    plain() 那一张是另一次 render_card → 另一次 _motion_gif（不带层、没有瞬间），自己最多再编 3 次，不记在这边的
    info["encodes"] 里。所以单张卡最坏：带瞬间的钻石卡 6 + 3 = 9 次（第 4 轮 5 + 3 = 8 次）；只有行内小动效的卡（第一名
    没有钻石、别的行的持有者带行装饰：cv.sig.main 是 False）4 + 3 = 7 次——它的瞬间档只有「带行内小动效」和「不播」两档
    （带小动效 → 不播 → 估算档 → 最省档；6b 之前它照样排 6 个瞬间档，中间几档是同一条时间线，会原样重编最多 3 次，
    最坏 6 + 3 = 9 次）；铂金基座（没有钻石行，cv.sig 是 None）3 + 3 = 6 次。要凑满得两边都掉档：不带层的那一张自己也走完
    「第 0 档 → 估算档 → 最省档」，带层的把瞬间档试完再走同样三步。瞬间的某一帧画不出来（SigError）时那一次编码半途作废、
    不计数，之后按没有瞬间从第 0 档重走，总数不会超过上面的数。"""
    from PIL import Image
    mk, out = getattr(cv, "mark", None), getattr(cv, "out", None)
    rd = getattr(cv, "radar", None)
    if out is None or (not mk and not rd):
        return None, None
    if getattr(cv, "flag", None):                              # r13 拼旗卡：定稿动效（胜 push / 负 c9 块印，report_motion）
        from . import report_motion
        mo = report_motion.prepare(cv)
        if mo is not None:
            try:
                data, info = report_motion.gif(cv, mo, budget)
                if data is not None:
                    return data, info
                # 两档都超预算 / 墙钟超了（report_motion 记过日志）：不直接只发静态 PNG，照 PR 1 出动图（下面；它自己也按预算掉档，
                # 放不下才是静态 PNG）
                if not (info or {}).get("wall"):
                    log.info("战报动效两档都超预算（%s B）：这张卡照原来的扫光出动图", (info or {}).get("bytes"))
            except Exception:                                  # 出帧 / 编码出错：不丢动图，这张卡照 PR 1 出（下面）
                log.warning("战报动效出图出错：这张卡照原来的扫光出动图", exc_info=True)
    order = []
    if rd and rd.get("stack"):                                 # 叠放：雷达不动（时间线里没有雷达帧）
        rd = None
        sg0 = getattr(cv, "sig", None)
        if not mk and not (sg0 and getattr(sg0, "main", True)):   # 没有字标、也没有钻石主瞬间：没有东西会动 → 只发静态图
            return None, None
    if rd:
        ok = [i for i, r in enumerate(rd["rows"]) if r["scored"]]
        top = rd["top"] if rd["top"] in ok else (ok[0] if ok else 0)
        order = ok[ok.index(top):] + ok[:ok.index(top)] if top in ok else ok
    base = getattr(cv, "gif_tiers", None) or SPIN["fallback"]
    sg = getattr(cv, "sig", None)

    def ladder(sg):
        tiers, n_sig = base, 0
        if sg:                                                 # 钻石画布：超限先减标志性瞬间，再走现有的档
            st = ((sg.rich,) if budget >= sg.rich_at else ()) + tuple(sg.tiers)
            if not getattr(sg, "main", True):                  # 没有主瞬间的卡（只有行内小动效）：中间几档减的是主瞬间的帧，
                st = (st[0], None)                             # 对它是同一条时间线——只留「带行内小动效」和「不播」两档
            tiers = tuple(dict(base[0], sig=c) for c in st) + tuple(base[1:])
            n_sig = len(st) - 1                                # 第 1…n_sig 档只减标志性瞬间（n_sig = 不播），雷达 / 扫光原样
        plans = [spin_plan(len(order), c["tr"], c["sweeps"], c["sweep_n"], bool(mk)) for c in tiers]
        if sg:
            plans = [sig_plan(p, c.get("sig"), sg, order) for p, c in zip(plans, tiers)]
        return tiers, plans, n_sig
    tiers, plans, n_sig = ladder(sg)
    last = len(tiers) - 1
    info = None
    pi, encodes = 0, 0
    ref, jumped, sig_error, retried = None, False, False, False
    while True:
        cfg, plan = tiers[pi], plans[pi]
        kinds: list = []
        try:
            data = _gif_encode(cv, plan, order, cfg["scale"], kinds)
        except SigError:
            log.warning("标志性瞬间出错：这张卡的动图不播瞬间（雷达轮换 / 字标扫光照常）", exc_info=True)
            sg, sig_error = None, True
            tiers, plans, n_sig = ladder(None)
            last, pi, ref, jumped, retried = len(tiers) - 1, 0, None, False, False
            continue
        encodes += 1
        size = len(data) if data else 0
        info = {"frames": None, "loop_ms": sum(d for _e, _t, d in plan), "scale": cfg["scale"], "plan": pi, "bytes": size,
                "encodes": encodes}
        if sg or sig_error:                                    # plan 仍按原来的档数（只减标志性瞬间的那几档都算第 0 档）
            sc = cfg.get("sig") or {}
            played = {k[0] for k in (_sig_key(t) for _e, t, _d in plan) if k}
            info.update(plan=max(0, pi - n_sig), sig=sc.get("m", 0) if "m" in played else 0,
                        echo=sc.get("echo") if "e" in played else None, tr=cfg["tr"], sig_tier=min(pi, n_sig),
                        events=_sig_events(plan))
            if sig_error:
                info["sig_error"] = True
        if data and size <= budget:
            info["frames"] = getattr(Image.open(io.BytesIO(data)), "n_frames", 1)
            return data, info
        if pi == last or not data:
            log.info("整卡动图 %d B 超过 %d B，最省一档也放不下，只发静态图", size, budget)
            return None, info
        if ref is None:                                        # 第 0 档的逐帧字节 → 估每一档
            ref = (kinds, _gif_frame_bytes(data), size, cfg["scale"])

        def est(k):
            return gif_estimate(*ref, plans[k], tiers[k]["scale"])
        nxt = None
        if pi < n_sig:
            # 钻石画布：雷达过渡帧是最后才动的东西。先在「只减标志性瞬间」的档里找估计放得下的（其余帧原样，估得准，余量 1 %）；
            # 第一次找（pi = 0）按估计挑。挑中的那档实际仍超：下面还有更省的瞬间档 → 按这次的实际字节把估计校一下，校完
            # 放得下就试最省的那一档（只试这一次），否则 / 再超 → 试「不播」；「不播」的估计略超（GIF_SIG_TRY 以内，调色板
            # 重算会让字节上下浮动 1 % 左右）也实际试一次，试过放不下才去减雷达帧
            if pi == 0:                                        # 最省的两档瞬间估计略超也试：试错只多编一次，不试就是少一档
                nxt = next((k for k in range(1, n_sig + 1)     # 甚至整个不播（估计对实际 ±2 %：每一档的调色板不同）
                            if est(k) <= budget * (GIF_SIG_LAST if n_sig - 2 <= k < n_sig else GIF_SIG_MARGIN)), None)
            elif pi < n_sig - 1 and not retried:
                retried = True
                none, got = est(n_sig), est(pi)
                fix = (size - none) / (got - none) if got > none else 1.0       # 这一档的瞬间实际比估计的大多少
                if none + (est(n_sig - 1) - none) * fix <= budget * GIF_SIG_LAST:
                    nxt = n_sig - 1
            if nxt is None and est(n_sig) <= budget * GIF_SIG_TRY:
                nxt = n_sig
        if nxt is None and plain is not None:                  # 要掉出默认档了：先看不带称号层的那一张
            got, plain = plain(), None
            if got and got[1].get("motion") is not None and got[1]["gif"]["plan"] == 0:
                log.info("整卡动图 %d B 超过 %d B；不带称号层的那一张留在默认档，这张卡不再降档", size, budget)
                info["yield"] = True
                return None, info
        if nxt is None:
            if jumped:                                         # 估算档也超了（估得不准）→ 直接最省一档，不再逐档试
                nxt = last
            else:                                              # 跳到第一个估计放得下的（余量 3 %）
                nxt = next((k for k in range(max(pi, n_sig) + 1, last + 1) if est(k) <= budget * GIF_EST_MARGIN), last)
                jumped = True
        log.info("整卡动图 %d B 超过 %d B，跳到第 %d 档", size, budget, nxt)
        pi = nxt


def _palette_sheet(rgb, plan, rd, mk, state, emph_of, skey, swept, sig=None):
    """GIF 调色板的采样图（reviewer 1219 · 采样去重）：整卡一次 + 雷达每个**不同**状态各一次（原来按计划帧逐帧贴，
    停留帧 / 扫光帧把同一个状态重复贴十几遍）+ 字标扫光 4 帧 × 3（扫光的颜色要加权，否则金色出色带）。
    各块的像素首尾相接排成一张和整卡同宽的图，不再按最宽的块补黑（窄的雷达块右边原来补大片黑）；
    最后一行不满的部分用整卡开头的像素填（这些颜色本来就在里面）。中位切分只看颜色分布，所以这么排是等价的采样。"""
    from PIL import Image
    parts = [rgb]
    if rd:
        seen = set()
        for e, _t, _d in plan:
            if e is not None:
                em = emph_of(e)
                k = skey(em)
                if k not in seen:
                    seen.add(k)
                    parts.append(state(em))
    if mk:
        ts = [t for _e, t, _d in plan if t is not None and _sig_key(t) is None]
        for t in ts[1::max(1, len(ts) // 4)][:4]:
            parts += [swept(t)] * 3
    if sig is not None:                                        # 标志性瞬间：取 3 帧中间态，每帧改到的几小块各贴两遍
        ps = [_sig_key(t) for _e, t, _d in plan if _sig_key(t) is not None]
        for q in ps[len(ps) // 4::max(1, len(ps) // 3)][:3]:
            parts += [im for _pos, im in sig(q)] * 2
    if not rd:                                                 # 只有字标：原样（整卡下面竖着拼扫光块）
        sheet = Image.new("RGB", (max(p.width for p in parts), sum(p.height for p in parts)))
        yy = 0
        for p in parts:
            sheet.paste(p, (0, yy))
            yy += p.height
        return sheet
    data = b"".join(p.tobytes() for p in parts)
    w = rgb.width
    n = len(data) // 3
    h = -(-n // w)
    data += rgb.tobytes()[:3 * (w * h - n)]
    return Image.frombytes("RGB", (w, h), data)


def _gif_encode(cv: "_Cv", plan: list, order: list, scale: int, kinds: list | None = None, loop: int = 0) -> bytes | None:
    """按 plan 出 GIF。kinds（可选）写回实际写出的每一帧换了什么（"head" / "radar" / "mark"），和 _gif_frame_bytes 一一对应。
    loop = NETSCAPE 循环次数（0 = 一直循环）。cv.motion_fx（战报动效，report_motion）：时间线里 ("sig", "x", i) 的帧贴它给的几块。"""
    from PIL import Image
    mk, rd = getattr(cv, "mark", None), getattr(cv, "radar", None)
    base = cv.out.convert("RGBA")
    if scale != SCALE:
        base = base.resize((round(cv.w * scale), round(cv.h * scale)), Image.LANCZOS)
    alpha = base.getchannel("A").point(lambda v: 255 if v < 128 else 0)      # 外框剪口：GIF 只有一位透明
    abox = alpha.getbbox()                                     # 透明只在剪角附近：每帧只贴这一小块（整帧贴遮罩每帧 ~10 ms）
    acut = alpha.crop(abox) if abox else None
    rgb = base.convert("RGB")
    states: dict = {}
    rbox = None
    if rd:
        x0, y0, x1, y1 = rd["box"]
        rbox = (round(x0 * scale), round(y0 * scale))
        top = order[0] if order else rd["top"]

    def emph_of(e):
        return {order[k]: v for k, v in e.items() if v > 1e-4}

    def skey(e):
        return tuple(sorted((k, round(v, 4)) for k, v in e.items()))

    def state(e):
        key = skey(e)
        if key not in states:
            if key == ((top, 1.0),):                           # 首个置顶 = 静态图上的那一块，直接取导出图（帧 0 逐像素 = PNG）
                states[key] = rgb.crop((rbox[0], rbox[1], rbox[0] + round((x1 - x0) * scale), rbox[1] + round((y1 - y0) * scale)))
            else:
                states[key] = _radar_state(cv, e, scale)
        return states[key]
    sg = getattr(cv, "sig", None)
    fx = getattr(cv, "motion_fx", None)                        # 战报动效（report_motion）：kind "x" 的帧
    sks = sorted({_sig_key(t) for _e, t, _d in plan if _sig_key(t) is not None})
    if not sks:
        sg = fx = None
    live = sg is not None or fx is not None
    sims: dict = {}

    def sig_make(key):                                         # 标志性瞬间某一帧改到的几小块：[((x, y) 导出像素, RGB)]
        if key[0] == "x" and fx is not None:
            return list(fx.patches(key[1]))
        try:
            return list(sg.patches(key[0], key[1], scale, *key[2:]))
        except Exception as ex:
            raise SigError(f"{sg.tid} {key}") from ex
    if sg and len(sks) > 1 and RADAR_WORKERS > 1:              # 各帧和雷达状态一起放进工作线程画（缩放不占 GIL）
        ctx = contextvars.copy_context()
        sims.update({key: _radar_pool().submit(ctx.copy().run, sig_make, key) for key in sks if key[0] != "x"})
    if rd:                                                     # 雷达各状态：先查缓存（首发和短评晚到的编辑之间共用），缺的并行画
        want = {}
        for e, _t, _d in plan:
            if e is not None:
                em = emph_of(e)
                if skey(em) != ((top, 1.0),):
                    want.setdefault(skey(em), em)
        states.update(_radar_states(cv, list(want.values()), scale))
    if mk:
        f = scale / (SCALE * SS)
        mask = mk["mask"].resize((max(1, round(mk["mask"].width * f)), max(1, round(mk["mask"].height * f))), Image.LANCZOS)
        mu = mk["mu"] * f
        pos = (round(mk["pos"][0] * f), round(mk["pos"][1] * f))
        mbox = (pos[0], pos[1], min(base.width, pos[0] + mask.width), min(base.height, pos[1] + mask.height))
        under = base.crop(mbox)
        gc: dict = {}

    def swept(t):
        fr = under.copy()
        if mk.get("glow", not mk["lose"]):                    # [refresh r3] 平面字标（皮肤给的图层带 "glow": False）只扫光、不加外发光
            fr.alpha_composite(_glow(mask, mu, .5 * max(0.0, 1 - abs(t - .5) * 2), gc).crop((0, 0) + fr.size))
        fr.alpha_composite(_streak(mask, mu, max(t, 1e-3), 230).crop((0, 0) + fr.size))
        return fr.convert("RGB")

    def sig_at(key):
        if key not in sims:
            sims[key] = sig_make(key)
        elif hasattr(sims[key], "result"):
            sims[key] = sims[key].result()
        return sims[key]
    # 调色板：整卡 + 雷达各状态（每个状态只贴一次）+ 字标扫光的几帧（重复几遍，中位切分才会把颜色分给它们）
    keepc = list(getattr(cv, "gif_colors", None) or ())
    still = None
    if rd:                                                     # 图例色签 / 叠图线的实色各留一格（见 _radar_keep）
        used = {skey(emph_of(e)): emph_of(e) for e, _t, _d in plan if e is not None}
        imgs = [state(em) for em in used.values()]
        if not imgs:                                           # 叠放（雷达不轮换）：只有静态图上的那一块
            imgs = [rgb.crop((rbox[0], rbox[1], rbox[0] + round((x1 - x0) * scale), rbox[1] + round((y1 - y0) * scale)))]
            still = imgs[0] if rd.get("stack") else None
        keepc += [c for c in _radar_keep(rd, imgs, scale) if c not in keepc]
        if still is not None:                                  # 叠放：PNG 上的线色也各留一格（见 _stack_png_tones）
            keepc += [c for c in _stack_png_tones(cv, rd) if c not in keepc]
    if fx is not None:                                         # 战报动效：身份区域实际画出来的颜色各留一格（见 _ident_keep）
        keepc += [c for c in _ident_keep(rgb, cv, scale, keepc) if c not in keepc]
    sample = rgb
    for box, col in getattr(cv, "gif_flat", None) or ():       # 钻石画布：颜色已经留了格的大块构造，采样时当成平涂（见 report_diamond）
        if sample is rgb:
            sample = rgb.copy()
        sample.paste(tuple(col), tuple(round(v * scale) for v in box))
    pal = _gif_palette(_palette_sheet(sample, plan, rd, mk, state, emph_of, skey, swept, **({"sig": sig_at} if live else {})), rgb,
                       **({"extra": keepc} if keepc else {}), **({"cap": GIF_KEEP_CAP} if fx is not None else {}))
    q0 = rgb.quantize(palette=pal, dither=Image.Dither.NONE)
    qs: dict = {}

    def qz(key, im):
        if key not in qs:
            qs[key] = im.quantize(palette=pal, dither=Image.Dither.NONE)
        return qs[key]
    frames, durs = [], []
    prev = None
    # 带称号层的卡（钻石画布 / 行装饰 / 铂金基座）：帧与帧的差只在这一帧和上一帧改过的几块里找，最后用 _gif_pack 写
    # （不整帧比对、不给每帧再带一份局部色表）；别的卡（含开关关着）一个字节不变，仍是 Pillow 的写法。
    # 「改过的几块」（touch）= 这一帧贴过东西的块 + 近色沿用（_carry）改写过的块：每一帧在 touch 之外逐像素就是 q0（加外框
    # 剪口），所以两帧的差一定落在两帧的 touch 里——这句话对任何顺序的时间线都成立，不靠 spin_plan / sig_plan 现在怎么排
    # （第 5 轮审查：只算贴过的块时，「扫光帧 → 雷达过渡帧 → 落定帧」这样的顺序会在字标框里留下沿用来的旧色号；
    # tests/test_gif_lean.py 里有这个顺序的测试，并逐帧拿整帧相减的包围盒对 bbs）
    lean = bool(getattr(cv, "diamond_layers", False)) and GIF_LEAN
    bbs: list = []                                             # lean：每一帧相对上一帧改到的包围盒（第 0 帧 None）
    ptouch: list = []                                          # lean：上一张留下的帧改过的几块（连同它后面被并掉的帧的）
    boxes = []                                                 # 会动的区域（雷达框、字标框）：只在这里面做近色沿用
    if rd:
        boxes.append((rbox[0], rbox[1], rbox[0] + round((x1 - x0) * scale), rbox[1] + round((y1 - y0) * scale)))
    if mk:
        boxes.append(mbox)
    for e, t, d in plan:
        fr = q0.copy()
        sk = _sig_key(t)
        moved = boxes
        touch = []
        if e is not None and rd:
            em = emph_of(e)
            fr.paste(qz(("r",) + tuple(sorted(em.items())), state(em)), rbox)
            touch.append(boxes[0])
        if sk is not None:
            if live:                                           # 标志性瞬间：这一帧改到的几小块（落定状态上动的那一截）。
                moved = []                                     # 这种帧里雷达框 / 字标框和上一帧逐像素相同，不用做沿用
                for n, (pos, im) in enumerate(sig_at(sk)):
                    fr.paste(qz(("s", sk, n), im), pos)
                    moved.append((pos[0], pos[1], pos[0] + im.width, pos[1] + im.height))
                touch += moved
        elif t is not None and mk:
            fr.paste(qz(("m", t), swept(t)), mbox[:2])
            touch.append(mbox)
        if abox:
            fr.paste(255, abox, acut)
        passing = t is not None or (e is not None and sum(1 for v in e.values() if v > 1e-4) > 1)
        if frames and GIF_CARRY and passing:                   # 过渡 / 扫光中的帧：和上一帧几乎同色的像素沿用（见 GIF_CARRY）；
            for box in moved:                                  # 要停留的帧（落定、扫完复原）逐像素精确
                _carry(fr, frames[-1], box)
            touch += moved                                     # 沿用把上一帧的色号带进来的块，这一帧没贴过的也算改过
        key = (tuple(sorted((e or {}).items())), t)
        if lean:                                               # 每一帧 = 量化好的整卡 + 改过的几块：和上一帧的差出不了两帧改过的地方
            bb = _gif_changed(fr, frames[-1], touch + ptouch) if frames else None
            if frames and bb is None:
                durs[-1] += d
                ptouch += touch
                continue
            bbs.append(bb)
            ptouch = touch
            raw = None
        else:
            raw = fr.tobytes()
            if frames and raw == prev[1]:                      # 和上一帧逐像素相同（扫光扫出字面后的几帧）→ 并进上一帧的时长
                durs[-1] += d
                continue
        if kinds is not None:                                  # 这一帧换了什么（估算降档用）：第 0 帧 = "head"
            kinds.append("head" if not frames else _frame_kind(key, prev[0]))
        prev = (key, raw)
        frames.append(fr)
        durs.append(d)
    if lean:
        try:
            return _gif_pack(frames, durs, bbs, **({"loop": loop} if loop else {}))
        except Exception:
            log.warning("动图的精简写法出错，这张卡按 Pillow 的写法写", exc_info=True)
    buf = io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=durs, loop=loop, transparency=255, disposal=1)
    return buf.getvalue()


GIF_LEAN = True            # 带称号层的卡用 _gif_pack 写动图（False = 一律用 Pillow 的写法；只为对照 / 排查留的开关）


def _gif_changed(fr, shown, boxes: list) -> tuple | None:
    """fr 和 shown（两张同样大的 P 图）在 boxes 这几块里不同的像素的包围盒；都相同 → None。"""
    from PIL import ImageChops
    out = None
    for box in {tuple(b) for b in boxes}:
        bb = ImageChops.subtract_modulo(fr.crop(box), shown.crop(box)).getbbox()
        if bb:
            bb = (box[0] + bb[0], box[1] + bb[1], box[0] + bb[2], box[1] + bb[3])
            out = bb if out is None else (min(out[0], bb[0]), min(out[1], bb[1]), max(out[2], bb[2]), max(out[3], bb[3]))
    return out


def _gif_image_data(data: bytes) -> bytes:
    """一张单帧 GIF 里的图像数据（LZW 最小码长 + 子块链 + 结尾的 0）。
    取出来的数据要接在 _gif_pack 自己写的图像描述后面（标志位写死 0 = 用全局色表、逐行）：这张单帧带局部色表（0x80）
    或者是隔行存的（0x40）都抛错——隔行的数据按逐行解出来，行序整块错位而且哪个解码器都不报错。"""
    i = 13
    if data[10] & 0x80:
        i += 3 * (2 << (data[10] & 7))
    while data[i] == 0x21:                                     # 扩展块
        i += 2
        while data[i]:
            i += data[i] + 1
        i += 1
    if data[i] != 0x2C or data[i + 9] & 0x80:
        raise ValueError("单帧 GIF 的结构和预期不同")
    if data[i + 9] & 0x40:
        raise ValueError("单帧 GIF 是隔行存的")
    j = i + 11
    while data[j]:
        j += data[j] + 1
    return data[i + 10:j + 1]


def _gif_pack(frames: list, durs: list, bbs: list, loop: int = 0) -> bytes:
    """多帧 GIF 的精简写法（带称号层的卡用）。画面和 Pillow 的 save_all 逐像素相同、每帧时长相同，只有两处不一样：
    1. 每一帧相对上一帧改到的范围由调用方给（bbs：只在贴过东西的几块里找出来的）——Pillow 是整帧相减、整帧找包围盒、
       整帧做透明填充，一张 1650 × 2000 的卡每帧固定 6 ms 左右，一百帧就是半秒；
    2. 之后的帧不再各带一份局部色表——Pillow 在没有传 palette 时给每一帧都写一份和全局色表一样的 768 B，一百帧 75 KB。
    做法只用 Pillow 的公开接口：第 0 帧 = Pillow 写的单帧 GIF（文件头、全局色表、循环扩展、图形控制扩展、图像）去掉结尾；
    之后每一帧 = 自己写的图形控制扩展 + 图像描述 + Pillow 给那一小块编出来的 LZW 数据（没变的像素填成透明色号）。"""
    from PIL import ImageChops
    if not frames[0].getpalette() or len(frames) != len(durs) or len(frames) != len(bbs):
        raise ValueError("帧和时长对不上")
    buf = io.BytesIO()
    # interlace=False：单帧存盘默认隔行（多帧不隔行），隔行的 LZW 大 6 %；optimize=False：小块不许重排色号
    frames[0].save(buf, "GIF", duration=durs[0], loop=loop, transparency=255, disposal=1, optimize=False, interlace=False)
    head = buf.getvalue()
    if head[-1:] != b";" or not head[10] & 0x80 or head[:6] != b"GIF89a":
        raise ValueError("第 0 帧的结构和预期不同")
    out = [head[:-1]]
    lut = [255] + [0] * 255
    for fr, shown, d, bb in zip(frames[1:], frames, durs[1:], bbs[1:]):
        part = fr.crop(bb)
        same = ImageChops.subtract_modulo(part, shown.crop(bb)).point(lut, "1")
        part.paste(255, mask=same)                             # 没变的像素 = 透明（上一帧留着）：和 Pillow 的 optimize 同一个做法
        one = io.BytesIO()
        part.save(one, "GIF", optimize=False, interlace=False)
        out.append(b"!\xf9\x04" + bytes((1 << 2 | 1,)) + int(d / 10).to_bytes(2, "little") + b"\xff\x00"
                   + b"," + b"".join(v.to_bytes(2, "little") for v in (bb[0], bb[1], bb[2] - bb[0], bb[3] - bb[1])) + b"\x00"
                   + _gif_image_data(one.getvalue()))
    out.append(b";")
    return b"".join(out)


# GIF 近色沿用：只用于一闪而过的帧（雷达过渡中间帧 60 ms、字标扫光帧 40 ms）——动区里和「当前显示的上一帧」每个通道差
# ≤ GIF_CARRY 的像素直接沿用上一帧的色号，Pillow 写帧时把它们当没变（透明、不重写）。误差只对显示中的上一帧算、不累积；
# 要停留的帧（雷达落定、扫光后复原）不沿用，逐像素就是那个状态。雷达过渡帧（大片填充逐帧小变）和外发光呼吸省得最多
# （reviewer 1219：过渡帧改成每帧都有明显变化后最坏卡体积 +5 %，用它抵回来）。
GIF_CARRY = 10


def _carry(fr, shown, box) -> None:
    from PIL import ImageChops
    a, b = fr.crop(box), shown.crop(box)
    d = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
    r, g, bl = d.split()
    near = ImageChops.lighter(ImageChops.lighter(r, g), bl).point([255 if v <= GIF_CARRY else 0 for v in range(256)])
    a.paste(b, mask=near)
    fr.paste(a, box[:2])


# ---------------------------------------------------------------- 共用部件
def _me_tag(cv: _Cv, x: float, yc: float, lab: str, u: float, h: float, face) -> float:
    w = cv.ty.width(lab, u) + 8
    cv.rect(x, yc - h / 2, x + w, yc + h / 2, _mix(_rgb(S["surface2"]), S["surface2_a"], face))
    cv.text(x + w / 2, yc, lab, u, cv.c("gwen_hi"), anchor="m")
    return w


def _wrap2(ty: _Type, s: str, u: float, maxw: float) -> list:
    """称号折行：一行放得下 → 一行；否则两行（中文尽量等长，避免孤字；英文按词折）；第二行放不下 → 末尾 …。"""
    if ty.width(s, u) <= maxw:
        return [s]
    i = len(s)
    while i > 1 and ty.width(s[:i], u) > maxw:
        i -= 1
    if " " in s[:i + 1] and s[i:i + 1] != " ":
        j = s[:i].rfind(" ")
        if j > 0:
            i = j
    if " " not in s and len(s) <= 2 * i:
        i = (len(s) + 1) // 2
    a, b = s[:i].rstrip(), s[i:].lstrip()
    return [a, ty.fit(b, u, maxw, keep=1)]


def cm_fit(ty: _Type, s: str, u: float, maxw: float) -> str:
    """短评按宽度兜底（后端已按字数限长）：放得下原样；放不下 → 槽内最后一个分句标点处截（句末标点保留、逗号类去掉）；
    没有 → 硬截加 …。永远只有一行。"""
    s = " ".join(str(s or "").split())
    if ty.width(s, u) <= maxw:
        return s
    i = len(s)
    while i > 0 and ty.width(s[:i], u) > maxw:
        i -= 1
    head = s[:i]
    k = max(head.rfind(c) for c in CM_CUT)
    if k >= 4:
        return head[:k + 1] if head[k] in SENT_END else head[:k].rstrip()
    return ty.fit(s, u, maxw, keep=4)


def _comment(cv: _Cv, x: float, y: float, s: str, u: float, maxw: float, qu: float, qx: float | None = None) -> None:
    """一句短评：悬挂引号（只是字形，不写任何标签）右对齐到 qx（默认 x − 3），正文从 x 起一行。"""
    cv.text(x - 3 if qx is None else qx, y + u * 0.22, "“", qu, cv.c("silver"), weight=500, anchor="r")
    cv.text(x, y, cm_fit(cv.ty, s, u, maxw), u, cv.c("text2"))
    cv.cm_rows += 1


def _left_ink(cv: _Cv, g: dict, r: dict, lang: str, scope: str, title_r: float) -> tuple:
    """排名行左栏两层（名字 [+我] / 英雄 · 分路）的文字和墨迹右缘。画和量共用，保证胶囊让位按真实墨迹算。
    返回 (名字, 名字是否为替代名, 英雄行文字, 「我」签宽, 两层墨迹最右 x)。"""
    ty, tx = cv.ty, TEXT[lang]
    xs, sm = g["xs"], g["sm"]
    nwt = REPORT_FONTS["name_weight"]
    foe = scope == "all" and not r["mine"]
    nx, nr = g["name_x"], g["name_r"]
    name, alt = ty.name(r["name"], r["champion"], lang)
    if r.get("bot"):
        name, alt = r["champion"] or name, False
    tag_w = ty.width(tx["me"], xs) + 8 + 6 if r["me"] else 0
    name = ty.fit(name, sm, nr - nx - tag_w, weight=nwt)
    role = tx["bot"] if r.get("bot") else g.get("roles", ROLE_SHORT[lang]).get(r["role"], "")
    tail = "".join(" · " + x for x in (role, tx["them"] if foe else "") if x)
    # 英雄 · 分路：分路写全称后（Support / Jungle）常比名字栏宽一点 → 可以用到称号栏前 4u（两栏之间本来留 14u）
    champ_r = max(nr, min(g.get("title_x", nr) - 4, title_r))
    champ = ty.fit(r["champion"] or "", xs, champ_r - nx - ty.width(tail, xs), keep=2)
    champ_s = champ + tail if champ else tail.lstrip(" ·")
    ink = max(nx + ty.width(name, sm, weight=nwt) + tag_w, nx + ty.width(champ_s, xs))
    return name, alt, champ_s, tag_w, ink


def _dim_top(v, ax: str, tops: dict) -> bool:
    return v is not None and ax in tops and v >= tops[ax] - 1e-9


def _dim_font(lang: str, ax: str) -> str:
    return "num" if lang != "zh" or ax == "kda" else "sans"


def dims_cfg(rows: list, head: dict, lang: str, tall: bool = False) -> dict | None:
    """维度条版的配置（S["wide"]["dims"]，竖版 S["card"]["dims"] + 本局的维度 + 本队各维最高）；本局没有维度 → None。"""
    axes = list((head or {}).get("axes") or [])
    if not axes:
        return None
    d = dict(S["card" if tall else "wide"]["dims"])
    mine = [r for r in rows if r["mine"]]
    # 金条 = 本队该维最高；参与比较（计分）的人少于 3 个时（斗魂两人队、只有一两人计分）「最高」没信息量 → 不上金
    tops = team_tops(mine, axes) if sum(1 for r in mine if r["scored"]) >= DIM_GOLD_MIN else {}
    d.update(axes=axes, tops=tops, lab=d["lab_w"][lang])
    return d


def dims_height(d: dict) -> float:
    """维度条块的高（u）：两列里较长那一列的条数 × 行距。"""
    return d["pitch"] * ((len(d["axes"]) + 1) // 2)


def best_mark() -> dict | None:
    return BEST_MARK.get(_THEME.get())


def _gold_note(lang: str) -> str:
    bm = best_mark()
    return bm["note"][lang] if bm else TEXT[lang]["gold_note"]


def _dimbars(cv: _Cv, r: dict, d: dict, x: float, y: float, face, lang: str) -> dict:
    """一人的 6–8 条维度条，两列（列优先：左列前 ⌈n/2⌉ 条）。每条 = 维度名 | 条（1u 底槽 + 2u 填充）| 显示分，
    金色 = 本队该维最高（并列都金，口径 team_tops）；这个人读不到的维 = 点线槽 + 「–」。
    返回 {"box": 整块, "spare": 奇数条时右列最后空出来的那一格 | None}（行装饰可以用 spare，不能压数据）。"""
    p, u = d["pitch"], d["u"]
    axes = d["axes"]
    per = (len(axes) + 1) // 2
    cw = (d["w"] - d["colgap"]) / 2
    gold, muted, text2 = cv.c("gold"), cv.c("muted"), cv.c("text2")
    trk = _mix((255, 255, 255), S["line_strong_a"], face)
    bm = best_mark()
    fill = _mix(_rgb(S["silver"]), d["fill_a"] * (bm["rest_a"] if bm else 1), face)
    for i, ax in enumerate(axes):
        col, k = divmod(i, per)
        x0 = x + col * (cw + d["colgap"])
        yc = y + p / 2 + k * p
        a, b = x0 + d["lab"], x0 + cw - d["val_w"]
        cv.text(x0, yc, DIM_LABEL[lang].get(ax, ax), u, muted, _dim_font(lang, ax))
        v = _dim(r, ax)
        if v is None:
            cv.line(a, yc, b, yc, cv.c("chalk"), 1, dash=(1.2, 3))
            cv.text(x0 + cw, yc, "–", u, muted, "num", anchor="r")
            continue
        top = _dim_top(v, ax, d["tops"])
        cv.line(a, yc, b, yc, trk, 1)
        xe = a + (b - a) * max(0.0, min(1.0, (_disp(v) - 3.0) / 13.0))
        if bm and top:                                         # 不靠金色：骨白 + 加粗 + 条尾一个线结
            if xe > a:
                cv.line(a, yc, xe, yc, gold, d["bw"] + bm["bw_add"])
            cv.dot(max(a, xe), yc, bm["knot"], gold)
            cv.text(x0 + cw, yc, _sc(v), u, gold, "num", bm["weight"], "r")
            continue
        if xe > a:
            cv.line(a, yc, xe, yc, gold if top else fill, d["bw"])
        cv.text(x0 + cw, yc, _sc(v), u, gold if top else text2, "num", 500, "r")
    spare = None
    if len(axes) % 2:
        x0 = x + cw + d["colgap"]
        spare = (x0, y + (per - 1) * p, x0 + cw, y + per * p)
    return {"box": (x, y, x + d["w"], y + per * p), "spare": spare}


def _rows_rift(cv: _Cv, rows: list, y0: float, g: dict, lang: str, n_all: int = 10, scope: str = "mine",
               slot: int | None = None) -> float:
    """排名行（峡谷 / 大乱斗）：名次 | 名字 [+我] / 英雄 · 分路 | 称号 | 评分 / 全场名次；行底缝线 = (评分 − 3) / 13。
    g = 几何（见各调用处）；g["three"]（整卡才有）= 有短评的行用的三层行几何（第三层 = 这名玩家的短评），没有短评的行
    仍是两层。slot（斗魂我方队）= 队伍名次：左槽只在第一行画一次（第 1 名金色），不画队内名次，评分不上金色，
    整块左缘一条标记条。返回最后墨迹 y。"""
    ty, tx = cv.ty, TEXT[lang]
    xs, sm, md = g["xs"], g["sm"], g["md"]
    text, text2, muted, gold = cv.c("text"), cv.c("text2"), cv.c("muted"), cv.c("gold")
    nwt = REPORT_FONTS["name_weight"]
    rw = max(ty.width(f"#{n_all}/{n_all}", xs, "num"), ty.width("16.0", md, "num", 600) if g.get("score_col") else 0)
    title_r = math.floor(g["score_r"] - rw - 14)
    face0 = cv.face
    # 英雄名优先 + 同列对齐：先量出整张卡里最挤的那一行胶囊要右移多少，所有带胶囊的行一起移，文字起点仍在同一列。
    # 每一行实际用的版式：有短评 = 三层；钻石画布主人那一行是称号自己的版式（g["hero"]，③ 期第 3 轮；没有 = 原样）
    qs = {}
    for r in rows:
        cm = str(r.get("comment") or "").strip() if g.get("three") and r["scored"] else ""
        q0 = q = dict(g, **g["three"]) if cm else g
        if g.get("hero") and r["scored"]:
            q = _row_hero(cv, r, q, bool(cm), g, lang) or q
        qs[id(r)] = (cm, q, q0)
    cap_x = g.get("title_x")
    if cap_x is not None:
        for r in rows:
            title = r["title"] if r["scored"] else ""
            cap = title and _capsule_layout(cv, g, r, title, xs, title_r - g["title_x"])
            if cap:
                cap_x = max(cap_x, _left_ink(cv, qs[id(r)][1], r, lang, scope, title_r)[4] + g.get("cap_gap", CAP_GAP) + cap["left"])
    y = y0
    gap = g["gap"]
    again: list = []                                          # 钻石行装饰出错 → 这一行不带装饰重画一遍（_row_deco）
    bare: set = set()
    for r in _rows_redo(rows, again):
        cm, q, q0 = qs[id(r)]
        if id(r) in bare:                                     # 行装饰出错后不带装饰重画：版式也回到默认（行模块会换名次 / 评分条的画法）
            q = q0
        row, gap = q["row"], q["gap"] + g.get("gap_add", 0)
        sm = q["sm"]                                          # 钻石主角行的名字大一号（唯一的字号例外，见 report_diamond）
        face = cv.cloth(g["cloth"][0], y, g["cloth"][1], y + row) if g.get("cloth") else face0
        first = r["scored"] and r["rank"] == 1 and slot is None
        d = g.get("dims")
        has_bars = bool(d and r["mine"] and r["scored"])      # 维度条版：评分缝线下面两列维度条，行随之变高（没计分的行不画、不加高）
        ddy, dpad = (q.get("dims_dy", d["dy"]), q.get("dims_pad", d["pad"])) if d else (0, 0)
        full = q["y_seam"] + ddy + dims_height(d) + dpad if has_bars else row
        deco = (g.get("deco") or {}).get(id(r)) if r["scored"] and id(r) not in bare and not getattr(cv, "canvas_broken", False) else None
        dface = None
        rgf = getattr(cv, "row_ground", None)                   # [refresh 草案] 行底钩子：写字之前给这一行垫布，返回这一行的面色
        if rgf is not None and slot is None:
            try:                                                # [r2] 出错 = 这层皮肤不成立（同 radar_under）：整卡退一级重画
                got = rgf(cv, {"row": r, "box": (g["rank_cx"] - 12, y, g["score_r"], y + full), "y": y, "full": full,
                               "info": (y, y + row), "first": r["scored"] and r["rank"] == 1, "three": bool(cm),
                               "index": len(cv.row_slots) if hasattr(cv, "row_slots") else 0})
                if got and got.get("face") is not None:
                    face = cv.face = tuple(int(v) for v in got["face"][:3])
            except Exception:
                log.warning("皮肤的行底钩子出错，这张画布按退路重画", exc_info=True)
                cv.canvas_broken = True
                cv.row_ground = None
        if deco:                                              # 钻石行：字底下的构造（铭牌 / 垫板 / 名字的底托）。之后这一行按它的面色预混
            mark0 = _row_mark(cv)
            under = _row_under(cv, {"row": r, "box": (g["rank_cx"] - 12, y, g["score_r"], y + full), "info": (y, y + row),
                                    "rank_cx": g["rank_cx"], "strip": g.get("strip") or (g["name_x"], g["name_x"]), "q": q,
                                    "y": y, "full": full, "three": bool(cm), "lang": lang, "title_r": title_r, "cap_x": cap_x,
                                    "name_w": cv.ty.width(_left_ink(cv, q, r, lang, scope, title_r)[0], sm,
                                                          weight=REPORT_FONTS["name_weight"])},
                               deco, g["capsule"]["lose"])
            if under:
                face = cv.face = under["face"]
                dface = under.get("dims_face")
            elif q.get("own"):                                # 行模块（变体 B）的面没画成：这一行整个按默认版式、不带装饰重画
                _row_rewind(cv, mark0)
                bare.add(id(r))
                again.append(r)
                continue
        ink = None
        if deco:                                              # 钻石行：记下这一行写的字（行装饰量离字 ≥ 1u 用）
            ink = []
            cv.ty.rec = (cv.img.im, ink)
        with use_tint(q.get("tint")):
            text, text2, muted, gold = cv.c("text"), cv.c("text2"), cv.c("muted"), cv.c("gold")
            if slot is not None:
                if r is rows[0]:
                    cv.text(g["rank_cx"], y + q["y1"], str(slot), md, gold if slot == 1 else text, "num", 600, "m")
            elif q.get("rank", True):                         # 钻石主角行：名次数字由称号自己的组合画（q["rank"] = False）
                rk = str(r["rank"]) if r["scored"] else "–"
                rlab = getattr(cv, "rank_label", None)        # [r8 草案] 名次写法钩子（并列「=2」）；不挂 = 默认卡，逐字节不变
                if rlab is not None and r["scored"]:
                    rk = rlab(r) or rk
                rcol = gold if first else (text2 if r["scored"] else muted)
                rdraw = getattr(cv, "rank_draw", None)        # [r9 草案] 名次整格自己画（并列：小字「并列」+ 数字）；不挂 = 默认卡，逐字节不变
                if not (rdraw is not None and r["scored"] and rdraw(cv, g["rank_cx"], y + q["y_rank"], r, md, rcol)):
                    cv.text(g["rank_cx"], y + q["y_rank"], rk, md, rcol, "num", 600, "m")
            if r.get("color") and r["scored"] and q.get("strip"):   # 身份色条：只跨名字 + 英雄两层，不跨短评；整行 / 名字不染色
                cv.rect(q["strip"][0], y + q["y1"] - sm / 2 - 1, q["strip"][1], y + q["y2"] + xs / 2 + 1, cv.c(r["color"]))
            foe = scope == "all" and not r["mine"]
            nx = g["name_x"]
            name, alt, champ_s, tag_w, _ = _left_ink(cv, q, r, lang, scope, title_r)
            # 钻石行模块（变体 B）：只有名字那一截压在浅色的面上（q["name_tint"] / q["name_face"]，report_diamond 给）——
            # 名字 / 「我」签 / 英雄行换成它的色值，这一行其余的字不换。没有 → 和外面那一层同一套色值
            nt = q.get("name_tint")
            with use_tint(nt or q.get("tint")):
                n_text, n_muted = (cv.c("text"), cv.c("muted")) if nt else (text, muted)
                w = cv.text(nx, y + q["y1"], name, sm, n_muted if alt else (cv.c("gwen_hi") if r["me"] else (text2 if foe else n_text)),
                            weight=nwt)
                if r["me"]:
                    _me_tag(cv, nx + w + 6, y + q["y1"], tx["me"], xs, g["tag_h"], q.get("name_face") or face)
                cv.text(nx, y + q["y2"], champ_s, xs, n_muted)
            title = r["title"] if r["scored"] else tx["unscored"]
            if title:
                tx_ = g["title_x"]
                cap = _capsule_layout(cv, g, r, title, xs, title_r - tx_)
                if cap and cap_x > tx_:
                    # 整卡统一右移（见循环前）：称号少用一点宽度，重新折行，放不下末尾 …
                    tx_ = cap_x
                    cap = _capsule_layout(cv, g, r, title, xs, title_r - tx_)
                lines = cap["lines"] if cap else _wrap2(ty, title, xs, title_r - g["title_x"])
                cys = [y + cy for cy in ([q["y_mid"]] if len(lines) == 1 else q.get("y_cap") or [q["y1"], q["y2"]])]
                clip = (y, y + (q["y_cm"] - q["cm_u"] / 2 if cm else row))      # 胶囊外辉只在本行、短评之上
                if not (cap and _capsule(cv, cap, tx_, cys, g["capsule"]["lose"], clip)):
                    for ln, cy in zip(lines, cys):
                        cv.text(g["title_x"], cy, ln, xs, text2 if r["scored"] else muted)
            cv.text(g["score_r"], y + q["y_score"], _sc(r["total"]) if r["scored"] else "–", md,
                    gold if first else (text if r["scored"] else muted), "num", 600, "r")
            if r["scored"] and r["trank"]:
                cv.text(g["score_r"], y + q["y_field"], f"#{r['trank']}/{r.get('n_all') or n_all}", xs, muted, "num", anchor="r")
            if cm:
                _comment(cv, nx, y + q["y_cm"], cm, q["cm_u"], g["score_r"] - nx, q["cm_q"])
            a, b, sy = g["seam_x"], g["score_r"], y + q["y_seam"]
            track = _mix((255, 255, 255), S["line_strong_a"], face)
            xe = a
            bst = getattr(cv, "bar_style", None) or {}           # [refresh 草案] 评分条缝法：已评分 = 回针，缺数据 = 疏缝
            if q.get("bar", True):                            # 钻石主角行：评分条由称号自己画（q["bar"] = False；长度仍 = 评分）
                cv.line(a, sy, b, sy, track, 1)
            if r["scored"]:
                xe = a + (b - a) * (_disp(r["total"]) - 3.0) / 13.0
                if not q.get("bar", True):
                    pass
                elif r["me"]:
                    cv.line(a, sy, xe, sy, cv.c("gwen"), 2, dash=(3, 2.4))
                elif xe > a:
                    cv.line(a, sy, xe, sy, cv.c("silver"), bst.get("w", 2), dash=bst.get("scored"))
            else:
                cv.line(a, sy, b, sy, cv.c("chalk"), 1, dash=bst.get("unscored", (1.2, 3)))
        text, text2, muted, gold = cv.c("text"), cv.c("text2"), cv.c("muted"), cv.c("gold")
        if dface is not None:
            face = cv.face = dface                            # 维度条那一块有自己的面色（峡谷之星：铭牌下半回到深色）
        bars = _dimbars(cv, r, d, a, sy + ddy, face, lang) if has_bars else None
        if r["me"] and slot is None:                          # 「我」的标记条：跨整行（本机维度条版连维度块一起）
            cv.rect(g["bar"][0], y, g["bar"][1], y + full, cv.c("lavender"))
        # 行装饰位（钻石 / 宗师「自己那一行」③ 期用；这里只量，不画）：整行、信息区（不含维度条）、名字墨迹右缘、维度条块、
        # 7 维时右列空出的那一格。装饰不能压字和数据（维度条块只许加底纹，不许改填充色）。
        if ink is not None:
            cv.ty.rec = None
        if hasattr(cv, "row_slots"):
            cv.row_slots.append({"row": r, "box": (g["rank_cx"] - 12, y, g["score_r"], y + full), "info": (y, y + row),
                                 "name_end": nx + w + (tag_w if r["me"] else 0), "dims": bars["box"] if bars else None,
                                 "spare": bars["spare"] if bars else None,
                                 # ③a 期：名字 / 名次数字的墨迹中线、总评分条（起点, 评分位置, 槽右端, y）和底槽色
                                 "name_cy": y + q["y1"], "rank_cy": y + q["y_rank"], "rank_cx": g["rank_cx"],
                                 "bar": (a, xe, b, sy + q.get("bar_dy", 0)), "track": track,
                                 # ③ 期第 3 轮：这一行实际用的版式（钻石主角行是另一套）、行顶 / 行高、有没有短评、名字的字号
                                 "q": q, "y": y, "full": full, "three": bool(cm), "name_u": sm, "name_x": nx, "first": first,
                                 "lang": lang})
            if ink is not None:
                cv.row_slots[-1]["ink"] = ink
            if deco and not _row_deco(cv, cv.row_slots[-1], deco, g["capsule"]["lose"]):
                _row_rewind(cv, mark0)                        # 行装饰出错：这一行已经退回到画它之前，不带装饰再画一遍
                bare.add(id(r))
                again.append(r)
                cv.face = face0
                continue
        cv.face = face0
        y += full + gap
    if slot is not None and rows:   # 斗魂我方块的竖条：本机薰衣草（「我」的颜色）；发到 Discord 改中性银（见 _card_wide）
        cv.rect(g["bar"][0], y0, g["bar"][1], y - gap, cv.c(g.get("slot_bar", "lavender")))
    return y - gap if rows else y0


# ---------------------------------------------------------------- 本队雷达叠图（方案乙右栏；动图里轮换置顶）
def _ease(t: float, cb=None) -> float:
    """cubic-bezier 缓动（默认 --ease-sew）：t ∈ [0, 1] → 进度。"""
    x1, y1, x2, y2 = cb or SPIN["ease"]
    lo, hi = 0.0, 1.0
    for _ in range(40):
        m = (lo + hi) / 2
        bx = 3 * x1 * m * (1 - m) ** 2 + 3 * x2 * m * m * (1 - m) + m ** 3
        lo, hi = (m, hi) if bx < t else (lo, m)
    m = (lo + hi) / 2
    return 3 * y1 * m * (1 - m) ** 2 + 3 * y2 * m * m * (1 - m) + m ** 3


def radar_top(rows: list) -> int:
    """静态图 / 动图第 0 帧置顶谁：本队总分最高的人（行已按队内名次排；第一个计分的行）。"""
    return next((i for i, r in enumerate(rows) if r["scored"]), 0)


def _radar_q(row: dict, axes: list) -> list:
    """一个人每一维在雷达上的半径（0–1）：显示分 3 → 0、16 → 1，没有这一维（n/a）→ 0。"""
    return [0.0 if _dim(row, ax) is None else max(0.0, min(1.0, (_disp(_dim(row, ax)) - 3.0) / 13.0)) for ax in axes]


def radar_area(row: dict, axes: list) -> float:
    """雷达多边形的面积（单位圆 = 半径 1 的正 n 边形里的面积；只用来排次序）：½ sin(2π/n) Σ q_k q_(k+1)。
    有读不到的维（n/a）：那一维不是顶点，面积 = 在场顶点连成的多边形（= 叠图实际铺的面），逐对 ½ q_a q_b sin(两轴夹角)
    （以圆心为原点的鞋带公式，夹角过半圈时那一项是负的，照样对）；在场的不到 3 维 → 0。最低分的最小多边形（min_r）只是画法，
    面积照真实分数算（= 0，排在最上面）。"""
    q = _radar_q(row, axes)
    n = len(q)
    if n < 3:
        return 0.0
    ok = [k for k, ax in enumerate(axes) if _dim(row, ax) is not None]
    if len(ok) == n:
        return 0.5 * math.sin(2 * math.pi / n) * sum(q[k] * q[(k + 1) % n] for k in range(n))
    if len(ok) < 3:
        return 0.0
    return 0.5 * sum(q[a] * q[b] * math.sin(2 * math.pi * ((b - a) % n) / n) for a, b in zip(ok, ok[1:] + ok[:1]))


def _stack_pts(row: dict, axes: list, ang: list, cx: float, cy: float, rad: float) -> list:
    """叠图一层的顶点（u）：读不到的维 → None（不画顶点）；在场的顶点最远都不到 min_r u（每一维都在最低分）→ 每个在场的顶点
    画在 min_r u，成一个很小的同色多边形，不缩成圆心一个点。"""
    q = _radar_q(row, axes)
    have = [_dim(row, ax) is not None for ax in axes]
    mr = RADAR_STACK["min_r"] / rad if rad > 0 else 0.0
    if any(have) and max(v for v, h in zip(q, have) if h) < mr:
        q = [max(v, mr) for v in q]
    return [(cx + rad * v * math.cos(a), cy + rad * v * math.sin(a)) if h else None for v, h, a in zip(q, have, ang)]


AREA_TOL = 1e-6                                            # 叠图次序：面积差在这以内算「一样大」（单位圆面积，正八边形 ≈ 2.83）


def radar_order(rows: list, axes: list) -> list:
    """叠图的画法次序（行序号，先画的在下面）：只排计分的人；面积大的先画；面积差 ≤ AREA_TOL 算一样大 → 名次差的先画
    （名次好的压在上面）→ 名次也相同（并列）→ 行序号大的先画。没计分的人不画（图例照写「–」）。
    「一样大」按容差分组：面积从大到小排好，和前一个差 ≤ AREA_TOL 的归同一组（没有取整格的边界：同一个形状换了顶点次序 /
    浮点加法次序，面积只差 1e-15 级，永远同组；评审 PR 183）。只看面积的值，确定的。"""
    ok = [i for i, r in enumerate(rows) if r["scored"]]
    area = {i: radar_area(rows[i], axes) for i in ok}
    grp: dict = {}
    g, prev = 0, None
    for i in sorted(ok, key=lambda j: (-area[j], j)):
        if prev is not None and area[prev] - area[i] > AREA_TOL:
            g += 1
        grp[i], prev = g, i
    return sorted(ok, key=lambda i: (grp[i], -(rows[i].get("rank") or 99), -i))


def radar_coincide(rows: list, axes: list, rad: float, order: list | None = None, t: float | None = None) -> dict:
    """叠图里「被盖住」的那几对：{上层行号: 下层行号}。rad = 雷达半径（u）。每一层只和画在它下面的层比：平均每个顶点的半径差
    mean |q_a − q_b| · rad < t（u）就算重合，有几个取最近的（距离相同取先画的）。全零的人（圆心一个点）不参加。确定的：只看分数和次序。"""
    t = RADAR_COINCIDE["t"] if t is None else t
    order = radar_order(rows, axes) if order is None else order
    q = {i: _radar_q(rows[i], axes) for i in order}
    out = {}
    for k, i in enumerate(order):
        if max(q[i], default=0) <= 0:
            continue
        best = None
        for j in order[:k]:
            if max(q[j], default=0) <= 0:
                continue
            d = rad * sum(abs(a - b) for a, b in zip(q[i], q[j])) / max(1, len(axes))
            if d < t and (best is None or d < best[0]):
                best = (d, j)
        if best is not None:
            out[i] = best[1]
    return out


def _stack_stroke(cv: _Cv, P: list, col: tuple, wd: float, how: str | None) -> None:
    """叠图一层的描边。how = None：实线 + 顶点圆头（正常的层，和没有重合处理时逐像素一样）；"dash"：见 RADAR_COINCIDE。"""
    if any(p is None for p in P):
        return _stack_stroke_na(cv, P, col, wd, how)
    n = len(P)
    if how == "dash":                                          # 沿整圈连续走虚线（相位不在顶点处重置），从第一根轴起
        on, off = RADAR_COINCIDE["dash"]
        per = on + off
        pos = 0.0
        for k in range(n):
            (x1, y1), (x2, y2) = P[k], P[(k + 1) % n]
            if pos % per < on:                                 # 顶点落在实段上：补圆头，拐角不缺口
                cv.dot(x1, y1, wd / 2, col)
            ln = math.hypot(x2 - x1, y2 - y1)
            if ln > 0:
                ux, uy = (x2 - x1) / ln, (y2 - y1) / ln
                s_ = 0.0
                while s_ < ln - 1e-9:
                    ph = (pos + s_) % per
                    if ph < on:
                        e = min(ln, s_ + on - ph)
                        cv.line(x1 + ux * s_, y1 + uy * s_, x1 + ux * e, y1 + uy * e, col, wd)
                    else:
                        e = min(ln, s_ + per - ph)
                    s_ = max(e, s_ + 1e-6)
            pos += ln
        return
    for k in range(n):
        cv.line(P[k][0], P[k][1], P[(k + 1) % n][0], P[(k + 1) % n][1], col, wd)
    for px, py in P:
        cv.dot(px, py, wd / 2, col)


def _stack_stroke_na(cv: _Cv, P: list, col: tuple, wd: float, how: str | None) -> None:
    """有读不到的维（P 里有 None）的一层：相邻两个在场顶点之间照常描（重合处理照 how：dash = 逐条边走虚线，其余当实线）；
    跨过 n/a 的那一段按 RADAR_STACK["na"] 画（"dot" 细点线 / "thin" 细实线 / "gap" 不画）。每个在场的顶点一个圆头。"""
    n = len(P)
    st = RADAR_STACK
    ok = [k for k in range(n) if P[k] is not None]
    segs = list(zip(ok, ok[1:] + ok[:1])) if len(ok) > 2 else list(zip(ok, ok[1:]))
    on, off = RADAR_COINCIDE["dash"]
    pos = 0.0
    for a, b in segs:
        (x1, y1), (x2, y2) = P[a], P[b]
        if b == (a + 1) % n:
            if how == "dash":
                ln = math.hypot(x2 - x1, y2 - y1)
                s_ = 0.0
                while s_ < ln - 1e-9:
                    ph = (pos + s_) % (on + off)
                    e = min(ln, s_ + (on - ph if ph < on else on + off - ph))
                    if ph < on:
                        cv.line(x1 + (x2 - x1) * s_ / ln, y1 + (y2 - y1) * s_ / ln, x1 + (x2 - x1) * e / ln, y1 + (y2 - y1) * e / ln,
                                col, wd)
                    s_ = max(e, s_ + 1e-6)
                pos += ln
            else:
                cv.line(x1, y1, x2, y2, col, wd)
        elif st["na"] == "dot":
            cv.line(x1, y1, x2, y2, col, st["na_w"], dash=st["na_dash"])
        elif st["na"] == "thin":
            cv.line(x1, y1, x2, y2, col, st["na_w"])
    for k in ok:
        cv.dot(P[k][0], P[k][1], wd / 2, col)


def radar_stack(cv: _Cv, rows: list, axes: list, geo: dict, emph: dict | None, lang: str) -> None:
    """本队雷达叠图。rows = 本队的行（身份色 = 整卡同一条身份色条 r["color"]）；emph = {行序号: 0–1}（1 = 置顶）。
    置顶的人：2.4u 实线、身份色不打折、面 22%、顶点实心点；其余：1u 线、身份色按 52% 压到底色、面 5%。
    每一维本队最高的人在他那一维的顶点上画金圈（并列沿切线错开），永远在最上层、不随置顶换。
    图例（geo 的 lx / ly / lw）：1–5 色签（置顶者加粗）+ 名次，下面一行置顶者「名字 英雄 · 分路」。坐标全部来自 geo，
    所以动图逐帧重画时只要把 geo 平移到小画布上。
    emph = None → 叠放（RADAR_STACK，默认）：按 radar_order 从大到小叠，每层同样的线和面，没有置顶的人；图例五枚色签都是
    原色、名次都全亮，不写名字那一行。"""
    R = S["wide"]["dims"]["radar"]
    face = cv.face
    cx, cy, rad = geo["cx"], geo["cy"], geo["R"]
    xs = geo.get("xs", S["wide"]["xs"])                       # 竖版（第 2 个 PR）字号大一档：轴名 / 图例字号跟 geo 走
    sm = geo.get("sm", S["wide"]["sm"])
    muted = cv.c("muted")
    n = len(axes)
    if n < 3:
        return
    ang = [-math.pi / 2 + i * 2 * math.pi / n for i in range(n)]
    ring_c = _mix(_rgb(S["faint"]), .55, face)
    for ring in R["ring"]:
        cv.poly([(cx + rad * ring * math.cos(a), cy + rad * ring * math.sin(a)) for a in ang],
                outline=_mix(_rgb(S["faint"]), .8, face) if ring == 1 else ring_c, w=1)
    for a in ang:
        cv.line(cx, cy, cx + rad * math.cos(a), cy + rad * math.sin(a), ring_c, 0.6)
    for a, ax in zip(ang, axes):
        c, sn = math.cos(a), math.sin(a)
        lx, ly = cx + (rad + geo.get("lab_gap", R["lab_gap"])) * c, cy + (rad + geo.get("lab_gap", R["lab_gap"])) * sn
        anc = "m" if abs(c) < 0.3 else ("l" if c > 0 else "r")
        ly += -xs * .45 if sn < -0.9 else (xs * .45 if sn > 0.9 else 0)
        cv.text(lx, ly, DIM_LABEL[lang].get(ax, ax), xs, muted, _dim_font(lang, ax), anchor=anc)
    ok = [i for i, r in enumerate(rows) if r["scored"]]
    pts = {}
    for i in ok:
        q = _radar_q(rows[i], axes)
        pts[i] = [(cx + rad * v * math.cos(a), cy + rad * v * math.sin(a)) for v, a in zip(q, ang)]
    stack = emph is None
    if stack:                                                  # 叠放：大的在下、小的在上，每层一样
        st = RADAR_STACK
        order = radar_order(rows, axes)
        co = radar_coincide(rows, axes, rad, order) if RADAR_COINCIDE["how"] else {}
        cv.radar_co = co                                       # 测到的重合（{上层: 下层}），测试用
        pts = {i: _stack_pts(rows[i], axes, ang, cx, cy, rad) for i in ok}     # n/a → None；最低分 → min_r 的小多边形
        for k_, i in enumerate(order):
            col = _rgb(S[rows[i].get("color") or "p1"])
            P_ = pts[i]
            wd = st["w"] + st["step"] * (len(order) - 1 - k_)          # 下面的线粗一档：两条线重合时下面那条从两边露出来
            if all(p is None for p in P_):                             # 计分了但一维都读不到：圆心一个点
                cv.dot(cx, cy, st["zero_r"], col)
                continue
            if any(p is None for p in P_):                             # 有 n/a：面只铺在场的顶点（不到 3 个不铺）
                fp = [p for p in P_ if p is not None]
                if len(fp) >= 3:
                    cv.glaze(fp, col, st["fill"])
                _stack_stroke(cv, P_, col, wd, RADAR_COINCIDE["how"] if i in co else None)
                continue
            cv.glaze(P_, col, st["fill"])
            _stack_stroke(cv, P_, col, wd, RADAR_COINCIDE["how"] if i in co else None)
        emph = {i: 1.0 for i in ok}                           # 图例：计分的人一样亮；没计分的（雷达上没有他）色签照旧压暗、名次「–」
    for i in ([] if stack else sorted(ok, key=lambda j: (emph.get(j, 0.0), -j))):          # 置顶的最后画（压在最上面）
        e = emph.get(i, 0.0)
        col = _rgb(S[rows[i].get("color") or "p1"])
        cv.glaze(pts[i], col, R["fill"][0] + (R["fill"][1] - R["fill"][0]) * e)
        lc = _mix(col, R["rest_mix"] + (1 - R["rest_mix"]) * e, face)
        wd = R["rest_w"] + (R["top_w"] - R["rest_w"]) * e
        P_ = pts[i]
        for k in range(n):
            cv.line(P_[k][0], P_[k][1], P_[(k + 1) % n][0], P_[(k + 1) % n][1], lc, wd)
        for px, py in P_:
            cv.dot(px, py, wd / 2, lc)
            if e > 0.05:
                cv.dot(px, py, 0.6 + 1.4 * e, _mix(col, e, face))
    tops = team_tops([rows[i] for i in ok], axes)
    if stack and len(ok) < DIM_GOLD_MIN:                       # 叠放：和维度条同一个门槛（两三个人以下每维都有人「最高」，没信息量）
        tops = {}
    cv.radar_gold = bool(tops) or not stack                    # 叠放没有金圈 → 不写「金色 = 本队该维最高」（轮换的旧路一笔不变）
    for k, ax in enumerate(axes):
        who = [i for i in ok if _dim_top(_dim(rows[i], ax), ax, tops)]
        tx_, ty_ = -math.sin(ang[k]), math.cos(ang[k])
        for j, i in enumerate(who):
            off = (j - (len(who) - 1) / 2) * R["tie_gap"]
            px, py = pts[i][k][0] + tx_ * off, pts[i][k][1] + ty_ * off
            cv.dot(px, py, R["gold_r"][0], cv.c("gold"))
            cv.dot(px, py, R["gold_r"][1], _rgb(S[rows[i].get("color") or "p1"]))
    lx0, ly, lw = geo["lx"], geo["ly"], geo["lw"]
    text = _rgb(S["text"])
    if geo.get("legend") == "side":
        _legend_side(cv, rows, emph, geo, lang, xs, names=not stack)
        return
    cw = lw / 5
    dim = getattr(cv, "legend_dim", None)                     # 钻石画布的底比藏青亮：没轮到的名次少压一点（字对底 ≥ 4.5）
    for i, r in enumerate(rows[:5]):
        e = emph.get(i, 0.0)
        col = _rgb(S[r.get("color") or "p1"])
        x = lx0 + i * cw
        cv.rect(x, ly - 1.5, x + cw - 6, ly + 1.5 + 1.5 * e, _mix(col, 0.7 + 0.3 * e, face))
        on = 0.5 + 0.5 * e if dim is None else dim + (1 - dim) * e
        tag = dict(geo["rank_tag"]).get(i) if geo.get("rank_tag") and r["scored"] else None   # [r9 草案] 并列：「并列2」/「TIE 2」
        if tag:
            tc = _mix(text, on, face)
            tw_ = cv.text(x, ly + 10, tag, geo.get("rank_tag_u", xs), tc, *(geo.get("rank_tag_font") or ("sans", 400)))
            cv.text(x + tw_ + geo.get("rank_tag_gap", 1.5), ly + 10, str(r["rank"]), xs, tc, "num", 600)
        else:
            cv.text(x, ly + 10, _legend_rank(cv, r), xs, _mix(text, on, face) if r["scored"] else muted,
                    "num", 600)
    rmark = getattr(cv, "radar_mark", None)                   # 钻石画布：主人那一格图例上的称号记号（report_diamond；出错不画）
    if rmark is not None:
        try:
            rmark(cv, rows, lx0, ly, cw)
        except Exception:
            log.warning("雷达图例的称号记号出错，不画", exc_info=True)
    for i, r in enumerate(rows[:5] if not stack else ()):
        e = emph.get(i, 0.0)
        if e <= 0.5:
            continue
        a = 2 * e - 1
        nwt = REPORT_FONTS["name_weight"]
        nm, alt = cv.ty.name(r["name"], r["champion"], lang)
        nm = cv.ty.fit(nm, sm, lw * 0.62, weight=nwt)
        w = cv.text(lx0, ly + 30, nm, sm, _mix(_rgb(S["muted" if alt else "text"]), a, face), weight=nwt)
        sub = " · ".join(x for x in (r["champion"], geo.get("roles", ROLE_SHORT[lang]).get(r["role"], "")) if x)
        cv.text(lx0 + w + 8, ly + 30.5, cv.ty.fit(sub, xs, lw - w - 8, keep=2), xs, _mix(_rgb(S["muted"]), a, face))


def _legend_rank(cv: _Cv, r: dict) -> str:
    """图例色签下的名次：和卡上排名那一列同一个写法（皮肤挂了 cv.rank_label，并列 →「=2」；不挂 = 默认卡，照旧数字）；没计分 →「–」。"""
    if not r["scored"]:
        return "–"
    rl = getattr(cv, "rank_label", None)
    return (rl(r) if rl is not None else None) or str(r["rank"])


def _wrap(ty, s: str, u: float, w: float) -> list:
    """短句按宽度折行：先按空格分词（中文「金色 = 本队该维最高」也在 = 两边断），一个词本身放不下再按字断。只给图例小字用。"""
    toks = []
    for wd in s.split(" "):
        if ty.width(wd, u) <= w:
            toks.append(wd)
            continue
        cur = ""
        for ch in wd:
            if cur and ty.width(cur + ch, u) > w:
                toks.append(cur)
                cur = ""
            cur += ch
        toks.append(cur)
    out, cur = [], ""
    for wd in toks:
        t = f"{cur} {wd}" if cur else wd
        if cur and ty.width(t, u) > w:
            out.append(cur)
            cur = wd
        else:
            cur = t
    return out + ([cur] if cur else [])


def _legend_side(cv: _Cv, rows: list, emph: dict, geo: dict, lang: str, u: float, names: bool = True) -> None:
    """竖版雷达右栏（reviewer 1219）：一行色签 + 名次（同横版图例：置顶者色条加粗、名次全亮，其余压暗），下面只写置顶的人
    「名字 / 英雄 · 分路」（五个人上面排名里都列过，不再竖排重复），底部「金色 = 本队该维最高」（折行，底对齐雷达框）。
    全部画在雷达框里，所以动图逐帧重画时跟着轮换。字号全是竖版最小字 17u。"""
    face = cv.face
    lx0, ly, lw = geo["lx"], geo["ly"], geo["lw"]
    cw = geo["chip_w"]
    nwt = REPORT_FONTS["name_weight"]
    text, muted = _rgb(S["text"]), _rgb(S["muted"])
    for i, r in enumerate(rows[:5]):
        e = emph.get(i, 0.0)
        col = _rgb(S[r.get("color") or "p1"])
        x = lx0 + i * cw
        cv.rect(x, ly - 1.5, x + cw - 5, ly + 1.5 + 1.5 * e, _mix(col, 0.7 + 0.3 * e, face))
        cv.text(x, ly + 13, _legend_rank(cv, r), u,
                _mix(text, 0.5 + 0.5 * e, face) if r["scored"] else _rgb(S["muted"]), "num", 600)
    lh = geo["line"]
    for i, r in enumerate(rows[:5] if names else ()):          # 叠放（names = False）：没有置顶的人，不写名字
        e = emph.get(i, 0.0)
        if e <= 0.5:
            continue
        a = 2 * e - 1
        nm, alt = cv.ty.name(r["name"], r["champion"], lang)
        cv.text(lx0, ly + 13 + lh + 6, cv.ty.fit(nm, u, lw, weight=nwt), u, _mix(_rgb(S["muted" if alt else "text"]), a, face),
                weight=nwt)
        y = ly + 13 + 2 * lh + 6
        for part in (r["champion"], geo["roles"].get(r["role"], "")):
            if part:
                cv.text(lx0, y, cv.ty.fit(part, u, lw), u, _mix(muted, a, face))
                y += lh
    note = [] if not getattr(cv, "radar_gold", True) else _wrap(cv.ty, _gold_note(lang), u, lw)
    for k, line in enumerate(note):
        cv.text(lx0, geo["note_y"] - (len(note) - 1 - k) * lh, line, u, cv.c("muted"))


def _team_radar_tall(cv: _Cv, rows: list, axes: list, lang: str, x0: float, x1: float, y: float) -> float:
    """竖版整卡底部的本队雷达块（第 2 个 PR；reviewer 1219 改版）：段首缝线「八维叠图 · 本队」→ 左雷达（R 86u）+ 右栏
    （色签 + 名次一行、置顶者名字 / 英雄 / 分路、「金色 = 本队该维最高」）。静态图置顶本队第 1 名；记下 cv.radar
    （动图逐帧重画，框 = 雷达 + 右栏，右栏的字全在框里）。返回墨迹底 y。"""
    tx = TEXT[lang]
    D = S["card"]["dims"]
    Rr = D["radar"]
    u = Rr["lab_u"]
    nd = tx["n_dims"].get(len(axes), str(len(axes)))
    _seam(cv, x0, x1, y, tx["radar_stack"].format(n=nd), S["xs"])
    rad = Rr["R"]
    reach = rad + Rr["lab_gap"] + Rr["lab_w"][lang]            # 轴名最外缘离圆心
    cx = round(x0 + reach)
    top_y = y + 22                                             # 顶上轴名的墨迹顶
    cy = round(top_y + u + Rr["lab_gap"] + rad)
    bot = cy + rad + Rr["lab_gap"] + u                         # 底下轴名的墨迹底
    lx = round(cx + reach + Rr["leg_gap"])
    geo = {"cx": cx, "cy": cy, "R": rad, "lx": lx, "ly": round(top_y + 2), "lw": x1 - lx, "legend": "side", "xs": u, "sm": u,
           "lab_gap": Rr["lab_gap"], "roles": ROLE_ABBR[lang], "chip_w": min(Rr["chip_w"], (x1 - lx) / 5), "line": Rr["line"],
           "note_y": bot - u / 2}
    top = radar_top(rows)
    spin = radar_spin()
    radar_stack(cv, rows, axes, geo, {top: 1.0} if spin else None, lang)
    box = (math.floor(x0 - 4), math.floor(y + 9), math.ceil(x1 + 4), math.ceil(bot + 4))
    cv.radar = {"box": box, "rows": rows, "axes": axes, "geo": geo, "lang": lang, "top": top, "stack": not spin}
    return bot


def _team_radar(cv: _Cv, rows: list, axes: list, lang: str, x0: float, x1: float, y: float) -> float:
    """右栏的雷达块：标题（墨迹中心 y）→ 雷达 → 图例 → 「金色 = 本队该维最高」。静态图置顶本队第 1 名；
    记下 cv.radar（动图逐帧重画用：整数 u 的框 + 平移得到的几何）。返回墨迹底 y。"""
    tx = TEXT[lang]
    xs = S["wide"]["xs"]
    R = S["wide"]["dims"]["radar"]["R"]
    nd = tx["n_dims"].get(len(axes), str(len(axes)))
    title = tx["radar_stack"].format(n=nd)
    cx = round((x0 + x1) / 2)
    cy = round(y + 16 + 9 + R + 6)
    ly = cy + R + 34
    geo = {"cx": cx, "cy": cy, "R": R, "lx": x0, "ly": ly, "lw": x1 - x0, "roles": ROLE_ABBR[lang]}
    rtag = getattr(cv, "radar_rank_tag", None)                # [r9 草案] 图例的并列名次写法（{行序号: 小字}）；不挂 = 默认卡，逐字节不变
    if rtag:
        geo["rank_tag"] = tuple(sorted(rtag["tags"].items()))
        geo["rank_tag_u"], geo["rank_tag_gap"], geo["rank_tag_font"] = rtag["u"], rtag["gap"], tuple(rtag.get("font") or ("sans", 400))
    # 动图重画的框：四周留够底色（≥ 4u），小画布按同样的 u 网格画再缩，框边上的像素和整卡逐像素一致
    box = (math.floor(x0 - 4), math.floor(y + 8), math.ceil(x1 + 4), math.ceil(ly + 40))
    face0 = cv.face
    spin = radar_spin()
    under = _radar_under(cv, {"x0": x0, "x1": x1, "title": (y, title), "note": (ly + (50 if spin else 30), _gold_note(lang)),
                              "u": xs, "box": box, "end": ly + 50 + xs / 2})        # end = 这一块占到哪（叠放时说明上移，块高不变）
    if under.get("face") is not None:
        cv.face = tuple(under["face"])
    tint = seg_tint(cv, "radar")
    try:
        with use_tint(tint):
            if not _seg_title(cv, "radar", x0, y, title, xs):
                cv.text(x0, y, title, xs, cv.c("muted"))
            top = radar_top(rows)
            radar_stack(cv, rows, axes, geo, {top: 1.0} if spin else None, lang)
            cv.radar = {"box": box, "rows": rows, "axes": axes, "geo": geo, "lang": lang, "top": top, "stack": not spin}
            if tint:
                cv.radar["tint"] = dict(tint)
            if getattr(cv, "radar_gold", True):                # 叠放、计分不到 3 人：没有金圈，也不写说明
                cv.text(x0, ly + (50 if spin else 30), _gold_note(lang), xs, cv.c("muted"))   # 叠放：没有名字那一行，说明上移一行
    finally:
        cv.face = face0
    return ly + 50 + xs / 2


# 分段换色（皮肤在 ground 里声明 cv.seg_tint = {段名: {色名: "#RRGGBB", …}}；不声明 = 默认卡，逐字节不变）。整卡的主题不动，
# 只在某一段里临时换几个色值（use_tint 的写法）。以后的皮肤要在别的段换色：在这里加段名、在那一段套 with use_tint(seg_tint(cv, 段名))，
# 不再一段一个钩子（PM 12-22）。段名写错 / 色名不是 REPORT_STYLE 的顶层色 / 色值不是 #RRGGBB = 这层皮肤不成立（cv.canvas_broken，
# render_card 退一级整卡重画），这一段照默认色画完。
#   radar：右栏雷达块（标题、叠图、图例、金色说明；动图逐帧重画照用）
#   curve：右栏领先曲线（栏标题、网格、事件竖线、刻度）
SEG_TINT = ("radar", "curve")


def _seg_title(cv, seg: str, x: float, y: float, s: str, u: float) -> bool:
    """[refresh 草案] 段标题钩子：皮肤挂 cv.seg_title = fn(cv, seg, x, y, s, u)，自己画这一段的标题（布样标签 / 布标），
    返回 True；没挂 / 返回 False = 默认画法。"""
    fn = getattr(cv, "seg_title", None)
    return bool(fn and fn(cv, seg, x, y, s, u))


def seg_tint(cv, seg: str) -> dict | None:
    if seg not in SEG_TINT:
        raise KeyError(f"seg_tint 没有这一段：{seg}")                # 调用方（charts 自己）写错，直接报
    got = getattr(cv, "seg_tint", None)
    if not got:
        return None
    try:
        if not isinstance(got, dict) or set(got) - set(SEG_TINT):
            raise KeyError(f"seg_tint 不认识的段：{sorted(set(got) - set(SEG_TINT)) if isinstance(got, dict) else got!r}")
        t = got.get(seg)
        if t is None:
            return None
        if not isinstance(t, dict):
            raise TypeError(f"seg_tint[{seg}] 要是 dict：{t!r}")
        for k, v in t.items():
            base = dict.get(REPORT_STYLE, k)
            if not (isinstance(base, str) and base.startswith("#")):
                raise KeyError(f"seg_tint[{seg}] 的 {k} 不是 REPORT_STYLE 的顶层色")
            if not (isinstance(v, str) and len(v) == 7 and v[0] == "#" and all(ch in "0123456789abcdefABCDEF" for ch in v[1:])):
                raise ValueError(f"seg_tint[{seg}][{k}] 不是 #RRGGBB：{v!r}")
        return dict(t) or None
    except Exception:
        log.warning("皮肤的分段换色写错了，这张画布按退路重画", exc_info=True)
        cv.canvas_broken = True
        return None


# 雷达块的垫底钩子（皮肤在 ground 里挂 cv.radar_under = fn；不挂 = 默认卡，逐字节不变）。宗师画布用：雷达块（标题 → 雷达 →
# 图例 → 金色说明）整块垫在皮肤自己的一块面上，雷达里的半透明线 / 面按那块面的颜色预混。fn(cv, spec) 在画雷达之前调，
# spec = {"x0", "x1", "title": (中线 y, 字), "note": (中线 y, 字), "u": 字号, "box": 动图重画的框}；先把面画在 cv 上，返回
# {"face": 面色（之后这一块按它预混；None = 不换）} 或 None。这一块里要换的色值走分段换色（cv.seg_tint["radar"]，见下）。
# 钩子出错 = 这张画布不成立（cv.canvas_broken，render_card 退一级整卡重画），雷达照默认画完，不让整张卡出不来。
def _radar_under(cv, spec: dict) -> dict:
    fn = getattr(cv, "radar_under", None)
    if fn is None:
        return {}
    try:
        got = fn(cv, spec) or {}
        face = got.get("face")
        if set(got) - {"face"}:
            raise KeyError(f"radar_under 只返回 face（换色走 seg_tint）：{sorted(set(got) - {'face'})}")
        if face is not None and (len(face) < 3 or not all(isinstance(v, int) and 0 <= v <= 255 for v in face[:3])):
            raise ValueError(f"radar_under 的面色不对：{face!r}")
        return {"face": tuple(face[:3]) if face is not None else None}
    except Exception:
        log.warning("皮肤的雷达垫底出错，这张画布按退路重画", exc_info=True)
        cv.canvas_broken = True
        return {}


def _best_list(cv: _Cv, rows: list, axes: list, lang: str, x0: float, x1: float, y: float) -> float:
    """「各维本队最高」名单（没有曲线时补在雷达下面）：一维一行 = 维度名 · 身份色条 · 名字（并列用 / 连）· 分（金色）。"""
    w = S["wide"]
    xs, sm = w["xs"], w["sm"]
    lh = w["dims"]["best_lh"]
    ty = cv.ty
    nwt = REPORT_FONTS["name_weight"]
    tops = team_tops(rows, axes)
    cv.text(x0, y, TEXT[lang]["best_team"], xs, cv.c("muted"))
    lab = w["dims"]["lab_w"][lang] + 5
    yy = y
    for i, ax in enumerate(axes):
        yy = y + 24 + i * lh
        cv.text(x0, yy, DIM_LABEL[lang].get(ax, ax), xs, cv.c("muted"), _dim_font(lang, ax))
        who = [r for r in rows if _dim_top(_dim(r, ax), ax, tops)]
        if not who:
            cv.text(x1, yy, "–", xs, cv.c("muted"), "num", anchor="r")
            continue
        cv.rect(x0 + lab, yy - 6.5, x0 + lab + S["id_strip"], yy + 6.5, cv.c(who[0].get("color") or "p1"))
        val = _sc(_dim(who[0], ax))
        vw = ty.width(val, xs, "num", 500)
        nm = " / ".join(ty.name(r["name"], r["champion"], lang)[0] for r in who)
        cv.text(x0 + lab + 8, yy, ty.fit(nm, sm, x1 - x0 - lab - 8 - vw - 10, weight=nwt), sm, cv.c("text"), weight=nwt)
        cv.text(x1, yy, val, xs, cv.c("gold"), "num", (best_mark() or {}).get("weight", 500), "r")
    return yy + sm / 2


# 雷达状态帧缓存（出卡提速，第 2 个 PR）：短评晚到时整卡要重画一遍，但雷达框的位置 / 大小不随短评变（峡谷曲线定高、
# 大乱斗雷达贴栏顶），框里的内容只取决于本队各行的维度、名字、英雄、分路、名次、身份色、轴、语言、主题和导出倍率 →
# 用这些做键，首发画好的各状态（导出尺寸的 RGB）留给编辑那一次直接用。最近 RADAR_CACHE_CARDS 张卡、RADAR_CACHE_TTL 秒。
RADAR_CACHE_CARDS = 4          # 云端机器人 2 条出图线程 × 首发 / 编辑
RADAR_CACHE_TTL = 180.0        # 秒：短评编辑窗口 commentary.EDIT_S = 120 s，留一点余量
RADAR_WORKERS = 3              # 缺的状态并行画（缩放 / 合成在 Pillow 里不占 GIL）
_RADAR_CACHE: dict = {}        # 卡键 → (时间, {状态键: Image})；按插入顺序淘汰
_RADAR_LOCK = threading.Lock()
RADAR_STATS = {"hit": 0, "miss": 0}       # 测试 / 量耗时用


def _geo_in_box(geo: dict, x0: float, y0: float) -> dict:
    """雷达几何平移到框内（动图小画布 / 缓存键用）：所有绝对坐标都要在这里平移。"""
    g = dict(geo, cx=geo["cx"] - x0, cy=geo["cy"] - y0, lx=geo["lx"] - x0, ly=geo["ly"] - y0)
    if "note_y" in geo:
        g["note_y"] = geo["note_y"] - y0
    return g


def radar_cache_key(cv: _Cv, scale: int) -> tuple:
    """一张卡的雷达状态缓存键：框大小 + 框内几何（相对框）+ 本队各行画进雷达的字段 + 轴 / 语言 / 主题 / 导出倍率。"""
    rd = cv.radar
    x0, y0, x1, y1 = rd["box"]
    g = _geo_in_box(rd["geo"], x0, y0)
    geo = tuple(sorted((k, tuple(sorted(v.items())) if isinstance(v, dict) else v) for k, v in g.items()))
    rows = tuple((r.get("name"), r.get("champion"), r.get("role"), r.get("color"), r.get("rank"), bool(r.get("scored")),
                  tuple(_dim(r, ax) for ax in rd["axes"])) for r in rd["rows"])
    key = (scale, x1 - x0, y1 - y0, geo, tuple(rd["axes"]), rd["lang"], theme_name(), rows, getattr(cv, "ground_key", None))
    if rd.get("tint"):                                         # 皮肤换过色值的雷达不和默认的共用缓存
        key += (tuple(sorted(rd["tint"].items())),)
    return key


def _radar_states(cv: _Cv, emphs: list, scale: int) -> dict:
    """{状态键: 导出尺寸的雷达框 RGB}：缓存里有的直接取，没有的（并行）画好再放回缓存。"""
    import time as _time
    if not emphs:
        return {}
    ck = radar_cache_key(cv, scale)
    now = _time.monotonic()

    def sk(e):
        return tuple(sorted((k, round(v, 4)) for k, v in e.items()))
    with _RADAR_LOCK:
        _prune_locked(now)
        have = dict(_RADAR_CACHE[ck][1]) if ck in _RADAR_CACHE else {}
        need = [e for e in emphs if sk(e) not in have]
        RADAR_STATS["hit"] += len(emphs) - len(need)              # 计数也在锁里（云端两条出图线程同时出卡）
        RADAR_STATS["miss"] += len(need)
    if need:
        ctx = contextvars.copy_context()                       # 主题（ContextVar）带进工作线程
        if len(need) > 1 and RADAR_WORKERS > 1:
            imgs = list(_radar_pool().map(lambda e: ctx.copy().run(_radar_state, cv, e, scale), need))
        else:
            imgs = [_radar_state(cv, e, scale) for e in need]
        have.update({sk(e): im for e, im in zip(need, imgs)})
        with _RADAR_LOCK:
            _RADAR_CACHE.pop(ck, None)
            _RADAR_CACHE[ck] = (_time.monotonic(), have)
            while len(_RADAR_CACHE) > RADAR_CACHE_CARDS:
                del _RADAR_CACHE[next(iter(_RADAR_CACHE))]
    return {sk(e): have[sk(e)] for e in emphs}


_POOL: list = []


def _radar_pool():
    """常驻的小线程池（线程常驻 → 每条线程的字体对象只载一次）。"""
    from concurrent.futures import ThreadPoolExecutor
    with _RADAR_LOCK:
        if not _POOL:
            _POOL.append(ThreadPoolExecutor(max_workers=RADAR_WORKERS, thread_name_prefix="radar"))
        return _POOL[0]


def radar_cache_clear() -> None:
    with _RADAR_LOCK:
        _RADAR_CACHE.clear()


_PRUNE_TIMER: list = []        # 至多一个待触发的清理定时器


def _prune_locked(now: float) -> None:
    for k in [k for k, (t, _v) in _RADAR_CACHE.items() if now - t > RADAR_CACHE_TTL]:
        del _RADAR_CACHE[k]


def radar_cache_prune() -> int:
    """清掉过期的雷达状态（reviewer 1219：不能只在下一次出卡时才清——最后一张卡之后可能很久都不再出卡，最坏 ~96 MB
    会一直挂着）。出卡结束时调用；缓存里还有东西就排一个守护定时器，在最早一项到期时再清一次（到期后没人出卡也会释放）。
    返回清理后剩几张卡。"""
    import time as _time
    with _RADAR_LOCK:
        now = _time.monotonic()
        _prune_locked(now)
        left = len(_RADAR_CACHE)
        if left and not _PRUNE_TIMER:
            due = min(t for t, _v in _RADAR_CACHE.values()) + RADAR_CACHE_TTL - now
            try:                                               # 定时器建不起来（线程数打满等）不能连累出卡：只记日志，
                tm = threading.Timer(max(0.05, due + 0.05), _prune_fire)       # 下一次出卡结束时会再排
                tm.daemon = True
                tm.start()                                     # 先启动再登记：启动失败不留一个永远不触发的定时器占位
                _PRUNE_TIMER.append(tm)
            except Exception:
                log.warning("雷达缓存的清理定时器建不起来，等下一次出卡再排", exc_info=True)
    return left


def _prune_fire() -> None:
    with _RADAR_LOCK:
        _PRUNE_TIMER.clear()
    radar_cache_prune()


def _radar_state(cv: _Cv, emph: dict, scale: int):
    """动图的一帧雷达区域：在框大小的小画布上按平移后的几何重画（同一 u 网格、同样超采样），缩到导出尺寸。"""
    from PIL import Image
    rd = cv.radar
    x0, y0, x1, y1 = rd["box"]
    sub = _Cv(x1 - x0, y1 - y0, "surface3")
    patch = getattr(cv, "ground_patch", None)
    if patch is not None:                                      # 钻石画布：小画布铺同一块底色（平涂；之后的线 / 面按它预混）
        patch(sub, x0, y0)
    g = _geo_in_box(rd["geo"], x0, y0)
    with use_tint(rd.get("tint")):                             # 皮肤的雷达垫底换过色值（_radar_under）：逐帧照用
        radar_stack(sub, rd["rows"], rd["axes"], g, emph, rd["lang"])
    return sub.img.convert("RGB").resize((round((x1 - x0) * scale), round((y1 - y0) * scale)), Image.LANCZOS)


def arena_segments(teams: list, cut: int) -> list:
    """斗魂：把队伍（按名次）切成段——我方队自成一段（"mine"），其他队在我方块和前 cut 名线处断开。
    段内的队才可以两队并排（横版放不下时）。返回 [("mine", 名次, 行) | ("other", [(名次, 行)…])]。"""
    segs, cur = [], []
    for place, rs in teams:
        if any(r["mine"] for r in rs):
            if cur:
                segs.append(("other", cur))
                cur = []
            segs.append(("mine", place, rs))
            continue
        if cur and cur[-1][0] == cut:
            segs.append(("other", cur))
            cur = []
        cur.append((place, rs))
    if cur:
        segs.append(("other", cur))
    return segs


def _rows_arena(cv: _Cv, rows: list, y0: float, g: dict, lang: str, cut: int = 0, pair: bool = False,
                n_all: int = 16) -> float:
    """斗魂（v6.1，队数 N、每队人数 k 都按数据）：按队伍名次排。我方队 = k 条排名行（g["rift"] 的几何，含短评第三层；
    左槽只画一次队伍名次）；其他队每队一行——横版（g["other"] = "inline"）一行 k 格「名字 · 英雄」，竖版 / 分图
    （"stack"）格内上名字、下英雄；都不写称号、评分、短评。队间一条细线，第 cut / cut+1 名之间换成 --muted（前 N 线）。
    pair = 其他队两队并排、只写名字（横版超高时由组合器选）。返回最后墨迹 y。"""
    ty = cv.ty
    xs, sm = g["xs"], g["sm"]
    text2, muted, gold = cv.c("text2"), cv.c("muted"), cv.c("gold")
    teams = arena_teams(rows)
    k = max((len(rs) for _p, rs in teams), default=1)
    cut = cut if 0 < cut < len(teams) else max(1, len(teams) // 2)
    xl, xr = g["line_x"]
    oh, gap, cgap = g["other_h"], g["gap"], g["cell_gap"]
    face0 = cv.face
    line = _mix((255, 255, 255), S["line_a"], face0)
    my_place = next((p for p, rs in teams if any(r["mine"] for r in rs)), 0)

    def sep(y: float, above: int) -> float:
        if above == cut:
            cv.line(xl, y + gap / 2, xr, y + gap / 2, muted, 1)
        elif above != my_place:                               # 我方块底已有评分缝线，不再叠一条
            cv.line(xl, y + gap / 2, xr, y + gap / 2, line, 1)
        return y + gap

    def other(y: float, place: int, rs: list, x_rank: float, x0: float, x1: float, champs: bool) -> None:
        if g.get("cloth"):
            cv.cloth(g["cloth"][0], y, g["cloth"][1], y + oh, 4)
        cv.text(x_rank, y + oh / 2, str(place), sm, gold if place == 1 else text2, "num", 600, "m")
        cw = (x1 - x0 - cgap * (k - 1)) / k
        for j, r in enumerate(rs[:k]):
            cx = x0 + j * (cw + cgap)
            name, alt = ty.name(r["name"], r["champion"], lang)
            champ = "" if alt else (r["champion"] or "")
            if g["other"] == "stack":
                cv.text(cx, y + g["y1"], ty.fit(name, xs, cw), xs, muted if alt else text2)
                if champ:
                    cv.text(cx, y + g["y2"], ty.fit(champ, xs, cw, keep=2), xs, muted)
                continue
            ch = " · " + champ if champ and champs else ""
            if ch and ty.width(ty.fit(name, xs, 0), xs) + ty.width(ch, xs) > cw:      # 名字截到 4 字还放不下 → 去掉英雄
                ch = ""
            nm = ty.fit(name, xs, cw - ty.width(ch, xs))
            w = cv.text(cx, y + oh / 2, nm, xs, muted if alt else text2)
            if ch:
                cv.text(cx + w, y + oh / 2, ch, xs, muted)

    y, prev = y0, 0
    for si, seg in enumerate(arena_segments(teams, cut)):
        if si:
            y = sep(y, prev)
        if seg[0] == "mine":
            _k, place, rs = seg
            y = _rows_rift(cv, rs, y, g["rift"], lang, n_all, "mine", slot=place)
            prev = place
            continue
        ts = seg[1]
        lines = [ts[i:i + 2] for i in range(0, len(ts), 2)] if pair else [[t] for t in ts]
        for li, ln in enumerate(lines):
            if li:
                y = sep(y, ln[0][0] - 1)
            if pair:
                half = (xr - xl - g["pair_gap"]) / 2
                for j, (place, rs) in enumerate(ln):
                    hx = xl + j * (half + g["pair_gap"])
                    other(y, place, rs, hx + (g["rank_cx"] - xl), hx + (g["cell_x"] - xl), hx + half, False)
                if len(ln) == 2:
                    cv.line(xl + half + g["pair_gap"] / 2, y + 4, xl + half + g["pair_gap"] / 2, y + oh - 4, line, 1)
            else:
                other(y, ln[0][0], ln[0][1], g["rank_cx"], g["cell_x"], g["cell_r"], True)
            y += oh
            prev = ln[-1][0]
    return y


def lead_half(lead: list) -> float:
    """纵轴半幅（显示量纲的评分差）：max(|领先|) × 1.15 向上取到 2 / 3 / 4 / 6 / 8 / 10 / 13（最小 ±2.0，0 线居中）。"""
    m = max((abs(float(v)) for v in lead or [0]), default=0.0) * 1.15
    return next((h for h in S["halves"] if h >= m), S["halves"][-1])


def _signed(v: float) -> str:
    from . import score8
    return score8.signed_text(v)


def curve_view(curve: dict | None) -> dict | None:
    """把存下来的曲线规范成画图用的形状 {"ts", "lead", "final", "half", "events"}（显示量纲）。
    新记录（postgame.curve_of，带 "minutes"）直接用；round 1 的旧记录（"t" / "lead" 是内部 0–100 的分差）在这里换算。"""
    from . import score8
    if not curve:
        return None
    if curve.get("minutes"):
        ts, lead = [float(t) for t in curve["minutes"]], [float(v) for v in curve.get("lead") or []]
        final = float(curve.get("final", lead[-1] if lead else 0.0))
    else:
        ts = [float(t) for t in curve.get("t") or []]
        lead = curve.get("lead")
        if not lead and curve.get("mine") and curve.get("enemy"):
            lead = [a - b for a, b in zip(curve["mine"], curve["enemy"])]
        lead = [score8.disp_diff(v) for v in lead or []]
        final = score8.disp_diff(curve["final"]) if isinstance(curve.get("final"), (int, float)) else (lead[-1] if lead else 0.0)
    if len(ts) < 2 or len(lead) != len(ts):
        return None
    evs = []
    for e in curve.get("events") or []:
        if isinstance(e, dict) and e.get("kind") in EV_KINDS and ts[0] * 60 <= (e.get("t") or 0) <= ts[-1] * 60 + 30:
            evs.append({"t": float(e["t"]), "kind": e["kind"], "mine": bool(e.get("mine"))})
    return {"ts": ts, "lead": lead, "final": final, "half": max(lead_half(lead), float(curve.get("y_half") or 0)), "events": evs}


def place_lane(ty: _Type, evs: list, left: float, right: float, u: float, gap: float = 8) -> list:
    """事件道标签排布（ui-spec v6.2 §3.2）：标签和刻度用同一个 x，**不侧推**。evs = [(x, 标签)]。
    ① 刻度相距 < 6u 的先并成一组（「龙 · 大龙」，同类合写计数「龙 ×2」）；② 每组标签只有三种锚法：居中（标签中心 = 首末刻度
    中点）、起笔（左缘 = 首刻度）、收笔（右缘 = 末刻度）；在所有组合里挑"相邻间距 ≥ gap、不出道、非居中最少"的一组；
    ③ 没有可行组合 → 合并刻度最近的相邻两组，重来；④ 只剩一组仍放不下 → 贴边（标签覆盖它的全部刻度）。
    返回 [{"lx", "lab", "w", "anchor": "m" | "l" | "r" | "edge", "x", "xl"}]。"""
    import itertools
    groups: list = []
    for x, lab in sorted(evs):
        if groups and x - groups[-1]["xl"] < 6:
            groups[-1]["k"].append(lab)
            groups[-1]["xl"] = x
        else:
            groups.append({"x": x, "xl": x, "k": [lab]})

    def merge_closest():
        i = min(range(len(groups) - 1), key=lambda j: groups[j + 1]["x"] - groups[j]["xl"])
        a, b = groups[i], groups.pop(i + 1)
        a["k"] += b["k"]
        a["xl"] = b["xl"]

    while groups:
        while len(groups) > 7:                              # 3^n 种组合：组太多先并最近的
            merge_closest()
        for g in groups:
            ks = g["k"]
            uniq = list(dict.fromkeys(ks))
            g["lab"] = " · ".join(f"{x} ×{ks.count(x)}" if ks.count(x) > 1 else x for x in uniq)
            g["w"] = ty.width(g["lab"], u)
            g["opts"] = {"m": (g["x"] + g["xl"]) / 2 - g["w"] / 2, "l": g["x"], "r": g["xl"] - g["w"]}
        best = None
        for combo in itertools.product("mlr", repeat=len(groups)):
            xs = [g["opts"][a] for g, a in zip(groups, combo)]
            if xs[0] < left - 0.01 or xs[-1] + groups[-1]["w"] > right + 0.01:
                continue
            if any(xs[i + 1] - (xs[i] + groups[i]["w"]) < gap - 0.01 for i in range(len(xs) - 1)):
                continue
            cost = sum(1 for a in combo if a != "m")
            if best is None or cost < best[0]:
                best = (cost, combo, xs)
                if cost == 0:
                    break
        if best is not None:
            for g, a, x in zip(groups, best[1], best[2]):
                g["lx"], g["anchor"] = x, a
            break
        if len(groups) == 1:
            g = groups[0]
            g["lab"] = ty.fit(g["lab"], u, right - left, keep=1)
            g["w"] = ty.width(g["lab"], u)
            g["lx"] = min(max(left, (g["x"] + g["xl"]) / 2 - g["w"] / 2), right - g["w"])
            g["anchor"] = "edge"
            break
        merge_closest()
    return groups


def _needle(cv: _Cv, x: float, y: float, ang: float, k: float, eye) -> None:
    """RECAP.needleHead 同一字形：原点 = 针尾（线从针眼出来），针尖朝前；--silver 针身、长针眼（底色挖空）、--mist 针尖。"""
    ca, sa = math.cos(ang), math.sin(ang)

    def tr(px, py):
        return (x + (px * ca - py * sa) * k, y + (px * sa + py * ca) * k)
    body = [(1.7, -1.9), (7.2, -1.25), (11, 0), (7.2, 1.25), (1.7, 1.9)]
    for t in (0.25, 0.5, 0.75):                         # 尾部圆角：Q 0 1.9 0 0 / Q 0 −1.9 1.7 −1.9
        body.append(((1 - t) ** 2 * 1.7, (1 - t) ** 2 * 1.9 + 2 * t * (1 - t) * 1.9))
    body.append((0, 0))
    for t in (0.25, 0.5, 0.75):
        body.append((t * t * 1.7, -(2 * t * (1 - t) * 1.9 + t * t * 1.9)))
    cv.poly([tr(*p) for p in body], fill=cv.c("silver"))
    cv.poly([tr(3.3 + 1.8 * math.cos(a), 1.25 * math.sin(a)) for a in (i * math.pi / 8 for i in range(16))], fill=eye)
    cx, cy = tr(10.1, 0)
    cv.dot(cx, cy, 0.95 * k, cv.c("mist"))


def _plot(cv: _Cv, c: dict, g: dict, lang: str) -> None:
    """画领先曲线的绘图区、刻度、事件道、终点针头与数值。g：x_gut（刻度 / 道名右对齐）、x0、x_right（终点值右界）、
    y_us / y0 / y1 / y_them / y_axis、xs / sm、needle、short_ev、unit_x（None = 右对齐到 x_right）、team（写「本队」）。"""
    ty, tx = cv.ty, _tx(lang, g.get("team", False))
    xs, sm = g["xs"], g["sm"]
    text, text2, muted, faint = cv.c("text"), cv.c("text2"), cv.c("muted"), cv.c("faint")
    us, them = cv.c("team_us"), cv.c("silver_lo")
    ts, lead, half = c["ts"], c["lead"], c["half"]
    lab_end = _signed(lead[-1])
    nk = g["needle"]
    x0 = g["x0"]
    x1 = g["x_right"] - ty.width(lab_end, sm, "num", 600) - g["end_gap"] - 11 * nk - 2
    y0, y1 = g["y0"], g["y1"]
    zero = (y0 + y1) / 2
    X = lambda t: x0 + (x1 - x0) * (min(max(t, ts[0]), ts[-1]) - ts[0]) / max(1e-6, ts[-1] - ts[0])      # noqa: E731
    Y = lambda v: zero - (y1 - y0) / 2 * max(-half, min(half, v)) / half                                # noqa: E731
    for v in (half, half / 2, 0, -half / 2, -half):
        cv.line(x0, Y(v), x1, Y(v), muted if v == 0 else faint, 1 if v == 0 else 0.6)
        lab = "0" if v == 0 else (f"+{v:.1f}" if v > 0 else f"−{-v:.1f}")
        cv.text(g["x_gut"], Y(v), lab, xs, muted, "num", anchor="r")
    step = 10 if ts[-1] > 45 else 5
    last_tick = None
    for m in range(int(math.ceil(ts[0] / step) * step), int(ts[-1]) + 1, step):
        cv.text(X(m), g["y_axis"], str(m), xs, muted, "num", anchor="m")
        last_tick = m
    unit = tx["min"]
    if g.get("unit_x") is None:
        ux = g["x_right"] - ty.width(unit, xs)
        if last_tick is None or X(last_tick) + ty.width(str(last_tick), xs, "num") / 2 + 4 <= ux:
            cv.text(g["x_right"], g["y_axis"], unit, xs, muted, anchor="r")
    else:
        ux = x1 + g["unit_x"]
        if last_tick is not None:
            ux = max(ux, X(last_tick) + ty.width(str(last_tick), xs, "num") / 2 + 5)
        if ux + ty.width(unit, xs) <= g["x_right"]:
            cv.text(ux, g["y_axis"], unit, xs, muted)
    cv.text(g["x_gut"], g["y_us"], tx["us"], xs, text2, anchor="r")
    cv.text(g["x_gut"], g["y_them"], tx["them"], xs, muted, anchor="r")
    pts = [(X(t), Y(v), v) for t, v in zip(ts, lead)]
    segs = []
    for (xa, ya, va), (xb, yb, vb) in zip(pts, pts[1:]):
        if va * vb < 0:
            t = va / (va - vb)
            xm = xa + (xb - xa) * t
            segs += [(xa, ya, xm, zero, va), (xm, zero, xb, yb, vb)]
        else:
            segs.append((xa, ya, xb, yb, va if va != 0 else vb))
    a_us, a_them = CURVE_FILL_A.get(_THEME.get(), CURVE_FILL_A["gwen"])
    cv.glaze([[(xa, zero), (xa, ya), (xb, yb), (xb, zero)] for xa, ya, xb, yb, s in segs if s > 0], us, a_us)
    cv.glaze([[(xa, zero), (xa, ya), (xb, yb), (xb, zero)] for xa, ya, xb, yb, s in segs if s < 0], them, a_them)
    for xa, ya, xb, yb, s in segs:
        col, wd = (us, g["lw"][0]) if s > 0 else (them, g["lw"][1])
        cv.line(xa, ya, xb, yb, col, wd)
        for px, py in ((xa, ya), (xb, yb)):
            cv.dot(px, py, wd / 2, col)
    names = tx["ev_short" if g.get("short_ev") else "ev"]
    for e in c["events"]:
        if e["kind"] in EV_LINES:
            cv.line(X(e["t"] / 60), y0, X(e["t"] / 60), y1, faint, 1)
    for mine, ly, col, ya, yb in ((True, g["y_us"], text2, y0 - g["tick"], y0), (False, g["y_them"], muted, y1, y1 + g["tick"])):
        evs = sorted((X(e["t"] / 60), names[e["kind"]]) for e in c["events"] if e["mine"] == mine)
        for x, _lab in evs:
            cv.line(x, ya, x, yb, col, 1.5)
        for gr in place_lane(ty, evs, g["x_gut"] + 8, g["x_right"], xs, g.get("lane_gap", 8)):
            cv.text(gr["lx"], ly, gr["lab"], xs, col)
    (xa, ya, _), (ex, ey, _) = pts[-2], pts[-1]
    ang = math.atan2(ey - ya, ex - xa)
    _needle(cv, ex, ey, ang, nk, cv.face)
    tip_x = ex + 11 * nk * math.cos(ang)
    pad = 9 if sm >= 20 else 8
    cv.text(min(tip_x + g["end_gap"], g["x_right"] - ty.width(lab_end, sm, "num", 600)), min(max(ey, y0 + pad), y1 - pad),
            lab_end, sm, text, "num", 600)


# ---------------------------------------------------------------- 段首缝线
def _seam(cv: _Cv, x0: float, x1: float, y: float, label: str = "", u: float = 17) -> None:
    """段首缝线：段名（可无）缝在左端，其后一条 1u --silver 平针线。"""
    w = cv.text(x0, y, label, u, cv.c("muted"), "num") + 8 if label else 0
    dash = S["card"]["seam_dash"]
    cv.line(x0 + w, y, x1, y, cv.a("silver", 0.7), 1, dash=dash)


# ---------------------------------------------------------------- 整卡
def _geo_wide(xl: float, xr: float, full: bool) -> dict:
    w = S["wide"]
    cm = w["comment"]
    xn = xl + 28
    name_r = xn + (150 if full else 104)
    return {"xs": w["xs"], "sm": w["sm"], "md": w["md"], "row": w["row"], "gap": w["row_gap"], "rank_cx": xl + 12, "name_x": xn,
            "name_r": name_r, "title_x": name_r + 14, "score_r": xr, "seam_x": xn, "bar": (3, 6), "tag_h": 17, "score_col": True,
            "strip": (xn - 7, xn - 7 + S["id_strip"]),
            "y_rank": 20, "y1": 12, "y2": 29.5, "y_mid": 20, "y_score": 13, "y_field": 30.5, "y_seam": w["row"] - 2,
            "three": {"row": cm["row3"], "gap": cm["row3_gap"], "y_rank": 18, "y1": 10, "y2": 26, "y_mid": 18, "y_score": 11,
                      "y_field": 27, "y_cm": 42, "y_seam": cm["row3"] - 1.5, "cm_u": cm["size"], "cm_q": cm["quote"]}}


def _geo_tall() -> dict:
    c = S["card"]
    cm = c["comment"]
    return {"xs": S["xs"], "sm": S["sm"], "md": S["md"], "row": c["row"], "gap": c["row_gap"], "rank_cx": 27,
            "name_x": c["content_x"], "name_r": 194, "title_x": 208, "score_r": c["margin"][1], "seam_x": c["content_x"],
            "bar": (3, 6), "tag_h": 21, "y_rank": 24, "y1": 14, "y2": 36, "y_mid": 25, "y_score": 14, "y_field": 36,
            "y_seam": c["row"] - 3.5, "strip": (41, 41 + S["id_strip"]),
            "three": {"row": cm["row3"], "gap": cm["row3_gap"], "y_rank": 24, "y1": 14, "y2": 36, "y_mid": 25, "y_score": 14,
                      "y_field": 36, "y_cm": 57, "y_seam": cm["row3"] - 3.5, "cm_u": cm["size"], "cm_q": cm["quote"]}}


def _geo_arena_tall(rift: dict) -> dict:
    """竖版整卡 / 分图的斗魂几何：我方行 = rift，其他队一行 46u（格内名字 / 英雄两层）。"""
    ar = S["card"]["arena"]
    return {"xs": S["xs"], "sm": S["sm"], "rift": rift, "other": "stack", "other_h": ar["other_h"], "gap": ar["gap"],
            "cell_gap": ar["cell_gap"], "y1": ar["y1"], "y2": ar["y2"], "pair_gap": 0, "rank_cx": rift["rank_cx"],
            "cell_x": rift["name_x"], "cell_r": rift["score_r"], "line_x": (10, 390)}


def _geo_split() -> dict:
    return {"xs": S["xs"], "sm": S["sm"], "md": S["md"], "row": S["row_h"], "gap": S["row_gap"], "rank_cx": S["rank_cx"],
            "name_x": S["name_x"], "name_r": S["name_r"], "title_x": S["title_x"], "score_r": S["score_x"], "seam_x": S["name_x"],
            "bar": (6, 9), "tag_h": 21, "cloth": S["row_x"], "y_rank": 24, "y1": 14, "y2": 36, "y_mid": 25, "y_score": 14,
            "y_field": 36, "y_seam": S["row_h"] - 3.5, "strip": (34, 34 + S["id_strip"])}


# 战报皮肤钩子（名人堂分层战报；None = 不改任何东西，输出逐字节不变）。
# skin.ground(cv, rows, head)：横版画布刚建好、还没画任何内容时调用（底纹 / 材质）。
# skin.frame(cv, w, h, cut)：横版已定高、导出前调用（外框装饰 / 表头特效）；画布上有 cv.head（这张卡的 head）和
# cv.mark_span（结果字标墨迹的左右，u）。钩子出错只记日志，这张卡整张退一级（钻石画布 / 铂金基座 → 同一称号原来的铂金画法，
# 其余 → 默认卡）：ground 出错 → frame 也不调；frame 出错 → 按退的那一级重画。
# 皮肤按次传入（render_card(..., skin=report_skin.skin_for(rows))）：云端机器人会并发出卡，不能靠改全局；
# 模块级 SKIN 只是没传 skin（None）时的默认值（测试 / 调试用）；skin=False = 这一张强制不换皮。
SKIN = None


def _skin_call(name: str, cv, *args, skin=None) -> bool:
    """调钩子；出错只记日志、返回 False，由调用方退一级（_skin_fallback：钻石画布 / 铂金基座 → 同一称号原来的铂金画法，
    其余 → 默认卡；ground → 换一张新画布；frame → 重画这张卡）。
    不预先拷贝整张画布：出错才付重画的代价（名人堂 ② 期：整图拷贝占了有皮卡多出时间的三分之一）。竖版不调钩子。"""
    hook = SKIN if skin is None else skin
    fn = getattr(hook, name, None) if hook else None
    if fn is None:
        return True
    try:
        fn(cv, *args)
        return True
    except Exception:
        log.warning("战报皮肤 %s 出错，%s", name, _fallback_note(hook), exc_info=True)
        return False


def _fallback_note(hook) -> str:
    """日志里写这张卡实际退到哪（_skin_fallback 的那一级）：钻石画布 / 铂金基座 → 同一称号原来的铂金画法；其余 → 默认卡。"""
    try:
        lower = getattr(hook, "fallback", None) is not None and bool(getattr(hook, "diamond", False) or getattr(hook, "base", False))
    except Exception:
        lower = False
    return "整张卡按同一称号原来的铂金画法重画" if lower else "按默认卡出图"


def _layers_off(cv):
    """画布出错后重画那一张时用：原来那张带钻石层 / 铂金基座 → 这一段按开关关着画（行装饰也不画，整张 = main 的画法）；
    原来那张本来就不带 → 什么都不做（开关关着时不碰 report_diamond）。"""
    if not getattr(cv, "diamond_layers", False):
        return contextlib.nullcontext()
    from . import report_diamond
    return report_diamond.suspended()


def _skin_fallback(skin):
    """这张皮肤画坏了退到哪一张（③a 期：钻石画布 → 同一称号的铂金画法）；没有更低一级 → None（默认卡）。"""
    hook = SKIN if skin is None else skin
    fn = getattr(hook, "fallback", None) if hook else None
    try:
        return fn() if fn else None
    except Exception:
        log.warning("战报皮肤 fallback 出错，按默认卡出图", exc_info=True)
        return None


def _hero_row(cv, r: dict) -> bool:
    """这一行是不是钻石画布主人那一行（主角行）。判断本身出错 → 按是算：宁可整张卡走退路，也不留半张主角行。"""
    if getattr(cv, "ground", None) is None:
        return False
    try:
        from . import report_diamond
        return bool(report_diamond.owns_canvas(cv, r))
    except Exception:
        return True


def _hero_broken(cv, what: str) -> None:
    """主角行的某一件（版式 / 字底下的面 / 名次组合）出错：这张钻石画布不成立。置 cv.canvas_broken，render_card 不再调
    frame，整张卡按同一称号原来的铂金画法重画（= 开关关着的样子）。只退这一行做不到：字色、行高、画布上的其余构造都是按
    主角行排的（HARDENING F1 / F2：象牙色织标上写白字、深字落在藏青底上）。"""
    cv.canvas_broken = True
    log.warning("钻石主角行的%s出错：整张卡按同一称号原来的铂金画法重画", what, exc_info=True)


def _row_hero(cv, r: dict, q: dict, three: bool, g: dict, lang: str) -> dict | None:
    """钻石画布主人那一行的版式（report_diamond.row_hero：这一行是称号自己的模块，名字大一号、名次 / 评分条由称号画）；
    不是主人、变体 B 的行模块（report_diamond.row_own）：只换名次 / 评分条谁来画。不是这两种 → None（这一行按默认版式）。
    出错：主角行 → 整张卡走退路（_hero_broken）；别的行 → 这一行按默认版式（带行装饰的行照画变体 A 的行装饰）。"""
    try:
        from . import report_diamond
        return report_diamond.row_hero(cv, r, q, three, g, lang)
    except Exception:
        if _hero_row(cv, r):
            _hero_broken(cv, "版式")
        else:
            log.warning("钻石行模块的版式出错，这一行不用行模块（变体 B）的版式", exc_info=True)
        return None


_DIAMOND_PKG: list = []            # [report_diamond 包 | None]：这个进程里只导入一次


def _diamond_pkg():
    """report_diamond 包。导不进来 → None，并且只记一次 warning：开关关着时每张带名人堂胶囊的横版卡、每枚胶囊都会
    问到这里（_row_plan、report_skin._pilot / _base），不能每问一次重试一遍导入、刷一条带堆栈的日志（REVIEW3 9.4）。"""
    if not _DIAMOND_PKG:
        try:
            from . import report_diamond
            _DIAMOND_PKG.append(report_diamond)
        except Exception:
            log.warning("钻石 / 铂金基座模块（report_diamond）导不进来，这个进程里的卡都按原来的画法出图", exc_info=True)
            _DIAMOND_PKG.append(None)
    return _DIAMOND_PKG[0]


def _row_plan(rows: list) -> dict:
    """哪些行带钻石行装饰（report_diamond.row_plan）；出错 / 包导不进来 → 都不带。"""
    pkg = _diamond_pkg()
    if pkg is None:
        return {}
    try:
        return pkg.row_plan(rows)
    except Exception:
        log.warning("行装饰排布出错，这张卡不画行装饰", exc_info=True)
        return {}


def _row_under(cv, slot: dict, mode: str, lose: bool):
    """钻石画布主人那一行字底下的构造（report_diamond.row_under；在画这一行的字之前调）。返回这一行的面色，不画 → None；
    出错 → 把它画过的那一块回滚，这一行照默认画。画之前的那一块留在 cv.row_keep 上：之后这一行的行装饰出错时，
    _row_deco 用它把整行（带左页边、名字底托）退回到画这一行之前。"""
    from PIL import ImageDraw
    cv.row_keep = None
    try:
        from . import report_diamond
        box = report_diamond.under_box(cv, slot)
    except Exception:
        if _hero_row(cv, slot["row"]):
            _hero_broken(cv, "字底下的面")
        else:
            log.warning("行底构造出错，这一行按默认画", exc_info=True)
        return None
    if box is None:
        return None
    k = cv.k
    px = (max(0, math.floor(box[0] * k)), max(0, math.floor(box[1] * k)), math.ceil(box[2] * k), math.ceil(box[3] * k))
    keep = cv.img.crop(px)
    cv.row_keep = (slot["row"], px, keep)
    try:
        return report_diamond.row_under(cv, slot, mode, lose)
    except Exception:
        if _hero_row(cv, slot["row"]):
            _hero_broken(cv, "字底下的面")
        else:
            log.warning("行底构造出错，这一行按默认画", exc_info=True)
        cv.img.paste(keep, px[:2])
        cv.d = ImageDraw.Draw(cv.img)
        return None


_ROW_LISTS = ("row_slots", "cap_boxes", "gif_flat", "gif_colors", "under_refs", "row_fx", "cap_shapes")     # 画一行时会往画布上记东西的几张表


def _rows_redo(rows: list, again: list):
    """按顺序给出每一行；调用方往 again 里放了东西 → 同一行再给一遍（钻石行装饰出错后，这一行不带装饰重画）。"""
    for r in rows:
        yield r
        while again:
            again.clear()
            yield r


def _row_mark(cv) -> tuple:
    """画一行之前记下画布上的账（短评行数、几张表各有多长）；这一行要重画时 _row_rewind 退回到这里。"""
    return cv.cm_rows, {n: len(getattr(cv, n)) for n in _ROW_LISTS if isinstance(getattr(cv, n, None), list)}


def _row_rewind(cv, mark: tuple) -> None:
    cv.cm_rows = mark[0]
    for n in _ROW_LISTS:
        got = getattr(cv, n, None)
        if isinstance(got, list):
            del got[mark[1].get(n, 0):]


def _row_deco(cv, slot: dict, mode: str, lose: bool) -> bool:
    """画一行的钻石行装饰。返回 True = 这一行画完了；False = 装饰出错，这一行整个退回到画它之前的样子（_row_under 存下的
    那一块：带左页边，名字底托也一起退掉），调用方把这一行不带装饰重画一遍（别的行照常）。
    主角行的组合出错：report_diamond 把这张画布记成画坏了，Skin.frame 时整张卡走退路（铂金画法重画），这里不用回滚。
    没有行底那一块（under_box 没给出范围，底托也就没画）：只退装饰自己，范围带上左页边。"""
    from PIL import ImageDraw
    keep = getattr(cv, "row_keep", None)
    whole = bool(keep and keep[0] is slot["row"])
    if not whole:
        k = cv.k
        x0, y0, x1, y1 = slot["box"]
        px = (max(0, math.floor((x0 - 14) * k)), max(0, math.floor((y0 - 2) * k)), math.ceil((x1 + 2) * k), math.ceil((y1 + 2) * k))
        keep = (slot["row"], px, cv.img.crop(px))
    try:
        from . import report_diamond
        report_diamond.row_deco(cv, slot, mode, lose)
        return True
    except Exception:
        if getattr(cv, "canvas_broken", False):              # 主角行的名次组合出错（report_diamond 已置上）：整张卡走退路
            log.warning("钻石主角行的名次组合出错：整张卡按同一称号原来的铂金画法重画", exc_info=True)
            return True
        log.warning("行装饰出错，这一行按默认画", exc_info=True)
        cv.img.paste(keep[2], keep[1][:2])
        cv.d = ImageDraw.Draw(cv.img)
        return not whole


CAP_GAP = 3            # 名人堂胶囊左缘离名字 / 英雄墨迹的最小距离（u）
CAP_GAP_DIMS = 6       # 维度条版（Discord 横版整卡）：英文分路缩写「· Sup」紧贴胶囊读不开，至少 6u（reviewer 1219）


def _capsule_layout(cv: _Cv, g: dict, r: dict, title: str, u: float, maxw: float) -> dict | None:
    """这一行要不要画名人堂胶囊（只有横版整卡的 g 带 "capsule"，且这名玩家装备了名人堂称号、有本局称号）→ 胶囊排字。
    出错 → None（照旧画纯文字）。"""
    if not (g.get("capsule") and r.get("fame") and r["scored"] and title):
        return None
    try:
        from . import report_skin
        return report_skin.layout(cv, r["fame"], title, u, maxw, r["me"], motif=bool(g.get("motif")))
    except Exception:
        log.warning("名人堂胶囊排字出错，按纯文字画", exc_info=True)
        return None


def _capsule(cv: _Cv, cap: dict, x: float, cys: list, lose: bool, clip: tuple | None = None) -> bool:
    """画胶囊和字；出错 → 撤掉这一枚（只回滚胶囊连外辉那一块，report_skin.bounds）并返回 False，调用方照旧画纯文字。"""
    from . import report_skin
    from PIL import ImageDraw
    k = cv.k
    x0, y0, x1, y1 = report_skin.bounds(cap, x, cys)
    box = (max(0, math.floor(x0 * k) - 1), max(0, math.floor(y0 * k) - 1), math.ceil(x1 * k) + 1, math.ceil(y1 * k) + 1)
    keep = cv.img.crop(box)
    try:
        report_skin.capsule(cv, cap, x, cys, lose, clip)
        cv.__dict__.setdefault("cap_boxes", []).append((x0, y0, x1, y1))      # 胶囊的框（量「遮住胶囊以后还剩什么结构」用）
        return True
    except Exception:
        log.warning("名人堂胶囊出错，按纯文字画", exc_info=True)
        cv.img.paste(keep, box[:2])
        cv.d = ImageDraw.Draw(cv.img)
        return False


# 页眉版式参数（皮肤在 ground 里声明 cv.head_layout = {...}，只填要改的键；不声明 = 默认卡，逐字节不变）。宗师刊头用，
# 不写死任何一个称号的坐标：
#   grow    刊头加高多少 u：页眉以下的全部内容（正文起点 body_y）整体下移；字标、信息条（除非 meta_by 另给）不动。
#           卡高超过上限时 charts 先撤掉加高重排（cv.no_grow = True、记一行日志），皮肤要画得出不加高的那一版。
#   grow_back 撤掉加高时退到多少 u（默认 0 = 整个撤掉；≤ grow）：宗师刊头本身就比默认高一截，撤掉的只是后加的那一段。
#           只在带结果字标的横版整卡上生效（本机小窗 mark=False 不加高）。
#   meta_by 信息条的基线中线 y（u；None = 和字标同基线）：宗师刊头把信息条挪到称号牌下面。
#   meta_xr 信息条右对齐的 x（u；None = 右页边减去 cv.meta_reserve）。
#   mark_dx / mark_dy  结果字标（「胜利」）整体平移多少 u；全队一句话跟着字标走（同基线、紧跟字标右边），信息条默认也跟着
#           字标的基线（meta_by 另给就不跟）。宗师刊头把字标挪进自己的黑底块里。
#   roast_xr 全队一句话的右边最远到哪（u；None = 不限）：超出就这张卡不画这一句（面板和替代文字里仍然有，同信息条让不出位置
#           时的规则）。宗师刊头的王座占着字标右边那一段，一句话不能压上去（审查 12-27 B2）。
#   [refresh 草案] roast_slot 全队一句话的固定位置 {"x0", "x1", "cy", "u", "u_min", "lh", "lines", "color", "weight"}（u）：
#           给了就不再贴在字标右边、也不再因为放不下而不画——先按 u 一行，放不下按 lines（≤ 2）折行，再放不下逐级缩到 u_min，
#           最后才截断（末尾 …）。排版结果用 roast_fit() 现算，皮肤在 ground 里调同一个函数给它垫布标，charts 画字时结果一致。
#   [refresh 草案] mark_scale 结果字标的放大倍数（≥ 1；舞台方向用）。
#   [refresh r3] roast_own 全队一句话由皮肤自己画在刊头以外（宗师：刊头下沿一条全宽布标），charts 的刊头不画这一句。
HEAD_LAYOUT = {"grow": 0.0, "grow_back": 0.0, "meta_by": None, "meta_xr": None, "mark_dx": 0.0, "mark_dy": 0.0, "roast_xr": None,
               "roast_slot": None, "mark_scale": 1.0, "roast_own": False}


def roast_fit(ty, roast: str, slot: dict) -> dict:
    """[refresh 草案] 全队一句话在固定位置里的排版：{"lines": [...], "u", "lh", "ws": [每行宽]}。一行放不下 → 两行，按宽度平衡、
    中文避头尾 / 不留孤字、标点处优先断（report_flag.text_fit_lines）；再放不下逐级缩到 u_min；最后才截断。"""
    from . import report_flag
    u0, umin = float(slot.get("u", 17)), float(slot.get("u_min", slot.get("u", 17)))
    maxw = float(slot["x1"]) - float(slot["x0"])
    nmax = int(slot.get("lines", 1) or 1)
    wt = int(slot.get("weight", 400))
    sizes = tuple(float(v) for v in range(int(u0), int(umin) - 1, -1)) or (u0,)
    lang = "zh" if any(ord(ch) > 0x2E80 for ch in roast) else "en"
    if nmax < 2:
        u = sizes[-1]
        for u in sizes:
            if ty.width(roast, u, weight=wt) <= maxw:
                break
        t = ty.fit(roast, u, maxw, weight=wt)
        return {"lines": [t], "u": u, "lh": slot.get("lh", u * 1.3), "ws": [ty.width(t, u, weight=wt)]}
    fit = report_flag.text_fit_lines(ty, roast, maxw, lang, sizes, wt)
    lh = float(slot.get("lh", u0 * 1.24)) * fit["u"] / u0
    return {"lines": fit["lines"], "u": fit["u"], "lh": lh, "ws": fit["ws"]}


def _head_layout(cv, mark: bool) -> dict:
    """这张卡页眉的版式参数（HEAD_LAYOUT + 皮肤声明的 cv.head_layout）。不认识的键报错（写错了不能悄悄按默认画）；
    no_grow → grow = grow_back；不带字标 → grow = 0。结果记回 cv.head_layout（皮肤在 frame 里按实际用的值画），
    cv.head_grow = 实际加高。"""
    got = getattr(cv, "head_layout", None) or {}
    bad = set(got) - set(HEAD_LAYOUT)
    if bad:
        raise KeyError(f"head_layout 不认识的键：{sorted(bad)}")
    lay = dict(HEAD_LAYOUT, **got)
    g = float(lay["grow"] or 0)
    if g < 0 or g != g:
        raise ValueError(f"head_layout grow 不能是 {g}")
    gb = float(lay["grow_back"] or 0)
    if gb < 0 or gb != gb or gb > g:                          # 撤回比不撤还高 = 写反了
        raise ValueError(f"head_layout grow_back 不能是 {gb}（grow = {g}）")
    lay["grow_back"] = gb
    for k_ in ("mark_dx", "mark_dy"):
        v = float(lay[k_] or 0)
        if v != v or abs(v) > 60:                             # 挪出页眉以外不是版式，是写错了
            raise ValueError(f"head_layout {k_} 不能是 {v}")
        lay[k_] = v
    ms = float(lay.get("mark_scale") or 1.0)
    if math.isnan(ms) or not 1.0 <= ms <= 2.0:
        raise ValueError(f"head_layout mark_scale 不能是 {ms}")
    lay["mark_scale"] = ms
    rs = lay.get("roast_slot")
    if rs is not None and not (isinstance(rs, dict) and {"x0", "x1", "cy"} <= set(rs) and rs["x1"] > rs["x0"]):
        raise ValueError(f"head_layout roast_slot 不对：{rs!r}")
    rx = lay["roast_xr"]
    if rx is not None:
        rx = float(rx)
        if rx != rx or not 0 < rx <= WIDE_W:
            raise ValueError(f"head_layout roast_xr 不能是 {rx}")
        lay["roast_xr"] = rx
    lay["grow"] = 0.0 if not mark else (gb if getattr(cv, "no_grow", False) else g)
    lay["grow_back"] = min(gb, lay["grow"])                   # 记回去的是实际用的值：同一张卡再读一遍结果不变
    cv.head_layout = lay
    cv.head_grow = lay["grow"]
    return lay


def _card_wide(rows, head, lang, curve, skin=None, dims: bool = False, team: bool = False, mark: bool = True,
               compact: bool = False, no_grow: bool = False):
    """横版整卡（v6 版式 B）：页眉横跨全宽 → 左栏排名（有短评的行三层）| 右栏领先曲线。无曲线（大乱斗 / 斗魂 / 没时间线）
    → 排名占满全宽。卡底没有任何评价带。
    皮肤可以在 ground 里声明页眉的版式参数 cv.head_layout（见 HEAD_LAYOUT；不声明 = 默认卡，逐字节不变）。
    no_grow：这张卡加高刊头会超过高度上限 → 按不加高的刊头重排（皮肤读 cv.no_grow，画不加高的那一版）。skin = 名人堂整卡皮肤（report_skin.Skin，None = 默认卡）；
    行上带 "fame" 的画名人堂胶囊（和 skin 无关：每枚胶囊跟那名玩家自己的称号走）。
    dims（报告反馈 1218 方案乙，Discord 整卡）：每人总评分条下面两列维度条；右栏 = 定高的领先曲线 + 本队雷达叠图
    （没有曲线 → 雷达 + 「各维本队最高」）；斗魂 = 我方小队行带维度条、不画雷达。team = 曲线栏写「本队」（不出现第一人称）。"""
    if getattr(skin, "layout", None) == "flag":                # [refresh r2 草案] 方向 D「拼旗」：另一套版式；不适用 / 出错 / 超高 →
        from . import report_flag                              # 原来的版式 + 原来的皮肤（skin.fallback()）
        got = report_flag.card(rows, head, lang, curve, skin, dims=dims, team=team, mark=mark)
        if got is not None:
            return got
        skin = _skin_fallback(skin)
        skin = skin if skin is not None else False
    w = S["wide"]
    d = dims_cfg(rows, head, lang) if dims else None
    tall_h = (d["max_h"] if d else w["max_h"]) + 120

    def canvas():
        c_ = _Cv(WIDE_W, tall_h, "surface3")
        c_.lang, c_.head, c_.team = lang, head, team
        c_.dims = bool(d)                                     # 皮肤据此判断是不是 Discord 维度条版（钻石画布只在这种卡上画）
        c_.has_mark = bool(mark)                              # 本机小窗不画结果字标（mark=False）：钻石画布也不画
        c_.row_slots = []
        c_.team_rows = rows                                   # 钻石画布：行底构造 / 行装饰在画某一行时要知道全队（谁是第一名、谁是搭档）
        c_.compact = compact                                  # 钻石主角行不加高的版式（加高会让这张卡超过高度上限时用）
        c_.no_grow = no_grow                                  # 刊头不加高（加高会让这张卡超过高度上限时用；皮肤据此画不加高的那一版）
        return c_
    cv = canvas()
    cv.skin_used = skin                                       # render_card：frame 用的就是这张卡实际铺底的那张皮肤
    ok = _skin_call("ground", cv, rows, head, skin=skin)
    if ok:
        try:
            _head_layout(cv, mark)                            # 皮肤声明的页眉版式写错了 = 这层皮肤不成立，同 ground 出错
        except (KeyError, ValueError, TypeError):
            log.warning("皮肤的页眉版式参数不对（%s），按退路重画", getattr(skin, "tid", skin), exc_info=True)
            ok = False
    if not ok:                                                # 画了一半的底纹整张扔掉（此时画布上还没有别的）
        fb = _skin_fallback(skin)
        if fb is not None:                                    # 钻石画布出错 → 同一称号的铂金画法整卡重来（整张按开关关着画）
            from . import report_diamond
            with report_diamond.suspended():
                return _card_wide(rows, head, lang, curve, skin=fb, dims=dims, team=team, mark=mark)
        cv = canvas()
        cv.skin_off = True                                    # 这张卡整张不带皮：render_card 不再调 frame
    lay = _head_layout(cv, mark)
    cap = None
    if any(r.get("fame") for r in rows):
        from . import report_skin
        cap = {"lose": report_skin.lost(head)}
    arena = head.get("profile") == "arena"
    ty, tx = cv.ty, _tx(lang, team)
    xl, xr = w["margin"]
    xs, sm, lg = w["xs"], w["sm"], w["lg"]
    # 页眉：字标（展示字 30u）+ 右侧一行信息条，与字标同基线
    hy = w["head_y"]
    xk = xl + lay["mark_dx"]                                           # 结果字标的左缘（皮肤可以挪字标，见 HEAD_LAYOUT）
    ink = REPORT_FONTS["ink"]
    if mark:
        lgm = lg * lay["mark_scale"]
        ww = _result_mark(cv, xl, hy + (lgm - lg) / 2, head, lang, lgm, (lay["mark_dx"], lay["mark_dy"]))
        by = hy + (lgm - lg) / 2 + lay["mark_dy"] + lgm * ink["display"] - xs * ink["num"]   # 信息条 / 全队一句话：与字标同基线
        gap_ = 12
    else:                                                              # 本机小窗（第 2 个 PR）：头条已经写了胜负 → 图里不画字标，
        ww, by, gap_ = 0, w["nomark"]["by"], 0                         # 页眉只剩一行信息条（一句话靠左），整张上移
    cv.mark_span = (xk, xk + ww)                                       # 皮肤的页眉接缝在字标下方断开
    lim = xk + ww + (20 if mark else 0)
    # 名人堂皮肤：织唛缝在信息条右边（ground 量好它占的宽 + 间距记在 cv.meta_reserve），信息条整体左移让出来；默认卡 = 0
    xm = lay["meta_xr"] if lay["meta_xr"] is not None else xr - getattr(cv, "meta_reserve", 0)
    by_meta = lay["meta_by"] if lay["meta_by"] is not None else by
    cv.meta_cy = by_meta
    parts = list(head.get("l1") or []) + list(head.get("l2") or [])
    roast = str(head.get("roast") or "")
    if roast and lay.get("roast_own"):                         # [refresh r3] 皮肤自己画（cv.roast 由皮肤记）
        roast = ""
    slot = lay.get("roast_slot")
    if roast and slot is not None:                              # [refresh 草案] 固定位置：一定画（折行 / 缩字 / 最后才截断）
        fit = roast_fit(ty, roast, slot)
        col = slot.get("color") or "text"
        col = cv.c(col) if isinstance(col, str) else tuple(col)
        n = len(fit["lines"])
        cy0 = slot["cy"] - (n - 1) * fit["lh"] / 2
        for i, ln in enumerate(fit["lines"]):
            cv.text(slot["x0"], cy0 + i * fit["lh"], ln, fit["u"], col, weight=int(slot.get("weight", 400)))
        cv.roast = True
        cv.roast_fit = dict(fit, cy0=cy0, x0=slot["x0"])
        roast = ""
    if roast and lay["roast_xr"] is not None and xk + ww + gap_ + ty.width(roast, xs) > lay["roast_xr"]:
        log.info("全队一句话超出皮肤给它留的位置（到 %.1fu），这张卡不画这一句（面板和替代文字里仍然有）", lay["roast_xr"])
        roast = ""
    if roast:
        # 全队一句话：紧跟在结果字标右边，一行、不截断（截了就不好笑了）。信息条给它让位：先去段位、再去队列名 / 斗魂的队数
        # 人数；让到只剩时长和人头比还放不下 → 这张卡不画这一句（面板和替代文字里仍然有）。
        wr = ty.width(roast, xs)
        need = xk + ww + gap_ + wr + 16
        keep = 1 if head.get("profile") == "arena" else 2
        ps = list(parts)
        while len(ps) > keep and xm - ty.width(" · ".join(ps), xs, "num") < need:
            ps.pop(1 if len(ps) > keep + 1 or head.get("profile") == "arena" else 0)
        if xm - ty.width(" · ".join(ps), xs, "num") >= need:
            parts = ps
            cv.text(xk + ww + gap_, by, roast, xs, cv.c("text2"))
            lim = need
            cv.roast = True
    meta = " · ".join(parts)
    while len(parts) > 1 and xm - ty.width(meta, xs, "num") < lim:      # 放不下：先去掉段位（第 2 项），再截断
        parts.pop(1)
        meta = " · ".join(parts)
    meta = ty.fit(meta, xs, xm - lim, "num", keep=6)
    cv.text(xm, by_meta, meta, xs, cv.c("muted"), "num", anchor="r")
    y0 = (w["body_y"] if mark else w["nomark"]["body_y"]) + lay["grow"]
    n_all = max((r.get("n_all") or 0) for r in rows) or 10
    c = curve_view(curve) if not arena else None
    extra = {"capsule": cap}
    bl = getattr(cv, "body_layout", None) or {}                 # [refresh 草案] 行间距加宽（行之间放分隔物）
    if bl.get("row_gap"):
        extra["gap_add"] = float(bl["row_gap"])
    if d:
        extra.update(dims=d, roles=ROLE_ABBR[lang], cap_gap=CAP_GAP_DIMS)
        if cap and team and mark and not arena:               # ③a 期：钻石胶囊母题 + 行装饰，只在 Discord 横版整卡（斗魂、本机小窗除外）
            extra.update(motif=True, deco=_row_plan(rows))
            if extra["deco"]:
                extra["hero"] = "compact" if compact else True
            cv.diamond_layers = bool(extra["deco"]) or getattr(cv, "diamond_layers", False)
    mine = [r for r in rows if r["mine"]]
    if arena:
        ar = w["arena"]
        rg = dict(_geo_wide(xl, xr, True), **extra)
        rg["three"] = dict(rg["three"], row=ar["row3"], y_cm=ar["y_cm"], y_seam=ar["y_seam"])
        # 薰衣草是「我」的颜色（本机行的「我」标记条同色），读起来是第一人称；Discord 图（team）改成中性银，
        # 只标「发送者所在的这一队」，不指人（PM 12-19）。
        rg["slot_bar"] = "silver" if team else "lavender"
        g = {"xs": xs, "sm": sm, "rift": rg, "other": "inline", "other_h": ar["other_h"], "gap": ar["gap"],
             "cell_gap": ar["cell_gap"], "pair_gap": ar["pair_gap"], "rank_cx": xl + 12, "cell_x": xl + 28, "cell_r": xr,
             "line_x": (xl, xr)}
        cut_ = int(head.get("win_cut") or 0)
        trial = _Cv(WIDE_W, 8, "surface3")                    # 先按单栏量高度；超过上限 → 其他队两队并排
        pair = math.ceil(_rows_arena(trial, rows, y0, g, lang, cut_, False, n_all) + 12) > (d["max_h"] if d else w["max_h"])
        ink_y = _rows_arena(cv, rows, y0, g, lang, cut_, pair, n_all)
    elif c:
        col_r, cl = w["rank_col"][1], w["curve_col"][0]
        ink_y = _rows_rift(cv, rows, y0, dict(_geo_wide(xl, col_r, False), **extra), lang, n_all)
        if d:                                                 # 维度条版：曲线定高（= 5 人全有短评时的排名栏），下面接雷达
            ybot = y0 + d["curve_h"]
        else:
            ybot = max(ink_y, y0 + 3 * (w["row"] + w["row_gap"]) - w["row_gap"])       # 人数少时曲线栏也至少三行高
            cv.line(w["seam_x"], y0, w["seam_x"], ybot, cv.a("white", S["line_a"]), 1)
        y_us = y0 + 27
        y_axis = ybot - 7
        y_them = y_axis - 19
        face_c = cv.face
        if (getattr(cv, "seg_face", None) or {}).get("curve"):   # [refresh 草案] 曲线这一段按皮肤的面色预混
            cv.face = tuple(cv.seg_face["curve"])
        with use_tint(seg_tint(cv, "curve")):
            if not _seg_title(cv, "curve", cl, y0 + 7, tx["curve_seam"], xs):
                cv.text(cl, y0 + 7, tx["curve_seam"], xs, cv.c("muted"), "num")
            _plot(cv, c, {"xs": xs, "sm": sm, "x_gut": cl + 26, "x0": cl + 32, "x_right": xr, "y_us": y_us, "y0": y_us + 17,
                          "y1": y_them - 17, "y_them": y_them, "y_axis": y_axis, "needle": w["needle"], "end_gap": 6, "tick": 6,
                          "lw": (2.4, 2), "short_ev": lang != "zh", "unit_x": None, "lane_gap": 6, "team": team}, lang)
        cv.face = face_c
        if d:
            rb = _team_radar(cv, mine, d["axes"], lang, cl, xr, ybot + d["radar_gap"])
            cv.col_ink = {"left": ink_y, "right": rb}         # 两栏各自的墨迹底（钻石画布的卡底构造挑空的那一栏放）
            ybot = max(ink_y, rb)
            cv.line(w["seam_x"], y0, w["seam_x"], ybot, cv.a("white", S["line_a"]), 1)
        ink_y = ybot
    elif d:                                                   # 维度条版、没有曲线（大乱斗）：右栏 = 雷达 + 各维本队最高
        col_r, cl = w["rank_col"][1], w["curve_col"][0]
        ink_y = _rows_rift(cv, rows, y0, dict(_geo_wide(xl, col_r, False), **extra), lang, n_all)
        yy = _team_radar(cv, mine, d["axes"], lang, cl, xr, y0 + 7)
        yy = _best_list(cv, mine, d["axes"], lang, cl, xr, yy + 30)
        cv.col_ink = {"left": ink_y, "right": yy, "right_est": True}     # right_est：右栏底是最后一行名单的中线 + 半个字号，不含降部
        ink_y = max(ink_y, yy)
        cv.line(w["seam_x"], y0, w["seam_x"], ink_y, cv.a("white", S["line_a"]), 1)
    else:
        ink_y = _rows_rift(cv, rows, y0, dict(_geo_wide(xl, xr, True), **extra), lang, n_all)
    h = math.ceil(ink_y + 12)
    lim_h = d["max_h"] if d else w["max_h"]
    if h > lim_h and lay["grow"] > lay["grow_back"] and not no_grow:
        # 皮肤的刊头加高把这张卡顶过了高度上限：先撤掉刊头加高重排（还超就再走下面主角行不加高的那一步）
        log.info("刊头加高 %.1fu 撤到 %.1fu：卡高 %d > 上限 %d（%s）", lay["grow"], lay["grow_back"], h, lim_h, getattr(skin, "tid", skin))
        return _card_wide(rows, head, lang, curve, skin=skin, dims=dims, team=team, mark=mark, compact=compact, no_grow=True)
    if h > lim_h and getattr(cv, "hero_grow", 0) and not compact:
        # 钻石主角行加高把这张卡顶过了高度上限：主角行改用不加高的版式重排（不能因为称号层丢短评 / 丢整张卡）
        return _card_wide(rows, head, lang, curve, skin=skin, dims=dims, team=team, mark=mark, compact=True, no_grow=no_grow)
    foot = getattr(cv, "foot", 0)                             # 钻石画布要在卡底多留的一截（远古之怒的下摆）：放得下才留
    if foot:
        if h + foot <= lim_h:
            h += math.ceil(foot)
        else:
            cv.foot = 0
    return cv, WIDE_W, h, 6


def _card_tall(rows, head, lang, curve, team: bool = False, dims: bool = False):
    """竖版整卡（设置 discord_card_layout = tall，手机优先）：页眉 → 排名（有短评的行三层）→ 领先曲线。
    dims（第 2 个 PR，Discord 竖版）：自家每行评分缝线下两列维度条（同横版规则）；曲线下面（没有曲线 → 排名下面）接本队
    雷达叠图 + 竖排图例；斗魂只给我方小队行加维度条、不画雷达，我方块竖条 team 时中性银。不换皮（竖版不走名人堂皮肤）。"""
    c_ = S["card"]
    d = dims_cfg(rows, head, lang, tall=True) if dims else None
    cv = _Cv(W, (d["max_h"] if d else c_["max_h"]) + 240, "surface3")
    cv.lang, cv.head, cv.team = lang, head, team
    cv.row_slots = []
    ty, tx = cv.ty, _tx(lang, team)
    xl, xr = c_["margin"]
    xs, sm, lg = S["xs"], S["sm"], S["lg"]
    lim = xl + _result_mark(cv, xl, 28, head, lang, lg) + 14
    l1, l2 = list(head.get("l1") or []), list(head.get("l2") or [])
    if len(l1) > 1 and head.get("profile") != "arena" and xr - ty.width(" · ".join(l1), xs, "num") < lim:
        l2.insert(0, l1.pop())                                # 段位挪到第 2 行最前
    lines = [" · ".join(x) for x in (l1, l2) if x]
    for s, cy in zip(lines, (18, 38) if len(lines) == 2 else (28,)):
        cv.text(xr, cy, ty.fit(s, xs, xr - lim, "num", keep=6), xs, cv.c("muted"), "num", anchor="r")
    y0 = c_["head_h"]
    roast = str(head.get("roast") or "")
    if roast and ty.width(roast, xs) <= xr - xl:              # 全队一句话：竖版页眉下面单独一行（字标右边是两行信息条）
        cv.text(xl, y0 + 3, roast, xs, cv.c("text2"))
        y0 += 20
        cv.roast = True
    arena = head.get("profile") == "arena"
    n_all = max((r.get("n_all") or 0) for r in rows) or 10
    rg = _geo_tall()
    if d:
        rg.update(dims=d, roles=ROLE_ABBR[lang])
    if arena:
        ag = _geo_arena_tall(rg)
        rg["slot_bar"] = "silver" if team else "lavender"
        ink_y = _rows_arena(cv, rows, y0, ag, lang, int(head.get("win_cut") or 0), False, n_all)
    else:
        ink_y = _rows_rift(cv, rows, y0, rg, lang, n_all)
    c = curve_view(curve) if not arena else None
    if c:
        sy = ink_y + c_["seam_gap"]
        _seam(cv, xl, xr, sy, tx["curve_seam"], xs)
        y_us, py0, py1 = sy + 26, sy + 50, sy + 154
        _plot(cv, c, {"xs": xs, "sm": sm, "x_gut": c_["gutter"][1], "x0": c_["content_x"], "x_right": xr, "y_us": y_us, "y0": py0,
                      "y1": py1, "y_them": py1 + 24, "y_axis": py1 + 50, "needle": c_["needle"], "end_gap": 8, "tick": 7,
                      "lw": (3, 2.4), "short_ev": False, "unit_x": 8, "team": team}, lang)
        ink_y = py1 + 59
    if d and not arena:
        mine = [r for r in rows if r["mine"]]
        if any(r["scored"] for r in mine):
            ink_y = _team_radar_tall(cv, mine, d["axes"], lang, xl, xr, ink_y + d["radar_gap"])
            cv.gif_tiers = SPIN["fallback_tall"]
    return cv, W, math.ceil(ink_y + 14), 5


def _no_comments(rows: list) -> list:
    return [dict(r, comment="") for r in rows]


def render_card(rows: list, head: dict | None, lang: str = "zh", curve: dict | None = None, layout: str = "wide",
                info: dict | None = None, comments: bool = True, motion: str = "", skin=None, dims: bool = False,
                me_mark: bool = True, mark: bool = True, theme: str | None = None, gif_budget: int | None = None) -> bytes | None:
    """整卡 card.png。rows = rank_rows_*（峡谷 / 大乱斗：自家；斗魂：全场；每行的 "comment" = 这名玩家的短评，空 = 两层行），
    head = head_from_*，curve = postgame.curve_of（None = 不画）。comments = False → 不画短评（首发的无短评卡 / 设置关）。
    info（可选的字典）里写回 {"w", "h", "layout", "comment_rows", "rev"}（规格 `card.*`；rev = "cm" 画了短评 / "base" 没有）。
    超过高度上限 → 去掉短评重画；仍超 → None（调用方走文字版）。
    motion = "gif" / "webp"（2.2.x）：另出一份同一张卡的动图（只有胜 / 负字标在扫光），写进 info["motion"]（出不来 = None；
    返回值仍是静态 PNG）。
    skin（名人堂整卡皮肤，report_skin.skin_for(rows)）：只换横版；None = 用模块级 SKIN（默认也是 None = 默认卡），False = 不换皮。
    dims（报告反馈 1218 方案乙）：每人维度条 + 右栏本队雷达叠图，高度上限 S["wide"]["dims"]["max_h"]；动图 = 字标扫光 +
    雷达轮换置顶，整张 ≤ MAX_BYTES（超了先减帧、再 ×2 导出），info["gif"] 写回实际用的帧数 / 一圈时长 / 倍率。
    me_mark = False（发到 Discord）：图里不出现第一人称——不画「我」布标、薰衣草标记条、格温蓝虚线评分条，曲线栏写「本队」。
    第 2 个 PR：dims 竖版也有（S["card"]["dims"]）；mark = False（本机小窗，头条已有胜负）→ 横版不画结果字标、页眉收成一行；
    theme（"gwen" 默认 / "ink" 墨白，见 REPORT_THEMES）→ 这张卡用该主题的色值画（只给本机小窗用）。
    gif_budget（③a 期）：动图的字节上限，默认 MAX_BYTES。线上不传；只用来量「上限放宽能换来什么」。
    钻石层的硬线（PM 12-19）：带钻石层的卡如果动图掉出默认档（或出不来），按「开关关着」再出一遍；那一遍的档更好 →
    整张卡用那一遍（info["diamond"] = "dropped"，记日志），所以一张在 main 上留在默认档的卡不会因为钻石层掉档。"""
    with _diamond_lock_guard():
        return _render_card(rows, head, lang, curve, layout, info, comments, motion, skin, dims, me_mark, mark, theme, gif_budget)


@contextlib.contextmanager
def _diamond_lock_guard():
    """render_card 的收尾：这张卡画宗师画布时拿的锁（report_diamond._PAINT_LOCK，同一时间只画一张）不论怎么出去都放开——
    正常在画完卡底时就放了；这里兜住中途出错、超高返回 None 这些到不了卡底的路。进来之前这条线程已经拿着（外层的
    render_card 还在画）→ 不动。包没导入 / 这条线程没拿着 → 什么都不调（开关关着时不碰 report_diamond 的函数）。"""
    name = __package__ + ".report_diamond"
    rd = sys.modules.get(name)
    held = rd is not None and getattr(getattr(rd, "_HELD", None), "tid", None) is not None
    try:
        yield
    finally:
        rd = sys.modules.get(name)
        if not held and rd is not None and getattr(getattr(rd, "_HELD", None), "tid", None) is not None:
            rd.paint_release()


def _render_card(rows: list, head: dict | None, lang: str = "zh", curve: dict | None = None, layout: str = "wide",
                 info: dict | None = None, comments: bool = True, motion: str = "", skin=None, dims: bool = False,
                 me_mark: bool = True, mark: bool = True, theme: str | None = None, gif_budget: int | None = None) -> bytes | None:
    """render_card 的本体（render_card 在外面套上宗师画布锁的收尾）。"""
    if not theme and skin and getattr(skin, "theme", None) and _THEME.get() != skin.theme:
        theme = skin.theme                                     # [refresh r4] 版式皮肤自带色板（report_flag.PALETTES）→ 整张卡套用
    if theme:
        with use_theme(theme):
            return render_card(rows, head, lang, curve, layout, info, comments, motion, skin, dims, me_mark, mark,
                               gif_budget=gif_budget)
    asked = (rows, head)
    try:
        import PIL  # noqa: F401
    except ImportError:
        return None
    rows = list(rows or [])
    if not rows or not head:
        return None
    lang = _lang(lang)
    wide = layout != "tall"
    dims = bool(dims)
    if not me_mark:
        rows = [dict(r, me=False) for r in rows]
    max_h = (S["wide"] if wide else S["card"])["dims"]["max_h"] if dims else (S["wide"]["max_h"] if wide else S["card"]["max_h"])
    team = not me_mark
    fn = functools.partial(_card_wide, skin=skin, dims=dims, team=team, mark=mark) if wide else \
        functools.partial(_card_tall, team=team, dims=dims)
    if not comments:                                           # 不带短评的卡也不带全队那一句（同一个开关、同一批到）
        rows = _no_comments(rows)
        head = dict(head, roast="")
    try:
        cv, w, h, cut = fn(rows, head, lang, curve)
        if h > max_h and getattr(cv, "roast", False):         # 竖版多出来的那一行：先去掉全队一句话
            head = dict(head, roast="")
            cv, w, h, cut = fn(rows, head, lang, curve)
        if h > max_h and wide and getattr(cv, "canvas_broken", False):
            # 称号画布在这张卡上不成立（宗师刊头撤回、主角行也不加高了还是超高）：先按退一级的画法重排，不因为称号层丢短评
            # 或丢整张卡（测试 12-27 Bug 2）。退下来的那一张整张按开关关着画（同下面 frame 出错的退路）
            nxt = _skin_fallback(getattr(cv, "skin_used", skin))
            with _layers_off(cv):
                cv, w, h, cut = _card_wide(rows, head, lang, curve, skin=nxt if nxt is not None else False, dims=dims,
                                           team=team, mark=mark)
        if h > max_h and cv.cm_rows:
            log.info("整卡 %du 超过上限 %du，去掉短评重画", h, max_h)
            rows = _no_comments(rows)
            cv, w, h, cut = fn(rows, head, lang, curve)
        if h > max_h:
            log.info("整卡 %du 超过上限 %du", h, max_h)
            return None
    except Exception:
        log.warning("整卡渲染出错", exc_info=True)
        return None
    if info is not None:
        info.update({"w": w, "h": h, "layout": "wide" if wide else "tall", "comment_rows": cv.cm_rows,
                     "rev": "cm" if cv.cm_rows else "base", "roast": bool(getattr(cv, "roast", False))})
    while wide and not getattr(cv, "skin_off", False):
        used = getattr(cv, "skin_used", skin)
        # 主角行没画成（cv.canvas_broken，出错的那一处已记日志）：不再调 frame（它只会再抛一次），直接退一级重画
        if not getattr(cv, "canvas_broken", False) and _skin_call("frame", cv, w, h, cut, skin=used):
            break
        nxt = _skin_fallback(used)                             # 钻石画布出错 → 铂金画法重画；铂金也出错 → 不带皮重画
        try:
            with _layers_off(cv):                              # 画坏了的那张带钻石层 → 重画的这一张整张按开关关着（= main）
                cv, w, h, cut = _card_wide(rows, head, lang, curve, skin=nxt if nxt is not None else False, dims=dims,
                                           team=team, mark=mark)
        except Exception:
            log.warning("整卡渲染出错", exc_info=True)
            return None
        if nxt is None:
            break
    if getattr(cv, "diamond_layers", False):                   # 钻石层：瞬间 / 行内小动效收成 cv.sig，落在哪个状态写回 info
        _diamond_finish(cv, w, h, info)
    if not (motion and info is not None):
        out = _framed(cv, w, h, getattr(cv, "clip_cut", cut))
        _diamond_release(cv)
        return out
    # 有动图：静态 PNG 的编码放在旁边线程，和动图编码同时做（出卡提速；两份结果都和顺序做逐字节相同）
    png_of = _framed(cv, w, h, getattr(cv, "clip_cut", cut), defer=True)
    info["motion"] = None
    mov, gi = None, None
    layered = getattr(cv, "diamond_layers", False)
    plain_got: list = []

    def plain_of():                                            # 同一张卡不带称号层出一遍（硬线用；最多出一次）
        if not plain_got:
            plain_got.append(_without_diamond(asked, lang, curve, layout, comments, skin, dims, me_mark, mark, gif_budget))
        return plain_got[0]
    if getattr(cv, "out", None) is not None:
        try:
            if motion == "gif":
                if layered:
                    mov, gi = _motion_gif(cv, gif_budget or MAX_BYTES, plain=plain_of)
                else:                                          # 不带称号层的卡：调用的样子和 main 一字不差（别处的测试替换它）
                    mov, gi = _motion_gif(cv, gif_budget or MAX_BYTES)
            else:
                mov = _motion(cv, motion)
        except Exception:
            log.warning("整卡动图渲染出错，只发静态图", exc_info=True)
        finally:
            radar_cache_prune()                               # 出卡结束：清掉过期的雷达状态，并排好空闲时的清理
    png = png_of()
    _diamond_release(cv)
    if png and motion == "gif" and layered and (mov is None or (gi or {}).get("plan", 0) > 0):
        plain = plain_of()
        if plain and plain[1].get("motion") is not None and (mov is None or plain[1]["gif"]["plan"] < gi["plan"]):
            log.info("钻石层把动图挤出了默认档（第 %s 档），这张卡按不带钻石层出图（第 %d 档）",
                     gi["plan"] if mov is not None else "∞", plain[1]["gif"]["plan"])
            info.clear()
            info.update(plain[1], diamond="dropped")
            return plain[0]
    if png:                                                    # 静态图出不来（超上限）→ 动图也不要（和原来一样）
        info["motion"] = mov
        if motion == "gif":
            info["gif"] = gi
    return png


def _diamond_release(cv) -> None:
    """带钻石层 / 铂金基座的画布出完图：拆掉画布上捕获了它自己的闭包（瞬间、行内小动效），不用等循环垃圾回收。"""
    if getattr(cv, "diamond_layers", False) or getattr(cv, "row_fx", None) or getattr(cv, "sig", None) is not None:
        try:
            from . import report_diamond
            report_diamond.release(cv)
        except Exception:
            log.debug("钻石层释放出错", exc_info=True)


def _diamond_finish(cv, w: float, h: float, info: dict | None) -> None:
    try:
        from . import report_diamond
        report_diamond.finish(cv, w, h)
        if info is not None and getattr(cv, "dstate", None):
            info["diamond_state"] = cv.dstate["state"]
            info["diamond_notes"] = list(cv.dstate["notes"])
    except Exception:
        log.warning("钻石层收尾出错：这张卡不播标志性瞬间", exc_info=True)
        cv.sig = None


def _without_diamond(asked: tuple, lang, curve, layout, comments, skin, dims, me_mark, mark, gif_budget):
    """同一张卡按「钻石层的开关关着」再出一遍（= main 的画法）→ (png, info)；出不来 → None。"""
    try:
        from . import report_diamond
        info: dict = {}
        with report_diamond.suspended():
            png = render_card(asked[0], asked[1], lang, curve, layout, info, comments, "gif", skin, dims, me_mark, mark,
                              gif_budget=gif_budget)
        return (png, info) if png else None
    except Exception:
        log.warning("不带钻石层重出这张卡出错，保留带钻石层的那一张", exc_info=True)
        return None


def _framed(cv: _Cv, w: float, h: float, cut: float = 6, colors: int = 0, defer: bool = False):
    """裁到实际高度，画整卡同款外框（内侧 1u 明线 + 右上角单角剪口），导出。"""
    from PIL import ImageDraw
    cv.img = cv.img.crop((0, 0, cv.img.size[0], round(h * cv.k)))
    cv.h = h
    cv.d = ImageDraw.Draw(cv.img)
    pts = [(2, 2), (w - cut - 1, 2), (w - 2, cut + 1), (w - 2, h - 2), (2, h - 2)]
    top = getattr(cv, "line_blend", 0)                         # 皮肤卡：页眉这一段（y < top）的明线真半透明，不压成一道藏青线
    under = cv.img.crop((0, 0, cv.img.width, math.ceil(top * cv.k))) if top else None
    if getattr(cv, "frame_line_off", False):                    # 钻石画布：材质外框自带内细线，默认这道明线不画
        under = None
    else:
        cv.poly(pts, outline=cv.a("white", S["line_a"]), w=1)
    if under is not None:
        from PIL import Image
        ov = Image.new("RGBA", under.size, (0, 0, 0, 0))
        ImageDraw.Draw(ov).line([(x * cv.k, y * cv.k) for x, y in pts + pts[:1]], fill=(255, 255, 255, round(255 * S["line_a"])),
                                width=max(1, round(cv.k)), joint="curve")
        under.alpha_composite(ov)
        cv.img.paste(under, (0, 0))
    clip = getattr(cv, "clip_poly", None)                      # [refresh 草案] 皮肤给的外轮廓（折角 / 剪口）；没有 = 默认单角剪口
    return cv.png(clip=clip or [(0, 0), (w - cut, 0), (w, cut), (w, h), (0, h)], colors=colors, defer=defer)


def card_alt(rows: list, head: dict | None, lang: str = "zh", curve: dict | None = None, by_ai: bool = False,
             comments: bool = True) -> str:
    """整卡的替代文字（≤ 1000；读屏读它）：结果 · 模式 · 时长；每人 名次 名字 称号 评分「短评原文」；曲线终点。
    有短评时，第一个人前面写一次来源（"短评（AI 生成）："/ 模板出的写"短评："）——可见文字里没有这个标签。
    超长 → 从最后一个人起去掉短评。"""
    lang = _lang(lang)
    tx = TEXT[lang]
    head = head or {}
    arena = head.get("profile") == "arena"
    first = " · ".join([_result_word(head, lang)] + list(head.get("l1") or []) + ([] if arena else list(head.get("l2") or [])))
    if comments and head.get("roast"):                         # 全队一句话：紧跟在结果后面，和卡上的位置一样
        first += ("。" if lang == "zh" else ". ") + str(head["roast"]).rstrip("。. ")
    shown = [r for r in list_order(rows, arena) if not arena or r["mine"]]
    cms = [str(r.get("comment") or "").strip() if comments and r["scored"] else "" for r in shown]
    c = curve_view(curve) if not arena else None
    tail = ""
    if c:
        peak = max(range(len(c["lead"])), key=lambda i: abs(c["lead"][i]))
        tail = tx["curve_alt"].format(f=_signed(c["lead"][-1]), m=_signed(c["lead"][peak]), t=int(c["ts"][peak]))

    def build() -> str:
        ps = []
        for r, cm in zip(shown, cms):
            base = " ".join(x for x in (str(r["rank"]) if r["scored"] else "–", str(r["name"]).split("#")[0],
                                        r["title"] if r["scored"] else tx["unscored"], _sc(r["total"]) if r["scored"] else "") if x)
            ps.append(base + (tx["cm_q"].format(s=cm) if cm else ""))
        people = ("；" if lang == "zh" else "; ").join(ps)
        if any(cms):
            people = tx["cm_alt_ai" if by_ai else "cm_alt"] + people
        out = [first, people, tail]
        return ("。" if lang == "zh" else ". ").join(x.rstrip("。. ") if i < len(out) - 1 else x for i, x in enumerate(out) if x)

    s = build()
    i = len(cms) - 1
    while len(s) > 1000 and i >= 0:
        cms[i] = ""
        i -= 1
        s = build()
    return s if len(s) <= 1000 else s[:999] + "…"


# ---------------------------------------------------------------- 分图：排名
def _split_head(cv: _Cv, head: dict | None, lang: str, hh: float) -> None:
    head = head or {}
    if not head.get("result"):
        return
    ty = cv.ty
    lim = 10 + _result_mark(cv, 10, hh / 2 - 1, head, lang, S["lg"]) + 14
    l1, l2 = list(head.get("l1") or []), list(head.get("l2") or [])
    if head.get("profile") != "arena" and len(l1) > 1 and 390 - ty.width(" · ".join(l1), S["xs"], "num") < lim:
        l2.insert(0, l1.pop())
    lines = [" · ".join(x) for x in (l1, l2) if x]
    for s, cy in zip(lines, (12, 32) if len(lines) == 2 else (hh / 2,)):
        cv.text(390, cy, ty.fit(s, S["xs"], 390 - lim, "num", keep=6), S["xs"], cv.c("muted"), "num", anchor="r")


def render_rank(rows: list, lang: str = "zh", n_all: int = 10, scope: str = "mine", head: dict | None = None) -> bytes | None:
    """分图 rank.png（embed 降级 / 整卡失败兜底 / App）：每行一块布。"""
    try:
        import PIL  # noqa: F401
    except ImportError:
        return None
    rows = list(rows or [])
    if not rows:
        return None
    lang = _lang(lang)
    if (head or {}).get("profile") == "arena" and scope != "mine_only":
        return render_arena(rows, lang, head)
    n = len(rows)
    hh = S["head_h"]
    h = hh + n * S["row_h"] + (n - 1) * S["row_gap"] + 4
    cv = _Cv(W, h)
    _split_head(cv, head, lang, hh)
    _rows_rift(cv, rows, hh, _geo_split(), lang, n_all, scope)
    return cv.png()


def render_arena(rows: list, lang: str = "zh", head: dict | None = None) -> bytes | None:
    """斗魂分图：一行一队。"""
    try:
        import PIL  # noqa: F401
    except ImportError:
        return None
    rows = list(rows or [])
    if not rows:
        return None
    lang = _lang(lang)
    head = head or {}
    hh = S["arena_head_h"]
    n_all = max((r.get("n_all") or 0) for r in rows) or len(rows)
    g = _geo_arena_tall(dict(_geo_split(), cloth=None, gap=S["card"]["row_gap"]))
    args = (_no_comments(rows), hh, g, lang, int(head.get("win_cut") or 0), False, n_all)
    h = math.ceil(_rows_arena(_Cv(W, 8), *args) + 10)      # 先量高度
    cv = _Cv(W, h)
    _split_head(cv, head, lang, hh)
    _rows_arena(cv, *args)
    return cv.png()


def render_curve(curve: dict | None, lang: str = "zh", lane_end: float | None = None, me_mark: bool = True) -> bytes | None:
    """分图 curve.png：curve = postgame.curve_of（round 1 的旧记录也认）。少于 2 个点 → None。me_mark = False → 写「本队」。"""
    try:
        import PIL  # noqa: F401
    except ImportError:
        return None
    c = curve_view(curve)
    if not c:
        return None
    lang = _lang(lang)
    tx = _tx(lang, not me_mark)
    h = S["curve_h"]
    cv = _Cv(W, h)
    w0 = cv.text(10, 16, tx["curve"], S["sm"], cv.c("text"), weight=500)
    cv.text(10 + w0 + 10, 17, tx["curve_note"], S["xs"], cv.c("muted"), "num")
    _plot(cv, c, {"xs": S["xs"], "sm": S["sm"], "x_gut": 44, "x0": S["plot_x"], "x_right": 392, "y_us": S["lane_us_y"],
                  "y0": S["plot_y"][0], "y1": S["plot_y"][1], "y_them": S["lane_them_y"], "y_axis": S["axis_y"], "needle": 1.4,
                  "end_gap": 8, "tick": 7, "lw": (3, 2.4), "short_ev": False, "unit_x": 8, "team": not me_mark}, lang)
    return cv.png()


# ---------------------------------------------------------------- 单人雷达卡 / 维度对比
def _is_han(ch: str) -> bool:
    return "\u4e00" <= ch <= "\u9fff" or "\u3040" <= ch <= "\u30ff" or "\uac00" <= ch <= "\ud7a3"


def name_lines(ty: _Type, name: str, u: float, maxw: float) -> list:
    """对比图列头的名字：放得下 → [一行]；放不下 → 两行。纯中文两行尽量等长（不留孤字）；带拉丁字母的先在空格、
    大小写交界、中英交界处断，否则按宽度断；两行仍放不下才在第 2 行末尾加 …。"""
    name = str(name or "").strip() or "?"
    if ty.width(name, u) <= maxw:
        return [name]
    fits = lambda t: ty.width(t, u) <= maxw                                             # noqa: E731
    if all(_is_han(c) for c in name):
        k = (len(name) + 1) // 2
        while k > 1 and not fits(name[:k]):
            k -= 1
        return [name[:k], ty.fit(name[k:], u, maxw, keep=1)]
    cuts = [i for i in range(1, len(name)) if name[i - 1] == " " or (name[i].isupper() and name[i - 1].islower())
            or (_is_han(name[i]) != _is_han(name[i - 1]) and name[i] != " " and name[i - 1] != " ")
            or (name[i].isdigit() != name[i - 1].isdigit() and name[i - 1] != " ")]
    good = [i for i in cuts if fits(name[:i].rstrip())]
    if good:
        k = max(good)
    else:
        k = len(name) - 1
        while k > 1 and not fits(name[:k]):
            k -= 1
    return [name[:k].rstrip(), ty.fit(name[k:].lstrip(), u, maxw, keep=1)]


def team_tops(rows: list, axes: list) -> dict:
    """{轴: 队内该维最高的内部分}（并列最高全部算；没有可比的值 → 不在字典里）。rows = 同一队（斗魂 = 两人）。"""
    out = {}
    for ax in axes:
        vals = [v for r in rows for v in [_dim(r, ax)] if v is not None]
        if vals:
            out[ax] = max(vals)
    return out


def _dim(r: dict, ax: str):
    """(内部分 | None)：个人级 n/a（未计分 / 这一维读不到 / 分数不是有限数）→ None。"""
    v = r["six"].get(ax)
    if not r["scored"] or v is None or (r["ranks"] and not r["ranks"].get(ax, 1)):
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None                     # NaN / ±inf = 读不到（雷达不画顶点、维度条写「–」、不参加金色）


def render_radar_card(row: dict, team: list, axes: list, lang: str = "zh") -> bytes | None:
    """单人雷达卡 radar-<i>.png（下拉框打开）：卡头（队内名次、名字、称号 · 英雄 · 分路、评分、全场名次）+ 雷达。
    半径 = (评分 − 3) / 13；全场该维第 1 → 数值金色；队内该维最高（并列都算）→ 数值下一条银色短横。team = 同队的行。"""
    try:
        import PIL  # noqa: F401
    except ImportError:
        return None
    axes = [a for a in axes or [] if a]
    if not row or len(axes) < 3:
        return None
    lang = _lang(lang)
    tx = TEXT[lang]
    R_ = S["radar"]
    h = R_["h"]
    cv = _Cv(W, h)
    face = cv.cloth(4, 4, 396, h - 4)
    cv.face = face
    ty = cv.ty
    xs, sm, md = S["xs"], S["sm"], S["md"]
    text, text2, muted, gold, faint = cv.c("text"), cv.c("text2"), cv.c("muted"), cv.c("gold"), cv.c("faint")
    first = row["scored"] and row["rank"] == 1
    if row["me"]:
        cv.rect(4, 4, 7, 52, cv.c("lavender"))
    cv.text(20, 28, str(row["rank"]) if row["scored"] else "–", md, gold if first else text2, "num", 600, "m")
    pcol = cv.c(row.get("color") or "p1")
    if row["scored"]:                                         # 身份色条：名次右侧 3u
        cv.rect(33, 10, 33 + S["id_strip"], 50, pcol)
    field = f"#{row['trank']}/{row['n_all']}" if row["scored"] and row["trank"] else ""
    score = _sc(row["total"]) if row["scored"] else "–"
    name, alt = ty.name(row["name"], row["champion"], lang)
    tag_w = ty.width(tx["me"], xs) + 14 if row["me"] else 0
    nm = ty.fit(name, sm, 386 - ty.width(score, md, "num", 600) - 14 - 42 - tag_w, weight=REPORT_FONTS["name_weight"])
    w = cv.text(42, 19, nm, sm, muted if alt else (cv.c("gwen_hi") if row["me"] else text), weight=REPORT_FONTS["name_weight"])
    if row["me"]:
        _me_tag(cv, 42 + w + 6, 19, tx["me"], xs, 21, face)
    role = ROLE_SHORT[lang].get(row["role"], "")
    sub = "".join(" · " + x for x in (row["champion"], role) if x)
    title = row["title"] if row["scored"] else tx["unscored"]
    room = 386 - (ty.width(field, xs, "num") + 10 if field else 0) - 42
    title = ty.fit(title, xs, max(40, room - ty.width(sub, xs)), keep=2) if title else ""
    wt = cv.text(42, 41, title, xs, text2) if title else 0
    sub = sub if title else sub.lstrip(" ·")
    cv.text(42 + wt, 41, ty.fit(sub, xs, room - wt, keep=2), xs, muted)
    cv.text(386, 19, score, md, gold if first else text, "num", 600, "r")
    if field:
        cv.text(386, 41, field, xs, muted, "num", anchor="r")
    cv.line(12, 56, 388, 56, cv.a("white", S["line_a"]), 1)
    n = len(axes)
    cx, cy, R = R_["cx"], R_["cy"], R_["r"]
    ang = [-math.pi / 2 + i * 2 * math.pi / n for i in range(n)]
    for ring in (0.25, 0.5, 0.75, 1):
        cv.poly([(cx + R * ring * math.cos(a), cy + R * ring * math.sin(a)) for a in ang], outline=faint, w=1)
    for a in ang:
        cv.line(cx, cy, cx + R * math.cos(a), cy + R * math.sin(a), faint, 0.6)
    col = pcol                                                # 多边形 = 这名玩家的身份色（"我"靠标记条 + 布标，不靠颜色）
    vals = [_dim(row, ax) for ax in axes]
    rad = [0.0 if v is None else max(0.0, min(1.0, (_disp(v) - 3.0) / 13.0)) for v in vals]
    pts = [(cx + R * r_ * math.cos(a), cy + R * r_ * math.sin(a)) for r_, a in zip(rad, ang)]
    if row["scored"]:
        cv.glaze(pts, col, 0.16)
        for i in range(n):
            j = (i + 1) % n
            if vals[i] is None or vals[j] is None:           # 个人级 n/a：粉笔点线跨过
                cv.line(pts[i][0], pts[i][1], pts[j][0], pts[j][1], cv.c("chalk"), 1, dash=(1.2, 3))
            else:
                cv.line(pts[i][0], pts[i][1], pts[j][0], pts[j][1], col, 2)
        for (px, py), v in zip(pts, vals):
            if v is not None:
                cv.dot(px, py, 2.0, col)
    tops = team_tops(team or [row], axes)
    for i, (a, ax) in enumerate(zip(ang, axes)):
        c, s = math.cos(a), math.sin(a)
        lx, ly = cx + (R + R_["label"]) * c, cy + (R + R_["label"]) * s
        anc = "m" if abs(c) < 0.3 else ("l" if c > 0 else "r")
        ly += -6 if s < -0.9 else (6 if s > 0.9 else 0)
        lab = AXIS_SHORT[lang].get(ax, ax)
        v = vals[i]
        val = "–" if v is None else _sc(v)
        wl, wv = ty.width(lab + " ", xs), ty.width(val, xs, "num", 600)
        x0 = lx if anc == "l" else (lx - wl - wv if anc == "r" else lx - (wl + wv) / 2)
        x0 = min(max(x0, 12), 388 - wl - wv)
        cv.text(x0, ly, lab, xs, muted)
        golden = v is not None and (row["ranks"] or {}).get(ax) == 1
        cv.text(x0 + wl, ly, val, xs, muted if v is None else (gold if golden else text), "num", 600)
        if v is not None and ax in tops and v >= tops[ax] - 1e-9:
            cv.line(x0 + wl, ly + 11, x0 + wl + wv, ly + 11, cv.c("silver"), 2)
    cv.text(388, 284, tx["underline"], xs, muted, anchor="r")
    return cv.png(colors=128)                                # 调色板 PNG（约 1/3 大小，看不出差别）：斗魂 18 张也不撑爆整包


def render_matrix(rows: list, axes: list, lang: str = "zh", head: dict | None = None, other: list | None = None) -> bytes | None:
    """维度对比 matrix.png。峡谷 / 大乱斗：列 = 自家按队内名次（≤ 5 列 × 66u）。斗魂（other = 对手队的人，v6.1 每队人数
    按数据）：我方 k 列 | 对手 k 列（数据区 x 60–390，组间 16u + 一条竖线，列宽 = 314 / 2k；k ≥ 4 时对手只放评分最高
    的 3 人），下划线只画我方。队内该维最高（并列都算）= 加粗 + 银色短横；
    全场该维第 1 = 金色；n/a = –。"""
    try:
        import PIL  # noqa: F401
    except ImportError:
        return None
    rows = list(rows or [])[:5]
    axes = [a for a in axes or [] if a]
    if not rows or not axes:
        return None
    if isinstance(head, str):                                # 旧签名 render_matrix(rows, axes, lang, note)
        head = None
    lang = _lang(lang)
    tx = TEXT[lang]
    other = list(other or [])
    arena = bool(other)
    hh, rh = S["mx_head_h"], S["mx_row_h"]
    # 列头名字：列宽 − 8u 内放得下就一行，放不下两行（v6.2 §3.3.3）；有任何一列两行 → 列头区加高 16u
    probe = _Type(SCALE * SS)
    n_cols = (2 * max(len(rows[:4]), min(len(other), 3 if len(other) > 3 and len(rows) >= 4 else len(other)), 1)) if arena else len(rows)
    cw_name = ((390 - S["mx_col_x"] - S["mx_group_gap"]) / n_cols if arena else S["mx_col_w"]) - 8
    shown = rows[:4] + other if arena else rows
    heads, head_u = {}, {}
    for r in shown:
        nm = probe.name(r["name"], r["champion"], lang)[0]
        # 只超出一点点的短名字（"Player7"）：缩一两号放一行，不为最后一个字符换行；再长才分两行
        u1 = next((u for u in (S["xs"], S["xs"] - 1, S["xs"] - 2) if probe.width(str(nm or "").strip() or "?", u) <= cw_name), None)
        heads[id(r)] = [str(nm or "").strip() or "?"] if u1 else name_lines(probe, nm, S["xs"], cw_name)
        head_u[id(r)] = u1 or S["xs"]
    two = any(len(v) > 1 for v in heads.values())
    hh += 16 if two else 0
    h = math.ceil(hh + len(axes) * rh + 8)
    cv = _Cv(W, h)
    face = cv.cloth(6, 4, 394, h - 4)
    cv.face = face
    ty = cv.ty
    xs, sm = S["xs"], S["sm"]
    text, text2, muted, gold = cv.c("text"), cv.c("text2"), cv.c("muted"), cv.c("gold")
    line = cv.a("white", S["line_a"])
    cols = []                                                # (行, 列中心 x, 列宽, 画下划线?)
    if arena:
        rows = rows[:4]
        if len(other) > 3 and len(rows) >= 4:
            other = sorted(other, key=lambda r: -r["total"])[:3]
        k = max(len(rows), len(other), 1)
        gg = S["mx_group_gap"]
        x0m = S["mx_col_x"]
        cw = (390 - x0m - gg) / (2 * k)
        x0o = x0m + k * cw + gg
        for j, r in enumerate(rows):
            cols.append((r, x0m + j * cw + cw / 2, cw, True))
        for j, r in enumerate(other[:k]):
            cols.append((r, x0o + j * cw + cw / 2, cw, False))
        cv.line(x0o - gg / 2, 10, x0o - gg / 2, h - 10, cv.a("white", S["line_strong_a"]), 1)
        mp = next((r["place"] for r in rows if r["place"]), 0)
        op = next((r["place"] for r in other if r["place"]), 0)
        for x0, x1, tpl, n in ((x0m, x0o - gg, tx["mx_mine"] if mp else tx["mx_us"], mp), (x0o, 390, tx["mx_place"], op)):
            lab = tpl.format(n=n) if n else tpl.replace("{n}", "?")
            wl = ty.width(lab, xs, "num")
            px = (x0 + x1) / 2 - wl / 2
            if n == 1 and "1" in lab:                        # 第 1 名的数字金色
                a, b = lab.split("1", 1)
                px += cv.text(px, 20, a, xs, text2, "num")
                px += cv.text(px, 20, "1", xs, gold, "num")
                cv.text(px, 20, b, xs, text2, "num")
            else:
                cv.text(px, 20, lab, xs, text2, "num")
    else:
        cw = S["mx_col_w"]
        for j, r in enumerate(rows):
            cols.append((r, S["mx_col_x"] + j * cw + cw / 2, cw, True))
    under_of = {id(r): u for r, _cx, _cw, u in cols}
    for r, cx, cw, _u in cols:
        if not arena:
            cv.text(cx, 20, str(r["rank"]) if r["scored"] else "–", sm, gold if r["scored"] and r["rank"] == 1 else text2, "num", 600, "m")
        lines = heads.get(id(r)) or name_lines(ty, ty.name(r["name"], r["champion"], lang)[0], xs, cw - 8)
        ncol = cv.c("gwen_hi") if r["me"] else muted
        xs1 = head_u.get(id(r), xs)
        if not two:
            cv.text(cx, 40, lines[0], xs1, ncol, anchor="m")
        elif len(lines) == 1:
            cv.text(cx, 47, lines[0], xs1, ncol, anchor="m")
        else:
            cv.text(cx, 38, lines[0], xs, ncol, anchor="m")
            cv.text(cx, 56, lines[1], xs, ncol, anchor="m")
        if r["me"]:                                           # 我：名字左侧薰衣草竖条
            wn = max(ty.width(ln, xs1) for ln in lines)
            y0n, y1n = (31, 49) if not two else ((38, 56) if len(lines) == 1 else (29, 65))
            cv.rect(max(S["mx_col_x"] - 6, cx - wn / 2 - 7), y0n, max(S["mx_col_x"] - 6, cx - wn / 2 - 7) + 3, y1n, cv.c("lavender"))
        if r.get("color") and r["scored"]:                    # 身份色条 40 × 3u（斗魂对手队 = 虚线）
            bw = min(20, cw / 2 - 3)
            if under_of.get(id(r), True):
                cv.rect(cx - bw, hh - 5, cx + bw, hh - 2, cv.c(r["color"]))
            else:
                cv.line(cx - bw, hh - 3.5, cx + bw, hh - 3.5, cv.c(r["color"]), 3, dash=(5, 3))
    tops = team_tops(rows, axes)
    for i, ax in enumerate(axes):
        y = hh + i * rh
        cv.line(12, y, 388, y, line, 1)
        cv.text(14, y + 14.5, AXIS_SHORT[lang].get(ax, ax), xs, muted)
        for r, cx, cw, under in cols:
            v = _dim(r, ax)
            vx = cx + 14
            if v is None:
                cv.text(vx, y + 13, "–", sm, muted, "num", anchor="r")
                continue
            top = under and ax in tops and v >= tops[ax] - 1e-9
            golden = (r["ranks"] or {}).get(ax) == 1
            wv = cv.text(vx, y + 13, _sc(v), sm, gold if golden else (text if top else text2), "num", 600 if top else 400, "r")
            if top:
                cv.line(vx - wv, y + 25, vx, y + 25, cv.c("silver"), 2)
    return cv.png()


def best_lines(rows: list, axes: list, lang: str = "zh", all_rows: list | None = None, esc=None) -> tuple[str, str]:
    """("各维最高（自家）：输出 名字 13.6 · …", "全场最高：…")——维度对比回执 / Webhook 剧透里的两行小字。"""
    lang = _lang(lang)
    zh = lang == "zh"

    def one(rs, mark_foe):
        bits = []
        for ax in axes:
            cand = [(v, r) for r in rs for v in [_dim(r, ax)] if v is not None]
            if not cand:
                continue
            v, r = max(cand, key=lambda x: x[0])
            nm = esc(r["name"]) if esc else str(r["name"]).split("#")[0]
            foe = (("（敌）" if zh else " (opp)") if mark_foe and not r["mine"] else "")
            bits.append(f"{AXIS_SHORT[lang].get(ax, ax)} {nm}{foe} {_sc(v)}")
        return " · ".join(bits)
    mine = one(rows, False)
    field = one(all_rows, True) if all_rows else ""
    return ((("各维最高（自家）：" if zh else "Best on team: ") + mine) if mine else "",
            (("全场最高：" if zh else "Best in game: ") + field) if field else "")


# ---------------------------------------------------------------- 每人走势 trends.png（ui-spec v6.2 §3.7）
def _dash_path(cv: _Cv, pts: list, col, w: float, dash: tuple) -> None:
    """沿折线画连续的平针虚线（虚线相位跨线段延续，不在每个顶点重新起针）。"""
    on, off = dash
    period, pos = on + off, 0.0
    for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
        ln = math.hypot(xb - xa, yb - ya)
        if ln <= 0:
            continue
        ux, uy = (xb - xa) / ln, (yb - ya) / ln
        t = 0.0
        while t < ln - 1e-9:
            ph = (pos + t) % period
            if ph < on - 1e-6:
                e = min(ln, t + on - ph)
                cv.line(xa + ux * t, ya + uy * t, xa + ux * e, ya + uy * e, col, w)
                t = e + 1e-6
            else:
                t = min(ln, t + max(1e-6, period - ph))
        pos += ln


def spread_labels(ys: list, h: float, lo: float, hi: float) -> list:
    """直接标注防重叠（ui-spec v6.3 §3.7，写死的算法）：ys = 已按显示顺序排好的期望 y。z_i = y_i − i·h → 保序回归（PAVA，
    单调不减）→ 夹到 [lo, hi − (n−1)·h] → y_i = z_i + i·h。相邻间距 ≥ h、顺序不变、总位移平方和最小、确定性。"""
    n = len(ys)
    if not n:
        return []
    blocks: list = []                                        # [均值, 个数]
    for i, y in enumerate(ys):
        blocks.append([float(y) - i * h, 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            v2, n2 = blocks.pop()
            v1, n1 = blocks.pop()
            blocks.append([(v1 * n1 + v2 * n2) / (n1 + n2), n1 + n2])
    z = [v for v, k in blocks for _ in range(k)]
    top = max(lo, hi - (n - 1) * h)
    return [min(max(v, lo), top) + i * h for i, v in enumerate(z)]


def trend_step(lo: float, hi: float) -> float:
    """纵轴步长：{0.5, 1, 2, 3} 里第一个使刻度数 ≤ 6 的。"""
    for st in (0.5, 1.0, 2.0, 3.0):
        if math.floor(hi / st + 1e-9) - math.ceil(lo / st - 1e-9) + 1 <= 6:
            return st
    return 3.0


def trend_view(curve: dict | None, rows: list, lang: str = "zh", team: bool = False) -> dict | None:
    """走势图的数据（ui-spec v6.3 §3.7）：一张图、一个坐标系、最多 12 条可选的线。rows = 全场的行（`rank_rows_*(…, "all")`；
    只给自家的行 → 没有敌方个人线）。返回
    {"ts", "lo", "hi", "events", "lines": [线…（下拉 / 开关的顺序：我方平均 → 我方按名次 → 敌方平均 → 敌方按名次）], "default": [slot…]}；
    线 = {"slot", "cls": us / them / avg, "side": us / them, "ys" | None（挂机 / 未计分）, "color", "me", "name", "alt_name",
          "final"（终点分，None = 没有）, "gold", "row", "order"（图例顺序：终点分高 → 低；同分 我方在前 → 个人在平均前 → 名次）}。
    纵轴范围按**全部**线算（和显示哪几条无关）。没有每人曲线 → None。team = 平均线写「本队平均」（发到 Discord，记在 "team"）。"""
    if not curve or not curve.get("players") or not curve.get("minutes"):
        return None
    lang = _lang(lang)
    tx = _tx(lang, team)
    ts = [float(t) for t in curve["minutes"]]
    by = curve["players"]
    if len(ts) < 2:
        return None
    lines: list = []
    for side in ("us", "them"):
        rs = [r for r in rows if bool(r["mine"]) == (side == "us")][:5]
        if not rs:
            continue
        mine_ys = []
        for r, slot in zip(rs, _pal.slots(rs, side)):
            ys = by.get(r.get("key") or "")
            ys = [float(v) for v in ys] if r["scored"] and ys and len(ys) == len(ts) else None
            if ys:
                mine_ys.append(ys)
            lines.append({"slot": slot, "cls": side, "side": side, "ys": ys, "color": r.get("color") or "p1", "me": bool(r["me"]),
                          "name": str(r["name"]).split("#")[0], "final": _disp(r["total"]) if r["scored"] else None,
                          "gold": side == "us" and r["scored"] and r["rank"] == 1, "row": r})
        avg = ((curve.get("avg") or {}).get(side)) if isinstance(curve.get("avg"), dict) else None
        if not (avg and len(avg) == len(ts)) and mine_ys:      # 旧记录没有存平均线：按这一队有曲线的人现算
            avg = [round(sum(c[i] for c in mine_ys) / len(mine_ys), 2) for i in range(len(ts))]
        if avg and mine_ys:
            at = next(i for i, ln in enumerate(lines) if ln["side"] == side)
            lines.insert(at, {"slot": f"avg:{side}", "cls": "avg", "side": side, "ys": [float(v) for v in avg], "color": "pavg",
                              "me": False, "name": tx["avg_us" if side == "us" else "avg_them"], "final": round(float(avg[-1]), 1),
                              "gold": False, "row": None})
    if not any(ln["ys"] for ln in lines if ln["cls"] != "avg"):
        return None
    yr = curve.get("y_range")
    if not yr or len(yr) != 2:
        from . import postgame
        yr = postgame.trend_range([ln["ys"] for ln in lines if ln["ys"]])
    for i, ln in enumerate(lines):
        ln["i"] = i
    key = lambda ln: (ln["final"] is None, -(ln["final"] or 0), ln["side"] != "us", ln["cls"] == "avg", ln["i"])      # noqa: E731
    for o, ln in enumerate(sorted(lines, key=key)):
        ln["order"] = o
    evs = [{"t": float(e["t"]), "kind": e["kind"], "mine": bool(e.get("mine"))} for e in curve.get("events") or []
           if isinstance(e, dict) and e.get("kind") in EV_KINDS and ts[0] * 60 <= (e.get("t") or 0) <= ts[-1] * 60 + 30]
    default = [ln["slot"] for ln in lines if ln["side"] == "us" or ln["cls"] == "avg"]
    return {"ts": ts, "lines": lines, "lo": float(yr[0]), "hi": float(yr[1]), "events": evs, "default": default, "team": team}


def _premul(img, size):
    """画布上的内容本身就是预乘的（不透明墨迹按覆盖率混到透明黑上）→ 按预乘缩小，返回预乘 RGBA 字节。"""
    from PIL import Image
    return Image.frombuffer("RGBa", img.size, img.tobytes()).resize(size, Image.LANCZOS).tobytes()


def _clear(cv: _Cv) -> _Cv:
    from PIL import Image, ImageDraw
    cv.img = Image.new("RGBA", cv.img.size, (0, 0, 0, 0))
    cv.d = ImageDraw.Draw(cv.img)
    return cv


def trend_layers(rows: list, curve: dict | None, lang: str = "zh", me_mark: bool = True) -> dict | None:
    """走势图拆成层（导出像素 = u × 3，全部预乘 RGBA）：底图（标题、事件、网格、刻度）+ 每条线一层 + 每条线的图例行 +
    线型说明三块。`trend_compose` 按所选的线把层叠起来——软件里和中转（relay/src/index.js `composeTrend`）是同一套做法，
    所以 Discord 里任选几条线重画出来的图和软件画的一样，而且不需要软件在线。
    {"w", "h", "base": bytes, "lines": [{slot, cls, z, order, ex, ey, col, me, x, y, w, h, d, lw, lh, ld}], "key": [{cls, w, h, d}],
     "geo": {…}, "view": trend_view, "lanes": 事件标签锚法（测试用）}
    me_mark = False（发到 Discord）：没有「我」布标 / 薰衣草条 / 加粗线，「我方」写「本队」。"""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    lang = _lang(lang)
    rows = list(rows or []) if me_mark else [dict(r, me=False) for r in rows or []]
    v = trend_view(curve, rows, lang, team=not me_mark)
    if not v:
        return None
    T, w = S["trends"], S["wide"]
    tx = _tx(lang, not me_mark)
    xs = w["xs"]
    K = SCALE
    Wd, Hd = T["w"], T["h"]
    x0, x1, y0, y1 = T["plot"]
    ts, lo, hi = v["ts"], v["lo"], v["hi"]
    X = lambda t: x0 + (x1 - x0) * (min(max(t, ts[0]), ts[-1]) - ts[0]) / max(1e-6, ts[-1] - ts[0])      # noqa: E731
    Y = lambda val: y0 + (y1 - y0) * (1 - (max(lo, min(hi, val)) - lo) / max(1e-6, hi - lo))               # noqa: E731
    # ---- 底图
    cv = _Cv(Wd, Hd, "surface3")
    ty = cv.ty
    text2, muted, faint = cv.c("text2"), cv.c("muted"), cv.c("faint")
    cv.text(w["margin"][0], 12, tx["trends_title"], xs, muted)
    cv.text(x0 - 6, T["lanes"][0], tx["us"], xs, text2, anchor="r")
    cv.text(x0 - 6, T["lanes"][1], tx["them"], xs, muted, anchor="r")
    lanes = []
    for mine, ly, col in ((True, T["lanes"][0], text2), (False, T["lanes"][1], muted)):
        evs = sorted((X(e["t"] / 60), tx["ev"][e["kind"]]) for e in v["events"] if e["mine"] == mine)
        for x, _lab in evs:
            cv.line(x, y0 - 5, x, y1, faint, 1, dash=None if mine else (2, 2.5))
        for gr in place_lane(ty, evs, x0, w["margin"][1], xs, 8):
            cv.text(gr["lx"], ly, gr["lab"], xs, col)
            lanes.append({"mine": mine, "lab": gr["lab"], "lx": gr["lx"], "w": gr["w"], "anchor": gr["anchor"], "x": gr["x"], "xl": gr["xl"]})
    step = trend_step(lo, hi)
    ticks = []
    tv = math.ceil(lo / step - 1e-9) * step
    while tv <= hi + 1e-9:
        ticks.append(round(tv, 2))
        cv.line(x0, Y(tv), x1, Y(tv), faint, 0.6)
        cv.text(x0 - 6, Y(tv), f"{tv:.1f}", xs, muted, "num", anchor="r")
        tv += step
    ya = T["axis_y"]
    mstep = 10 if ts[-1] > 45 else 5
    for m in range(int(math.ceil(ts[0] / mstep) * mstep), int(ts[-1]) + 1, mstep):
        cv.text(X(m), ya, str(m), xs, muted, "num", anchor="m")
    cv.text(x1 + 6, ya, tx["min"], xs, muted)
    cv.poly([(2, 2), (Wd - 7, 2), (Wd - 2, 7), (Wd - 2, Hd - 2), (2, Hd - 2)], outline=cv.a("white", S["line_a"]), w=1)
    mask = Image.new("L", cv.img.size, 0)
    ImageDraw.Draw(mask).polygon([(x * cv.k, y * cv.k) for x, y in [(0, 0), (Wd - 6, 0), (Wd, 6), (Wd, Hd), (0, Hd)]], fill=255)
    cv.img.putalpha(mask)
    size = (Wd * K, Hd * K)
    base = cv.img.resize(size, Image.LANCZOS).convert("RGBa").tobytes()
    # ---- 线型说明（只列图里出现的类别；三块各自一层，由合成器右对齐排）
    key = []
    for cls, lab in (("us", tx["us"]), ("them", tx["them"]), ("avg", tx["key_avg"])):
        kw = math.ceil(16 + 6 + ty.width(lab, xs)) + 1
        c = _clear(_Cv(kw, 16, "surface3"))
        if cls == "us":
            c.line(0, 8, 16, 8, c.c("silver"), 1.8)
        elif cls == "them":
            c.line(0, 8, 16, 8, c.c("silver"), 1.6, dash=(5, 3))
        else:
            c.line(0, 8, 16, 8, c.c("pavg"), 3.6)
        c.text(22, 8, lab, xs, muted)
        key.append({"cls": cls, "w": kw * K, "h": 16 * K, "d": _premul(c.img, (kw * K, 16 * K))})
    # ---- 每条线一层（裁到绘图区周围）+ 图例行
    G = T["legend"]
    cx0, cy0, cx1, cy1 = x0 - 4, y0 - 6, x1 + 12, y1 + 6
    lw_u, lh_u = w["margin"][1] - G["row_x"], 16
    mid_v = (lo + hi) / 2
    zrank = {"avg": 0, "them": 1, "us": 2}
    out_lines = []
    for ln in v["lines"]:
        col = cv.c(ln["color"])
        c = _clear(_Cv(cx1 - cx0, cy1 - cy0, "surface3"))
        ox, oy = cx0, cy0
        ys = ln["ys"]
        if ys:
            pts = [(X(t) - ox, Y(val) - oy) for t, val in zip(ts, ys)]
            wd = T["width"]["avg" if ln["cls"] == "avg" else "me" if ln["me"] else ln["cls"]]
            if ln["cls"] == "avg" and ln["side"] == "them":
                _dash_path(c, pts, col, wd, T["dash"]["avg"])
            elif ln["cls"] == "them":
                _dash_path(c, pts, col, wd, T["dash"]["them"])
            else:
                for (xa, ya_), (xb, yb) in zip(pts, pts[1:]):
                    c.line(xa, ya_, xb, yb, col, wd)
                    c.dot(xb, yb, wd / 2, col)
            ex, ey = pts[-1][0] + ox, pts[-1][1] + oy
            if ln["cls"] == "us":
                c.dot(ex - ox, ey - oy, 3.2 if ln["me"] else 2.6, col)
            elif ln["cls"] == "them":
                c.rect(ex - ox - 2.8, ey - oy - 2.8, ex - ox + 2.8, ey - oy + 2.8, col)
                c.rect(ex - ox - 1.4, ey - oy - 1.4, ex - ox + 1.4, ey - oy + 1.4, c.face)
        else:                                                 # 挂机 / 未计分：粉笔点线，不画端点
            col = cv.c("chalk")
            ex, ey = x1, Y(mid_v)
            c.line(x0 - ox, ey - oy, x1 - ox, ey - oy, col, 1.2, dash=(1.2, 3))
        lead = _mix(col, 0.85, cv.face)
        c.line(ex + 4 - ox, ey - oy, ex + 9 - ox, ey - oy, lead, 1)        # 引线的水平起笔（之后的折线由合成器按标签位置画）
        sw, sh = round((cx1 - cx0) * K), round((cy1 - cy0) * K)
        # 图例行：[薰衣草条] 标记 名字 [我] 终点分
        r = _clear(_Cv(lw_u, lh_u, "surface3"))
        rx = G["row_x"]
        my = lh_u / 2
        if ln["me"]:
            r.rect(G["me_bar"] - rx, 1, G["me_bar"] + 3 - rx, lh_u - 1, r.c("lavender"))
        mx = G["mark_x"] - rx
        if ln["cls"] == "avg":
            if ln["side"] == "us":
                r.line(mx - 7, my, mx + 7, my, col, 3.6)
            else:
                r.line(mx - 7, my, mx - 1, my, col, 3.6)
                r.line(mx + 2, my, mx + 7, my, col, 3.6)
        elif not ys:
            r.line(mx - 5, my, mx + 5, my, col, 1.2, dash=(1.2, 3))
        elif ln["cls"] == "us":
            r.dot(mx, my, 3.4, col)
        else:
            r.rect(mx - 3.1, my - 3.1, mx + 3.1, my + 3.1, col)
            r.rect(mx - 1.7, my - 1.7, mx + 1.7, my + 1.7, r.face)
        sc = "–" if ln["final"] is None else f"{ln['final']:.1f}"
        wsc = r.ty.width(sc, xs, "num", 600)
        r.text(lw_u, my, sc, xs, r.c("gold") if ln["gold"] else (r.c("muted") if ln["final"] is None else
                                                                 r.c("text") if ln["cls"] == "us" else text2), "num", 600, "r")
        row = ln["row"]
        name, alt = (ln["name"], False) if row is None else r.ty.name(row["name"], row["champion"], lang)
        ln["alt_name"] = name
        nx = G["name_x"] - rx
        tag_w = r.ty.width(tx["me"], xs) + 8 + 5 if ln["me"] else 0
        us = ln["cls"] == "us"
        nm = r.ty.fit(name, xs, lw_u - wsc - 7 - nx - tag_w, weight=500 if us else 400)
        wn = r.text(nx, my, nm, xs, muted if alt else (r.c("gwen_hi") if ln["me"] else r.c("text") if us else text2), weight=500 if us else 400)
        if ln["me"]:
            _me_tag(r, nx + wn + 5, my, tx["me"], xs, 15, r.face)
        out_lines.append({"slot": ln["slot"], "cls": ln["cls"], "side": ln["side"], "z": zrank[ln["cls"]] + (1 if ln["me"] else 0) + (0 if ys else -1),
                          "order": ln["order"], "ex": round((ex + 9) * K, 2), "ey": round(ey * K, 2), "col": list(lead), "me": ln["me"],
                          "x": round(cx0 * K), "y": round(cy0 * K), "w": sw, "h": sh, "d": _premul(c.img, (sw, sh)),
                          "lw": round(lw_u * K), "lh": lh_u * K, "ld": _premul(r.img, (round(lw_u * K), lh_u * K))})
    geo = {"key_r": w["margin"][1] * K, "key_y": (12 - 8) * K, "key_gap": 10 * K, "row_x": G["row_x"] * K,
           "lead_x": G["lead_x"] * K, "lead_me_x": (G["me_bar"] - 2) * K, "lh": G["lh"] * K, "top": G["top"] * K, "bottom": G["bottom"] * K,
           "lead_w": 1 * K}
    return {"w": Wd * K, "h": Hd * K, "base": base, "lines": out_lines, "key": key, "geo": geo, "view": v, "lanes": lanes,
            "ticks": ticks}


def aa_segment(buf: bytearray, bw: int, bh: int, xa: float, ya: float, xb: float, yb: float, wd: float, col) -> None:
    """在预乘 RGBA 缓冲上画一条抗锯齿线段（覆盖率 = clamp(半宽 + 0.5 − 到线段的距离)）。和中转里的 `aaSegment` 是同一个公式。"""
    hw = wd / 2
    X0, X1 = max(0, math.floor(min(xa, xb) - hw - 1)), min(bw - 1, math.ceil(max(xa, xb) + hw + 1))
    Y0, Y1 = max(0, math.floor(min(ya, yb) - hw - 1)), min(bh - 1, math.ceil(max(ya, yb) + hw + 1))
    dx, dy = xb - xa, yb - ya
    L2 = dx * dx + dy * dy
    for py in range(Y0, Y1 + 1):
        for px in range(X0, X1 + 1):
            cx, cy = px + 0.5, py + 0.5
            t = 0.0 if L2 <= 0 else max(0.0, min(1.0, ((cx - xa) * dx + (cy - ya) * dy) / L2))
            d = math.hypot(cx - (xa + t * dx), cy - (ya + t * dy))
            a = max(0.0, min(1.0, hw + 0.5 - d))
            if a <= 0:
                continue
            o = (py * bw + px) * 4
            for k in range(3):
                buf[o + k] = min(255, round(col[k] * a + buf[o + k] * (1 - a)))
            buf[o + 3] = min(255, round(255 * a + buf[o + 3] * (1 - a)))


def trend_plan(L: dict, show) -> dict:
    """按所选的线算出合成步骤（中转里是同一套算术）：{"key": [(块, x)], "lines": [线…按层次], "legend": [(线, 标签中心 y)]}。"""
    g = L["geo"]
    pick = {s for s in (show if show is not None else L["view"]["default"])}
    lines = [ln for ln in L["lines"] if ln["slot"] in pick]
    classes = {ln["side"] for ln in lines} | {"avg" for ln in lines if ln["cls"] == "avg"}     # 虚线的敌方平均也算"敌方"线型
    key, x = [], g["key_r"]
    for kb in reversed([k for k in L["key"] if k["cls"] in classes]):
        x -= kb["w"]
        key.insert(0, (kb, x))
        x -= g["key_gap"]
    leg = sorted(lines, key=lambda ln: ln["order"])
    ys = spread_labels([ln["ey"] for ln in leg], g["lh"], g["top"], g["bottom"])
    return {"key": key, "lines": sorted(lines, key=lambda ln: (ln["z"], -ln["order"])), "legend": list(zip(leg, ys))}


def trend_compose(L: dict, show=None, info: dict | None = None):
    """把层叠成一张图（PIL RGBA）。show = 要显示的 slot（None = 默认视图：我方每人 + 两条队伍平均）。"""
    from PIL import Image
    g = L["geo"]
    plan = trend_plan(L, show)
    img = Image.frombuffer("RGBa", (L["w"], L["h"]), L["base"]).convert("RGBA")
    put = lambda d, w, h, x, y: img.alpha_composite(Image.frombuffer("RGBa", (w, h), bytes(d)).convert("RGBA"), (int(x), int(y)))   # noqa: E731
    for kb, x in plan["key"]:
        put(kb["d"], kb["w"], kb["h"], x, g["key_y"])
    for ln in plan["lines"]:
        put(ln["d"], ln["w"], ln["h"], ln["x"], ln["y"])
    for ln, y in plan["legend"]:
        xe = g["lead_me_x"] if ln["me"] else g["lead_x"]
        bx, by = int(ln["ex"]) - 3, int(min(ln["ey"], y)) - 4
        bw, bh = int(xe - bx) + 4, int(abs(y - ln["ey"])) + 9
        buf = bytearray(bw * bh * 4)
        aa_segment(buf, bw, bh, ln["ex"] - bx, ln["ey"] - by, xe - bx, y - by, g["lead_w"], ln["col"])
        put(buf, bw, bh, bx, by)
        put(ln["ld"], ln["lw"], ln["lh"], g["row_x"], math.floor(y - ln["lh"] / 2 + 0.5))
    if info is not None:
        info.update({"w": L["w"] // SCALE, "h": L["h"] // SCALE, "lanes": L["lanes"], "y_range": [L["view"]["lo"], L["view"]["hi"]],
                     "ticks": L["ticks"], "shown": [ln["slot"] for ln in plan["lines"]],
                     "legend": [{"slot": ln["slot"], "y": y / SCALE, "ey": ln["ey"] / SCALE} for ln, y in plan["legend"]]})
    return img


def render_trends(rows: list, curve: dict | None, lang: str = "zh", info: dict | None = None, show=None,
                  layers: dict | None = None) -> bytes | None:
    """走势图 trends.png（ui-spec v6.3 §3.7）：**一张图、一个坐标系**。我方每人实线 + 实心圆、敌方每人虚线 + 空心方、两条粗的
    灰色队伍平均线；颜色 = 玩家色板（同分路敌我同色）；"我" = 更粗的线 + 图例里的布标和薰衣草条。右侧直接标注（名字 + 终点分，
    按终点分排，`spread_labels` 防重叠）。show = 要画的线（slot 列表；None = 默认视图 = 我方每人 + 两条平均）；纵轴按全部线算，
    所以换一组线刻度不变。rows = 全场的行；curve = postgame.curve_of。没有每人曲线 → None。"""
    try:
        from PIL import Image
    except ImportError:
        return None
    L = layers or trend_layers(rows, curve, lang)
    if not L:
        return None
    img = trend_compose(L, show, info)
    buf = io.BytesIO()
    img.quantize(S["trends"]["colors"], method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save(buf, "PNG", optimize=True)
    data = buf.getvalue()
    return data if len(data) <= MAX_BYTES else None


def trend_pack(L: dict) -> dict:
    """交给中转的走势图层包（JSON 可序列化）：像素 = zlib 压过的预乘 RGBA，再 base64。中转按所选的线合成 PNG（不需要软件在线）。"""
    import base64
    import zlib
    z = lambda b: base64.b64encode(zlib.compress(bytes(b), 6)).decode()          # noqa: E731
    return {"v": 1, "w": L["w"], "h": L["h"], "geo": L["geo"], "base": z(L["base"]),
            "key": [{"cls": k["cls"], "w": k["w"], "h": k["h"], "d": z(k["d"])} for k in L["key"]],
            "lines": [{**{k: ln[k] for k in ("slot", "cls", "side", "z", "order", "ex", "ey", "col", "me", "x", "y", "w", "h", "lw", "lh")},
                       "d": z(ln["d"]), "ld": z(ln["ld"])} for ln in L["lines"]],
            "default": list(L["view"]["default"])}


def trend_options(view: dict, lang: str = "zh", show=None) -> list:
    """走势下拉的 12 个选项（ui-spec §2.2）：[{"value": slot, "label", "description", "default"}]，顺序 = 我方平均 → 我方按名次 →
    敌方平均 → 敌方按名次。说明里写色名和线型，让人能按颜色在图里找到线。"""
    lang = _lang(lang)
    tx = _tx(lang, bool(view.get("team")))
    zh = lang == "zh"
    pick = set(view["default"] if show is None else show)
    out = []
    for ln in view["lines"]:
        cn = _pal.NAMES[lang][ln["color"]]
        fin = "–" if ln["final"] is None else f"{ln['final']:.1f}"
        solid = ln["side"] == "us"
        if ln["cls"] == "avg":
            label = ln["name"]
            desc = (f"粗{'实' if solid else '虚'}线 · {cn} · 终点 {fin}" if zh else f"thick {'solid' if solid else 'dashed'} line · {cn} · ends at {fin}")
        else:
            r = ln["row"]
            nm = ln["name"]
            if ln["cls"] == "us":
                rk = str(r["rank"]) if r["scored"] and r["rank"] else "–"
                label = f"{rk} · {nm}" + ((f"（{tx['me']}）" if zh else f" ({tx['me']})") if ln["me"] else "")
            else:
                label = (f"敌 · {nm}" if zh else f"Opp · {nm}")
            style = (f"{cn}色{'实' if solid else '虚'}线" if zh else f"{cn}, {'solid' if solid else 'dashed'}")
            bits = [tx["us"] if solid else tx["them"], ROLE_SHORT[lang].get(r["role"], ""), r["champion"], fin, style]
            desc = " · ".join(b for b in bits if b)
        out.append({"value": ln["slot"], "label": label[:100], "description": desc[:100], "default": ln["slot"] in pick})
    return out


def trends_alt(rows: list, curve: dict | None, lang: str = "zh", show=None, me_mark: bool = True) -> str:
    """走势图的替代文字（≤ 1000）：只写图里画了的线，每条「名字 起点 → 终点，最高（分钟）」。"""
    lang = _lang(lang)
    tx = _tx(lang, not me_mark)
    rows = list(rows or []) if me_mark else [dict(r, me=False) for r in rows or []]
    v = trend_view(curve, rows, lang, team=not me_mark)
    if not v:
        return ""
    zh = lang == "zh"
    pick = set(v["default"] if show is None else show)
    bits = []
    for ln in v["lines"]:
        ys = ln["ys"]
        if ln["slot"] not in pick or not ys:
            continue
        nm = ln["name"] + ((f"（{tx['me']}）" if zh else f" ({tx['me']})") if ln["me"] else "")
        if ln["cls"] == "them":
            nm = (f"敌方 {nm}" if zh else f"Opp {nm}")
        s = f"{nm} {ys[0]:.1f} → {ys[-1]:.1f}"
        if ln["cls"] != "avg":
            i_hi = max(range(len(ys)), key=lambda i: ys[i])
            s += ("，" if zh else ", ") + tx["tr_high"].format(v=f"{ys[i_hi]:.1f}", t=round(v["ts"][i_hi]))
        bits.append(s)
    return (tx["trends_alt"] + ("；" if zh else "; ").join(bits) + ("。" if zh and bits else ""))[:1000]


# ---------------------------------------------------------------- 维度明细 subdims-<i>-<p>.png（ui-spec v6.2 §3.3.5）
def subdims_pages(dims: list) -> list:
    """把维度分成页和栏：[{"pitch", "cols": [[维度…], [维度…]], "h"}]。每页 ≤ max_h、页数最少；维度不跨栏不跨页，
    按轴顺序先左栏后右栏；栏的切点取两栏高度差最小处；多页时各页小项数尽量相等；行距取放得下的最大值。"""
    D = S["subdims"]
    dims = [d for d in dims or [] if d.get("subs")]
    if not dims:
        return []

    def col_h(ds: list, p: float) -> float:
        return sum(D["title"] + len(d["subs"]) * p for d in ds) + D["gap"] * max(0, len(ds) - 1)

    def page(ds: list):
        for p in D["pitch"]:
            best = None
            for k in range(1, len(ds) + 1) if len(ds) > 1 else (1,):
                a, b = ds[:k], ds[k:]
                hh = max(col_h(a, p), col_h(b, p))
                if best is None or (abs(col_h(a, p) - col_h(b, p)), hh) < best[0]:
                    best = ((abs(col_h(a, p) - col_h(b, p)), hh), [a, b], hh)
            total = math.ceil(D["head"] + best[2] + D["gap"])
            if total <= D["max_h"]:
                return {"pitch": p, "cols": best[1], "h": total}
        return None

    for n_pages in range(1, len(dims) + 1):
        if n_pages == 1:
            splits = [[dims]]
        else:                                               # 连续切成 n 页：各页小项数尽量相等
            import itertools
            splits = []
            for cuts in itertools.combinations(range(1, len(dims)), n_pages - 1):
                parts = [dims[a:b] for a, b in zip((0,) + cuts, cuts + (len(dims),))]
                splits.append(parts)
            splits.sort(key=lambda parts: max(sum(len(d["subs"]) for d in pt) for pt in parts)
                        - min(sum(len(d["subs"]) for d in pt) for pt in parts))
        for parts in splits:
            pages = [page(pt) for pt in parts]
            if all(pages):
                return pages
    return []


def render_subdims(row: dict, dims: list, lang: str = "zh", info: dict | None = None) -> list:
    """维度明细：这名玩家每个大维度一块（维度名 + 维度分），下面每个小项一行「名称 · 原始值 · 短缝线 · 小项分」。
    row = rank_rows_* 的一行，dims = score8.dims_detail（规格 `players[].dims`）。返回 [PNG…]（峡谷两页，其余一页）；
    画不出来 → []（调用方走文字兜底）。不标金色、不画下划线、不写任何评分口径。info 里写回 {"pages": [{"w","h","pitch"}], "overflow"}。"""
    try:
        import PIL  # noqa: F401
    except ImportError:
        return []
    lang = _lang(lang)
    pages = subdims_pages(dims)
    if not row or not pages:
        return []
    D, w = S["subdims"], S["wide"]
    tx = TEXT[lang]
    xs, sm, md = w["xs"], w["sm"], w["md"]
    out, meta, overflow = [], [], []
    for pi, pg in enumerate(pages):
        cv = _Cv(D["w"], pg["h"] + 4, "surface3")
        ty = cv.ty
        text, text2, muted, gold = cv.c("text"), cv.c("text2"), cv.c("muted"), cv.c("gold")
        line, strong = cv.a("white", S["line_a"]), cv.a("white", S["line_strong_a"])
        first = bool(row["scored"] and row.get("rank") == 1)
        if row["me"]:
            cv.rect(3, 3, 6, D["head"] - 4, cv.c("lavender"))
        # rank = None：不是一局里的名次（/最近对战 的多局均值），不画名次栏，名字顶到左边
        nx = 14 if row.get("rank") is None else 34
        if row.get("rank") is not None:
            cv.text(20, 15, str(row["rank"]) if row["scored"] and row["rank"] else "–", md, gold if first else text2, "num", 600, "m")
        page_lab = tx["subdims"] + (f" {pi + 1} / {len(pages)}" if len(pages) > 1 else "")
        wl = cv.text(536, 15, page_lab, xs, muted, "num", anchor="r")
        name, alt = ty.name(row["name"], row["champion"], lang)
        role = tx["bot"] if row.get("bot") else ROLE_SHORT[lang].get(row["role"], "")
        sub = " · ".join(x for x in (row["champion"], role) if x)
        tag_w = ty.width(tx["me"], xs) + 8 + 6 if row["me"] else 0
        room = 536 - wl - 16 - nx
        nm = ty.fit(name, sm, max(60, room - tag_w - min(ty.width(sub, xs) + 10, 150)), weight=REPORT_FONTS["name_weight"])
        x = nx + cv.text(nx, 15, nm, sm, muted if alt else (cv.c("gwen_hi") if row["me"] else text), weight=REPORT_FONTS["name_weight"])
        if row["me"]:
            x += 6 + _me_tag(cv, x + 6, 15, tx["me"], xs, 17, cv.face)
        if sub and 536 - wl - 16 - (x + 10) > 40:
            cv.text(x + 10, 15.5, ty.fit(sub, xs, 536 - wl - 16 - (x + 10), keep=2), xs, muted)
        cv.line(w["margin"][0], 28, w["margin"][1], 28, strong, 1)
        cv.line(275, D["head"], 275, pg["h"] - D["gap"], line, 1)
        p = pg["pitch"]
        for (cl, cr), ds in zip(D["cols"], pg["cols"]):
            y = D["head"]
            for d in ds:
                cv.text(cl, y + 10, d["label"], sm, text, weight=500)
                sc = d.get("score_display")
                cv.text(cr, y + 10, "–" if sc is None else f"{sc:.1f}", sm, muted if sc is None else text, "num", 600, "r")
                cv.line(cl, y + 20, cr, y + 20, line, 1)
                yy = y + D["title"]
                for sb in d["subs"]:
                    yc = yy + p / 2
                    raw = str(sb.get("raw_text") or "–")
                    v = sb.get("score_display")
                    raw_r = cr - D["raw_r"]
                    wr = ty.width(raw, xs, "num")
                    room_n = raw_r - wr - 8 - cl
                    nm_s = str(sb.get("name") or sb.get("key") or "")
                    if ty.width(nm_s, xs) > room_n:
                        overflow.append(nm_s)
                        nm_s = ty.fit(nm_s, xs, room_n, keep=2)
                    cv.text(cl, yc, nm_s, xs, text2)
                    cv.text(raw_r, yc, raw, xs, muted, "num", anchor="r")
                    if v is None:
                        cv.text(cr, yc, "–", xs, muted, "num", anchor="r")
                    else:
                        bx0, bx1 = cr - D["bar_x"][0], cr - D["bar_x"][1]
                        cv.line(bx0, yc, bx1, yc, strong, 1)
                        ln = max(0.0, min(1.0, (float(v) - 3.0) / 13.0)) * (bx1 - bx0)
                        if ln > 0.2:
                            cv.line(bx0, yc, bx0 + ln, yc, cv.c("silver"), 2)
                        cv.text(cr, yc, f"{float(v):.1f}", xs, text, "num", 600, "r")
                    yy += p
                y = yy + D["gap"]
        png = _framed(cv, D["w"], pg["h"], 6, D["colors"])
        if not png:
            return []
        out.append(png)
        meta.append({"w": D["w"], "h": pg["h"], "pitch": p, "subs": sum(len(d["subs"]) for ds in pg["cols"] for d in ds)})
    if info is not None:
        info.update({"pages": meta, "overflow": overflow})
    return out


def subdims_alt(row: dict, dims: list, lang: str = "zh") -> list:
    """维度明细每页的替代文字（≤ 1000）：「名字 维度明细 1 / 2。KDA 8.2：每 10 分钟击杀 2.5，8.9；…」。"""
    lang = _lang(lang)
    tx = TEXT[lang]
    pages = subdims_pages(dims)
    out = []
    zh = lang == "zh"
    for pi, pg in enumerate(pages):
        s = tx["sd_alt"].format(n=str(row.get("name", "")).split("#")[0], pg=f" {pi + 1} / {len(pages)}" if len(pages) > 1 else "")
        for ds in pg["cols"]:
            for d in ds:
                sc = d.get("score_display")
                rows_ = [f"{sb['name']} {sb['raw_text']}{'，' if zh else ', '}{'–' if sb['score_display'] is None else format(sb['score_display'], '.1f')}"
                         for sb in d["subs"]]
                s += f"{d['label']} {'–' if sc is None else format(sc, '.1f')}{'：' if zh else ': '}" + ("；" if zh else "; ").join(rows_) + ("。" if zh else ". ")
        out.append(s[:1000])
    return out


def subdims_text(dims: list, lang: str = "zh") -> list:
    """明细图画不出来时的文字兜底（§2.4）：[(标题行 `**输出** 7.8`, 小项多行 `每分钟伤害 812 · 8.4`)]，每个维度一对。"""
    out = []
    for d in dims or []:
        sc = d.get("score_display")
        head = f"**{d['label']}** {'–' if sc is None else format(sc, '.1f')}"
        body = "\n".join(f"{sb['name']} {sb['raw_text']} · {'–' if sb['score_display'] is None else format(sb['score_display'], '.1f')}"
                         for sb in d.get("subs") or [])
        out.append((head, body))
    return out
