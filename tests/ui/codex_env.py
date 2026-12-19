"""海克斯图鉴页（codex.js）的浏览器测试夹具（不是测试文件）：aug_codex 的桩 + 本机图标 /aug/{id}.png 的桩 + 最小的成就页桩。

aug_codex 的桩照 seamstress/ach_expand3.codex 的输出形状：{season, seasons [{key,label}], levels, counts, collected, picked,
unknown, total, offset, items [{id,name,rarity,n,w,level,next,icon}]}；排序同后端（级别 ↓、选取 ↓、名字）。
海克斯名字是编的（不是游戏里的名字），图标是 PIL 现画的（四周留透明边，和官方图标一样要放大 1.35 倍才铺满）。"""
import io
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402

LEVELS = [5, 25, 100]
TIERS = ("silver", "gold", "prism")
ZH = ["旋风", "余烬", "回声", "棱镜", "星屑", "潮汐", "铁壁", "疾行", "冰晶", "雷鸣", "月影", "晨光", "回旋", "炽心", "迷雾", "荆棘",
      "镜像", "风暴", "灵巧", "坚守", "穿刺", "共鸣", "燎原", "静默"]
ZH2 = ["之心", "步伐", "护符", "回响", "印记", "法阵", "协奏", "律动", "之刃", "庇护", "之眼", "连锁"]
EN = ["Ember", "Echo", "Prism", "Stardust", "Tide", "Ironwall", "Swift", "Frost", "Thunder", "Moonlit", "Dawn", "Spiral",
      "Blazing", "Misty", "Thorn", "Mirror", "Tempest", "Nimble", "Steadfast", "Pierce", "Resonant", "Wildfire", "Silent", "Gale"]
EN2 = ["Heart", "Stride", "Charm", "Refrain", "Sigil", "Circle", "Concerto", "Rhythm", "Edge", "Ward", "Eye", "Chain"]


def level_of(n):
    return sum(1 for t in LEVELS if n >= t)


