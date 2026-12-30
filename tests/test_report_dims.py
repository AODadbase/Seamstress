"""报告反馈 1218 · 方案乙（George 2026-12-19 选定）：Discord 横版整卡每人两列维度条 + 右栏本队雷达叠图 + 轮换 GIF；
发到 Discord 的图不出现第一人称（me_mark=False）；「全场排名」文字粗体 = 发送者所在一方；图下署名写在文字里。

只用 Pillow（CI 不装 numpy）。对局夹具：r210_sim seed 3 胜 / seed 5 负（峡谷，有曲线）、ws3_games 大乱斗 / 斗魂。"""
from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import ws3_games as G  # noqa: E402
from seamstress import charts as C, discord_bot as D, postgame as P  # noqa: E402
from tests import r210_sim as SIM  # noqa: E402

PIL = pytest.importorskip("PIL")
from PIL import Image, ImageChops  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIMS = {"dims": True, "me_mark": False}


def rift(seed: int, win: bool):
    g = SIM.simulate(seed=seed, v5=True, win100=win)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": None})
    P.assign_titles(rep)
    return rep


def mode(seed: int, m: str):
    rep = G.game(seed, m)
    P.assign_titles(rep)
    for i, p in enumerate(rep.players):
        p.puuid = p.puuid or f"pu-{i}"
    return rep


@pytest.fixture(scope="module")
def reps():
    return {"win": rift(3, True), "lose": rift(5, False), "aram": mode(7, "ARAM"), "arena": mode(3, "CHERRY")}


def rows_of(rep, lang="zh"):
    return C.rank_rows_from_report(rep, "all" if rep.mode == "CHERRY" else "mine", lang)


def curve_of(rep):
    return None if rep.mode in ("CHERRY", "ARAM") else P.curve_of(rep)


def render(rep, lang="zh", motion="", **kw):
    info: dict = {}
    png = C.render_card(rows_of(rep, lang), C.head_from_report(rep, lang), lang, curve_of(rep), "wide", info, motion=motion,
                        **dict(DIMS, **kw))
    return png, info


def canvas(rep, lang="zh", **kw):
    """_card_wide 的画布（量几何用）。"""
    return C._card_wide(rows_of(rep, lang), C.head_from_report(rep, lang), lang, curve_of(rep), skin=False,
                        **dict({"dims": True, "team": True}, **kw))


def texts(monkeypatch):
    got = []
    t0 = C._Cv.text

    def text(self, x, y, s, u, fill, *a, **k):
        got.append((str(s), tuple(fill)))
        return t0(self, x, y, s, u, fill, *a, **k)
    monkeypatch.setattr(C._Cv, "text", text)
    return got


# ================================================================ 版式 / 高度
def test_heights_and_pitch_constant(reps, monkeypatch):
    """行距只有一个常量（DIM_PITCH，PM 定档后只改它）：每档差 1u → 5 人 × 4 行 = 整卡差 20u。13u ≈ 640u（George 的目标）。
    各模式都在 dims.max_h 以内，不会因为维度条退回去掉短评 / 文字版。"""
    rep = reps["win"]
    hs = {}
    for p in (13, 14, 15):
        monkeypatch.setitem(C.S["wide"]["dims"], "pitch", p)
        hs[p] = canvas(rep)[2]
    assert hs[14] - hs[13] == hs[15] - hs[14] == 20 and hs[13] <= 645
    monkeypatch.setitem(C.S["wide"]["dims"], "pitch", C.DIM_PITCH)
    for k, rep in reps.items():
        png, info = render(rep)
        assert png and info["h"] <= C.S["wide"]["dims"]["max_h"], k
        assert info["comment_rows"] == len([r for r in rows_of(rep) if r["mine"] and r.get("comment")]), k


