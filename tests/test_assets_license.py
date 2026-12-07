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
RIOT_FAN_ALLOW = {"seamstress/ui/assets/shears/gwen-scissors-r35.svg"}
RIOT_HOSTS = ("riotgames.com", "leagueoflegends.com", "communitydragon.org", "ddragon.leagueoflegends.com")
BANNED_SOURCE = ("communitydragon", "ddragon.leagueoflegends.com")
BANNED_SOURCE_CI = ("communitydragon", "ddragon")          # test_10 用：小写后做子串匹配
BUDGET = 1_500_000          # ⑦ 新增素材合计（字节）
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
    """⑨ 按格式找 C2PA：SVG 的 xmlns:c2pa、PNG 的 caBX 块、JPEG 的 APP11 JUMBF（c2pa）。"""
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
    return False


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
    now = sum(os.path.getsize(os.path.join(ROOT, p)) for p in scan())
    added = now - base["total"]
    assert added <= BUDGET, f"新增素材 {added} 字节，超过 {BUDGET}"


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


def test_riot_fan_content_only_for_the_shears(entries):
    """Amendment 8d：LicenseRef-Riot-Fan-Content-Policy 只给 RIOT_FAN_ALLOW 里的剪刀；登记了就必须带 Riot 要求的声明原文。"""
    got = {e["file"] for e in entries if e["license"] == RIOT_FAN}
    assert got == RIOT_FAN_ALLOW
    assert RIOT_FAN not in ALLOWED                                  # 不是一般白名单，只按文件放行
    for e in entries:
        if e["license"] == RIOT_FAN:
            assert e["source_url"] == "" and not e["modified"], e["file"]   # 手绘重绘，没有可下载的原件
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        assert gen_credits.RIOT_NOTICE in f.read()
    with open(os.path.join(ROOT, "README.zh-CN.md"), encoding="utf-8") as f:
        assert gen_credits.RIOT_NOTICE in f.read()
    with open(gen_credits.CREDITS_JSON, encoding="utf-8") as f:
        assert json.load(f)["notice"] == gen_credits.RIOT_NOTICE
    with open(os.path.join(ROOT, "seamstress", "ui", "i18n.js"), encoding="utf-8") as f:
        assert gen_credits.RIOT_NOTICE.replace("'", "\\'") in f.read()


def test_shears_fallback_is_one_switch():
    """r3.3 后备一直在包里；nav.js 只有一个开关 NAV_SHEARS 决定用哪一把。"""
    d = os.path.join(ROOT, "seamstress", "ui", "assets", "shears")
    assert os.path.isfile(os.path.join(d, "gwen-scissors-r35.svg")) and os.path.isfile(os.path.join(d, "hallowed-shears-r33.svg"))
    for f in ("gwen-scissors-r35.svg", "hallowed-shears-r33.svg"):
        with open(os.path.join(d, f), encoding="utf-8") as fh:
            svg = fh.read()
        for part in ("lod1", "lod0", "small"):
            assert f'-{part}"' in svg, (f, part)
        assert 'class="pivot"' in svg and 'class="rot"' in svg or 'rot"' in svg
    nav = open(os.path.join(ROOT, "seamstress", "ui", "nav.js"), encoding="utf-8").read()
    sw = re.findall(r"^const NAV_SHEARS = '([^']+)';", nav, re.M)
    assert sw == ["assets/shears/gwen-scissors-r35.svg"], sw          # 唯一一个开关，当前指向 r3.5
    assert "//   const NAV_SHEARS = 'assets/shears/hallowed-shears-r33.svg';" in nav
    assert nav.count("gwen-scissors-r35") == 1 and "NAV_SHEARS" in nav.split("fetch(", 1)[1][:20]
