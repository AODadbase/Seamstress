// 在 node 里跑 relay/src/index.js 的 Room（假的 Durable Object 状态 + 假 WebSocket），给 test_relay_parity.py 用。
// 用法：node tests/relay_harness.mjs <index.js 路径>  < script.json
// script = {"steps":[{"op":"connect","c":"A"} | {"op":"msg","c":"A","text":"…"} | {"op":"close","c":"A"} | {"op":"time","ms":N}]}
// 输出：每一步一个数组 [[收件连接名, 消息对象] | ["close", 连接名], …]（JSON）。
import {readFileSync} from "node:fs";
import {pathToFileURL} from "node:url";

const {Room} = await import(pathToFileURL(process.argv[2]).href);
const script = JSON.parse(readFileSync(0, "utf8"));

let now = 1700000000000;
Date.now = () => now;
let counter = 0;
globalThis.crypto.getRandomValues = arr => { for (let i = 0; i < arr.length; i++) arr[i] = (counter++) & 255; return arr; };

const store = new Map();
const storage = {
  async get(k) { return store.has(k) ? structuredClone(store.get(k)) : undefined; },
  async put(k, v) { store.set(k, structuredClone(v)); },
  async delete(k) { store.delete(k); },
  async deleteAll() { store.clear(); },
};
let sockets = [];
let out = [];
const mkws = name => ({
  name, att: null, closed: false,
  send(t) { out.push([name, JSON.parse(t)]); },
  close() { if (!this.closed) { this.closed = true; out.push(["close", name]); } },
  serializeAttachment(a) { this.att = structuredClone(a); },
  deserializeAttachment() { return this.att == null ? null : structuredClone(this.att); },
});
const state = {storage, getWebSockets: () => sockets.slice(), acceptWebSocket: ws => sockets.push(ws)};
const room = new Room(state, {});
const byName = {};

async function closeWs(ws) {
  if (!sockets.includes(ws)) return;
  await room.webSocketClose(ws);
  sockets = sockets.filter(w => w !== ws);
}

const result = [];
for (const st of script.steps) {
  out = [];
  if (st.op === "time") now += st.ms;
  else if (st.op === "connect") { const ws = mkws(st.c); byName[st.c] = ws; sockets.push(ws); }
  else if (st.op === "close") await closeWs(byName[st.c]);
  else if (st.op === "msg") {
    const ws = byName[st.c];
    await room.webSocketMessage(ws, st.text);
    // 这条消息让中转关掉的连接（发送者自己的 hello_err，或被踢掉的旧幽灵连接）：接着走一遍关闭回调，和 Cloudflare 一样
    for (const w of sockets.slice()) {
      if (w.closed) { const o = out; out = []; await closeWs(w); out = o.concat(out); }
    }
  }
  result.push(out);
}
process.stdout.write(JSON.stringify(result));
