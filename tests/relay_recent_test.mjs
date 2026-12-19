// relay/src/index.js 的 /最近对战（/recent）在 node 里跑：参数解析、找人（绑定表只读）、推任务给云端机器人（"cloudjobs" 实例上的
// WebSocket）、离线 / 超时 / 断线收尾、只认一条连接、不碰 storage（PM 条件 3）。假 Durable Object（DiscordStore 真类 + 内存）、假 Discord。
// 给 tests/test_relay_recent.py 用。用法：node tests/relay_recent_test.mjs [index.js 路径]。输出 {"pass":[…], "fail":[[名字, 原因]…]}。
import {fileURLToPath, pathToFileURL} from "node:url";
import path from "node:path";

// 假计时器：任务超时（25 秒）手动触发
let timers = new Map(), tid = 0;
globalThis.setTimeout = (fn, ms) => { tid += 1; timers.set(tid, {fn, ms}); return tid; };
globalThis.clearTimeout = id => { timers.delete(id); };
async function fireTimers() { const all = [...timers.values()]; timers = new Map(); for (const x of all) await x.fn(); }
// node 的 Response 不接受 101：包一层
const NodeResponse = globalThis.Response;
globalThis.Response = class extends NodeResponse {
  constructor(body, init) {
    const up = init && init.status === 101;
    super(body, up ? Object.assign({}, init, {status: 200}) : init);
    if (up) { Object.defineProperty(this, "status", {value: 101}); this.webSocket = init.webSocket; }
  }
};
const mkws = name => ({name, sent: [], closed: null, send(t) { if (this.closed) throw new Error("closed"); this.sent.push(JSON.parse(t)); },
                       close(code) { if (!this.closed) this.closed = code || 1000; }});
let pairN = 0;
globalThis.WebSocketPair = function () { pairN += 1; return {0: mkws("client" + pairN), 1: mkws("server" + pairN)}; };

const SRC = process.argv[2] || path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "relay", "src", "index.js");
const mod = await import(pathToFileURL(path.resolve(SRC)).href);
const worker = mod.default, {DiscordStore} = mod;
const ORIGIN = "https://relay.example.workers.dev";
const OFF_APP = "500000000000000001", OFF_TOKEN = "o".repeat(30) + ".off.tok", OFF_SECRET = "s3cret-s3cret";
const GUILD = "111122223333444455", USER = "700000000000000001", USER2 = "700000000000000002", USER3 = "700000000000000003";
const SECRET = "cloud-secret-123", ITOKEN = "interaction-token-abc";

const hex = b => Array.from(new Uint8Array(b), x => x.toString(16).padStart(2, "0")).join("");
const kp = await crypto.subtle.generateKey({name: "Ed25519"}, true, ["sign", "verify"]);
const PUB = hex(await crypto.subtle.exportKey("raw", kp.publicKey));

let writes;     // 每个实例的 storage 写入次数
function makeNs() {
  const objs = new Map();
  return {
    objs,
    idFromName: n => n,
    get(id) {
      if (!objs.has(id)) {
        const data = new Map(), socks = [];
        const w = () => { writes[id] = (writes[id] || 0) + 1; };
        const state = {data, socks, storage: {
          async get(k) { return data.has(k) ? structuredClone(data.get(k)) : undefined; },
          async put(k, v) { w(); data.set(k, structuredClone(v)); },
          async delete(k) { w(); data.delete(k); },
          async deleteAll() { w(); data.clear(); },
          async setAlarm() { w(); },
        }, getWebSockets: () => socks.filter(s => !s.closed), acceptWebSocket: ws => socks.push(ws)};
        objs.set(id, {state, obj: new DiscordStore(state, {})});
      }
      const o = objs.get(id);
      return {fetch: req => o.obj.fetch(req)};
    },
  };
}

let calls;
globalThis.fetch = async (url, init = {}) => {
  const u = String(url), method = init.method || "GET";
  calls.push({url: u, method, body: init.body});
  if (u.startsWith("https://discord.com/api/v10/webhooks/")) return new Response("{}", {status: 200});
  throw new Error("unexpected fetch " + u);
};

