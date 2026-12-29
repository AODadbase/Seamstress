"""丝绸配乐屏场景大字（stage.js fitTitle）在两个提交之间是否逐像素相同（round9 PR-5 PM 裁定 3）。

用法：python tools/title_fit_parity.py <提交 A> [提交 B，默认 = 工作区]
  例：python tools/title_fit_parity.py 34a65e5 HEAD

对每个提交：用 git worktree 检出到临时目录，起一个本地 http.server，用 Playwright Chromium 打开真实 index.html（接口全是桩），
丝绸外观 × 720 / 960 / 1280 / 1440 × 格温深蓝 / 墨白 / 蓝白 × 中文 / 英文 × 19 个场景在放 + 「还没有配乐」空状态（共 480 张），
记下 #st-name 的计算字号、是否省略、文字盒子，并截 #st-name 的盒子。两边逐张比：字号 / 省略 / 文字盒子相同、截图像素差 = 0 才算通过。
动效设成 off，截图时 animations=disabled。只比较中 / 英（日文按 PR-5 的复量修改本来就会变）。
"""
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CHROME_CANDIDATES = ["/usr/bin/google-chrome", "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"]
SIZES = [(720, 450), (960, 680), (1280, 800), (1440, 900)]
THEMES = ["", "ink", "blue-white"]
LANGS = ["zh", "en"]
SC = [("client", ["lobby", "matchmaking", "champ_select"]), ("rift", ["rift", "first_blood", "dragon", "voidgrubs", "baron", "elder_dragon"]),
      ("fight", ["solo_kill", "double_kill", "triple_kill", "quadra_kill", "pentakill", "last_alive", "ally_wipe", "enemy_wipe"]), ("result", ["victory", "defeat"])]
IDS = [i for _, ids in SC for i in ids]
MEASURE = """() => { const e = document.querySelector('#st-name'), r = e.getBoundingClientRect(), g = document.createRange(); g.selectNodeContents(e);
  const t = g.getBoundingClientRect();
  return {text: e.textContent, fs: getComputedStyle(e).fontSize, clip: e.classList.contains('st-clip'), box: [r.x, r.y, r.width, r.height], tbox: [t.x, t.y, t.width, t.height]}; }"""


def render(ui):
    from playwright.sync_api import sync_playwright
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1", "-d", ui], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1)
    res = {}
    try:
        with sync_playwright() as pw:
            exe = next((c for c in CHROME_CANDIDATES if os.path.exists(c)), None)
            b = pw.chromium.launch(**({"executable_path": exe} if exe else {}))
            for w, h in SIZES:
                for theme in THEMES:
                    for lang in LANGS:
                        for music in (True, False):
                            res.update(_one(b, port, w, h, theme, lang, music))
            b.close()
    finally:
        srv.terminate()
    return res


