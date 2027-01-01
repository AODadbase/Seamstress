"""PR-6（丝绸动效）对经典 / 海报切页零影响的证据（PM 2026-12-30：nav.js 加了 NAV.enterMode，要证明经典的切页逐像素、逐帧时序都没变）。

做法：同一个页面开两次，一次用仓库里现在的 nav.js，一次把 nav.js 换成「去掉 PR-6 那几处改动」的版本（MAIN_HUNKS 逐条反向替换，每条必须正好命中一次；
本地核对过：反向替换的结果和 main@74ef53c 的 nav.js 逐字节相同，见 PR 正文）。冻结时钟（__moManual），每 16ms 推一帧、截整页，
依次走经典 / 海报下全部切页入口：启动后第一次点击（剪刀档）、之后的点击（点击档，先退后进）、快捷键（fade）、横扫（剪刀档）、
先退后进中途反向（打断），full / lite / off 三档。两边每一帧必须逐像素相同（超出 PM 裁定 ⑤ 那组光栅噪声容差的帧 = 0，见 run_pair 上面的注释），
每一段从开始到 NAV 不忙的帧数相同，
NAV.lastFrame（退出 / 进入的透明度和时间）逐帧相同。

不比 main 的整棵树（CI 的 checkout 只有合并后的那一份）：整棵树对 main 的比对在本地做，结果写在 PR 正文里（同一份序列，tools 见 PR）。
"""
import hashlib
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_stage_skeleton as SK  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

NAV_JS = os.path.join(E.UI, "nav.js")
# PR-6 在 nav.js 里的全部改动（新 → 旧）。nav.js 这几行以后有人改，这里跟着改（这条测试的意思是：这几处在经典 / 海报下不起作用）
MAIN_HUNKS = [
    ("""  // pr6c（丝绸评审 landing-pr6b-motion 必修 2：回到配乐页 100ms 新旧两页半透明叠影）：不出剪刀的档、不是打断，先问新页的外观要怎么进——
  // 'cut' = 硬切（旧屏当帧就没了、新屏当帧完整，新屏自己的进场接着播：丝绸 full 的针）；'seq' = 先退完再进（旧屏 --d-exit-page 退完新屏才开始，两屏从不同时看得见）；
  // '' = 照旧（下面的先退后进）。在提交换页之前问：nav:change 的听众按 NAV.lastEnter 排自己的进场
  const soft = tier === 'fade' || tier === 'lite' || tier === 'click';
  NAV.lastEnter = soft && !midSwap && !G0(opts) && NAV.enterMode ? NAV.enterMode(to, tier) || '' : '';
""", ""),
    ("if (tier === 'off' || !layer() || NAV.lastEnter === 'cut') {", "if (tier === 'off' || !layer()) {"),
    ("  if (soft) return swapSwitch(from, to, opts, midSwap ? {oa: midSwap.op[from], ob: midSwap.op[to], xa: midSwap.dx[from], xb: midSwap.dx[to]} : null, NAV.lastEnter === 'seq');",
     "  if (tier === 'fade' || tier === 'lite' || tier === 'click') return swapSwitch(from, to, opts, midSwap ? {oa: midSwap.op[from], ob: midSwap.op[to], xa: midSwap.dx[from], xb: midSwap.dx[to]} : null);"),
    ("const G0 = opts => !!(opts && opts.gest);              // 手势（划线 / 横扫）进来的：粉笔线还在，照旧走先退后进\n", ""),
    ("// seq（pr6c，NAV.enterMode 返回 'seq'）：新屏等旧屏退完（--d-exit-page）才开始进——任何一帧只有一屏看得见\nfunction swapSwitch(from, to, opts, st, seq) {",
     "function swapSwitch(from, to, opts, st) {"),
    ("const delay = cont ? 0 : seq ? out : D.enterPageDelay,", "const delay = cont ? 0 : D.enterPageDelay,"),
]
# main@74ef53c 的 nav.js（反向替换的结果应当和它逐字节相同；本地有 git 时核对，见 test_main_nav_reconstruction）
MAIN_NAV_SHA256 = "cdc913615c734738c03932a50686001583ab56155c83517b3fcf9de9c8905dc3"


def main_nav():
    s = open(NAV_JS, encoding="utf-8").read()
    for new, old in MAIN_HUNKS:
        assert s.count(new) == 1, ("nav.js 里找不到 / 不止一处 PR-6 的改动，MAIN_HUNKS 要跟着改", new[:80])
        s = s.replace(new, old)
    assert "enterMode" not in s and "lastEnter" not in s
    return s