const ENV = (extra = {}) => Object.assign({DISCORD: makeNs(), OFFICIAL_BOT_TOKEN: OFF_TOKEN, OFFICIAL_APP_ID: OFF_APP,
                                           OFFICIAL_CLIENT_SECRET: OFF_SECRET, RIOT_API_KEY: "RGAPI-x", CLOUD_SECRET: SECRET,
                                           DISCORD_PUBLIC_KEY: PUB}, extra);
async function interact(env, body) {
  const raw = JSON.stringify(body), ts = String(Math.floor(Date.now() / 1000));
  const sig = hex(await crypto.subtle.sign({name: "Ed25519"}, kp.privateKey, new TextEncoder().encode(ts + raw)));
  return worker.fetch(new Request(ORIGIN + "/discord/interactions", {method: "POST", body: raw,
    headers: {"X-Signature-Ed25519": sig, "X-Signature-Timestamp": ts, "content-type": "application/json"}}), env);
}
const TYPES = {mode: 3, player: 6, riot_id: 3, public: 5, count: 4, with_me: 5};
const recent = (opts = {}, user = USER, locale = "zh-CN", name = "最近对战") => ({type: 2, application_id: OFF_APP, guild_id: GUILD, locale,
  token: ITOKEN, member: {user: {id: user}}, data: {name, options: Object.entries(opts).map(([n, v]) => ({name: n, type: TYPES[n], value: v}))}});
async function connect(env, auth = "Bearer " + SECRET) {
  return worker.fetch(new Request(ORIGIN + "/cloud/jobs", {headers: {Authorization: auth, Upgrade: "websocket"}}), env);
}
const jobsObj = env => env.DISCORD.objs.get("cloudjobs");
const server = env => jobsObj(env).state.getWebSockets()[0];
async function link(env, user, rec) {
  const stub = env.DISCORD.get("lk:" + GUILD);
  await stub.fetch(new Request("https://store/ulinks", {method: "POST", body: JSON.stringify({user, rec})}));
}

const pass = [], fail = [];
async function t(name, fn) {
  calls = []; writes = {}; timers = new Map();
  try { await fn(); pass.push(name); } catch (e) { fail.push([name, String(e && e.stack || e)]); }
}
function ok(c, m) { if (!c) throw new Error(m || "assert"); }

await t("jobs_socket_needs_the_shared_secret", async () => {
  const env = ENV();
  ok((await connect(env, "Bearer wrong")).status === 403, "wrong secret");
  ok((await connect(env, "")).status === 403, "no secret");
  ok((await connect(ENV({CLOUD_SECRET: ""}))).status === 501, "not configured");
  const r = await worker.fetch(new Request(ORIGIN + "/cloud/jobs", {headers: {Authorization: "Bearer " + SECRET}}), env);
  ok(r.status === 426, "needs upgrade " + r.status);
  ok((await connect(env)).status === 101, "upgrade");
});

await t("new_connection_replaces_the_old_one", async () => {
  const env = ENV();
  await connect(env);
  const first = server(env);
  await connect(env);
  ok(first.closed === 4000, "old closed with 4000: " + first.closed);
  ok(jobsObj(env).state.getWebSockets().length === 1, "one live socket");
});

await t("offline_bot_answers_right_away", async () => {
  const env = ENV();
  await link(env, USER, {puuid: "p1", region: "na1", riot_id: "Sona#NA1"});
  const j = await (await interact(env, recent({mode: "rank"}))).json();
  ok(j.type === 4 && j.data.flags === 64 && j.data.content.includes("离线"), JSON.stringify(j));
});

