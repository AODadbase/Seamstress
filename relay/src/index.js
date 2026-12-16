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
      return new Response(JSON.stringify({app: "seamstress-relay", ok: true, proto: PROTO, discord: !!env.DISCORD,
                                       discord_v: env.DISCORD ? DISCORD_V : 0}),
        {headers: {"content-type": "application/json"}});
    }
    if (url.pathname.startsWith("/discord/")) return discordRoute(req, env, url);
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


// =====================================================================================================
// Discord 机器人（2.0.3 WS3）
// - POST /discord/post：软件带着机器人 token（Authorization: Bot …）把一局战报交过来；这里用 token 向 Discord 查
//   本应用的 id 与 public key（GET /applications/@me，顺便核对设置里填的），把每位玩家的六维图 / 详情文字存进
//   DiscordStore（每局一个 Durable Object，TTL 到期自动清空），再替软件把主消息发到频道（按钮的 custom_id 带本局随机钥匙）。
//   token 只用在这一次请求里，不保存。
// - POST /discord/interactions：Discord 的交互端点（Developer Portal 里填）。先校验 Ed25519 签名（不对 → 401），
//   PING → PONG；按钮 → 只给点击者看的（ephemeral）六维图 / 详情；详情里"展开全部 / 收起"原地更新这条消息。
// - GET /discord/img/<钥匙>/<i>.png：八维图图片（ephemeral 消息里的图片地址）；/<钥匙>/<名>.png：整局图
//   （R210：评分排名图 rank、全队评分曲线 curve，主消息媒体画廊的地址，软件写成 `{IMG}/rank.png`，这里换成真实地址）。
// - R210 按钮：`t` = 全场评分排名（10 人）、`a` = 本局成就（成就收在最后的按钮里）；文字随 /discord/post 一起存。
// - R210 rework（discord_v 3）：主消息只有核心（排名图 + 每人一句 + 领先曲线），其余都在交互后面：
//   下拉框 `ss|钥匙|0|s`（值 = 玩家序号）→ 这名玩家的详情（带"展开全部"和"八维图"按钮）；
//   `m` = 八维对比表（整局图 matrix）、`x` = 押注 · 单挑（文字 extra）。
// - R210 round 2（仍是 discord_v 3，ui-spec v6）：POST /discord/edit = 短评晚到时把原消息里的整卡换成带短评的（见 editReport）。
// - R210 round 2（仍是 discord_v 3，ui-spec v5）：主消息 = 整卡一张图（card）；下拉框 → 这名玩家的雷达卡（图）+ 逐维文字 +
//   "展开小维度 / 收起"；`m` = 维度对比图 + 两行"各维最高"（mtext）。**去重**：包里带 `match_id` 时，同一局、同一个频道
//   只发第一条（开黑时几个人都开着软件 → 先到的那条生效，后到的回 {ok, dup}，不再发）；记 1 天。
// - R210 round 3（discord_v 4，ui-spec v6.2）：每位玩家多存维度明细图（`players[].pages`，≤ 3 页，图片名 `<i>p<n>`）和
//   选中这个人时的整条回执（`players[].reply`：软件排好的组件数组，这里只把 {IMG} 换成图片地址后原样发）；
//   没有 reply 的包（旧软件）→ 仍是"雷达卡 + 逐维文字 + 展开小维度"。按钮 `v` = 每人走势（整局图 trends）。
//   **/discord/edit 先核对调用者**：首发时记下应用 id；编辑请求的 token 必须属于同一个应用（向 Discord 查），
//   不一致 / 没记下 → 403，存的数据一个字节都不动。
// 存的只有：显示名、英雄名、本局数字和图片；没有 puuid、token、Webhook。
// =====================================================================================================
const DISCORD_API = "https://discord.com/api/v10";
const DISCORD_V = 4;                          // /ping 的 discord_v：2 = 整局图 / 全场排名 / 成就按钮（R210）；3 = 下拉框 / 八维对比 / 押注（rework）；4 = 维度明细 / 每人走势 / 编辑核对调用者（round 3）
const PAGES_MAX = 3;                          // 每人的维度明细图页数上限（峡谷 2 页）
const REPLY_MAX = 24000;                      // 每人回执（组件 JSON）字符上限
const IMAGES_MAX = 6;                         // 整局图个数上限（card / cardcm / curve / trends / matrix）
const IMG_SLOT = "(\\d{1,2}(?:p[1-3])?|[a-z]{1,8})";
const IMG_NAME_RE = /^[a-z]{1,8}$/;
const MATCH_ID_RE = /^[\w-]{1,40}$/;
const PLAYERS_MAX = 25;                       // 下拉框上限（斗魂 = 全场 16–18 人）
const DEDUP_HOURS = 24;
const KEY_RE = /^[0-9a-f]{24}$/;
const SNOWFLAKE_RE = /^\d{15,21}$/;
const HEX64_RE = /^[0-9a-f]{64}$/;
const TTL_DAYS_MAX = 30;
const TTL_DAYS_DEFAULT = 14;
const IMG_CHUNK = 96 * 1024;                  // Durable Object 单个值上限 128 KiB：图片切块存
const POST_MAX = 8 * 1024 * 1024;
const F_EPHEMERAL = 1 << 6;
const F_V2 = 1 << 15;                         // IS_COMPONENTS_V2

