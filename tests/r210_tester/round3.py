"""R210 round-3 tester: the eight preview images from real cached matches (owner shown as AOD, everyone else Player N).

    python -m tests.r210_tester.round3 [outdir] [srMatchId]      (default /tmp/r3/preview)

Writes r210-card.png, r210-card-en.png, r210-curves5.png, r210-subdims.png, r210-discord.png, r210-aram.png, r210-arena.png,
r210-app-panel.png. Raw data never enters the repo (dirs: see round2.py).
"""
from __future__ import annotations

import base64
import html
import io
import json
import os
import sys

from seamstress import charts, discord_bot as B, postgame as P
from tests.r210_tester import discord_mock as DM, round2 as R2

OWNER_NAME = "AOD"


def real(mid, party=None):
    rep, m, _t = R2.rep_of(mid, R2.ids()[mid], party=party)
    k = 0
    for p in rep.players:
        if p.me:
            p.name = OWNER_NAME
        else:
            k += 1
            p.name = f"Player{k}"
    return rep, m


def first_of(mode, need_timeline=False):
    for mid, d in R2.ids().items():
        m, t = R2.load(mid, d)
        if m["info"].get("gameMode") == mode and (t is not None or not need_timeline):
            return mid
    return None


def stack(pngs, gap=24, bg=(49, 51, 56)):
    from PIL import Image
    ims = [Image.open(io.BytesIO(b)).convert("RGB") for b in pngs if b]
    w, h = max(i.width for i in ims), sum(i.height for i in ims) + gap * (len(ims) - 1)
    out = Image.new("RGB", (w, h), bg)
    y = 0
    for im in ims:
        out.paste(im, (0, y))
        y += im.height + gap
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def reply_html(b, i):
    """The "only you can see this" reply for player i, drawn from the stored reply components."""
    pl = b["players"][i]
    imgs = {str(i): base64.b64decode(pl["png"]) if pl["png"] else None}
    for n, pg in enumerate(pl["pages"]):
        imgs[f"{i}p{n + 1}"] = base64.b64decode(pg)
    parts = ['<div class="t sub">仅你可见 · Only you can see this</div>']
    for c in pl["reply"]:
        if c["type"] == 12:
            n = c["items"][0]["media"]["url"].split("/")[-1][:-4]
            if imgs.get(n):
                parts.append(f'<div class="gal one"><img src="{DM.data_url(imgs[n])}"></div>')
        elif c["type"] == 10:
            parts.append(DM.md(c["content"]))
        elif c["type"] == 17:
            parts.append('<div class="box" style="--c:#4e5058">' + "".join(DM.md(x["content"]) for x in c["components"]) + "</div>")
    return '<div style="width:600px">' + "".join(parts) + "</div>"