def test_dims_bars_two_columns_gold_is_team_best(monkeypatch):
    """每条：维度名 | 条 | 显示分；两列列优先（8 维 4 + 4，7 维 4 + 3，6 维 3 + 3）；金色 = 本队该维最高（并列都金），
    读不到的维 = 点线 + 「–」。"""
    axes = ["kda", "dmg", "tank", "farm", "support", "cc", "survive"]
    six = [{"kda": 80, "dmg": 50, "tank": 50, "farm": 40, "support": 70, "cc": 20, "survive": 60},
           {"kda": 60, "dmg": 50, "tank": 30, "farm": 90, "support": 10, "cc": 20, "survive": 70},
           {"kda": 20, "dmg": 10, "tank": 95, "farm": 40, "support": 10, "cc": 10}]
    rows = [C._row(f"P{i}", "Lux", "MIDDLE", "t", 50, i + 1, 10, False, False, True, s, {}) for i, s in enumerate(six)]
    d = C.dims_cfg(rows, {"axes": axes}, "zh")
    got = texts(monkeypatch)
    gold = C._rgb(C.S["gold"])
    for r in rows:
        cv = C._Cv(300, 80, "surface3")
        got.clear()
        res = C._dimbars(cv, r, d, 42, 4, cv.face, "zh")
        labels = [s for s, _f in got if s in C.DIM_LABEL["zh"].values()]
        assert labels == [C.DIM_LABEL["zh"][a] for a in axes]
        vals = [(s, f) for s, f in got if s not in labels]
        assert len(vals) == len(axes)
        for ax, (s, f) in zip(axes, vals):
            best = max(x.get(ax, -1) for x in six)
            if ax not in r["six"]:
                assert s == "–" and f != gold
            else:
                assert (f == gold) == (r["six"][ax] == best), (r["name"], ax)
        assert res["spare"] is not None and res["box"][3] - res["box"][1] == d["pitch"] * 4


def test_right_column_curve_then_radar_aram_radar_then_best(reps):
    """峡谷：右栏领先曲线定高（不随左栏拉长），下面是雷达；大乱斗没有曲线：雷达 + 「各维本队最高」名单。斗魂：不画雷达。"""
    cv, _w, h, _ = canvas(reps["win"])
    d = C.S["wide"]["dims"]
    assert cv.radar["box"][1] >= C.S["wide"]["body_y"] + d["curve_h"] and cv.radar["box"][3] <= h
    assert cv.radar["box"][0] >= C.S["wide"]["curve_col"][0] - 4 and cv.radar["box"][2] <= C.WIDE_W - 6
    cv, _w, h, _ = canvas(reps["aram"])
    assert cv.radar["box"][1] < C.S["wide"]["body_y"] + 20 and len(cv.radar["axes"]) == 7
    cv, *_ = canvas(reps["arena"])
    assert not hasattr(cv, "radar") and all(s["dims"] for s in cv.row_slots)


def test_radar_static_top_is_team_first(reps):
    """静态图 / GIF 第 0 帧置顶本队总分最高者（行顺序第一个计分的人 = 本队第 1 名）；每人颜色 = 整卡身份色。"""
    for k in ("win", "lose", "aram"):
        cv, *_ = canvas(reps[k])
        rd = cv.radar
        assert rd["rows"][rd["top"]]["rank"] == 1 and rd["rows"][rd["top"]]["scored"]
        assert [r["color"] for r in rd["rows"]] == [r["color"] for r in rows_of(reps[k]) if r["mine"]]


def test_english_labels_and_role_abbr(reps, monkeypatch):
    """英文：维度名三个字母、维度名列 34u；分路缩写 Sup / Jg / Mid / Bot / Top。"""
    got = texts(monkeypatch)
    canvas(reps["win"], "en")
    s = [x for x, _f in got]
    assert {"DMG", "TNK", "ECO", "SRV"} <= set(s) and "TANK" not in s and "SURV" not in s
    roles = [x.split(" · ")[-1] for x in s if " · " in x and x.split(" · ")[-1] in C.ROLE_ABBR["en"].values()]
    assert roles and set(roles) <= {"Sup", "Jg", "Mid", "Bot", "Top"}
    assert C.S["wide"]["dims"]["lab_w"]["en"] == 34


