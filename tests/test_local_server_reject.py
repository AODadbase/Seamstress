"""本地服务拒绝请求（403 外来 Origin / 404 非接口路径）之前要先读掉请求体（12-28）。

Windows CI 上 tests/test_bets_mini.py::test_new_apis_go_through_the_same_local_check 第三次偶发
ConnectionAbortedError [WinError 10053]。根因：do_POST 只读了请求头就回 403 并关连接；urllib（http.client）
把请求头和请求体分两次发，请求体若在服务端关连接之后才到，服务端回 RST，Windows 收到 RST 会丢掉已经收到的 403，
客户端读回包时报 10053。Linux 上已收到的回包不会被丢，所以复现不了报错本身；这里直接量根因：
请求头先到、请求体晚到时，服务端必须等请求体到了才回包（回包前不许已经关连接）。
"""
import socket
import threading
import time

import pytest

from seamstress import app as app_mod


class _Fake:
    def api(self, name, a):
        return {"ok": name}


@pytest.fixture(scope="module")
def port():
    srv = app_mod.App.make_server(_Fake())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()
    srv.server_close()


def _late_body(port, path, origin, body=b"{}"):
    """先发请求头，等 0.3 秒看服务端有没有抢先回包，再发请求体，最后读完整回包。"""
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    try:
        s.sendall((f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nOrigin: {origin}\r\n"
                   f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n").encode())
        time.sleep(0.3)
        s.setblocking(False)
        try:
            early = s.recv(4096)
        except BlockingIOError:
            early = None                 # 还没回包：服务端在等请求体
        s.setblocking(True)
        s.settimeout(5)
        s.sendall(body)
        got = early or b""
        while True:
            d = s.recv(4096)
            if not d:
                break
            got += d
        return early, got.split(b"\r\n")[0].decode()
    finally:
        s.close()


@pytest.mark.parametrize("path, origin, code", [
    ("/api/state", "http://evil.example", 403),
    ("/nope", "http://evil.example", 404),
])
def test_reject_waits_for_request_body(port, path, origin, code):
    early, status = _late_body(port, path, origin)
    assert early is None, f"请求体还没到就回了包并关连接：{early[:40]!r}"
    assert status.split(" ")[1] == str(code), status


def test_own_origin_still_answers(port):
    early, status = _late_body(port, "/api/state", f"http://127.0.0.1:{port}")
    assert early is None and status.split(" ")[1] == "200", status


def test_reject_does_not_wait_forever_for_missing_body(port):
    """报了长度却一直不发体：最多等 2 秒就照样回 403 并关连接，不让这种请求一直占着服务线程。"""
    s = socket.create_connection(("127.0.0.1", port), timeout=8)
    try:
        s.sendall(b"POST /api/state HTTP/1.1\r\nHost: 127.0.0.1\r\nOrigin: http://evil.example\r\n"
                  b"Content-Type: application/json\r\nContent-Length: 100\r\n\r\n")
        t0 = time.monotonic()
        got = b""
        while True:
            d = s.recv(4096)
            if not d:
                break
            got += d
        dt = time.monotonic() - t0
    finally:
        s.close()
    assert got.split(b"\r\n")[0].split(b" ")[1] == b"403", got[:60]
    assert 1.5 < dt < 5, dt
