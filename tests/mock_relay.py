"""本地测试用：和 relay/src/index.js 一样的协议（hello / peers / leader / play / stop）。"""
import asyncio
import json
import re
import threading

import websockets


class MockRelay:
    def __init__(self):
        self.rooms = {}          # code -> {"socks": {ws: attach}, "leader": None}
        self.port = None
        self.loop = None

    async def _peers(self, room, closing=None):
        peers = [a for w, a in room["socks"].items() if w is not closing and a]
        if room["leader"] and not any(p["id"] == room["leader"] for p in peers):
            room["leader"] = None
        await self._bcast(room, {"type": "peers", "peers": peers, "leader": room["leader"]}, closing)

    async def _bcast(self, room, obj, except_=None):
        out = json.dumps(obj)
        for w in list(room["socks"]):
            if w is not except_:
                try:
                    await w.send(out)
                except Exception:
                    pass

    async def handler(self, ws):
        path = ws.request.path
        m = re.match(r"^/room/([a-f0-9]{16,64})$", path)
        if not m:
            await ws.close()
            return
        room = self.rooms.setdefault(m.group(1), {"socks": {}, "leader": None})
        room["socks"][ws] = None
        try:
            async for msg in ws:
                d = json.loads(msg)
                if d.get("type") == "hello":
                    room["socks"][ws] = {k: str(d.get(k, ""))[:64] for k in ("id", "name", "setup", "player", "version")}
                    await self._peers(room)
                    continue
                me = room["socks"].get(ws) or {}
                if not me.get("id"):
                    continue
                if d.get("type") == "leader":
                    if any(a and a["id"] == d.get("id") for a in room["socks"].values()):
                        room["leader"] = d["id"]
                        await self._bcast(room, {"type": "leader", "id": d["id"], "by": me["id"]})
                elif d.get("type") in ("play", "stop") and room["leader"] == me["id"]:
                    d["from"] = me["id"]
                    await self._bcast(room, d, ws)
        finally:
            room["socks"].pop(ws, None)
            await self._peers(room, ws)

    def start(self):
        ready = threading.Event()

        def run():
            self.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.loop)

            async def main():
                async with websockets.serve(self.handler, "127.0.0.1", 0) as srv:
                    self.port = srv.sockets[0].getsockname()[1]
                    ready.set()
                    await asyncio.Future()
            self.loop.run_until_complete(main())
        threading.Thread(target=run, daemon=True).start()
        ready.wait(5)
        return f"http://127.0.0.1:{self.port}"