# ================================================================ 不出现第一人称（me_mark）
def test_no_first_person_on_discord_images(reps, monkeypatch):
    """me_mark=False：整卡、每人走势、单人雷达卡都没有「我」布标、薰衣草标记条、格温蓝名字 / 虚线评分条；曲线栏写「本队」。
    本机小窗（默认 me_mark=True）照旧有「我」。"""
    rep = reps["win"]
    assert any(r["me"] for r in rows_of(rep))
    got = texts(monkeypatch)
    render(rep)
    s = [x for x, _f in got]
    assert not any("我" in x for x in s) and "领先曲线 · 本队 − 敌方" in s and "本队" in s
    assert C._rgb(C.S["gwen_hi"]) not in [f for _x, f in got]
    png, _ = render(rep)
    im = Image.open(io.BytesIO(png)).convert("RGB")
    lav = C._rgb(C.S["lavender"])
    assert not any(c == lav for _n, c in im.getcolors(im.width * im.height) or []), "no lavender marker bar"
    got.clear()
    L = C.trend_layers(C.rank_rows_from_report(rep, "all", "zh"), P.curve_of(rep), "zh", me_mark=False)
    assert not any("我" in x for x, _f in got) and "本队平均" in [ln["name"] for ln in L["view"]["lines"]]
    opts = C.trend_options(L["view"], "zh")
    assert not any("我" in o["label"] + o["description"] for o in opts)
    assert "我" not in C.trends_alt(C.rank_rows_from_report(rep, "all", "zh"), P.curve_of(rep), "zh", me_mark=False)
    got.clear()                                                                     # 本机小窗：照旧
    C.render_card(rows_of(rep), C.head_from_report(rep, "zh"), "zh", P.curve_of(rep), "wide", {})
    assert "我" in [x for x, _f in got]


def test_bundle_images_have_no_me(reps, monkeypatch):
    """机器人整包（主消息整卡 / 走势 / 下拉回执的雷达卡）出图时不带「我」；alt 文字也不带。"""
    rep = reps["win"]
    got = texts(monkeypatch)
    b = D.bundle(rep, {"discord_mode": "official", "language": "zh", "discord_official_channel_id": "234567890123456789"})
    assert b["images"].get("card") and b["players"][0]["png"]
    assert not any(x in ("我", "我方", "我方平均") or "（我）" in x for x, _f in got)
    assert "（我）" not in json.dumps(b["message"], ensure_ascii=False)


# ================================================================ GIF：雷达轮换 + 字标扫光
def frames(gif: bytes) -> list:
    im = Image.open(io.BytesIO(gif))
    out = []
    for i in range(im.n_frames):
        im.seek(i)
        out.append((im.convert("RGB"), im.info.get("duration")))
    return out


def test_spin_plan():
    """5 人：一圈 25 s；每人一帧停留（不写重复帧）、过渡 3 帧 × 60 ms；字标等距扫两遍（扫完停约 11.5 s），都在停留段里。"""
    plan = C.spin_plan(5, 4, 0, 18, True)
    assert sum(d for *_x, d in plan) == 5 * C.SPIN["seg"]
    holds = [(e, d) for e, t, d in plan if d >= 1000]
    tops = [max(e, key=e.get) for e, _d in holds]
    assert [k for i, k in enumerate(tops) if not i or tops[i - 1] != k] == [0, 1, 2, 3, 4]   # 扫光可把一段停留切成两截
    assert all(d == 60 for e, t, d in plan if e and len(e) == 2)
    sweep = [i for i, (_e, t, _d) in enumerate(plan) if t is not None]
    assert len(sweep) == 36 and all(plan[i][2] == C.MARK["frame_ms"] == 40 for i in sweep)
    starts = [i for i in sweep if plan[i - 1][1] is None]
    assert len(starts) == 2 and all(len(plan[i][0]) == 1 for i in sweep)            # 扫光时雷达不在过渡
    t_at = [sum(d for *_x, d in plan[:i]) for i in starts]
    gaps = [(t_at[1] - t_at[0]), 5 * C.SPIN["seg"] - t_at[1] + t_at[0]]
    assert min(gaps) - 18 * 40 >= 9000 and abs(gaps[0] - gaps[1]) <= 600            # 两遍扫光大致等距（不是 10 s / 15 s）
    four = C.spin_plan(4, 4, 0, 18, True)                                            # 4 人 20 s：也扫两遍，不会停 19 s
    assert sum(1 for i, (_e, t, _d) in enumerate(four) if t is not None and four[i - 1][1] is None) == 2
    for n in (2, 3, 4):
        assert sum(d for *_x, d in C.spin_plan(n, 4, 0, 18, True)) == n * C.SPIN["seg"]
    one = C.spin_plan(0, 4, 0, 18, True)                                             # 没有雷达：扫一遍、停 10 s
    assert one[-1][2] >= C.MARK["hold_ms"] and all(e is None for e, *_x in one)