const jres = (obj, status = 200) => new Response(JSON.stringify(obj), {status, headers: {"content-type": "application/json"}});

function hexBytes(hex) {
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(hex.substr(i * 2, 2), 16);
  return out;
}

function b64Bytes(b64) {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export async function verifyDiscord(publicKeyHex, signatureHex, timestamp, body) {
  // Ed25519：签名 = sign(timestamp + 原始 body)。任何一项格式不对都算失败。
  if (!HEX64_RE.test(String(publicKeyHex || "")) || !/^[0-9a-f]{128}$/.test(String(signatureHex || "")) || !timestamp) return false;
  const data = new TextEncoder().encode(String(timestamp) + body);
  for (const alg of [{name: "Ed25519"}, {name: "NODE-ED25519", namedCurve: "NODE-ED25519"}]) {
    try {
      const key = await crypto.subtle.importKey("raw", hexBytes(publicKeyHex), alg, false, ["verify"]);
      return await crypto.subtle.verify(alg.name === "Ed25519" ? {name: "Ed25519"} : alg, key, hexBytes(signatureHex), data);
    } catch (e) { /* 换下一个算法名（旧运行时叫 NODE-ED25519） */ }
  }
  return false;
}

function storeStub(env, name) {
  return env.DISCORD.get(env.DISCORD.idFromName(name));
}

async function storeCall(env, name, path, body) {
  const r = await storeStub(env, name).fetch(new Request("https://store" + path, body === undefined ? {} : {
    method: "POST", body: JSON.stringify(body), headers: {"content-type": "application/json"}}));
  return r;
}

async function discordRoute(req, env, url) {
  if (!env.DISCORD) return jres({error: "discord_not_enabled"}, 501);
  const p = url.pathname;
  if (p === "/discord/interactions" && req.method === "POST") return interactions(req, env, url);
  if (p === "/discord/post" && req.method === "POST") return postReport(req, env, url);
  if (p === "/discord/edit" && req.method === "POST") return editReport(req, env, url);
  const m = p.match(new RegExp("^/discord/img/([0-9a-f]{24})/" + IMG_SLOT + "\\.png$"));
  if (m && req.method === "GET") {
    const r = await storeCall(env, "g:" + m[1], "/img/" + m[2]);
    if (!r.ok) return new Response("not found", {status: 404});
    return new Response(r.body, {headers: {"content-type": "image/png", "cache-control": "public, max-age=86400"}});
  }
  return new Response("not found", {status: 404});
}

async function postReport(req, env, url) {
  const auth = req.headers.get("Authorization") || "";
  if (!/^Bot [\w.-]{20,200}$/.test(auth)) return jres({error: "bad_token"}, 401);
  const raw = await req.text();
  if (raw.length > POST_MAX) return jres({error: "too_large"}, 413);
  let d;
  try { d = JSON.parse(raw); } catch (e) { return jres({error: "bad_json"}, 400); }
  const channel = String(d.channel_id || "");
  if (!SNOWFLAKE_RE.test(channel)) return jres({error: "bad_channel"}, 400);
  if (!d.message || typeof d.message !== "object" || !Array.isArray(d.players) || d.players.length > PLAYERS_MAX) return jres({error: "bad_payload"}, 400);
  // 1) 用 token 问 Discord：这是哪个应用、公钥是什么（设置里填了就核对）
  let app;
  try {
    const r = await fetch(DISCORD_API + "/applications/@me", {headers: {Authorization: auth}});
    if (r.status === 401 || r.status === 403) return jres({error: "bad_token"}, 401);
    if (!r.ok) return jres({error: "discord", status: r.status}, 502);
    app = await r.json();
  } catch (e) { return jres({error: "discord_unreachable"}, 502); }
  const appId = String(app.id || ""), verifyKey = String(app.verify_key || "").toLowerCase();
  if (d.app_id && String(d.app_id) !== appId) return jres({error: "app_id_mismatch", app_id: appId}, 400);
  if (d.public_key && String(d.public_key).toLowerCase() !== verifyKey) return jres({error: "public_key_mismatch"}, 400);
  if (!SNOWFLAKE_RE.test(appId) || !HEX64_RE.test(verifyKey)) return jres({error: "discord", status: 0}, 502);
  await storeCall(env, "apps", "/app", {id: appId, key: verifyKey});
  // 2) 去重：同一局（match_id）在同一个频道只发第一条。认领是一个 Durable Object 里的单线程操作，先到先得。
  const matchId = MATCH_ID_RE.test(String(d.match_id || "")) ? String(d.match_id) : "";
  const claimName = matchId ? `dd:${channel}:${matchId}` : "";
  if (claimName) {
    const c = await storeCall(env, claimName, "/claim", {hours: DEDUP_HOURS});
    if (c.status === 409) return jres({ok: true, dup: true});
  }
  const unclaim = async () => { if (claimName) await storeCall(env, claimName, "/drop", {}); };
  // 3) 存本局：每位玩家的名字、详情文字（收起 / 展开）、雷达卡
  const key = randHex(24);
  const ttl = Math.max(1, Math.min(TTL_DAYS_MAX, Number(d.ttl_days) || TTL_DAYS_DEFAULT));
  const replyOf = pl => {                       // 软件排好的回执：必须是 1–40 个组件的数组，否则当没有（走旧的文字详情）
    if (!Array.isArray(pl.reply) || !pl.reply.length || pl.reply.length > 40) return "";
    const s = JSON.stringify(pl.reply);
    return s.length <= REPLY_MAX ? s : "";
  };
  const players = d.players.map(pl => ({name: String(pl.name || "").slice(0, 64), short: String(pl.short || "").slice(0, 3900),
                                        full: String(pl.full || "").slice(0, 3900), png: typeof pl.png === "string" ? pl.png : "",
                                        pages: (Array.isArray(pl.pages) ? pl.pages : []).filter(b => typeof b === "string" && b).slice(0, PAGES_MAX),
                                        reply: replyOf(pl)}));
  const labels = {};
  for (const k of ["radar_title", "radar", "expand", "collapse", "expired", "no_image", "matrix_title"]) labels[k] = String((d.labels || {})[k] || "").slice(0, 80);
  const images = {};
  for (const [n, b] of Object.entries(d.images && typeof d.images === "object" ? d.images : {}).slice(0, IMAGES_MAX)) {
    if (IMG_NAME_RE.test(n) && typeof b === "string") images[n] = b;
  }
  const put = await storeCall(env, "g:" + key, "/put", {ttl_days: ttl, labels, players, images, app: appId,
                                                         board: String(d.board || "").slice(0, 3900), ach: String(d.ach || "").slice(0, 3900),
                                                         extra: String(d.extra || "").slice(0, 3900),
                                                         mtext: String(d.mtext || "").slice(0, 900)});
  if (!put.ok) { await unclaim(); return jres({error: "store_failed"}, 500); }
  // 4) 发主消息（按钮 custom_id 里的 {K} 换成本局钥匙；整局图地址 {IMG} 换成本中转的图片地址）
  const body = JSON.stringify(d.message).split("{K}").join(key).split("{IMG}").join(`${url.origin}/discord/img/${key}`);
  let r;
  try {
    r = await fetch(DISCORD_API + "/channels/" + channel + "/messages",
                    {method: "POST", headers: {Authorization: auth, "content-type": "application/json"}, body});
  } catch (e) { await unclaim(); await storeCall(env, "g:" + key, "/drop", {}); return jres({error: "discord_unreachable"}, 502); }
  if (!r.ok) {
    await unclaim();
    await storeCall(env, "g:" + key, "/drop", {});
    let detail = "";
    try { detail = JSON.stringify(await r.json()).slice(0, 300); } catch (e) {}
    return jres({error: "discord", status: r.status, detail}, r.status === 403 || r.status === 404 ? r.status : 502);
  }
  const msg = await r.json().catch(() => ({}));
  if (SNOWFLAKE_RE.test(String(msg.id || ""))) await storeCall(env, "g:" + key, "/msg", {channel, id: String(msg.id)});
  return jres({ok: true, key, message_id: String(msg.id || ""), app_id: appId, edit: true});
}

// POST /discord/edit（ui-spec v6 §2.6）：每人短评在首发之后才到 → 软件重新画整卡，把原消息里的图换掉，只做一次。
// 请求 {key, channel_id, message_id, message, card: <base64 png>, players: [{short, full}]}；key / 频道 / 消息 id 必须和首发时
// 存下的一致。新图存成 cardcm（换了地址 Discord 才会重新取图），PATCH 原消息：完整组件树（custom_id 里的 {K} 仍是同一把钥匙）、
// IS_COMPONENTS_V2、**allowed_mentions 一律 {parse: []}**（编辑也不产生提及）；429 按 retry_after 重试一次。成功后删旧图 card。
async function editReport(req, env, url) {
  const auth = req.headers.get("Authorization") || "";
  if (!/^Bot [\w.-]{20,200}$/.test(auth)) return jres({error: "bad_token"}, 401);
  const raw = await req.text();
  if (raw.length > POST_MAX) return jres({error: "too_large"}, 413);
  let d;
  try { d = JSON.parse(raw); } catch (e) { return jres({error: "bad_json"}, 400); }
  const key = String(d.key || ""), channel = String(d.channel_id || ""), mid = String(d.message_id || "");
  if (!/^[0-9a-f]{24}$/.test(key) || !SNOWFLAKE_RE.test(channel) || !SNOWFLAKE_RE.test(mid)) return jres({error: "bad_payload"}, 400);
  if (!d.message || typeof d.message !== "object" || !Array.isArray(d.message.components) || typeof d.card !== "string" || !d.card) {
    return jres({error: "bad_payload"}, 400);
  }
  const players = Array.isArray(d.players) ? d.players.slice(0, PLAYERS_MAX).map(pl => (
    {short: String((pl || {}).short || "").slice(0, 3900), full: String((pl || {}).full || "").slice(0, 3900)})) : [];
  // 先核对调用者，再动存的数据：这条战报是谁的机器人发的（首发时记下的应用 id），编辑请求的 token 就必须是谁的。
  const cur = await storeCall(env, "g:" + key, "/meta");
  if (!cur.ok) return jres({error: "expired"}, 404);
  const owner = String((await cur.json().catch(() => ({}))).app || "");
  if (!SNOWFLAKE_RE.test(owner)) return jres({error: "forbidden"}, 403);
  let caller = "";
  try {
    const a = await fetch(DISCORD_API + "/applications/@me", {headers: {Authorization: auth}});
    if (a.status === 401 || a.status === 403) return jres({error: "bad_token"}, 401);
    if (!a.ok) return jres({error: "discord", status: a.status}, 502);
    caller = String((await a.json().catch(() => ({}))).id || "");
  } catch (e) { return jres({error: "discord_unreachable"}, 502); }
  if (caller !== owner) return jres({error: "forbidden"}, 403);
  const st = await storeCall(env, "g:" + key, "/edit", {channel, id: mid, card: d.card, players});
  if (!st.ok) return jres({error: st.status === 404 ? "expired" : st.status === 409 ? "already_edited" : "bad_payload"}, st.status);
  const undo = () => storeCall(env, "g:" + key, "/unedit", {});
  const body = JSON.stringify({flags: F_V2, components: d.message.components, allowed_mentions: {parse: []}})
    .split("{K}").join(key).split("{IMG}").join(`${url.origin}/discord/img/${key}`);
  let r;
  try {
    for (let attempt = 0; attempt < 2; attempt++) {
      r = await fetch(`${DISCORD_API}/channels/${channel}/messages/${mid}`,
                      {method: "PATCH", headers: {Authorization: auth, "content-type": "application/json"}, body});
      if (r.status !== 429 || attempt) break;
      const j = await r.json().catch(() => ({}));
      await new Promise(res => setTimeout(res, Math.min(10000, Math.max(100, (Number(j.retry_after) || 1) * 1000))));
    }
  } catch (e) { await undo(); return jres({error: "discord_unreachable"}, 502); }
  if (!r.ok) { await undo(); return jres({error: "discord", status: r.status}, r.status === 403 || r.status === 404 ? r.status : 502); }
  await storeCall(env, "g:" + key, "/dropimg", {name: "card"});
  return jres({ok: true});
}

function ephemeral(components, update) {
  return jres({type: update ? 7 : 4, data: {flags: update ? F_V2 : (F_EPHEMERAL | F_V2), components}});
}

function textBox(text, buttons) {
  const out = [{type: 17, components: [{type: 10, content: text || "—"}]}];
  if (buttons && buttons.length) out.push({type: 1, components: buttons});
  return out;
}

async function interactions(req, env, url) {
  const raw = await req.text();
  const sig = req.headers.get("X-Signature-Ed25519") || "", ts = req.headers.get("X-Signature-Timestamp") || "";
  let d = null;
  try { d = JSON.parse(raw); } catch (e) { d = null; }
  let key = String(env.DISCORD_PUBLIC_KEY || "").toLowerCase();
  if (!key && d && SNOWFLAKE_RE.test(String(d.application_id || ""))) {
    const r = await storeCall(env, "apps", "/app/" + d.application_id);
    if (r.ok) key = String((await r.json()).key || "");
  }
  if (!key || !(await verifyDiscord(key, sig, ts, raw))) return new Response("invalid request signature", {status: 401});
  if (!d || typeof d !== "object") return jres({error: "bad_json"}, 400);
  if (d.type === 1) return jres({type: 1});                                       // PING → PONG
  if (d.type !== 3) return jres({type: 4, data: {flags: F_EPHEMERAL, content: "—"}});
  const cid = String((d.data || {}).custom_id || "");
  const m = cid.match(/^ss\|([0-9a-f]{24})\|(\d{1,2})\|([rdfctamxsv])$/);
  const expired = "This report has expired. · 这条战报的数据已过期。";
  if (!m) return ephemeral(textBox(expired));
  const r = await storeCall(env, "g:" + m[1], "/meta");
  if (!r.ok) return ephemeral(textBox(expired), m[3] === "f" || m[3] === "c");
  const meta = await r.json();
  const L = meta.labels || {};
  if (m[3] === "t") return ephemeral(textBox(meta.board || L.expired || expired));        // 全场评分排名（10 人）
  if (m[3] === "a") return ephemeral(textBox(meta.ach || L.expired || expired));          // 本局成就（收在最后）
  if (m[3] === "x") return ephemeral(textBox(meta.extra || L.expired || expired));        // 押注 · 单挑
  if (m[3] === "m") {                                                                     // 八维对比表（整局图 matrix）
    if (!(meta.imgs || {}).matrix) return ephemeral(textBox(meta.mtext || L.no_image || expired));
    const box = [{type: 12, items: [{media: {url: `${url.origin}/discord/img/${m[1]}/matrix.png`}}]}];
    if (meta.mtext) box.push({type: 10, content: meta.mtext});
    return ephemeral([{type: 17, components: box}]);
  }
  if (m[3] === "v") {                                                                     // 每人走势（竖版设置下从主消息挪到按钮后面）
    if (!(meta.imgs || {}).trends) return ephemeral(textBox(L.no_image || expired));
    return ephemeral([{type: 12, items: [{media: {url: `${url.origin}/discord/img/${m[1]}/trends.png`}}]}]);
  }
  let i = Number(m[2]);
  if (m[3] === "s") {                                                                     // 下拉框：值 = 玩家序号
    const v = String((((d.data || {}).values) || [])[0] || "");
    if (!/^\d{1,2}$/.test(v)) return ephemeral(textBox(L.expired || expired));
    i = Number(v);
  }
  const pl = (meta.players || [])[i];
  if (!pl) return ephemeral(textBox(L.expired || expired));
  if ((m[3] === "s" || m[3] === "d") && pl.reply) {                                       // v4：软件排好的整条回执（雷达卡 → 维度明细图 → 称号）
    const rr = await storeCall(env, "g:" + m[1], "/reply/" + i);
    let comps = null;
    if (rr.ok) {
      try { comps = JSON.parse((await rr.text()).split("{IMG}").join(`${url.origin}/discord/img/${m[1]}`).split("{K}").join(m[1])); } catch (e) { comps = null; }
    }
    if (Array.isArray(comps) && comps.length) return ephemeral(comps);
  }
  const btn = (label, op) => ({type: 2, style: 2, label: label || op, custom_id: `ss|${m[1]}|${i}|${op}`});
  if (m[3] === "r") {
    if (!pl.img) return ephemeral(textBox(`### ${L.radar_title || ""} · ${pl.name}\n${L.no_image || ""}`));
    const img = `${url.origin}/discord/img/${m[1]}/${i}.png`;
    return ephemeral([{type: 17, components: [{type: 10, content: `### ${L.radar_title || ""} · ${pl.name}`},
                                              {type: 12, items: [{media: {url: img}}]}]}]);
  }
  // 详情：雷达卡（有图时）在上，逐维文字在下，最后一行"展开小维度 / 收起"（原地更新这条消息）
  const card = (text, label, op) => {
    const box = [];
    if (pl.img) box.push({type: 12, items: [{media: {url: `${url.origin}/discord/img/${m[1]}/${i}.png`}}]});
    box.push({type: 10, content: text || "—"});
    const out = [{type: 17, components: box}];
    if (pl.full && pl.full !== pl.short) out.push({type: 1, components: [btn(label, op)]});
    return out;
  };
  if (m[3] === "d" || m[3] === "s") return ephemeral(card(pl.short, L.expand, "f"));
  if (m[3] === "f") return ephemeral(card(pl.full, L.collapse, "c"), true);
  return ephemeral(card(pl.short, L.expand, "f"), true);                      // "c" 收起
}

export class DiscordStore {
  constructor(state, env) {
    this.state = state;
  }

  async fetch(req) {
    const url = new URL(req.url), p = url.pathname, st = this.state.storage;
    const body = req.method === "POST" ? await req.json().catch(() => ({})) : null;
    if (p === "/app" && body) {                        // "apps" 实例：应用 id → 公钥
      if (!SNOWFLAKE_RE.test(String(body.id || "")) || !HEX64_RE.test(String(body.key || ""))) return jres({error: "bad"}, 400);
      await st.put("app:" + body.id, body.key);
      return jres({ok: true});
    }
    let m = p.match(/^\/app\/(\d{15,21})$/);
    if (m) {
      const k = await st.get("app:" + m[1]);
      return k ? jres({key: k}) : jres({error: "unknown"}, 404);
    }
    if (p === "/put" && body) {
      const players = Array.isArray(body.players) ? body.players : [];
      const meta = {labels: body.labels || {}, players: [], imgs: {}, board: String(body.board || ""), ach: String(body.ach || ""),
                    extra: String(body.extra || ""), mtext: String(body.mtext || ""), app: String(body.app || "")};
      const putImg = async (slot, b64) => {
        let bytes, n = 0;
        try { bytes = b64Bytes(b64); } catch (e) { bytes = new Uint8Array(0); }
        for (let off = 0; off < bytes.length; off += IMG_CHUNK, n++) await st.put(`img:${slot}:${n}`, bytes.slice(off, off + IMG_CHUNK));
        return n;
      };
      for (let i = 0; i < players.length; i++) {
        const n = players[i].png ? await putImg(String(i), players[i].png) : 0;
        const pg = [];                                 // 维度明细图：每页切块数；回执单独一个键（meta 单值上限 128 KiB）
        for (const [j, b64] of (Array.isArray(players[i].pages) ? players[i].pages : []).slice(0, PAGES_MAX).entries()) pg.push(await putImg(`${i}p${j + 1}`, b64));
        const reply = typeof players[i].reply === "string" && players[i].reply.length <= REPLY_MAX ? players[i].reply : "";
        if (reply) await st.put(`reply:${i}`, reply);
        meta.players.push({name: players[i].name, short: players[i].short, full: players[i].full, img: n, pg, reply: reply ? 1 : 0});
      }
      for (const [name, b64] of Object.entries(body.images || {})) {
        if (IMG_NAME_RE.test(name) && typeof b64 === "string") meta.imgs[name] = await putImg(name, b64);
      }
      await st.put("meta", meta);
      await st.setAlarm(Date.now() + (Number(body.ttl_days) || TTL_DAYS_DEFAULT) * 86400000);
      return jres({ok: true});
    }
    if (p === "/msg" && body) {                        // 首发成功后记下消息位置（编辑时核对）
      const meta = await st.get("meta");
      if (!meta) return jres({error: "expired"}, 404);
      meta.msg = {channel: String(body.channel || ""), id: String(body.id || "")};
      await st.put("meta", meta);
      return jres({ok: true});
    }
    if (p === "/edit" && body) {                       // 短评晚到：存新整卡 cardcm、更新每人文字；一局只编辑一次
      const meta = await st.get("meta");
      if (!meta) return jres({error: "expired"}, 404);
      if (!meta.msg || meta.msg.channel !== String(body.channel || "") || meta.msg.id !== String(body.id || "")) return jres({error: "mismatch"}, 403);
      if (meta.edited) return jres({error: "edited"}, 409);
      let bytes;
      try { bytes = b64Bytes(String(body.card || "")); } catch (e) { return jres({error: "bad"}, 400); }
      if (!bytes.length) return jres({error: "bad"}, 400);
      let n = 0;
      for (let off = 0; off < bytes.length; off += IMG_CHUNK, n++) await st.put(`img:cardcm:${n}`, bytes.slice(off, off + IMG_CHUNK));
      meta.imgs = meta.imgs || {};
      meta.imgs.cardcm = n;
      meta.prev = meta.players.map(pl => ({short: pl.short, full: pl.full}));
      (Array.isArray(body.players) ? body.players : []).forEach((pl, i) => {
        if (meta.players[i]) { meta.players[i].short = String(pl.short || meta.players[i].short); meta.players[i].full = String(pl.full || meta.players[i].full); }
      });
      meta.edited = true;
      await st.put("meta", meta);
      return jres({ok: true});
    }
    if (p === "/unedit") {                             // PATCH 没成功：撤回（之后还可以再试）
      const meta = await st.get("meta");
      if (!meta) return jres({error: "expired"}, 404);
      for (let n = 0; n < ((meta.imgs || {}).cardcm || 0); n++) await st.delete(`img:cardcm:${n}`);
      if (meta.imgs) delete meta.imgs.cardcm;
      (meta.prev || []).forEach((pl, i) => { if (meta.players[i]) { meta.players[i].short = pl.short; meta.players[i].full = pl.full; } });
      delete meta.prev;
      meta.edited = false;
      await st.put("meta", meta);
      return jres({ok: true});
    }
    if (p === "/dropimg" && body) {                    // 编辑成功：删掉旧图
      const meta = await st.get("meta");
      const name = String(body.name || "");
      if (!meta || !IMG_NAME_RE.test(name)) return jres({ok: true});
      for (let n = 0; n < ((meta.imgs || {})[name] || 0); n++) await st.delete(`img:${name}:${n}`);
      if (meta.imgs) delete meta.imgs[name];
      delete meta.prev;
      await st.put("meta", meta);
      return jres({ok: true});
    }
    if (p === "/drop") { await st.deleteAll(); return jres({ok: true}); }
    if (p === "/claim" && body) {                      // 去重实例（dd:频道:对局）：第一次认领成功，之后 409，到期自动清空
      if (await st.get("claimed")) return jres({error: "claimed"}, 409);
      await st.put("claimed", Date.now());
      await st.setAlarm(Date.now() + Math.max(1, Math.min(72, Number(body.hours) || DEDUP_HOURS)) * 3600000);
      return jres({ok: true});
    }
    if (p === "/meta") {
      const meta = await st.get("meta");
      return meta ? jres(meta) : jres({error: "expired"}, 404);
    }
    m = p.match(/^\/reply\/(\d{1,2})$/);
    if (m) {
      const s = await st.get(`reply:${Number(m[1])}`);
      return s ? new Response(s, {headers: {"content-type": "application/json"}}) : new Response("not found", {status: 404});
    }
    m = p.match(new RegExp("^/img/" + IMG_SLOT + "$"));
    if (m) {
      const meta = await st.get("meta");
      const pm = m[1].match(/^(\d{1,2})p([1-3])$/);
      const count = !meta ? 0 : pm ? (((meta.players[Number(pm[1])] || {}).pg || [])[Number(pm[2]) - 1] || 0)
        : /^\d/.test(m[1]) ? ((meta.players[Number(m[1])] || {}).img || 0) : ((meta.imgs || {})[m[1]] || 0);
      if (!count) return new Response("not found", {status: 404});
      const parts = [];
      for (let n = 0; n < count; n++) parts.push(await st.get(`img:${m[1]}:${n}`));
      const len = parts.reduce((a, b) => a + (b ? b.length : 0), 0), out = new Uint8Array(len);
      let off = 0;
      for (const b of parts) if (b) { out.set(b, off); off += b.length; }
      return new Response(out, {headers: {"content-type": "image/png"}});
    }
    return new Response("not found", {status: 404});
  }

  async alarm() {                                      // TTL 到期：整局清空
    await this.state.storage.deleteAll();
  }
}
