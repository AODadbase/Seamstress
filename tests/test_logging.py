import logging, threading
from seamstress.app import LogBuffer


def test_logbuffer_does_not_deadlock():
    h = LogBuffer()
    lg = logging.getLogger("seamstress-test-deadlock")
    lg.addHandler(h); lg.setLevel(logging.INFO)
    t = threading.Thread(target=lambda: lg.info("hello"), daemon=True)
    t.start(); t.join(3)
    assert not t.is_alive(), "logging deadlocked"
    assert h.since(0)[1]


def test_threads_can_join():
    """Thread 子类不能覆盖 threading 内部的 _stop，否则 join 会 TypeError。"""
    import threading
    from seamstress.audio import AudioEngine
    from seamstress.riot import Watcher
    for cls in (AudioEngine, Watcher):
        for name in ("_stop", "_started", "_tstate_lock", "_is_stopped"):
            assert getattr(cls, name, None) is getattr(threading.Thread, name, None), (cls, name)
    class T(threading.Thread):
        def __init__(self):
            super().__init__(daemon=True)
            self._halt = threading.Event()
        def run(self):
            self._halt.wait(0.01)
    t = T(); t.start(); t.join(2)
    assert not t.is_alive()