def panel(game, out, lang="zh", w=1100):
    from playwright.sync_api import sync_playwright
    from tests.r210_tester import shoot_panel as SP
    from tests.r210_tester.shoot_panel import DP, E
    fix = SP.custom_fixture(game)
    mine = game["teams"][0]["players"]
    for i, m in enumerate(fix["data"]["mates"]):                 # the fixture's "me" is its first member; here it is the owner
        m["me"] = bool(mine[i].get("me"))
    srv, port = E.serve()
    try:
        with sync_playwright() as pw:
            br = E.launch(pw)
            st = DP.stubs(debrief_chart=SP.chart_stub(fix))
            st["debrief"] = fix
            pg = E.Page(br, port, None, w=w, h=900, lang=lang, stub=st, page="party", motion="off", manual=True)
            pg.p.wait_for_function("() => window.DEBRIEF && DEBRIEF._S.list && DEBRIEF._S.rev != null")
            DP.show(pg)
            pg.adv(1500, 40)
            # open: trends, the first two members, and inside them the rating breakdown with two dimensions expanded
            for _ in range(3):
                pg.js("""() => [...document.querySelectorAll('#db .db-body .rc-fold')].forEach(x => {
                    const head = (x.querySelector('.fh') || x).innerText || ''; const mates = x.closest('.db-mates');
                    const want = /每人走势|领先曲线|Rating by minute|Lead curve/.test(head) || (mates && [...mates.children].indexOf(x) < 2)
                        || (x.classList.contains('db-sxf') && [...x.closest('.db-mates').children].indexOf(x.closest('.db-mates > *')) < 2);
                    if (x._f && want && !x._f.isOpen()) x._f.set(true, false); })""")
                pg.adv(800, 40)
                pg.p.wait_for_timeout(400)
            pg.js("() => [...document.querySelectorAll('#db .db-sx')].forEach(l => [...l.querySelectorAll('.axh')].slice(0, 2).forEach(b => b.click()))")
            pg.adv(600, 40)
            pg.p.wait_for_timeout(800)
            info = pg.js("""() => { const db = document.querySelector('#db'); return {h: db.scrollHeight,
                badges: [...db.querySelectorAll('.db-row .db-btn .no')].map(x => x.textContent), open: db.querySelectorAll('.db-sx .ax.open').length,
                subs: [...db.querySelectorAll('.db-sx .ax.open li')].slice(0, 4).map(x => x.innerText.replace(/\\n/g, ' | ')),
                charts: [...db.querySelectorAll('.db-chart img')].map(i => [i.naturalWidth, i.naturalHeight])}; }""")
            pg.p.set_viewport_size({"width": w, "height": min(12000, int(info["h"]) + 200)})
            pg.p.wait_for_timeout(300)
            pg.p.locator("#db").screenshot(path=out)
            print("panel", info, "errs:", pg.errs[:3])
            pg.ctx.close()
            br.close()
    finally:
        srv.terminate()


def main(out="/tmp/r3/preview", sr="NA1_5692722683"):
    os.makedirs(out, exist_ok=True)
    put = lambda n, b: open(os.path.join(out, n), "wb").write(b)                       # noqa: E731
    rep, _m = real(sr, party=(0, 1, 2, 3, 4))
    for lang, name in (("zh", "r210-card.png"), ("en", "r210-card-en.png")):
        pack = P.card_bundle(rep, lang, {"language": lang})
        put(name, pack["card"])
        print(name, pack["info"])
        if lang == "zh":
            put("r210-curves5.png", pack["trends"])
            print(pack["trends_alt"])
    me = next(p for p in rep.players if p.me)
    row = next(r for r in charts.rank_rows_from_report(rep, "mine", "zh") if r["me"])
    info: dict = {}
    pages = charts.render_subdims(row, P.player_dims(rep, me, "zh"), "zh", info)
    put("r210-subdims.png", stack(pages))
    print("subdims", [len(x) for x in pages], info)
    # Discord: main message + the reply after picking the owner in the dropdown
    body, b = DM.bot_html(rep, "zh")
    i = next(k for k, pl in enumerate(b["players"]) if pl["name"] == OWNER_NAME)
    DM.shoot(out, [("r3", body + '<div style="height:24px"></div>' + reply_html(b, i))])
    os.replace(os.path.join(out, "discord-r3.png"), os.path.join(out, "r210-discord.png"))
    print("bundle", round(len(json.dumps(b)) / 1e6, 2), "MB; components", B.count_components(b["message"]),
          "reply", [c["type"] for c in b["players"][i]["reply"]])
    for mode, name in (("ARAM", "r210-aram.png"), ("CHERRY", "r210-arena.png")):
        mid = first_of(mode)
        if not mid:
            print("no cached", mode)
            continue
        r2, _ = real(mid)
        pack = P.card_bundle(r2, "zh", {"language": "zh"})
        put(name, pack["card"])
        bb = B.bundle(r2, {"language": "zh", "discord_channel_id": "123456789012345678"})
        print(name, mid, pack["info"], "trends:", bool(pack["trends"]), "bundle", round(len(json.dumps(bb)) / 1e6, 2), "MB",
              "pages", sorted({len(pl["pages"]) for pl in bb["players"]}), "players", len(bb["players"]))
    panel(P.game_detail(rep, with_thread=True), os.path.join(out, "r210-app-panel.png"))


if __name__ == "__main__":
    main(*sys.argv[1:3])