@pytest.mark.parametrize("key,lang", [("win", "zh"), ("lose", "zh"), ("aram", "zh"), ("arena", "zh"), ("win", "en")])
@pytest.mark.usefixtures("spin_on")                    # 只有雷达轮换才有的行为（RADAR_SPIN，见 conftest.spin_on）
def test_gif_size_frame0_and_motion_regions(reps, key, lang):
    """GIF ≤ postgame.IMG_MAX（1 MB）且默认档（不减帧、×3）就放得下；第 0 帧 = 静态 PNG（量化误差内）；
    之后每一帧和第 0 帧的差别只在雷达框和字标框里；一圈时长 = 人数 × 5 s。"""
    png, info = render(reps[key], lang, motion="gif")
    gif = info["motion"]
    assert gif and len(gif) <= P.IMG_MAX and info["gif"]["plan"] == 0 and info["gif"]["scale"] == 3, info["gif"]
    fr = frames(gif)
    st = Image.open(io.BytesIO(png)).convert("RGBA")
    solid = st.getchannel("A").point(lambda v: 255 if v > 250 else 0)
    d0 = ImageChops.multiply(ImageChops.difference(fr[0][0], st.convert("RGB")).convert("L"), solid)
    assert d0.getextrema()[1] <= 64
    cv, *_ = canvas(reps[key], lang)
    n = len([r for r in rows_of(reps[key], lang) if r["mine"] and r["scored"]]) if hasattr(cv, "radar") else 0
    assert sum(d for _f, d in fr) == (n * C.SPIN["seg"] if n >= 2 else sum(d for *_x, d in C.spin_plan(0, 4, 0, 18, True)))
    allowed = Image.new("L", fr[0][0].size, 255)
    k = C.SCALE
    if hasattr(cv, "radar"):
        x0, y0, x1, y1 = cv.radar["box"]
        allowed.paste(0, (x0 * k, y0 * k, x1 * k, y1 * k))
    # 字标那一块（页眉左半；胜利字标的外发光呼吸会拖到页眉底下 1–2u，和现网一样）
    allowed.paste(0, (0, 0, round(C.WIDE_W / 2 * k), round((C.S["wide"]["body_y"] + 2) * k)))
    for im, _d in fr[1:]:
        diff = ImageChops.difference(im, fr[0][0]).convert("L").point(lambda v: 255 if v > 0 else 0)
        assert ImageChops.multiply(diff, allowed).getbbox() is None


def test_gif_fallback_trims_frames_then_scale(reps):
    """超过上限：先减帧（过渡 2 帧、扫光 1 次、扫光 9 帧），再 ×2 导出；都放不下 → None（只发静态图）。"""
    rep = reps["win"]
    png, info = render(rep, motion="gif")
    cv = None
    t0 = C._result_mark

    def grab(c, *a):
        nonlocal cv
        cv = c
        return t0(c, *a)
    C._result_mark = grab
    try:
        render(rep)
    finally:
        C._result_mark = t0
    full = len(info["motion"])
    g, inf = C._motion_gif(cv, budget=full - 1)
    assert g and len(g) <= full - 1 and inf["plan"] >= 1
    g2, inf2 = C._motion_gif(cv, budget=1)
    assert g2 is None and inf2["plan"] == len(C.SPIN["fallback"]) - 1


# ================================================================ Discord 文字
def test_board_text_bold_team_and_legend(reps):
    """「全场排名」：开头一行小字图例写明粗体是谁的一方（发送者名字，已转义），本队名字加粗，敌方常规 + （敌）；没有第一人称。"""
    rep = reps["win"]
    me = P.sender(rep)
    me_name = me.name
    me.name = "*Sona*_x#TAG"
    try:
        s = D.board_text(rep, "zh")
    finally:
        me.name = me_name
    lines = s.split("\n")
    assert lines[0] == "**全场排名**" and lines[1] == "-# **粗体** = \\*Sona\\*\\_x 所在一方"
    every = C.rank_rows_from_report(rep, "all", "zh")
    for r, ln in zip(every, lines[2:]):
        nm = P.name_text(r["name"] if r["name"] != me_name else "*Sona*_x#TAG")
        assert (f"**{nm}**" in ln) == r["mine"] and ("（敌）" in ln) == (not r["mine"])
    assert "我" not in s and "你" not in s
    en = D.board_text(rep, "en")
    assert en.startswith("**Full ranking**\n-# **Bold** = ") and "'s team" in en.split("\n")[1]


