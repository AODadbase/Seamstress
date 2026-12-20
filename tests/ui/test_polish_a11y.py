"""R-007 收尾小 PR（PM RULING-prD1 第 9 条）：三件和原生窗口无关的收尾。

1. 系统「减弱动态效果」开着时 #flow 流线一律静止（PM RULING-prC 追加第 2 条：系统的无障碍设置优先于软件里的档位；PR C QA 低-2）。
2. 蓝白主题下未解锁的官方图标不再像一块灰圆盘（B2 QA L5）；格温 / 墨白逐像素不变。
3. 「跳到播放控制」跳转链接（B2 QA L4）：页面加载后第一次 Tab 就到它，回车后焦点落在播放控制上（右栏 / 底栏两种布局）。

真实 seamstress/ui/index.html；/api/** 用桩（sw_env.Page）。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_c_motion as M  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
env = M.env


# ---------------- 1. 系统减弱动态效果 → #flow 静止，不管设置选的是完整还是简化 ----------------
@pytest.mark.parametrize("setting,system,flow_moves", [
    ("full", True, False),      # 完整被系统降成 lite（PR C 已有，这里一起钉住）
    ("lite", True, False),      # QA 低-2：系统开着、用户又自己选了简化 → 以前流线会动
    ("lite", False, True),      # 只是自己选了简化（省性能）：流线和音浪都 12fps
], ids=["full+system", "lite+system", "lite-only"])
def test_flow_still_whenever_system_reduces_motion(env, setting, system, flow_moves):
    P, _ = M.open_page(env, motion=setting, state=M.playing())
    if system:
        P.p.emulate_media(reduced_motion="reduce")
        P.js("() => MO.sync()")                      # headless 的 emulate_media 不派发 change；真机由 mqReduce 的 change 调同一个 MO.sync
    P.p.wait_for_function("() => document.documentElement.dataset.motion === 'lite'")
    assert P.js("() => MO.flowStill()") is (not flow_moves)
    P.js(M.COUNT)
    P.p.wait_for_function("() => MUSIC._WV.draws >= (window.__w0 ??= MUSIC._WV.draws) + 3", timeout=3000)
    a = P.js(M.COUNT)
    P.p.wait_for_timeout(1000)
    b = P.js(M.COUNT)
    flow, wave = b[0] - a[0], b[1] - a[1]
    assert 4 <= wave <= 14, (setting, system, wave)  # 音浪：三种情况都是 lite 12fps
    if flow_moves:
        assert 4 <= flow <= 14, flow
    else:
        assert flow == 0, flow                       # 流线一帧都不重画
    P.close()


def test_flow_stops_when_system_setting_turns_on_mid_play(env):
    """放歌中（用户自己选了简化，流线在走）系统打开减弱动态效果：流线立刻停；关掉又接着走。"""
    P, _ = M.open_page(env, motion="lite", state=M.playing())
    P.js(M.COUNT)
    P.p.wait_for_timeout(500)
    a = P.js(M.COUNT)
    P.p.wait_for_timeout(500)
    assert P.js(M.COUNT)[0] - a[0] >= 2
    P.p.emulate_media(reduced_motion="reduce")
    P.js("() => MO.sync()")
    P.p.wait_for_timeout(200)                        # 已经排了的那一帧画完
    a = P.js(M.COUNT)
    P.p.wait_for_timeout(1000)
    assert P.js(M.COUNT)[0] - a[0] == 0
    P.p.emulate_media(reduced_motion="no-preference")
    P.js("() => MO.sync()")
    a = P.js(M.COUNT)
    P.p.wait_for_timeout(1000)
    assert P.js(M.COUNT)[0] - a[0] >= 4
    P.close()
