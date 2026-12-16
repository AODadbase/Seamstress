"""R211 tester: the real transport (opgg.http_post) against a local misbehaving server (local only).
    python -m tests.r211_tester.slow_server"""
from __future__ import annotations

import http.server
import json
import os
import socketserver
import threading
import time

from seamstress import opgg

MODE = {"m": "trickle"}


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        self.rfile.read(n)
        m = MODE["m"]
        if m == "500":
            self.send_response(500); self.end_headers(); self.wfile.write(b"oops"); return
        if m == "hang":
            time.sleep(60); return
        if m == "garbage":
            self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(b"<html>" * 100); return
        if m == "huge":
            self.send_response(200); self.end_headers(); self.wfile.write(b"x" * (2 * 1024 * 1024)); return
        self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers()
        try:
            for _ in range(60):
                self.wfile.write(b" "); self.wfile.flush(); time.sleep(1.0)
        except OSError:
            pass


class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def main():
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
    srv = S(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    opgg.URL = f"http://127.0.0.1:{srv.server_address[1]}/mcp"
    for m in ("500", "garbage", "huge", "hang", "trickle"):
        MODE["m"] = m
        t = time.time()
        try:
            opgg.http_post({"x": 1})
            r = "ok?!"
        except Exception as e:
            r = type(e).__name__
        print(f"{m:8s} -> {r} after {time.time() - t:.1f}s")
        if m == "trickle":
            break


if __name__ == "__main__":
    main()
