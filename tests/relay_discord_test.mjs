// relay/src/index.js 的 Discord 部分（2.0.3 WS3）在 node 里跑：假 Durable Object（DiscordStore 真类 + 内存存储 / 闹钟）、
// 假 Discord API（globalThis.fetch）、真 Ed25519 密钥（WebCrypto）。给 tests/test_relay_discord.py 用。
// 用法（在仓库根目录）：node tests/relay_discord_test.mjs [index.js 路径]；不给路径 = 本仓库的 relay/src/index.js。
// 需要 node ≥ 20（WebCrypto Ed25519、Request / Response 全局）。输出 {"pass":[…], "fail":[[名字, 原因]…]}（JSON），有失败时退出码 1。
import {fileURLToPath, pathToFileURL} from "node:url";
import path from "node:path";

const SRC = process.argv[2] || path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "relay", "src", "index.js");
const mod = await import(pathToFileURL(path.resolve(SRC)).href);
const worker = mod.default, {DiscordStore, verifyDiscord} = mod;
const ORIGIN = "https://relay.example.workers.dev";
const APP_ID = "123456789012345678", CHANNEL = "234567890123456789", TOKEN = "Bot " + "x".repeat(30) + ".yy-zz";
const GUILD = "111122223333444455";

let now = 1700000000000;
Date.now = () => now;
const hex = b => Buffer.from(new Uint8Array(b)).toString("hex");

// ---- 假 Durable Object 命名空间
function makeNs() {
  const objs = new Map();
  const ns = {
    objs,
    idFromName: n => n,
    get(id) {
      if (!objs.has(id)) {
        const data = new Map();
        const state = {alarm: null, data, storage: {
          async get(k) { return data.has(k) ? structuredClone(data.get(k)) : undefined; },
          async put(k, v) { data.set(k, structuredClone(v)); },
          async delete(k) { data.delete(k); },
          async deleteAll() { data.clear(); },
          async setAlarm(t) { state.alarm = t; },
        }};
        objs.set(id, {state, obj: new DiscordStore(state, {})});
      }
      const o = objs.get(id);
      return {fetch: req => o.obj.fetch(req)};
    },
  };
  return ns;
}

// ---- 假 Discord API
const kp = await crypto.subtle.generateKey({name: "Ed25519"}, true, ["sign", "verify"]);
const PUB = hex(await crypto.subtle.exportKey("raw", kp.publicKey));
const other = await crypto.subtle.generateKey({name: "Ed25519"}, true, ["sign", "verify"]);
let api = {me: {status: 200, body: {id: APP_ID, verify_key: PUB}}, send: {status: 200, body: {id: "345678901234567890"}}};
let calls = [];
globalThis.fetch = async (url, init = {}) => {
  calls.push({url: String(url), init});
  const u = String(url);
  if (!u.startsWith("https://discord.com/api/v10/")) throw new Error("unexpected fetch " + u);
  const who = String((init.headers || {}).Authorization || "");
  const chm = u.match(/\/channels\/(\d+)$/);
  const r = u.endsWith("/applications/@me") ? ((api.meBy || {})[who] || api.me)
    : u.endsWith("/users/@me") ? ((api.userBy || {})[who] || api.user || {status: 200, body: {id: "987654321098765432", bot: true}})
    : chm && !init.method ? ((api.chanBy || {})[who + "|" + chm[1]] || {status: 200, body: {id: chm[1], guild_id: GUILD, type: 2}})
    : /\/channels\/\d+\/messages$/.test(u) ? api.send
    : /\/channels\/\d+\/messages\/\d+$/.test(u) && init.method === "PATCH" ? (Array.isArray(api.edit) ? api.edit.shift() : api.edit) || {status: 200, body: {}}
    : {status: 404, body: {}};
  if (r.throw) throw new Error("down");
  return new Response(JSON.stringify(r.body), {status: r.status, headers: {"content-type": "application/json"}});
};

async function sign(key, ts, body) {
  return hex(await crypto.subtle.sign({name: "Ed25519"}, key.privateKey, new TextEncoder().encode(ts + body)));
}

function bundle(extra = {}) {
  const png = Buffer.alloc(200 * 1024, 7); png.set([0x89, 0x50, 0x4e, 0x47], 0);     // 200 KiB：跨两个以上存储块
  return {v: 1, channel_id: CHANNEL, app_id: APP_ID, public_key: PUB, ttl_days: 14,
          message: {flags: 1 << 15, components: [{type: 17, components: [{type: 10, content: "hi"},
            {type: 1, components: [{type: 2, style: 2, label: "六维图", custom_id: "ss|{K}|0|r"}, {type: 2, style: 2, label: "详情", custom_id: "ss|{K}|0|d"}]},
            {type: 1, components: [{type: 2, style: 2, label: "六维图", custom_id: "ss|{K}|1|r"}, {type: 2, style: 2, label: "详情", custom_id: "ss|{K}|1|d"}]}]}]},
          players: [{name: "A", short: "short A", full: "full A", png: png.toString("base64")}, {name: "B", short: "short B", full: "full B", png: ""}],
          labels: {radar_title: "六维图", expand: "展开全部", collapse: "收起", expired: "已过期", no_image: "没有图"}, ...extra};
}

const req = (path, init = {}) => new Request(ORIGIN + path, init);
const post = (env, body, auth = TOKEN) => worker.fetch(req("/discord/post", {method: "POST", body: JSON.stringify(body),
  headers: auth ? {Authorization: auth, "content-type": "application/json"} : {}}), env);
async function interact(env, payload, {key = kp, tamper = false, sig = null, ts = String(Math.floor(now / 1000))} = {}) {
  const body = JSON.stringify(payload);
  const s = sig !== null ? sig : await sign(key, ts, body);
  return worker.fetch(req("/discord/interactions", {method: "POST", body: tamper ? body.replace("}", ',"x":1}') : body,
    headers: {"X-Signature-Ed25519": s, "X-Signature-Timestamp": ts, "content-type": "application/json"}}), env);
}
const press = (env, cid, o) => interact(env, {type: 3, application_id: APP_ID, data: {custom_id: cid}, token: "itok"}, o);

const pass = [], fail = [];
async function t(name, fn) {
  calls = []; api = {me: {status: 200, body: {id: APP_ID, verify_key: PUB}}, send: {status: 200, body: {id: "345678901234567890"}}};
  try { await fn(); pass.push(name); } catch (e) { fail.push([name, String(e && e.stack || e)]); }
}
function ok(c, m) { if (!c) throw new Error(m || "assert"); }

await t("verify_valid_and_invalid", async () => {
  const ts = "1700000000", body = '{"type":1}';
  const s = await sign(kp, ts, body);
  ok(await verifyDiscord(PUB, s, ts, body), "valid");
  ok(!(await verifyDiscord(PUB, s, ts, body + " ")), "tampered body");
  ok(!(await verifyDiscord(PUB, s, "1700000001", body)), "other timestamp");
  ok(!(await verifyDiscord(hex(await crypto.subtle.exportKey("raw", other.publicKey)), s, ts, body)), "other key");
  ok(!(await verifyDiscord(PUB, s.slice(0, 126), ts, body)), "short sig");
  ok(!(await verifyDiscord(PUB, "zz" + s.slice(2), ts, body)), "non-hex sig");
  ok(!(await verifyDiscord("nothex", s, ts, body)), "bad key");
  ok(!(await verifyDiscord(PUB, s, "", body)), "no timestamp");
});

