"""E.8b Discord 六维雷达图（radar.py）与 multipart 上传 / 回退（post_discord）：测试 ①–⑧ + 过渡样式表。"""
import builtins
import io
import json
import os
import re
import sys
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from seamstress import postgame as P, radar     # noqa: E402

PIL = pytest.importorskip("PIL")
from PIL import Image                             # noqa: E402

URL = "https://discord.com/api/webhooks/1/abc"
PANEL = (radar.RADAR_STYLE["panel_w"] * radar.OUT_SCALE, radar.RADAR_STYLE["panel_h"] * radar.OUT_SCALE)
HEAD = radar.RADAR_STYLE["head_h"] * radar.OUT_SCALE


def _rep():
    return P.sample_report()


def _size(png):
    return Image.open(io.BytesIO(png)).size


# ① PNG 签名；1 / 2 / 4 / 5 人的尺寸（gate P7 条件 1③：逻辑 300×360 / 600×360 / 600×680 / 900×680，
#    含顶部 40 的标题带；输出 × OUT_SCALE）
@pytest.mark.parametrize("n,lw,lh", [(1, 300, 360), (2, 600, 360), (4, 600, 680), (5, 900, 680)])
def test_1_png_and_sizes(n, lw, lh):
    rep = _rep()
    png = radar.render(rep, radar.members_for(rep)[:n], "zh")
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert _size(png) == (lw * radar.OUT_SCALE, lh * radar.OUT_SCALE)
    cols, rows, _ = radar.layout(n)
    assert (cols * 300, 40 + rows * 320) == (lw, lh)


def test_1_layout_second_row_centered():
    cols, rows, pos = radar.layout(5)
    assert (cols, rows) == (3, 2) and pos[0] == (0.0, 40) and pos[3] == (150.0, 360) and pos[4] == (450.0, 360)


# ② 确定性
def test_2_deterministic():
    rep = _rep()
    assert radar.render(rep, None, "zh") == radar.render(rep, None, "zh")


# ③ 归一化：最大者 = 1.0；全场为 0 的轴画 0、不报错；无视野模式第 6 轴叫"存活 / Survival"
def test_3_normalization_zero_axis_and_survival_label():
    rep = _rep()
    top = P.six_top(rep)
    for k_i, k in enumerate(P.SIX):
        best = max(rep.players, key=lambda q: q.six[k])
        # R210 rework：半径 = 分数 / 100（绝对刻度，不按本局最高归一）；读不到的维度（n/a）全场 0 → 画 0
        assert P.six_norm(best, top)[k_i] == pytest.approx(best.six[k] / 100.0 if top[k] > 0 else 0.0)
        assert P.six_norm(best, top, scale=0)[k_i] == (1.0 if top[k] > 0 else 0.0)      # 旧记录（原始数值）仍按全场最高
    for p in rep.players:
        p.six["cc"] = 0
    top = P.six_top(rep)
    assert top["cc"] == 0 and all(P.six_norm(p, top)[P.SIX.index("cc")] == 0.0 for p in rep.players)
    low = min(rep.players, key=lambda q: q.six["dmg"])
    low.six["dmg"] = 0
    assert P.six_norm(low, P.six_top(rep))[P.SIX.index("dmg")] == radar.RADAR_STYLE["min_r"] == 0.06
    assert radar.render(rep, None, "zh")[:4] == b"\x89PNG"
    assert P.six_label("vision", "ARAM", "zh") == "存活" and P.six_label("vision", "ARAM", "en") == "Survival"
    assert P.six_label("vision", "CLASSIC", "zh") == "视野"


# ④ 中文 / 日文 / 韩文 / emoji 名字
def test_4_cjk_and_emoji_names():
    rep = _rep()
    for p, n in zip(rep.mine, ("缝纫大师的剪刀手名字很长很长", "ソナちゃん", "소나짱", "🧵✂️Gwen🎀", "Ünïcødé")):
        p.name = n
    for lang in ("zh", "en"):
        assert radar.render(rep, None, lang)[:4] == b"\x89PNG"


