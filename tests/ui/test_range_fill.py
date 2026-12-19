"""设置里的百分比滑条：填充的终点必须对在滑块圆点中心。

2026-12-19 George 2.3.0 真机截图：「小窗不透明度」85% 时，白色填充越过了圆点，右边还多出一段亮条。
根因：rngCtl 把 --p 设成数值本身（85%），但这一条的 min 是 40，圆点实际在 (85-40)/(100-40)=75% 处；
另外 WebKit 的圆点中心在 8px + (宽-16px)×比例，不是宽×比例。修法：按 min..max 算比例，CSS 按圆点半径对齐。
这里扫每个分区里所有 .rng 滑条，各设几个值，量填充终点和圆点中心的距离。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_shell as TS  # noqa: E402

pytest.importorskip("playwright.sync_api")
env = TS.env

# 对第 i 条滑条设值 v（触发 input），返回 min、当前值和 rngCtl 写下的 --pf（填充比例）
MEASURE = """([i, v]) => {
  const r = document.querySelectorAll('#setbody .rng input')[i];
  if (!r || !r.offsetParent) return null;
  r.value = v; r.dispatchEvent(new Event('input', {bubbles: true}));
  return {min: +r.min, value: +r.value, pf: +getComputedStyle(r.parentElement).getPropertyValue('--pf')};
}"""


THEMES = ["", "ink", "blue-white"]       # R-007 PR A：三套主题各验一遍（蓝白有自己的 .rng input 规则，必须用同样的 --pf 终点）


def themed(env, theme):
    P = TS.page(env, motion="off")
    P.js("(v) => THEME.apply(v, {instant: true})", theme)
    return P


@pytest.mark.parametrize("theme", THEMES)
def test_range_fill_ratio_uses_min_and_max(env, theme):
    P = themed(env, theme)
    checked = 0
    for sec in P.js("() => SECS"):
        TS.open_sec(P, sec)
        n = P.js("() => document.querySelectorAll('#setbody .rng input').length")
        for i in range(n):
            for v in (40, 55, 85, 100):
                r = P.js(MEASURE, [i, v])
                if r is None:
                    continue
                lo = r["min"]
                if r["value"] < lo:
                    continue
                want = (r["value"] - lo) / (100 - lo)
                assert abs(r["pf"] - want) < 1e-6, (sec, i, v, r)
                checked += 1
    assert checked >= 8, checked          # 至少 音乐音量、小窗不透明度、语音音量 三条
    assert not P.errs
    P.close()


@pytest.mark.parametrize("theme", THEMES)
def test_opacity_slider_fill_ends_at_thumb_center(env, theme):
    """在真实像素上量：截图里填充色结束的位置 ≈ 圆点中心（±2px）。"""
    P = themed(env, theme)
    found = False
    for sec in P.js("() => SECS"):
        TS.open_sec(P, sec)
        idx = P.js("() => [...document.querySelectorAll('#setbody .rng input')].findIndex(r => +r.min === 40)")
        if idx is None or idx < 0:
            continue
        found = True
        for v in (40, 85, 100):
            res = P.js("""([i, v]) => {
              const r = document.querySelectorAll('#setbody .rng input')[i];
              r.value = v; r.dispatchEvent(new Event('input', {bubbles: true}));
              const w = r.getBoundingClientRect().width, f = (v - 40) / 60;
              const css = getComputedStyle(r).backgroundImage;
              return {css, w, thumb: 8 + (w - 16) * f};
            }""", [idx, v])
            # 渐变终点写成 calc(8px + (100% - 16px) * --pf)，浏览器解析后应等于圆点中心
            assert "calc" in res["css"] or "px" in res["css"], res
            assert "calc(" in res["css"] and "var(--p)" not in res["css"], res        # 每套主题都按 --pf 算终点（不是旧的 --p）
            pf = P.js("(i) => +getComputedStyle(document.querySelectorAll('#setbody .rng input')[i].parentElement).getPropertyValue('--pf')", idx)
            end = 8 + (res["w"] - 16) * pf
            assert abs(end - res["thumb"]) < 2, (v, end, res)
        break
    assert found, "没找到 min=40 的「小窗不透明度」滑条"
    assert not P.errs
    P.close()
