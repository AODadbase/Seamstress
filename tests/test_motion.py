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
    # 删除动画靠这两个属性找到要剪的那一行
    assert "row.dataset.pid = p.id" in html and "row.dataset.sid = s.id" in html
    # 系统开了“减少动态效果”时不挂任何动画
    assert "if (!RM) {" in js