def test_sign_line_and_webhook_v2(reps):
    """图下署名写在文字里（-# 小字，发送者本局召唤师名，去 #TAG、转义）；云端（没有发送者）不写。Webhook V2：不再带维度对比图
    和各维最高，Container B 标题 = 全场排名。"""
    rep = reps["win"]
    assert P.sent_line(rep, "zh") == f"-# 由 {P.name_text(P.sender(rep).name)} 的 Seamstress 发出"
    assert P.sent_line(rep, "en").startswith("-# Sent from ")
    payload, files = P.webhook_v2(rep, "zh", {})
    names = [n for n, _b in files]
    assert not any(n.startswith("matrix") for n in names) and names[0].startswith("card-") and names[0].endswith(".gif")
    a, b = payload["components"][0]["components"], payload["components"][1]["components"]
    assert {"type": 10, "content": P.sent_line(rep, "zh")} in a
    assert b[0]["content"].startswith("**全场排名**\n-# **粗体** = ") and len(b) == 1
    me = P.sender(rep)
    me.me = False
    try:
        assert P.sent_line(rep, "zh") == ""
    finally:
        me.me = True


def test_bet_button_and_board_button_labels(reps):
    rep = reps["win"]
    for lang, board, bet in (("zh", "全场排名", "押注"), ("en", "Full ranking", "Bets")):
        m = D.message(rep, lang, images=("card", "trends"), extra=True)
        labels = [c["label"] for row in m["components"][0]["components"] if row.get("type") == 1
                  for c in row["components"] if c.get("type") == 2]
        assert labels[:2] == [board, bet] and not any("对比" in x or "Ratings" in x for x in labels)


# ================================================================ 端到端：官方机器人 Link 白名单 + 短评晚到换图
NODE = shutil.which("node")
CHECK = """
import {pathToFileURL} from "node:url";
import {readFileSync} from "node:fs";
const {linkMessage} = await import(pathToFileURL(process.argv[1]).href);
const msgs = JSON.parse(readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(msgs.map(m => linkMessage(m))));
"""


def _urls(o):
    if isinstance(o, dict):
        if isinstance(o.get("media"), dict):
            yield str(o["media"].get("url") or "")
        for v in o.values():
            yield from _urls(v)
    elif isinstance(o, list):
        for v in o:
            yield from _urls(v)


@pytest.mark.skipif(not NODE, reason="no node")
def test_link_whitelist_takes_new_card_gif_post_and_edit(reps, monkeypatch):
    """官方机器人（Authorization: Link）：带新整卡 GIF（维度条 + 雷达轮换）和署名小字的主消息、短评晚到时 /discord/edit 的
    换图消息都过得了中转的 linkMessage() 白名单；换进去的 cardcm 是 GIF、≤ IMG_MAX，整个请求 ≤ 中转 POST_MAX（8 MB）。"""
    rep = reps["win"]
    g = {"discord_mode": "official", "discord_link_key": "ab" * 16, "language": "zh",
         "discord_official_channel_id": "234567890123456789"}
    relay = "https://relay.example.workers.dev"
    monkeypatch.setattr(D.config_mod, "discord_relay", lambda _g: relay)
    data = D.bundle(rep, dict(g), player_images=False)
    gif = base64.b64decode(data["motion"])
    assert gif[:6] in (b"GIF89a", b"GIF87a") and len(gif) <= P.IMG_MAX
    post = D._for_relay(relay, dict(data), caps={"v": 5, "gif": True})
    assert any(u.endswith("/card.gif") for u in _urls(post["message"]))
    assert len(json.dumps(post)) <= 8 * 1024 * 1024
    sent = {}

    class R:
        def __init__(self, j, code=200):
            self._j, self.status_code = j, code

        def json(self):
            return self._j

    class S:
        def get(self, url, timeout=0):
            return R({"discord": True, "discord_v": 5, "discord_gif": 1, "discord_late": 1})

        def post(self, url, json=None, timeout=0, headers=None):
            sent.update(url=url, body=json, auth=(headers or {}).get("Authorization"))
            return R({"ok": True})
    ok, err = D.edit(dict(g), rep, {"id": "345678901234567890", "key": "c" * 24, "v": 5}, session=S())
    assert ok, err
    body = sent["body"]
    assert sent["url"] == relay + "/discord/edit" and sent["auth"] == "Link " + "ab" * 16
    card = base64.b64decode(body["card"])
    assert card[:3] == b"GIF" and len(card) <= P.IMG_MAX and len(json.dumps(body)) <= 8 * 1024 * 1024
    assert any(u.endswith("/cardcm.gif") for u in _urls(body["message"]))
    assert P.sent_line(rep, "zh") in json.dumps(body["message"], ensure_ascii=False)
    r = subprocess.run([NODE, "--input-type=module", "-e", CHECK, os.path.join(ROOT, "relay", "src", "index.js")],
                       input=json.dumps([post["message"], body["message"]]), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-2000:]
    for name, msg, got in zip(("post", "edit"), (post["message"], body["message"]), json.loads(r.stdout)):
        assert got is not None, f"Link whitelist rejects the {name} message"
        assert sorted(_urls(got)) == sorted(_urls(msg))
        assert any(c.get("type") == 10 and c["content"].startswith("-# 由 ") for c in got["components"][0]["components"]), name