await t("not_enabled_without_binding", async () => {
  const r = await worker.fetch(req("/discord/interactions", {method: "POST", body: "{}"}), {});
  ok(r.status === 501, "status " + r.status);
  const p = await (await worker.fetch(req("/ping"), {})).json();
  ok(p.discord === false && p.proto === 2, JSON.stringify(p));
});

await t("ping_unknown_app_rejected_then_registered", async () => {
  const env = {DISCORD: makeNs()};
  let r = await interact(env, {type: 1, application_id: APP_ID});
  ok(r.status === 401, "unknown app must be 401, got " + r.status);
  r = await post(env, bundle());
  ok(r.status === 200, "post " + r.status);
  r = await interact(env, {type: 1, application_id: APP_ID});
  ok(r.status === 200 && (await r.json()).type === 1, "PONG");
  // Discord 的端点检查也会发错误签名：必须 401
  ok((await interact(env, {type: 1, application_id: APP_ID}, {key: other})).status === 401, "wrong key");
  ok((await interact(env, {type: 1, application_id: APP_ID}, {tamper: true})).status === 401, "tampered");
  ok((await interact(env, {type: 1, application_id: APP_ID}, {sig: ""})).status === 401, "missing sig");
});

await t("env_public_key_override", async () => {
  const env = {DISCORD: makeNs(), DISCORD_PUBLIC_KEY: PUB};
  const r = await interact(env, {type: 1, application_id: APP_ID});
  ok(r.status === 200, "status " + r.status);
});

await t("post_flow_stores_and_sends", async () => {
  const env = {DISCORD: makeNs()};
  const r = await post(env, bundle());
  const j = await r.json();
  ok(r.status === 200 && j.ok && /^[0-9a-f]{24}$/.test(j.key), JSON.stringify(j));
  ok(j.message_id === "345678901234567890" && j.app_id === APP_ID, "ids");
  const send = calls.find(c => c.url.endsWith("/messages"));
  ok(send && send.init.headers.Authorization === TOKEN, "bot auth header");
  ok(!send.init.body.includes("{K}") && send.init.body.includes(`ss|${j.key}|1|d`), "custom_id key substituted");
  // token / 公钥以外什么都不存；存了 TTL 闹钟
  const g = env.DISCORD.objs.get("g:" + j.key).state;
  ok(g.alarm === now + 14 * 86400000, "ttl alarm");
  ok(!JSON.stringify([...g.data.entries()].filter(([k]) => k === "meta")).includes("xxxx"), "no token in store");
  ok([...g.data.keys()].filter(k => k.startsWith("img:0:")).length === 3, "png chunked");
  // 图片原样取回
  const img = await worker.fetch(req(`/discord/img/${j.key}/0.png`), env);
  const buf = Buffer.from(await img.arrayBuffer());
  ok(img.status === 200 && img.headers.get("content-type") === "image/png" && buf.length === 200 * 1024 && buf[1] === 0x50, "img");
  ok((await worker.fetch(req(`/discord/img/${j.key}/1.png`), env)).status === 404, "no image for B");
  ok((await worker.fetch(req(`/discord/img/${"0".repeat(24)}/0.png`), env)).status === 404, "unknown key");
});

await t("post_validation", async () => {
  const env = {DISCORD: makeNs()};
  ok((await post(env, bundle(), "")).status === 401, "no auth");
  ok((await post(env, bundle(), "Bearer abc")).status === 401, "bad auth");
  ok((await (await post(env, bundle({channel_id: "abc"}))).json()).error === "bad_channel", "bad channel");
  ok((await (await post(env, bundle({players: new Array(26).fill({})}))).json()).error === "bad_payload", "too many players");
  ok((await (await post(env, bundle({public_key: "0".repeat(64)}))).json()).error === "public_key_mismatch", "pk mismatch");
  ok((await (await post(env, bundle({app_id: "999999999999999999"}))).json()).error === "app_id_mismatch", "app mismatch");
  api.me = {status: 401, body: {}};
  ok((await (await post(env, bundle())).json()).error === "bad_token", "discord says bad token");
  api.me = {throw: true};
  ok((await (await post(env, bundle())).json()).error === "discord_unreachable", "unreachable");
  calls = []; api.me = {status: 200, body: {id: APP_ID, verify_key: PUB}};
  ok(!calls.some(c => c.url.endsWith("/messages")), "nothing sent on validation errors");
});

await t("post_send_failure_drops_store", async () => {
  const env = {DISCORD: makeNs()};
  api.send = {status: 403, body: {message: "Missing Access", code: 50001}};
  const r = await post(env, bundle());
  const j = await r.json();
  ok(r.status === 403 && j.error === "discord" && j.status === 403, JSON.stringify(j));
  const games = [...env.DISCORD.objs.entries()].filter(([k]) => k.startsWith("g:"));
  ok(games.length === 1 && games[0][1].state.data.size === 0, "dropped");
});

await t("buttons_radar_detail_expand_collapse", async () => {
  const env = {DISCORD: makeNs()};
  const {key} = await (await post(env, bundle())).json();
  let j = await (await press(env, `ss|${key}|0|r`)).json();
  ok(j.type === 4 && j.data.flags === ((1 << 6) | (1 << 15)), "ephemeral v2");
  const media = j.data.components[0].components[1];
  ok(media.type === 12 && media.items[0].media.url === `${ORIGIN}/discord/img/${key}/0.png`, JSON.stringify(media));
  j = await (await press(env, `ss|${key}|1|r`)).json();
  ok(j.data.components[0].components[0].content.includes("没有图"), "no image text");
  j = await (await press(env, `ss|${key}|0|d`)).json();
  ok(j.type === 4 && j.data.components[0].components[0].type === 12 && j.data.components[0].components[1].content === "short A", "detail short (radar card on top)");
  ok(j.data.components[1].components[0].custom_id === `ss|${key}|0|f` && j.data.components[1].components[0].label === "展开全部", "expand btn");
  j = await (await press(env, `ss|${key}|0|f`)).json();
  ok(j.type === 7 && j.data.components[0].components[1].content === "full A", "expand updates in place");
  ok(j.data.components[1].components[0].custom_id === `ss|${key}|0|c`, "collapse btn");
  j = await (await press(env, `ss|${key}|0|c`)).json();
  ok(j.type === 7 && j.data.components[0].components[1].content === "short A", "collapse");
});

