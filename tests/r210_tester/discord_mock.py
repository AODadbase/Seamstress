"""Approximate Discord rendering of the R210 report, to measure how tall the message is.

    python -m tests.r210_tester.discord_mock [outdir]          (default /tmp/r210img)

Not pixel-exact: Discord metrics used = 16 px text / 1.375 line height, `-#` subtext 13 px, `###` 16 px bold, `##` 20 px bold,
Components V2 container 600 px wide, embed 516 px wide, images at full container / embed width.
"""
from __future__ import annotations

import base64
import html
import os
import re
import sys

from seamstress import discord_bot as B, postgame as P
from tests.r210_tester import harness as H, render_cases as RC

CSS = """body{background:#313338;color:#dbdee1;font:16px/1.375 "Noto Sans","Noto Sans CJK SC","WenQuanYi Zen Hei",sans-serif;margin:16px;width:660px}
.box{background:#2b2d31;border:1px solid #3f4147;border-left:4px solid var(--c);border-radius:8px;padding:12px 16px;width:600px;box-sizing:border-box;margin-bottom:8px}
.embed{width:516px}.t{white-space:pre-wrap;word-break:break-word;margin:4px 0}.sub{font-size:13px;color:#949ba4}
.h3{font-weight:700;margin:8px 0 2px}.h2{font-size:20px;font-weight:700;margin:8px 0 4px}.q{border-left:4px solid #4e5058;padding-left:12px}
code{background:#1e1f22;border-radius:3px;padding:0 3px;font:13.6px/1.2 monospace}hr{border:0;border-top:1px solid #3f4147;margin:8px 0}
.row{display:flex;gap:8px;margin:6px 0}.btn{background:#4e5058;color:#fff;border-radius:8px;padding:6px 16px;font-size:14px;line-height:20px}
img{display:block;width:100%;border-radius:8px;margin:6px 0}.gal{display:flex;gap:4px}.gal img{width:50%;height:200px;object-fit:cover}
.gal.one img{width:100%;height:auto}.sel{background:#1e1f22;border:1px solid #3f4147;border-radius:8px;padding:9px 12px;font-size:14px;color:#949ba4;flex:1;display:flex;justify-content:space-between}
.fields{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.f1{grid-column:1/-1}.fn{font-weight:700;font-size:14px}.fv{font-size:14px}
.title{font-weight:700}.foot{font-size:12px;color:#949ba4;margin-top:8px}"""


def md(s: str) -> str:
    out = []
    for ln in s.split("\n"):
        cls = "t"
        if ln.startswith("### "):
            cls, ln = "t h3", ln[4:]
        elif ln.startswith("## "):
            cls, ln = "t h2", ln[3:]
        elif ln.startswith("-# "):
            cls, ln = "t sub", ln[3:]
        elif ln.startswith("> "):
            cls, ln = "t q", ln[2:]
        x = html.escape(re.sub(r"\\([\\*_~`|>\[\]#])", r"\1", ln))
        x = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", x)
        x = re.sub(r"`(.+?)`", r"<code>\1</code>", x)
        out.append(f'<div class="{cls}">{x or "&nbsp;"}</div>')
    return "".join(out)


def data_url(png):
    return "data:image/png;base64," + base64.b64encode(png).decode()


def bot_html(rep, lang="zh", **g):
    g = dict({"language": lang, "discord_channel_id": "123456789012345678"}, **g)
    b = B.bundle(rep, g, with_images=True)
    imgs = {k: base64.b64decode(v) for k, v in b["images"].items()}
    box = b["message"]["components"][0]
    parts = []
    for c in box["components"]:
        if c["type"] == 10:
            parts.append(md(c["content"]))
        elif c["type"] == 14:
            parts.append("<hr>")
        elif c["type"] == 12:
            its = [it["media"]["url"].split("/")[-1][:-4] for it in c["items"]]
            parts.append(f'<div class="gal{" one" if len(its) == 1 else ""}">' + "".join(f'<img src="{data_url(imgs[n])}">' for n in its if n in imgs) + "</div>")
        elif c["type"] == 1:
            parts.append('<div class="row">' + "".join(
                f'<span class="sel"><span>{html.escape(x.get("placeholder", ""))}</span><span>▾</span></span>' if x.get("type") == 3
                else f'<span class="btn">{html.escape(x["label"])}</span>' for x in c["components"]) + "</div>")
    return f'<div class="box" style="--c:#{box.get("accent_color", 0):06x}">' + "".join(parts) + "</div>", b


def hook_html(rep, lang="zh"):
    pay, files = P.with_images(rep, P.discord_payload(rep, lang), lang)
    fm = dict(files)
    out = []
    for e in pay["embeds"]:
        s = f'<div class="box embed" style="--c:#{e.get("color", 0):06x}">'
        if e.get("author"):
            s += f'<div class="sub">{html.escape(e["author"]["name"])}</div>'
        if e.get("title"):
            s += f'<div class="title">{html.escape(e["title"])}</div>'
        s += md(e.get("description", ""))
        if e.get("fields"):
            s += '<div class="fields">' + "".join(
                f'<div class="{"" if f.get("inline") else "f1"}"><div class="fn">{html.escape(f["name"])}</div><div class="fv">{md(f["value"])}</div></div>'
                for f in e["fields"]) + "</div>"
        if e.get("image"):
            n = e["image"]["url"].split("//")[-1]
            if n in fm:
                s += f'<img src="{data_url(fm[n])}">'
        if e.get("footer"):
            s += f'<div class="foot">{html.escape(e["footer"]["text"])}</div>'
        out.append(s + "</div>")
    return "".join(out), pay


def shoot(out, cases):
    from playwright.sync_api import sync_playwright
    res = {}
    with sync_playwright() as pw:
        from tests.ui import sw_env
        br = sw_env.launch(pw)
        pg = br.new_page(viewport={"width": 700, "height": 900})
        for name, body in cases:
            pg.set_content(f"<html><head><meta charset=utf-8><style>{CSS}</style></head><body>{body}</body></html>")
            pg.wait_for_timeout(300)
            h = pg.evaluate("() => document.body.scrollHeight")
            pg.screenshot(path=os.path.join(out, f"discord-{name}.png"), full_page=True)
            res[name] = h
        br.close()
    return res


def main(out="/tmp/r210img"):
    os.makedirs(out, exist_ok=True)
    reps = [("sim", RC.sim_rep())]
    if "NA1_5698948250" in H.real_ids():
        m, t = H.load("NA1_5698948250")
        reps.append(("real", H.rated(m, t, party=(0, 1, 2), rank={"tier": "MASTER", "division": "", "n": 10})))
    cases, meta = [], {}
    for tag, rep in reps:
        for lang in ("zh", "en"):
            bh, b = bot_html(rep, lang)
            hh, pay = hook_html(rep, lang)
            cases += [(f"bot-{tag}-{lang}", bh), (f"webhook-{tag}-{lang}", hh)]
            txt = [c["content"] for c in b["message"]["components"][0]["components"] if c["type"] == 10]
            meta[f"bot-{tag}-{lang}"] = (B.text_total(b["message"]), sum(x.count("\n") + 1 for x in txt), B.count_components(b["message"]))
            meta[f"webhook-{tag}-{lang}"] = (P._total(pay["embeds"]), sum(e.get("description", "").count("\n") + 1 for e in pay["embeds"]), len(pay["embeds"]))
    for name, h in shoot(out, cases).items():
        print(f"{name}: height {h}px = {h / 900:.1f} screens of 900px; chars/lines/components-or-embeds = {meta[name]}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
