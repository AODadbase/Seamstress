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