await t("expired_and_garbage_ids", async () => {
  const env = {DISCORD: makeNs()};
  const {key} = await (await post(env, bundle())).json();
  let j = await (await press(env, "ss|nothex|0|r")).json();
  ok(j.type === 4 && j.data.components[0].components[0].content.includes("expired"), "garbage id");
  j = await (await press(env, `ss|${key}|9|d`)).json();
  ok(j.data.components[0].components[0].content === "已过期", "unknown player");
  // TTL 到期：闹钟清空
  now += 15 * 86400000;
  await env.DISCORD.objs.get("g:" + key).obj.alarm();
  j = await (await press(env, `ss|${key}|0|d`)).json();
  ok(j.data.components[0].components[0].content.includes("这条战报的数据已过期"), "expired after alarm");
  ok((await worker.fetch(req(`/discord/img/${key}/0.png`), env)).status === 404, "image gone");
});

// ---- R210：整局图（主消息媒体画廊 {IMG}）、全场排名 / 成就按钮、/ping 的 discord_v
await t("r210_game_images_board_and_ach", async () => {
  const env = {DISCORD: makeNs()};
  const rank = Buffer.alloc(130 * 1024, 3); rank.set([0x89, 0x50, 0x4e, 0x47], 0);
  const msg = {flags: 1 << 15, components: [{type: 17, components: [{type: 10, content: "hi"},
    {type: 12, items: [{media: {url: "{IMG}/rank.png"}}, {media: {url: "{IMG}/curve.png"}}]},
    {type: 1, components: [{type: 2, style: 2, label: "全场排名", custom_id: "ss|{K}|0|t"}, {type: 2, style: 2, label: "成就", custom_id: "ss|{K}|0|a"}]}]}]};
  const r = await post(env, bundle({v: 2, message: msg, images: {rank: rank.toString("base64"), curve: "iVBORw0KGgo=", "../x": "AA==", BAD: "AA=="},
                                    board: "### 全场评分排名\n🥇 A `69`", ach: "### 本局成就\n🎖️ 百场"}));
  const j = await r.json();
  ok(r.status === 200 && j.ok, JSON.stringify(j));
  const body = calls.find(c => c.url.endsWith("/messages")).init.body;
  ok(!body.includes("{IMG}") && body.includes(`${ORIGIN}/discord/img/${j.key}/rank.png`) && body.includes(`ss|${j.key}|0|t`), "IMG + K substituted");
  const img = await worker.fetch(req(`/discord/img/${j.key}/rank.png`), env);
  const buf = Buffer.from(await img.arrayBuffer());
  ok(img.status === 200 && buf.length === 130 * 1024 && buf[1] === 0x50, "rank image round-trips (chunked)");
  ok((await worker.fetch(req(`/discord/img/${j.key}/curve.png`), env)).status === 200, "curve image");
  ok((await worker.fetch(req(`/discord/img/${j.key}/nope.png`), env)).status === 404, "unknown image name");
  ok((await worker.fetch(req(`/discord/img/${j.key}/BAD.png`), env)).status === 404, "bad name not stored / not routed");
  let k = await (await press(env, `ss|${j.key}|0|t`)).json();
  ok(k.type === 4 && k.data.flags === ((1 << 6) | (1 << 15)) && k.data.components[0].components[0].content.includes("全场评分排名"), "board button");
  k = await (await press(env, `ss|${j.key}|0|a`)).json();
  ok(k.type === 4 && k.data.components[0].components[0].content.includes("本局成就"), "ach button");
  // 旧包（没有 board / ach）按这两个按钮：过期文字，不报错
  const old = await (await post(env, bundle())).json();
  k = await (await press(env, `ss|${old.key}|0|t`)).json();
  ok(k.type === 4 && k.data.components[0].components[0].content === "已过期", "old bundle board → expired label");
  const ping = await (await worker.fetch(req("/ping"), env)).json();
  ok(ping.discord === true && ping.discord_v === 5, JSON.stringify(ping));
});

// ---- R210 rework（discord_v 3）：下拉框选玩家 → 详情（带"八维图"按钮）、八维对比图、押注 · 单挑
await t("r210_rework_select_matrix_extra", async () => {
  const env = {DISCORD: makeNs()};
  const msg = {flags: 1 << 15, components: [{type: 17, components: [{type: 10, content: "hi"},
    {type: 1, components: [{type: 3, custom_id: "ss|{K}|0|s", options: [{label: "A", value: "0"}, {label: "B", value: "1"}]}]},
    {type: 1, components: [{type: 2, style: 2, label: "八维对比", custom_id: "ss|{K}|0|m"}, {type: 2, style: 2, label: "押注", custom_id: "ss|{K}|0|x"}]}]}]};
  const b = bundle({v: 3, message: msg, images: {matrix: "iVBORw0KGgo="}, extra: "### 押注与单挑\n+30",
                    labels: {radar_title: "八维图", radar: "八维图", expand: "展开全部", collapse: "收起", expired: "已过期", no_image: "没有图", matrix_title: "八维对比"}});
  const j = await (await post(env, b)).json();
  ok(j.ok, JSON.stringify(j));
  const sel = (values) => interact(env, {type: 3, application_id: APP_ID, data: {custom_id: `ss|${j.key}|0|s`, component_type: 3, values}});
  let k = await (await sel(["1"])).json();
  ok(k.type === 4 && k.data.flags === ((1 << 6) | (1 << 15)) && k.data.components[0].components[0].content === "short B", "select → player B detail");
  ok(k.data.components[1].components.length === 1 && k.data.components[1].components[0].custom_id === `ss|${j.key}|1|f`, "B has no image → only expand");
  k = await (await sel(["0"])).json();
  ok(k.data.components[1].components.map(x => x.custom_id).join() === `ss|${j.key}|0|f`, "A: only the expand button");
  ok(k.data.components[0].components[0].items[0].media.url === `${ORIGIN}/discord/img/${j.key}/0.png` && k.data.components[0].components[1].content === "short A", "A: radar card + text");
  k = await (await sel(["9"])).json();
  ok(k.data.components[0].components[0].content === "已过期", "unknown player index");
  k = await (await sel([])).json();
  ok(k.type === 4 && k.data.components[0].components[0].content === "已过期", "empty select values");
  k = await (await sel(["x'; drop"])).json();
  ok(k.type === 4 && k.data.components[0].components[0].content === "已过期", "bad select value");
  k = await (await press(env, `ss|${j.key}|0|m`)).json();
  ok(k.type === 4 && k.data.components[0].components[0].items[0].media.url === `${ORIGIN}/discord/img/${j.key}/matrix.png` && k.data.components[0].components.length === 1, "matrix image (no text stored → image only)");
  ok((await worker.fetch(req(`/discord/img/${j.key}/matrix.png`), env)).status === 200, "matrix image served");
  k = await (await press(env, `ss|${j.key}|0|x`)).json();
  ok(k.data.components[0].components[0].content.includes("押注与单挑"), "extra text");
  // 没有 matrix / extra 的包：不报错
  const old = await (await post(env, bundle({v: 2}))).json();
  k = await (await press(env, `ss|${old.key}|0|m`)).json();
  ok(k.type === 4 && k.data.components[0].components[0].content.includes("没有图"), "no matrix → label");
  k = await (await press(env, `ss|${old.key}|0|x`)).json();
  ok(k.type === 4 && k.data.components[0].components[0].content === "已过期", "no extra → expired label");
});