# ================================================================ reviewer 小修（2026-12-19）
def test_gold_needs_three_scored_teammates(reps):
    """金条 = 本队该维最高，只在本队计分人数 ≥ 3 时标：斗魂两人队、只有一两人计分的队不上金（两个人里「最高」没信息量）。"""
    axes = ["kda", "dmg", "tank"]
    six = [{"kda": 80, "dmg": 50, "tank": 50}, {"kda": 60, "dmg": 70, "tank": 30}, {"kda": 20, "dmg": 10, "tank": 95}]
    rows = [C._row(f"P{i}", "Lux", "MIDDLE", "t", 50, i + 1, 10, False, False, True, s, {}) for i, s in enumerate(six)]
    assert C.dims_cfg(rows, {"axes": axes}, "zh")["tops"] == {"kda": 80, "dmg": 70, "tank": 95}
    assert C.dims_cfg(rows[:2], {"axes": axes}, "zh")["tops"] == {}
    rows[2] = dict(rows[2], scored=False)                                    # 三人里只有两人计分 → 也不上金
    assert C.dims_cfg(rows, {"axes": axes}, "zh")["tops"] == {}
    ar = reps["arena"]
    d = C.dims_cfg(rows_of(ar), C.head_from_report(ar, "zh"), "zh")
    assert len([r for r in rows_of(ar) if r["mine"]]) == 2 and d["tops"] == {}
    gold = C._rgb(C.S["gold"])
    got = []
    t0 = C._Cv.line

    def line(self, x0, y0, x1, y1, fill, *a, **k):
        got.append(tuple(fill))
        return t0(self, x0, y0, x1, y1, fill, *a, **k)
    C._Cv.line = line
    try:
        canvas(ar)
    finally:
        C._Cv.line = t0
    assert gold not in got                                                   # 斗魂整卡：维度条一根金条都没有
    w = C.dims_cfg(rows_of(reps["win"]), C.head_from_report(reps["win"], "zh"), "zh")
    assert w["tops"]                                                         # 五人队照旧


