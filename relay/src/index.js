// Seamstress 组队同步中转（Cloudflare Worker + Durable Object）
// 每个组队房间一个 Durable Object：记住谁在房间里、谁是领队，把消息转发给房间里的其他人。
// 只经过：随机房间码、Seamstress 的随机 ID、游戏昵称、歌曲 ID、时间。不存任何东西到磁盘以外的地方，房间空了就清掉。

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.pathname === "/" || url.pathname === "/ping") {
      return new Response(JSON.stringify({app: "seamstress-relay", ok: true}), {headers: {"content-type": "application/json"}});
    }
    const m = url.pathname.match(/^\/room\/([a-f0-9]{16,64})$/);
    if (!m) return new Response("not found", {status: 404});
    if (req.headers.get("Upgrade") !== "websocket") return new Response("expected websocket", {status: 426});
    const stub = env.ROOMS.get(env.ROOMS.idFromName(m[1]));
    return stub.fetch(req);
  },
};

const MAX_PEERS = 8;

export class Room {
  constructor(state, env) {
    this.state = state;
  }

  async fetch(req) {
    if (this.state.getWebSockets().length >= MAX_PEERS) return new Response("room full", {status: 429});
    const pair = new WebSocketPair();
    const [client, server] = Object.values(pair);
    this.state.acceptWebSocket(server);
    return new Response(null, {status: 101, webSocket: client});
  }

  peers(except) {
    return this.state.getWebSockets()
      .filter(w => w !== except)
      .map(w => w.deserializeAttachment())
      .filter(a => a && a.id);
  }

  async broadcast(obj, except) {
    const out = JSON.stringify(obj);
    for (const w of this.state.getWebSockets()) {
      if (w === except) continue;
      try { w.send(out); } catch (e) {}
    }
  }

  async sendPeers(closing) {
    const peers = this.peers(closing);
    let leader = (await this.state.storage.get("leader")) || null;
    if (leader && !peers.some(p => p.id === leader)) {        // 领队离开了
      leader = null;
      await this.state.storage.delete("leader");
    }
    if (!peers.length) await this.state.storage.deleteAll();
    await this.broadcast({type: "peers", peers, leader, ts: Date.now()}, closing);
  }

  async webSocketMessage(ws, msg) {
    if (typeof msg !== "string" || msg.length > 8192) return;
    let d;
    try { d = JSON.parse(msg); } catch (e) { return; }
    const s = v => String(v == null ? "" : v).slice(0, 64);
    if (d.type === "hello") {
      ws.serializeAttachment({id: s(d.id), name: s(d.name), setup: s(d.setup), player: s(d.player), version: s(d.version)});
      await this.sendPeers();
      return;
    }
    const me = ws.deserializeAttachment() || {};
    if (!me.id) return;
    if (d.type === "leader") {
      const id = s(d.id);
      if (!this.peers().some(p => p.id === id)) return;
      await this.state.storage.put("leader", id);
      await this.broadcast({type: "leader", id, by: me.id, ts: Date.now()});
      return;
    }
    if (d.type === "play" || d.type === "stop") {
      const leader = await this.state.storage.get("leader");
      if (leader !== me.id) return;                          // 只有领队能指挥放歌
      d.from = me.id;
      d.ts = Date.now();
      await this.broadcast(d, ws);
    }
  }

  async webSocketClose(ws) { await this.sendPeers(ws); }
  async webSocketError(ws) { await this.sendPeers(ws); }
}