def _one(b, port, w, h, theme, lang, music):
    cur = {"playing": ""}
    S = {"general": {"language": lang, "player_confirmed": True, "motion_level": "off", "platform": "linux", "nav_page": "music", "ui_look": "silk", "ui_theme": theme},
         "moments": {i: {"enabled": True, "game_volume": 1.0, "team": "any"} for i in IDS}, "groups": [{"group": g, "ids": ids} for g, ids in SC], "players": [], "version": "x"}
    mom = [{"group": g, "items": [{"id": i, "enabled": True, "local": False, "phase": "", "type": "playlist" if music else "", "ref": "p" if music else "",
                                   "label": "Mix" if music else "", "count": 3 if music else 0, "tarot": None} for i in ids]} for g, ids in SC]

    def route(r):
        n = r.request.url.split("/api/")[1].split("?")[0]
        if n == "settings_get":
            body = {"ok": True, "data": S}
        elif n == "moments":
            body = {"ok": True, "data": mom}
        elif n == "state":
            sc = cur["playing"]
            body = {"ok": True, "data": {"playing": sc, "paused": False, "track": "Song A" if sc else "", "song": sc + "-0" if sc else "", "bpm": 120, "pos": 30, "dur": 200,
                                         "phase": "Lobby", "lcu": True, "party_rev": 1}}
        elif n == "scene_queue":
            body = {"ok": True, "data": {"songs": [], "current": "", "loop": False, "kind": "playlist", "label": "Mix"}}
        else:
            body = {"ok": False, "error": "stub"}
        r.fulfill(status=200, content_type="application/json", body=json.dumps(body))
    ctx = b.new_context(viewport={"width": w, "height": h})
    p = ctx.new_page()
    p.route("**/api/**", route)
    p.goto(f"http://127.0.0.1:{port}/index.html?look=silk&theme={theme}")
    p.wait_for_function("() => typeof SET !== 'undefined' && SET && typeof GROUPS !== 'undefined' && GROUPS.length && window.STAGE && STAGE.on()")
    p.evaluate("""() => { document.getElementById('splash')?.remove(); document.documentElement.classList.remove('boot');
                         document.querySelectorAll('.modal.on').forEach(m => m.classList.remove('on')); document.querySelector('#wizard')?.remove(); }""")
    p.evaluate("() => document.fonts.ready")
    out = {}
    for sc in (IDS if music else ["(empty)"]):
        if music:
            cur["playing"] = sc
            p.wait_for_function("(s) => document.querySelector('#stage').dataset.scene === s && document.querySelector('#stage').dataset.state === 'play'", arg=sc)
        else:
            p.wait_for_function("() => document.querySelector('#stage').dataset.state === 'empty'")
        p.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
        info = p.evaluate(MEASURE)
        x, y, ww, hh = info["box"]
        info["png"] = p.screenshot(clip={"x": x, "y": y, "width": ww, "height": hh}, animations="disabled", caret="hide")
        out[f"{w}x{h}|{theme or 'navy'}|{lang}|{sc}"] = info
    ctx.close()
    return out


def checkout(ref, tmp):
    d = os.path.join(tmp, ref.replace("/", "_"))
    subprocess.run(["git", "-C", ROOT, "worktree", "add", "--detach", "-f", d, ref], check=True, capture_output=True)
    return d


def main():
    from PIL import Image, ImageChops
    import io
    refs = sys.argv[1:3]
    if not refs:
        sys.exit(__doc__)
    tmp = tempfile.mkdtemp(prefix="title-parity-")
    dirs = []
    try:
        for ref in refs:
            dirs.append(checkout(ref, tmp))
        if len(refs) == 1:
            dirs.append(ROOT)
        a, b = (render(os.path.join(d, "seamstress", "ui")) for d in dirs)
    finally:
        for d in dirs:
            if d != ROOT:
                subprocess.run(["git", "-C", ROOT, "worktree", "remove", "--force", d], capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)
    assert a.keys() == b.keys(), set(a) ^ set(b)
    bad, px, shrunk = [], 0, 0
    base = {}
    for k, v in a.items():
        g = k.rsplit("|", 1)[0]
        base[g] = max(base.get(g, 0), float(v["fs"][:-2]))
    for k in a:
        x, y = a[k], b[k]
        ia, ib = (Image.open(io.BytesIO(z["png"])).convert("RGBA") for z in (x, y))
        if ia.size != ib.size:
            n = -1
        else:
            d = ImageChops.difference(ia, ib)
            n = sum(1 for q in (d.get_flattened_data() if hasattr(d, "get_flattened_data") else d.getdata()) if q != (0, 0, 0, 0))
        px += max(n, 0)
        if n or any(x[f] != y[f] for f in ("text", "fs", "clip", "tbox")):
            bad.append((k, n, x["fs"], y["fs"], hashlib.sha256(x["png"]).hexdigest()[:8], hashlib.sha256(y["png"]).hexdigest()[:8]))
        if float(x["fs"][:-2]) < base[k.rsplit("|", 1)[0]] - .01:
            shrunk += 1
    print(f"{refs[0]} vs {refs[1] if len(refs) > 1 else 'worktree'}: {len(a)} title renders, {shrunk} of them shrunk by fitTitle; "
          f"changed renders {len(bad)}, changed pixels {px}")
    for x in bad[:40]:
        print("  DIFF", x)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