# 两页逐像素比，比的必须是「此刻的 DOM 画出来的样子」，不能掺进「这一页一路怎么局部重画过来」（ui_wait.repaint 上面那段同一个坑）。
# Chromium 默认局部光栅（partial raster）：瓦片里只有失效的那块矩形重画，边上的抗锯齿和整块重画差几级；哪一帧、哪块矩形失效
# 看两次截图之间真实时间里排了几次提交（切页时新屏每帧 scale(--reveal-scale → 1) / 剪口 clip-path 都在变），机器越忙差得越多——
# 01-01 PR 192 CI：横扫回配乐页第 39 帧 21 级 433 个像素；本地 -n 4 + 压满 CPU 两页 DOM、属性、动画状态逐条相同时
# 照样出过第 38 帧 13 级 899 个像素、快捷键去对局页第 23 帧 46 级 520 个像素。--disable-partial-raster：失效的瓦片整块重画，
# 画出来只取决于当帧的显示列表。classic-full 同一负载下（6 组并跑 + 压满 CPU）交替实测：默认 6 次里 2 次超容差、6 次都有抖动帧；
# 加上以后 6 次都是 277 帧逐字节相同（负载轻一些时另跑 3 次，各有一帧 2 级 5 个像素，在容差里）。
# 只加在这条对照测试的浏览器上（别的测试照默认光栅，和用户的 Chromium / WebView 一样）
RASTER_ARGS = ["--disable-partial-raster"]


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw, args=RASTER_ARGS)
        yield b, port
        b.close()
    srv.terminate()


FIXED_NOW = 1798700000      # 2026-12-31 前后的一个固定时刻（秒）


def _stage(env, look, motion, nav_body=None, w=1280, h=800):
    """SK.Stage，但 nav.js 可以换成 nav_body（None = 仓库里的）。"""
    orig = E.Page.__init__

    def init(self, browser, port, hof, **kw):
        ctx_new = browser.new_context

        def nc(**k):
            c = ctx_new(**k)
            # 对局页的押注倒数（「剩 01:11」）按 Date.now 走：两页载入差一两秒就不同。两边钉在同一个时刻（只钉 Date，计时器照常）
            c.clock.set_fixed_time(FIXED_NOW)
            # 剪刀档的碎线头 / 布屑用 Math.random：两页换成同一个种子的伪随机（只为两页可比，不改产品代码）
            c.add_init_script("{ let a = 20261230; Math.random = () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a);"
                              " t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }")
            if nav_body is not None:
                c.route("**/nav.js", lambda r: r.fulfill(status=200, content_type="application/javascript", body=nav_body))
            return c
        browser.new_context = nc
        try:
            orig(self, browser, port, hof, **kw)
        finally:
            del browser.new_context
    E.Page.__init__ = init
    try:
        # 不放歌：放歌时音浪 / 拍子 / 卡片光晕按冻结之前那几帧的真实时间走过，两页对不上（切页本身和放不放歌无关；丝绸那边放歌时的切页见 test_silk_motion）
        return SK.Stage(env, look=look, w=w, h=h, motion=motion, playing="")
    finally:
        E.Page.__init__ = orig


# #flow（背景流线）在冻结之前按真实时间画过几帧，两次开页画到的相位不同——两边一样藏起来（它不受切页影响，SKILL §3.5 另有测试）
FREEZE = ("() => { window.__flowHold = true; window.__moManual = true; document.activeElement && document.activeElement.blur(); document.querySelector('#flow').style.visibility = 'hidden';"
          " for (const e of MUSIC.beatEls()) { e.style.removeProperty('--beat'); e.style.removeProperty('--energy'); } }")
# 同 test_c_motion.STALL_POLL：api('state') 换成永不返回的 Promise，等 poll() 真的发出下一次请求（在途的回包已经处理完）
STALL_POLL = """() => { if (window.__pollStalled !== undefined) return; window.__pollStalled = false; const a = api;
  api = (name, args) => name === 'state' ? (window.__pollStalled = true, new Promise(() => {})) : a(name, args); }"""
LF = "() => [NAV.busy(), NAV.page, JSON.stringify(NAV.lastFrame || null), NAV.lastTier || '']"
# 切页序列：(说明, 要执行的 JS, 中途再执行的 (帧号, JS) 或 None)
SEQ = [
    ("首次点击 → 剪刀档", "() => NAV.go('party', 'click')", None),
    ("点击档回配乐页", "() => NAV.go('music', 'click')", None),
    ("快捷键去对局页", "() => NAV.go('party', 'key')", None),
    ("快捷键回配乐页", "() => NAV.go('music', 'key')", None),
    ("横扫去对局页", "() => NAV.go('party', 'wheel')", None),
    ("横扫回配乐页", "() => NAV.go('music', 'wheel')", None),
    ("先退后进中途反向", "() => NAV.go('party', 'key')", (3, "() => NAV.go('music', 'key')")),
]


# 两次分别载入的页面之间有光栅化抖动：同一份代码开两页（两边都是现在的 nav.js）同样走这一串，本地实测个别帧会不一样——
# 横扫回配乐页第 40 / 55 / 59 帧 ≤ 3 级（一次 430 个像素）、lite 中途反向那一帧 5 级 21 个像素（散在整屏、没有动画在跑，纯光栅；
# 主要来源是局部光栅，见 RASTER_ARGS——关掉以后 full 下这些帧实测逐字节相同；容差照旧留着），
# 顶栏 backdrop-filter 一带偶发 1 级整片（test_stage_skeleton.py::test_classic_has_no_stage_and_is_pixel_identical 记过同类）。
# 判据沿用 PM 裁定 ⑤ 的那一组像素容差（test_silk_motion.NOISE_*，不另立）：一帧里差 > NOISE_DIFF 级的像素 ≤ NOISE_PX 个、最大差 ≤ NOISE_LV 级，
# 否则算「不同」，不同的帧必须是 0。抖动的帧另外记在 jitter 里、逐字节相同的帧另外数出来，写进报告。
# 真的改了切页（经典也硬切、进场延迟变了、海报也走丝绸的进法）是整屏几十到两百级的差、或者时序不同（变异 N1–N3 见 PR）
from test_silk_motion import NOISE_DIFF, NOISE_LV, NOISE_PX  # noqa: E402