def test_4_missing_chars_become_dot():
    from PIL import ImageFont
    f = radar._Fonts(ImageFont, 1)
    f.f1, f.chars1, f.f2 = None, frozenset(), None                   # 只剩 ③ Pillow 自带字体
    _font, txt = f.text("A缝🧵", 12)
    assert txt.startswith("A") and "缝" not in txt and "·" in txt


# ⑤ 没有 Pillow → None（战报纯文字）
def test_5_import_error_returns_none():
    real = builtins.__import__

    def fake(name, *a, **kw):
        if name == "PIL" or name.startswith("PIL."):
            raise ImportError("no PIL")
        return real(name, *a, **kw)
    with mock.patch.object(builtins, "__import__", side_effect=fake):
        assert radar.render(_rep(), None, "zh") is None


# ⑥ 5 人最坏情况 ≤ 1 MB；> 400 KB 转调色板；> 1 MB → None
def test_6_size_limits():
    rep = _rep()
    for p, n in zip(rep.mine, ("缝纫大师的剪刀手名字很长很长", "ソナちゃんソナちゃん", "소나짱소나짱소나짱", "🧵✂️Gwen🎀🎀🎀", "W" * 16)):
        p.name = n
    png = radar.render(rep, None, "zh")
    assert len(png) <= 1024 * 1024
    with mock.patch.object(radar, "PALETTE_OVER", 10 ** 9):
        rgb = radar.render(rep, None, "zh")
        assert Image.open(io.BytesIO(rgb)).mode == "RGB"
    with mock.patch.object(radar, "PALETTE_OVER", 1):
        pal = radar.render(rep, None, "zh")
        assert Image.open(io.BytesIO(pal)).mode == "P" and len(pal) < len(rgb)
    with mock.patch.object(radar, "MAX_BYTES", 1000):
        assert radar.render(rep, None, "zh") is None


def test_6_render_time_budget():
    import time
    rep = _rep()
    radar.render(rep, None, "zh")
    t = time.perf_counter()
    radar.render(rep, None, "zh")
    assert time.perf_counter() - t < 1.5            # 规格 < 300 ms（CI）；这里只防数量级退化


# ⑦ post_discord：multipart、attachments、embeds[1].image；渲染异常 → 纯 JSON；400 → 恰好再发一次纯文字；
#    ConnectionError / 5xx → 不重发
class _Post:
    def __init__(self, codes=(204,), exc=None):
        self.codes, self.exc, self.calls = list(codes), exc, []

    def __call__(self, url, **kw):
        self.calls.append(kw)
        if self.exc is not None:
            raise self.exc
        return mock.Mock(status_code=self.codes.pop(0) if self.codes else 204)


def _payload_png():
    """R210 round 2：Webhook 的 embed 降级版的图 = 分图 rank.png + curve.png（示例数据没有时间线 → 只有排名图）。"""
    rep = _rep()
    return P.with_images(rep, P.discord_payload(rep, "zh"), "zh")


def test_7_multipart_attachment_and_image():
    pl, files = _payload_png()
    assert [n for n, _b in files] == ["rank.png"] and pl["attachments"] == [{"id": 0, "filename": "rank.png"}]
    e1, e2 = pl["embeds"][0], pl["embeds"][1]
    assert e1 == {"color": e1["color"], "image": {"url": "attachment://rank.png"}}             # E1：只有图（信息条在图里）
    lines = e2["description"].split("\n")                                                    # E2：每人一行短评（没有曲线 → 没有图）
    assert len(lines) == 5 and lines[0].startswith("`1` 示例玩家：") and "image" not in e2 and e2["color"] == e1["color"]
    assert len(e2["description"]) <= 5 * 40 and "> " not in e2["description"]
    assert not any("author" in e or "AI" in json.dumps(e) for e in pl["embeds"])
    fp = _Post()
    with mock.patch.object(P.requests, "post", fp):
        ok, _ = P.post_discord(URL, pl, png=files)
    assert ok and len(fp.calls) == 1
    kw = fp.calls[0]
    assert kw["files"]["files[0]"][0] == "rank.png" and kw["files"]["files[0]"][2] == "image/png"
    sent = json.loads(kw["data"]["payload_json"])
    assert sent["attachments"][0]["filename"] == "rank.png" and sent["embeds"][0]["image"]["url"] == "attachment://rank.png"
    assert sent["allowed_mentions"] == {"parse": []}


