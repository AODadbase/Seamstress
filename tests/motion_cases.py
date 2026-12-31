"""战报动效（report_motion）测试和压测共用的出卡：真实线上入口（report_skin.card_skin → r13 拼旗）+ 定稿原型的样张
（motion-final-v6：基本 = 默认名字、不带称号；最坏 = 长名字 + 五个铂金及以上称号；负局带全队一句话）。只用 PIL。"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hof_identity as H  # noqa: E402
import test_report_diamond as TD  # noqa: E402
from seamstress import charts as C, report_skin as RS  # noqa: E402

NAMES = ["Gjqpy Wyyypgjq#EUW", "ＳｅａｍｓｔｒｅｓｓＱｕｅｅｎ", "Pygmy Jiggly Qq Long", "Pygmy Jiggly Qq", "Luxanna Crownguard"]
ROAST = {"zh": "这把不是对面赢的，是你们送的。", "en": "They didn't win it. You gave it away, all five of you."}
_CACHE: dict = {}
CACHE_MAX = 4


def card(rep: str = "win", lang: str = "zh", worst: bool = False, roast: str | None = None, fames=None, names=None,
         cache: bool = True, motion: str = "gif", rp=None, dia: bool = False):
    """→ (cv, info, png)。rep = win / lose / aram；roast None = 负局用原型那一句、胜局没有。
    dia = 钻石画布开着出（五杀之王之类整卡画布）。出图时 report_motion.prepare 的结果记在 cv.motion_obj（没有 = None）。"""
    from seamstress import report_motion as RM
    if roast is None:
        roast = ROAST[lang] if rep == "lose" else ""
    if fames is None:
        fames = tuple(H.FIVE) if worst else (None,) * 5
    if names is None and worst:
        names = NAMES
    key = (rep, lang, roast, tuple(fames), tuple(names or ()), motion, id(rp) if rp is not None else None, dia, RM.ENABLED)
    if cache and key in _CACHE:
        _CACHE[key] = _CACHE.pop(key)
        return _CACHE[key]
    rp = rp if rp is not None else TD.rep_of(rep)
    rows = H.rows_of(rp, list(fames), lang, names)
    head = dict(C.head_from_report(rp, lang), roast=roast)
    curve = None if rp.mode in ("ARAM", "CHERRY") else H.P.curve_of(rp)
    got = {}
    framed = C._framed

    def keep_cv(cv, *a, **k):
        got["cv"] = cv
        return framed(cv, *a, **k)
    prep = RM.prepare

    def keep_mo(cv):
        got["mo"] = prep(cv)
        return got["mo"]
    C._framed, RM.prepare = keep_cv, keep_mo
    try:
        info: dict = {}
        with TD.switch(dia):
            png = C.render_card(rows, head, lang, curve, "wide", info, comments=True, motion=motion,
                                skin=RS.card_skin(rows) or False, **H.DIMS)
    finally:
        C._framed, RM.prepare = framed, prep
    if got.get("cv") is not None:
        got["cv"].motion_obj = got.get("mo")
    out = got.get("cv"), info, png
    if cache:
        _CACHE[key] = out
        while len(_CACHE) > CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)))
    return out


def gif_frames(data: bytes) -> tuple:
    """GIF → ([全彩 RGB 帧], [时长 ms])（解码后的整帧，同浏览器）。"""
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(data))
    out, durs = [], []
    for i in range(getattr(im, "n_frames", 1)):
        im.seek(i)
        out.append(im.convert("RGB"))
        durs.append(im.info.get("duration", 0))
    return out, durs
