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


# 帧探针：和被测的采样器同时起一条独立的 rAF 链（用页面原生的 requestAnimationFrame，不经测试自己包过的计数器），
# 记下这段时间里浏览器真正出了哪些帧（performance.now()，ms）。frame_shortfall 拿它当「这台机器这段时间该有多少帧」的参照。
# 用法（页面里）：const probe = __frameProbe(ms); ……  await probe → 时间戳数组
# 被测的采样器时长不固定（比如「至少 ms，并且一直采到切换落定」）时传 more：到了 ms 以后，more() 为真就接着记，和采样器同进同退
FRAME_PROBE = r"""() => { if (window.__frameProbe) return; const raf = window.requestAnimationFrame.bind(window);
  window.__frameProbe = (ms, more) => new Promise(res => { const out = [], t0 = performance.now();
    const f = () => { const t = performance.now() - t0; out.push(t); if (t < ms || (more && more())) raf(f); else res(out); }; raf(f); }); }"""


def frame_shortfall(ts, ref, fraction=.8, cap_ms=None):
    """逐帧采样够不够密：下限跟着这台机器这段时间的真实帧数走，和机器快慢无关（2026-12-30）。

    原来写死「N 秒里至少 M 帧」（比如 22 段 × 700ms 至少 220 帧），量的其实是 CI 机器的帧率：满载的 runner 上
    rAF 只有十几帧每秒，采样器一帧没漏也凑不够 M（test_multi_switch_same_page 在慢 runner 上红过 8 条）。现在：
        要求帧数 = 同一段时间里帧探针（FRAME_PROBE）记到的帧数（≈ 经过的毫秒 / 这台机器的帧间隔）× fraction
    cap_ms：被测的东西自己限了帧率（lite 档 12fps = 83.3ms）时，参照帧数按 cap_ms 一格数（一格里有帧才算一帧）。
    采样器每帧都记、只是机器慢：探针也慢，要求跟着少；采样器中途停了 / 改成低频计时器 / 只在两头记了几帧：比探针少一大截，照样不够。
    另外要求采样一直采到探针的最后一段（最后一帧离探针最后一帧不超过两个帧间隔），防止提前结束。
    ts、ref 都是同一个起点量的 ms。返回 None = 够；否则返回一句说明（直接放进 assert 的消息里）。"""
    ts, ref = sorted(ts), sorted(ref)
    if len(ref) < 2:
        return "帧探针只记到 %d 帧" % len(ref)
    gaps = sorted(b - a for a, b in zip(ref, ref[1:]))
    med = gaps[len(gaps) // 2]
    exp = len({int(t // cap_ms) for t in ref}) if cap_ms else len(ref)
    need = exp * fraction
    if len(ts) < need:
        return "采了 %d 帧；同一段 %.0fms 里浏览器出了 %d 帧（帧间隔中位数 %.1fms）%s，至少该有 %.0f 帧" % (
            len(ts), ref[-1] - ref[0], len(ref), med, "，按 %.1fms 一格算 %d 格" % (cap_ms, exp) if cap_ms else "", need)
    end = max(med, cap_ms or 0)
    # 探针的最后一帧不算：同一帧里两个 rAF 回调谁先跑不定——探针先跑时采样器还没停（more() 还是真），探针就多排一帧；
    # 那一帧碰上慢 runner 的一个长帧（12-31 CI：采样停在 700ms，探针多出的那一帧在 749ms，帧间隔中位数 22ms）就被误判成「提前停」。
    # 比到探针的倒数第二帧：真的提前停（差出一帧以上）照样抓得住
    last = ref[-2] if len(ref) > 2 else ref[-1]
    if not ts or ts[-1] < last - 2 * end:
        return "采样停在 %.0fms，帧探针一直到 %.0fms" % (ts[-1] if ts else -1, ref[-1])
    return None
