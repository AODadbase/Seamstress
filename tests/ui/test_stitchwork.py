"""U4 针织成就整页（plan C.8；gate U3 → U4 条件 8–12）的浏览器测试。

真实 seamstress/ui/index.html + 真实 HallOfFame 接口（tests/ui/sw_env.py：/api/ach_* 走 app.ach_api）。
时钟用 motion.js 的 __moManual + __moAdv 冻结推进的地方，时长断言是确定的。
"""
import copy
import json
import os
import re
import sys
import time

import pytest
sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
from ui_wait import FRAME_PROBE, frame_shortfall, wait_until  # noqa: E402

from seamstress import achgen as A  # noqa: E402
from seamstress.app import ach_api, envelope  # noqa: E402
from seamstress.postgame import HallOfFame  # noqa: E402

RAW = re.compile(r"\b(rar|hof|fame|coin|hx|tx|hf)_[a-z0-9_]+\b")
FX = os.path.join(E.ROOT, "tests", "fixtures", "ui")


def fx(name):
    return json.load(open(os.path.join(FX, name + ".json"), encoding="utf-8"))


@pytest.fixture(scope="module")
def hof():
    return E.big_hof(games=300)


@pytest.fixture(scope="module")
def server():
    p, port = E.serve()
    yield port
    p.terminate()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        b = E.launch(pw)
        yield b
        b.close()


@pytest.fixture
def page(browser, server, hof):
    made = []

    def make(**kw):
        pg = E.Page(browser, server, kw.pop("hof", hof), **kw)
        made.append(pg)
        return pg
    yield make
    for pg in made:
        pg.close()


def open_sw(pg, kind=None, wait=True):
    pg.js("k => SW.open(k ? {kind: k} : {})", kind)
    if wait:
        pg.p.wait_for_function("() => SW.tti > 0")


# ------------------------------------------------------------------ C.8 虚拟网格、首次可交互、节点数、无障碍
@pytest.mark.parametrize("kind", ["personal", "team", "champion", "titles"])
def test_first_open_badge_budget(page, kind):
    pg = page(w=1440, h=900)
    open_sw(pg, kind)
    assert pg.js("() => SW.badgeCount()") <= 120
    assert "undefined" not in pg.text() and "NaN" not in pg.text()


# timing（12-31 从上面那条拆出来）：首次可交互 < 400ms 量的是真实耗时（SW.open → 数据回来、首屏格子画完）。
# 单独跑 55–110ms；本地 4 个忙循环占满 4 核时 114–194ms；PR 186 CI 的并行步骤（-n 4，和另外 3 个 Chromium 抢核）里 team 量到 454.5ms，
# 本地 main 和这个分支同样条件下量出来一样（单独跑 55–110ms，占满 4 核 114–194ms）——是测量环境被挤占，不是产品变慢。和 test_scroll_thousands_no_long_tasks 一样
# 只在串行步骤里跑（CI 的 ui-tests job 第二步），门槛 400ms 不放宽
@pytest.mark.timing
@pytest.mark.parametrize("kind", ["personal", "team", "champion", "titles"])
def test_first_interactive_under_400ms(page, kind):
    pg = page(w=1440, h=900)
    open_sw(pg, kind)
    tti = pg.js("() => SW.tti")
    assert tti < 400, tti


