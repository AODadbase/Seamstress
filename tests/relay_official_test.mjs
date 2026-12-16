// relay/src/index.js 的 2.2 flow 部分在 node 里跑：/ping 的 official / setup_v、POST /discord/setup（自带机器人一步连接）、
// 官方机器人 OAuth（/discord/official/start → callback → poll → channels）、Authorization: Link 的 post / edit / players / voice。
// 假 Durable Object（DiscordStore 真类 + 内存存储）、假 Discord API（globalThis.fetch，含 /oauth2/token）。给 tests/test_relay_official.py 用。
// 用法（在仓库根目录）：node tests/relay_official_test.mjs [index.js 路径]。输出 {"pass":[…], "fail":[[名字, 原因]…]}，有失败时退出码 1。
import {fileURLToPath, pathToFileURL} from "node:url";
import path from "node:path";

const SRC = process.argv[2] || path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "relay", "src", "index.js");
const mod = await import(pathToFileURL(path.resolve(SRC)).href);
const worker = mod.default, {DiscordStore} = mod;
const ORIGIN = "https://relay.example.workers.dev";
const OFF_APP = "500000000000000001", OFF_TOKEN = "o".repeat(30) + ".off.tok", OFF_SECRET = "s3cret-s3cret";
const OWN_APP = "600000000000000001", OWN = "Bot " + "x".repeat(30) + ".own.tok";
const GUILD = "111122223333444455", GUILD2 = "999988887777666655";
const CH = "234567890123456789", CH_OTHER = "234567890123456700", CH_VOICE = "234567890123456711";
const PUB = "ab".repeat(32);

let now = 1700000000000;
Date.now = () => now;

