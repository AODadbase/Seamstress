"""UI 测试的等待小工具（2026-12-29）。

/api/** 用 page.route 桩住，调用记在桩里的列表（P.calls、saved……）。Playwright sync API 的路由桩只在某个
Playwright 调用进行中才执行：点完 / 按完 / P.js 触发请求后立刻读列表，或者 wait_for_timeout 一下就断言「有」，
慢的 CI 机器上请求还没被桩处理，读到的是空的 / 旧的（已经红过三次）。

- 肯定会发的：wait_until(page, lambda: ...) 等条件成立，再断言；
- 要证明「没发」，或等产品防抖过去再数条数：quiet(page, ms, why)，写明为什么只能固定等。
tools/ui_wait_lint.py 会检查这两种写法以外的「动作 / 固定等待 → 读记录」。
"""


def wait_until(page, cond, timeout=3000, step=20):
    """反复调用 cond()，一旦为真就返回它的值；两次之间 page.wait_for_timeout(step)（顺带让路由桩跑起来）。
    超时返回最后一次的值（假值），由调用方的 assert 报错——不重试、不放宽。
    page 是 Playwright 的 Page（sw_env 的 Page 传 P.p）。"""
    v = cond()
    for _ in range(max(1, timeout // step)):
        if v:
            return v
        page.wait_for_timeout(step)
        v = cond()
    return v


def quiet(page, ms, why):
    """故意的固定等待：只用在后面的断言要证明某件事「没发生」，或要等产品防抖过去再数条数 / 断言没有。
    why 必填，写清楚等的是什么（例如 "600ms 防抖内不该发 settings_patch"）。"""
    assert why and isinstance(why, str), "quiet() 要写明原因"
    page.wait_for_timeout(ms)


# 重新画一遍：<body> 藏两帧再放出来，等两帧画完（2026-12-30）。
# 两次分别载入的页面要逐像素比，比的必须是「同样的 DOM 从头画一遍」，不能是「各自一路画过来」的结果。
# Chromium 对已经画过的图层，局部失效后重画 / 合成时只重画受损区域，结果和从头画差 1 级灰：PR 184 CI 上
# test_classic_has_no_stage_and_is_pixel_identical 两页顶栏右半边（508–1440 × 0–78，带 backdrop-filter）11284 个像素各差 1 级，
# DOM、文字、位置完全一样。哪一页走哪条路看时机：机器慢时页面初始化超过约 1010ms，应用自己的显形计时器
# （index.html：.boot → .unboot，2300ms 再撤）先于夹具撤 .boot，顶栏在画过之后又重算一次样式；把 moments 接口拖 1.5s 就必现。
# 页面里别处（卡片角、进度线）也有同类的几个像素。藏起来再放出来 = 所有图层的瓦片丢掉、整页从头光栅化一次，和之前怎么画过无关。
# 只在截图比对之前用；它会让焦点离开（截图前本来就 blur 掉）。
REPAINT = r"""() => { const raf2 = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))), b = document.body;
  b.style.visibility = 'hidden';
  return raf2().then(() => { b.style.removeProperty('visibility'); return raf2(); }); }"""


def repaint(page):
    """整页从头重画一遍再返回（见上面 REPAINT）：之后的截图只取决于此刻的 DOM 和样式，不取决于它之前怎么一路画过来。"""
    page.evaluate(REPAINT)
