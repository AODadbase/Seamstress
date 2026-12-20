"""设置里的开关：点一下，不重开设置，纽扣就到位，而且和保存的值一致（开→关、关→开都测）。

2026-12-18 George 2.2.6 真机：初始开着的开关点一下关掉，纽扣不动，值其实已经关了，退出设置再进来才显示对。
根因在 motion.js buttonSwitch：纽扣的弹簧循环停稳就退订（空闲零订阅），开→关是先抽掉十字线、等 D.fast 后才改目标位置，
那时循环早已退订，没人再推纽扣。只在动效「完整」档、只在开→关方向出现；关→开是同步改目标，碰巧还订着。
修法：目标位置只经 aim() 改，改了就重新订阅。这里每个设置分区的每个开关都点两次，三个动效档位各跑一遍。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_shell as TS  # noqa: E402

pytest.importorskip("playwright.sync_api")
env = TS.env

# 点一下，等动画走完（完整档：D.base + D.pop + D.base，再留余量），报告纽扣画在哪一边、勾选状态、标签
CLICK = """async (i) => {
  const inp = document.querySelectorAll('#setbody .sw input')[i];
  if (!inp || !inp.closest('label').offsetParent) return null;
  inp.closest('label').click();
  await new Promise(r => setTimeout(r, MO.level() === 'full' ? 1600 : 300));
  const now = document.querySelectorAll('#setbody .sw input')[i], l = now.closest('label');
  const K = l.querySelector('svg > g');
  const x = K ? parseFloat(/translate\\(([-\\d.]+)/.exec(K.getAttribute('transform'))[1]) : null;
  const on = x == null ? getComputedStyle(l.querySelector('span'), '::after').transform !== 'none' : x > 29;
  return {checked: now.checked, drawnOn: on, label: (l.closest('.fr')?.querySelector('b') || {}).textContent};
}"""


def switches(P):
    # R-007 D1：父开关关着时子开关（如「选人时弹出押注小窗」）置灰且 disabled，点不动是对的，跳过
    return P.js("() => [...document.querySelectorAll('#setbody .sw input')].map(i => !!i.closest('label').offsetParent && !i.disabled)")


@pytest.mark.parametrize("motion", ["full", "lite", "off"])
def test_every_settings_switch_shows_new_state_without_reopening(env, motion):
    P = TS.page(env, motion=motion)
    seen = 0
    for sec in P.js("() => SECS"):
        TS.open_sec(P, sec)
        for i, vis in enumerate(switches(P)):
            if not vis:
                continue
            start = P.js("(i) => document.querySelectorAll('#setbody .sw input')[i].checked", i)
            for step in (1, 2):                                   # 两次：开→关、关→开（或反过来），两个方向都走到
                r = P.js(CLICK, i)
                assert r is not None, (sec, i)
                want = start if step == 2 else not start
                assert r["checked"] == want, (sec, i, step, r)
                assert r["drawnOn"] == want, f"{motion} {sec} #{i}「{r['label']}」第 {step} 下：勾选 {want}，纽扣却画在{'开' if r['drawnOn'] else '关'}"
                P.js("() => FLOW.flush()")
                TS.open_sec(P, sec)                               # 保存的值 = 刚才显示的值
                saved = P.js("(i) => document.querySelectorAll('#setbody .sw input')[i].checked", i)
                assert saved == want, (sec, i, step, r)
            seen += 1
    assert seen >= 20                                             # 分区里实际点到的开关数（目前 23）；数太少说明选择器失效
    assert not P.errs
    P.close()
