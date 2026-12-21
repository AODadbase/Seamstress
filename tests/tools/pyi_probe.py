"""L6 打包探针：用 PyInstaller 打成一个最小的程序（不写 hiddenimports，和两个 spec 一样只靠静态分析），在打包后的环境里
导入 report_diamond、开着开关出一张钻石卡和一张铂金基座卡，打印每张图的摘要。同一个脚本不打包直接跑一遍，两边摘要必须相同。
    pyinstaller --noconfirm --onedir tests/tools/pyi_probe.py --paths . --add-data seamstress/ui:seamstress/ui \
        --distpath /tmp/p3hard-pyi/probe-dist --workpath /tmp/p3hard-pyi/probe-build
    /tmp/p3hard-pyi/probe-dist/pyi_probe/pyi_probe          # 打包后
    python tests/tools/pyi_probe.py                         # 源码
"""
import hashlib
import json
import sys

from seamstress import charts, report_skin as RS


def rows(fames):
    six = {"kda": 69, "dmg": 74, "tank": 58, "farm": 87, "support": 67, "cc": 97, "map": 62, "survive": 97}
    out = []
    for i, f in enumerate(fames):
        out.append({"name": ["格温宝宝", "Sona", "Gumayusi", "影流之主", "Faker"][i], "champion": f"Champ{i}", "role": "TOP", "title": "三项登顶",
                    "how": "八维里至少 3 项全场第一", "total": 80.0 - 7 * i, "trank": i + 1, "n_all": 10, "me": False, "mvp": i == 0,
                    "scored": True, "mine": True, "six": dict(six, kda=60 + i), "ranks": {k: 1 + (i + j) % 5 for j, k in enumerate(six)},
                    "group": 100, "place": 0, "rank": i + 1, "bot": False, "comment": "队内最佳，没什么好争的。" if i < 3 else "",
                    "color": f"p{i + 1}", "fame": f, "key": f"k{i}"})
    return out


HEAD = {"result": "win", "place": 0, "l1": ["峡谷之巅"], "l2": ["31:30", "击杀 22 : 13"], "profile": "sr",
        "axes": ["kda", "dmg", "tank", "farm", "support", "cc", "map", "survive"], "teams": 0, "team_size": 0, "win_cut": 0,
        "info": "峡谷之巅 · 31:30 · 击杀 22 : 13", "roast": ""}


def main():
    pkg = charts._diamond_pkg()
    out = {"frozen": bool(getattr(sys, "frozen", False)), "pkg": bool(pkg),
           "modules": sorted(m for m in sys.modules if m.startswith("seamstress.report_diamond")),
           "fonts_ok": charts.fonts_ok(), "family_fonts": {t: bool(RS.family_font(t)) for t in ("hf_couture", "hf_twin_souls", "hf_dragon_robe")}}
    for on in (False, True):
        if pkg:
            pkg.ENABLED = on
        for name, f in (("diamond", ["hf_couture", "hf_dragon_robe", "hf_red_thread", None, None]),
                        ("platinum", ["hf_lighthouse", "hf_twin_souls", None, None, None])):
            rs = rows(f)
            info = {}
            png = charts.render_card(rs, dict(HEAD), "zh", None, "wide", info, motion="gif", skin=RS.skin_for(rs) or False, dims=True,
                                     me_mark=False)
            mov = info.get("motion")
            out[f"{name}_{'on' if on else 'off'}"] = {"png": hashlib.sha256(png or b"").hexdigest()[:16],
                                                      "gif": hashlib.sha256(mov or b"").hexdigest()[:16],
                                                      "state": info.get("diamond_state"), "png_len": len(png or b""), "gif_len": len(mov or b"")}
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