def test_7_render_error_and_switch_off_send_plain_json():
    from seamstress import charts, score8
    rep = _rep()
    with mock.patch.object(charts, "render_rank", side_effect=RuntimeError("x")):
        pl, files = P.with_images(rep, P.discord_payload(rep, "zh"), "zh")
    assert files == [] and "attachments" not in pl and "image" not in pl["embeds"][0]
    first = pl["embeds"][0]["description"].split("\n")
    assert first[0].startswith("**胜利**") and (" · " + score8.disp_text(P.squad(rep)[0].total) + " · 「") in first[1] and first[1].endswith("」")   # 没有图 → 文字版带评分和短评
    pl2, files2 = P.with_images(rep, P.discord_payload(rep, "zh"), "zh", radar_on=False)   # discord_radar 关
    assert files2 == [] and "attachments" not in pl2
    with mock.patch.object(charts, "render_rank", return_value=b"\x89PNG" + b"0" * (1024 * 1024 + 1)):
        pl3, files3 = P.with_images(rep, P.discord_payload(rep, "zh"), "zh")
    assert files3 == [] and "image" not in pl3["embeds"][0]
    fp = _Post()
    with mock.patch.object(P.requests, "post", fp):
        assert P.post_discord(URL, pl, png=files)[0]
    assert "json" in fp.calls[0] and "files" not in fp.calls[0]


@pytest.mark.parametrize("code", [400, 413, 415])
def test_7_rejected_retries_plain_exactly_once(code, caplog):
    pl, png = _payload_png()
    fp = _Post(codes=(code, 204))
    caplog.set_level("INFO", logger="seamstress.postgame")
    with mock.patch.object(P.requests, "post", fp):
        ok, _ = P.post_discord(URL, pl, png=png)
    assert ok and len(fp.calls) == 2
    plain = fp.calls[1]["json"]
    assert "files" not in fp.calls[1] and "attachments" not in plain and all("image" not in e for e in plain["embeds"])
    assert "_plain" not in plain and "_plain" not in json.loads(fp.calls[0]["data"]["payload_json"])
    d = plain["embeds"][0]["description"].split("\n")
    assert d[0].startswith("**胜利**") and d[1].startswith("`1` **") and all(x.endswith("」") for x in d[1:6])       # 完整文字版：标题行 + 每人一行（行末短评）
    assert any(f"HTTP {code}" in r.getMessage() and "纯文字" in r.getMessage() for r in caplog.records)
    fp = _Post(codes=(code, code))
    with mock.patch.object(P.requests, "post", fp):
        ok, err = P.post_discord(URL, pl, png=png)
    assert not ok and err == f"HTTP {code}" and len(fp.calls) == 2          # 只重发一次


@pytest.mark.parametrize("code", [500, 502, 429, 401])
def test_7_server_errors_not_retried(code):
    pl, png = _payload_png()
    fp = _Post(codes=(code,))
    with mock.patch.object(P.requests, "post", fp):
        ok, err = P.post_discord(URL, pl, png=png)
    assert not ok and err == f"HTTP {code}" and len(fp.calls) == 1


@pytest.mark.parametrize("exc", [P.requests.ConnectionError("x"), P.requests.Timeout("t")])
def test_7_network_error_not_retried(exc):
    pl, png = _payload_png()
    fp = _Post(exc=exc)
    with mock.patch.object(P.requests, "post", fp):
        ok, err = P.post_discord(URL, pl, png=png)
    assert not ok and err.startswith("network") and len(fp.calls) == 1


def test_7_send_test_carries_image(tmp_path):
    import types
    cfg = types.SimpleNamespace(general={"language": "zh", "discord_radar": True})
    pg = P.PostGame(cfg, str(tmp_path / "h.json"))
    fp = _Post()
    with mock.patch.object(P.requests, "post", fp):
        assert pg.send_test(URL)[0]
    assert "files" in fp.calls[0]
    cfg.general["discord_radar"] = False
    fp = _Post()
    with mock.patch.object(P.requests, "post", fp):
        assert pg.send_test(URL)[0]
    assert "json" in fp.calls[0] and "files" not in fp.calls[0]


