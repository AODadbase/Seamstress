"""C.0 素材许可测试（P0）：①–⑩。

清单 = assets/manifest.json；基线 = tests/fixtures/assets_baseline.json（main@225c8b1 时的素材体积）。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import sys
from urllib.parse import urlparse

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import gen_credits  # noqa: E402

MANIFEST = os.path.join(ROOT, "assets", "manifest.json")
BASELINE = os.path.join(ROOT, "tests", "fixtures", "assets_baseline.json")

ALLOWED = {"CC0-1.0", "CC-BY-3.0", "CC-BY-4.0", "OFL-1.1", "MIT", "ISC", "Apache-2.0",
           "LicenseRef-PublicDomain", "LicenseRef-Seamstress-Original", "LicenseRef-User-Supplied-Unknown"}
USER_SUPPLIED = "LicenseRef-User-Supplied-Unknown"
USER_SUPPLIED_ALLOW = {"assets/icon-source.jpg"}
USER_SUPPLIED_DERIVED = {"assets/icon-1024.png", "assets/icon-256.png", "assets/icon-128.png",
                         "assets/Seamstress.ico", "assets/Seamstress.icns", "seamstress/ui/logo.png"}
# Amendment 8d（PM 裁定 2026-12-07）：格温剪刀 r3.5 是按 Riot 粉丝作品政策登记的手绘重绘，只放行这一个文件。
# r3.3 原创剪刀（LicenseRef-Seamstress-Original）是一键换回的后备。
RIOT_FAN = "LicenseRef-Riot-Fan-Content-Policy"
RIOT_FAN_ALLOW = {"seamstress/ui/assets/shears/gwen-scissors-r35.svg",
                  # 配乐屏两款外观 PR-1（George 2026-12-28 批 logo N）：logo N 的剪刀从 r35 小尺寸版改出来，按同一许可登记，derived_from = r35
                  "seamstress/ui/assets/logo-n.svg"}
RIOT_FAN_DERIVED = {"seamstress/ui/assets/logo-n.svg"}      # 由 r35 改出来的（modified = true，必须写 derived_from = r35）
RIOT_HOSTS = ("riotgames.com", "leagueoflegends.com", "communitydragon.org", "ddragon.leagueoflegends.com")
BANNED_SOURCE = ("communitydragon", "ddragon.leagueoflegends.com")
BANNED_SOURCE_CI = ("communitydragon", "ddragon")          # test_10 用：小写后做子串匹配
BUDGET = 1_500_000          # ⑦ 新增素材合计（字节）；战报图字体另算（见下）
# R210 round 2（George 2026-12-15："字体有点生硬，换个更好看的字体"）：战报图不再读系统字体，改带 OFL 字体子集
# （得意黑字标 / 名字 + Noto Sans SC 400 + Chakra Petch 数字（2.2.x 战报字体 P1），Win / Mac 出图逐像素相同）。中文正文字体加名字字体
# 就超过了 ⑦ 的 1.5 MB，所以单独给一个上限；其余新增素材仍按 BUDGET 算。
REPORT_FONT_PREFIX = "seamstress/ui/assets/fonts/report-"
REPORT_FONT_BUDGET = 4_400_000      # 2.2.x：名字 / 称号字体（得意黑）收全部 GB2312，不再缺二级字
REPORT_FONT_BUDGET += 520_000       # 名人堂战报皮肤 ② 期：族字体子集思源宋 SemiBold（221,100 B）+ 霞鹜文楷 Medium（295,452 B）= 516,552 B
# 霞鹜文楷有两份：wenkai-subset.ttf（Regular，界面粉笔字 + 雷达图，不以 report- 开头、不算在这里）和 report-kai.ttf（Medium，
# 只给战报的名人堂织唛 / 胶囊）。字重不同，字表也不同（粉笔字表不该为 105 个称号名变大），所以不合并。
SOURCE_EXT = (".html", ".js", ".css")


def is_asset(rel: str) -> bool:
    """① 扫描范围（rel 用 / 分隔、相对仓库根）。"""
    name = rel.rsplit("/", 1)[-1]
    if name.startswith(".") or "__pycache__" in rel:
        return False
    if rel.startswith("assets/"):
        return rel != "assets/manifest.json"
    if not rel.startswith("seamstress/ui/"):
        return False
    if rel == "seamstress/ui/credits.json":                     # 生成物，由 ⑥ 校验
        return False
    if rel.startswith("seamstress/ui/assets/licenses/") and rel.endswith(".txt"):
        return False
    if rel.startswith("seamstress/ui/assets/"):
        return True
    if name.startswith("hof_icons") and name.endswith(".js"):
        return True
    return not name.endswith(SOURCE_EXT)


def scan() -> list[str]:
    out = []
    for top in ("assets", os.path.join("seamstress", "ui")):
        for d, dirs, files in os.walk(os.path.join(ROOT, top)):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x != "__pycache__"]
            for f in files:
                rel = os.path.relpath(os.path.join(d, f), ROOT).replace(os.sep, "/")
                if is_asset(rel):
                    out.append(rel)
    return sorted(out)


def has_c2pa(path: str) -> bool:
    """⑨ 按格式找 C2PA：SVG 的 xmlns:c2pa、PNG 的 caBX 块、JPEG 的 APP11 JUMBF（c2pa）、
    sfnt（ttf / otf，含 WOFF 1）的 `C2PA` 表、RIFF（webp）的 `C2PA` 块（M4，gate U1 C.0）。"""
    with open(path, "rb") as f:
        b = f.read()
    low = path.lower()
    if low.endswith(".svg"):
        return b"xmlns:c2pa" in b
    if b.startswith(b"\x89PNG\r\n\x1a\n"):
        i = 8
        while i + 8 <= len(b):
            n, typ = struct.unpack(">I4s", b[i:i + 8])
            if typ == b"caBX":
                return True
            if typ == b"IEND":
                break
            i += 12 + n
        return False
    if b.startswith(b"\xff\xd8"):
        i = 2
        while i + 4 <= len(b) and b[i] == 0xFF:
            marker = b[i + 1]
            if marker in (0xD9, 0xDA):          # EOI / SOS：元数据段到此为止
                break
            n = struct.unpack(">H", b[i + 2:i + 4])[0]
            seg = b[i + 4:i + 2 + n]
            if marker == 0xEB and b"jumb" in seg and b"c2pa" in seg:
                return True
            i += 2 + n
        return False
    if b[:4] in (b"\x00\x01\x00\x00", b"OTTO", b"true", b"wOFF") and len(b) >= 12:
        woff = b[:4] == b"wOFF"
        n = struct.unpack(">H", b[12:14] if woff else b[4:6])[0]
        start, size = (44, 20) if woff else (12, 16)
        tags = [b[start + k * size:start + k * size + 4] for k in range(n)]
        return b"C2PA" in tags
    if b[:4] == b"RIFF" and len(b) >= 12:
        end = min(len(b), 8 + struct.unpack("<I", b[4:8])[0])
        i = 12                                  # RIFF 头 + 形式类型（WEBP）
        while i + 8 <= end:
            typ, n = b[i:i + 4], struct.unpack("<I", b[i + 4:i + 8])[0]
            if typ == b"C2PA":
                return True
            i += 8 + n + (n & 1)                # 块按偶数字节对齐
        return False
    if b[:4] == b"wOF2":
        raise AssertionError(f"⑨ 不识别 WOFF2 的 C2PA：{path} 请改用 ttf / otf / woff")
    return False


def _sfnt(tags, woff=False):
    """⑨ 自测用：只有表目录的 sfnt / WOFF 1（表内容为空）。"""
    if woff:
        head = b"wOFF" + b"\x00\x01\x00\x00" + struct.pack(">IHH", 0, len(tags), 0) + bytes(44 - 16)
        return head + b"".join(t + bytes(16) for t in tags)
    return b"\x00\x01\x00\x00" + struct.pack(">HHHH", len(tags), 0, 0, 0) + b"".join(t + bytes(12) for t in tags)


def _riff(chunks):
    body = b"WEBP" + b"".join(t + struct.pack("<I", len(d)) + d + (b"\x00" if len(d) & 1 else b"") for t, d in chunks)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def test_9b_c2pa_detection_sfnt_and_riff(tmp_path):
    """⑨ 补 sfnt `C2PA` 表与 RIFF `C2PA` 块（M4）：有 → True，没有 → False；奇数长度块的对齐也算对。"""
    cases = {"a.ttf": (_sfnt([b"cmap", b"C2PA", b"glyf"]), True), "b.otf": (_sfnt([b"CFF ", b"cmap"]), False),
             "c.woff": (_sfnt([b"C2PA"], woff=True), True), "d.woff": (_sfnt([b"head"], woff=True), False),
             "e.webp": (_riff([(b"VP8X", bytes(10)), (b"EXIF", b"x"), (b"C2PA", b"jumb")]), True),
             "f.webp": (_riff([(b"VP8L", b"abc"), (b"XMP ", bytes(4))]), False)}
    for name, (data, want) in cases.items():
        (tmp_path / name).write_bytes(data)
        assert has_c2pa(str(tmp_path / name)) is want, name
    (tmp_path / "g.woff2").write_bytes(b"wOF2" + bytes(44))
    with pytest.raises(AssertionError):
        has_c2pa(str(tmp_path / "g.woff2"))


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


@pytest.fixture(scope="module")
def manifest():
    with open(MANIFEST, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def entries(manifest):
    return manifest["assets"]


def test_manifest_shape(manifest, entries):
    assert manifest["v"] == 1 and entries
    for e in entries:
        for k in ("file", "source_url", "author", "license", "sha256", "modified", "c2pa"):
            assert k in e, (e.get("file"), k)
        assert isinstance(e["modified"], bool) and isinstance(e["c2pa"], bool)


def test_1_every_asset_is_registered(entries):
    listed = {e["file"] for e in entries}
    missing = [f for f in scan() if f not in listed]
    assert not missing, f"素材没登记进 assets/manifest.json：{missing}"


def test_2_files_exist_and_sha256_match(entries):
    for e in entries:
        p = os.path.join(ROOT, e["file"])
        assert os.path.isfile(p), e["file"]
        assert sha256(p) == e["sha256"], f"sha256 不一致：{e['file']}"


def test_3_license_whitelist(entries):
    bad = [(e["file"], e["license"]) for e in entries
           if e["license"] not in ALLOWED and not (e["license"] == RIOT_FAN and e["file"] in RIOT_FAN_ALLOW)]
    assert not bad
    # gate P9 C.0 复核（U1 第一个 OFL 字体入库时加）：清单里有 OFL-1.1 条目 → 许可全文必须随包
    if any(e["license"] == "OFL-1.1" for e in entries):
        ofl = os.path.join(ROOT, "seamstress", "ui", "assets", "licenses", "OFL-1.1.txt")
        assert os.path.isfile(ofl), "OFL 字体入库时要附 seamstress/ui/assets/licenses/OFL-1.1.txt"
        with open(ofl, encoding="utf-8") as f:
            assert "SIL OPEN FONT LICENSE VERSION 1.1" in f.read().upper()


def test_4_cc_by_needs_author_and_source(entries):
    for e in entries:
        if e["license"].startswith("CC-BY-"):
            assert e["author"].strip() and e["source_url"].strip(), e["file"]


def test_5_no_riot_sources(entries):
    for e in entries:
        host = (urlparse(e["source_url"]).hostname or "").lower()
        assert not any(host == h or host.endswith("." + h) for h in RIOT_HOSTS), e["file"]


def test_6_credits_in_sync(manifest):
    for lang, path in gen_credits.READMES.items():
        with open(path, encoding="utf-8") as f:
            block = gen_credits.extract(f.read())
        assert block == gen_credits.render_readme(manifest, lang), \
            f"{os.path.basename(path)} 致谢段与清单不同步：运行 python3 tools/gen_credits.py"
    with open(gen_credits.CREDITS_JSON, encoding="utf-8") as f:
        assert f.read() == gen_credits.credits_json(manifest), "ui/credits.json 不同步：运行 tools/gen_credits.py"


def test_7_size_budget():
    with open(BASELINE, encoding="utf-8") as f:
        base = json.load(f)
    size = {p: os.path.getsize(os.path.join(ROOT, p)) for p in scan()}
    fonts = sum(n for p, n in size.items() if p.startswith(REPORT_FONT_PREFIX))
    added = sum(size.values()) - fonts - base["total"]
    assert added <= BUDGET, f"新增素材 {added} 字节，超过 {BUDGET}"
    assert 0 < fonts <= REPORT_FONT_BUDGET, f"战报图字体 {fonts} 字节，超过 {REPORT_FONT_BUDGET}"


def test_8_user_supplied_only_for_icon_and_derivatives(entries):
    for e in entries:
        if e["license"] != USER_SUPPLIED:
            continue
        assert e["file"] in USER_SUPPLIED_ALLOW | USER_SUPPLIED_DERIVED, e["file"]
        if e["file"] in USER_SUPPLIED_DERIVED:
            assert e.get("derived_from") in USER_SUPPLIED_ALLOW, e["file"]
    # 现有登记（C.0 表）：原图与 6 个派生图标都按这个许可登记
    got = {e["file"] for e in entries if e["license"] == USER_SUPPLIED}
    assert got == USER_SUPPLIED_ALLOW | USER_SUPPLIED_DERIVED


def test_9_c2pa_flag_matches_file(entries):
    for e in entries:
        assert has_c2pa(os.path.join(ROOT, e["file"])) == e["c2pa"], e["file"]


def test_10_no_riot_cdn_in_source():
    hits = []
    for d, dirs, files in os.walk(os.path.join(ROOT, "seamstress")):
        dirs[:] = [x for x in dirs if x != "__pycache__"]
        for f in files:
            if not f.endswith((".py", ".js", ".html", ".css", ".json")):
                continue
            p = os.path.join(d, f)
            with open(p, encoding="utf-8", errors="ignore") as fh:
                text = fh.read()
            low = text.lower()             # gate P7 条件 7：不区分大小写（P7 漏掉了注释里的 "CommunityDragon"）
            hits += [(os.path.relpath(p, ROOT), w) for w in BANNED_SOURCE_CI if w in low]
    # v6（MJ2）：CommunityDragon 回退已在 P7 删除（app.py champion_icon、postgame ICON_URL）：放行集合清空。
    known: set = set()
    assert set(hits) <= known, f"源码出现 Riot CDN：{sorted(set(hits) - known)}"


def test_registry_table_c0(entries):
    """C.0"现有素材登记"表逐项。"""
    by = {e["file"]: e for e in entries}
    src = by["assets/icon-source.jpg"]
    assert src["author"] == "unknown" and src["source_url"] == "" and "supplied by user 2026-12-04" in src["notes"]
    for f in USER_SUPPLIED_DERIVED:
        assert by[f]["modified"] is True
    for f in ("assets/icon-doll.svg", "assets/icon-scissors.svg", "assets/icon.svg",
              "assets/icon-doll-1024.png", "assets/icon-scissors-1024.png"):
        e = by[f]
        assert e["license"] == "LicenseRef-Seamstress-Original" and e["ai_generated"] is True and e["c2pa"] is True
    assert by["assets/icon.svg"]["duplicate_of"] == "assets/icon-scissors.svg"
    assert by["assets/icon-doll-1024.png"]["derived_from"] == "assets/icon-doll.svg"
    assert by["assets/icon-scissors-1024.png"]["derived_from"] == "assets/icon-scissors.svg"
    assert by["assets/Seamstress.ico"]["c2pa"] is False and by["assets/Seamstress.icns"]["c2pa"] is False


def test_scope_rules():
    assert is_asset("assets/icon.svg") and not is_asset("assets/manifest.json")
    assert is_asset("seamstress/ui/hof_icons.js") and is_asset("seamstress/ui/hof_icons_kills.js")
    assert not is_asset("seamstress/ui/index.html") and not is_asset("seamstress/ui/motion.js")
    assert is_asset("seamstress/ui/assets/glyphs/x.js") and is_asset("seamstress/ui/assets/tex/a.webp")
    assert not is_asset("seamstress/ui/assets/licenses/OFL.txt") and not is_asset("seamstress/ui/credits.json")
    assert is_asset("seamstress/ui/logo.png") and is_asset("seamstress/ui/tarot/00.jpg")


SHEARS_DIR = os.path.join(ROOT, "seamstress", "ui", "assets", "shears")
SHEARS_R35 = "seamstress/ui/assets/shears/gwen-scissors-r35.svg"
SHEARS_R33 = "seamstress/ui/assets/shears/hallowed-shears-r33.svg"


def nav_shears() -> list[str]:
    """shears.js 里生效的 NAV_SHEARS（注释行不算）。WS1：开关从 nav.js 挪到 shears.js——启动画面也要用同一把剪刀，必须在其它脚本之前读到。"""
    with open(os.path.join(ROOT, "seamstress", "ui", "shears.js"), encoding="utf-8") as f:
        return re.findall(r"^const NAV_SHEARS = '([^']+)';", f.read(), re.M)


def test_riot_fan_content_only_for_the_shears(entries, manifest):
    """Amendment 8d / U3 r2 R5：LicenseRef-Riot-Fan-Content-Policy 只能给 RIOT_FAN_ALLOW 里的剪刀（登记集合 ⊆ 放行集合，可以为空 = 许可已撤销）；
    清单里有这个 id 时，README 中英文、credits.json、i18n.js 必须带声明原文；没有时一处都不能有。"""
    got = {e["file"] for e in entries if e["license"] == RIOT_FAN}
    assert got <= RIOT_FAN_ALLOW, got - RIOT_FAN_ALLOW
    assert RIOT_FAN not in ALLOWED                                  # 不是一般白名单，只按文件放行
    for e in entries:
        if e["license"] == RIOT_FAN:
            assert e["source_url"] == "", e["file"]                         # 手绘重绘，没有可下载的原件
            if e["file"] in RIOT_FAN_DERIVED:                                # 从 r35 改出来的：如实写 modified，并指回 r35
                assert e["modified"] and e.get("derived_from") == "seamstress/ui/assets/shears/gwen-scissors-r35.svg", e["file"]
            else:
                assert not e["modified"], e["file"]
    has = bool(got)
    assert gen_credits.has_riot_fan(manifest) == has
    for name in ("README.md", "README.zh-CN.md"):
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            assert (gen_credits.RIOT_NOTICE in f.read()) == has, name
    with open(gen_credits.CREDITS_JSON, encoding="utf-8") as f:
        assert json.load(f).get("notice") == (gen_credits.RIOT_NOTICE if has else None)
    with open(gen_credits.I18N_JS, encoding="utf-8") as f:
        js = f.read()
    assert (gen_credits.RIOT_NOTICE.replace("'", "\\'") in js) == has
    assert gen_credits.extract_js(js) == gen_credits.render_i18n(manifest), "i18n.js 的 riot-notice 段不同步：运行 tools/gen_credits.py"


def test_shears_fallback_is_one_switch(entries):
    """shears.js 只有一个开关 NAV_SHEARS 决定用哪一把（U3 r2 R5；WS1 起导航、单挑剪线、启动画面都从 shears.js 的 SHEARS 取）：两个值都合法，但它指向的文件必须存在并且登记在清单里；
    r3.3 原创后备一直在包里。测试跟着清单里当前的剪刀走：换回 r3.3、或撤下 r3.5（删文件 + 删清单条目）都应该是绿的。"""
    sw = nav_shears()
    assert len(sw) == 1, sw                                         # 唯一一个开关
    cur = "seamstress/ui/" + sw[0]
    assert cur in (SHEARS_R35, SHEARS_R33), cur
    assert os.path.isfile(os.path.join(ROOT, cur)), cur
    registered = {e["file"]: e["license"] for e in entries}
    assert cur in registered, f"{cur} 没有登记在 assets/manifest.json"
    assert SHEARS_R33 in registered and registered[SHEARS_R33] == "LicenseRef-Seamstress-Original"
    if cur == SHEARS_R35:
        assert registered[SHEARS_R35] == RIOT_FAN
    for rel in (SHEARS_R35, SHEARS_R33):
        path = os.path.join(ROOT, rel)
        if not os.path.isfile(path):
            assert rel == SHEARS_R35 and rel not in registered        # 只有 r3.5 可以撤下，而且要连清单条目一起删
            continue
        with open(path, encoding="utf-8") as fh:
            svg = fh.read()
        for part in ("lod1", "lod0", "small"):
            assert f'-{part}"' in svg, (rel, part)
        assert 'class="pivot"' in svg, rel                            # 支点（铆钉）
        assert re.search(r'class="(?:[^"]* )?rot(?: [^"]*)?"', svg), rel   # 绕支点转的两半（nav.js 取 .rot）
    with open(os.path.join(ROOT, "seamstress", "ui", "shears.js"), encoding="utf-8") as f:
        src = f.read()
    assert "NAV_SHEARS" in src.split("fetch(", 1)[1][:20]             # 素材只从这一个开关取
    assert src.count("assets/shears/") <= 2                           # 开关一行 + 注释里的另一把
    ui = os.path.join(ROOT, "seamstress", "ui")
    for name in os.listdir(ui):                                       # 别的脚本 / 页面都不直接写剪刀素材的路径
        if name.endswith((".js", ".html")) and name != "shears.js":
            with open(os.path.join(ui, name), encoding="utf-8") as f:
                assert "assets/shears/" not in f.read(), name
