// Seamstress 组队中转（Cloudflare Worker + Durable Object），proto 2。
// 每个组队房间一个 Durable Object：记住谁在房间里、谁是领队，把消息转发给房间里的其他人。
// proto 2（2.0.2）另管：压注 / 单挑的 round 与注码快照（bet_snapshot）、名人堂占有记录（hof_sync），
// 并原样转发 profile / settle / bal / debrief（加 from = 发送者 pid，不存）。
// 只经过：随机房间码、Seamstress 的随机 ID、pid（puuid 的哈希，不是 puuid）、游戏昵称、歌曲 ID、注码、时间。
// 房间空了就全部清掉。行为与 tests/mock_relay.py 逐条一致（对照表 tests/relay_parity.md）。

const PROTO = 2;

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.pathname === "/" || url.pathname === "/ping") {
      return new Response(JSON.stringify({app: "seamstress-relay", ok: true, proto: PROTO}),
        {headers: {"content-type": "application/json"}});
    }
    const m = url.pathname.match(/^\/room\/([a-f0-9]{16,64})$/);
    if (!m) return new Response("not found", {status: 404});
    if (req.headers.get("Upgrade") !== "websocket") return new Response("expected websocket", {status: 426});
    const stub = env.ROOMS.get(env.ROOMS.idFromName(m[1]));
    return stub.fetch(req);
  },
};

const MAX_PEERS = 8;
const MAX_MSG = 8192;                       // 单条消息上限（JS 字符数）
const ROUND_RE = /^(\d{1,24}|cs-[0-9a-f]{12})$/;
const GAME_RE = /^\d{1,24}$/;
const PID_RE = /^[0-9a-f]{16}$/;
const WH_RE = /^[0-9a-f]{12}$/;
const TITLE_RE = /^hf_[a-z0-9_]{1,21}$/;   // ≤ 24 字符
const DAY_RE = /^\d{4}-\d{2}-\d{2}$/;
const MARKETS = ["dmg", "tank", "both"];
const AMOUNT_MAX = 1000000;
const LOCK_STALE_MS = 30 * 60 * 1000;      // 已锁超过 30 分钟：可以开新 round
const OPEN_STALE_MS = 2 * 60 * 60 * 1000;  // 未锁开启超过 2 小时：可以开新 round
const KEEP_ROUNDS = 2;
const KEEP_DAYS = 2;
const HOLDS_MAX = 16;
const FORWARD = ["profile", "settle", "bal", "debrief"];   // 原样转发给其他人，加 from，不存

const s64 = v => String(v == null ? "" : v).slice(0, 64);
const amountOf = v => (Number.isInteger(v) && v >= 0 && v <= AMOUNT_MAX) ? v : -1;