# ⑧ 最坏情况 embed 总长 ≤ 5900，有图时与无图时相同（image.url 不计入）
def test_8_compact_payload_stays_far_under_the_limit_with_images():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_postgame as TP
    for kind in ("bets", "fame"):
        rep, _full = TP._worst(kind, "zh")
        pl, files = P.with_images(rep, P.discord_payload(rep, "zh"), "zh")
        assert files and sum(P._embed_len(e) for e in pl["embeds"]) <= 2200 and len(pl["embeds"]) <= 4     # ui-spec A6：文字合计 ≤ 2200
        assert sum(e.get("description", "").count("\n") + 1 for e in pl["embeds"]) <= 40
        v2, f2 = P.webhook_v2(rep, "zh", {})
        texts = [c["content"] for box in v2["components"] for c in box["components"] if c["type"] == 10]
        assert sum(len(x) for x in texts) <= P.V2_TEXT_MAX and sum(1 + len(b["components"]) for b in v2["components"]) <= 40


# 过渡样式表（gate P6 条件 6）：radar.py 的颜色 / 线宽 / 虚线只从 RADAR_STYLE 取
def test_style_table_is_single_source():
    S = radar.RADAR_STYLE
    assert S["fill_alpha"] == 0.20 and S["stroke"] == 2.5 and S["eye_r"] == 3
    assert S["threads"][0] == "#7BA4F0" and len(set(S["threads"])) == 5      # 我的线 = --gwen（U1，G.6）
    src = open(radar.__file__, encoding="utf-8").read()
    i, j = src.index("RADAR_STYLE = {"), src.index("\n}\n", src.index("RADAR_STYLE = {"))
    outside = src[:i] + src[j:]
    assert not re.findall(r"#[0-9A-Fa-f]{6}\b", outside), "颜色只能写在 RADAR_STYLE 里"
    assert not re.findall(r"\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*\)", outside), "不要在表外写 RGB 元组"
    root = open(os.path.join(os.path.dirname(radar.__file__), "ui", "index.html"), encoding="utf-8").read()
    root = root.replace(" ", "")
    for key, tok in S["tok"].items():                                       # U1：每个颜色 = 唯一 :root 里那个 token 的值
        for hexv, name in zip(*((S[key], tok) if isinstance(tok, tuple) else ((S[key],), (tok,)))):
            v, seen = name, []                                              # 递归解析 var()（gate U1 Planner 条件 1e）
            while v.startswith("--"):
                assert v not in seen and len(seen) < 8, ("var() 循环", seen)
                seen.append(v)
                m = re.search(r"(?:^|[;{\s])" + re.escape(v) + r":(#[0-9A-Fa-f]{6}\b|var\((--[a-z0-9-]+)\))", root)
                assert m, v
                v = m.group(2) or m.group(1)
            assert v.upper() == hexv.upper(), (key, name, seen, v, hexv)
    assert S["tok"]["threads"] == ("--thread-me", "--thread-2", "--thread-3", "--thread-4", "--thread-5")
    assert S["bg"] == "#0D1430" and S["muted"] == "#9AA6CC" and S["gold"] == "#E8C77A"


def test_no_network_no_champion_art():
    src = open(radar.__file__, encoding="utf-8").read()
    assert "requests" not in src and "http" not in src.lower().replace("https://", "") and "champion_id" not in src
    with mock.patch.object(P.requests, "get", side_effect=AssertionError("no network")), \
            mock.patch.object(P.requests, "post", side_effect=AssertionError("no network")):
        assert radar.render(_rep(), None, "zh")[:4] == b"\x89PNG"


