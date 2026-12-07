"""从 assets/manifest.json 生成致谢（C.0）。

输出两处：
- README.md / README.zh-CN.md 里 `<!-- credits:start -->` 与 `<!-- credits:end -->` 之间的段落（不要手改）；
- seamstress/ui/credits.json（设置 › 关于 页读取）；
- seamstress/ui/i18n.js 里 `// riot-notice:start` 与 `// riot-notice:end` 之间的 `RIOT_FAN_NOTICE`（"关于"页的 Riot 声明；
  清单里没有 LicenseRef-Riot-Fan-Content-Policy 时写成 null，声明随之从关于页消失。U3 r2 R5）。

用法：
    python3 tools/gen_credits.py           # 重写上面三个文件
    python3 tools/gen_credits.py --check   # 只检查是否同步，不同步时退出码 1
"""
from __future__ import annotations

import json
import os
import posixpath
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(ROOT, "assets", "manifest.json")
CREDITS_JSON = os.path.join(ROOT, "seamstress", "ui", "credits.json")
I18N_JS = os.path.join(ROOT, "seamstress", "ui", "i18n.js")
JS_START, JS_END = "// riot-notice:start", "// riot-notice:end"
READMES = {"en": os.path.join(ROOT, "README.md"), "zh": os.path.join(ROOT, "README.zh-CN.md")}
START, END = "<!-- credits:start -->", "<!-- credits:end -->"

# 我们自己的文件不进致谢
SKIP_LICENSES = {"LicenseRef-Seamstress-Original"}

LICENSES = {
    "CC0-1.0": ("CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/"),
    "CC-BY-3.0": ("CC BY 3.0", "https://creativecommons.org/licenses/by/3.0/"),
    "CC-BY-4.0": ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"),
    "OFL-1.1": ("SIL Open Font License 1.1", "https://openfontlicense.org/"),
    "MIT": ("MIT", "https://opensource.org/license/mit"),
    "ISC": ("ISC", "https://opensource.org/license/isc-license-txt"),
    "Apache-2.0": ("Apache 2.0", "https://www.apache.org/licenses/LICENSE-2.0"),
    "LicenseRef-PublicDomain": ("public domain", ""),
    "LicenseRef-User-Supplied-Unknown": ("supplied by the user, author unknown", ""),
    "LicenseRef-Riot-Fan-Content-Policy": ("Riot Games \"Legal Jibber Jabber\" fan content policy", "https://www.riotgames.com/en/legal"),
}
LICENSES_ZH = {
    "LicenseRef-PublicDomain": "公有领域",
    "LicenseRef-User-Supplied-Unknown": "用户提供，作者未知",
    "LicenseRef-Riot-Fan-Content-Policy": "Riot Games「Legal Jibber Jabber」粉丝作品政策",
}

# Amendment 8d：清单里有按 Riot 粉丝作品政策登记的素材（格温剪刀 r3.5）时，README 与"关于"页必须带 Riot 要求的声明原文。
# 英文原文逐字取自 https://www.riotgames.com/en/legal（"Last Updated: August 2018"，2026-12-07 核对；设计稿 u0/riot-notice.md）。
RIOT_FAN = "LicenseRef-Riot-Fan-Content-Policy"
RIOT_NOTICE = ("Seamstress was created under Riot Games' \"Legal Jibber Jabber\" policy using assets owned by Riot Games. "
               "Riot Games does not endorse or sponsor this project.")
RIOT_NOTICE_ZH = "（译文，仅供参考：Seamstress 根据 Riot Games 的 \"Legal Jibber Jabber\" 政策、使用 Riot Games 拥有的素材创作。Riot Games 不认可也不赞助本项目。）"

UNKNOWN_AUTHOR = {"en": "Gwen illustration (app icon and logo)", "zh": "格温插画（应用图标与 logo）"}

INTRO = {
    "en": "Third-party artwork bundled with Seamstress (generated from `assets/manifest.json` by `tools/gen_credits.py`):",
    "zh": "Seamstress 附带的第三方素材（由 `tools/gen_credits.py` 从 `assets/manifest.json` 生成）：",
}


def load_manifest(path: str = MANIFEST) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _files_label(files: list[str]) -> str:
    """同一目录、同一扩展名超过 6 个文件时合并成 `dir/*.ext ×N`。"""
    groups: dict[tuple[str, str], list[str]] = {}
    for f in files:
        d, name = posixpath.split(f)
        groups.setdefault((d, posixpath.splitext(name)[1]), []).append(f)
    out = []
    for (d, ext), fs in sorted(groups.items()):
        if len(fs) > 6:
            out.append(f"`{d}/*{ext}` ×{len(fs)}")
        else:
            out += [f"`{x}`" for x in fs]
    return ", ".join(out)


def groups(manifest: dict) -> list[dict]:
    """按 (author, license, source_url) 分组，顺序确定。"""
    g: dict[tuple[str, str, str], list[str]] = {}
    for e in manifest.get("assets", []):
        if e.get("license") in SKIP_LICENSES:
            continue
        key = (e.get("author", ""), e.get("license", ""), e.get("source_url", ""))
        g.setdefault(key, []).append(e["file"])
    return [{"author": a, "license": lic, "source_url": url, "files": sorted(set(fs))}
            for (a, lic, url), fs in sorted(g.items(), key=lambda kv: (kv[0][1], kv[0][0], kv[0][2]))]