function randHex(n) {
  const b = new Uint8Array(Math.ceil(n / 2));
  crypto.getRandomValues(b);
  return Array.from(b, x => x.toString(16).padStart(2, "0")).join("").slice(0, n);
}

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

  send(ws, obj) {
    try { ws.send(JSON.stringify(obj)); } catch (e) {}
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
    await this.broadcast({type: "peers", proto: PROTO, peers, leader, ts: Date.now()}, closing);
  }

  // ---------- round 存储：{cur, rounds:{<round>:{opened_ts, locked, lock_ts, bets, duels, equip}}} ----------
  async loadRounds() {
    return (await this.state.storage.get("rounds")) || {cur: "", rounds: {}};
  }

  async saveRounds(st) {
    const keys = Object.keys(st.rounds).sort((a, b) => st.rounds[b].opened_ts - st.rounds[a].opened_ts);
    for (const k of keys.slice(KEEP_ROUNDS)) if (k !== st.cur) delete st.rounds[k];
    await this.state.storage.put("rounds", st);
  }

  liveEquip(except) {
    const eq = {};
    for (const p of this.peers(except)) if (p.pid && p.hof) eq[p.pid] = p.hof;
    return eq;
  }

  snapshot(st, extra) {
    const r = st.cur ? st.rounds[st.cur] : null;
    const snap = {type: "bet_snapshot", round: st.cur || "", locked: !!(r && r.locked), lock_ts: r ? r.lock_ts : 0,
                  bets: r ? r.bets : {}, duels: r ? r.duels : {},
                  equip: r && r.locked ? r.equip : this.liveEquip(), ts: Date.now()};
    return Object.assign(snap, extra || {});
  }

  newRound(st, id, now) {
    st.cur = id;
    st.rounds[id] = {opened_ts: now, locked: false, lock_ts: 0, bets: {}, duels: {}, equip: {}};
  }

  // ---------- 名人堂占有记录：holds[day] = [{title,pid,round,stake}]，同一 title 取 round 最大 ----------
  async mergeHolds(day, list) {
    const all = (await this.state.storage.get("holds")) || {};
    const cur = all[day] || [];
    for (const h of list) {
      const i = cur.findIndex(x => x.title === h.title);
      if (i < 0) cur.push(h);
      else if (BigInt(h.round) > BigInt(cur[i].round)) cur[i] = h;
    }
    all[day] = cur.slice(0, HOLDS_MAX);
    for (const k of Object.keys(all).sort().reverse().slice(KEEP_DAYS)) delete all[k];
    await this.state.storage.put("holds", all);
  }

  async webSocketMessage(ws, msg) {
    if (typeof msg !== "string" || msg.length > MAX_MSG) return;
    let d;
    try { d = JSON.parse(msg); } catch (e) { return; }
    if (!d || typeof d !== "object") return;
    const now = Date.now();
    if (d.type === "hello") {
      const pid = PID_RE.test(String(d.pid || "")) ? String(d.pid) : "";
      if (pid && this.peers(ws).some(p => p.pid === pid)) {     // 同一个 pid 已在房间里（m10）
        this.send(ws, {type: "hello_err", reason: "dup_pid"});
        try { ws.close(4009, "dup_pid"); } catch (e) {}
        return;
      }
      const proto = Number.isInteger(d.proto) ? Math.max(0, Math.min(99, d.proto)) : 0;
      const hof = TITLE_RE.test(String(d.hof || "")) ? String(d.hof) : "";
      ws.serializeAttachment({id: s64(d.id), name: s64(d.name), setup: s64(d.setup), player: s64(d.player),
        version: s64(d.version), pid, tag: s64(d.tag), level: Number.isInteger(d.level) ? Math.max(0, Math.min(1e6, d.level)) : 0,
        proto, hof, wh: WH_RE.test(String(d.wh || "")) ? String(d.wh) : ""});
      await this.sendPeers();
      const st = await this.loadRounds();
      if (st.cur) this.send(ws, this.snapshot(st));                       // 新连接：单独发一次当前快照
      const holds = (await this.state.storage.get("holds")) || {};
      for (const day of Object.keys(holds).sort()) this.send(ws, {type: "hof_sync", day, holds: holds[day], from: ""});
      return;
    }
    const me = ws.deserializeAttachment() || {};
    if (!me.id) return;
    if (d.type === "leader") {
      const id = s64(d.id);
      if (!this.peers().some(p => p.id === id)) return;
      await this.state.storage.put("leader", id);
      await this.broadcast({type: "leader", id, by: me.id, ts: now});
      return;
    }
    if (d.type === "play" || d.type === "stop") {
      const leader = await this.state.storage.get("leader");
      if (leader !== me.id) return;                          // 只有领队能指挥放歌
      d.from = me.id;
      d.ts = now;
      await this.broadcast(d, ws);
      return;
    }
    if (d.type === "hof_equip") {
      const hof = TITLE_RE.test(String(d.hof || "")) ? String(d.hof) : "";
      ws.serializeAttachment(Object.assign({}, me, {hof}));
      await this.sendPeers();
      const st = await this.loadRounds();
      if (st.cur && !st.rounds[st.cur].locked) await this.broadcast(this.snapshot(st));   // 未锁时 equip 是实时的
      return;
    }
    if (!me.pid) return;                                     // 以下全部要求 proto 2 的 pid
    if (FORWARD.includes(d.type)) {
      d.from = me.pid;
      await this.broadcast(d, ws);
      return;
    }
    if (d.type === "round_open") {
      const st = await this.loadRounds();
      const hint = String(d.hint || ""), prev = String(d.prev || "");
      const r = st.cur ? st.rounds[st.cur] : null;
      const open = !st.cur || !r || st.cur === prev || (r.locked && now - r.lock_ts > LOCK_STALE_MS)
        || (!r.locked && now - r.opened_ts > OPEN_STALE_MS);
      if (open) {
        let id = GAME_RE.test(hint) ? hint : "cs-" + randHex(12);
        // B1（gate P6 条件 1 ②）：hint 等于 prev / cur 或已在 rounds 里 → 一律换 cs-（不复用、不覆盖旧 round）
        if (id === prev || id === st.cur || st.rounds[id]) id = "cs-" + randHex(12);
        this.newRound(st, id, now);
        await this.saveRounds(st);
        await this.broadcast(this.snapshot(st));
      } else {
        this.send(ws, this.snapshot(st));
      }
      return;
    }
    if (d.type === "bet" || d.type === "duel") {
      const round = String(d.round || "");
      const amount = amountOf(d.amount);
      if (!ROUND_RE.test(round) || amount < 0) return;
      let key;
      if (d.type === "bet") {
        if (!MARKETS.includes(d.market)) return;
        key = d.market;
      } else {
        if (!TITLE_RE.test(String(d.title || ""))) return;
        key = String(d.title);
      }
      const st = await this.loadRounds();
      const r = st.rounds[round];
      if (amount === 0) {                                    // 取消路径：只删自己的记录，永远不切换 cur（B1）
        if (!r || r.locked) return;
        let hit = false;
        if (d.type === "bet") {
          const b = r.bets[me.pid];
          if (b && b[key]) { delete b[key]; hit = true; }
          if (b && !MARKETS.some(m => b[m])) delete r.bets[me.pid];
        } else if (r.duels[key] && r.duels[key][me.pid]) {
          delete r.duels[key][me.pid];
          if (!Object.keys(r.duels[key]).length) delete r.duels[key];
          hit = true;
        }
        if (!hit) return;
        await this.saveRounds(st);
        if (round === st.cur) await this.broadcast(this.snapshot(st));
        return;
      }
      if (round !== st.cur) { this.send(ws, {type: "bet_err", reason: "round", cur: st.cur || ""}); return; }
      if (r.locked) { this.send(ws, {type: "bet_err", reason: "locked", cur: st.cur}); return; }
      if (d.type === "bet") {
        const b = r.bets[me.pid] || {name: me.name, dmg: 0, tank: 0, both: 0, ts: 0};
        if (amount < (b[key] || 0)) return;                  // 只增不减
        b[key] = amount; b.name = me.name; b.ts = now;
        r.bets[me.pid] = b;
      } else {
        const t = r.duels[key] || {};
        const old = t[me.pid];
        if (old && amount < old.amount) return;
        t[me.pid] = {name: me.name, amount, rematch: !!d.rematch || !!(old && old.rematch), ts: now};
        r.duels[key] = t;
      }
      await this.saveRounds(st);
      await this.broadcast(this.snapshot(st));             // 含发送者
      return;
    }
    if (d.type === "lock") {
      const st = await this.loadRounds();
      const r = st.cur ? st.rounds[st.cur] : null;
      if (!r || String(d.round || "") !== st.cur || r.locked) return;
      r.locked = true; r.lock_ts = now; r.equip = this.liveEquip();        // 锁定那一刻冻结 equip
      await this.saveRounds(st);
      await this.broadcast(this.snapshot(st));
      return;
    }
    if (d.type === "bet_rebind") {
      const st = await this.loadRounds();
      const old = String(d.old || ""), nw = String(d.new || "");
      const r = st.rounds[old];
      if (st.cur !== old || !old.startsWith("cs-") || !GAME_RE.test(nw) || !r || r.locked) return;
      delete st.rounds[old];
      st.rounds[nw] = r;
      st.cur = nw;
      await this.saveRounds(st);
      await this.broadcast(this.snapshot(st, {rebind: old}));
      return;
    }
    if (d.type === "hof_sync") {
      const day = String(d.day || "");
      if (!DAY_RE.test(day) || !Array.isArray(d.holds)) return;
      const holds = d.holds.slice(0, HOLDS_MAX)
        .filter(h => h && TITLE_RE.test(String(h.title || "")) && PID_RE.test(String(h.pid || ""))
          && GAME_RE.test(String(h.round)) && Number(h.round) <= Number.MAX_SAFE_INTEGER && Number.isInteger(h.stake) && h.stake >= 0 && h.stake <= AMOUNT_MAX)
        .map(h => ({title: String(h.title), pid: String(h.pid), round: Number(h.round), stake: h.stake}));
      if (!holds.length) return;
      await this.mergeHolds(day, holds);
      await this.broadcast({type: "hof_sync", day, holds, from: me.pid}, ws);
      return;
    }
  }

  async webSocketClose(ws) { await this.sendPeers(ws); }
  async webSocketError(ws) { await this.sendPeers(ws); }
}
