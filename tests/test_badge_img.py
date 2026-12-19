"""badge.js 的官方图标 o.img（海克斯图鉴）：node 沙箱里直接调 BADGE.svg，只看输出字符串和几何。

1. 没有 img（或空串 / 非字符串）时输出和以前逐字相同——金样同 test_codex_badge（改 o.img 之前的 badge.js）。
2. 图标替代纹章，放进中心圆：clip-path = 布芯圆 bdg-c-core（r27，直径 54），按直径 × 1.35 = 72.9 画，居中。
3. 未解锁：去饱和 + 粉笔色调（PR B2 起用遮罩，不用滤镜；颜色只来自 token）+ opacity .45；封口和 ≤ 24px 不画图标。
4. 等级小牌照常画在图标上面（右下）；地址里的引号 / 尖括号被转义（不能拼出新属性）。"""
import hashlib
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from badge_node import NODE, ROOT, run  # noqa: E402
from test_codex_badge import combos  # noqa: E402

pytestmark = pytest.mark.skipif(not NODE, reason="node not installed")
GOLDEN = os.path.join(ROOT, "tests", "fixtures", "badge_nolevel_golden.json")
URL = "/aug/1234.png"


def _h(s):
    return hashlib.sha256(s.encode()).hexdigest()


def test_absent_img_is_byte_identical():
    cs = combos()
    gold = json.load(open(GOLDEN, encoding="utf-8"))
    for variant in ({"img": None}, {"img": ""}, {"img": 0}, {"img": False}):
        got = run([("svg", {**o, **variant}, None) for o in cs])
        bad = [i for i, s in enumerate(got) if _h(s) != gold[i]]
        assert not bad, f"{variant}: {len(bad)} 个输出变了，例如 {cs[bad[0]]}"


def _imgs(svg):
    return re.findall(r"<image [^>]*>", svg)


def _attr(tag, name):
    m = re.search(r'\s%s="([^"]*)"' % name, tag)
    return m and m.group(1)


@pytest.mark.parametrize("size", (40, 64, 96, 160))
@pytest.mark.parametrize("rarity", ("silver", "gold", "prism"))
def test_img_in_center_circle_at_135(size, rarity):
    o = {"rarity": rarity, "state": "unlocked", "size": size, "family": "kiwi_aug", "img": URL}
    svg, plain = run([("svg", o, None), ("svg", {**o, "img": None}, None)])
    tags = _imgs(svg)
    assert len(tags) == 1, svg
    tag = tags[0]
    assert _attr(tag, "href") == URL
    assert _attr(tag, "clip-path") == "url(#bdg-c-core)"
    w, h, x, y = (float(_attr(tag, k)) for k in ("width", "height", "x", "y"))
    assert abs(w - 54 * 1.35) < .01 and abs(h - w) < .01                 # 中心圆直径 54 × 1.35
    assert abs(x + w / 2 - 48) < .01 and abs(y + h / 2 - 48) < .01      # 居中
    assert _attr(tag, "preserveAspectRatio") == "xMidYMid slice"
    assert "filter=" not in tag
    assert 'class="bdg-glyph bdg-img"' in svg                          # 亮相动画把它当纹章
    assert "<use href=\"#bdg-g-" not in svg and "<use href=\"#bdg-g-" in plain   # 图标替代纹章（不叠两层）
    assert 'r="27"' in svg                                              # 中心圆（布芯）还在，当图标底
    if rarity == "prism":
        assert "bdg-tails" in svg                                       # 档位外形不变


@pytest.mark.parametrize("size", (40, 64, 96))
def test_locked_img_is_chalk_and_faded(size):
    """PR B2：未解锁不画原图、不用 SVG 滤镜——--bg-deep（遮罩 = 图标 alpha）+ --chalk（遮罩 = 图标亮度），裁进布芯圆，整组 .45。"""
    o = {"rarity": "gold", "state": "locked", "size": size, "family": "kiwi_aug", "img": URL}
    svg = run([("svg", o, None)])[0]
    m = re.search(r'<g class="bdg-img lock" opacity="([\d.]+)">(.*?)</g></g>', svg)
    assert m and float(m.group(1)) == .45, svg
    body = m.group(2)
    assert not _imgs(body) and "filter" not in body                     # 没有原图、没有滤镜：任何引擎都不可能显示原色
    assert 'clip-path="url(#bdg-c-core)"' in body
    rects = re.findall(r"<rect [^>]*>", body)
    assert [(_attr(r, "fill"), _attr(r, "mask")[-2]) for r in rects] == [("var(--bg-deep)", "a"), ("var(--chalk)", "l")]
    assert "bdg-chalk" in svg and "bdg-metal" not in svg               # 仍是粉笔裁片，没有金属
    assert "<use href=\"#bdg-g-" not in svg


def test_locked_img_masks_reference_icon_and_use_tokens_only():
    js = open(os.path.join(ROOT, "seamstress", "ui", "badge.js"), encoding="utf-8").read()
    assert "<filter" not in js                                          # 徽章里不再有任何 SVG 滤镜
    f = js[js.index("function imgMask"):js.index("function imgChalk")]
    assert "mask-type:alpha" in f and "mask-type:luminance" in f
    assert not re.search(r"#[0-9a-fA-F]{3,6}\b|rgba?\(", js[js.index("function imgChalk"):js.index("// ---------- 小尺寸")])


def test_sealed_and_tiny_draw_no_img():
    calls = [("svg", {"rarity": "gold", "state": "sealed", "size": 64, "img": URL}, None),
             ("svg", {"rarity": "gold", "state": "unlocked", "size": 24, "img": URL}, None),
             ("svg", {"rarity": "gold", "state": "locked", "size": 20, "img": URL}, None)]
    for (_f, o, _l), s in zip(calls, run(calls)):
        assert not _imgs(s), o


def test_level_plate_drawn_over_img():
    o = {"rarity": "prism", "state": "unlocked", "size": 64, "family": "kiwi_aug", "img": URL, "level": 3}
    svg = run([("svg", o, None)])[0]
    assert svg.index("<image ") < svg.index('class="bdg-lv"')           # 小牌在图标之后（盖在上面）
    lo = run([("svg", {**o, "state": "locked"}, None)])[0]
    assert lo.index('class="bdg-img lock"') < lo.index('class="bdg-lv"') and 'fill="var(--chalk)"' in lo   # PR B2：锁定图标 = 遮罩色块，小牌仍盖在上面


def test_img_url_is_escaped():
    svg = run([("svg", {"rarity": "silver", "size": 64, "img": '/aug/1.png" onload="x()<'}, None)])[0]
    tag = _imgs(svg)[0]
    assert '" onload=' not in tag and "<" not in tag[1:]
    assert _attr(tag, "href") == "/aug/1.png&quot; onload=&quot;x()&lt;"
