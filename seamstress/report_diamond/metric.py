"""遮罩灰度结构量（BASE.md D4；REVIEW2 的量法做成可以复用的函数）。

问题：把页眉和所有胶囊遮住、缩到 Discord 嵌入的 291 px、转成灰度之后，这张卡和默认卡还差多少——差的那些像素是不是
「结构」，而不只是换了颜色。量法：
1. 两张图（这张卡、同一局的默认卡）都缩到 291 px 宽、转 Pillow 的 "L" 灰度；
2. 遮掉页眉（0–47.5u）、两张卡上所有胶囊的框、外框一圈（FRAME_U）；
3. 底色归一：这张卡整体平移「两张卡底色的灰度差」，底色本身不算数；
4. 默认卡按主角行多出来的高度对齐（registered：主角行以下的内容整体下移同样的高度，否则只是位置错开的字也会被算成
   结构）；不对齐的原始数也给（raw）；
5. 灰度差 ≥ THRESHOLD 的像素 ÷ 整张卡的像素 = share；其中落在主角行的框里、或者和主角行里的差异像素连成一片的 = hero。
验收：钻石画布每个状态 share ≥ 6 %，hero ÷ share ≥ 一半（tests/test_report_diamond.py）。只用 Pillow。"""
from __future__ import annotations

from collections import deque

WIDTH = 291                # Discord 桌面端嵌入的宽度（px）
HEADER_U = 47.5            # 遮到页眉接缝下沿
FRAME_U = 5.0              # 外框一圈不算
THRESHOLD = 24             # 灰度差（0–255）
NEED = {"share": 6.0, "hero": .5}


def _grey(c: tuple) -> float:
    return .299 * c[0] + .587 * c[1] + .114 * c[2]


def structure(card, default, card_w: float, *, ground: tuple, default_ground: tuple, capsules=(), default_capsules=(),
              hero: tuple | None = None, shift: tuple | None = None, width: int = WIDTH, threshold: int = THRESHOLD) -> dict:
    """card / default = 两张卡的 RGB 图（任意分辨率，宽 = card_w u）；ground / default_ground = 两张卡数据区的底色；
    capsules / default_capsules = 各自胶囊的框（u）；hero = 这张卡主角行的框（u）；shift = (y, dy, x)：默认卡里 y 以下、x 以左
    的内容在这张卡上往下挪了 dy（主角行加高，只有左栏跟着挪）。返回 {"share", "hero", "hero_ratio", "raw", "pixels"}（share / hero / raw 是百分比）。"""
    from PIL import Image, ImageChops, ImageDraw
    s = width / card_w

    def prep(im, caps):
        g = im.convert("RGB").resize((width, round(im.height * width / im.width)), Image.LANCZOS).convert("L")
        m = Image.new("L", g.size, 255)
        d = ImageDraw.Draw(m)
        d.rectangle([0, 0, width, HEADER_U * s], fill=0)
        f = FRAME_U * s
        d.rectangle([0, 0, f, g.height], fill=0)
        d.rectangle([width - f, 0, width, g.height], fill=0)
        d.rectangle([0, g.height - f, width, g.height], fill=0)
        for x0, y0, x1, y1 in caps:
            d.rectangle([x0 * s - 1, y0 * s - 1, x1 * s + 1, y1 * s + 1], fill=0)
        return g, m
    a, ma = prep(card, capsules)
    b, mb = prep(default, default_capsules)
    off = round(_grey(default_ground) - _grey(ground))
    if off:
        a = a.point(lambda v: max(0, min(255, v + off)))
    g0 = round(_grey(default_ground))

    def diff(b_, mb_, slack: int = 0):
        # slack：对齐以后仍可能差不到一个像素（加高不是整像素）——上下各错一个像素再比，取三次里最小的差
        d = ImageChops.difference(a, b_)
        for o in range(1, slack + 1):
            for sg in (-o, o):
                d = ImageChops.darker(d, ImageChops.difference(a, ImageChops.offset(b_, 0, sg)))
        d = d.point(lambda v: 255 if v >= threshold else 0)
        return ImageChops.multiply(ImageChops.multiply(d, ma), mb_)

    def fit(im, fill):
        out = Image.new("L", a.size, fill)
        out.paste(im.crop((0, 0, width, min(im.height, a.height))), (0, 0))
        return out
    raw = diff(fit(b, g0), fit(mb, 255))
    if shift:                                               # 只有左栏（排名行）跟着主角行往下挪；右栏的位置不变
        y, dy, xr = round(shift[0] * s), round(shift[1] * s), round(shift[2] * s)
        b2, m2 = fit(b, g0), fit(mb, 255)
        b2.paste(g0, (0, y, xr, a.height))
        m2.paste(255, (0, y, xr, a.height))
        b2.paste(b.crop((0, y, xr, b.height)), (0, y + dy))
        m2.paste(mb.crop((0, y, xr, b.height - round(FRAME_U * s) - 1)), (0, y + dy))
        reg = diff(b2, m2, 1)
    else:
        reg = raw
    total = a.width * a.height
    n = reg.histogram()[255]
    out = {"mask": reg, "share": 100.0 * n / total, "raw": 100.0 * raw.histogram()[255] / total, "pixels": n, "size": a.size, "hero": 0.0,
           "hero_ratio": 0.0}
    if hero and n:
        hx0, hy0, hx1, hy1 = (round(v * s) for v in hero)
        out["hero"] = 100.0 * _connected(reg, (hx0, hy0, hx1, hy1)) / total
        out["hero_ratio"] = out["hero"] / out["share"]
    return out


def _connected(mask, box: tuple) -> int:
    """mask 里落在 box 内、或者和 box 内的像素连成一片（8 邻接）的像素数。"""
    w, h = mask.size
    px = mask.load()
    seen = bytearray(w * h)
    q = deque()
    x0, y0, x1, y1 = max(0, box[0]), max(0, box[1]), min(w, box[2]), min(h, box[3])
    for y in range(y0, y1):
        for x in range(x0, x1):
            if px[x, y] and not seen[y * w + x]:
                seen[y * w + x] = 1
                q.append((x, y))
    n = len(q)
    while q:
        x, y = q.popleft()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h and not seen[ny * w + nx] and px[nx, ny]:
                    seen[ny * w + nx] = 1
                    q.append((nx, ny))
                    n += 1
    return n


def of_canvas(card, cv, default, default_cv, **kw) -> dict:
    """直接拿两次出图的画布量（cv = charts 出这张卡用的画布：取底色、胶囊框、主角行的框和它加高了多少）。"""
    from .. import charts
    navy = charts._rgb(charts.S["surface3"])[:3]
    g = getattr(cv, "ground", None)
    slot = getattr(cv, "hero_slot", None)
    hero = shift = None
    if slot is not None:
        y, full = slot["y"], slot["full"]
        hero = (0, y - 2, charts.S["wide"]["seam_x"], y + full + 4)
        ds = next((s for s in getattr(default_cv, "row_slots", ()) if s["row"].get("name") == slot["row"].get("name")), None)
        if ds is not None:
            dy = (full + slot["q"]["gap"]) - (ds["full"] + ds["q"]["gap"])
            shift = (ds["y"] + ds["full"] + ds["q"]["gap"] * .5, dy, charts.S["wide"]["seam_x"] - 2)
    return structure(card, default, cv.w, ground=tuple(g["base"]) if g else navy, default_ground=navy,
                     capsules=getattr(cv, "cap_boxes", ()), default_capsules=getattr(default_cv, "cap_boxes", ()), hero=hero,
                     shift=shift, **kw)