def test_fonts_via_ui_dir_frozen(tmp_path, monkeypatch):
    """字体路径走 ui_dir()（打包后 _MEIPASS）：① 存在时用它和它的字符表。"""
    d = tmp_path / "seamstress" / "ui" / "assets" / "fonts"
    d.mkdir(parents=True)
    sysf = radar.system_font()
    if not sysf:
        pytest.skip("no system CJK font")
    import shutil
    shutil.copy(sysf, d / "wenkai-subset.ttf")
    (d / "wenkai-subset.chars.txt").write_text("输出承伤ABC", encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    f, chars = radar.bundled_font()
    assert f == str(d / "wenkai-subset.ttf") and "输" in chars
    assert radar.render(_rep(), None, "zh")[:4] == b"\x89PNG"


# gate P7 条件 1（PM 的四条雷达修改）：实线、格温蓝边框、标题带 + "（我）"、更弱的网格
def test_p8_style_four_changes():
    S = radar.RADAR_STYLE
    assert "stroke_dash" not in S                                       # ① 数据多边形实线
    gold = {S["gold"].upper(), S["gold_hi"].upper(), "#8A6420"}         # --gold / --gold-hi / --gold-lo
    assert "gold_lo" not in S
    assert S["gwen"] == "#7BA4F0" and S["gwen_lo"] == "#3E5FAE"         # ② 我 --gwen，其他人 --gwen-lo
    assert S["gwen"].upper() not in gold and S["gwen_lo"].upper() not in gold
    assert S["border_dash"] == (6, 4) and S["border_w"] == 1.25 and S["border_inset"] == 8
    assert S["head_h"] == 40                                            # ③ 标题带
    assert S["grid_w"] <= 0.4 * S["stroke"] and S["grid_alpha"] <= 0.30 and S["grid_dash"] == (2, 4)   # ④
    assert S["spoke_w"] == 0.75
    src = open(radar.__file__, encoding="utf-8").read()
    assert "gold_lo" not in src and "NOTE[lang], S[\"font_note\"]" not in src.split("def _title_band")[0]


def _region(png, box):
    """裁出输出像素区域（box 用逻辑坐标），返回与纯底色不同的像素个数。"""
    im = Image.open(io.BytesIO(png)).convert("RGB")
    k = radar.OUT_SCALE
    crop = im.crop(tuple(int(v * k) for v in box))
    bg = radar._rgb(radar.RADAR_STYLE["bg"])
    panel = radar._rgb(radar.RADAR_STYLE["panel"])
    raw = crop.tobytes()
    pxs = (raw[i:i + 3] for i in range(0, len(raw), 3))
    return sum(1 for px in pxs if max(abs(px[i] - bg[i]) for i in range(3)) > 24
               and max(abs(px[i] - panel[i]) for i in range(3)) > 24)


def test_p8_title_band_and_me_marker_drawn():
    rep = _rep()
    ms = radar.members_for(rep)[:2]
    assert ms[0].me
    ms[0].name, ms[1].name = "Gw", "Gw"                                 # 两个面板名字一样长，只差"（我）"
    ms[0].mvp = ms[1].mvp = False
    png = radar.render(rep, ms, "zh")
    assert _region(png, (10, 6, 200, 36)) > 50                          # 标题带画了字
    # "（我）"紧跟在名字后面：我的面板这块有像素，同一位置在队友面板上是空的
    W = radar.RADAR_STYLE["panel_w"]
    me_box = (22 + 18 + 8 + 24, 40 + 22, 22 + 18 + 8 + 74, 40 + 22 + 18)     # U1：打包的文楷子集比系统字略宽，"Gw" 约 22px
    other_box = (W + me_box[0], me_box[1], W + me_box[2], me_box[3])
    assert _region(png, me_box) > 20 and _region(png, other_box) < 5
    png_en = radar.render(rep, ms, "en")
    assert _region(png_en, me_box) > 20


def test_p8_arena_note_and_no_bottom_note():
    rep = _rep()
    assert radar.TITLE == {"zh": "八维图", "en": "Eight stats"}                                          # R210：八边形
    assert radar.NOTE == radar.NOTE_LOBBY == {"zh": "", "en": ""}                                        # round 2：标题旁不写评分口径
    assert radar.ME_MARK == {"zh": "（我）", "en": " (me)"}
    a = radar.render(rep, None, "zh")
    # 本模式不适用的维度不画那根轴（斗魂 6 轴、大乱斗 7 轴），标题和说明跟着变
    assert radar.axes_for(rep) == [k for k in P.SIX if k not in rep.score8["na"]]
    rep.score8 = dict(rep.score8, na=["farm", "map"], profile="arena")
    assert radar.axes_for(rep) == [k for k in P.SIX if k not in ("farm", "map")]
    b = radar.render(rep, None, "zh")
    assert b and a != b


# gate P7 条件 4：存活为估算值时顶点写 "≈23:14"（与 E.9b 名次表 / 雷达 tooltip 一致）
def test_p8_estimated_survival_marked():
    assert radar._value_text("survive", 87, "ARAM", True) == "≈87"         # WS3：顶点写复合评分；R210：存活是独立一轴
    assert radar._value_text("survive", 87, "ARAM", False) == "87"
    assert radar._value_text("map", 31, "CLASSIC", True) == "31"
    rep = _rep()
    rep.mode = "ARAM"
    a = radar.render(rep, None, "zh")
    for p in rep.players:
        p.s.pop("TOTAL_TIME_SPENT_DEAD", None)
    assert any(P.dead_estimated(p) for p in rep.mine)
    b = radar.render(rep, None, "zh")
    assert a != b and b[:4] == b"\x89PNG"


def test_p9_diag_line(monkeypatch):
    """F.1 v6：诊断输出 `radar: ok | <错误>`（P9，gate P8 条件 10），并且接进了 app 的 diag。"""
    from seamstress import radar as R
    assert R.diag() == "radar: ok"

    def boom(*a, **k):
        raise RuntimeError("font broke")
    monkeypatch.setattr(R, "render", boom)
    assert R.diag() == "radar: RuntimeError: font broke"
    monkeypatch.setattr(R, "render", lambda *a, **k: None)
    assert R.diag().startswith("radar: ") and R.diag() != "radar: ok"
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "seamstress", "app.py"),
               encoding="utf-8").read()
    assert "lines.append(radar.diag())" in src