def make_items(n=500, seed=7, lang="zh", no_icon_every=0):
    """n 个海克斯（id 1001…）：选取次数长尾分布；no_icon_every > 0 时每隔几个 icon=False（表里没图标）。"""
    rnd = random.Random(seed)
    out = []
    for i in range(n):
        a, b = (ZH, ZH2) if lang == "zh" else (EN, EN2)
        name = a[i % len(a)] + ("" if lang == "zh" else " ") + b[(i // len(a)) % len(b)]
        if i >= len(a) * len(b):
            name += f" {i // (len(a) * len(b)) + 1}"
        nn = min(180, max(1, int(rnd.paretovariate(1.15) * 1.5)))
        out.append({"id": 1001 + i, "name": name, "rarity": TIERS[(i * 7 + i // 3) % 3], "n": nn, "w": rnd.randint(0, nn),
                    "icon": not (no_icon_every and i % no_icon_every == no_icon_every - 1)})
    for it in out:
        it["level"] = level_of(it["n"])
        it["next"] = LEVELS[it["level"]] if it["level"] < 3 else None
    return out


class Codex:
    """aug_codex 的桩：seasons = [(key, label, items)]，第一个是"最近一局所在的季"（后端倒序列出，最新在前）。
    calls 记录每次的参数；fail = {offset: 次数}（这一批前几次报错）；delay_ms 由调用方用 route 处理。"""

    def __init__(self, seasons, unknown=0):
        self.seasons, self.unknown, self.calls, self.fail = seasons, unknown, [], {}

    def __call__(self, a):
        self.calls.append(dict(a))
        off = int(a.get("offset") or 0)
        if self.fail.get(off):
            self.fail[off] -= 1
            return {"ok": False, "error": "boom"}
        keys = [s[0] for s in self.seasons]
        sk = a.get("season") if a.get("season") in keys else (keys[0] if keys else "")
        ids = next((s[2] for s in self.seasons if s[0] == sk), [])
        counts = {r: [0, 0, 0] for r in TIERS}
        for it in ids:
            for i in range(it["level"]):
                counts[it["rarity"]][i] += 1
        rar = a.get("rarity")
        rows = [x for x in ids if x["rarity"] == rar] if rar in TIERS else list(ids)
        rows.sort(key=lambda x: (-x["level"], -x["n"], x["name"].lower(), x["id"]))
        lim = max(1, min(200, int(a.get("limit") or 60)))
        return {"ok": True, "data": {
            "season": sk, "seasons": [{"key": s[0], "label": s[1]} for s in self.seasons], "levels": LEVELS,
            "counts": counts, "collected": sum(c[0] for c in counts.values()), "picked": len(rows), "unknown": self.unknown,
            "total": len(rows), "offset": off, "items": rows[off:off + lim]}}


_ICON_CACHE = {}


def icon_png(aid, size=128):
    """一张假的"官方图标"：透明底，中间一块圆角菱形 + 一颗小星，四周留 ~16% 透明边（官方图标也留边）。颜色按 id 变。"""
    if aid in _ICON_CACHE:
        return _ICON_CACHE[aid]
    from PIL import Image, ImageDraw
    rnd = random.Random(aid)
    hue = rnd.random()
    import colorsys
    c1 = tuple(int(255 * v) for v in colorsys.hsv_to_rgb(hue, .55, .95))
    c2 = tuple(int(255 * v) for v in colorsys.hsv_to_rgb((hue + .08) % 1, .75, .55))
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    p = size * .16
    d.ellipse([p, p, size - p, size - p], fill=c2 + (255,))
    k = size / 2
    shape = rnd.choice(("diamond", "tri", "ring", "bars"))
    if shape == "diamond":
        d.polygon([(k, p + 8), (size - p - 8, k), (k, size - p - 8), (p + 8, k)], fill=c1 + (255,))
    elif shape == "tri":
        d.polygon([(k, p + 10), (size - p - 10, size - p - 14), (p + 10, size - p - 14)], fill=c1 + (255,))
    elif shape == "ring":
        d.ellipse([p + 14, p + 14, size - p - 14, size - p - 14], outline=c1 + (255,), width=10)
    else:
        for j in range(3):
            x = p + 18 + j * 22
            d.rounded_rectangle([x, p + 20 + j * 6, x + 14, size - p - 20], radius=5, fill=c1 + (255,))
    d.ellipse([size - p - 30, p + 6, size - p - 12, p + 24], fill=(255, 250, 230, 255))
    b = io.BytesIO()
    im.save(b, "PNG")
    _ICON_CACHE[aid] = b.getvalue()
    return _ICON_CACHE[aid]


def route_icons(page, missing=lambda aid: False, hits=None):
    """/aug/{id}.png：missing(id) 为真 → 404（本机没有这个图标）。"""
    def h(r):
        aid = int(r.request.url.rsplit("/", 1)[1].split(".")[0])
        if hits is not None:
            hits.append(aid)
        if missing(aid):
            return r.fulfill(status=404, content_type="text/plain", body="")
        r.fulfill(status=200, content_type="image/png", body=icon_png(aid))
    page.route("**/aug/*.png", h)


# 成就页（stitchwork.js）的最小桩：页头摘要 + 一页成就（含「常客」三族和图鉴进度 kiwi_codex）
def _ach(aid, fam, rarity, tier, tiers, got, have, need, zh, en):
    return {"id": aid, "family": fam, "kind": "personal", "cat": "a_games", "rarity": rarity, "tier": tier, "tiers": tiers,
            "zh": zh, "en": en, "dzh": "", "den": "", "have": have, "need": need, "got": got, "t": 1700000000 if got else 0,
            "hidden": False, "special": False, "reward": 0, "cid": 0, "unit": "", "ladder": [
                {"id": f"{aid[:-2]}_{i + 1}", "need": [5, 25, 100, 300][i] if tiers != 2 else [10, 30][i], "rarity": rarity, "got": i + 1 <= (tier if got else tier - 1)}
                for i in range(tiers)]}


ACH_ITEMS = [
    _ach("kiwi_tier_s1_silver_1", "kiwi_tier_silver@s1", "silver", 1, 3, True, 60, 40, "银光常客 I · 16.24", "Silver Regular I · 16.24"),
    _ach("kiwi_tier_s1_gold_2", "kiwi_tier_gold@s1", "gold", 2, 3, True, 120, 100, "金光常客 II · 16.24", "Gold Regular II · 16.24"),
    _ach("kiwi_tier_s1_prism_3", "kiwi_tier_prism@s1", "prism", 3, 3, False, 30, 60, "棱彩常客 III · 16.24", "Prismatic Regular III · 16.24"),
    _ach("kiwi_codex_s1_2", "kiwi_codex@s1", "gold", 2, 2, False, 12, 30, "图鉴收藏家 · 16.24", "Codex Collector · 16.24"),
    _ach("games_10", "games", "silver", 1, 4, True, 12, 10, "常客", "Regular"),
]
HOF = {"ach": {"kinds": [{"id": "personal", "found": 3, "total": 120}, {"id": "team", "found": 0, "total": 40},
                         {"id": "champion", "found": 0, "total": 30}], "hidden_found": 0,
               "tiers": {"silver": {"found": 2}, "gold": {"found": 1}, "prism": {"found": 0}},
               "cats": [{"id": "a_games", "kind": "personal", "zh": "场次", "en": "Games"}]},
       "titles": [], "hidden": [], "party": []}


def ach_stub(items=ACH_ITEMS):
    def ach_list(a):
        return {"ok": True, "data": {"total": len(items), "items": items, "facets": {"cat": {"a_games": len(items)}, "rarity": {}, "status": {}}}}

    def ach_get(a):
        it = next((x for x in items if x["id"] == a.get("id")), None)
        return {"ok": True, "data": dict(it, first=None)} if it else {"ok": False, "error": "unknown"}
    return {"ach_list": ach_list, "ach_get": ach_get, "hall_of_fame": {"ok": True, "data": HOF},
            "fame_view": {"ok": True, "data": {"catalog": []}}}


def page(env, codex, w=1440, h=900, theme="", lang="zh", motion="off", dpr=1, missing=lambda aid: False, hits=None, manual=False, **stub):
    """真实 index.html；aug_codex → codex 桩；成就页 → ach_stub()；/aug/*.png → route_icons。"""
    b, port = env
    st = dict(ach_stub(), aug_codex=codex, **stub)
    P = E.Page(b, port, None, w=w, h=h, lang=lang, motion=motion, stub=st, dpr=dpr, manual=manual)
    route_icons(P.p, missing, hits)
    if theme:
        P.js("(v) => THEME.apply(v, {instant: true})", theme)
    return P


def open_codex(P, settle=True):
    P.js("() => CODEX.open()")
    P.p.wait_for_function("() => window.CODEX && CODEX.isOpen() && CODEX.state.data && !CODEX.state.pend")
    if settle:
        P.p.wait_for_function("() => document.getAnimations().filter(a => a.playState === 'running').length === 0", timeout=5000)