def run_pair(A, B, limit=90):
    """两页同步走完 SEQ（每一步两边做同样的事），逐帧比。返回 {frames, identical, differ: [(段, 帧号, 最大差)], timing: [段], seq: [(段, 帧数)]}。"""
    from PIL import ImageChops
    for S in (A, B):
        S.js(FREEZE)
        S.js(STALL_POLL)                       # 停住 250ms 一次的状态轮询（真实时间：回包会改 DOM、在 lite 下起全局透明度过渡，两页各在不同的帧上）
    for S in (A, B):
        S.P.p.wait_for_function("() => window.__pollStalled === true", timeout=5000)
    A.P.p.wait_for_timeout(300)
    for S in (A, B):
        S.js("() => __moAdv(400, 16)")
    r = {"frames": 0, "identical": 0, "differ": [], "jitter": [], "timing": [], "seq": []}
    # 触发和「把刚起的 CSS 过渡 / WAAPI 停住」放在同一个任务里（同 test_c_motion 的 FEED）：不然两页各自截图之前，新起的过渡（页签下划线等）
    # 按真实时间各走了一段，后截的那页总是走得多一点
    now = lambda f: "() => { (" + f + ")(); document.getAnimations().forEach(a => a.pause()); }"
    for name, go, mid in SEQ:
        for S in (A, B):
            S.js(now(go))
        n = 0
        for i in range(limit):
            if mid and i == mid[0]:
                for S in (A, B):
                    S.js(now(mid[1]))
            ia, ib = A.P.p.screenshot(), B.P.p.screenshot()
            sa, sb = A.js(LF), B.js(LF)
            r["frames"] += 1; n += 1
            if ia == ib:                                  # 同样的像素 → 同样的 PNG 字节（先比字节，省掉解码）
                r["identical"] += 1
            else:
                from PIL import Image
                ia, ib = (Image.open(io.BytesIO(x)).convert("RGB") for x in (ia, ib))
                d = ImageChops.difference(ia, ib)
                mx = max(hi for _, hi in d.getextrema())
                ch = d.split()
                npx = sum(ImageChops.lighter(ImageChops.lighter(ch[0], ch[1]), ch[2]).histogram()[NOISE_DIFF + 1:])   # 任一通道差 > NOISE_DIFF 级的像素
                r["jitter"].append((name, i, mx, npx))
                if mx > NOISE_LV or npx > NOISE_PX:
                    r["differ"].append((name, i, mx, npx))
            if sa != sb:
                r["timing"].append((name, i, sa, sb))
            if i > (mid[0] if mid else 0) + 1 and not sa[0] and not sb[0]:
                break
            for S in (A, B):
                S.js("() => __moAdv(16, 16)")
        r["seq"].append((name, n))
        for S in (A, B):
            S.js("() => __moAdv(400, 16)")
    return r


def test_main_nav_reconstruction():
    """反向替换后不再有 PR-6 的钩子；仓库里有 main 的对象时，逐字节等于 main@74ef53c 的 nav.js。"""
    s = main_nav()
    import subprocess
    try:
        ref = subprocess.run(["git", "show", "74ef53c:seamstress/ui/nav.js"], cwd=E.ROOT, capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        ref = None
    if ref is not None and ref.returncode == 0:
        assert s.encode("utf-8") == ref.stdout
    assert hashlib.sha256(s.encode("utf-8")).hexdigest() == MAIN_NAV_SHA256


@pytest.mark.parametrize("motion", ["full", "lite", "off"])
@pytest.mark.parametrize("look", ["", "poster"], ids=["classic", "poster"])
def test_page_switch_identical_with_and_without_enter_mode(env, look, motion):
    """经典（look 为空）和海报：现在的 nav.js 和去掉 PR-6 改动的 nav.js 两页同步走，切页每一帧逐像素相同（光栅噪声容差同 PM 裁定 ⑤）、NAV 状态逐帧相同、每段帧数相同。"""
    A = _stage(env, look, motion, None)
    B = _stage(env, look, motion, main_nav())
    try:
        for S in (A, B):
            assert S.js("() => [typeof NAV.enterMode, NAV.enterMode('music', 'click')]") == ["function", ""]   # 钩子照常挂着（silk_fx.js），经典 / 海报下返回 ''
        r = run_pair(A, B)
    finally:
        A.close(); B.close()
    assert r["frames"] >= 7 * 3 and not r["differ"] and not r["timing"], {k: v[:5] if isinstance(v, list) else v for k, v in r.items()}
