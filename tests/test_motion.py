import os

UI = os.path.join(os.path.dirname(__file__), "..", "seamstress", "ui")


def test_motion_script_is_loaded_after_main_script():
    html = open(os.path.join(UI, "index.html"), encoding="utf-8").read()
    assert os.path.isfile(os.path.join(UI, "motion.js"))
    assert html.rindex('<script src="motion.js"></script>') > html.rindex("init();")


def test_motion_hooks_into_existing_functions():
    js = open(os.path.join(UI, "motion.js"), encoding="utf-8").read()
    html = open(os.path.join(UI, "index.html"), encoding="utf-8").read()
    for name in ("stitch", "toast", "swCtl", "delPl", "removeSel", "snipAt"):
        assert f"window.{name} = " in js
        assert f"function {name}(" in html
    # 删除动画靠这两个属性找到要剪的那一行（2.2 刷新 A：行由 picker.js 画）
    pick = open(os.path.join(UI, "picker.js"), encoding="utf-8").read()
    assert "r.dataset.pid = d.id" in pick and "r.dataset.sid = d.id" in pick
    # 档位只问 MO.level()（U1）：每次调用时求值，不在加载时把“减少动态效果”冻结成常量；非 full 不播这里的动效
    assert "const full = () => level() === 'full'" in js and "MO.level = () =>" in html
    # Tester 一般 13（gate U2 → U3）：motion.js 不再定义回退的 MO.level；没有入口 = off
    assert "MO.level = " not in js and "const level = () => (MO.level ? MO.level() : 'off')" in js
    assert "const RM" not in js and "const REDUCED" not in html
