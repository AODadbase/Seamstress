"""赛后战报小窗：每局结束后自动弹出，显示自己的八维雷达卡和每人评分走势（与 Discord 战报同一套 PNG，charts.py 画）。

进入下一次英雄选择（或开始新的一局）就关；否则默认 60 秒后关（设置 overlay_secs），鼠标停在小窗上时暂停计时。
只是一个普通的置顶窗口：无边框、透明、不抢焦点、可拖动，位置记住。不注入游戏、不读内存。

时间由后端说了算（`deadline`）：页面每秒问一次 `overlay_report`（不带图），按 `closing` 播退场；
后端在退场动画之后再兜底销毁窗口，页面没响应也一定会关。
"""
from __future__ import annotations

import base64
import logging
import sys
import threading
import time

from . import config as config_mod

log = logging.getLogger(__name__)

# 逻辑像素（分镜：头条 36 + 一格图 420×264 + 内边距 8）
# 2.2.4：一次只显示一张（排名 / 八维 / 走势 三者切换），一格 420×264，窗口 436×308（George："不小，可以三者切换把小窗变小"）
PAD, HEAD, IMG_W, IMG_H = 8, 36, 420, 264
PREVIEW_SECS = 20
SECS_CHOICES = (30, 60, 120)
CLOSE_PHASES = ("ChampSelect", "GameStart", "InProgress")      # 进入下一次 BP / 已经开局：赛后小窗让开
EXIT_MS = {"phase": 0.12, "timeout": 0.22, "user": 0.28}       # 页面退场动画时长（秒）；后端多等一点再销毁
HOLD_TTL = 3.0                 # 悬停要靠页面每秒的轮询续上；3 秒没续（mouseleave 丢了 / 切走了）→ 当作已经移开
SKIP_MODES = ("PRACTICETOOL", "TUTORIAL")


def size_for(*_a) -> tuple[int, int]:
    """窗口大小（逻辑像素）：一格图 + 页头，和有几张图无关（切换都在同一格里）。"""
    return PAD * 2 + IMG_W, HEAD + IMG_H + PAD


def secs_setting(g: dict) -> int:
    try:
        v = int(g.get("overlay_secs") or 60)
    except (TypeError, ValueError):
        v = 60
    return v if v in SECS_CHOICES else 60


def opacity_setting(g: dict) -> float:
    """小窗不透明度（设置 overlay_opacity，0.4–1，默认 0.85）：整张卡（底布 + 图）一起透。"""
    try:
        v = float(g.get("overlay_opacity", 0.85) or 0.85)
    except (TypeError, ValueError):
        v = 0.85
    return round(max(0.4, min(1.0, v)), 2)


# 小窗里图的底色跟主题走（第 2 个 PR；界面线 V4 小窗稿 DESIGN-MINIS.md §2）。主题设置还没有落地（V4 只有原型）：
# 先读设置 `ui_theme`（"A" / "ink" / "inkwhite" = 墨白；其余 / 没有 = 现在的格温深蓝 "gwen"）。界面线落地主题开关时只要写这个键。
# V4 的 B「蓝白」是浅色主题，图还没有浅色版：B 暂时也出格温深蓝（见 impl2/IMPL2.md）。
# 取值（reviewer 1219）：语义值 "ink"（墨白）/ "blue-white"（蓝白）；旧的 "A" 兼容映射到墨白。蓝白是浅色主题，图还没有浅色版，
# 暂出格温深蓝。没有 / 不认识 → 格温深蓝。
THEME_KEYS = {"ink": "ink", "a": "ink", "inkwhite": "ink", "blue-white": "gwen", "b": "gwen", "gwen": "gwen"}

# 小窗排名整卡带不带维度条（reviewer 1219）：小窗图格 420 × 264 装不下维度条版整卡（缩到 0.41，13u 字 ≈ 5 css px）。
# 在界面线把外壳改成「排名页签按宽铺满、竖向滚动」或「排名页签时小窗加高」之前默认不带（只换主题、去字标）；
# 外壳改好后把这里改成 True，一处打开。
MINI_DIMS = False


def theme_setting(g: dict) -> str:
    return THEME_KEYS.get(str(g.get("ui_theme") or "").strip().lower(), "gwen")


