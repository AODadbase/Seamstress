"""战报小窗页面（seamstress/ui/overlay.html）的浏览器测试环境（不是测试文件），照 D1 mini_env.py 的路子：
进程内只读静态服务器（ui/ 目录 + /ui-tokens.css 走 app.ui_tokens_css()），/api/** 用 page.route 桩（计数）。
图用 overlay.build_report 真出（tests/r210_sim seed 3，峡谷）；MINI_DIMS 两种尺寸在这个进程里临时切换（不改源码），按 (语言, 主题, 尺寸) 缓存。"""
from __future__ import annotations

import copy
import functools
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))
from mini_env import CHROME, launch, serve  # noqa: E402,F401  （同一个静态服务器 / 浏览器启动）

W, H = 436, 308
THEMES = ("ink", "blue-white", "")          # 墨白 / 蓝白 / 格温（地址里的 ?theme=，与 miniwin.url() 同一取值）


@functools.lru_cache(maxsize=None)
def _rep():
    from seamstress import postgame as P
    from tests import r210_sim as SIM
    g = SIM.simulate(seed=3, v5=True)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": None})
    P.assign_titles(rep)
    return rep


def report(lang="zh", theme="", dims=False):
    """build_report 的结果（图 = data URI）。theme 是界面主题；图的主题按 overlay.theme_setting（蓝白 / 格温 → 格温深色图，墨白 → 墨白图），
    图的语言按 charts._lang（charts 只有 zh / en）。同一份图只出一次。"""
    from seamstress import charts
    from seamstress import overlay as OV
    return _report(charts._lang(lang), OV.theme_setting({"ui_theme": theme}), bool(dims))


@functools.lru_cache(maxsize=None)
def _report(lang, img_theme, dims):
    from seamstress import overlay as OV
    old = OV.MINI_DIMS
    OV.MINI_DIMS = dims
    try:
        return OV.build_report(_rep(), lang, True, img_theme)
    finally:
        OV.MINI_DIMS = old


def state(lang="zh", theme="", dims=False, motion="full", left=47.0, total=60, keys=("card", "radar", "trends"), empty=False):
    """overlay_report {full:true} 的形状（overlay.Overlay.state）。"""
    s = {"state": "empty" if empty else "report", "preview": False, "secs_left": left, "secs_total": total, "held": False,
         "closing": "", "gen": 1, "lang": lang, "motion": motion, "opacity": 1.0, "theme": "ink" if theme == "ink" else "gwen",
         "_theme": theme}                    # _theme：页面地址里的 ?theme=（Page 用，不发给页面）
    if not empty:
        rp = report(lang, theme, dims)
        s.update({"head": rp["head"], "card_motion": None})
        for k in ("radar", "trends", "card"):
            s[k] = rp[k] if k in keys else None
    else:
        s.update({"head": None, "radar": None, "trends": None, "card": None, "card_motion": None})
    return s


class Page:
    """一个战报小窗页面。st = overlay_report 的返回（full 时带图）；calls 记下每次请求（名字, 参数）。
    tab：先写进 localStorage.ov_tab（页面记住的页签）。"""

    def __init__(self, browser, port, st, dpr=1, api=None, reduce=False, tab=None, theme=None, wait=True, scrollbars=True, size=None):
        self.st = st
        self.calls: list = []
        self.api = {"overlay_report": self._report, "overlay_hold": True, "overlay_close": True, "overlay_resize": True, "overlay_edge": True}
        self.api.update(api or {})
        vw, vh = size or (W, H)
        self.ctx = browser.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=dpr,
                                       reduced_motion="reduce" if reduce else "no-preference")
        self.p = self.ctx.new_page()
        self.p.route("**/api/**", self._route)
        if tab:
            self.p.add_init_script(f"try{{localStorage.setItem('ov_tab',{json.dumps(tab)})}}catch(e){{}}")
        th = st.get("_theme", "") if theme is None else theme
        self.p.goto(f"http://127.0.0.1:{port}/overlay.html?theme={th}")
        if wait:
            self.p.wait_for_function("() => window.__ov && window.__ov.ready()", timeout=15000)

    def _report(self, a):
        s = copy.deepcopy(self.st)
        s.pop("_theme", None)
        if not a.get("full"):
            for k in ("head", "radar", "trends", "card", "card_motion"):
                s.pop(k, None)
        return s

    def _route(self, route):
        name = route.request.url.rsplit("/api/", 1)[1].split("?")[0]
        try:
            args = json.loads(route.request.post_data or "{}")
        except Exception:
            args = {}
        self.calls.append((name, args))
        h = self.api.get(name)
        data = h(args) if callable(h) else copy.deepcopy(h)
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "data": data}))

    def n(self, name, **match):
        return len([c for c in self.calls if c[0] == name and all(c[1].get(k) == v for k, v in match.items())])

    def settle(self):
        self.p.wait_for_function("() => document.getAnimations().every(a => a.playState !== 'running' || a.effect?.target?.id === 'spool')",
                                 timeout=5000)

    def frame(self):
        self.p.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")

    def freeze(self):
        """手动时钟：把倒计时线以外的动画全部暂停，之后 adv(ms) 统一推进（新建的动画由页面的 __ov.track 收进来）。"""
        self.p.evaluate("() => window.__ov.freeze()")

    def adv(self, ms):
        self.p.evaluate("ms => window.__ov.adv(ms)", ms)

    def close(self):
        self.ctx.close()
