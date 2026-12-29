"""diag（临时，不合并）：PR 171 丝绸配乐屏在真系统字体下的截图——Mac WebKit（苹方）/ Windows Chromium（微软雅黑），1440×900，navy / ink，zh；
夹具 = test_silk_static 的 REAL_*（landing/pr4b 截图同一套）。另存「大厅」所在元素的位置和实际用到的字体（Chromium 走 CDP）。"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests", "ui"))
os.chdir(ROOT)
import sw_env as E  # noqa: E402
import test_stage_skeleton as SK  # noqa: E402
import test_silk_static as SS  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

kind, out = sys.argv[1], sys.argv[2]                                  # kind: mac-webkit / win-chromium
SK.GROUPS[:] = SS.REAL_GROUPS
SK.SONGS.clear(); SK.SONGS.update(SS.REAL_SONGS)
SK.OFF.clear(); SK.OFF.update(SS.REAL_OFF)
for k in SS.REAL_SONGS:
    SK.PHASE.setdefault(k, "InProgress")
os.makedirs(out, exist_ok=True)
FIND = """() => { const r = [];
  for (const el of document.querySelectorAll('body *')) {
    if (el.children.length || !el.textContent.includes('大厅')) continue;
    const rg = document.createRange(); rg.selectNodeContents(el); const b = rg.getBoundingClientRect(); if (!b.width || !b.height) continue;   // 字形本身的范围（不是盒子）
    const cs = getComputedStyle(el);
    r.push({sel: el.id ? '#' + el.id : el.className, text: el.textContent.trim(), rect: [b.left, b.top, b.width, b.height],
            font: cs.fontFamily, weight: cs.fontWeight, size: cs.fontSize, synth: cs.fontSynthesis || ''});
  } return r; }"""
meta = {}
srv, port = E.serve()
with sync_playwright() as pw:
    b = pw.webkit.launch() if kind.startswith("mac") else E.launch(pw)          # E.launch：本机有固定 Chrome 就用，CI 上是 Playwright 自带 Chromium
    meta["browser"] = [kind, b.version]
    for th in ("navy", "ink"):
        S = SK.Stage((b, port), look="silk", w=1440, h=900, motion="full", lang="zh", playing="lobby")
        if th != "navy":
            S.js("(t) => { document.documentElement.dataset.theme = t; STAGE.commit(); }", th)
        S.js("() => { document.activeElement && document.activeElement.blur(); const s = MUSIC._S; s.pos = 74; s.dur = 200; s.at = performance.now(); STAGE.commit(); }")
        S.P.p.wait_for_timeout(1500)
        hits = S.js(FIND)
        if not kind.startswith("mac"):                                 # Chromium：问 CDP 这几个元素实际用的系统字体
            cdp = S.P.p.context.new_cdp_session(S.P.p)
            cdp.send("DOM.enable"); cdp.send("CSS.enable")
            root = cdp.send("DOM.getDocument", {"depth": -1})["root"]["nodeId"]
            for h in hits:
                sel = h["sel"] if h["sel"].startswith("#") else "." + ".".join(h["sel"].split())
                try:
                    nid = cdp.send("DOM.querySelector", {"nodeId": root, "selector": sel})["nodeId"]
                    h["platform_fonts"] = cdp.send("CSS.getPlatformFontsForNode", {"nodeId": nid})["fonts"]
                except Exception as ex:  # noqa: BLE001
                    h["platform_fonts"] = str(ex)
        # 哪个系统字体真的画了「大厅」：同字号同字重，候选字体 + 页面字体栈各画一次，像素相同的就是（WebKit 没有 CDP）
        meta.setdefault("ident", S.js("""() => { const cands = ['PingFang SC', 'Hiragino Sans GB', 'Hiragino Sans', 'Heiti SC', 'STHeiti', 'Microsoft YaHei UI', 'Microsoft YaHei', 'Noto Sans CJK SC', 'WenQuanYi Zen Hei'];
          const draw = (font) => { const c = document.createElement('canvas'); c.width = 600; c.height = 260; const g = c.getContext('2d');
            g.font = font; g.fillStyle = '#000'; g.textBaseline = 'top'; g.fillText('大厅', 4, 4); return [g.measureText('大厅').width, c.toDataURL()]; };
          const out = {};
          for (const el of [document.querySelector('#st-name'), document.querySelector('.lg-card[data-scene=lobby] .lg-name')]) {
            const cs = getComputedStyle(el), base = draw(cs.fontWeight + ' ' + cs.fontSize + ' ' + cs.fontFamily);
            const r = {page: base[0], same: [], widths: {}};
            for (const f of cands) { const d = draw(cs.fontWeight + ' ' + cs.fontSize + ' "' + f + '", monospace'); r.widths[f] = d[0]; if (d[1] === base[1]) r.same.push(f); }
            const mono = draw(cs.fontWeight + ' ' + cs.fontSize + ' monospace'); r.monospace_same = mono[1] === base[1];
            out[el.id || el.className] = r; }
          return out; }"""))
        meta[th] = {"ua": S.js("() => navigator.userAgent"), "hits": hits, "errs": S.P.errs,
                    "pingfang": S.js("() => document.fonts.check('16px \"PingFang SC\"', '大厅')"),
                    "yahei": S.js("() => document.fonts.check('16px \"Microsoft YaHei UI\"', '大厅')")}
        print(th, json.dumps(meta[th], ensure_ascii=False))
        S.P.p.screenshot(path=os.path.join(out, f"{kind}-1440-{th}.png"))
        S.P.close()
    b.close()
srv.terminate()
with open(os.path.join(out, f"{kind}.json"), "w", encoding="utf-8") as f:
    json.dump(meta, f, ensure_ascii=False, indent=1)