def _uri(png: bytes | None, mime: str = "image/png") -> str | None:
    return (f"data:{mime};base64," + base64.b64encode(png).decode()) if png else None


def build_report(rep, lang: str = "zh", comments: bool = True, theme: str | None = None) -> dict | None:
    """theme（"gwen" / "ink"）：这一次画的所有图（雷达卡、走势、排名整卡）用该主题的底色。"""
    from . import charts
    with charts.use_theme(theme or "gwen"):
        rp = _build_report(rep, lang, comments)
    if rp is not None:
        rp["theme"] = theme or "gwen"
    return rp


def _build_report(rep, lang: str = "zh", comments: bool = True) -> dict | None:
    """赛后小窗的内容：{"head", "radar", "trends", "card", "card_motion"}（图是 data URI；card_motion = 同一张整卡的动态 WebP，
    胜 / 负字标扫光，页面在动效"完整"时用它）。左边雷达；右边一格在"走势"和"排名"
    （Discord 排名整卡：排名 + 领先曲线 + 短评）之间切换。没有评分（重开 / 练习）或一张图都画不出 → None。
    comments = 整卡画不画短评（设置开着、并且短评已经到了）。"""
    from . import charts, postgame as P
    if rep is None or getattr(rep, "sample", False) or rep.mode in SKIP_MODES or not P.rated(rep) \
            or (rep.score8 or {}).get("remake"):
        return None
    me = next((p for p in rep.players if p.me), None)
    if me is None:
        return None
    lang = charts._lang(lang)
    radar = trends = card = moving = None
    total = trank = n_all = None
    try:
        rows_all = charts.rank_rows_from_report(rep, "all", lang)
    except Exception:
        log.warning("赛后小窗：读取评分行失败", exc_info=True)
        rows_all = []
    mr = next((r for r in rows_all if r.get("me")), None)
    if mr and mr.get("scored"):
        total, trank, n_all = charts._disp(mr["total"]), mr.get("trank"), mr.get("n_all")
    try:
        head = charts.head_from_report(rep, lang)
        rows = charts.rank_rows_from_report(rep, "mine", lang)       # 斗魂的"我们这一队" ≠ 全场按队分：单独取
        row = next((r for r in rows if r.get("me")), None)
        if row is not None and row.get("scored"):
            radar = charts.render_radar_card(row, rows, head["axes"], lang)
    except Exception:
        log.warning("赛后小窗：雷达卡生成失败", exc_info=True)
    arena = rep.mode == "CHERRY"
    curve = None
    if not arena and rows_all:
        try:
            curve = P.curve_of(rep)
            if curve and curve.get("players"):
                trends = charts.render_trends(rows_all, curve, lang)
        except Exception:
            log.warning("赛后小窗：走势图生成失败", exc_info=True)
    try:                                                  # 排名整卡（与 Discord 主图同一个渲染器；斗魂 = 全场）
        crows = rows_all if arena else charts.rank_rows_from_report(rep, "mine", lang)
        info: dict = {}
        # 第 2 个 PR：本机保留「我」（本机是给自己看的）、不画结果字标（小窗头条已经写了胜负），所以字标扫光的 webp
        # 没有了（card_motion = None，页面用静态图）。维度条 + 本队雷达看 MINI_DIMS（默认关，等外壳能放下）
        card = charts.render_card(crows, charts.head_from_report(rep, lang), lang, curve, "wide", info,
                                  comments=bool(comments and P.comments_ready(rep)), motion="webp", dims=MINI_DIMS, mark=False)
        moving = info.get("motion")
    except Exception:
        log.warning("赛后小窗：排名整卡生成失败", exc_info=True)
    if not radar and not trends and not card:
        return None
    head = {"win": bool(rep.win), "place": int(getattr(me, "place", 0) or 0) if rep.mode == "CHERRY" else 0,
            "mode": P.queue_label(rep, lang), "len": round(rep.length or 0),
            "champion": me.champion, "k": me.kills, "d": me.deaths, "a": me.assists,
            "total": total, "trank": trank, "n_all": n_all}
    return {"head": head, "radar": _uri(radar), "trends": _uri(trends), "card": _uri(card),
            "card_motion": _uri(moving, "image/webp") if card else None, "game_id": rep.game_id}


def _sized(rp: dict | None) -> tuple[int, int]:
    return size_for()


