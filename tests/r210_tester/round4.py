"""R210 round-4 tester: the twelve preview images from real cached matches (owner shown as AOD, everyone else Player N).

    python -m tests.r210_tester.round4 [outdir] [srMatchId]      (default /tmp/r4/preview)

r210-card.png / -en (owner's SR win), r210-card-loss.png (same match from the losing side: team line beside the wordmark),
r210-trends.png (default view), r210-trends-select.png (Discord mock: multi-select open + the "only you" redraw with enemies),
r210-discord.png, r210-subdims.png, r210-radar.png, r210-aram.png, r210-arena.png, r210-app-panel.png (drill-down opened to
sub-dimensions), r210-app-trends.png (SVG chart + toggle column). Raw data never enters the repo (dirs: see round2.py).
"""
from __future__ import annotations

import base64
import html
import json
import os
import sys

from seamstress import charts, discord_bot as B, postgame as P
from tests.r210_tester import discord_mock as DM, round2 as R2, round3 as R3

CSS = """.opts{background:#2b2d31;border:1px solid #1e1f22;border-radius:8px;padding:4px 0;margin-top:4px}
.opt{display:flex;align-items:center;justify-content:space-between;padding:7px 12px}.opt b{display:block;font-weight:500;font-size:15px;color:#f2f3f5}
.opt small{font-size:13px;color:#949ba4}.ck{width:20px;height:20px;border-radius:5px;border:2px solid #80848e;box-sizing:border-box;flex:none}
.ck.on{background:#5865f2;border-color:#5865f2;position:relative}.ck.on::after{content:"";position:absolute;left:5px;top:1px;width:5px;height:10px;border:solid #fff;border-width:0 2px 2px 0;transform:rotate(45deg)}
.sel.v{color:#dbdee1}.sel.v span:first-child{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.two{display:flex;gap:24px;align-items:flex-start;width:1260px}
.eph{font-size:13px;color:#949ba4;margin:2px 0 6px}"""


def losing(mid):
    """The same match seen from the losing side (first loser plays the owner)."""
    d = R2.ids()[mid]
    m, _t = R2.load(mid, d)
    me = next(i for i, p in enumerate(m["info"]["participants"]) if not p.get("win"))
    rep, _m, _t = R2.rep_of(mid, d, me=me)
    k = 0
    for p in rep.players:
        if p.me:
            p.name = R3.OWNER_NAME
        else:
            k += 1
            p.name = f"Player{k}"
    return rep


def select_html(rep, lang="zh"):
    """Main message's trends image with the multi-select open (left) and the ephemeral redraw after picking (right)."""
    b = B.bundle(rep, {"language": lang, "discord_channel_id": "123456789012345678"}, with_images=True)
    tr = b["trend"]
    opts = tr["options"]
    rows = charts.rank_rows_from_report(rep, "all", lang)
    L = charts.trend_layers(rows, P.curve_of(rep), lang)
    them = [o["value"] for o in opts if o["value"].startswith("them:")]
    me = next(ln["slot"] for ln in L["view"]["lines"] if ln["me"])
    us = [o["value"] for o in opts if o["value"].startswith("us:")]
    pick = ["avg:us", us[0], me, "avg:them"] + them[:2]
    pick = [o["value"] for o in opts if o["value"] in pick]
    png0 = charts.render_trends(None, None, lang, layers=L)
    png1 = charts.render_trends(None, None, lang, show=pick, layers=L)
    label = lambda vs: ", ".join(o["label"] for o in opts if o["value"] in vs)                    # noqa: E731
    sel = lambda vs, arrow: f'<div class="row"><span class="sel v"><span>{html.escape(label(vs))}</span><span>{arrow}</span></span></div>'   # noqa: E731
    menu = '<div class="opts">' + "".join(
        f'<div class="opt"><span><b>{html.escape(o["label"])}</b><small>{html.escape(o.get("description", ""))}</small></span>'
        f'<span class="ck{" on" if o["value"] in pick else ""}"></span></div>' for o in opts) + "</div>"
    left = f'<div class="box" style="--c:#5865f2"><div class="gal one"><img src="{DM.data_url(png0)}"></div>{sel([o["value"] for o in opts if o.get("default")], "▴")}{menu}</div>'
    names = tr["labels"]["sep"].join(o["short"] for o in opts if o["value"] in pick) if tr["labels"].get("sep") else ""
    head = tr["labels"]["picked"].format(n=len(pick)) + " · ".join(o["short"] for o in opts if o["value"] in pick)
    right = (f'<div><div class="box" style="--c:#5865f2"><div class="t sub">{html.escape(head)}</div>'
             f'<div class="gal one"><img src="{DM.data_url(png1)}"></div>{sel(pick, "▾")}</div>'
             f'<div class="eph">仅你可见 · Only you can see this</div></div>')
    del names
    return f'<style>{CSS}</style><div class="two"><div>{left}</div>{right}</div>', pick