// ---- R210 round 2：同一局同一个频道只发第一条（match_id 去重）、维度对比的两行文字（mtext）、下拉框上限 25 人
await t("r210_round2_dedup_mtext_players", async () => {
  const env = {DISCORD: makeNs()};
  const sent = () => calls.filter(c => c.url.endsWith("/messages")).length;
  const n0 = sent();
  let r = await post(env, bundle({v: 3, match_id: "5691529093", images: {matrix: "iVBORw0KGgo="}, mtext: "-# 各维最高（自家）：输出 A 14.8\n-# 全场最高：输出 A 14.8"}));
  let j = await r.json();
  ok(r.status === 200 && j.ok && !j.dup && j.key, "first sender posts");
  r = await post(env, bundle({v: 3, match_id: "5691529093"}));
  let d = await r.json();
  ok(r.status === 200 && d.ok && d.dup === true && !d.key && sent() === n0 + 1, "second sender: ok + dup, nothing sent");
  r = await post(env, {...bundle({v: 3, match_id: "5691529093"}), channel_id: "334567890123456789"});
  d = await r.json();
  ok(d.ok && !d.dup && sent() === n0 + 2, "same match, another channel → sent");
  r = await post(env, bundle({v: 3, match_id: "5691529094"}));
  ok((await r.json()).key && sent() === n0 + 3, "another match → sent");
  r = await post(env, bundle({v: 3}));
  r = await post(env, bundle({v: 3}));
  ok((await r.json()).key && sent() === n0 + 5, "no match_id (manual resend / test) → never deduplicated");
  r = await post(env, bundle({v: 3, match_id: "bad id!"}));
  ok((await r.json()).key, "malformed match_id is ignored, not an error");
  // 认领到期（1 天）后清空
  now += 25 * 3600000;
  await env.DISCORD.objs.get(`dd:${CHANNEL}:5691529093`).obj.alarm();
  r = await post(env, bundle({v: 3, match_id: "5691529093"}));
  ok((await r.json()).key, "claim expires");
  // Discord 拒收 → 认领退回，下一个人还能发
  api.send = {status: 500, body: {}};
  r = await post(env, bundle({v: 3, match_id: "777"}));
  ok(r.status !== 200, "send failure surfaces");
  api.send = {status: 200, body: {id: "345678901234567890"}};
  r = await post(env, bundle({v: 3, match_id: "777"}));
  d = await r.json();
  ok(d.ok && !d.dup && d.key, "claim released after a failed send");
  let k = await (await press(env, `ss|${j.key}|0|m`)).json();
  ok(k.data.components[0].components[0].type === 12 && k.data.components[0].components[1].content.includes("全场最高"), "matrix: image then the two best-per-stat lines");
  const many = Array.from({length: 18}, (_, i) => ({name: "P" + i, short: "s" + i, full: "s" + i, png: ""}));
  r = await post(env, bundle({v: 3, players: many}));
  const m18 = await r.json();
  ok(m18.ok, "18 players (arena) accepted");
  k = await (await interact(env, {type: 3, application_id: APP_ID, data: {custom_id: `ss|${m18.key}|0|s`, component_type: 3, values: ["17"]}})).json();
  ok(k.data.components[0].components[0].content === "s17" && k.data.components.length === 1, "player 17; full == short → no expand button");
  r = await post(env, bundle({v: 3, players: Array.from({length: 26}, () => ({name: "x"}))}));
  ok(r.status === 400, "26 players rejected");
});

await t("r210_round2_edit_late_comments", async () => {
  // ui-spec v6 §2.6：短评晚到 → /discord/edit 把原消息里的整卡换成带短评的（只一次），编辑不产生提及
  const env = {DISCORD: makeNs()};
  const edit = (body, auth = TOKEN) => worker.fetch(req("/discord/edit", {method: "POST", body: JSON.stringify(body),
    headers: auth ? {Authorization: auth, "content-type": "application/json"} : {}}), env);
  const card = Buffer.alloc(1024, 9).toString("base64"), card2 = Buffer.alloc(2048, 5).toString("base64");
  let r = await post(env, bundle({v: 3, images: {card}}));
  const j = await r.json();
  ok(j.ok && j.edit === true && j.message_id === "345678901234567890", "post reports the message id and that edits are supported");
  const msg = {flags: 1 << 15, allowed_mentions: {parse: ["everyone", "users"]}, components: [{type: 17, components: [
    {type: 12, items: [{media: {url: "{IMG}/cardcm.png"}, description: "@everyone <@123> alt"}]},
    {type: 1, components: [{type: 3, custom_id: "ss|{K}|0|s", options: [{label: "@everyone", value: "0"}]}]}]}]};
  const body = {key: j.key, channel_id: CHANNEL, message_id: j.message_id, message: msg, card: card2,
                players: [{short: "short A cm", full: "full A cm"}]};
  ok((await edit(body, "")).status === 401, "needs the bot token");
  ok((await edit({...body, key: "nope"})).status === 400 && (await edit({...body, card: ""})).status === 400, "bad payloads");
  ok((await edit({...body, key: "0".repeat(24)})).status === 404, "unknown / expired key");
  ok((await edit({...body, message_id: "345678901234567891"})).status === 403, "must be the message this key posted");
  ok((await edit({...body, channel_id: "334567890123456789"})).status === 403, "must be the same channel");
  // Discord 拒绝 → 撤回，旧图还在，之后还能再试
  api.edit = {status: 500, body: {}};
  r = await edit(body);
  ok(r.status === 502, "edit failure surfaces");
  ok((await worker.fetch(req(`/discord/img/${j.key}/card.png`), env)).status === 200, "old card kept after a failed edit");
  ok((await worker.fetch(req(`/discord/img/${j.key}/cardcm.png`), env)).status === 404, "new card rolled back");
  let k = await (await press(env, `ss|${j.key}|0|d`)).json();
  ok(JSON.stringify(k).includes("short A") && !JSON.stringify(k).includes("short A cm"), "player text rolled back");
  // 429 → 按 retry_after 重试一次
  api.edit = [{status: 429, body: {retry_after: 0.01}}, {status: 200, body: {}}];
  calls = [];
  r = await edit(body);
  ok(r.status === 200 && (await r.json()).ok, "edit ok after one retry");
  const patches = calls.filter(c => c.init.method === "PATCH");
  ok(patches.length === 2 && patches[0].url.endsWith(`/channels/${CHANNEL}/messages/${j.message_id}`), "PATCH to the original message, retried once");
  const sent = JSON.parse(patches[1].init.body);
  ok(JSON.stringify(sent.allowed_mentions) === '{"parse":[]}' && sent.flags === 1 << 15, "allowed_mentions forced to parse: [] and V2 flag kept");
  const s = JSON.stringify(sent);
  ok(s.includes(`/discord/img/${j.key}/cardcm.png`) && s.includes(`ss|${j.key}|0|s`) && !s.includes("{K}") && !s.includes("{IMG}"), "new image url, same custom_id key");
  const img = await worker.fetch(req(`/discord/img/${j.key}/cardcm.png`), env);
  ok(img.status === 200 && (await img.arrayBuffer()).byteLength === 2048, "new card served");
  ok((await worker.fetch(req(`/discord/img/${j.key}/card.png`), env)).status === 404, "old card removed: only one card left");
  k = await (await press(env, `ss|${j.key}|0|d`)).json();
  ok(JSON.stringify(k).includes("short A cm"), "player text updated");
  ok((await edit(body)).status === 409, "only one edit per report");
});