class Overlay:
    def __init__(self, app):
        self.app = app
        self.win = None
        self.lock = threading.Lock()
        self.report: dict | None = None        # 正在显示的内容（None = 预览 / 空状态）
        self.preview_mode = False
        self.deadline = 0.0                    # time.monotonic() 到点关
        self.total = 0
        self.held_at = 0.0                     # 鼠标停在小窗上（暂停计时）的开始时刻；0 = 没停
        self.closing = ""                      # "" / phase / timeout / user
        self.phase = ""
        self.size = size_for()
        self._timer: threading.Timer | None = None
        self._move_timer: threading.Timer | None = None
        self._gen = 0                          # 每次显示 / 关闭 +1：旧的定时器 / 销毁 / 正在建的窗口都作废
        self._loaded = False                   # 页面加载完才能 evaluate_js（否则 pywebview 会等 loaded 事件，卡住调用线程）
        self.held_seen = 0.0                   # 页面最近一次确认"鼠标还停着"的时刻

    @property
    def g(self) -> dict:
        return self.app.cfg.general

    def _comments(self) -> bool:
        try:
            from . import postgame as P
            return P.comments_setting(self.g)
        except Exception:
            return True

    # 兼容旧调用（设置页 / 测试替身只看这两个）
    @property
    def in_game(self) -> bool:
        return self.win is not None

    def available(self) -> bool:
        if getattr(self.app, "browser_mode", False) or not getattr(self.app, "window_ok", False):
            return False
        try:
            import webview  # noqa: F401
            return True
        except Exception:
            return False

    # ---- 触发 ----
    def on_phase(self, ph: str) -> None:
        self.phase = ph or ""
        if self.phase in CLOSE_PHASES:
            self.close("phase")                  # 窗口正在建（win 还是 None）也作废：_create 建好后发现 _gen 变了就销毁

    def set_game(self, on: bool) -> None:
        """进入峡谷：赛后小窗如果还开着就关掉（对局中不再显示任何东西）。"""
        if on:
            self.close("phase")

    def on_report(self, rep) -> None:
        """赛后（名人堂记录之后）在后台线程调用：画图 → 弹出。设置关了 / 已经进了下一次英雄选择 → 不弹。"""
        if not self.g.get("overlay", True) or not self.available():
            return
        lang = str(self.g.get("language") or "zh")
        t0 = time.monotonic()
        rp = build_report(rep, lang, self._comments(), theme_setting(self.g))
        if rp is None:
            log.info("赛后小窗：这一局没有评分图，不弹出")
            return
        if self.phase in CLOSE_PHASES:
            log.info("赛后小窗：已经进入下一局（%s），不弹出", self.phase)
            return
        if not self.g.get("overlay", True):            # 画图的这一秒里设置被关了
            return
        log.info("赛后小窗：战报图已生成（%.1f 秒）", time.monotonic() - t0)
        self.show(rp, secs_setting(self.g))

    def preview(self, secs: float = PREVIEW_SECS) -> bool:
        """设置页"显示小窗"：有上一局的战报就显示它，没有就显示空状态，方便拖到合适的位置。"""
        if not self.available():
            return False
        with self.lock:
            live = self.win is not None and not self.preview_mode and not self.closing
        if live:                                         # 真战报正开着：别把它改成 20 秒的预览，它本来就在那儿
            return True
        rp = None
        last = getattr(getattr(self.app, "postgame", None), "last", None)
        if last is not None:                             # 每次按当前语言重画（换了语言也对）
            try:
                rp = build_report(last, str(self.g.get("language") or "zh"), self._comments(), theme_setting(self.g))
            except Exception:
                rp = None
        return self.show(rp, int(secs), preview=True)

    # ---- 窗口 ----
    def show(self, rp: dict | None, secs: int, preview: bool = False) -> bool:
        size = _sized(rp)
        old = None
        with self.lock:
            if not preview and self.phase in CLOSE_PHASES:  # 画图期间已经进了下一次英雄选择
                return False
            if self.win is not None and size != self.size:
                old, self.win = self.win, None          # 换了大小：关掉重开（pywebview 的 resize 在三个平台上表现不一）
            self._gen += 1
            gen = self._gen
            self.report, self.preview_mode = rp, preview
            self.total, self.deadline, self.held_at, self.closing = int(secs), time.monotonic() + secs, 0.0, ""
            self.size = size
            reuse = self.win is not None
            if not reuse:
                self._loaded = False
        if old is not None:
            self._destroy(old)
        self._arm(gen)
        if reuse:
            self._reload()
            return True
        return self._create(gen)

    def _create(self, gen: int) -> bool:
        if not self.available():
            log.info("赛后小窗：窗口组件不可用，跳过")
            return False
        import webview
        w, h = self.size
        x, y = self._place(w, h)
        try:
            win = webview.create_window(
                "Seamstress Report", self.app.url + "overlay.html", width=w, height=h, x=x, y=y,
                resizable=False, frameless=True, easy_drag=True, on_top=True, focus=False,
                transparent=True, background_color="#000000", shadow=False)
        except Exception:
            log.exception("赛后小窗创建失败")
            return False
        with self.lock:
            if gen != self._gen:                         # 创建期间又被关了 / 换了一次
                stale = True
            else:
                self.win, stale = win, False
        if stale:
            self._destroy(win)
            return False
        try:
            win.events.loaded += self._on_loaded
            win.events.moved += self._on_moved
            win.events.closed += lambda *a: self._on_closed(win)
        except Exception:
            pass
        log.info("赛后小窗已显示（%d×%d，%d 秒后关闭）", w, h, self.total)
        return True

    def _place(self, w: int, h: int) -> tuple[int | None, int | None]:
        """记住的左上角；夹在屏幕里（宽窗口放在右边时，下一次别出屏）。"""
        x, y = self.g.get("overlay_x"), self.g.get("overlay_y")
        if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            return None, None
        x, y = int(x), int(y)
        try:
            import webview
            scr = [s for s in (webview.screens or [])]
            box = next((s for s in scr if s.x <= x < s.x + s.width and s.y <= y < s.y + s.height), scr[0] if scr else None)
            if box is not None:
                x = max(box.x, min(x, box.x + box.width - w))
                y = max(box.y, min(y, box.y + box.height - h))
        except Exception:
            log.debug("读取屏幕大小失败", exc_info=True)
        return x, y

    def _reload(self) -> None:
        self._js("window.ovReload && window.ovReload()")

    def _js(self, code: str) -> None:
        """不等结果、不占调用线程（watcher 线程上还有语音、配乐要处理）：evaluate_js 在 WebView2 上会同步等页面返回。
        页面还没加载完就不发——它加载后第一件事就是问后端，自己会看到 closing / 新的 gen。"""
        w = self.win
        if w is None or not self._loaded:
            return

        def run():
            try:
                w.evaluate_js(code)
            except Exception:
                log.debug("赛后小窗 evaluate_js 失败", exc_info=True)
        threading.Thread(target=run, daemon=True, name="overlay-js").start()

    def _arm(self, gen: int) -> None:
        if self._timer:
            self._timer.cancel()
        with self.lock:
            left = self.deadline - time.monotonic() if not self.held_at else HOLD_TTL / 2
        t = threading.Timer(max(0.05, left), self._tick, (gen,))
        t.daemon = True
        self._timer = t
        t.start()

    def _tick(self, gen: int) -> None:
        with self.lock:
            if gen != self._gen or self.win is None and not self.closing:
                return
            now = time.monotonic()
            if self.held_at and now - self.held_seen > HOLD_TTL:   # 好几秒没确认还停着 → 当作移开了
                self.deadline += now - self.held_at
                self.held_at = 0.0
            if self.held_at:                             # 鼠标停着：过一会儿再看
                left = HOLD_TTL / 2
            else:
                left = self.deadline - now
        if left > 0.05:
            self._arm(gen)
            return
        self.close("timeout")

    def hold(self, on: bool) -> None:
        """鼠标停在小窗上 = 暂停计时；离开后按剩下的时间继续（不重新计时）。"""
        with self.lock:
            if self.closing or self.win is None:
                return
            now = time.monotonic()
            if on:
                self.held_seen = now
            if on and not self.held_at:
                self.held_at = now
            elif not on and self.held_at:
                self.deadline += now - self.held_at
                self.held_at = 0.0
            else:
                return
            gen = self._gen
        self._arm(gen)

    def close(self, why: str = "user") -> None:
        """页面先播退场（closing 由 state() 告诉它），后端过一会儿兜底销毁。幂等。"""
        with self.lock:
            if self.closing:
                return
            if self.win is None:                         # 还没建好（或根本没有）：作废正在建的那个
                self._gen += 1
                return
            self.closing = why
            gen = self._gen
        if self._timer:
            self._timer.cancel()
        self._js(f"window.ovClose && window.ovClose({why!r})")
        t = threading.Timer(EXIT_MS.get(why, 0.22) + 0.3, self._finish, (gen,))
        t.daemon = True
        t.start()

    def _finish(self, gen: int) -> None:
        with self.lock:
            if gen != self._gen:
                return
            w, self.win = self.win, None
            self.closing, self.held_at, self.report = "", 0.0, None
        if w is not None:
            self._destroy(w)
            log.info("赛后小窗已关闭")

    def hide(self) -> None:
        """立即关（退出程序 / 关掉设置）。"""
        with self.lock:
            self._gen += 1
            w, self.win = self.win, None
            self.closing, self.held_at, self.report = "", 0.0, None
        if self._timer:
            self._timer.cancel()
        if w is not None:
            self._destroy(w)

    @staticmethod
    def _destroy(w) -> None:
        try:
            w.destroy()
        except Exception:
            pass

    def _on_closed(self, win) -> None:
        with self.lock:
            if self.win is win:
                self.win = None
                self.closing, self.held_at, self.report = "", 0.0, None

    def _on_loaded(self, *a):
        self._loaded = True
        self.apply_clickthrough()

    def _on_moved(self, x, y, *a):
        # 拖动时会连续触发：停下来 1 秒后再保存位置
        if self._move_timer:
            self._move_timer.cancel()

        def save():
            try:
                config_mod.save_settings(self.app.cfg, {"overlay_x": int(x), "overlay_y": int(y)}, None)
            except Exception:
                log.debug("保存小窗位置失败", exc_info=True)
        self._move_timer = threading.Timer(1.0, save)
        self._move_timer.daemon = True
        self._move_timer.start()

    # ---- 页面接口 ----
    def state(self, full: bool = False, hover: bool = False) -> dict:
        """`overlay_report`：full=True 带图（页面加载 / ovReload 时取一次），否则只有倒计时和退场状态（每秒一次）。
        hover=True = 页面说鼠标还停着（续上悬停暂停，见 HOLD_TTL）。"""
        if hover:
            self.hold(True)
        g = self.g
        with self.lock:
            now = time.monotonic()
            left = (self.deadline - (self.held_at or now)) if self.total else 0
            out = {"state": "report" if self.report else "empty", "preview": self.preview_mode,
                   "secs_left": max(0.0, round(left, 2)), "secs_total": self.total, "held": bool(self.held_at),
                   "closing": self.closing, "gen": self._gen,
                   "lang": str(g.get("language") or "zh"), "motion": str(g.get("motion_level") or "full"),
                   "opacity": opacity_setting(g), "theme": (self.report or {}).get("theme") or theme_setting(g)}
            if full:
                rp = self.report or {}
                out.update({"head": rp.get("head"), "radar": rp.get("radar"), "trends": rp.get("trends"), "card": rp.get("card"),
                            "card_motion": rp.get("card_motion")})
        return out

    # ---- 鼠标穿透：赛后小窗要能点 × 和悬停暂停，所以一律关掉（旧设置 overlay_clickthrough 不再生效） ----
    def apply_clickthrough(self) -> None:
        w = self.win
        if w is None:
            return
        try:
            native = w.native
            if sys.platform == "win32":
                from ctypes import windll
                hwnd = native.Handle.ToInt32()
                GWL_EXSTYLE, WS_EX_TRANSPARENT = -20, 0x20
                ex = windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex & ~WS_EX_TRANSPARENT)
            elif sys.platform == "darwin":
                from PyObjCTools import AppHelper

                def apply():
                    native.setIgnoresMouseEvents_(False)
                    # 客户端全屏时也能显示在上面（全屏应用有自己的桌面空间）
                    native.setCollectionBehavior_((1 << 0) | (1 << 8))   # CanJoinAllSpaces | FullScreenAuxiliary
                AppHelper.callAfter(apply)
        except Exception:
            log.warning("设置赛后小窗窗口属性失败", exc_info=True)