await t("self_lookup_defers_and_pushes_the_job", async () => {
  const env = ENV();
  await link(env, USER, {puuid: "p1", region: "na1", riot_id: "Sona#NA1"});
  await connect(env);
  const j = await (await interact(env, recent({mode: "rank", public: true}))).json();
  ok(j.type === 5 && j.data.flags === 0, "public deferred: " + JSON.stringify(j));
  const job = server(env).sent[0];
  ok(job.t === "job" && job.mode === "rank" && job.lang === "zh" && job.token === ITOKEN && job.app === OFF_APP && job.private === false, JSON.stringify(job));
  ok(job.target.puuid === "p1" && job.target.region === "na1" && job.target.riot_id === "Sona#NA1", JSON.stringify(job.target));
  ok(/^[0-9a-f]{16}$/.test(job.id) && job.user === USER && job.guild === GUILD, "ids");
});

await t("default_is_only_you", async () => {
  const env = ENV();
  await link(env, USER, {puuid: "p1", region: "na1", riot_id: "Sona#NA1"});
  await connect(env);
  let j = await (await interact(env, recent({mode: "aram"}, USER, "en-US", "recent"))).json();
  ok(j.type === 5 && j.data.flags === 64, JSON.stringify(j));
  const job = server(env).sent[0];
  ok(job.private === true && job.lang === "en" && job.mode === "aram", JSON.stringify(job));
  j = await (await interact(env, recent({mode: "aram", public: false}))).json();
  ok(j.type === 5 && j.data.flags === 64 && server(env).sent[1].private === true, "public:false → only you");
});

await t("member_and_riot_id_targets", async () => {
  const env = ENV();
  await link(env, USER2, {puuid: "p2", region: "kr", riot_id: "Faker#KR1"});
  await connect(env);
  let j = await (await interact(env, recent({mode: "rank", player: USER2}))).json();
  ok(j.type === 5 && server(env).sent[0].target.puuid === "p2", "member");
  j = await (await interact(env, recent({mode: "rank", player: USER3}))).json();
  ok(j.type === 4 && j.data.content.includes(`<@${USER3}>`) && j.data.content.includes("/绑定") && j.data.allowed_mentions.parse.length === 0, j.data.content);
  j = await (await interact(env, recent({mode: "rank"}, USER3))).json();
  ok(j.type === 4 && j.data.content.includes("你还没有绑定"), j.data.content);
  j = await (await interact(env, recent({mode: "rank", riot_id: " Hide on bush#KR1 "}, USER3))).json();
  ok(j.type === 5, "riot id: " + JSON.stringify(j));
  const job = server(env).sent.at(-1);
  ok(job.target.riot_id === "Hide on bush#KR1" && !job.target.puuid, JSON.stringify(job.target));
});

await t("bad_options_are_rejected_without_a_job", async () => {
  const env = ENV();
  await connect(env);
  let j = await (await interact(env, recent({mode: "mayhem"}))).json();
  ok(j.type === 4 && j.data.content.includes("大乱斗") && j.data.content.includes("灵活"), "mayhem not offered: " + j.data.content);
  for (const c of [4, 101, 7.5])
    ok((await (await interact(env, recent({mode: "rank", count: c}))).json()).data.content.includes("5 到 100"), "count " + c);
  j = await (await interact(env, recent({mode: "rank", riot_id: "nohash"}))).json();
  ok(j.data.content.includes("名字#tag"), j.data.content);
  j = await (await interact(env, recent({mode: "rank", riot_id: "A#B12", player: USER2}))).json();
  ok(j.data.content.includes("只填一个"), j.data.content);
  ok(server(env).sent.length === 0, "nothing pushed");
  const off = ENV({CLOUD_SECRET: ""});
  j = await (await interact(off, recent({mode: "rank"}))).json();
  ok(j.data.content.includes("没有开启"), j.data.content);
});

