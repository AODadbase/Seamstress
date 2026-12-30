"""称号详情页「试穿 · 赛后战报」：用一局固定的假对局，画出「我」装备这个称号时真实会发出去的整卡。

和真实发送走同一条路（PM r2 第 1 条）：rows 里给「我」那行带上称号 → `report_skin.card_skin(rows)`（r13 拼旗套 skin_for 的称号皮肤）→ `charts.render_card(...,
dims=True, me_mark=False)`。「只给本队第一、铂金起才换整卡」等判断只在 report_skin 一个地方，预览永远和真实一致。
mvp = True：我是本队第一（第 1 行）；False：我是第 2 行，第一名没有称号 → 默认卡，只有我那行的胶囊变。
出图约 0.7 s（容器），按 (称号, mvp, 语言, 版式) 缓存最近 CACHE_MAX 张；同一张图并发请求只画一次。
"""
from __future__ import annotations

import base64
import copy
import threading
from collections import OrderedDict

from . import charts, fame_catalog as FC, report_skin
from .fame_preview_data import DATA

CACHE_MAX = 24                      # 每张约 270 KB 的 data URL（原图已是调色板 PNG，再缩反而更大）；24 张封顶（PM：预览缓存要有上限）
_cache: "OrderedDict[tuple, str]" = OrderedDict()
_lock = threading.Lock()
_busy: dict = {}                    # key → threading.Event（同一张图正在画：后来的等它）


def rows_for(tid: str, mvp: bool, lang: str) -> list:
    rows = copy.deepcopy(DATA[lang]["rows"])
    me = rows[0 if mvp else 1]
    me["me"] = True
    me["fame"] = tid
    return rows


def render(tid: str, mvp: bool, lang: str = "zh", layout: str = "wide") -> bytes:
    """画一张；tid 不在目录 → KeyError（接口层转成 unknown）。"""
    FC.BY_ID[tid]
    lang = "zh" if lang == "zh" else "en"
    rows = rows_for(tid, mvp, lang)
    skin = report_skin.card_skin(rows) or False                 # 和真实发送同一个皮肤（r13 拼旗 + 称号皮肤；开关同 postgame）
    return charts.render_card(rows, copy.deepcopy(DATA[lang]["head"]), lang, copy.deepcopy(DATA["curve"]),
                              "tall" if layout == "tall" else "wide", {}, skin=skin, dims=True, me_mark=False)


def preview(tid: str, mvp: bool, lang: str = "zh", layout: str = "wide") -> dict:
    """接口 `fame_report_preview`：{"png": "data:image/png;base64,…", "skin": bool}。skin = 这张确实换了整卡（charts 只给横版换皮，竖版永远 False）。"""
    lang = "zh" if lang == "zh" else "en"
    layout = "tall" if layout == "tall" else "wide"
    key = (tid, bool(mvp), lang, layout, report_skin.flag_on(), charts.radar_spin())   # 运维开关换了 → 不拿旧皮肤的缓存
    while True:
        with _lock:
            if key in _cache:
                _cache.move_to_end(key)
                return {"png": _cache[key], "layout": layout, "skin": layout == "wide" and bool(report_skin.skin_for(rows_for(tid, mvp, lang)))}
            ev = _busy.get(key)
            if ev is None:
                ev = _busy[key] = threading.Event()
                break
        ev.wait(30)
    try:
        png = render(tid, mvp, lang, layout)
        url = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        with _lock:
            _cache[key] = url
            while len(_cache) > CACHE_MAX:
                _cache.popitem(last=False)
        return {"png": url, "layout": layout, "skin": layout == "wide" and bool(report_skin.skin_for(rows_for(tid, mvp, lang)))}
    finally:
        with _lock:
            _busy.pop(key, None)
        ev.set()