// ---- R210 round 3（discord_v 4）
await t("r210_round3_edit_checks_the_caller", async () => {
  // 复测 4：/discord/edit 必须先确认"是发这条战报的那个机器人"，再动存的数据
  const env = {DISCORD: makeNs()};
  const edit = (body, auth = TOKEN) => worker.fetch(req("/discord/edit", {method: "POST", body: JSON.stringify(body),
    headers: {Authorization: auth, "content-type": "application/json"}}), env);
  const card = Buffer.alloc(1024, 9).toString("base64"), card2 = Buffer.alloc(2048, 5).toString("base64");
  const j = await (await post(env, bundle({v: 4, images: {card}}))).json();
  const body = {key: j.key, channel_id: CHANNEL, message_id: j.message_id, card: card2, players: [{short: "HACKED", full: "HACKED"}],
                message: {flags: 1 << 15, components: [{type: 17, components: [{type: 10, content: "x"}]}]}};
  const untouched = async why => {
    ok((await worker.fetch(req(`/discord/img/${j.key}/card.png`), env)).status === 200, why + ": old card still served");
    ok((await worker.fetch(req(`/discord/img/${j.key}/cardcm.png`), env)).status === 404, why + ": no new card stored");
    ok(!JSON.stringify(await (await press(env, `ss|${j.key}|0|d`)).json()).includes("HACKED"), why + ": player text untouched");
    ok(!env.DISCORD.objs.get("g:" + j.key).state.data.get("meta").edited, why + ": not marked as edited");
  };
  const STRANGER = "Bot " + "s".repeat(30) + ".other";
  api.meBy = {[STRANGER]: {status: 200, body: {id: "999999999999999999", verify_key: PUB}}};
  calls = [];
  let r = await edit(body, STRANGER);
  ok(r.status === 403 && (await r.json()).error === "forbidden", "another bot's token → 403");
  ok(!calls.some(c => c.init.method === "PATCH"), "no PATCH for a stranger");
  await untouched("stranger");
  api.meBy = {[STRANGER]: {status: 401, body: {}}};
  ok((await edit(body, STRANGER)).status === 401, "token Discord rejects → 401");
  await untouched("bad token");
  api.meBy = {[STRANGER]: {throw: true}};
  ok((await edit(body, STRANGER)).status === 502, "Discord unreachable → 502, nothing changed");
  await untouched("unreachable");
  // 没记下应用 id 的旧记录（升级前发的）：无法确认调用者 → 拒绝
  const meta = env.DISCORD.objs.get("g:" + j.key).state.data.get("meta");
  ok(meta.app === APP_ID, "post records the owning application");
  env.DISCORD.objs.get("g:" + j.key).state.data.set("meta", {...meta, app: ""});
  ok((await edit(body)).status === 403, "record without an owner → 403");
  env.DISCORD.objs.get("g:" + j.key).state.data.set("meta", meta);
  api.meBy = {};
  r = await edit(body);
  ok(r.status === 200 && (await r.json()).ok, "the owning bot can still edit");
});

await t("r210_round3_subdims_reply_and_trends", async () => {
  // ui-spec v6.2 §2.4：下拉选某人 → 雷达卡 + 维度明细图（每页一个 Gallery）+ 称号；整条回执由软件排好，这里只换图片地址
  const env = {DISCORD: makeNs()};
  const b = bundle({v: 4});
  const p1 = Buffer.alloc(150 * 1024, 3), p2 = Buffer.alloc(900, 4), tr = Buffer.alloc(700, 6).toString("base64");
  const reply = [{type: 12, items: [{media: {url: "{IMG}/0.png"}}]},
                 {type: 12, items: [{media: {url: "{IMG}/0p1.png"}, description: "明细 1 / 2"}]},
                 {type: 12, items: [{media: {url: "{IMG}/0p2.png"}, description: "明细 2 / 2"}]},
                 {type: 10, content: "**三项登顶** · 条件"}];
  b.players[0].pages = [p1.toString("base64"), p2.toString("base64")];
  b.players[0].reply = reply;
  b.players[1].reply = "not an array";
  b.images = {card: tr, trends: tr, matrix: tr, curve: tr, cardcm: tr};
  const j = await (await post(env, b)).json();
  ok(j.ok, "posted");
  const pick = v => interact(env, {type: 3, application_id: APP_ID, data: {custom_id: `ss|${j.key}|0|s`, values: [v]}, token: "itok"});
  let k = await (await pick("0")).json();
  const base = `${ORIGIN}/discord/img/${j.key}`;
  ok(k.type === 4 && k.data.flags === ((1 << 6) | (1 << 15)), "ephemeral V2 reply");
  ok(JSON.stringify(k.data.components) === JSON.stringify(reply).split("{IMG}").join(base), "reply sent as prepared, image urls filled in");
  ok(!JSON.stringify(k).includes("short A") && !JSON.stringify(k).includes("展开全部"), "no per-dimension text, no expand button");
  let img = await worker.fetch(req(`/discord/img/${j.key}/0p1.png`), env);
  ok(img.status === 200 && (await img.arrayBuffer()).byteLength === 150 * 1024, "page 1 served whole (chunked)");
  img = await worker.fetch(req(`/discord/img/${j.key}/0p2.png`), env);
  ok(img.status === 200 && (await img.arrayBuffer()).byteLength === 900, "page 2 served");
  ok((await worker.fetch(req(`/discord/img/${j.key}/0p3.png`), env)).status === 404, "no page 3");
  ok((await worker.fetch(req(`/discord/img/${j.key}/1p1.png`), env)).status === 404, "player without pages");
  ok((await worker.fetch(req(`/discord/img/${j.key}/0p9.png`), env)).status === 404, "bad page name");
  k = await (await pick("1")).json();                                    // 没有（或不合法的）回执 → 旧的文字详情
  ok(JSON.stringify(k).includes("short B"), "player without a prepared reply falls back to the text detail");
  for (const name of ["card", "trends", "matrix", "curve", "cardcm"]) {
    ok((await worker.fetch(req(`/discord/img/${j.key}/${name}.png`), env)).status === 200, name + " stored");
  }
  k = await (await press(env, `ss|${j.key}|0|v`)).json();
  ok(k.type === 4 && k.data.components[0].type === 12 && k.data.components[0].items[0].media.url === `${base}/trends.png`, "trends button");
  const none = await (await post(env, bundle({v: 4}))).json();
  k = await (await press(env, `ss|${none.key}|0|v`)).json();
  ok(k.data.components[0].components[0].content === "没有图", "no trends image → label");
  // 回执太大 / 组件太多 → 当没有
  const big = bundle({v: 4});
  big.players[0].reply = Array.from({length: 41}, () => ({type: 10, content: "x"}));
  big.players[1].reply = [{type: 10, content: "y".repeat(30000)}];
  const jb = await (await post(env, big)).json();
  k = await (await press(env, `ss|${jb.key}|0|d`)).json();
  ok(JSON.stringify(k).includes("short A"), "over 40 components → text detail");
  k = await (await press(env, `ss|${jb.key}|1|d`)).json();
  ok(JSON.stringify(k).includes("short B"), "oversized reply → text detail");
  // TTL：闹钟到期后回执和明细图一起清空
  await env.DISCORD.objs.get("g:" + j.key).obj.alarm();
  ok((await worker.fetch(req(`/discord/img/${j.key}/0p1.png`), env)).status === 404, "pages gone after TTL");
  k = await (await pick("0")).json();
  ok(JSON.stringify(k).includes("expired"), "reply gone after TTL");
});