def panel(game, out, mode, w=1100, h=720, lang="zh"):
    """mode = "drill" (first player's score bar open, two dimensions opened to sub-dimensions) / "trends" (fold open, two enemies on)."""
    from playwright.sync_api import sync_playwright
    from tests.r210_tester import shoot_panel as SP
    from tests.r210_tester.shoot_panel import DP, E
    fix = SP.custom_fixture(game)
    mine = game["teams"][0]["players"]
    for i, m in enumerate(fix["data"]["mates"]):
        m["me"] = bool(mine[i].get("me"))
    srv, port = E.serve()
    try:
        with sync_playwright() as pw:
            br = E.launch(pw)
            st = DP.stubs(debrief_chart=SP.chart_stub(fix))
            st["debrief"] = fix
            pg = E.Page(br, port, None, w=w, h=h, lang=lang, stub=st, page="party", motion="off", manual=True)
            pg.p.wait_for_function("() => window.DEBRIEF && DEBRIEF._S.list && DEBRIEF._S.rev != null")
            pg.js("() => localStorage.removeItem('debrief_open')")
            DP.show(pg)
            pg.adv(1500, 40)
            if mode == "drill":
                pg.js("() => { const me = document.querySelector('#db .db-row.me').closest('.db-pl').querySelector('.db-sbar'); me.click(); }")
                pg.adv(300, 40)
                pg.js("() => [...document.querySelectorAll('#db .db-dd .axh')].slice(0, 2).forEach(b => b.click())")
            else:
                pg.js("() => document.querySelector('#db .rc-fold-trends .fh').click()")
                pg.adv(300, 40)
                pg.js("() => [...document.querySelectorAll('#db .db-tg')].filter(x => x.dataset.slot.startsWith('them:')).slice(1, 3).forEach(x => x.click())")
            pg.adv(600, 40)
            pg.p.wait_for_timeout(500)
            info = pg.js("""() => { const db = document.querySelector('#db'); return {h: db.scrollHeight, w: db.clientWidth, over: db.scrollWidth > db.clientWidth + 1,
                bars: db.querySelectorAll('.db-sbar').length, dims: db.querySelectorAll('.db-dd:not([hidden]) .axh').length, subs: db.querySelectorAll('.db-dd .ax.open li').length,
                lines: [...db.querySelectorAll('.ln:not(.off)')].map(g => g.dataset.slot), team: db.querySelector('.db-team').textContent}; }""")
            pg.p.set_viewport_size({"width": w, "height": min(12000, int(info["h"]) + 200)})
            pg.p.wait_for_timeout(300)
            if mode == "drill":
                box = pg.p.locator("#db").bounding_box()
                end = pg.js("() => { const p = document.querySelectorAll('#db .db-pl'); return p[p.length - 1].getBoundingClientRect().bottom; }")
                pg.p.screenshot(path=out, clip={"x": box["x"], "y": box["y"], "width": box["width"], "height": end - box["y"] + 16})
            else:
                pg.p.locator("#db .rc-fold-trends").screenshot(path=out)
            print(os.path.basename(out), w, h, info, "errs:", pg.errs[:3])
            pg.ctx.close()
            br.close()
    finally:
        srv.terminate()


def main(out="/tmp/r4/preview", sr="NA1_5692722683"):
    os.makedirs(out, exist_ok=True)
    put = lambda n, b: open(os.path.join(out, n), "wb").write(b)                       # noqa: E731
    rep, _m = R3.real(sr, party=(0, 1, 2, 3, 4))
    for lang, name in (("zh", "r210-card.png"), ("en", "r210-card-en.png")):
        pack = P.card_bundle(rep, lang, {"language": lang})
        put(name, pack["card"])
        print(name, pack["info"])
        if lang == "zh":
            put("r210-trends.png", pack["trends"])
            print(pack["trends_alt"])
    lost = losing(sr)
    pack = P.card_bundle(lost, "zh", {"language": "zh"})
    put("r210-card-loss.png", pack["card"])
    print("r210-card-loss.png", pack["info"], lost.team_comment, [(p.name, P.btitle_text(p, "zh")) for p in P.squad(lost)])
    me = next(p for p in rep.players if p.me)
    row = next(r for r in charts.rank_rows_from_report(rep, "mine", "zh") if r["me"])
    info: dict = {}
    put("r210-subdims.png", R3.stack(charts.render_subdims(row, P.player_dims(rep, me, "zh"), "zh", info)))
    body, b = DM.bot_html(rep, "zh")
    i = next(k for k, pl in enumerate(b["players"]) if pl["name"] == R3.OWNER_NAME)
    put("r210-radar.png", base64.b64decode(b["players"][i]["png"]))
    sel, pick = select_html(rep)
    DM.shoot(out, [("r4", body + '<div style="height:24px"></div>' + R3.reply_html(b, i)), ("sel", sel)])
    os.replace(os.path.join(out, "discord-r4.png"), os.path.join(out, "r210-discord.png"))
    os.replace(os.path.join(out, "discord-sel.png"), os.path.join(out, "r210-trends-select.png"))
    print("bundle", round(len(json.dumps(b)) / 1e6, 2), "MB; v", b["v"], "components", B.count_components(b["message"]), "picked", pick)
    for mode, name in (("ARAM", "r210-aram.png"), ("CHERRY", "r210-arena.png")):
        mid = R3.first_of(mode)
        if not mid:
            print("no cached", mode)
            continue
        r2, _ = R3.real(mid)
        pk = P.card_bundle(r2, "zh", {"language": "zh"})
        put(name, pk["card"])
        print(name, mid, pk["info"], "trends:", bool(pk["trends"]))
    game = P.game_detail(rep, with_thread=True)
    panel(game, os.path.join(out, "r210-app-panel.png"), "drill")
    panel(game, os.path.join(out, "r210-app-trends.png"), "trends")
    for w, h in ((640, 460), (1100, 720), (1440, 900)):                                   # the three window sizes, for looking at
        panel(P.game_detail(lost, with_thread=True), os.path.join(out, f"size-{w}-drill.png"), "drill", w, h)
        panel(game, os.path.join(out, f"size-{w}-trends.png"), "trends", w, h, "en")


if __name__ == "__main__":
    main(*sys.argv[1:3])
