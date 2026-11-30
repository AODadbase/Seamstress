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