def test_grid_aria_and_row_window(page, hof):
    pg = page(w=1440, h=900)
    open_sw(pg)
    total = hof.ach_list({"kind": "personal", "collapse": True, "limit": 1})["total"]
    g = pg.js("""() => { const g = document.querySelector('.sw-grid'), rows = [...g.querySelectorAll('[role=row]')];
        return {role: g.getAttribute('role'), rc: +g.getAttribute('aria-rowcount'), cols: SW.state.cols, rows: rows.length,
                idx: rows.map(r => +r.getAttribute('aria-rowindex')), live: document.querySelector('.sw-live').textContent,
                label: g.querySelector('[role=gridcell]').getAttribute('aria-label'), vh: document.querySelector('.sw-scroll').clientHeight}; }""")
    assert g["role"] == "grid" and g["rc"] == -(-total // g["cols"])          # aria-rowcount = 总行数（minor 13）
    assert g["cols"] == (1440 - 48) // 168
    assert g["rows"] <= -(-g["vh"] // 144) + 3                                # 可视行 + 下方 2 行（顶部在 0）
    assert sorted(g["idx"]) == list(range(1, g["rows"] + 1))
    assert g["live"] == f"找到 {total:,} 个"
    assert re.search(r"第 1 个，共 [\d,]+ 个", g["label"])


def test_keyboard_grid_focus_survives_scroll(page):
    pg = page(w=1440, h=900)
    open_sw(pg)
    pg.js("() => document.querySelector('.sw-card[data-i=\"0\"]').focus()")
    pg.p.keyboard.press("ArrowRight")
    pg.p.keyboard.press("ArrowDown")
    cols = pg.js("() => SW.state.cols")
    assert pg.js("() => +document.activeElement.dataset.i") == 1 + cols
    assert pg.js("() => NAV.page") == "music"                                # 不带修饰键的方向键不切屏
    pg.js("() => { const s = document.querySelector('.sw-scroll'); s.scrollTop = s.scrollHeight; s.dispatchEvent(new Event('scroll')); }")
    assert pg.js("() => document.activeElement && +document.activeElement.dataset.i") == 1 + cols   # 焦点卡离开可视区也不销毁
    pg.p.keyboard.press("Enter")
    pg.p.wait_for_selector(".sw-detail.on")
    pg.p.keyboard.press("Escape")                                            # Esc 只关最上层：先关详情
    pg.p.wait_for_function("() => !document.querySelector('.sw-detail.on') && SW.isOpen()")
    pg.p.keyboard.press("Escape")
    assert pg.js("() => !SW.isOpen()")


def test_slash_focuses_search_and_hash_restores_filters(page, hof):
    pg = page()
    open_sw(pg)
    pg.p.keyboard.press("/")
    assert pg.js("() => document.activeElement.matches('.sw-q input')")
    pg.js("() => document.querySelector('.sw-tb [data-tier=prism]').click()")
    pg.p.wait_for_function("() => /tier=prism/.test(location.hash)")
    want = hof.ach_list({"kind": "personal", "tiers": ["prism"], "collapse": True, "limit": 1})["total"]
    pg.p.wait_for_function("n => SW.state.total === n", arg=want)
    last = [a for n, a in pg.calls if n == "ach_list"][-1]
    assert last["tiers"] == ["prism"] and last["limit"] == 120
    n0 = len([1 for n, _ in pg.calls if n == "ach_list"])                    # 上面已等到 total 对上 = 那次 ach_list 已落地；关页面不发请求
    pg.js("() => SW.close({instant: true})")
    pg.js("() => { history.replaceState(null, '', '#ach?kind=personal&tier=prism'); }")
    open_sw(pg)
    assert pg.js("() => SW.state.tiers") == ["prism"]
    assert len([1 for n, _ in pg.calls if n == "ach_list"]) == n0              # 同一筛选 60 秒内走内存缓存


def test_stale_response_dropped(page, hof):
    """切换筛选时丢掉在途请求的旧响应（序号）：先发的慢请求晚回来也不会覆盖新结果。"""
    import threading
    slow = threading.Event()

    def ach_list(a):
        if a.get("status") == "got" and not slow.is_set():
            slow.set()
            time.sleep(.6)
        return envelope(ach_api, hof, "ach_list", a)
    pg = page(stub={"ach_list": ach_list})
    open_sw(pg)
    pg.js("() => { const s = document.querySelector('.sw-st'); s.value = 'got'; s.onchange(); s.value = 'locked'; s.onchange(); }")
    want = hof.ach_list({"kind": "personal", "status": "locked", "collapse": True, "limit": 1})["total"]
    pg.p.wait_for_timeout(900)
    assert pg.js("() => SW.state.total") == want and pg.js("() => SW.state.status") == "locked"


# ------------------------------------------------------------------ B.0.9：隐藏成就不泄露
def test_hidden_achievements_never_leak(page, hof):
    pg = page()
    open_sw(pg)
    untriggered = next(e for e in A.build(A.synthetic_champs(3)).entries if e["hidden"] and e["id"] not in ("hx_pi",))
    pg.p.fill(".sw-q input", untriggered["zh"])
    pg.p.wait_for_function("() => SW.state.q !== ''")
    pg.p.wait_for_timeout(300)
    assert pg.js("() => SW.state.total") == 0
    assert "隐藏成就解锁后才能搜索到" in pg.text()
    assert untriggered["zh"] not in pg.js("() => document.querySelector('.sw-grid').innerText")
    pg.p.fill(".sw-q input", "")
    pg.p.wait_for_timeout(300)
    # 已触发的 hx_pi 能搜到，徽章带蕾丝
    name = next(e for e in A.build(A.synthetic_champs(3)).entries if e["id"] == "hx_pi")["zh"]
    pg.p.fill(".sw-q input", name)
    pg.p.wait_for_function("n => SW.state.q === n && SW.state.total === 1 && !!document.querySelector('.sw-card[data-i=\"0\"]:not(.sk)')", arg=name)
    assert pg.js("() => !!document.querySelector('.sw-card .bdg.hid')")


# ------------------------------------------------------------------ 详情：非对局解锁 / 瘦身局 / 记录已清理 / 完整局
def _details():
    got = fx("ach_get.got")
    meta = copy.deepcopy(got)
    meta["data"]["first"] = {"t": got["data"]["t"], "game": 0, "pruned": False}
    slim = copy.deepcopy(got)
    HallOfFame._slim(slim["data"]["first"]["detail"])
    return {"meta": meta, "slim": slim, "pruned": fx("ach_get.pruned"), "full": got}


@pytest.mark.parametrize("case", ["meta", "slim", "pruned", "full"])
def test_detail_first_game_cases(page, case):
    pg = page(stub={"ach_get": _details()[case]})
    open_sw(pg)
    pg.js("() => document.querySelector('.sw-card[data-i=\"0\"]').click()")
    pg.p.wait_for_selector(".sw-first")
    pg.p.wait_for_timeout(200)
    txt = pg.js("() => document.querySelector('.sw-detail').innerText")
    assert "分钟" not in txt and "小时" not in txt                             # 进度单位跟 ach_get 的 unit，不跟列表里点开的那张卡
    if case == "meta":
        assert "非对局解锁" in txt and "查看那一局" not in txt
    elif case == "pruned":
        assert "记录已清理" in txt and "查看那一局" not in txt
    elif case == "slim":
        assert "没有伤害、经济和出装" in txt and "查看那一局" not in txt
        assert "45,012" not in txt and "17,650" not in txt                    # 不画伤害 / 经济列
        assert "14 / 3 / 9" in txt                                            # KDA 照常
    else:
        pg.js("() => [...document.querySelectorAll('.sw-detail .sw-btn')].find(b => b.textContent === '查看那一局').click()")
        pg.p.wait_for_selector(".sw-game.on .rc-result, .sw-game.on [class^=rc-]")
        pg.p.keyboard.press("Escape")                                         # 最多两层：Esc 只关"那一局"
        assert pg.js("() => !document.querySelector('.sw-game.on') && !!document.querySelector('.sw-detail.on')")
    assert "undefined" not in txt and "NaN" not in txt and not RAW.search(txt)


# ------------------------------------------------------------------ 批量解锁（C.8 / gate U1 第 7 条）
def test_batch_reveal_one_full_five_rings_rest_static(page, hof):
    now = int(time.time())

    def ach_list(a):
        r = envelope(ach_api, hof, "ach_list", a)
        for k, it in enumerate(r["data"]["items"][:9]):                      # 9 枚 24 小时内的新解锁，档位不同
            it.update(got=True, t=now - 60 * k, rarity=("silver", "gold", "prism")[k % 3], have=it["need"])
        return r
    pg = page(stub={"ach_list": ach_list}, manual=True)
    pg.js("() => localStorage.removeItem('sw_seen')")
    open_sw(pg)
    rv = pg.js("() => SW.lastReveal")
    stag = pg.js("() => MO.D.stagger")
    assert len(rv) == 6 and rv[0]["mode"] == "full" and all(r["mode"] == "ring" for r in rv[1:])
    assert [r["delay"] for r in rv[1:]] == [k * stag for k in range(1, 6)]       # 第 2–6 枚各晚 --stagger
    first = rv[0]["id"]
    assert pg.js("id => SW.state.items.find(o => o.id === id).rarity", first) == "prism"   # 档位最高的那枚完整亮相
    pg.adv(int(pg.js("() => MO.D.slow + 1100 + 6 * MO.D.stagger + 200")), 16)
    assert pg.js("() => document.getAnimations().filter(a => a.playState === 'running').length") == 0
    assert pg.js("() => MO.activeCount()") == 0
    assert pg.js("() => document.querySelectorAll('.sw-grid .bdg-rv-needle, .mo-layer *').length") == 0
    # 每枚只播一次：再打开不再播
    pg.js("() => SW.close({instant: true})")
    pg.js("() => { SW.lastReveal = null; }")
    open_sw(pg)
    assert pg.js("() => SW.lastReveal") is None


# ------------------------------------------------------------------ nav.js 衔接（gate U3 → U4 条件 10）
def test_focus_trap_page_and_drawer(page):
    """gate U4 阻塞 3 / PM 终审 §4：整页和详情抽屉都困住焦点（Tab / Shift+Tab 循环，外面的焦点拉回），Esc 把焦点还给触发处。"""
    pg = page(w=1440, h=900)
    opener = "() => { const b = [...document.querySelectorAll('button')].find(x => !x.closest('#sw') && x.getClientRects().length); b.id = 'u4-opener'; b.focus(); return !!b; }"
    assert pg.js(opener)
    open_sw(pg)
    inside = "sel => { const a = document.activeElement; return !!(a && a.closest(sel)); }"
    pg.js("() => document.querySelector('.sw-card[data-i=\"0\"]').focus()")
    pg.p.keyboard.press("Enter")
    pg.p.wait_for_selector(".sw-detail.on")
    pg.p.wait_for_timeout(100)
    for key in ["Tab"] * 12 + ["Shift+Tab"] * 12:                            # 复审复现：Tab 两次就到了底栏
        pg.p.keyboard.press(key)
        assert pg.js(inside, ".sw-detail"), (key, pg.js("() => document.activeElement.outerHTML.slice(0, 80)"))
    pg.js("() => document.getElementById('u4-opener').focus()")             # 程序 / 鼠标把焦点挪出去 → 拉回最上层
    assert pg.js(inside, ".sw-detail")
    pg.p.keyboard.press("Escape")
    pg.p.wait_for_function("() => !document.querySelector('.sw-detail.on')")
    assert pg.js("() => document.activeElement.matches('.sw-card[data-i=\"0\"]')")   # Esc → 焦点回到打开它的卡
    for key in ["Tab"] * 15 + ["Shift+Tab"] * 15:
        pg.p.keyboard.press(key)
        assert pg.js(inside, "#sw") and not pg.js(inside, ".sw-detail"), key
    pg.p.keyboard.press("Escape")
    pg.p.wait_for_function("() => !SW.isOpen()")
    assert pg.js("() => document.activeElement.id") == "u4-opener"         # 整页关闭 → 焦点回到打开页面前的位置


def test_focus_trap_yields_to_settings_modal(page):
    """gate U4 r2 阻塞 1：整页 + 详情打开时鼠标点底栏"设置"，焦点要进 #settings 并在里面循环；关掉设置后回到整页。"""
    pg = page(w=1440, h=900)
    open_sw(pg)
    pg.js("() => document.querySelector('.sw-card[data-i=\"0\"]').focus()")
    pg.p.keyboard.press("Enter")
    pg.p.wait_for_selector(".sw-detail.on")
    pg.p.locator("button:has-text('⚙')").first.click()
    pg.p.wait_for_selector("#settings.on")
    inside = "sel => { const a = document.activeElement; return !!(a && a.closest(sel)); }"
    pg.p.wait_for_function("() => !!document.activeElement.closest('#settings')")
    for key in ["Tab"] * 40 + ["Shift+Tab"] * 40:
        pg.p.keyboard.press(key)
        assert pg.js(inside, "#settings"), (key, pg.js("() => document.activeElement.outerHTML.slice(0, 80)"))
    pg.js("() => closeSettings()")
    pg.p.wait_for_function("() => !!document.activeElement.closest('.sw-detail')")
    assert pg.js("() => SW.isOpen()")


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_narrow_header_keeps_hidden_count_and_placeholders_fit(page, lang):
    """gate U4 复审非阻塞：960 宽页头"已发现隐藏成就"换短标签而不是消失；搜索占位文字放不下就换短版（不截断）；页头不溢出。"""
    for w, h in ((960, 640), (1440, 900)):
        pg = page(w=w, h=h, lang=lang)
        open_sw(pg)
        for kind in ("personal", "champion"):
            pg.js("k => document.querySelector(`.sw-tabs [data-kind=${k}]`).click()", kind)
            pg.p.wait_for_timeout(200)
            r = pg.js("""() => { const q = document.querySelector('.sw-q input'), cs = getComputedStyle(q), c = document.createElement('canvas').getContext('2d');
                c.font = cs.fontSize + ' ' + cs.fontFamily; const hid = document.querySelector('.sw-hid');
                return {ph: c.measureText(q.placeholder).width, room: q.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight),
                        hid: hid.getClientRects().length ? hid.innerText : '', x: document.querySelector('.sw-head .sw-x').getBoundingClientRect().right}; }""")
            assert r["ph"] <= r["room"], (w, kind, r)
            assert re.search(r"\d", r["hid"]), (w, kind, r)
            assert r["x"] <= w, (w, kind, r)
        pg.close()


def test_nav_handoff(page):
    pg = page()
    assert pg.js("() => !document.querySelector('#hof') && typeof openHof === 'undefined'")   # 旧模态框已删
    pg.p.keyboard.press("Control+3")
    pg.p.wait_for_function("() => SW.isOpen()")
    # 拖动和横扫整体禁用
    pg.p.mouse.move(700, 600)
    pg.p.mouse.wheel(400, 0)
    pg.p.wait_for_timeout(200)
    assert pg.js("() => NAV.page") == "music" and not pg.js("() => NAV.busy()")
    # 页面里的 / 和方向键不带修饰键：不切屏
    pg.p.keyboard.press("/")
    pg.p.keyboard.press("Escape")
    assert pg.js("() => NAV.page") == "music"
    # Ctrl+2：先关页面，再按键盘档切到组排
    pg.js("() => document.querySelector('.sw-x').focus()")
    pg.p.keyboard.press("Control+2")
    pg.p.wait_for_function("() => !SW.isOpen() && NAV.page === 'party'")
    assert pg.js("() => NAV.lastTier") == "fade"                             # 键盘档：先出后进，不出剪刀
    assert pg.js("() => document.querySelectorAll('.mo-layer .nav-cut').length") == 0
    pg.p.keyboard.press("Control+3")
    pg.p.wait_for_function("() => SW.isOpen()")
    pg.p.keyboard.press("Escape")
    assert pg.js("() => !SW.isOpen()")


# ------------------------------------------------------------------ #flow（gate U3 → U4 条件 11）与空闲（条件 12）
COUNT_RAF = """() => { window.__raf = 0; if (!window.__rafWrapped) { const o = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = f => { window.__raf++; return o(f); }; window.__rafWrapped = true; } }"""


@pytest.mark.parametrize("state", ["party", "stitchwork", "paused"])
def test_flow_schedules_no_raf_unless_music_playing_full(page, state):
    pg = page(motion="full")
    pg.js("() => { playing = 'rift'; PAUSED = false; flowKick(); }")
    if state == "party":
        pg.js("() => NAV.go('party', 'key')")
    elif state == "stitchwork":
        open_sw(pg)
    elif state == "paused":
        pg.js("() => { PAUSED = true; flowKick(true); }")
    pg.p.wait_for_timeout(1000)                                             # 转场 / 进入动画结束
    pg.js(COUNT_RAF)
    pg.p.wait_for_timeout(2000)
    assert pg.js("() => window.__raf") == 0
    assert pg.js("() => MO.rafLive()") is False


# R-007 PR C：lite 放歌时流线 / 音浪按 12fps 画（LITE_FPS）。
# 12-28 查明原来「2 秒内 rAF 次数 12–30」偶发 31 的根因（PR 155 CI、PR 159 本地全量并行各一次）：
#   lite 的 frame() 每 1/12 秒才画一帧；定时器到点后排的 rAF 如果时间戳比到点早（帧开始时刻），这一次不画、再排一次（flowNext）。
#   这种「早到的 rAF」不画任何东西，机器忙时变多：本地 8 核占满时 2 秒内 24 帧画面 + 5 个早到 rAF = 29，画的帧数从没超过 12fps。
#   另外窗口是两次跨进程调用之间的墙上时间，负载下比 2000ms 长。产品没有多画帧，是计数口径把「唤醒」当成了「画」。
# 现在：在页面里按 frame() 是否真的画了（liteAt 变了）分开数「画的帧」和「早到的唤醒」，用页面内的 performance.now() 量窗口：
#   画的帧 ≤ 窗口 × 12fps + 1（上限，就是这条要守的：lite 不许超过 12fps）；早到的唤醒 ≤ 2（不许空转）。
#   早到的唤醒原来按 rAF 时间戳比 + 一帧余量，机器忙时时间戳比 setTimeout 到点早出几十毫秒，一帧要多排一到两轮 setTimeout + rAF；
#   现在 frame() 按 performance.now() 比，到点后排的 rAF 一定画。实测 2 秒窗口：改前空闲 0–1、6 个忙循环占满 4 核时 4–10；
#   改后空闲和占满时都是 0（各 10 次）。上限 2 留给 flowKick 直接排、不经 flowNext 的那一帧和计数窗口两头。
#   下限（真的在动）：12-30 起按同一段时间帧探针记到的帧算（见用例里的注释），不再写死 12 帧；上限仍是计时类，整条照旧在串行的 timing 组。
LITE_COUNT = """() => { window.__raf = 0; window.__draw = 0; window.__early = 0; window.__t0 = performance.now(); window.__drawAt = [];
    if (!window.__liteWrapped) { const o = window.requestAnimationFrame.bind(window);
      window.requestAnimationFrame = f => { window.__raf++; return o(t => { const b = liteAt; f(t); if (liteAt !== b) { window.__draw++; window.__drawAt.push(performance.now()); } else window.__early++; }); };
      window.__liteWrapped = true; } }"""


@pytest.mark.timing
def test_flow_lite_draws_at_most_12fps_while_music_plays(page):
    pg = page(motion="lite")
    pg.js("() => { playing = 'rift'; PAUSED = false; flowKick(); }")
    pg.p.wait_for_timeout(1000)
    pg.js(FRAME_PROBE)                                                       # 探针在包计数器之前装好：用原生 rAF，不算进 __raf
    pg.js(LITE_COUNT)
    pg.js("() => { window.__probe = null; window.__pt0 = performance.now(); __frameProbe(2000).then(p => { window.__probe = p; }); }")
    pg.p.wait_for_timeout(2000)
    pg.p.wait_for_function("() => window.__probe")
    r = pg.js("() => ({raf: window.__raf, draw: window.__draw, early: window.__early, ms: performance.now() - window.__t0, at: window.__drawAt.map(t => t - window.__pt0), probe: window.__probe})")   # 画的帧和探针同一个起点
    assert r["draw"] <= r["ms"] / 1000 * 12 + 1, r                          # 上限：不超过 12fps
    assert r["early"] <= 2, r                                                # 早到的唤醒（不画只再排）：改前忙时 4–10，改后 0
    # 下限：2 秒里一直在画。12-30：原来写死「≥ 12 帧」，量的是机器给不给时间片；现在 = 同一段时间帧探针记到的帧、按 1/12 秒一格数，
    # 有帧的格子数的一半（快的机器上 24 格 → 12，和原来一样；机器慢、格子里没帧，要求跟着少；中途停了照样不够，见 ui_wait.frame_shortfall）
    short = frame_shortfall([t for t in r["at"] if 0 <= t <= r["probe"][-1]], r.pop("probe"), fraction=.5, cap_ms=1000 / 12)
    assert not short, (short, r)
    assert pg.js("() => MO.rafLive()") is False


def test_flow_runs_when_music_playing_full(page):
    pg = page()
    pg.js(COUNT_RAF)
    pg.js("() => { playing = 'rift'; PAUSED = false; flowKick(); }")
    # 循环活着 = rAF 一帧接一帧地排下去。12-30：原来固定等 500ms 要 > 5 次（= 机器至少 10fps，满载的 runner 上未必）；
    # 改成等到排满 6 次为止——停掉的循环永远到不了，和机器快慢无关
    assert wait_until(pg.p, lambda: pg.js("() => window.__raf") > 5, timeout=5000), pg.js("() => window.__raf")
    pg.js("() => { playing = null; }")                                     # 停歌：下一帧起不再排
    pg.p.wait_for_timeout(200)
    pg.js("() => { window.__raf = 0; }")
    pg.p.wait_for_timeout(500)
    assert pg.js("() => window.__raf") == 0


def test_page_idle_is_still(page):
    pg = page()
    open_sw(pg)
    pg.js("() => document.querySelector('.sw-card[data-i=\"0\"]').click()")
    pg.p.wait_for_selector(".sw-detail.on")
    pg.p.wait_for_timeout(3300)                                             # --idle-after
    assert pg.js("() => [document.getAnimations().filter(a => a.playState === 'running').length, MO.activeCount(), +MO.rafLive()]") == [0, 0, 0]
    # 页面里没有任何无限循环（底下配乐屏的 .card spin 归 U8，页面打开时被暂停）
    assert pg.js("() => document.getAnimations().filter(a => a.effect && a.effect.getTiming().iterations === Infinity && document.getElementById('sw').contains(a.effect.target)).length") == 0


@pytest.mark.parametrize("motion", ["lite", "off"])
def test_lite_off_motion_rules(page, motion):
    pg = page(motion=motion, manual=True)
    pg.js("""() => { window.__kf = []; const o = Element.prototype.animate;
        Element.prototype.animate = function (k, t) { window.__kf.push({k: JSON.stringify(k), d: typeof t === 'number' ? t : (t && t.duration) || 0}); return o.call(this, k, t); }; }""")
    open_sw(pg)
    pg.js("() => document.querySelector('.sw-card[data-i=\"0\"]').click()")
    pg.p.wait_for_selector(".sw-detail.on")
    kf = pg.js("() => window.__kf")
    lite = pg.js("() => MO.D.lite")
    if motion == "off":
        assert kf == []
    else:
        assert kf and all("transform" not in a["k"] and a["d"] <= lite for a in kf), kf
    pg.adv(400)


# ------------------------------------------------------------------ 文字验收：不出现 undefined / NaN / 内部键名
def test_no_raw_keys_any_tab(page):
    for lang in ("zh", "en"):
        pg = page(lang=lang)
        open_sw(pg)
        texts = [pg.text()]
        for k in ("team", "champion", "titles"):
            pg.js("k => document.querySelector(`.sw-tabs [data-kind=${k}]`).click()", k)
            pg.p.wait_for_timeout(400)
            texts.append(pg.text())
        pg.js("() => document.querySelector('.sw-card[data-i=\"0\"]').click()")
        pg.p.wait_for_selector(".sw-detail.on")
        pg.p.wait_for_timeout(300)
        texts.append(pg.text())
        for tx in texts:
            assert "undefined" not in tx and "NaN" not in tx and not RAW.search(tx), RAW.search(tx)


def test_empty_and_error_states(page):
    import tempfile
    fresh = HallOfFame(os.path.join(tempfile.mkdtemp(), "hall_of_fame.json"))
    pg = page(hof=fresh)
    open_sw(pg)
    pg.p.wait_for_timeout(300)
    assert "暂无已解锁的成就" in pg.text()
    pg.js("() => document.querySelector('.sw-tabs [data-kind=champion]').click()")
    pg.p.wait_for_timeout(300)
    assert "连接客户端后显示英雄成就" in pg.text()
    pg2 = page(stub={"ach_list": fx("ach_list.error")})
    open_sw(pg2, wait=False)
    pg2.p.wait_for_selector(".sw-msg.on .sw-btn")
    assert "读取失败" in pg2.text()


# ------------------------------------------------------------------ 性能：几千条滚动没有长任务（C.8 / F.3）
@pytest.fixture(scope="module")
def big():
    return E.big_hof(games=850, cycle=True)


# timing：量的是滚动处理的真实耗时（p95 < 8ms）。单独跑 p95 约 5.7–6.1ms；和另外 3 个 Chromium 抢 4 个核时被抬到 8.8ms，
# 是测量环境被挤占，不是产品变慢，所以只在串行步骤里跑（CI 的 ui-tests job 第二步），门槛不放宽
@pytest.mark.timing
def test_scroll_thousands_no_long_tasks(browser, server, big):
    total = big.ach_list({"kind": "all", "collapse": False, "limit": 1})["total"]
    assert total > 5000

    pg = E.Page(browser, server, big, w=1440, h=900)
    try:
        pg.js("""() => { window.__lt = []; new PerformanceObserver(l => l.getEntries().forEach(e => window.__lt.push(e.duration))).observe({entryTypes: ['longtask']});
            history.replaceState(null, '', '#ach?kind=all&collapse=0'); }""")
        open_sw(pg)
        assert pg.js("() => SW.state.total") == total
        # 两种滚法：滚轮（每步 3 行 = 432px）与 PageDown / 拖滚动条（每步 0.9 屏）。量每一步同步工作（滚动处理 + 填卡）和下一帧的缓冲行
        # PM 裁定 6（gate U6）：同一页连跑 3 遍取各指标的中位数（偶发的 GC / 调度抖动只会落在一遍里），门槛不放宽
        RUN = """async (stepRows) => { const s = document.querySelector('.sw-scroll'), H = s.scrollHeight; window.__lt = [];
            const step = stepRows ? 144 * stepRows : s.clientHeight * .9, ts = []; let maxB = 0;
            const raf = window.requestAnimationFrame; let rafMax = 0;
            window.requestAnimationFrame = f => raf(t => { const t0 = performance.now(); f(t); rafMax = Math.max(rafMax, performance.now() - t0); });
            for (let y = 0; y < H; y += step) {
              s.scrollTop = y; const t0 = performance.now(); s.dispatchEvent(new Event('scroll'));   // 只量滚动处理（JS），浏览器的样式 / 布局另记
              ts.push(performance.now() - t0); maxB = Math.max(maxB, SW.badgeCount());
              await new Promise(r => raf(() => raf(() => setTimeout(r, 0))));
            }
            window.requestAnimationFrame = raf;
            s.scrollTop = 0; s.dispatchEvent(new Event('scroll')); await new Promise(r => raf(() => raf(() => setTimeout(r, 0))));
            ts.sort((a, b) => a - b);
            return {n: ts.length, p50: ts[ts.length >> 1], p95: ts[Math.floor(ts.length * .95)], worst: ts[ts.length - 1], rafMax, maxB, lt: window.__lt.slice()}; }"""
        runs = [pg.js(RUN, 3) for _ in range(3)]
        med = lambda k: sorted(x[k] for x in runs)[1]
        r = {k: med(k) for k in ("p95", "worst", "rafMax", "maxB")}
        r["lt"] = sorted((x["lt"] for x in runs), key=len)[1]                    # 长任务：中位那一遍
        r["runs"] = runs
        # p95 必须在一帧预算内；单次最坏值偶尔被 GC 抬到 20~30ms（8 次跑里 1 次），硬门槛取长任务定义 50ms
        assert r["p95"] < 8 and r["worst"] < 50 and r["rafMax"] < 50, r
        assert r["maxB"] <= 120, r
        assert not r["lt"], r                                                   # Long Tasks API（≥ 50ms）：中位那一遍一个都没有
        print("wheel", r)
    finally:
        pg.close()


# ------------------------------------------------------------------ U4 遗留：组队称号两行针脚、卡片悬停光膜
def test_team_title_card_two_rows(page, hof):
    d = hof.ach_list({"kind": "team", "collapse": True, "limit": 2000})
    two = [i for i in d["items"] if i.get("sizes")]
    assert two and all(i["family"].startswith("ptx_") and [s["size"] for s in i["sizes"]] == sorted(s["size"] for s in i["sizes"]) for i in two)
    fams = {i["family"] for i in d["items"]}
    assert not any(f.startswith("pts_") and "ptx_" + f[4:] in fams for f in fams)       # ×N 与 2/3/5 合成一张卡
    pg = page()
    pg.js("q => history.replaceState(null, '', '#ach?kind=team&q=' + encodeURIComponent(q))", two[0]["zh"].split(" ×")[0])
    open_sw(pg)
    pg.p.wait_for_selector(".sw-card.two")
    rows = pg.js("""() => { const c = document.querySelector('.sw-card.two'); const r = c.querySelectorAll('.dots > .r');
        return [r.length, r[1].querySelectorAll('text').length, getComputedStyle(c.querySelector('b')).webkitLineClamp,
                c.getAttribute('aria-label'), c.scrollHeight <= c.clientHeight + 1]; }""")
    assert rows[0] == 2 and rows[1] >= 2 and rows[2] == "1" and "人数" in rows[3] and rows[4], rows


def test_card_hover_light_film(page):
    def film(motion):
        pg = page(motion=motion)
        pg.js("() => { history.replaceState(null, '', '#ach?kind=personal&tier=prism&status=got'); }")
        open_sw(pg)
        pg.p.wait_for_selector(".sw-card .bdg.t-prism.st-unlocked")
        box = pg.p.locator(".sw-card:has(.bdg.t-prism.st-unlocked)").first.bounding_box()
        pg.p.mouse.move(box["x"] + 2, box["y"] + box["height"] / 2)
        pg.p.mouse.move(box["x"] + box["width"] - 2, box["y"] + box["height"] / 2, steps=4)
        right = pg.js("() => document.querySelector('.sw-card .bdg.t-prism.st-unlocked').style.getPropertyValue('--film-x')")
        pg.p.mouse.move(box["x"] - 40, box["y"] - 40)                       # 离开：停在原处
        after = pg.js("() => document.querySelector('.sw-card .bdg.t-prism.st-unlocked').style.getPropertyValue('--film-x')")
        return right, after
    right, after = film("full")
    assert right and 0 < float(right[:-2]) <= 12 and after == right
    assert film("lite")[0] == ""
