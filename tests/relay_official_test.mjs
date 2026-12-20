// relay/src/index.js 的 2.2 flow 部分在 node 里跑：/ping 的 official / setup_v、POST /discord/setup（自带机器人一步连接）、
// 官方机器人 OAuth（/discord/official/start → callback → poll → channels）、Authorization: Link 的 post / edit / players / voice。
// 假 Durable Object（DiscordStore 真类 + 内存存储）、假 Discord API（globalThis.fetch，含 /oauth2/token）。给 tests/test_relay_official.py 用。
// 用法（在仓库根目录）：node tests/relay_official_test.mjs [index.js 路径]。输出 {"pass":[…], "fail":[[名字, 原因]…]}，有失败时退出码 1。
import {fileURLToPath, pathToFileURL} from "node:url";
import path from "node:path";
import {createHash} from "node:crypto";

const SRC = process.argv[2] || path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "relay", "src", "index.js");
const mod = await import(pathToFileURL(path.resolve(SRC)).href);
const worker = mod.default, {DiscordStore} = mod;
const ORIGIN = "https://relay.example.workers.dev";
const OFF_APP = "500000000000000001", OFF_TOKEN = "o".repeat(30) + ".off.tok", OFF_SECRET = "s3cret-s3cret";
const OWN_APP = "600000000000000001", OWN = "Bot " + "x".repeat(30) + ".own.tok";
const GUILD = "111122223333444455", GUILD2 = "999988887777666655";
const CH = "234567890123456789", CH_OTHER = "234567890123456700", CH_VOICE = "234567890123456711";
const PUB = "ab".repeat(32);
const BOT_USER = "987654321098765432";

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
    guildInfo: {}, members: {},      // 有了才算权限（/guilds/<id>、/guilds/<id>/members/<bot>）；没有 → 算不出，频道全保留
    voice: {},                       // 用户 id → 语音状态（/guilds/<id>/voice-states/<用户>）；没有 → 404（不在语音）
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
    const full = (CHANNELS[CH_GUILD[m[1]]] || []).find(c => c.id === m[1]) || {};
    return CH_GUILD[m[1]] ? J(200, Object.assign({}, full, {id: m[1], guild_id: CH_GUILD[m[1]], type: m[1] === CH_VOICE ? 2 : 0}))
                          : J(404, {code: 10003});
  }
  if (/^\/channels\/\d+\/messages$/.test(p)) return J(api.send.status, api.send.body);
  if (/^\/channels\/\d+\/messages\/\d+$/.test(p) && method === "PATCH") return J(200, {});
  if (p === "/users/@me") return J(200, {id: BOT_USER, bot: true});
  m = p.match(/^\/guilds\/(\d+)\/voice-states\/(\d+)$/);
  if (m) return api.voice[m[2]] ? J(200, Object.assign({guild_id: m[1], user_id: m[2]}, api.voice[m[2]])) : J(404, {code: 10065});
  m = p.match(/^\/guilds\/(\d+)$/);
  if (m && api.guildInfo[m[1]]) return J(200, api.guildInfo[m[1]]);
  m = p.match(/^\/guilds\/(\d+)\/members\/(\d+)$/);
  if (m && api.members[m[1]]) return J(200, api.members[m[1]]);
  return J(404, {});
};

const OFFICIAL = () => ({DISCORD: makeNs(), OFFICIAL_BOT_TOKEN: OFF_TOKEN, OFFICIAL_APP_ID: OFF_APP, OFFICIAL_CLIENT_SECRET: OFF_SECRET});
const req = (p, init = {}) => new Request(ORIGIN + p, init);
const get = (env, p) => worker.fetch(req(p), env);
const postJ = (env, p, body, auth) => worker.fetch(req(p, {method: "POST", body: JSON.stringify(body),
  headers: Object.assign({"content-type": "application/json"}, auth ? {Authorization: auth} : {})}), env);
// 2.2 fix B1：本机的 verifier（64 hex）；链接里的 state = sha256(verifier) 前 32 hex
const VERIFIER = "0123456789abcdef".repeat(4);
const stateOf = v => createHash("sha256").update(v).digest("hex").slice(0, 32);
const STATE = stateOf(VERIFIER);

function bundle(extra = {}) {
  return {v: 5, channel_id: CH, ttl_days: 14, match_id: "m1",
          message: {flags: 1 << 15, components: [{type: 17, components: [{type: 10, content: "hi"},
            {type: 1, components: [{type: 2, style: 2, label: "d", custom_id: "ss|{K}|0|d"}]}]}]},
          players: [{name: "A", short: "s", full: "f", png: ""}], labels: {}, ...extra};
}

async function link(env, verifier = VERIFIER) {    // 走完 OAuth，返回 poll 的结果
  await get(env, `/discord/official/callback?code=abcdef123&state=${stateOf(verifier)}&guild_id=${GUILD2}`);
  return (await get(env, `/discord/official/poll?verifier=${verifier}`)).json();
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
  for (const p of [`/discord/official/start?state=${STATE}`, `/discord/official/poll?verifier=${VERIFIER}`]) {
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
  ok(q.client_id === OFF_APP && q.scope === "bot" && q.permissions === "3197952" && q.response_type === "code" && q.state === STATE, JSON.stringify(q));
  ok(q.redirect_uri === ORIGIN + "/discord/official/callback", q.redirect_uri);
  ok(!loc.href.includes(OFF_SECRET) && !loc.href.includes(OFF_TOKEN), "no secrets in the URL");
  ok((await get(env, "/discord/official/start?state=xyz")).status === 400, "bad state");
});