await t("r210_final_late_player_images", async () => {
  // 主消息先发（每人没有图、回执是文字版），图随后经 /discord/players 补上
  const env = {DISCORD: makeNs()};
  const ping = await (await worker.fetch(req("/ping"), env)).json();
  ok(ping.discord_v === 5 && ping.discord_late === 1, "ping advertises late player images");
  ok((await (await worker.fetch(req("/ping"), {})).json()).discord_late === 0, "no Discord binding → no late upload");
  const b = bundle({v: 5});
  const textReply = [{type: 10, content: "**输出** 7.8"}];
  b.players = [{name: "A", short: "short A", full: "full A", png: "", pages: [], reply: textReply},
               {name: "B", short: "short B", full: "full B", png: "", pages: [], reply: textReply}];
  const j = await (await post(env, b)).json();
  ok(j.ok && j.message_id, "main message posted without player images");
  const late = (body, auth = TOKEN) => worker.fetch(req("/discord/players", {method: "POST", body: JSON.stringify(body),
    headers: auth ? {Authorization: auth, "content-type": "application/json"} : {}}), env);
  const pick = v => interact(env, {type: 3, application_id: APP_ID, data: {custom_id: `ss|${j.key}|0|s`, values: [v]}, token: "itok"});
  const base = `${ORIGIN}/discord/img/${j.key}`;
  let k = await (await pick("0")).json();
  ok(JSON.stringify(k.data.components) === JSON.stringify(textReply), "before the upload: the text reply");
  ok((await worker.fetch(req(`/discord/img/${j.key}/0.png`), env)).status === 404, "no radar yet");
  const radar = Buffer.alloc(150 * 1024, 5), p1 = Buffer.alloc(120 * 1024, 3), p2 = Buffer.alloc(700, 4);
  const full = [{type: 12, items: [{media: {url: "{IMG}/0.png"}}]}, {type: 12, items: [{media: {url: "{IMG}/0p1.png"}}]},
                {type: 12, items: [{media: {url: "{IMG}/0p2.png"}}]}, {type: 10, content: "**称号** · 条件"}];
  const body = {key: j.key, channel_id: CHANNEL, message_id: j.message_id,
                players: [{png: radar.toString("base64"), pages: [p1.toString("base64"), p2.toString("base64")], reply: full},
                          {png: "", pages: [], reply: []}]};
  const before = JSON.stringify([...env.DISCORD.objs.get("g:" + j.key).state.data.keys()].sort());
  const untouched = () => ok(JSON.stringify([...env.DISCORD.objs.get("g:" + j.key).state.data.keys()].sort()) === before, "nothing stored");
  // 校验：token、钥匙 / 频道 / 消息 id、调用者
  ok((await late(body, "")).status === 401, "no token → 401");
  ok((await late({...body, key: "zz"})).status === 400 && (await late({...body, players: []})).status === 400, "bad payload → 400");
  ok((await late({...body, key: "0".repeat(24)})).status === 404, "unknown key → 404");
  ok((await late({...body, message_id: "111111111111111111"})).status === 403, "wrong message → 403");
  ok((await late({...body, channel_id: "222222222222222222"})).status === 403, "wrong channel → 403");
  const STRANGER = "Bot " + "s".repeat(30) + ".other";
  api.meBy = {[STRANGER]: {status: 200, body: {id: "999999999999999999", verify_key: PUB}}};
  ok((await late(body, STRANGER)).status === 403, "another application's token → 403");
  untouched();
  api.meBy = {};
  calls = [];
  const r = await late(body);
  ok(r.status === 200 && (await r.json()).ok, "late images stored");
  ok(!calls.some(c => /\/channels\//.test(c.url)), "the main message is never touched");
  let img = await worker.fetch(req(`/discord/img/${j.key}/0.png`), env);
  ok(img.status === 200 && (await img.arrayBuffer()).byteLength === 150 * 1024, "radar served whole (chunked)");
  img = await worker.fetch(req(`/discord/img/${j.key}/0p1.png`), env);
  ok(img.status === 200 && (await img.arrayBuffer()).byteLength === 120 * 1024, "page 1 served");
  ok((await worker.fetch(req(`/discord/img/${j.key}/0p2.png`), env)).status === 200, "page 2 served");
  ok((await worker.fetch(req(`/discord/img/${j.key}/1.png`), env)).status === 404, "player without images stays without");
  k = await (await pick("0")).json();
  ok(JSON.stringify(k.data.components) === JSON.stringify(full).split("{IMG}").join(base), "after the upload: the reply with images");
  k = await (await pick("1")).json();
  ok(JSON.stringify(k.data.components) === JSON.stringify(textReply), "empty late reply keeps the text reply");
  const meta = env.DISCORD.objs.get("g:" + j.key).state.data.get("meta");
  ok(meta.players[0].name === "A" && meta.players[0].short === "short A" && meta.players.length === 2, "names and text untouched");
  // 再补一次更小的图：旧的多余分块被删掉
  const small = Buffer.alloc(500, 9);
  ok((await late({...body, players: [{png: small.toString("base64"), pages: [small.toString("base64")], reply: full}]})).status === 200, "second upload");
  img = await worker.fetch(req(`/discord/img/${j.key}/0.png`), env);
  ok((await img.arrayBuffer()).byteLength === 500, "replaced by the smaller image");
  ok(!env.DISCORD.objs.get("g:" + j.key).state.data.has("img:0:1"), "stale chunk removed");
  ok((await worker.fetch(req(`/discord/img/${j.key}/0p2.png`), env)).status === 404, "dropped page removed");
  // 多出来的玩家不会被加进去；到期后整局清空
  ok((await late({...body, players: [{}, {}, {png: small.toString("base64")}]})).status === 200, "extra players ignored");
  ok(env.DISCORD.objs.get("g:" + j.key).state.data.get("meta").players.length === 2, "no player added");
  await env.DISCORD.objs.get("g:" + j.key).obj.alarm();
  ok((await late(body)).status === 404, "expired → 404");
});

await t("r210_final_inflate_is_capped", async () => {
  // 图层解压边解边数：超过这一层该有的 w × h × 4 字节立刻停（小包不能炸成大内存）
  const {inflate, composeTrend} = mod;
  const deflate = async bytes => new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(new CompressionStream("deflate"))).arrayBuffer());
  const w = 16, h = 16, n = w * h * 4;
  const exact = await deflate(new Uint8Array(n).fill(9));
  const out = await inflate(exact, n);
  ok(out.length === n && out[0] === 9 && out[n - 1] === 9, "a layer of the declared size inflates whole");
  const bomb = await deflate(new Uint8Array(64 * 1024 * 1024));                 // 64 MiB 的零 → 压完几十 KB
  ok(bomb.length < 200 * 1024, "the bomb is small on the wire");
  let err = "";
  try { await inflate(bomb, n); } catch (e) { err = String(e.message || e); }
  ok(err === "layer_too_large", "oversized layer rejected: " + err);
  err = "";
  try { await inflate(await deflate(new Uint8Array(n + 1)), n); } catch (e) { err = String(e.message || e); }
  ok(err === "layer_too_large", "one byte over → rejected");
  ok((await inflate(await deflate(new Uint8Array(n - 4)), n)).length === n - 4, "short layer returned as is (caller checks the length)");
  err = "";
  try { await inflate(exact, 1700 * 1100 * 4 + 4); } catch (e) { err = String(e.message || e); }
  ok(err === "layer_too_large", "a cap above the largest allowed image is refused");
  // 整条路：坏包在合成时被拒（取图 → 500），不会先解压出来
  const tr = {w, h, geo: {key_r: 0, key_y: 0, key_gap: 0, row_x: 0, lead_x: 0, lead_me_x: 0, lh: 1, top: 0, bottom: h, lead_w: 1}, key: [],
              lines: [{slot: "a", cls: "us", side: "us", z: 0, order: 0, ex: 1, ey: 1, col: [1, 2, 3], me: false, x: 0, y: 0, w: 4, h: 4, lw: 4, lh: 4}]};
  const blobs = {base: bomb, l0: await deflate(new Uint8Array(64)), g0: await deflate(new Uint8Array(64))};
  err = "";
  try { await composeTrend(tr, async name => blobs[name], 1); } catch (e) { err = String(e.message || e); }
  ok(err === "layer_too_large", "compose refuses the bomb as base: " + err);
  blobs.base = exact; blobs.l0 = bomb;
  err = "";
  try { await composeTrend(tr, async name => blobs[name], 1); } catch (e) { err = String(e.message || e); }
  ok(err === "layer_too_large", "compose refuses the bomb as a line layer: " + err);
  blobs.l0 = await deflate(new Uint8Array(64));
  const png = await composeTrend(tr, async name => blobs[name], 1);
  ok(png.length > 8 && png[1] === 0x50 && png[2] === 0x4e, "a well-formed pack still draws");
  tr.lines[0].w = 4096; tr.lines[0].h = 4096;                                   // 声明的层比整张图还大 → 不解压
  err = "";
  try { await composeTrend(tr, async name => blobs[name], 1); } catch (e) { err = String(e.message || e); }
  ok(err.startsWith("bad_layer"), "a layer declared larger than the image is refused: " + err);
});

