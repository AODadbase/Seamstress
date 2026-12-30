"""称号详情页「试穿 · 赛后战报」的后端：seamstress/fame_preview.py + 接口 fame_report_preview。

- 预览和真实发送同一条路：skin 只来自 report_skin.card_skin（r13 拼旗套 skin_for 的称号皮肤；PM r2 第 1 条）；
- 缓存有上限（CACHE_MAX 张，每张 ~270 KB）；同一张并发只画一次；
- 不认识的 id → unknown；
- 仓库里的 fame_preview_data.py 和 tools/gen_fame_preview.py 现在生成的一致（PM L2：夹具不许悄悄过期）。
"""
import importlib.util
import os
import threading

import pytest

from seamstress import fame_catalog as FC, fame_preview as FP, report_skin
from seamstress.fame_preview_data import DATA

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def fast(monkeypatch):
    """不真画（一张 ~1 s）：render_card 换成记账的假函数，返回能看出参数的字节。"""
    calls = []

    def fake(rows, head, lang, curve, layout, opts, skin=None, dims=False, me_mark=True):
        calls.append({"rows": rows, "lang": lang, "layout": layout, "skin": skin, "dims": dims, "me_mark": me_mark})
        return b"\x89PNG" + repr((lang, layout, bool(skin))).encode()
    monkeypatch.setattr(FP.charts, "render_card", fake)
    FP._cache.clear()
    yield calls
    FP._cache.clear()


def test_data_matches_generator():
    spec = importlib.util.spec_from_file_location("gen_fame_preview", os.path.join(ROOT, "tools", "gen_fame_preview.py"))
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    assert gen.build() == DATA


def test_fixture_has_no_titles_and_no_me():
    for lang in ("zh", "en"):
        rows = DATA[lang]["rows"]
        assert len(rows) >= 2
        assert all("fame" not in r and r["me"] is False for r in rows)


@pytest.mark.parametrize("mvp", [True, False])
def test_rows_put_me_and_title_on_the_right_row(mvp):
    rows = FP.rows_for("hf_eternal", mvp, "zh")
    me = [i for i, r in enumerate(rows) if r.get("me")]
    assert me == [0 if mvp else 1]
    assert rows[me[0]]["fame"] == "hf_eternal"
    assert sum(1 for r in rows if r.get("fame")) == 1
    assert "fame" not in DATA["zh"]["rows"][0]                                   # 深拷贝：夹具本身不被改


def test_skin_follows_report_skin_for_every_title(fast):
    """每个称号 × MVP / 非 MVP：画卡时传的 skin 就是 card_skin(同一份 rows) 的结果（r13 拼旗，inner = skin_for），
    me_mark 关、dims 开（和真实发送一致）；r["skin"] 仍只说称号整卡皮肤换没换（skin_for）。"""
    for tid in FC.IDS:
        for mvp in (True, False):
            fast.clear()
            r = FP.preview(tid, mvp, "en")
            want = report_skin.skin_for(FP.rows_for(tid, mvp, "en"))
            assert r["skin"] is bool(want)
            assert r["png"].startswith("data:image/png;base64,")
            (c,) = fast
            sk = lambda v: (type(v).__name__, v.tid, v.emblem_slot) if v else None   # Skin 不带 __eq__：比类型 + 称号 + 纹章位
            got = c["skin"]
            assert type(got).__name__ == "FlagSkin" and got.tweak == "r13" and got.palette == "r8"
            assert sk(got.inner) == sk(want) and c["dims"] is True and c["me_mark"] is False
    assert len(FP._cache) == FP.CACHE_MAX                                       # 210 张请求后缓存仍封顶


def test_non_mvp_never_skins():
    """非 MVP：本队第一那行没有称号 → 默认卡（只有我那行的胶囊变）。"""
    assert not any(report_skin.skin_for(FP.rows_for(tid, False, "zh")) for tid in FC.IDS)


def _keys():
    return {k[:4] for k in FP._cache}


def test_cache_hit_lru_and_cap(fast, monkeypatch):
    for k in (report_skin.FLAG_ENV, FP.charts.RADAR_SPIN_ENV):
        monkeypatch.delenv(k, raising=False)
    FP.preview("hf_eternal", True, "zh")
    FP.preview("hf_eternal", True, "zh")
    assert len(fast) == 1                                                       # 第二次命中缓存
    assert ("hf_eternal", True, "zh", "wide", True, False) in FP._cache         # 键带上运维开关的状态（拼旗开、叠放）
    for tid in FC.IDS[:FP.CACHE_MAX]:
        FP.preview(tid, False, "zh")
    assert len(FP._cache) == FP.CACHE_MAX and ("hf_eternal", True, "zh", "wide") not in _keys()
    FP.preview("hf_eternal", True, "zh", "weird")                               # 版式只认 wide / tall
    assert ("hf_eternal", True, "zh", "wide") in _keys()
    FP.preview("hf_eternal", True, "ja")                                        # 语言只认 zh / en
    assert ("hf_eternal", True, "en", "wide") in _keys()


@pytest.mark.parametrize("env", ["SEAMSTRESS_REPORT_FLAG", "SEAMSTRESS_RADAR_SPIN"])
def test_cache_follows_the_ops_switches(fast, monkeypatch, env):
    """运维开关一换，预览不拿开关换之前画的那张：重新画、传的皮肤跟着开关走。"""
    for k in (report_skin.FLAG_ENV, FP.charts.RADAR_SPIN_ENV):
        monkeypatch.delenv(k, raising=False)
    FP.preview("hf_eternal", True, "zh")
    monkeypatch.setenv(env, "0" if env == report_skin.FLAG_ENV else "1")
    FP.preview("hf_eternal", True, "zh")
    assert len(fast) == 2
    if env == report_skin.FLAG_ENV:
        assert type(fast[0]["skin"]).__name__ == "FlagSkin" and type(fast[1]["skin"]).__name__ != "FlagSkin"
    monkeypatch.delenv(env)
    FP.preview("hf_eternal", True, "zh")
    assert len(fast) == 2                                                       # 换回来：命中原来那张