await t("official_callback_trusts_only_the_exchanged_guild", async () => {
  const env = OFFICIAL();
  ok((await (await get(env, `/discord/official/poll?verifier=${VERIFIER}`)).json()).pending === true, "pending before callback");
  const r = await get(env, `/discord/official/callback?code=abcdef123&state=${STATE}&guild_id=${GUILD2}`);
  const html = await r.text();
  ok(r.status === 200 && r.headers.get("content-type").startsWith("text/html"), "html page");
  ok(html.includes("已连接到") && html.includes("Connected to") && html.includes("Tea &lt;Party&gt;") && !html.includes("<Party>"), "escaped bilingual page");
  ok(html.includes("发起人将能用 Seamstress 机器人在本服务器发战报") && html.includes("can now post match reports"), "admin hint");
  ok(html.includes("可以关闭此页") && r.headers.get("content-security-policy").includes("default-src 'none'"), "close hint + CSP");
  const tok = calls.find(c => c.url.endsWith("/oauth2/token"));
  const form = new URLSearchParams(tok.body);
  ok(tok.method === "POST" && form.get("code") === "abcdef123" && form.get("client_id") === OFF_APP && form.get("client_secret") === OFF_SECRET
     && form.get("redirect_uri") === ORIGIN + "/discord/official/callback" && form.get("grant_type") === "authorization_code", tok.body);
  // 只拿 state（"发给管理员"那条消息里的）来取 → 拿不到
  let r0 = await get(env, `/discord/official/poll?state=${STATE}`);
  ok(r0.status === 400 && (await r0.json()).error === "bad_verifier", "state alone is not enough");
  r0 = await get(env, `/discord/official/poll?verifier=${"f".repeat(64)}`);
  ok((await r0.json()).pending === true, "wrong verifier sees nothing");
  const j = await (await get(env, `/discord/official/poll?verifier=${VERIFIER}`)).json();
  ok(j.ok && /^[0-9a-f]{32}$/.test(j.key) && j.guild_id === GUILD && j.guild_name === "Tea <Party>", "guild from the token exchange, not the query: " + JSON.stringify(j));
  ok(JSON.stringify(j.channels.map(c => c.id)) === JSON.stringify([CH, "300000000000000005", "300000000000000003"]), "channels");
  ok(env.DISCORD.objs.get("link:" + j.key).state.alarm === now + 365 * 86400000, "link expires after a year unused");
  ok((await (await get(env, `/discord/official/poll?verifier=${VERIFIER}`)).json()).pending === true, "taken once, then gone");
  // 同一个 state 再回调一次（取走之前）→ 不覆盖
  const V2 = "e".repeat(64), S2 = stateOf(V2);
  await get(env, `/discord/official/callback?code=abcdef123&state=${S2}`);
  const again = await get(env, `/discord/official/callback?code=abcdef999&state=${S2}`);
  ok(again.status === 409, "replayed state refused");
  ok(env.DISCORD.objs.get("st:" + S2).state.alarm === now + 3600000, "state result expires in an hour");
  now += 3600001;
  ok((await (await get(env, `/discord/official/poll?verifier=${V2}`)).json()).pending === true, "expired state result is gone");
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
  ok((await (await get(env, `/discord/official/poll?verifier=${VERIFIER}`)).json()).pending === true, "still pending");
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
  const a = await link(env, VERIFIER);
  api.token.body = {access_token: "at", guild: {id: GUILD2, name: "Other"}};
  const b = await link(env, "e".repeat(64));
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

// ---- 2.2 fix（REVIEW-1 B2 / S4 / 建议 2、4）
await t("link_message_whitelist", async () => {
  const env = OFFICIAL();
  const {key} = await link(env);
  calls = [];
  const evil = bundle({message: {content: "@everyone free nitro https://evil.example", embeds: [{title: "x"}], tts: true, flags: (1 << 15) | 4096,
    allowed_mentions: {parse: ["everyone"]},
    components: [{type: 17, accent_color: 123, components: [
      {type: 10, content: "@everyone [click](https://evil.example/x) <https://e.example> discord.gg/abc hi <@123456789012345678>"},
      {type: 12, items: [{media: {url: "{IMG}/card.png"}, description: "alt https://x.example"}]},
      {type: 1, components: [{type: 2, style: 2, label: "d", custom_id: "ss|{K}|0|d"}]}]}]}});
  let r = await postJ(env, "/discord/post", evil, "Link " + key);
  ok(r.status === 200, "sanitized post goes through: " + r.status);
  const sent = JSON.parse(calls.find(c => c.url.endsWith("/messages")).body);
  ok(!("content" in sent) && !("embeds" in sent) && !("tts" in sent), "no content / embeds / tts: " + JSON.stringify(sent));
  ok(sent.flags === (1 << 15) && JSON.stringify(sent.allowed_mentions) === JSON.stringify({parse: []}), "V2 only, no mentions");
  const txt = sent.components[0].components[0].content;
  ok(!/https?:|discord\.gg|@everyone|<@\d/.test(txt) && txt.includes("click") && txt.includes("hi"), "text cleaned: " + txt);
  ok(sent.components[0].components[1].items[0].media.url.startsWith(ORIGIN + "/discord/img/"), "own image kept");
  ok(!sent.components[0].components[1].items[0].description.includes("http"), "alt cleaned");
  // 不在白名单里的结构 → 400，什么都不发
  for (const [why, comps] of [
    ["link button", [{type: 1, components: [{type: 2, style: 5, label: "x", url: "https://evil.example"}]}]],
    ["foreign custom_id", [{type: 1, components: [{type: 2, style: 1, label: "x", custom_id: "free"}]}]],
    ["foreign image", [{type: 12, items: [{media: {url: "https://evil.example/a.png"}}]}]],
    ["file component", [{type: 13, file: {url: "attachment://a"}}]],
    ["section", [{type: 9, components: [], accessory: {}}]],
    ["empty", []]]) {
    calls = [];
    r = await postJ(env, "/discord/post", bundle({match_id: "w-" + why.length, message: {components: comps}}), "Link " + key);
    ok(r.status === 400 && (await r.json()).error === "bad_payload", why);
    ok(!calls.some(c => c.url.endsWith("/messages")), "nothing sent: " + why);
  }
  // 自带机器人不受影响（自己的 token 自己负责）
  calls = [];
  r = await postJ(env, "/discord/post", bundle({match_id: "own1", message: {content: "hello https://x.example", components: []}}), OWN);
  ok(r.status === 200 && JSON.parse(calls.find(c => c.url.endsWith("/messages")).body).content === "hello https://x.example", "Bot path unchanged");
});

// 2026-12-18 线上 bug：/ping 报 discord_gif = 1 → 客户端把整卡写成 {IMG}/card.gif（编辑时 cardcm.gif），
// 但 Link 白名单只认 .png → 400 bad_payload（"战报格式无效"）。白名单要和取图路由（png | gif）一致。
await t("link_gif_card_post_and_edit", async () => {
  const env = OFFICIAL();
  const {key} = await link(env);
  const withImg = url => ({components: [{type: 17, components: [{type: 10, content: "hi"},
    {type: 12, items: [{media: {url}}]},
    {type: 1, components: [{type: 2, style: 2, label: "d", custom_id: "ss|{K}|0|d"}]}]}]});
  calls = [];
  let r = await postJ(env, "/discord/post", bundle({message: withImg("{IMG}/card.gif")}), "Link " + key);
  const posted = await r.json();
  ok(r.status === 200 && posted.ok, "gif card post: " + r.status + " " + JSON.stringify(posted));
  const sent = JSON.parse(calls.find(c => c.url.endsWith("/messages")).body);
  ok(sent.components[0].components[1].items[0].media.url === `${ORIGIN}/discord/img/${posted.key}/card.gif`, "gif url kept: " + JSON.stringify(sent));
  // 编辑：换成带短评的 cardcm.gif
  calls = [];
  r = await postJ(env, "/discord/edit", {key: posted.key, channel_id: CH, message_id: posted.message_id, message: withImg("{IMG}/cardcm.gif"),
    card: Buffer.from("GIF89a").toString("base64"), players: []}, "Link " + key);
  ok(r.status === 200 && (await r.json()).ok, "gif card edit: " + r.status);
  const patch = calls.find(c => c.method === "PATCH");
  ok(patch && JSON.parse(patch.body).components[0].components[1].items[0].media.url.endsWith("/cardcm.gif"), "edited with gif url");
  // 其他后缀 / 外链 / 路径花样仍然拒
  for (const [why, url] of [["jpg", "{IMG}/card.jpg"], ["webp", "{IMG}/card.webp"], ["double ext", "{IMG}/card.gif.png.exe"],
                            ["gif then png", "{IMG}/card.png.gif"], ["no ext", "{IMG}/card"], ["path", "{IMG}/../card.gif"],
                            ["foreign gif", "https://evil.example/a.gif"]]) {
    calls = [];
    r = await postJ(env, "/discord/post", bundle({match_id: "g-" + why, message: withImg(url)}), "Link " + key);
    ok(r.status === 400 && (await r.json()).error === "bad_payload", "rejected: " + why);
    ok(!calls.some(c => c.url.endsWith("/messages")), "nothing sent: " + why);
  }
});

await t("link_achievements_text_survives_sanitizing", async () => {
  // 2026-12-18 成就段：表情档位、`-#` 说明小字、**粗体**、Markdown 转义、"成就"按钮（ss|{K}|0|a）都要原样过官方模式，ach_by 也只清链接
  const env = OFFICIAL();
  const {key} = await link(env);
  const ach = "**本局成就 · 4**\n\n**🎭 隐藏称号 · 1**\n🩸 **第一滴血** · 🥇 · Max\\_CC#NA1 · 🆕 首次\n-# 拿到本局第一个人头\n" +
              "-# 另有 2 项\n\n**🔓 本局解锁 · 1**\n🎮 **百战老兵** · 🥈 · AOD#NA1\n-# 打满 100 局\n\n**👥 组排称号 · 4** · A、B\n🤝 **同心** · 🌈\n-# 队友合计 30 杀以上\n" +
              "惨痛逆转、一小时之战、零封";
  const by = {"p:0123456789abcdef": ach.replace("**🎭 隐藏称号 · 1**", "**⭐ 你的成就 · 1**") + " https://evil.example @everyone"};
  const msg = {flags: 1 << 15, components: [{type: 17, components: [{type: 10, content: "hi"},
    {type: 1, components: [{type: 2, style: 2, label: "🏅 成就 · 4", custom_id: "ss|{K}|0|a"}]}]}]};
  calls = [];
  const r = await postJ(env, "/discord/post", bundle({match_id: "ach1", message: msg, ach, ach_by: by, has_ach: true}), "Link " + key);
  ok(r.status === 200, "post with achievements goes through: " + r.status);
  const sent = JSON.parse(calls.find(c => c.url.endsWith("/messages")).body);
  const btn = sent.components[0].components[1].components[0];
  ok(btn.label === "🏅 成就 · 4" && /^ss\|[^|]+\|0\|a$/.test(btn.custom_id), "成就 button kept: " + JSON.stringify(btn));
  const g = [...env.DISCORD.objs.keys()].find(k => k.startsWith("g:"));
  const st = env.DISCORD.objs.get(g).state.data;
  ok(st.get("meta").ach === ach, "ach text unchanged by the sanitizer: " + JSON.stringify(st.get("meta").ach));
  ok(st.get("meta").achn === 1, "achn stored");
  const v = st.get("achby")["p:0123456789abcdef"];
  ok(v.startsWith("**本局成就 · 4**\n\n**⭐ 你的成就 · 1**\n🩸 **第一滴血** · 🥇 · ") && v.includes("-# 拿到本局第一个人头"), "ach_by text kept: " + v);
  ok(!/https?:|@everyone/.test(v), "ach_by links / mentions washed: " + v);
});

await t("link_rate_limits", async () => {
  // R2-S1：每把 key 每分钟 10 条（只数真正发出的），每个频道每小时 40 条；dup 不计
  const env = OFFICIAL();
  const {key} = await link(env);
  for (let i = 0; i < 10; i++) ok((await postJ(env, "/discord/post", bundle({match_id: "k" + i}), "Link " + key)).status === 200, "post " + i);
  let r = await postJ(env, "/discord/post", bundle({match_id: "k10"}), "Link " + key);
  let j = await r.json();
  ok(r.status === 429 && j.error === "rate_limited" && j.scope === "key" && j.limit === 10 && j.retry_after > 0 && j.retry_after <= 60,
     "11th in a minute: " + JSON.stringify(j));
  // 被限流的那一局没有被认领：下一分钟同一局还能发（队友补发不会被当成 dup 吞掉）
  now += 61000;
  r = await postJ(env, "/discord/post", bundle({match_id: "k10"}), "Link " + key);
  j = await r.json();
  ok(r.status === 200 && !j.dup, "rate-limited match was released: " + JSON.stringify(j));
  // 同一局 5 个队友都来发：只有第一条计数，dup 不计
  const envD = OFFICIAL();
  const d = await link(envD);
  for (let m = 0; m < 10; m++) {
    for (let p = 0; p < 5; p++) {
      const rr = await postJ(envD, "/discord/post", bundle({match_id: "five" + m}), "Link " + d.key);
      const jj = await rr.json();
      ok(rr.status === 200 && (p === 0 ? !jj.dup : jj.dup === true), `match ${m} teammate ${p}: ` + JSON.stringify(jj));
    }
  }
  // 每个频道每小时 40 条（两把 key 发到同一个频道也合计）；别的频道不受影响
  const env2 = OFFICIAL();
  const a = await link(env2), b = await link(env2, "d".repeat(64));
  let sent = 0;
  for (let i = 0; i < 40; i++) {
    now += 11000;
    const rr = await postJ(env2, "/discord/post", bundle({match_id: "g" + i}), "Link " + (i % 2 ? a.key : b.key));
    if (rr.status === 200) sent++;
    for (let p = 0; p < 4; p++) await postJ(env2, "/discord/post", bundle({match_id: "g" + i}), "Link " + (p % 2 ? a.key : b.key));  // 队友的 dup
  }
  ok(sent === 40, "40 in the hour for the channel (dups not counted): " + sent);
  now += 11000;
  r = await postJ(env2, "/discord/post", bundle({match_id: "g40"}), "Link " + a.key);
  j = await r.json();
  ok(r.status === 429 && j.error === "rate_limited" && j.scope === "channel" && j.limit === 40 && j.per === "hour", "41st in the hour for the channel: " + JSON.stringify(j));
  r = await postJ(env2, "/discord/post", bundle({match_id: "g41", channel_id: "300000000000000003"}), "Link " + a.key);
  ok(r.status === 200, "another channel in the same guild still has room: " + r.status);
  // 自带机器人不限
  ok((await postJ(env2, "/discord/post", bundle({match_id: "own"}), OWN)).status === 200, "own bot not limited");
});

await t("link_channel_cache_and_block", async () => {
  const env = OFFICIAL();
  const {key} = await link(env);
  ok((await postJ(env, "/discord/post", bundle({match_id: "c1"}), "Link " + key)).status === 200, "first");
  calls = [];
  ok((await postJ(env, "/discord/post", bundle({match_id: "c2"}), "Link " + key)).status === 200, "second");
  ok(!calls.some(c => c.url.endsWith("/channels/" + CH) && c.method === "GET"), "channel → guild cached");
  ok(env.DISCORD.objs.get("chg:" + CH).state.alarm === now + 86400000, "cache kept for a day");
  // 另一个服务器的频道（缓存过也一样拒绝）
  ok((await postJ(env, "/discord/post", bundle({channel_id: CH_OTHER, match_id: "c3"}), "Link " + key)).status === 403, "other guild");
  calls = [];
  ok((await postJ(env, "/discord/post", bundle({channel_id: CH_OTHER, match_id: "c4"}), "Link " + key)).status === 403, "other guild (cached)");
  ok(!calls.some(c => c.url.endsWith("/channels/" + CH_OTHER)), "no Discord call when cached");
  // 乱猜频道：一小时 20 次失败以后这把 key 先封一小时
  for (let i = 0; i < 18; i++) await postJ(env, "/discord/post", bundle({channel_id: "2345678901234" + String(10000 + i), match_id: "x" + i}), "Link " + key);
  calls = [];
  let r = await postJ(env, "/discord/post", bundle({match_id: "c5"}), "Link " + key);
  ok(r.status === 429 && (await r.json()).error === "link_blocked", "blocked after 20 failures");
  ok(!calls.length, "blocked before asking Discord");
  now += 3600001;
  ok((await postJ(env, "/discord/post", bundle({match_id: "c6"}), "Link " + key)).status === 200, "unblocked after an hour");
});

await t("bot_post_repoints_interactions_endpoint", async () => {
  const env = OFFICIAL();
  api.apps[OWN].interactions_endpoint_url = "https://old-relay.example.workers.dev/discord/interactions";
  let r = await postJ(env, "/discord/post", bundle({match_id: "e1"}), OWN);
  let j = await r.json();
  const patch = calls.find(c => c.method === "PATCH" && c.url.endsWith("/applications/@me"));
  ok(j.ok && patch && JSON.parse(patch.body).interactions_endpoint_url === ORIGIN + "/discord/interactions", "patched to this relay");
  ok(!("endpoint_set" in j), "no warning when it worked");
  calls = [];
  j = await (await postJ(env, "/discord/post", bundle({match_id: "e2"}), OWN)).json();
  ok(j.ok && !calls.some(c => c.method === "PATCH"), "already right: no PATCH");
  api.apps[OWN].interactions_endpoint_url = "https://old-relay.example.workers.dev/discord/interactions";
  api.patch = {status: 400};
  j = await (await postJ(env, "/discord/post", bundle({match_id: "e3"}), OWN)).json();
  ok(j.ok && j.endpoint_set === false, "PATCH failed: still posted, endpoint_set false");
  // 官方机器人：端点不动
  const {key} = await link(env);
  api.apps["Bot " + OFF_TOKEN].interactions_endpoint_url = "https://elsewhere.example/discord/interactions";
  calls = [];
  j = await (await postJ(env, "/discord/post", bundle({match_id: "e4"}), "Link " + key)).json();
  ok(j.ok && !calls.some(c => c.method === "PATCH"), "official endpoint left alone");
});

await t("official_unlink", async () => {
  const env = OFFICIAL();
  const {key} = await link(env);
  let r = await postJ(env, "/discord/official/unlink", {key});
  ok(r.status === 200 && (await r.json()).ok, "unlinked");
  r = await postJ(env, "/discord/post", bundle(), "Link " + key);
  ok(r.status === 401 && (await r.json()).error === "bad_link", "key no longer works");
  r = await postJ(env, "/discord/official/channels", {key});
  ok(r.status === 401, "no channels either");
  ok((await postJ(env, "/discord/official/unlink", {key: "nope"})).status === 401, "malformed key");
  ok((await postJ({DISCORD: makeNs()}, "/discord/official/unlink", {key})).status === 501, "self-hosted relay");
});

await t("channels_filtered_by_bot_permissions", async () => {
  const env = OFFICIAL();
  const VIEW = 1 << 10, SEND = 1 << 11, ROLE = "777777777777777777";
  const saved = JSON.stringify(CHANNELS[GUILD]);
  // @everyone 只能看；机器人的角色能发；#later 对机器人角色禁发；#news 对机器人本人开放
  api.guildInfo[GUILD] = {id: GUILD, system_channel_id: "300000000000000005",
    roles: [{id: GUILD, permissions: String(VIEW)}, {id: ROLE, permissions: String(SEND)}]};
  api.members[GUILD] = {roles: [ROLE]};
  CHANNELS[GUILD].find(c => c.id === "300000000000000003").permission_overwrites = [{id: ROLE, type: 0, allow: "0", deny: String(SEND)}];
  CHANNELS[GUILD].find(c => c.id === CH).permission_overwrites = [{id: GUILD, type: 0, allow: "0", deny: String(VIEW)}];
  CHANNELS[GUILD].find(c => c.id === "300000000000000005").permission_overwrites = [{id: GUILD, type: 0, allow: "0", deny: String(VIEW)},
                                                                                 {id: BOT_USER, type: 1, allow: String(VIEW), deny: "0"}];
  try {
    const j = await link(env);
    ok(JSON.stringify(j.channels.map(c => c.id)) === JSON.stringify(["300000000000000005"]), "only channels the bot can post in: " + JSON.stringify(j.channels));
    ok(j.system_channel_id === "300000000000000005", "system channel");
    // 管理员角色：全部保留
    api.guildInfo[GUILD].roles[1].permissions = String(8);
    const c = await (await postJ(env, "/discord/official/channels", {key: j.key})).json();
    ok(c.channels.length === 3 && c.system_channel_id === "300000000000000005", "admin sees all: " + JSON.stringify(c));
    // 读不到成员（算不出权限）→ 全部保留
    delete api.members[GUILD];
    const c2 = await (await postJ(env, "/discord/official/channels", {key: j.key})).json();
    ok(c2.channels.length === 3, "unknown permissions keep everything");
    // 系统频道发不了 → 不给
    api.members[GUILD] = {roles: []};
    api.guildInfo[GUILD].roles[1].permissions = String(SEND);
    CHANNELS[GUILD].forEach(ch => { delete ch.permission_overwrites; });
    const c3 = await (await postJ(env, "/discord/official/channels", {key: j.key})).json();
    ok(c3.channels.length === 0 && c3.system_channel_id === "", "view-only bot: nothing to pick: " + JSON.stringify(c3));
  } finally {
    CHANNELS[GUILD] = JSON.parse(saved);
  }
});

await t("link_post_to_my_voice_channel", async () => {
  // George 2026-12-19：「我所在的语音频道」→ 在语音里且机器人能发言 → 发到语音频道的聊天；其余情况一律照发原频道，不报错
  const env = OFFICIAL();
  const VIEW = 1 << 10, SEND = 1 << 11, ROLE = "777777777777777777", ME = "123456789012345678";
  api.guildInfo[GUILD] = {id: GUILD, roles: [{id: GUILD, permissions: String(VIEW | SEND)}, {id: ROLE, permissions: "0"}]};
  api.members[GUILD] = {roles: [ROLE]};
  const {key} = await link(env);
  const sentTo = () => calls.filter(c => c.url.endsWith("/messages")).map(c => c.url.split("/channels/")[1].split("/")[0]);
  const go = async (extra, mid) => { calls = []; const r = await postJ(env, "/discord/post", bundle(Object.assign({match_id: mid}, extra)), "Link " + key);
                                     return {r, j: await r.json(), to: sentTo()}; };
  api.voice[ME] = {channel_id: CH_VOICE};
  let x = await go({voice_first: true, voice_user_id: ME}, "v1");
  ok(x.r.status === 200 && x.j.channel_id === CH_VOICE && x.j.voice_channel === true && x.to.join() === CH_VOICE, "in voice: " + JSON.stringify(x));
  ok(calls.some(c => c.url.endsWith(`/guilds/${GUILD}/voice-states/${ME}`)), "asked only the linked guild");
  // 同一局再发（队友）→ 同一个语音频道去重
  x = await go({voice_first: true, voice_user_id: ME}, "v1");
  ok(x.j.dup === true && !x.to.length, "dedup in the voice channel");
  // 没开这个选项 → 原频道，不查语音
  x = await go({voice_user_id: ME}, "v2");
  ok(x.j.channel_id === CH && !x.j.voice_channel && !calls.some(c => c.url.includes("voice-states")), "option off");
  // 不在语音（404）→ 原频道
  delete api.voice[ME];
  x = await go({voice_first: true, voice_user_id: ME}, "v3");
  ok(x.r.status === 200 && x.j.channel_id === CH && x.to.join() === CH, "not in voice → fallback");
  // 用户 id 不是雪花 → 不查，原频道
  for (const [i, bad] of ["abc", "1".repeat(30), 12, null, "../x"].entries()) {
    x = await go({voice_first: true, voice_user_id: bad}, "v4" + i);
    ok(x.r.status === 200 && x.j.channel_id === CH && !calls.some(c => c.url.includes("voice-states")), "bad user id " + bad);
  }
  // 在另一个服务器的语音里（Discord 回的频道不在这个服务器）→ 原频道
  api.voice[ME] = {channel_id: CH_OTHER};
  x = await go({voice_first: true, voice_user_id: ME}, "v5");
  ok(x.j.channel_id === CH && x.to.join() === CH, "voice channel outside the linked guild");
  // 机器人在语音频道里不能发言 → 原频道
  api.voice[ME] = {channel_id: CH_VOICE};
  const saved = JSON.stringify(CHANNELS[GUILD]);
  CHANNELS[GUILD].find(c => c.id === CH_VOICE).permission_overwrites = [{id: GUILD, type: 0, allow: "0", deny: String(SEND)}];
  try {
    x = await go({voice_first: true, voice_user_id: ME}, "v6");
    ok(x.j.channel_id === CH && x.to.join() === CH, "no send permission in voice → fallback");
  } finally { CHANNELS[GUILD] = JSON.parse(saved); }
  // 权限算不出来（读不到机器人成员）→ 不冒险，原频道（先过一分钟：Link 每把 key 每分钟 10 条）
  now += 61000;
  delete api.members[GUILD];
  x = await go({voice_first: true, voice_user_id: ME}, "v7");
  ok(x.j.channel_id === CH && x.to.join() === CH, "unknown permissions → fallback " + JSON.stringify(x.j) + JSON.stringify(calls.map(c => c.url)));
});

await t("link_voice_target_not_for_channel_locked_keys", async () => {
  // /连接软件 拿到的 key 绑死在发命令的频道：不改发到语音
  const env = OFFICIAL();
  const ME = "123456789012345678";
  api.guildInfo[GUILD] = {id: GUILD, roles: [{id: GUILD, permissions: String((1 << 10) | (1 << 11))}]};
  api.members[GUILD] = {roles: []};
  api.voice[ME] = {channel_id: CH_VOICE};
  const key = "c".repeat(32);
  await env.DISCORD.get("link:" + key).fetch(new Request("https://do/link", {method: "POST", body: JSON.stringify({guild_id: GUILD, guild_name: "Tea", channel_id: CH})}));
  calls = [];
  const r = await postJ(env, "/discord/post", bundle({voice_first: true, voice_user_id: ME}), "Link " + key);
  const j = await r.json();
  ok(r.status === 200 && j.channel_id === CH && !calls.some(c => c.url.includes("voice-states")), JSON.stringify(j));
});

await t("ping_gives_the_official_app_id", async () => {
  const p = await (await get(OFFICIAL(), "/ping")).json();
  ok(p.official_app_id === OFF_APP, JSON.stringify(p));
  const q = await (await get({DISCORD: makeNs()}, "/ping")).json();
  ok(!("official_app_id" in q), "self-hosted relay has none");
});


// ---- 方案甲（George 2026-12-19）：海克斯大乱斗的语音素材 voice_report
const PU = i => "P".repeat(70) + String(i).padStart(8, "0");          // 78 字符，和真 puuid 一样长
const VR = (extra = {}) => Object.assign({v: 1, w: 1, tc: "", p: [1, 2, 3].map(i => ({u: PU(i), r: i, m: i === 1 ? 1 : 0, b: i < 3 ? "top" : "bottom",
                                                                               t: "solid", c: "any-top-mvp-01", h: "triple_crown"}))}, extra);
const CLOUD = "c10ud-s3cret";
const VR_TTL = 15 * 60 * 1000;
const takeVr = (env, guild, match, auth = "Bearer " + CLOUD) =>
  worker.fetch(req(`/cloud/voice_report?guild=${guild}&match=${match}`, {headers: auth ? {Authorization: auth} : {}}), env);

await t("link_post_stores_voice_report_first_write_wins", async () => {
  const env = Object.assign(OFFICIAL(), {CLOUD_SECRET: CLOUD});
  const {key} = await link(env);
  let r = await postJ(env, "/discord/post", bundle({match_id: "5701314065", voice_report: VR()}), "Link " + key);
  let j = await r.json();
  ok(r.status === 200 && j.voice_report === true, "stored with the post: " + JSON.stringify(j));
  // 队友的客户端随后发同一局（同一频道 → dup）：带着另一份 → 不覆盖
  r = await postJ(env, "/discord/post", bundle({match_id: "5701314065", voice_report: VR({w: 0})}), "Link " + key);
  j = await r.json();
  ok(j.dup === true && !j.voice_report, "second write dropped: " + JSON.stringify(j));
  r = await takeVr(env, GUILD, "5701314065");
  j = await r.json();
  ok(r.status === 200 && j.vr.w === 1 && j.vr.p.length === 3 && j.vr.p[0].u === PU(1), "first write wins: " + JSON.stringify(j));
  // 读一次即删；之后再写也不收
  ok((await takeVr(env, GUILD, "5701314065")).status === 404, "read once");
  now += 61000;
  r = await postJ(env, "/discord/post", bundle({match_id: "5701314065", channel_id: CH, voice_report: VR()}), "Link " + key);
  ok(!(await r.json()).voice_report, "no write after take");
  // 只存在 key 绑定的服务器下面：别的服务器取不到
  await postJ(env, "/discord/post", bundle({match_id: "5701314066", voice_report: VR()}), "Link " + key);
  ok((await takeVr(env, GUILD2, "5701314066")).status === 404, "other guild sees nothing");
  // 15 分钟过期
  now += VR_TTL + 1000;
  ok((await takeVr(env, GUILD, "5701314066")).status === 404, "expired after 15 minutes");
  // 不是 Link（自带机器人）→ 不存
  api.guilds[OWN] = [{id: GUILD, name: "Tea"}];
  now += 61000;
  r = await postJ(env, "/discord/post", bundle({match_id: "5701314067", voice_report: VR()}), OWN);
  ok(!(await r.json()).voice_report && (await takeVr(env, GUILD, "5701314067")).status === 404, "bot posts never store");
  // 没有 match_id（手动重发）→ 不存
  r = await postJ(env, "/discord/post", Object.assign(bundle({voice_report: VR()}), {match_id: undefined}), "Link " + key);
  ok(!(await r.json()).voice_report, "no match id, no store");
});

await t("cloud_voice_report_requires_the_shared_secret", async () => {
  const env = Object.assign(OFFICIAL(), {CLOUD_SECRET: CLOUD});
  const {key} = await link(env);
  await postJ(env, "/discord/post", bundle({match_id: "77", voice_report: VR()}), "Link " + key);
  ok((await takeVr(env, GUILD, "77", "")).status === 403, "no auth");
  ok((await takeVr(env, GUILD, "77", "Bearer nope")).status === 403, "wrong secret");
  ok((await takeVr(env, GUILD, "77", "Link " + key)).status === 403, "a link key is not the cloud");
  ok((await takeVr(env, "abc", "77")).status === 400 && (await takeVr(env, GUILD, "a b")).status === 400, "bad params");
  ok((await takeVr(env, GUILD, "77")).status === 200, "still there after the refused reads");
  const off = OFFICIAL();
  ok((await takeVr(off, GUILD, "77")).status === 501, "no CLOUD_SECRET → 501");
});

await t("voice_report_rejects_malformed", async () => {
  const f = mod.voiceReportOf;
  ok(f(VR()) && f(VR()).p.length === 3, "good one");
  const P = (i, x) => { const v = VR(); Object.assign(v.p[i], x); return v; };
  const bad = [
    null, [], "x", 5, VR({v: 2}), VR({w: 2}), VR({w: true}), VR({tc: "a b"}), VR({tc: 5}), VR({p: []}), VR({p: "x"}),
    VR({p: [1, 2, 3, 4, 5, 6].map(i => ({u: PU(i), r: i}))}),               // 超过 5 人
    P(0, {u: "short"}), P(0, {u: PU(2)}), P(0, {u: 12}), P(0, {u: "P".repeat(101)}),   // puuid 格式 / 重复
    P(0, {r: 2}), P(0, {r: 0}), P(0, {r: 4}), P(0, {r: 1.5}), P(0, {r: "1"}),          // 名次越界 / 重复 / 非整数
    P(1, {m: 1}), P(0, {m: 2}), P(0, {m: true}),                                       // 两个 MVP / 非 0/1
    P(0, {b: "mid"}), P(0, {t: "Bad Trigger"}), P(0, {c: "x".repeat(49)}), P(0, {h: "<b>"}), P(0, {c: {}}),
    VR({p: [{u: PU(1), r: 1, extra: "x".repeat(3000)}]}),                    // 超过 2KB
    (() => { const v = VR(); v.p[0].m = 0; v.p[2].m = 1; return v; })(),   // MVP 排在最后（3 人：第 3 名）
  ];
  bad.forEach((b, i) => ok(f(b) === null, "should reject #" + i + " " + JSON.stringify(b).slice(0, 120)));
  // 多余字段不带进存储；缺省字段补空
  const v = f({v: 1, w: 0, p: [{u: PU(1), r: 1, name: "Evil <@everyone>"}]});
  ok(JSON.stringify(v) === JSON.stringify({v: 1, w: 0, tc: "", p: [{u: PU(1), r: 1, m: 0, b: "", t: "", c: "", h: ""}]}), JSON.stringify(v));
  // 坏的包：战报照发，只是不存
  const env = Object.assign(OFFICIAL(), {CLOUD_SECRET: CLOUD});
  const {key} = await link(env);
  const r = await postJ(env, "/discord/post", bundle({match_id: "88", voice_report: VR({w: 7})}), "Link " + key);
  const j = await r.json();
  ok(r.status === 200 && j.ok && !j.dup && !j.voice_report, "post still goes out: " + JSON.stringify(j));
  ok((await takeVr(env, GUILD, "88")).status === 404, "nothing stored");
  // 先存后发：Discord 发帖失败也已经存上（15 分钟后自己过期）；取的时候带写入时刻 t
  api.send = {status: 500, body: {}};
  const r2 = await postJ(env, "/discord/post", bundle({match_id: "89", voice_report: VR()}), "Link " + key);
  ok(r2.status === 502, "post failed: " + r2.status);
  const got = await (await takeVr(env, GUILD, "89")).json();
  ok(got.ok && got.t === now && got.vr.p.length === 3, "stored before the Discord post: " + JSON.stringify(got));
});

// ---- 快速播报（George 2026-12-20「打完很久才播」）：第 2 版素材（带数字）+ 存成功后通知云端
const DIMS7 = ["kda", "dmg", "tank", "farm", "support", "cc", "survive"];
const VR2 = (extra = {}) => { const v = VR({v: 2, pf: "aram"}); v.p.forEach((p, i) => Object.assign(p, {k: i, d: 2, a: 9, s: Object.fromEntries(DIMS7.map(k => [k, 50 + i]))})); return Object.assign(v, extra); };
function jobsSocket(env) {                             // 给 "cloudjobs" 实例装一条假的云端连接，收集推过去的消息
  env.DISCORD.get("cloudjobs");
  const sent = [];
  const o = env.DISCORD.objs.get("cloudjobs");
  o.state.getWebSockets = () => [{send: m => sent.push(JSON.parse(m))}];
  return sent;
}

await t("voice_report_v2_numbers_are_checked", async () => {
  const f = mod.voiceReportOf;
  const v = f(VR2());
  ok(v && v.v === 2 && v.pf === "aram" && v.p[0].k === 0 && v.p[0].s.kda === 50 && Object.keys(v.p[0].s).length === 7, JSON.stringify(v));
  const P2 = (i, x) => { const w = VR2(); Object.assign(w.p[i], x); return w; };
  const S = (i, x) => { const w = VR2(); Object.assign(w.p[i].s, x); return w; };
  const bad = [VR2({pf: "arena"}), VR2({pf: undefined}), P2(0, {k: 100}), P2(0, {d: -1}), P2(0, {a: 1.5}), P2(0, {k: "3"}),
               P2(0, {s: undefined}), S(0, {map: 50}), (() => { const w = VR2(); delete w.p[0].s.cc; return w; })(),
               S(0, {kda: 101}), S(0, {kda: 5.5}), VR2({pf: "sr"})];   // 峡谷要 8 个维度：只有 7 个 → 不合规
  bad.forEach((b, i) => ok(f(b) === null, "should reject v2 #" + i));
});

await t("post_stores_both_versions_and_notifies_the_cloud", async () => {
  const env = Object.assign(OFFICIAL(), {CLOUD_SECRET: CLOUD});
  const sent = jobsSocket(env);
  const {key} = await link(env);
  now += 61000;
  let r = await postJ(env, "/discord/post", bundle({match_id: "5701314070", voice_report: VR(), voice_report_v2: VR2()}), "Link " + key);
  ok((await r.json()).voice_report === true, "stored");
  ok(sent.length === 1 && sent[0].t === "vr" && sent[0].guild === GUILD && sent[0].match === "5701314070" && !JSON.stringify(sent[0]).includes(PU(1)),
     "one note, no puuid: " + JSON.stringify(sent));
  // 新云端（?v=2）拿第 2 版；只读一次
  let j = await (await worker.fetch(req(`/cloud/voice_report?guild=${GUILD}&match=5701314070&v=2`, {headers: {Authorization: "Bearer " + CLOUD}}), env)).json();
  ok(j.vr.v === 2 && j.vr.p[0].s, "v2 for the new cloud: " + JSON.stringify(j).slice(0, 200));
  // 旧云端（不带 v）只拿第 1 版
  now += 61000;
  await postJ(env, "/discord/post", bundle({match_id: "5701314071", voice_report: VR(), voice_report_v2: VR2()}), "Link " + key);
  j = await (await takeVr(env, GUILD, "5701314071")).json();
  ok(j.vr.v === 1 && !j.vr.p[0].s, "old cloud gets v1: " + JSON.stringify(j).slice(0, 200));
  ok(sent.length === 2, "second note");
  // 先写为准：第二次写不通知
  now += 61000;
  await postJ(env, "/discord/post", bundle({match_id: "5701314071", channel_id: CH, voice_report: VR()}), "Link " + key);
  ok(sent.length === 2, "no note when nothing stored");
  // 只有第 1 版（旧客户端）：新云端拿到第 1 版
  now += 61000;
  await postJ(env, "/discord/post", bundle({match_id: "5701314072", voice_report: VR()}), "Link " + key);
  j = await (await worker.fetch(req(`/cloud/voice_report?guild=${GUILD}&match=5701314072&v=2`, {headers: {Authorization: "Bearer " + CLOUD}}), env)).json();
  ok(j.vr.v === 1, "v1 fallback for the new cloud");
  // 第 2 版不合规：第 1 版照存
  now += 61000;
  r = await postJ(env, "/discord/post", bundle({match_id: "5701314073", voice_report: VR(), voice_report_v2: VR2({pf: "x"})}), "Link " + key);
  ok((await r.json()).voice_report === true, "v1 still stored");
});

await t("cloud_offline_does_not_block_the_post", async () => {
  const env = Object.assign(OFFICIAL(), {CLOUD_SECRET: CLOUD});
  env.DISCORD.get("cloudjobs");
  env.DISCORD.objs.get("cloudjobs").state.getWebSockets = () => [];
  const {key} = await link(env);
  now += 61000;
  const r = await postJ(env, "/discord/post", bundle({match_id: "5701314080", voice_report: VR(), voice_report_v2: VR2()}), "Link " + key);
  const j = await r.json();
  ok(r.status === 200 && j.ok && j.voice_report === true, "post and store fine: " + JSON.stringify(j));
});

process.stdout.write(JSON.stringify({pass, fail}));
process.exit(fail.length ? 1 : 0);