await t("ping_reports_every_capability", async () => {
  // PM 2026-12-27：/ping 的每个能力字段逐个钉住（一次行尾注释吃掉了 discord_gif，所有客户端会静默退回静态图）
  const on = await (await worker.fetch(req("/ping"), {DISCORD: makeNs()})).json();
  const want = {app: "seamstress-relay", ok: true, proto: 2, discord: true, discord_v: 5, discord_late: 1, discord_voice: 2,
                discord_gif: 1, official: false, setup_v: 1, update_v: 1};
  for (const [k, v] of Object.entries(want)) ok(on[k] === v, `/ping ${k} = ${JSON.stringify(on[k])}, want ${JSON.stringify(v)}`);
  ok(Object.keys(on).sort().join() === Object.keys(want).sort().join(), "no field missing or unexpected: " + Object.keys(on).sort().join());
  const off = await (await worker.fetch(req("/ping"), {})).json();
  const wantOff = {...want, discord: false, discord_v: 0, discord_late: 0, discord_voice: 0, discord_gif: 0, setup_v: 0};
  for (const [k, v] of Object.entries(wantOff)) ok(off[k] === v, `/ping (no Discord) ${k} = ${JSON.stringify(off[k])}, want ${JSON.stringify(v)}`);
});

await t("r212_voice_one_speaker_per_channel_and_match", async () => {
  const env = {DISCORD: makeNs()};
  const VC = "456789012345678901";
  const claim = (body, auth = TOKEN) => worker.fetch(req("/discord/voice", {method: "POST", body: JSON.stringify(body),
    headers: auth ? {Authorization: auth, "content-type": "application/json"} : {}}), env);
  const ping = await (await worker.fetch(req("/ping"), env)).json();
  ok(ping.discord_voice === 2, "ping advertises the voice claim (2 = peek too)");
  let j = await (await claim({channel_id: VC, match_id: "9001", peek: true})).json();
  ok(j.ok && j.claimed === false, "peek before anyone speaks: not claimed");
  j = await (await claim({channel_id: VC, match_id: "9001", peek: true})).json();
  ok(j.claimed === false, "peeking twice still claims nothing");
  ok((await claim({channel_id: VC, match_id: "9001", peek: "true"})).status === 400, "a peek that isn't a boolean is refused, not taken as a claim");
  j = await (await claim({channel_id: VC, match_id: "9001"})).json();
  ok(j.ok && j.speak === true, "first client speaks");
  j = await (await claim({channel_id: VC, match_id: "9001"}, "Bot " + "o".repeat(30) + ".other")).json();
  ok(j.ok && j.speak === false, "a friend's bot, same voice channel + match: stays silent");
  j = await (await claim({channel_id: VC, match_id: "9001", peek: true})).json();
  ok(j.ok && j.claimed === true, "peek after someone spoke: claimed");
  j = await (await claim({channel_id: "556789012345678901", match_id: "9001"})).json();
  ok(j.speak === true, "another voice channel speaks");
  j = await (await claim({channel_id: VC, match_id: "9002"})).json();
  ok(j.speak === true, "another match speaks");
  ok((await claim({channel_id: VC, match_id: "9003"}, "")).status === 401, "no token");
  ok((await claim({channel_id: "x", match_id: "9003"})).status === 400, "bad channel");
  ok((await claim({channel_id: VC, match_id: "bad id!"})).status === 400, "bad match id");
  api.user = {status: 401, body: {}};
  ok((await claim({channel_id: VC, match_id: "9004"})).status === 401, "token checked with Discord");
  api.user = undefined;
  ok((await (await claim({channel_id: VC, match_id: "9004"})).json()).speak === true, "a rejected token did not take the claim");
  now += 25 * 3600000;
  await env.DISCORD.objs.get(`vc:${GUILD}:${VC}:9001`).obj.alarm();
  ok((await (await claim({channel_id: VC, match_id: "9001", peek: true})).json()).claimed === false, "peek after expiry: not claimed");
  ok((await (await claim({channel_id: VC, match_id: "9001"})).json()).speak === true, "claim expires after a day");
  const off = await worker.fetch(req("/ping"), {});
  ok((await off.json()).discord_voice === 0, "no Discord binding → no voice claim");
});