def test_concurrent_same_key_renders_once(fast, monkeypatch):
    gate, n = threading.Event(), []
    real = FP.charts.render_card

    def slow(*a, **k):
        n.append(1)
        gate.wait(2)
        return real(*a, **k)
    monkeypatch.setattr(FP.charts, "render_card", slow)
    out = []
    ts = [threading.Thread(target=lambda: out.append(FP.preview("hf_shears", True, "zh"))) for _ in range(6)]
    [t.start() for t in ts]
    gate.set()
    [t.join(5) for t in ts]
    assert len(out) == 6 and len({o["png"] for o in out}) == 1 and len(n) == 1
    assert not FP._busy


def test_render_failure_frees_the_slot(fast, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(FP.charts, "render_card", boom)
    with pytest.raises(RuntimeError):
        FP.preview("hf_shears", True, "zh")
    assert not FP._busy and not FP._cache                                       # 失败不留占位，下一次能重画


def test_unknown_id():
    with pytest.raises(KeyError):
        FP.render("nope", True)


def test_real_render_size_and_time():
    """真画一张（容器 ~1 s）：是 1650 宽的 PNG，data URL < 400 KB。"""
    import base64
    import io
    import time
    from PIL import Image
    FP._cache.clear()
    t0 = time.perf_counter()
    r = FP.preview("hf_eternal", True, "zh")
    dt = time.perf_counter() - t0
    raw = base64.b64decode(r["png"].split(",", 1)[1])
    im = Image.open(io.BytesIO(raw))
    assert im.size[0] == 1650 and len(r["png"]) < 400_000
    assert dt < 6, dt
    FP._cache.clear()


def test_app_endpoint_routes_args(fast, tmp_path):
    """App.api('fame_report_preview')：不认识 / 缺 id → unknown；mvp 缺省 = True；语言只分 zh / 其它 → en；版式跟设置走。"""
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from test_api_coins import _stub_app
    from seamstress.app import envelope
    a = _stub_app(None)
    a.cfg.general["discord_card_layout"] = "tall"
    assert envelope(a.api, "fame_report_preview", {"id": "nope"}) == {"ok": False, "error": "unknown"}
    assert envelope(a.api, "fame_report_preview", {}) == {"ok": False, "error": "unknown"}
    r = envelope(a.api, "fame_report_preview", {"id": "hf_eternal", "lang": "ko"})
    assert r["ok"] and r["data"]["png"].startswith("data:image/png") and r["data"]["layout"] == "tall"
    assert fast[-1]["lang"] == "en" and fast[-1]["layout"] == "tall" and fast[-1]["rows"][0]["me"] is True
    envelope(a.api, "fame_report_preview", {"id": "hf_eternal", "mvp": False, "lang": "zh"})
    assert fast[-1]["lang"] == "zh" and fast[-1]["rows"][1]["me"] is True


SWEEP = os.environ.get("PREVIEW_SWEEP") == "1"


def test_real_render_sweep():
    """L3：真画。默认每个档位抽一个称号 × MVP / 非 MVP × 中 / 英 × 宽 / 高；PREVIEW_SWEEP=1 时 105 个称号全画（中英 × MVP 两态，宽版）。
    每张：能解码、宽 1650（高版 1200）、不是纯色、MVP 且铂金起的称号确实换了整卡（和默认卡的像素不同）、单张 < 6 s。"""
    import base64
    import io
    import time
    from PIL import Image, ImageChops
    tiers = {}
    for tid in FC.IDS:
        tiers.setdefault(FC.BY_ID[tid].get("tier"), tid)
    ids = list(FC.IDS) if SWEEP else list(tiers.values())
    combos = [(m, l, "wide") for m in (True, False) for l in ("zh", "en")] if SWEEP else \
        [(m, l, lay) for m in (True, False) for l in ("zh", "en") for lay in ("wide", "tall")]
    base = {}
    worst = 0.0
    for tid in ids:
        for mvp, lang, lay in combos:
            t0 = time.perf_counter()
            png = FP.render(tid, mvp, lang, lay)
            dt = time.perf_counter() - t0
            worst = max(worst, dt)
            im = Image.open(io.BytesIO(png)).convert("RGB")
            assert im.size[0] == (1650 if lay == "wide" else 1200) and dt < 6, (tid, mvp, lang, lay, im.size, dt)
            assert im.getextrema() != ((im.getpixel((0, 0))[0],) * 2,) * 3, tid                 # 不是一张纯色
            key = (lang, lay)
            if key not in base:
                base[key] = Image.open(io.BytesIO(FP.charts.render_card(
                    FP.rows_for(tid, False, lang), FP.copy.deepcopy(DATA[lang]["head"]), lang, FP.copy.deepcopy(DATA["curve"]),
                    lay, {}, skin=False, dims=True, me_mark=False))).convert("RGB")
            if mvp and lay == "wide" and report_skin.skin_for(FP.rows_for(tid, True, lang)):      # charts 只给横版换皮
                assert im.size != base[key].size or ImageChops.difference(im, base[key]).getbbox(), (tid, lang, lay)
    print("sweep", len(ids) * len(combos), "renders, worst", round(worst, 2), "s")
    assert base64
