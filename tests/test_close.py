"""Windows：关窗口回调跑两次时不能抛 KeyError('master')（会弹 .NET 异常框）。"""
import sys
import types

from seamstress import app


def test_double_close_is_silent(monkeypatch):
    class BrowserView:
        instances = {"master": object()}

        class BrowserForm:
            uid = "master"

            def on_close(self, *_):
                del BrowserView.instances[self.uid]     # pywebview 原本的写法

    wf = types.ModuleType("webview.platforms.winforms")
    wf.BrowserView = BrowserView
    pkg = types.ModuleType("webview.platforms"); pkg.winforms = wf
    root = types.ModuleType("webview"); root.platforms = pkg
    monkeypatch.setitem(sys.modules, "webview", root)
    monkeypatch.setitem(sys.modules, "webview.platforms", pkg)
    monkeypatch.setitem(sys.modules, "webview.platforms.winforms", wf)

    app.harden_winforms_close()
    form = BrowserView.BrowserForm()
    form.on_close()
    form.on_close()                                     # 第二次：以前这里 KeyError('master')
    assert "master" not in BrowserView.instances
    del BrowserView.instances["master"]                 # 删不存在的也不抛
    app.harden_winforms_close()                         # 重复调用不会包两层
    assert BrowserView.BrowserForm.on_close._seam_safe
