"""12-30：舞台波形（#st-cv）的静态帧——载入、改窗口大小、从没在放到按 ▶ 开始放，三档动效 × 三个主题 × 四个宽度都要真的画出来。

根因（修之前在 main 上复现）：
- 柱数 / 播种 / 静止柱高（WV.n / WV.h）只在 music.js stageTick 里备，stageTick 只在 index.html 那一个 rAF（或停下时补的那一帧）里跑。
  off 档没有 rAF；lite 档时钟停住时 rAF 不来；补的那一帧又赶在轮询的 MUSIC.onState 之前（S.playing 还是旧值，tick 直接返回）。
  于是 STAGE.commit 里的 paint(false) 拿到 WV.n = 0，画布一直是 300 × 150、0 次绘制（只剩 DOM 的线结）。
  载入时 960 / 720 档补的那一帧赶在 ResizeObserver 量到波形盒宽度之前（waveWidth = 0），同样没备好；1280 / 1440 碰巧有一帧赶上。
- 720 × 450：波形盒被竖向压到 14px，比时间标签那一行（16px）还矮，画布高 0——任何档位都画不出。

这里证明：每种组合载入后、改窗口大小后、按 ▶ 开始放之后（时钟停住：只能靠提交补的静态帧），画布尺寸 = 波形盒、有不透明像素；
lite / off 在放歌时仍然没有逐帧的装饰帧（1.5 秒里最多按「进度走过半列」重画 2 次），off 档不排任何 rAF。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_stage_skeleton as SK  # noqa: E402
from ui_wait import quiet, wait_until  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

SIZES = [(720, 450), (960, 680), (1280, 800), (1440, 900)]
THEMES = ["", "ink", "blue-white"]           # 格温深蓝 / 墨白 / 蓝白
LEVELS = ["full", "lite", "off"]


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


# 画布：尺寸要等于波形盒（CSS 宽高 × DPR），不透明像素占比（丝带两端收成针尖，720 档画布只有 12px 高，2% 足够区分「画了」和「空的」）
CANVAS = """() => { const c = document.querySelector('#st-cv'), dpr = Math.min(2, devicePixelRatio || 1);
  const want = [Math.round(c.clientWidth * dpr), Math.round(c.clientHeight * dpr)];
  let on = 0, all = 0;
  if (c.width && c.height) { const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; all = d.length / 4; for (let i = 3; i < d.length; i += 4) if (d[i] > 0) on++; }
  const R = s => document.querySelector(s).getBoundingClientRect();
  return {w: c.width, h: c.height, want, on, frac: all ? on / all : 0, draws: MUSIC._SG.draws, n: MUSIC._WV.n, cssH: c.clientHeight,
          ctlIn: R('#st-ctl').bottom <= R('#stage').bottom + .5,
          state: document.querySelector('#stage').dataset.state, theme: document.documentElement.dataset.theme || '', level: document.documentElement.dataset.motion}; }"""


def drawn(r):
    # 画布至少 12px 高（720 × 450 竖向挤时的下限），播放控制没被挤出舞台（压到下半屏的组标签上）
    return r["h"] > 0 and [r["w"], r["h"]] == r["want"] and r["frac"] > .02 and r["state"] == "play" and r["cssH"] >= 12 and r["ctlIn"]


def canvas(S):
    return S.js(CANVAS)


@pytest.mark.parametrize("level", LEVELS)
@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("w,h", SIZES)
def test_load_and_resize_draw_static_frame(env, w, h, theme, level):
    S = SK.Stage(env, look="silk", w=w, h=h, motion=level, theme=theme)
    assert S.js("() => [document.documentElement.dataset.theme || '', document.documentElement.dataset.motion]") == [theme, level]
    r = wait_until(S.P.p, lambda: (lambda x: x if drawn(x) else None)(canvas(S)), timeout=4000) or canvas(S)
    assert drawn(r), ("载入后", r)
    # 改窗口大小（宽、高都变）：画布跟着波形盒换尺寸并重画一帧
    S.P.p.set_viewport_size({"width": w + 80, "height": h + 40})
    r2 = wait_until(S.P.p, lambda: (lambda x: x if drawn(x) and [x["w"], x["h"]] != [r["w"], r["h"]] else None)(canvas(S)), timeout=4000) or canvas(S)
    assert drawn(r2) and [r2["w"], r2["h"]] != [r["w"], r["h"]], ("改窗口大小后", r, r2)
    # 只改高（宽不变 = 不重新量大字、不重排）：画布的高跟着波形盒变，同样补画一帧
    S.P.p.set_viewport_size({"width": w + 80, "height": h})
    r3 = wait_until(S.P.p, lambda: (lambda x: x if drawn(x) and x["h"] != r2["h"] else None)(canvas(S)), timeout=4000) or canvas(S)
    assert drawn(r3) and r3["w"] == r2["w"] and r3["h"] != r2["h"], ("只改高后", r2, r3)
    if level != "full":
        # lite / off：放歌时没有装饰帧（PM 裁定 7）——1.5 秒里最多按「进度走过半列」重画 2 次（曲长 200s、104 列：半列 ≈ 0.96s），off 不排 rAF
        # off 档的动画循环（index.html 唯一的 rAF 回调 frame）一帧都不排；提交里 SKIP.later 那种一次性的 rAF 不算循环
        S.js("""() => { window.__d0 = MUSIC._SG.draws; window.__loop = 0; const raf = window.requestAnimationFrame;
            window.requestAnimationFrame = f => { if (f === window.frame) window.__loop++; return raf.call(window, f); }; }""")
        quiet(S.P.p, 1500, "数 1.5 秒里的重画次数 / 动画循环排的 rAF：lite / off 不该有逐帧的装饰帧")
        n = S.js("() => ({draws: MUSIC._SG.draws - window.__d0, loop: window.__loop})")
        assert n["draws"] <= 2, (level, n)
        if level == "off":
            assert n["loop"] == 0, n
        else:
            assert n["loop"] > 0, n            # 对照：lite 的 12fps 循环（流线）照常在跑——计数本身是有效的
    S.close()


@pytest.mark.parametrize("level", LEVELS)
@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("w,h", SIZES)
def test_play_start_draws_with_frozen_clock(env, w, h, theme, level):
    """没在放 → 按 ▶：时钟停住（rAF、计时器都不走），新状态由手动发的一次轮询带回来。画布只能靠提交补的那一帧静态帧画出来。"""
    S = SK.Stage(env, look="silk", w=w, h=h, motion=level, theme=theme, playing="")
    S.P.p.wait_for_function("() => document.querySelector('#stage').dataset.state === 'idle' && document.querySelector('#st-pp') && !document.querySelector('#st-pp').disabled")
    S.P.p.clock.install()
    S.P.p.clock.pause_at(S.js("() => Date.now()") + 1)
    S.P.p.click("#st-pp")                                               # 试听 = 后端开始放「大厅」（桩里改 cur）
    wait_until(S.P.p, lambda: S.cur["playing"] == "lobby")
    S.js("() => poll()")                                                # 时钟停着：手动发一次轮询（await 到处理完）
    r = canvas(S)
    assert drawn(r), ("按 ▶ 之后", r)
    # 时钟还停着（没有轮询、没有 rAF）：只改窗口高，画布跟着波形盒变高 / 变矮，由尺寸监听补画一帧
    S.P.p.set_viewport_size({"width": w, "height": h + 60})
    r2 = wait_until(S.P.p, lambda: (lambda x: x if drawn(x) and x["h"] != r["h"] else None)(canvas(S)), timeout=3000) or canvas(S)
    assert drawn(r2) and r2["w"] == r["w"] and r2["h"] != r["h"], ("时钟停着、只改高之后", r, r2)
    S.close()