def _license_md(lic: str, lang: str) -> str:
    name, url = LICENSES.get(lic, (lic, ""))
    if lang == "zh":
        name = LICENSES_ZH.get(lic, name)
    return f"[{name}]({url})" if url else name


def has_riot_fan(manifest: dict) -> bool:
    return any(e.get("license") == RIOT_FAN for e in manifest.get("assets", []))


def render_readme(manifest: dict, lang: str) -> str:
    """README 里两个标记之间的内容（含标记）。"""
    lines = [START, "", INTRO[lang], ""]
    for g in groups(manifest):
        author = g["author"] or "unknown"
        if author == "unknown":
            author = UNKNOWN_AUTHOR[lang]
        src = f" — <{g['source_url']}>" if g["source_url"] else ""
        if lang == "zh":
            src = f"，来源 <{g['source_url']}>" if g["source_url"] else ""
            lines.append(f"- {author}：{_license_md(g['license'], lang)}{src}（{_files_label(g['files'])}）")
        else:
            lines.append(f"- {author}: {_license_md(g['license'], lang)}{src} ({_files_label(g['files'])})")
    if has_riot_fan(manifest):
        lines += ["", "**Legal / 法律声明**" if lang == "zh" else "**Legal**", "", RIOT_NOTICE]
        if lang == "zh":
            lines += ["", RIOT_NOTICE_ZH]
    lines += ["", END]
    return "\n".join(lines)


def credits_json(manifest: dict) -> str:
    items = []
    for g in groups(manifest):
        name, url = LICENSES.get(g["license"], (g["license"], ""))
        items.append({"author": g["author"], "license": g["license"], "license_name": name,
                      "license_zh": LICENSES_ZH.get(g["license"], name), "license_url": url,
                      "source_url": g["source_url"], "files": g["files"]})
    out = {"v": 1, "credits": items}
    if has_riot_fan(manifest):
        out["notice"] = RIOT_NOTICE
    return json.dumps(out, ensure_ascii=False, indent=1) + "\n"


def _js_str(v: str) -> str:
    return "'" + v.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n") + "'"


def render_i18n(manifest: dict) -> str:
    """i18n.js 里两个标记之间的内容（含标记）：有 Riot 粉丝素材时是声明原文（中文界面另附译文），否则 null。"""
    if has_riot_fan(manifest):
        val = "{zh: %s,\n  en: %s}" % (_js_str(RIOT_NOTICE + "\n" + RIOT_NOTICE_ZH), _js_str(RIOT_NOTICE))
    else:
        val = "null"
    return (JS_START + "（tools/gen_credits.py 按 assets/manifest.json 生成，不要手改）\n"
            "// Amendment 8d：\"关于\"页的 Riot 粉丝作品声明。英文原文逐字；中文译文只作参考；es / ja / ko 用英文原文\n"
            "const RIOT_FAN_NOTICE = " + val + ";\n" + JS_END)


def splice_js(text: str, block: str) -> str:
    i, j = text.find(JS_START), text.find(JS_END)
    if i < 0 or j < i:
        raise ValueError("i18n.js 缺少 riot-notice 标记")
    return text[:i] + block + text[j + len(JS_END):]


def extract_js(text: str) -> str | None:
    i, j = text.find(JS_START), text.find(JS_END)
    return text[i:j + len(JS_END)] if i >= 0 and j > i else None


def splice(text: str, block: str) -> str:
    """把 README 里的标记段换成 block；没有标记时报错（标记由 README 维护者放好）。"""
    i, j = text.find(START), text.find(END)
    if i < 0 or j < i:
        raise ValueError("README 缺少 credits 标记")
    return text[:i] + block + text[j + len(END):]


def extract(text: str) -> str | None:
    i, j = text.find(START), text.find(END)
    return text[i:j + len(END)] if i >= 0 and j > i else None


def main(argv: list[str]) -> int:
    check = "--check" in argv
    m = load_manifest()
    stale = []
    for lang, path in READMES.items():
        with open(path, encoding="utf-8") as f:
            old = f.read()
        new = splice(old, render_readme(m, lang))
        if new != old:
            stale.append(path)
            if not check:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(new)
    cj = credits_json(m)
    try:
        with open(CREDITS_JSON, encoding="utf-8") as f:
            old_cj = f.read()
    except FileNotFoundError:
        old_cj = None
    if old_cj != cj:
        stale.append(CREDITS_JSON)
        if not check:
            with open(CREDITS_JSON, "w", encoding="utf-8") as f:
                f.write(cj)
    with open(I18N_JS, encoding="utf-8") as f:
        old_js = f.read()
    new_js = splice_js(old_js, render_i18n(m))
    if new_js != old_js:
        stale.append(I18N_JS)
        if not check:
            with open(I18N_JS, "w", encoding="utf-8") as f:
                f.write(new_js)
    for p in stale:
        print(("out of date: " if check else "wrote: ") + os.path.relpath(p, ROOT))
    return 1 if (check and stale) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