await t("done_clears_the_job_and_timeout_rewrites_the_reply", async () => {
  const env = ENV();
  await link(env, USER, {puuid: "p1", region: "na1", riot_id: "Sona#NA1"});
  await connect(env);
  await interact(env, recent({mode: "rank"}));
  const a = server(env).sent[0];
  await jobsObj(env).obj.webSocketMessage(server(env), JSON.stringify({t: "done", id: a.id}));
  await fireTimers();
  ok(!calls.some(c => c.url.includes("/webhooks/")), "done → no fallback edit");
  await interact(env, recent({mode: "rank"}));
  ok(timers.size === 1 && [...timers.values()][0].ms === 25000, "25 s timeout");
  await fireTimers();
  const edit = calls.find(c => c.url === `https://discord.com/api/v10/webhooks/${OFF_APP}/${ITOKEN}/messages/@original`);
  ok(edit && edit.method === "PATCH" && JSON.parse(edit.body).content.includes("太久"), "timeout edit: " + JSON.stringify(calls));
});

await t("socket_close_fails_pending_jobs", async () => {
  const env = ENV();
  await link(env, USER, {puuid: "p1", region: "na1", riot_id: "Sona#NA1"});
  await connect(env);
  await interact(env, recent({mode: "rank"}, USER, "en-US", "recent"));
  const ws = server(env);
  ws.closed = 1006;
  await jobsObj(env).obj.webSocketClose(ws);
  ok(!calls.some(c => c.url.includes("/webhooks/")), "no failure right away: the bot may reconnect");
  ok(timers.size === 1 && [...timers.values()][0].ms === 90000, "90 s reconnect grace");
  await fireTimers();
  const edit = calls.find(c => c.url.includes("/webhooks/") && c.method === "PATCH");
  ok(edit && JSON.parse(edit.body).content.includes("disconnected"), JSON.stringify(calls));
  ok(timers.size === 0, "timer cleared");
});

await t("reconnected_bot_can_still_finish_the_job", async () => {
  const env = ENV();
  await link(env, USER, {puuid: "p1", region: "na1", riot_id: "Sona#NA1"});
  await connect(env);
  await interact(env, recent({mode: "rank", count: 30}));
  const ws = server(env), id = ws.sent[0].id;
  ws.closed = 1006;
  await jobsObj(env).obj.webSocketClose(ws);
  await connect(env);
  await jobsObj(env).obj.webSocketMessage(server(env), JSON.stringify({t: "ack", id, ms: 180000}));
  ok(Math.abs([...timers.values()][0].ms - 180000) < 1000, "ack on the new socket extends again");
  await jobsObj(env).obj.webSocketMessage(server(env), JSON.stringify({t: "done", id}));
  await fireTimers();
  ok(!calls.some(c => c.url.includes("/webhooks/")), "no failure edit");
});

await t("ping_gets_pong", async () => {
  const env = ENV();
  await connect(env);
  await jobsObj(env).obj.webSocketMessage(server(env), '{"t":"ping"}');
  ok(server(env).sent.at(-1).t === "pong", "pong");
});

await t("too_many_jobs_in_flight", async () => {
  const env = ENV();
  await link(env, USER, {puuid: "p1", region: "na1", riot_id: "Sona#NA1"});
  await connect(env);
  for (let i = 0; i < 16; i++) ok((await (await interact(env, recent({mode: "rank"}))).json()).type === 5, "accepted " + i);
  const j = await (await interact(env, recent({mode: "rank"}))).json();
  ok(j.type === 4 && j.data.content.includes("太多"), j.data.content);
});

await t("jobs_instance_never_touches_storage", async () => {
  const env = ENV();
  await link(env, USER, {puuid: "p1", region: "na1", riot_id: "Sona#NA1"});
  await connect(env);
  await interact(env, recent({mode: "rank"}));
  await jobsObj(env).obj.webSocketMessage(server(env), JSON.stringify({t: "done", id: server(env).sent[0].id}));
  await interact(env, recent({mode: "aram"}));
  await fireTimers();
  ok(!writes.cloudjobs, "cloudjobs writes: " + writes.cloudjobs);
  ok(jobsObj(env).state.data.size === 0, "nothing stored");
  const other = Object.keys(writes).filter(k => k !== "lk:" + GUILD);
  ok(other.length === 0, "only the test's own link write: " + JSON.stringify(writes));
});