await t("r212_voice_claim_only_from_a_bot_that_can_see_the_channel", async () => {
  const env = {DISCORD: makeNs()};
  const VC = "456789012345678902", STRANGER = "Bot " + "s".repeat(30) + ".stranger";
  const claim = (body, auth = TOKEN) => worker.fetch(req("/discord/voice", {method: "POST", body: JSON.stringify(body),
    headers: {Authorization: auth, "content-type": "application/json"}}), env);
  api.chanBy = {[STRANGER + "|" + VC]: {status: 403, body: {code: 50001}}};
  calls = [];
  let r = await claim({channel_id: VC, match_id: "7001"}, STRANGER);
  ok(r.status === 403 && (await r.json()).error === "no_access", "a bot outside the server cannot pre-claim");
  ok(calls.some(c => c.url.endsWith("/users/@me")) && calls.some(c => c.url.endsWith("/channels/" + VC)), "checked /users/@me and the channel");
  ok((await (await claim({channel_id: VC, match_id: "7001", guild_id: GUILD})).json()).speak === true, "so the real owner still speaks");
  ok((await (await claim({channel_id: VC, match_id: "7001"}, "Bot " + "f".repeat(30) + ".friend")).json()).speak === false,
     "a friend's bot in the same server stays silent");
  ok((await claim({channel_id: VC, match_id: "7002", guild_id: "999988887777666655"})).status === 403, "guild mismatch");
  api.chanBy = {[TOKEN + "|" + VC]: {status: 200, body: {id: VC, guild_id: GUILD, type: 0}}};
  ok((await claim({channel_id: VC, match_id: "7003"})).status === 403, "a text channel is not a voice claim");
  api.chanBy = {};
  api.userBy = {[STRANGER]: {status: 200, body: {id: "222233334444555566", bot: false}}};
  ok((await claim({channel_id: VC, match_id: "7004"}, STRANGER)).status === 403, "user tokens are refused");
  api.userBy = {};
  api.chanBy = {[TOKEN + "|" + VC]: {status: 500, body: {}}};
  ok((await claim({channel_id: VC, match_id: "7005"})).status === 502, "Discord errors → 502 (client speaks anyway)");
  api.chanBy = {};
  ok(!env.DISCORD.objs.has(`vc:${GUILD}:${VC}:7002`) && !env.DISCORD.objs.has(`vc:${GUILD}:${VC}:7003`), "refused claims took nothing");
});

// ---- 2026-12-18：成就按钮按看的人挑——/绑定 过、Riot ID 对得上 → 自己的成就在最前；没绑定 / 别人 / 旧包 → 默认版
await t("ach_button_per_viewer", async () => {
  const env = {DISCORD: makeNs()};
  const G = "111122223333444455", ME = "500000000000000001", OTHER = "500000000000000002";
  const msg = {flags: 1 << 15, components: [{type: 17, components: [{type: 10, content: "hi"},
    {type: 1, components: [{type: 2, style: 2, label: "成就", custom_id: "ss|{K}|0|a"}]}]}]};
  const by = {"Ako #NA1": "**本局成就 · 3**\n\n**⭐ 你的成就 · 1**", "bad": 5};
  for (let i = 0; i < 12; i++) by["x" + i + "#1"] = "t" + i;
  const j = await (await post(env, bundle({v: 2, message: msg, ach: "**本局成就 · 3**\n\n**🎭 隐藏称号 · 1**", ach_by: by}))).json();
  ok(j.ok, JSON.stringify(j));
  env.DISCORD.get("lk:" + G);
  env.DISCORD.objs.get("lk:" + G).state.data.set("links", {[ME]: {riot_id: "ako#na1", puuid: "p", region: "na1", via: "manual", t: 1}});
  const ask = async (extra) => (await (await interact(env, {type: 3, application_id: APP_ID, data: {custom_id: `ss|${j.key}|0|a`}, token: "itok", ...extra})).json())
    .data.components[0].components[0].content;
  ok((await ask({guild_id: G, member: {user: {id: ME}}})).includes("你的成就"), "bound viewer sees their own first");
  ok((await ask({guild_id: G, member: {user: {id: OTHER}}})).includes("隐藏称号 · 1"), "unbound viewer → default");
  ok((await ask({user: {id: ME}})).includes("隐藏称号 · 1"), "no guild (DM) → default");
  const stored = env.DISCORD.objs.get("g:" + j.key).state.data.get("achby");
  ok(Object.keys(stored).length <= 10 && !("bad" in stored) && "ako#na1" in stored, JSON.stringify(Object.keys(stored)));
  const old = await (await post(env, bundle({v: 2, message: msg, ach: "**本局成就 · 1**"}))).json();
  const k = await (await interact(env, {type: 3, application_id: APP_ID, data: {custom_id: `ss|${old.key}|0|a`}, token: "itok", guild_id: G, member: {user: {id: ME}}})).json();
  ok(k.data.components[0].components[0].content === "**本局成就 · 1**", "bundle without ach_by → default");
  // 键 = "p:" + sha256("seamstress-pid:" + puuid) 前 16 hex（friends.pid）：按绑定的 puuid 对上，改了名（riot_id 旧了）也对得上
  const {createHash} = await import("node:crypto");
  const pk = "p:" + createHash("sha256").update("seamstress-pid:PUUID-ME").digest("hex").slice(0, 16);
  const byP = {[pk]: "**本局成就 · 2**\n\n**⭐ 你的成就 · 1**", "ako#na1": "**本局成就 · 2**\n\nWRONG"};
  const jp = await (await post(env, bundle({v: 2, message: msg, ach: "**本局成就 · 2**\n\n**🎭 隐藏称号 · 2**", ach_by: byP}))).json();
  env.DISCORD.objs.get("lk:" + G).state.data.set("links", {[ME]: {riot_id: "OldName#NA1", puuid: "PUUID-ME", region: "na1", via: "manual", t: 1},
                                                          [OTHER]: {riot_id: "ako#na1", puuid: "PUUID-OTHER", region: "na1", via: "manual", t: 1}});
  const askP = async (id) => (await (await interact(env, {type: 3, application_id: APP_ID, data: {custom_id: `ss|${jp.key}|0|a`}, token: "itok",
                                                         guild_id: G, member: {user: {id}}})).json()).data.components[0].components[0].content;
  ok((await askP(ME)).includes("你的成就"), "matched by puuid hash despite a stale riot_id");
  ok((await askP(OTHER)) === "**本局成就 · 2**\n\nWRONG", "falls back to riot_id when the puuid key is absent");
  const st2 = env.DISCORD.objs.get("g:" + jp.key).state.data.get("achby");
  ok(!JSON.stringify(st2).includes("PUUID-ME"), "relay never stores the puuid");
});

process.stdout.write(JSON.stringify({pass, fail}));
process.exit(fail.length ? 1 : 0);