function makeNs() {
  const objs = new Map();
  return {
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
}

// ---- 假 Discord API
const CHANNELS = {
  [GUILD]: [{id: "300000000000000003", name: "later", type: 0, position: 3}, {id: CH, name: "general", type: 0, position: 1},
            {id: CH_VOICE, name: "Voice", type: 2, position: 0}, {id: "300000000000000005", name: "news", type: 5, position: 2},
            {id: "300000000000000009", name: "cat", type: 4, position: 0}],
  [GUILD2]: [{id: CH_OTHER, name: "elsewhere", type: 0, position: 0}],
};
const CH_GUILD = {[CH]: GUILD, [CH_VOICE]: GUILD, "300000000000000003": GUILD, [CH_OTHER]: GUILD2};
let api, calls;
function reset() {
  calls = [];
  api = {
    apps: {["Bot " + OFF_TOKEN]: {id: OFF_APP, verify_key: PUB, name: "Seamstress", bot: {username: "Seamstress"},
                                  interactions_endpoint_url: ORIGIN + "/discord/interactions"},
           [OWN]: {id: OWN_APP, verify_key: PUB, name: "MyApp", bot: {username: "My Bot"}, interactions_endpoint_url: null}},
    patch: {status: 200}, token: {status: 200, body: {access_token: "at", token_type: "Bearer", scope: "bot", guild: {id: GUILD, name: "Tea <Party>"}}},
    guilds: {[OWN]: [{id: GUILD, name: "Tea"}, {id: GUILD2, name: "Other"}]},
    chanStatus: null, send: {status: 200, body: {id: "345678901234567890"}},
  };
}
globalThis.fetch = async (url, init = {}) => {
  const u = String(url), method = init.method || "GET", who = String((init.headers || {}).Authorization || "");
  calls.push({url: u, method, who, body: init.body});
  if (!u.startsWith("https://discord.com/api/v10/")) throw new Error("unexpected fetch " + u);
  const p = u.slice("https://discord.com/api/v10".length);
  const J = (status, body) => new Response(JSON.stringify(body), {status, headers: {"content-type": "application/json"}});
  if (api.down) throw new Error("down");
  if (p === "/oauth2/token") return J(api.token.status, api.token.body || {error: "invalid_grant"});
  if (p === "/applications/@me" && method === "GET") return api.apps[who] ? J(200, api.apps[who]) : J(401, {});
  if (p === "/applications/@me" && method === "PATCH") {
    if (api.patch.status === 200) api.apps[who].interactions_endpoint_url = JSON.parse(init.body).interactions_endpoint_url;
    return J(api.patch.status, api.patch.status === 200 ? api.apps[who] : {message: "endpoint did not respond"});
  }
  if (p.startsWith("/users/@me/guilds")) return api.guilds[who] ? J(200, api.guilds[who]) : J(401, {});
  let m = p.match(/^\/guilds\/(\d+)\/channels$/);
  if (m) return CHANNELS[m[1]] ? J(200, CHANNELS[m[1]]) : J(403, {code: 50001});
  m = p.match(/^\/channels\/(\d+)$/);
  if (m && method === "GET") {
    if (api.chanStatus) return J(api.chanStatus, {});
    // 官方机器人只在 GUILD（和 GUILD2）里；别的频道看不到
    return CH_GUILD[m[1]] ? J(200, {id: m[1], guild_id: CH_GUILD[m[1]], type: m[1] === CH_VOICE ? 2 : 0}) : J(404, {code: 10003});
  }
  if (/^\/channels\/\d+\/messages$/.test(p)) return J(api.send.status, api.send.body);
  if (/^\/channels\/\d+\/messages\/\d+$/.test(p) && method === "PATCH") return J(200, {});
  if (p === "/users/@me") return J(200, {id: "987654321098765432", bot: true});
  return J(404, {});
};

const OFFICIAL = () => ({DISCORD: makeNs(), OFFICIAL_BOT_TOKEN: OFF_TOKEN, OFFICIAL_APP_ID: OFF_APP, OFFICIAL_CLIENT_SECRET: OFF_SECRET});
const req = (p, init = {}) => new Request(ORIGIN + p, init);
const get = (env, p) => worker.fetch(req(p), env);
const postJ = (env, p, body, auth) => worker.fetch(req(p, {method: "POST", body: JSON.stringify(body),
  headers: Object.assign({"content-type": "application/json"}, auth ? {Authorization: auth} : {})}), env);
const STATE = "0123456789abcdef0123456789abcdef";

function bundle(extra = {}) {
  return {v: 5, channel_id: CH, ttl_days: 14, match_id: "m1",
          message: {flags: 1 << 15, components: [{type: 17, components: [{type: 10, content: "hi"},
            {type: 1, components: [{type: 2, style: 2, label: "d", custom_id: "ss|{K}|0|d"}]}]}]},
          players: [{name: "A", short: "s", full: "f", png: ""}], labels: {}, ...extra};
}

async function link(env, state = STATE) {          // 走完 OAuth，返回 poll 的结果
  await get(env, `/discord/official/callback?code=abcdef123&state=${state}&guild_id=${GUILD2}`);
  return (await get(env, `/discord/official/poll?state=${state}`)).json();
}

const pass = [], fail = [];
async function t(name, fn) {
  reset();
  try { await fn(); pass.push(name); } catch (e) { fail.push([name, String(e && e.stack || e)]); }
}
function ok(c, m) { if (!c) throw new Error(m || "assert"); }

await t("ping_official_and_setup_v", async () => {
  let p = await (await get({DISCORD: makeNs()}, "/ping")).json();
  ok(p.official === false && p.setup_v === 1 && p.proto === 2, "self-hosted: " + JSON.stringify(p));
  p = await (await get(OFFICIAL(), "/ping")).json();
  ok(p.official === true && p.setup_v === 1 && p.proto === 2, "official: " + JSON.stringify(p));
  p = await (await get({}, "/ping")).json();
  ok(p.official === false && p.setup_v === 0, "no discord: " + JSON.stringify(p));
});

await t("setup_lists_guilds_channels_and_sets_endpoint", async () => {
  const env = {DISCORD: makeNs()};
  const r = await worker.fetch(req("/discord/setup", {method: "POST", headers: {Authorization: OWN}}), env);
  const j = await r.json();
  ok(r.status === 200 && j.ok && j.app_id === OWN_APP && j.bot_name === "My Bot", JSON.stringify(j));
  ok(j.endpoint_set === true && !("endpoint_error" in j), "endpoint set");
  const patch = calls.find(c => c.method === "PATCH");
  ok(patch && JSON.parse(patch.body).interactions_endpoint_url === ORIGIN + "/discord/interactions", "patched to this relay");
  ok(j.guilds.length === 2 && j.guilds[0].id === GUILD && j.guilds[0].name === "Tea", JSON.stringify(j.guilds));
  ok(JSON.stringify(j.guilds[0].channels) === JSON.stringify([{id: CH, name: "general"}, {id: "300000000000000005", name: "news"},
                                                               {id: "300000000000000003", name: "later"}]), "text + news channels by position");
  ok((await env.DISCORD.objs.get("apps").state.data.get("app:" + OWN_APP)) === PUB, "verify_key stored where /discord/post stores it");
  ok(calls.some(c => c.url.includes("/users/@me/guilds?limit=20")), "guild list capped at 20");
  // 已经是本中转：不再 PATCH
  calls = [];
  const j2 = await (await worker.fetch(req("/discord/setup", {method: "POST", headers: {Authorization: OWN}}), env)).json();
  ok(j2.endpoint_set === true && !calls.some(c => c.method === "PATCH"), "no second PATCH");
});

await t("setup_endpoint_failure_is_not_fatal_and_errors", async () => {
  const env = {DISCORD: makeNs()};
  api.patch = {status: 400};
  const j = await (await worker.fetch(req("/discord/setup", {method: "POST", headers: {Authorization: OWN}}), env)).json();
  ok(j.ok && j.endpoint_set === false && j.endpoint_error.startsWith("discord 400"), JSON.stringify(j));
  ok(j.guilds.length === 2, "still lists guilds");
  let r = await worker.fetch(req("/discord/setup", {method: "POST"}), env);
  ok(r.status === 401 && (await r.json()).error === "bad_token", "no token");
  r = await worker.fetch(req("/discord/setup", {method: "POST", headers: {Authorization: "Bot " + "z".repeat(30)}}), env);
  ok(r.status === 401 && (await r.json()).error === "bad_token", "Discord says 401");
  api.down = true;
  r = await worker.fetch(req("/discord/setup", {method: "POST", headers: {Authorization: OWN}}), env);
  ok(r.status === 502 && (await r.json()).error === "discord_unreachable", "unreachable");
  ok((await worker.fetch(req("/discord/setup", {method: "POST", headers: {Authorization: OWN}}), {})).status === 501, "no binding");
});

await t("official_not_enabled_on_self_hosted", async () => {
  const env = {DISCORD: makeNs()};
  for (const p of [`/discord/official/start?state=${STATE}`, `/discord/official/poll?state=${STATE}`]) {
    const r = await get(env, p);
    ok(r.status === 501 && (await r.json()).error === "official_not_enabled", p);
  }
  ok((await get(env, `/discord/official/callback?code=abcdef&state=${STATE}`)).status === 501, "callback");
  ok((await postJ(env, "/discord/official/channels", {key: "0".repeat(32)})).status === 501, "channels");
  const r = await postJ(env, "/discord/post", bundle(), "Link " + "a".repeat(32));
  ok(r.status === 501 && (await r.json()).error === "official_not_enabled", "Link on a self-hosted relay");
});

await t("official_start_redirects_to_discord", async () => {
  const env = OFFICIAL();
  const r = await get(env, `/discord/official/start?state=${STATE}`);
  ok(r.status === 302, "status " + r.status);
  const loc = new URL(r.headers.get("Location"));
  ok(loc.origin + loc.pathname === "https://discord.com/oauth2/authorize", loc.href);
  const q = Object.fromEntries(loc.searchParams);
  ok(q.client_id === OFF_APP && q.scope === "bot" && q.permissions === "52224" && q.response_type === "code" && q.state === STATE, JSON.stringify(q));
  ok(q.redirect_uri === ORIGIN + "/discord/official/callback", q.redirect_uri);
  ok(!loc.href.includes(OFF_SECRET) && !loc.href.includes(OFF_TOKEN), "no secrets in the URL");
  ok((await get(env, "/discord/official/start?state=xyz")).status === 400, "bad state");
});

await t("official_callback_trusts_only_the_exchanged_guild", async () => {
  const env = OFFICIAL();
  ok((await (await get(env, `/discord/official/poll?state=${STATE}`)).json()).pending === true, "pending before callback");
  const r = await get(env, `/discord/official/callback?code=abcdef123&state=${STATE}&guild_id=${GUILD2}`);
  const html = await r.text();
  ok(r.status === 200 && r.headers.get("content-type").startsWith("text/html"), "html page");
  ok(html.includes("已连接到") && html.includes("Connected to") && html.includes("Tea &lt;Party&gt;") && !html.includes("<Party>"), "escaped bilingual page");
  const tok = calls.find(c => c.url.endsWith("/oauth2/token"));
  const form = new URLSearchParams(tok.body);
  ok(tok.method === "POST" && form.get("code") === "abcdef123" && form.get("client_id") === OFF_APP && form.get("client_secret") === OFF_SECRET
     && form.get("redirect_uri") === ORIGIN + "/discord/official/callback" && form.get("grant_type") === "authorization_code", tok.body);
  const j = await (await get(env, `/discord/official/poll?state=${STATE}`)).json();
  ok(j.ok && /^[0-9a-f]{32}$/.test(j.key) && j.guild_id === GUILD && j.guild_name === "Tea <Party>", "guild from the token exchange, not the query: " + JSON.stringify(j));
  ok(JSON.stringify(j.channels.map(c => c.id)) === JSON.stringify([CH, "300000000000000005", "300000000000000003"]), "channels");
  ok(env.DISCORD.objs.get("link:" + j.key).state.alarm === null, "link is permanent");
  ok((await (await get(env, `/discord/official/poll?state=${STATE}`)).json()).pending === true, "taken once, then gone");
  // 同一个 state 再回调一次（取走之前）→ 不覆盖
  const S2 = "f".repeat(32);
  await get(env, `/discord/official/callback?code=abcdef123&state=${S2}`);
  const again = await get(env, `/discord/official/callback?code=abcdef999&state=${S2}`);
  ok(again.status === 409, "replayed state refused");
  ok(env.DISCORD.objs.get("st:" + S2).state.alarm === now + 3600000, "state result expires in an hour");
  now += 3600001;
  ok((await (await get(env, `/discord/official/poll?state=${S2}`)).json()).pending === true, "expired state result is gone");
});

await t("official_callback_failures", async () => {
  const env = OFFICIAL();
  let r = await get(env, `/discord/official/callback?error=access_denied&state=${STATE}`);
  ok(r.status === 200 && (await r.text()).includes("已取消"), "cancelled");
  ok((await get(env, `/discord/official/callback?code=abcdef&state=nope`)).status === 400, "bad state");
  api.token = {status: 400, body: {error: "invalid_grant"}};
  r = await get(env, `/discord/official/callback?code=abcdef123&state=${STATE}&guild_id=${GUILD}`);
  ok(r.status === 502, "exchange refused → no link (query guild_id ignored)");
  api.token = {status: 200, body: {access_token: "at"}};
  r = await get(env, `/discord/official/callback?code=abcdef123&state=${STATE}&guild_id=${GUILD}`);
  ok(r.status === 502, "no guild in the exchange → no link");
  ok(![...env.DISCORD.objs.keys()].some(k => k.startsWith("link:") && env.DISCORD.objs.get(k).state.data.size), "no link stored");
  ok((await (await get(env, `/discord/official/poll?state=${STATE}`)).json()).pending === true, "still pending");
});

await t("official_channels_by_key", async () => {
  const env = OFFICIAL();
  const {key} = await link(env);
  let r = await postJ(env, "/discord/official/channels", {key});
  let j = await r.json();
  ok(r.status === 200 && j.ok && j.guild_name === "Tea <Party>" && j.guild_id === GUILD && j.channels[0].id === CH, JSON.stringify(j));
  ok(calls.filter(c => c.url.includes("/guilds/")).every(c => c.who === "Bot " + OFF_TOKEN), "listed with the official bot");
  r = await postJ(env, "/discord/official/channels", {key: "0".repeat(32)});
  ok(r.status === 401 && (await r.json()).error === "bad_link", "unknown key");
  r = await postJ(env, "/discord/official/channels", {key: "nothex"});
  ok(r.status === 401, "malformed key");
});

await t("link_post_only_into_its_guild", async () => {
  const env = OFFICIAL();
  const {key} = await link(env);
  calls = [];
  let r = await postJ(env, "/discord/post", bundle(), "Link " + key);
  let j = await r.json();
  ok(r.status === 200 && j.ok && j.app_id === OFF_APP, JSON.stringify(j));
  const send = calls.find(c => c.url.endsWith("/messages"));
  ok(send && send.who === "Bot " + OFF_TOKEN, "sent with the official token");
  ok(calls[0].url.endsWith("/channels/" + CH) && calls[0].method === "GET", "channel checked first");
  const meta = env.DISCORD.objs.get("g:" + j.key).state.data.get("meta");
  ok(meta.guild === GUILD && meta.app === OFF_APP, "report remembers the guild");
  ok(!JSON.stringify([...env.DISCORD.objs.get("g:" + j.key).state.data.values()]).includes(OFF_TOKEN), "token never stored");
  // 另一个服务器的频道 → 403，什么都没发
  calls = [];
  r = await postJ(env, "/discord/post", bundle({channel_id: CH_OTHER, match_id: "m2"}), "Link " + key);
  ok(r.status === 403 && (await r.json()).error === "channel_not_linked", "other guild's channel");
  ok(!calls.some(c => c.url.endsWith("/messages")), "nothing sent");
  r = await postJ(env, "/discord/post", bundle({channel_id: "234567890123400000", match_id: "m3"}), "Link " + key);
  ok(r.status === 403 && (await r.json()).error === "channel_not_linked", "channel the bot can't see");
  r = await postJ(env, "/discord/post", bundle({match_id: "m4"}), "Link " + "0".repeat(32));
  ok(r.status === 401 && (await r.json()).error === "bad_link", "unknown key");
  r = await postJ(env, "/discord/post", bundle({match_id: "m5"}), "Link nothex");
  ok(r.status === 401 && (await r.json()).error === "bad_token", "malformed Link header");
  // 自带机器人照旧
  r = await postJ(env, "/discord/post", bundle({match_id: "m6"}), OWN);
  j = await r.json();
  ok(r.status === 200 && j.app_id === OWN_APP && env.DISCORD.objs.get("g:" + j.key).state.data.get("meta").guild === "", "Bot path unchanged");
});

await t("link_edit_and_players_check_the_caller", async () => {
  const env = OFFICIAL();
  const a = await link(env, STATE);
  api.token.body = {access_token: "at", guild: {id: GUILD2, name: "Other"}};
  const b = await link(env, "e".repeat(32));
  ok(b.guild_id === GUILD2, "second link to another guild");
  const posted = await (await postJ(env, "/discord/post", bundle(), "Link " + a.key)).json();
  ok(posted.ok, JSON.stringify(posted));
  const edit = (auth, extra = {}) => postJ(env, "/discord/edit", Object.assign({key: posted.key, channel_id: CH, message_id: posted.message_id,
    message: {components: [{type: 17, components: []}]}, card: Buffer.from("png").toString("base64"), players: []}, extra), auth);
  const players = auth => postJ(env, "/discord/players", {key: posted.key, channel_id: CH, message_id: posted.message_id,
    players: [{png: Buffer.from("png").toString("base64")}]}, auth);
  // 另一个服务器的 Link、拿官方 token 当 Bot、别人的机器人：都 403，数据不动
  for (const [who, auth] of [["other guild link", "Link " + b.key], ["official token as Bot", "Bot " + OFF_TOKEN], ["own bot", OWN]]) {
    let r = await edit(auth);
    ok(r.status === 403 && (await r.json()).error === "forbidden", "edit: " + who);
    r = await players(auth);
    ok(r.status === 403 && (await r.json()).error === "forbidden", "players: " + who);
  }
  ok(!env.DISCORD.objs.get("g:" + posted.key).state.data.get("meta").edited, "nothing edited");
  let r = await players("Link " + a.key);
  ok(r.status === 200 && (await r.json()).ok, "players with the same link");
  calls = [];
  r = await edit("Link " + a.key);
  ok(r.status === 200 && (await r.json()).ok, "edit with the same link");
  const patch = calls.find(c => c.method === "PATCH");
  ok(patch && patch.who === "Bot " + OFF_TOKEN, "edited with the official token");
  // Bot 发的战报：Link 不能改
  const own = await (await postJ(env, "/discord/post", bundle({match_id: "m9"}), OWN)).json();
  r = await postJ(env, "/discord/edit", {key: own.key, channel_id: CH, message_id: own.message_id,
    message: {components: []}, card: Buffer.from("png").toString("base64"), players: []}, "Link " + a.key);
  ok(r.status === 403, "Link cannot edit a self-bot report");
});

await t("link_voice_is_501", async () => {
  const env = OFFICIAL();
  const {key} = await link(env);
  const r = await postJ(env, "/discord/voice", {channel_id: CH_VOICE, match_id: "9001"}, "Link " + key);
  ok(r.status === 501 && (await r.json()).error === "official_no_voice", "voice needs your own bot");
  const r2 = await postJ(env, "/discord/voice", {channel_id: CH_VOICE, match_id: "9001"}, OWN);
  ok(r2.status === 200 && (await r2.json()).speak === true, "own bot still claims");
});

process.stdout.write(JSON.stringify({pass, fail}));
process.exit(fail.length ? 1 : 0);