await t("solo_flex_and_count_reach_the_bot", async () => {
  const env = ENV();
  await link(env, USER, {puuid: "p1", region: "na1", riot_id: "Sona#NA1"});
  await connect(env);
  ok((await (await interact(env, recent({mode: "solo", count: 30}))).json()).type === 5, "solo");
  ok((await (await interact(env, recent({mode: "flex"}))).json()).type === 5, "flex");
  const [a, b] = server(env).sent;
  ok(a.mode === "solo" && a.count === 30, JSON.stringify(a));
  ok(b.mode === "flex" && !("count" in b), "no count → not sent (old bot / default 10): " + JSON.stringify(b));
});

await t("ack_extends_the_fallback_up_to_14_minutes", async () => {
  const env = ENV();
  await link(env, USER, {puuid: "p1", region: "na1", riot_id: "Sona#NA1"});
  await connect(env);
  await interact(env, recent({mode: "rank", count: 30}));
  const id = server(env).sent[0].id, obj = jobsObj(env).obj;
  await obj.webSocketMessage(server(env), JSON.stringify({t: "ack", id, ms: 180000}));
  ok(timers.size === 1 && Math.abs([...timers.values()][0].ms - 180000) < 1000, "180 s: " + JSON.stringify([...timers.values()]));
  await obj.webSocketMessage(server(env), JSON.stringify({t: "ack", id, ms: 5000}));
  ok([...timers.values()][0].ms === 25000, "never shorter than 25 s");
  await obj.webSocketMessage(server(env), JSON.stringify({t: "ack", id, ms: 3600000}));
  const ms = [...timers.values()][0].ms;
  ok(ms <= 14 * 60 * 1000 && ms > 13 * 60 * 1000, "capped at 14 min: " + ms);
  await obj.webSocketMessage(server(env), JSON.stringify({t: "ack", id: "nope", ms: 1}));
  await obj.webSocketMessage(server(env), JSON.stringify({t: "ack", id, ms: "x"}));
  ok(timers.size === 1, "junk acks ignored");
  await obj.webSocketMessage(server(env), JSON.stringify({t: "done", id}));
  ok(timers.size === 0, "done clears");
});

await t("with_me_sends_the_callers_puuid", async () => {
  const env = ENV();
  await link(env, USER, {puuid: "p1", region: "na1", riot_id: "Me#NA1"});
  await link(env, USER2, {puuid: "p2", region: "na1", riot_id: "Mate#NA1"});
  await connect(env);
  let j = await (await interact(env, recent({mode: "flex", player: USER2, with_me: true}))).json();
  ok(j.type === 5, JSON.stringify(j));
  let job = server(env).sent.at(-1);
  ok(job.me && job.me.puuid === "p1" && job.me.riot_id === "Me#NA1" && job.target.puuid === "p2", JSON.stringify(job));
  j = await (await interact(env, recent({mode: "flex", riot_id: "Faker#KR1", with_me: true}))).json();
  ok(j.type === 5 && server(env).sent.at(-1).me.puuid === "p1", "riot id + with_me");
  j = await (await interact(env, recent({mode: "flex"}))).json();
  ok(!("me" in server(env).sent.at(-1)), "no with_me → no me field (old bots unaffected)");
  const n = server(env).sent.length;
  j = await (await interact(env, recent({mode: "flex", with_me: true}))).json();
  ok(j.type === 4 && j.data.content.includes("另一个人"), "self: " + j.data.content);
  j = await (await interact(env, recent({mode: "flex", player: USER, with_me: true}))).json();
  ok(j.type === 4 && j.data.content.includes("另一个人"), "self via player");
  j = await (await interact(env, recent({mode: "flex", player: USER2, with_me: true}, USER3))).json();
  ok(j.type === 4 && j.data.content.includes("/绑定"), "caller unlinked: " + j.data.content);
  ok(server(env).sent.length === n, "nothing pushed for rejected ones");
});

process.stdout.write(JSON.stringify({pass, fail}));
process.exit(fail.length ? 1 : 0);