@pytest.mark.usefixtures("spin_on")                    # 只有雷达轮换才有的行为（RADAR_SPIN，见 conftest.spin_on）
def test_gif_tier_jump_estimates_and_bounded_encodes(reps, monkeypatch):
    """超过上限不逐档重编码：按第 0 档逐帧字节估算，直接跳到第一个估计放得下的档；估错再直接最省档。最坏 3 次编码。
    估算和实测差 ≤ 8 %（峡谷 5 人，每一档）。"""
    png, info = render(reps["win"], motion="gif")
    grab = {}
    t0 = C._motion_gif

    def mg(c, budget=C.MAX_BYTES):
        grab["cv"] = c
        return t0(c, budget)
    monkeypatch.setattr(C, "_motion_gif", mg)
    render(reps["win"], motion="gif")
    monkeypatch.undo()
    cv = grab["cv"]
    full = info["gif"]["bytes"]
    order = [i for i, r in enumerate(cv.radar["rows"]) if r["scored"]]
    tiers = C.SPIN["fallback"]
    plans = [C.spin_plan(len(order), t["tr"], t["sweeps"], t["sweep_n"], True) for t in tiers]
    kinds: list = []
    data = C._gif_encode(cv, plans[0], order, tiers[0]["scale"], kinds)
    assert len(data) == full
    sizes = C._gif_frame_bytes(data)
    assert sizes and len(sizes) == len(kinds) == info["gif"]["frames"] and sum(sizes) < len(data)
    real = {}
    for k in range(1, len(tiers)):
        real[k] = len(C._gif_encode(cv, plans[k], order, tiers[k]["scale"]))
        est = C.gif_estimate(kinds, sizes, full, tiers[0]["scale"], plans[k], tiers[k]["scale"])
        assert abs(est / real[k] - 1) <= 0.08, (k, est, real[k])
    calls = []
    e0 = C._gif_encode

    def enc(*a, **k):
        calls.append(a[3])
        return e0(*a, **k)
    monkeypatch.setattr(C, "_gif_encode", enc)
    for k in (2, 3, 5):                                                      # 小预算模拟：预算刚好放得下第 k 档
        calls.clear()
        g, inf = C._motion_gif(cv, budget=real[k] + 1000)
        assert g and len(g) <= real[k] + 1000 and inf["encodes"] == len(calls) <= 3, (k, inf)
        assert inf["plan"] >= k - 1 and inf["encodes"] == 2 or inf["plan"] == len(tiers) - 1, (k, inf)
    calls.clear()
    g, inf = C._motion_gif(cv, budget=1)                                     # 什么都放不下：第 0 档 → 最省档 → 静态
    assert g is None and inf["encodes"] == len(calls) == 2 and inf["plan"] == len(tiers) - 1


def test_unscored_row_has_no_dims_block(reps):
    """没计分的行不画维度块（不画 8 条点线 + 「–」），行高也不加。"""
    rows = [dict(r) for r in rows_of(reps["win"])]
    rows[1]["scored"] = False
    head = C.head_from_report(reps["win"], "zh")
    cv, _w, h, _ = C._card_wide(rows, head, "zh", P.curve_of(reps["win"]), skin=False, dims=True, team=True)
    sl = cv.row_slots
    un = next(s for s in sl if not s["row"]["scored"])
    assert un["dims"] is None and un["spare"] is None
    assert un["box"][3] - un["box"][1] == un["info"][1] - un["info"][0]      # 行 = 信息区，没有维度块
    assert all(s["dims"] for s in sl if s["row"]["scored"])
    full = canvas(reps["win"])[0].row_slots                                 # 左栏：最后一行的底比全计分时高出 ≥ 一块维度条
    assert full[-1]["box"][3] - sl[-1]["box"][3] >= C.dims_height(C.dims_cfg(rows, head, "zh"))


def test_arena_team_block_has_no_lavender_on_discord(reps):
    """斗魂我方块左侧的竖条：发到 Discord（me_mark 关）是中性银、没有薰衣草（「我」的颜色）；本机小窗照旧薰衣草。"""
    rep = reps["arena"]
    lav, sil = C._rgb(C.S["lavender"]), C._rgb(C.S["silver"])
    for kw, want in ((DIMS, False), ({}, True)):
        got = []
        t0 = C._Cv.rect

        def rect(self, x0, y0, x1, y1, fill, *a, **k):
            got.append(tuple(fill)[:3])
            return t0(self, x0, y0, x1, y1, fill, *a, **k)
        C._Cv.rect = rect
        try:
            C.render_card(rows_of(rep), C.head_from_report(rep, "zh"), "zh", None, "wide", {}, **kw)
        finally:
            C._Cv.rect = t0
        assert (lav in got) == want, kw
        if not want:
            assert sil in got, kw


def test_radar_transition_frames_all_visible():
    """换人过渡：每一帧（含落定帧）都比上一帧至少多走 0.15，单调、慢起慢收；2 帧档的中间帧在 0.4–0.7。"""
    for tr in (4, 3):
        ts = [0.0] + [C.trans_t(j, tr) for j in range(1, tr)] + [1.0]
        steps = [b - a for a, b in zip(ts, ts[1:])]
        assert min(steps) >= 0.15, (tr, ts)
    ts = [0.0] + [C.trans_t(j, 4) for j in range(1, 4)] + [1.0]
    steps = [b - a for a, b in zip(ts, ts[1:])]
    assert steps[0] < max(steps) and steps[-1] < max(steps)
    assert 0.4 <= C.trans_t(1, 2) <= 0.7
    plan = C.spin_plan(5, 4, 0, 18, True)
    mids = [e for e, _t, _d in plan if e and len(e) == 2]
    assert len(mids) == 15 and all(round(max(e.values()) + min(e.values()), 6) == 1 for e in mids)


