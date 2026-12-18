"""整卡 GIF 的语义色（PM 审 PR 42）：位置色条、"我"的薰衣草、金色、白字在 256 色调色板里不能被并掉，
任一帧里这些色块的像素要和静态 PNG 一致；所有帧共用一张调色板（帧间不闪色）。"""
import io
import re
import statistics

import pytest
from PIL import Image, ImageChops

from seamstress import charts as C, postgame as P
from tests import r210_sim as SIM

TOL = 6          # RGB 单通道最大差（中位数），语义色留了色位，实际应为 0


def _card(seed, win):
    g = SIM.simulate(seed=seed, v5=True, win100=win)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": None})
    P.assign_titles(rep)
    info = {}
    png = C.render_card(C.rank_rows_from_report(rep, "mine", "zh"), C.head_from_report(rep, "zh"), "zh",
                        P.curve_of(rep), "wide", info, motion="gif")
    return png, info["motion"]


# 只用 Pillow（CI 的 Windows / Mac 没装 numpy，测试不能依赖未声明的包）
def _maxdiff(a, b):
    """两张 RGB 图逐像素 max(|ΔR|,|ΔG|,|ΔB|)，返回 L 图的字节。"""
    r, g, b_ = ImageChops.difference(a, b).split()
    return ImageChops.lighter(ImageChops.lighter(r, g), b_).tobytes()


@pytest.mark.parametrize("seed,win", [(3, True), (5, False)])
def test_gif_keeps_semantic_colours(seed, win):
    png, gif = _card(seed, win)
    st = Image.open(io.BytesIO(png)).convert("RGB")
    # 静态 PNG 里每个语义色的像素位置（缩小导出会让平涂色差 1–2，所以容差 2）；最多均匀取 4000 个点算中位数
    where = {}
    for c in C._semantic_rgb():
        m = _maxdiff(st, Image.new("RGB", st.size, c))
        idx = [x.start() for x in re.finditer(rb"[\x00-\x02]", m)]
        if len(idx) >= 6:
            where[c] = idx[::max(1, len(idx) // 4000)]
    gi = Image.open(io.BytesIO(gif))
    pals, checked = set(), set()
    for f in range(gi.n_frames):
        gi.seek(f)
        if gi.getpalette():                              # 没有局部调色板 = 用全局那张
            pals.add(bytes(gi.getpalette()))
        dm = _maxdiff(gi.convert("RGB"), st)
        for c, idx in where.items():
            d = int(statistics.median(dm[i] for i in idx))
            assert d <= TOL, f"frame {f}: {c} drifted by {d}"
            checked.add(c)
    assert len(pals) == 1, "GIF 帧必须共用一张调色板"
    lanes = {C._rgb(C.S[k]) for k in ("p1", "p2", "p3", "p4", "p5")}
    assert lanes <= checked, f"位置色没出现在卡片上：{lanes - checked}"
    assert C._rgb(C.S["lavender"]) in checked