def test_recap_radar_parity():
    """gate U1 条件 3：ui/recap.js 的雷达与 radar.RADAR_STYLE 同一份数值（线宽 / 填充 / 针眼 / 网格 / 最小半径 / token）。"""
    src = open(os.path.join(os.path.dirname(radar.__file__), "ui", "recap.js"), encoding="utf-8").read()
    m = re.search(r"= /\*parity\*/(.*?)/\*end\*/", src, re.S)
    assert m, "recap.js 缺少 /*parity*/ … /*end*/ 块"
    js = json.loads(m.group(1))
    S = radar.RADAR_STYLE
    for k in ("stroke", "fill_alpha", "eye_r", "eye_w", "grid_alpha", "grid_w", "spoke_w", "min_r"):
        assert js[k] == pytest.approx(S[k]), k
    assert tuple(js["grid_dash"]) == tuple(S["grid_dash"])
    assert tuple(js["rings"]) == pytest.approx(tuple(S["rings"]))      # Amendment 7 / gate U2 第 6 条
    assert tuple(js["tok"]["threads"]) == tuple(S["tok"]["threads"])
    for k in ("muted", "bg_deep", "text", "gold"):
        assert js["tok"][k] == S["tok"][k], k
    assert "dash" not in {k for k in js if k != "grid_dash"}
    assert js["min_r"] == P.six_norm.__defaults__[0]


def test_radar_rings_and_eye_w_come_from_table():
    """Amendment 7 / gate U2 第 6 条：radar.py 读 RADAR_STYLE 的 rings / eye_w，不再写死。"""
    src = open(radar.__file__, encoding="utf-8").read()
    assert 'for ring in S["rings"]' in src
    assert "(0.25, 0.5, 0.75, 1.0):" not in src.split("RADAR_STYLE = {")[1].split("\n}\n", 1)[1]
    assert 'S["eye_w"]' in src and "round(s(1.2))" not in src
    assert len(radar.RADAR_STYLE["rings"]) == 4 and radar.RADAR_STYLE["rings"][-1] == 1.0