def test_board_text_embed_has_no_small_marker(reps):
    """embed 回退路径（discord_payload / discord_full）里不用 `-# `（旧客户端显示字面 -#）：图例 / 末行改斜体；组件 V2 照旧 -#。"""
    rep = reps["win"]
    s = P.board_text(rep, "zh", small=False)
    assert "-#" not in s and s.split("\n")[0].startswith("_**粗体** = ") and s.split("\n")[0].endswith("_")
    assert P.board_text(rep, "zh").split("\n")[0].startswith("-# **粗体** = ")
    es = P.discord_payload(rep, "zh")
    es = es.get("embeds", es) if isinstance(es, dict) else es
    board = [e for e in es if e.get("title") == P.DTEXT["zh"]["board_title"]]
    assert board and "-#" not in board[0]["description"]
    payload, _f = P.webhook_v2(rep, "zh", {})
    assert payload["components"][1]["components"][0]["content"].startswith("**全场排名**\n-# ")


def test_local_webp_keeps_its_own_rhythm(reps, monkeypatch):
    """本机小窗 webp（_motion）的节奏独立于 Discord GIF：扫光 45 ms/帧、扫完停 1.8 s（main 原值）；改 MARK 的 GIF 节奏不影响它。"""
    assert (C.MARK_LOCAL["frame_ms"], C.MARK_LOCAL["hold_ms"]) == (45, 1800)
    assert C.MARK["hold_ms"] == 10000
    rep = reps["win"]
    monkeypatch.setitem(C.MARK, "hold_ms", 12345)
    monkeypatch.setitem(C.MARK, "frame_ms", 30)
    info: dict = {}
    seen = []
    s0 = Image.Image.save

    def save(self, fp, format=None, **kw):
        if format == "WEBP":
            seen.append(list(kw["duration"]))
        return s0(self, fp, format, **kw)
    monkeypatch.setattr(Image.Image, "save", save)
    C.render_card(rows_of(rep), C.head_from_report(rep, "zh"), "zh", P.curve_of(rep), "wide", info, motion="webp")
    assert info["motion"] and len(seen) == 1
    durs = seen[0]
    assert durs[-1] == 1800 and set(durs[:-1]) == {45}, durs


def test_gif_carry_only_on_passing_frames(reps, monkeypatch):
    """近色沿用（GIF_CARRY）只用在一闪而过的帧上：每个停留 ≥ 1 s 的帧和不沿用时逐像素相同；过渡 / 扫光帧误差 ≤ GIF_CARRY。"""
    grab = {}
    t0 = C._motion_gif

    def mg(c, budget=C.MAX_BYTES):
        grab["cv"] = c
        return None, None
    monkeypatch.setattr(C, "_motion_gif", mg)
    render(reps["win"], motion="gif")
    monkeypatch.undo()
    cv = grab["cv"]
    order = [i for i, r in enumerate(cv.radar["rows"]) if r["scored"]]
    plan = C.spin_plan(len(order), 4, 0, 18, True)
    with_carry = C._gif_encode(cv, plan, order, 3)
    thr = C.GIF_CARRY
    assert thr > 0
    monkeypatch.setattr(C, "GIF_CARRY", 0)
    exact = C._gif_encode(cv, plan, order, 3)
    assert len(with_carry) < len(exact)

    def timeline(g):
        out, t = [], 0
        for im, d in frames(g):
            out.append((t, d, im))
            t += d
        return out
    ex = timeline(exact)

    def at(ms):
        return next(im for a, d, im in ex if a <= ms < a + d)
    holds = 0
    for a, d, im in timeline(with_carry):
        diff = ImageChops.difference(im, at(a)).getextrema()
        worst = max(hi for _lo, hi in diff)
        if d >= 1000:
            holds += 1
            assert worst == 0, (a, d)
        else:
            assert worst <= thr, (a, d, worst)
    assert holds >= 5
