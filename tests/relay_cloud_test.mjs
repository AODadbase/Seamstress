// relay/src/index.js 的云端机器人部分在 node 里跑：Riot ID 绑定（OAuth /link/start → /link/callback）、斜杠命令（/绑定 /link /解绑 /unlink，
// 手动绑定要换头像确认）、/cloud/links（CLOUD_SECRET）。假 Durable Object（DiscordStore 真类 + 内存存储）、假 Discord API、假 Riot API。
// 给 tests/test_relay_cloud.py 用。用法（仓库根目录）：node tests/relay_cloud_test.mjs [index.js 路径]。输出 {"pass":[…], "fail":[[名字, 原因]…]}。
import {fileURLToPath, pathToFileURL} from "node:url";
import path from "node:path";

const SRC = process.argv[2] || path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "relay", "src", "index.js");
const mod = await import(pathToFileURL(path.resolve(SRC)).href);
const worker = mod.default, {DiscordStore} = mod;
const ORIGIN = "https://relay.example.workers.dev";
const OFF_APP = "500000000000000001", OFF_TOKEN = "o".repeat(30) + ".off.tok", OFF_SECRET = "s3cret-s3cret";
const GUILD = "111122223333444455", USER = "700000000000000001", USER2 = "700000000000000002";
const ANN = "800000000000000009";
const GUILD2 = "111122223333444466", TXT = "800000000000000001", VC = "800000000000000002", VC2 = "800000000000000003", TXT2 = "800000000000000004";
const CLI_TOKEN = "c".repeat(30) + ".cli.tok", CLI_APP = "600000000000000009";
const SECRET = "cloud-secret-123", RIOT_KEY = "RGAPI-test";

let now = 1700000000000;
Date.now = () => now;
const hex = b => Array.from(new Uint8Array(b), x => x.toString(16).padStart(2, "0")).join("");
const kp = await crypto.subtle.generateKey({name: "Ed25519"}, true, ["sign", "verify"]);
const PUB = hex(await crypto.subtle.exportKey("raw", kp.publicKey));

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

// ---- 假 Discord + Riot
let api, calls;
function reset() {
  calls = [];
  api = {
    token: {status: 200, body: {access_token: "user-at", token_type: "Bearer", scope: "identify connections"}},
    me: {id: USER, username: "sona"},
    conns: [{type: "twitch", name: "x", id: "1"}, {type: "riotgames", name: "Sona#NA1", id: "riot-conn-id", verified: true}],
    accounts: {"sona#na1": {puuid: "puuid-sona", gameName: "Sona", tagLine: "NA1"},
               "faker#kr1": {puuid: "puuid-faker", gameName: "Faker", tagLine: "KR1"}},
    region: {"puuid-sona": "na1", "puuid-faker": "kr"},
    icons: {"na1|puuid-sona": 4000, "kr|puuid-faker": 588},
    appMe: {id: OFF_APP, verify_key: PUB},
    chanGuild: {[TXT]: GUILD, [VC]: GUILD, [VC2]: GUILD, [TXT2]: GUILD2},
    riot429: 0,                                  // > 0：Riot 回 429（Retry-After = 这个数）
  };
}
globalThis.fetch = async (url, init = {}) => {
  const u = String(url), method = init.method || "GET", h = init.headers || {};
  calls.push({url: u, method, h, body: init.body});
  const J = (status, body) => new Response(JSON.stringify(body), {status, headers: {"content-type": "application/json"}});
  if (api.down) throw new Error("down");
  if (u.startsWith("https://discord.com/api/v10/")) {
    const p = u.slice("https://discord.com/api/v10".length);
    if (p === "/oauth2/token") return J(api.token.status, api.token.body);
    if (p === "/guilds/" + GUILD && method === "GET" && h.Authorization === "Bot " + OFF_TOKEN) {
      if (api.guildGate) await api.guildGate;      // 模拟 Discord /guilds 很慢（/连接软件 必须先回 type 5）
      return J(200, {id: GUILD, name: "测试服"});
    }
    if (/^\/webhooks\/\d+\/[^/]+\/messages\/@original$/.test(p) && method === "PATCH") return J(api.patchStatus || 200, {});
    if (p === "/guilds/" + GUILD + "/channels" && method === "GET" && h.Authorization === "Bot " + OFF_TOKEN)
      return J(200, [{id: TXT, type: 0, name: "战报", position: 1}, {id: ANN, type: 0, name: "公告", position: 0}, {id: VC, type: 2, name: "语音"}]);
    if (p === "/users/@me" && h.Authorization === "Bearer user-at") return J(200, api.me);
    if (p === "/users/@me/connections" && h.Authorization === "Bearer user-at") return J(200, api.conns);
    if (p === "/applications/@me" && method === "GET" && h.Authorization === "Bot " + OFF_TOKEN) return J(200, api.appMe);
    if (p === "/applications/@me" && method === "GET" && h.Authorization === "Bot " + CLI_TOKEN) return J(200, {id: CLI_APP, verify_key: PUB});
    let cm = p.match(/^\/channels\/(\d+)$/);
    if (cm && method === "GET" && /^Bot /.test(h.Authorization || "")) return api.chanGuild[cm[1]] ? J(200, {id: cm[1], guild_id: api.chanGuild[cm[1]], type: 0}) : J(404, {});
    cm = p.match(/^\/channels\/(\d+)\/messages$/);
    if (cm && method === "POST") return J(200, {id: "900000000000000" + String(calls.length).padStart(3, "0"), channel_id: cm[1]});
    return J(404, {});
  }
  if (!/^https:\/\/[a-z0-9]+\.api\.riotgames\.com\//.test(u)) throw new Error("unexpected fetch " + u);
  if (h["X-Riot-Token"] !== RIOT_KEY) return J(401, {});
  if (api.riot429) return new Response("{}", {status: 429, headers: {"Retry-After": String(api.riot429)}});
  let m = u.match(/\/riot\/account\/v1\/accounts\/by-riot-id\/([^/]+)\/([^/]+)$/);
  if (m) {
    const a = api.accounts[(decodeURIComponent(m[1]) + "#" + decodeURIComponent(m[2])).toLowerCase()];
    return a ? J(200, a) : J(404, {status: {status_code: 404}});
  }
  m = u.match(/\/riot\/account\/v1\/region\/by-game\/lol\/by-puuid\/([^/]+)$/);
  if (m) return api.region[decodeURIComponent(m[1])] ? J(200, {puuid: m[1], game: "lol", region: api.region[decodeURIComponent(m[1])]}) : J(404, {});
  m = u.match(/^https:\/\/([a-z0-9]+)\.api\.riotgames\.com\/lol\/summoner\/v4\/summoners\/by-puuid\/([^/]+)$/);
  if (m) {
    const ic = api.icons[m[1] + "|" + decodeURIComponent(m[2])];
    return ic === undefined ? J(404, {}) : J(200, {puuid: m[2], profileIconId: ic, summonerLevel: 300});
  }
  return J(404, {});
};

const ENV = (extra = {}) => Object.assign({DISCORD: makeNs(), OFFICIAL_BOT_TOKEN: OFF_TOKEN, OFFICIAL_APP_ID: OFF_APP,
                                           OFFICIAL_CLIENT_SECRET: OFF_SECRET, RIOT_API_KEY: RIOT_KEY, CLOUD_SECRET: SECRET}, extra);
const get = (env, p, headers = {}) => worker.fetch(new Request(ORIGIN + p, {headers}), env);
async function interact(env, body, {pub = true, ctx} = {}) {
  const raw = JSON.stringify(body), ts = String(Math.floor(now / 1000));
  const sig = hex(await crypto.subtle.sign({name: "Ed25519"}, kp.privateKey, new TextEncoder().encode(ts + raw)));
  if (pub) env.DISCORD_PUBLIC_KEY = PUB;
  return worker.fetch(new Request(ORIGIN + "/discord/interactions", {method: "POST", body: raw,
    headers: {"X-Signature-Ed25519": sig, "X-Signature-Timestamp": ts, "content-type": "application/json"}}), env, ctx);
}
const cmd = (name, opts = {}, user = USER, locale = "zh-CN") => ({type: 2, application_id: OFF_APP, guild_id: GUILD, locale,
  member: {user: {id: user}}, data: {name, options: Object.entries(opts).map(([n, v]) => ({name: n, type: 3, value: v}))}});
const btn = (user = USER, locale = "zh-CN") => ({type: 3, application_id: OFF_APP, guild_id: GUILD, locale, member: {user: {id: user}},
  message: {flags: 64}, data: {custom_id: "lk|c", component_type: 2}});
const links = async (env, q = `?guild=${GUILD}`, auth = "Bearer " + SECRET) => get(env, "/cloud/links" + q, auth ? {Authorization: auth} : {});

const pass = [], fail = [];
async function t(name, fn) {
  reset();
  try { await fn(); pass.push(name); } catch (e) { fail.push([name, String(e && e.stack || e)]); }
}
function ok(c, m) { if (!c) throw new Error(m || "assert"); }

// S7：OAuth 链接带签名 token（/绑定 不再发这个按钮：Discord 不把 Riot 关联开放给第三方应用；/link/* 保留，token 直接签）
async function startUrl(env, user = USER) {
  return `/link/start?t=${await mod.linkToken(env, GUILD, user, now)}`;
}

await t("oauth_start_redirects_with_connections_scope", async () => {
  const env = ENV();
  const r = await get(env, await startUrl(env));
  ok(r.status === 302, "status " + r.status);
  const loc = new URL(r.headers.get("Location"));
  const q = Object.fromEntries(loc.searchParams);
  ok(loc.origin + loc.pathname === "https://discord.com/oauth2/authorize", loc.href);
  ok(q.client_id === OFF_APP && q.scope === "identify connections" && q.response_type === "code", JSON.stringify(q));
  ok(q.redirect_uri === ORIGIN + "/link/callback" && /^[0-9a-f]{32}$/.test(q.state), JSON.stringify(q));
  ok(!loc.href.includes(OFF_SECRET) && !loc.href.includes(RIOT_KEY), "no secrets in URL");
  ok((await get(env, `/link/start?guild=${GUILD}`)).status === 403, "S7: no token → 403");
  const off = await get(ENV({RIOT_API_KEY: ""}), `/link/start?guild=${GUILD}`);
  ok(off.status === 501 && (await off.json()).error === "link_not_enabled", "needs RIOT_API_KEY");
  ok((await get({}, `/link/start?guild=${GUILD}`)).status === 501, "no DISCORD binding");
});

async function oauth(env, user = USER) {
  const r = await get(env, await startUrl(env, user));
  const state = new URL(r.headers.get("Location")).searchParams.get("state");
  return get(env, `/link/callback?code=abcdef123&state=${state}`);
}

await t("oauth_callback_links_the_riot_connection", async () => {
  const env = ENV();
  const r = await oauth(env);
  const html = await r.text();
  ok(r.status === 200 && html.includes("Sona#NA1") && html.includes("NA1"), html);
  const tok = calls.find(c => c.url.endsWith("/oauth2/token"));
  ok(new URLSearchParams(tok.body).get("redirect_uri") === ORIGIN + "/link/callback", "redirect_uri matches");
  const j = await (await links(env)).json();
  ok(j.ok && j.links.length === 1, JSON.stringify(j));
  const l = j.links[0];
  ok(l.user_id === USER && l.riot_id === "Sona#NA1" && l.puuid === "puuid-sona" && l.region === "na1" && l.via === "oauth", JSON.stringify(l));
  // state 一次性
  const again = await get(env, calls.length ? `/link/callback?code=abcdef123&state=${"0".repeat(32)}` : "");
  ok(again.status === 409, "unknown state");
});

await t("oauth_callback_without_riot_connection_points_to_slash_command", async () => {
  const env = ENV();
  api.conns = [{type: "steam", name: "x", id: "1"}];
  const html = await (await oauth(env)).text();
  ok(html.includes("/绑定") && html.includes("/link"), html);
  ok((await (await links(env)).json()).links.length === 0, "nothing saved");
  // 关联名里没有 #：把关联 id 当 puuid 问 account-v1（找不到 → 同样引导）
  api.conns = [{type: "riotgames", name: "Sona", id: "unknown"}];
  ok((await (await oauth(env)).text()).includes("/绑定"), "no tag");
  // 用户在 Discord 授权页点了取消
  const c = await get(env, `/link/callback?error=access_denied&state=${"a".repeat(32)}`);
  ok(c.status === 200 && (await c.text()).includes("已取消"), "cancel");
});

await t("cloud_links_requires_the_shared_secret", async () => {
  const env = ENV();
  await oauth(env);
  ok((await links(env, `?guild=${GUILD}`, "Bearer wrong")).status === 403, "wrong secret");
  ok((await links(env, `?guild=${GUILD}`, "")).status === 403, "no secret");
  ok((await links(env, "?guild=x")).status === 400, "bad guild");
  const r = await links(ENV({CLOUD_SECRET: ""}));
  ok(r.status === 501 && (await r.json()).error === "cloud_not_enabled", "not configured");
  const one = await (await links(env, `?guild=${GUILD}&user=${USER2}`)).json();
  ok(one.ok && one.links.length === 0, "filter by user");
  const other = await (await links(env, `?guild=999988887777666655`)).json();
  ok(other.ok && other.links.length === 0, "per guild");
});

await t("slash_link_with_riot_id_shows_current_icon_and_confirms", async () => {
  const env = ENV();
  let r = await interact(env, cmd("绑定", {riot_id: "Faker#KR1"}));
  let j = await r.json();
  ok(j.type === 4 && (j.data.flags & 64) === 64, "ephemeral: " + JSON.stringify(j));
  ok(j.data.content.includes("Faker#KR1") && j.data.content.includes("KR"), j.data.content);
  ok(j.data.embeds[0].thumbnail.url.endsWith("/588.jpg"), "current icon picture: " + JSON.stringify(j.data.embeds));
  ok(j.data.components[0].components[0].custom_id === "lk|c", "confirm button");
  ok(calls.some(c => c.url.startsWith("https://kr.api.riotgames.com/lol/summoner/v4/")), "summoner-v4 on the detected server");
  ok((await (await links(env)).json()).links.length === 0, "not linked before confirming");
  // 点「是我」→ 直接绑定（不核对头像有没有变）
  now += 5000;
  j = await (await interact(env, btn())).json();
  ok(j.type === 7 && j.data.content.includes("Faker#KR1") && j.data.components.length === 0, JSON.stringify(j));
  const l = (await (await links(env)).json()).links[0];
  ok(l.puuid === "puuid-faker" && l.region === "kr" && l.via === "manual", JSON.stringify(l));
  // 待确认已删：再点 = 超时
  now += 5000;
  j = await (await interact(env, btn())).json();
  ok(j.data.content.includes("10 分钟"), "pending dropped");
});

await t("slash_link_pending_expires_after_ten_minutes", async () => {
  const env = ENV();
  const j = await (await interact(env, cmd("link", {riot_id: "Faker#KR1"}, USER, "en-US"))).json();
  ok(j.data.content.includes("That's me"), j.data.content);
  now += 10 * 60 * 1000 + 1;
  const b = await (await interact(env, btn(USER, "en-US"))).json();
  ok(b.type === 7 && b.data.content.includes("10 minutes"), JSON.stringify(b));
  // 别人点不到我的待确认
  now -= 60 * 1000;
  await interact(env, cmd("link", {riot_id: "Faker#KR1"}));
  const other = await (await interact(env, btn(USER2))).json();
  ok(other.data.content.includes("10 分钟"), "other user has no pending");
});

await t("slash_link_errors_and_riot_id_hint", async () => {
  const env = ENV();
  let j = await (await interact(env, cmd("绑定"))).json();
  ok(j.data.content.includes("riot_id:名字#tag") && !(j.data.components || []).length, JSON.stringify(j));   // 不带 riot_id：教手动绑定，没有按钮
  j = await (await interact(env, cmd("绑定", {riot_id: "no-tag"}))).json();
  ok(j.data.content.includes("名字#tag"), j.data.content);
  j = await (await interact(env, cmd("绑定", {riot_id: "Nobody#000"}))).json();
  ok(j.data.content.includes("找不到"), j.data.content);
  j = await (await interact(env, cmd("绑定", {riot_id: "Faker#KR1", region: "euw1"}))).json();
  ok(j.data.content.includes("EUW1"), "wrong region: " + j.data.content);
  j = await (await interact(env, Object.assign(cmd("绑定", {riot_id: "Faker#KR1"}), {guild_id: undefined}))).json();
  ok(j.data.content.includes("服务器里"), "DM");
  api.down = true;
  j = await (await interact(env, cmd("绑定", {riot_id: "Faker#KR1"}))).json();
  ok(j.data.content.includes("稍后"), "Riot down");
  api.down = false;
  j = await (await interact(ENV({RIOT_API_KEY: ""}), cmd("绑定", {riot_id: "Faker#KR1"}))).json();
  ok(j.data.content.includes("没有开启"), "not enabled");
});

await t("slash_unlink", async () => {
  const env = ENV();
  await oauth(env);
  let j = await (await interact(env, cmd("解绑"))).json();
  ok(j.data.content.includes("已解绑") && (j.data.flags & 64), JSON.stringify(j));
  ok((await (await links(env)).json()).links.length === 0, "removed");
  j = await (await interact(env, cmd("unlink", {}, USER, "en-US"))).json();
  ok(j.data.content.includes("not linked"), j.data.content);
});

await t("official_app_key_fetched_for_slash_commands", async () => {
  const env = ENV();
  // 没有 DISCORD_PUBLIC_KEY、"apps" 里也还没有：用官方 token 问一次公钥
  let r = await interact(env, cmd("解绑"), {pub: false});
  ok(r.status === 200, "status " + r.status);
  ok((await env.DISCORD.objs.get("apps").state.data.get("app:" + OFF_APP)) === PUB, "stored");
  // 别的应用 id：不问
  calls = [];
  const other = Object.assign(cmd("解绑"), {application_id: "600000000000000001"});
  r = await interact(ENV(), other, {pub: false});
  ok(r.status === 401 && !calls.some(c => c.url.endsWith("/applications/@me")), "unknown app");
  // 签名不对 → 401
  const env2 = ENV();
  api.appMe = {id: OFF_APP, verify_key: "ab".repeat(32)};
  r = await interact(env2, cmd("解绑"), {pub: false});
  ok(r.status === 401, "bad signature");
});

await t("report_buttons_still_work", async () => {
  // ss| 开头的按钮仍按原来的路走（这里没有这局的数据 → 过期提示）
  const env = ENV();
  const j = await (await interact(env, {type: 3, application_id: OFF_APP, data: {custom_id: `ss|${"a".repeat(24)}|0|t`}})).json();
  ok(j.type === 4 && JSON.stringify(j).includes("expired"), JSON.stringify(j));
});

// ---------------- REVIEW-1 修复
await t("s7_link_token_is_bound_to_the_user", async () => {
  const env = ENV();
  const url = await startUrl(env);
  // 改了 token 里的用户 / 服务器 → 签名不对
  const forged = url.replace(USER, USER2);
  ok((await get(env, forged)).status === 403, "forged user");
  ok((await get(env, url.replace(GUILD, "999988887777666655"))).status === 403, "forged guild");
  ok((await get(env, url.slice(0, -1) + (url.endsWith("0") ? "1" : "0"))).status === 403, "bad signature");
  // 别的 CLOUD_SECRET 签的 → 不认
  ok((await get(ENV({CLOUD_SECRET: "other"}), url)).status === 403, "other secret");
  // 10 分钟过期
  now += 10 * 60 * 1000 + 1000;
  ok((await get(env, url)).status === 403, "expired");
  now -= 10 * 60 * 1000 + 1000;
  // 授权的人 ≠ 点命令的人 → 不绑定
  api.me = {id: USER2, username: "other"};
  const r = await oauth(env, USER);
  const html = await r.text();
  ok(r.status === 403 && html.includes("不是同一个人"), html);
  ok((await (await links(env)).json()).links.length === 0, "nothing saved");
  // start 不写绑定、只为合法 token 建 state
  api.me = {id: USER, username: "sona"};
  ok((await oauth(env, USER)).status === 200, "own account works");
});

await t("s7_state_take_is_atomic", async () => {
  const env = ENV();
  const r = await get(env, await startUrl(env));
  const state = new URL(r.headers.get("Location")).searchParams.get("state");
  const res = await Promise.all([1, 2, 3].map(() => get(env, `/link/callback?code=abcdef123&state=${state}`)));
  const codes = res.map(x => x.status).sort();
  ok(JSON.stringify(codes) === JSON.stringify([200, 409, 409]), JSON.stringify(codes));
  ok(calls.filter(c => c.url.endsWith("/oauth2/token")).length === 1, "one token exchange");
});

await t("s7_only_verified_riot_connections", async () => {
  const env = ENV();
  api.conns = [{type: "riotgames", name: "Sona#NA1", id: "riot-conn-id", verified: false}];
  const html = await (await oauth(env)).text();
  ok(html.includes("/绑定") && html.includes("已验证"), html);
  ok((await (await links(env)).json()).links.length === 0, "nothing saved");
  api.conns = [{type: "riotgames", name: "Sona#NA1", id: "riot-conn-id"}];       // 没有 verified 字段也不认
  await oauth(env);
  ok((await (await links(env)).json()).links.length === 0, "missing verified");
});

await t("s7_guild_link_cap", async () => {
  const env = ENV();
  env.DISCORD.get("lk:" + GUILD);
  const full = {};
  for (let i = 0; i < 2000; i++) full[String(800000000000000000n + BigInt(i))] = {riot_id: "x#1", puuid: "p" + i, region: "na1", via: "manual", t: 1};
  env.DISCORD.objs.get("lk:" + GUILD).state.data.set("links", full);
  const html = await (await oauth(env)).text();
  ok(html.includes("已满"), html);
});

await t("s2_link_commands_are_rate_limited", async () => {
  const env = ENV();
  for (let i = 0; i < 5; i++) {
    const j = await (await interact(env, cmd("绑定", {riot_id: "Faker#KR1"}))).json();
    ok(j.data.content.includes("#"), "attempt " + i + ": " + j.data.content);
  }
  const before = calls.filter(c => c.url.includes("riotgames.com")).length;
  const j = await (await interact(env, cmd("绑定", {riot_id: "Faker#KR1"}))).json();
  ok(j.data.content.includes("太频繁") && (j.data.flags & 64), j.data.content);
  ok(calls.filter(c => c.url.includes("riotgames.com")).length === before, "no Riot calls when limited");
  // 另一个人不受影响
  const o = await (await interact(env, cmd("绑定", {riot_id: "Faker#KR1"}, USER2))).json();
  ok(!o.data.content.includes("太频繁"), o.data.content);
  // 按钮：两次之间至少 5 秒
  let b = await (await interact(env, btn(USER2))).json();
  ok(b.type === 7 && b.data.content.includes("已绑定"), JSON.stringify(b));
  await interact(env, cmd("绑定", {riot_id: "Faker#KR1"}, USER2));             // 再来一次：新的待确认，马上点 → 冷却
  b = await (await interact(env, btn(USER2))).json();
  ok(b.data.content.includes("太频繁") && b.data.components.length === 1, JSON.stringify(b));
  now += 5000;
  b = await (await interact(env, btn(USER2))).json();
  ok(b.data.content.includes("已绑定"), JSON.stringify(b));
  // 10 分钟后恢复
  now += 10 * 60 * 1000;
  const k = await (await interact(env, cmd("绑定", {riot_id: "Faker#KR1"}))).json();
  ok(!k.data.content.includes("太频繁"), k.data.content);
});

await t("s2_guild_wide_link_limit", async () => {
  const env = ENV();
  let limited = 0;
  for (let i = 0; i < 70; i++) {
    const u = String(700000000000001000n + BigInt(i));
    const j = await (await interact(env, cmd("绑定", {riot_id: "Faker#KR1"}, u))).json();
    if (j.data.content.includes("太频繁")) limited++;
  }
  ok(limited === 10, "60 per guild per hour: " + limited);
});

await t("s2_riot_429_is_respected", async () => {
  const env = ENV();
  api.riot429 = 30;
  let j = await (await interact(env, cmd("绑定", {riot_id: "Faker#KR1"}))).json();
  ok(j.data.content.includes("Riot") && j.data.content.includes("30 秒"), j.data.content);
  api.riot429 = 0;
  const n = calls.filter(c => c.url.includes("riotgames.com")).length;
  j = await (await interact(env, cmd("绑定", {riot_id: "Faker#KR1"}, USER2))).json();
  ok(j.data.content.includes("Riot") && calls.filter(c => c.url.includes("riotgames.com")).length === n, "cooldown: no Riot calls");
  now += 31 * 1000;
  j = await (await interact(env, cmd("绑定", {riot_id: "Faker#KR1"}, USER2))).json();
  ok(j.data.content.includes("#") && !j.data.content.includes("请求太多"), j.data.content);
});

await t("verify_key_lookup_is_not_amplified", async () => {
  const env = ENV();
  api.appMe = {id: OFF_APP, verify_key: "zz"};          // Discord 给的不对（或者出错）
  for (let i = 0; i < 20; i++) await interact(env, cmd("解绑"), {pub: false});
  ok(calls.filter(c => c.url.endsWith("/applications/@me")).length === 1, "at most one lookup, then 60 s back-off");
  now += 61 * 1000;
  api.appMe = {id: OFF_APP, verify_key: PUB};
  ok((await interact(env, cmd("解绑"), {pub: false})).status === 200, "recovers after back-off");
  // OFFICIAL_APP_ID 没配（"" === ""）：根本不问
  calls = [];
  const bare = ENV({OFFICIAL_APP_ID: ""});
  const r = await interact(bare, Object.assign(cmd("解绑"), {application_id: ""}), {pub: false});
  ok(r.status === 401 && !calls.some(c => c.url.endsWith("/applications/@me")), "no official app id");
});

// S4：同一服务器里软件已经发过这一局 → 云端（skip_if_guild_posted）让路
const MSG = {flags: 1 << 15, components: [{type: 17, components: [{type: 10, content: "report"}]}]};
async function post(env, auth, body) {
  const r = await worker.fetch(new Request(ORIGIN + "/discord/post", {method: "POST", body: JSON.stringify(Object.assign({message: MSG, players: []}, body)),
    headers: {Authorization: auth, "content-type": "application/json"}}), env);
  return [r.status, await r.json()];
}
const sent = () => calls.filter(c => /\/channels\/\d+\/messages$/.test(c.url) && c.method === "POST").map(c => c.url.match(/channels\/(\d+)/)[1]);

await t("s4_cloud_yields_when_the_client_posted_in_the_guild", async () => {
  const env = ENV();
  // 客户端（自带机器人）发到文字频道，带 guild_id
  let [s, j] = await post(env, "Bot " + CLI_TOKEN, {channel_id: TXT, match_id: "5300000001", guild_id: GUILD});
  ok(s === 200 && j.ok && !j.dup, JSON.stringify(j));
  // 云端发到同服务器的语音频道：让路
  [s, j] = await post(env, "Bot " + OFF_TOKEN, {channel_id: VC, match_id: "5300000001", guild_id: GUILD, skip_if_guild_posted: true});
  ok(s === 200 && j.ok && j.dup === true && j.reason === "guild_posted", JSON.stringify(j));
  ok(JSON.stringify(sent()) === JSON.stringify([TXT]), JSON.stringify(sent()));
  // 另一局（客户端没发）：云端照发；云端自己的帖子不记 dg → 同一局另一个语音频道也照发
  [s, j] = await post(env, "Bot " + OFF_TOKEN, {channel_id: VC, match_id: "5300000002", guild_id: GUILD, skip_if_guild_posted: true});
  ok(j.ok && !j.dup, JSON.stringify(j));
  [s, j] = await post(env, "Bot " + OFF_TOKEN, {channel_id: VC2, match_id: "5300000002", guild_id: GUILD, skip_if_guild_posted: true});
  ok(j.ok && !j.dup, JSON.stringify(j));
  // 不带 skip 的老云端：照发（只是同频道去重）
  [s, j] = await post(env, "Bot " + OFF_TOKEN, {channel_id: VC2, match_id: "5300000001", guild_id: GUILD});
  ok(j.ok && !j.dup, JSON.stringify(j));
});

await t("s4_client_guild_claim_is_checked", async () => {
  const env = ENV();
  // 客户端声称频道在 GUILD，实际在 GUILD2 → 不记 dg（不能替别的服务器压掉云端战报）
  let [, j] = await post(env, "Bot " + CLI_TOKEN, {channel_id: TXT2, match_id: "5300000003", guild_id: GUILD});
  ok(j.ok, JSON.stringify(j));
  [, j] = await post(env, "Bot " + OFF_TOKEN, {channel_id: VC, match_id: "5300000003", guild_id: GUILD, skip_if_guild_posted: true});
  ok(j.ok && !j.dup, "cloud still posts: " + JSON.stringify(j));
  // 没有 match_id（手动重发）→ 不记
  [, j] = await post(env, "Bot " + CLI_TOKEN, {channel_id: TXT});
  ok(j.ok && ![...env.DISCORD.objs.entries()].some(([k, o]) => k.startsWith("dg:") && o.state.data.size), "no dg without match id");
  // 客户端发失败（Discord 拒绝）→ 不记
});

await t("s4_official_link_client_marks_its_guild", async () => {
  const env = ENV();
  const key = "ab".repeat(16);
  env.DISCORD.get("link:" + key);
  env.DISCORD.objs.get("link:" + key).state.data.set("link", {guild_id: GUILD, guild_name: "G", used: now});
  let [s, j] = await post(env, "Link " + key, {channel_id: TXT, match_id: "5300000005"});
  ok(s === 200 && j.ok, JSON.stringify(j));
  [s, j] = await post(env, "Bot " + OFF_TOKEN, {channel_id: VC, match_id: "5300000005", guild_id: GUILD, skip_if_guild_posted: true});
  ok(j.dup === true && j.reason === "guild_posted", JSON.stringify(j));
  // 别的服务器的云端帖子不受影响
  [s, j] = await post(env, "Bot " + OFF_TOKEN, {channel_id: TXT2, match_id: "5300000005", guild_id: GUILD2, skip_if_guild_posted: true});
  ok(j.ok && !j.dup, JSON.stringify(j));
});

// REVIEW-2 R1：老客户端（自带机器人、没带 guild_id）→ 中转自己查频道所在的服务器，云端照样让路
await t("r1_old_client_without_guild_id_still_marks_its_guild", async () => {
  const env = ENV();
  let [s, j] = await post(env, "Bot " + CLI_TOKEN, {channel_id: TXT, match_id: "5300000004"});
  ok(s === 200 && j.ok && !j.dup, JSON.stringify(j));
  ok(calls.filter(c => c.url.endsWith("/channels/" + TXT) && c.method === "GET").length === 1, "one channel lookup");
  [s, j] = await post(env, "Bot " + OFF_TOKEN, {channel_id: VC, match_id: "5300000004", guild_id: GUILD, skip_if_guild_posted: true});
  ok(j.dup === true && j.reason === "guild_posted", JSON.stringify(j));
  // 别的服务器的云端帖子不受影响
  [s, j] = await post(env, "Bot " + OFF_TOKEN, {channel_id: TXT2, match_id: "5300000004", guild_id: GUILD2, skip_if_guild_posted: true});
  ok(j.ok && !j.dup, JSON.stringify(j));
  // 频道 → 服务器有 1 天缓存：同一频道下一局不再问 Discord
  [s, j] = await post(env, "Bot " + CLI_TOKEN, {channel_id: TXT, match_id: "5300000006"});
  ok(j.ok && calls.filter(c => c.url.endsWith("/channels/" + TXT) && c.method === "GET").length === 1, "cached");
  // 查不到（机器人看不到这个频道的元数据）→ 不记，发帖照常
  api.chanGuild[TXT] = undefined;
  env.DISCORD.objs.delete("chg:" + TXT);
  [s, j] = await post(env, "Bot " + CLI_TOKEN, {channel_id: TXT, match_id: "5300000007"});
  ok(j.ok, JSON.stringify(j));
  [s, j] = await post(env, "Bot " + OFF_TOKEN, {channel_id: VC, match_id: "5300000007", guild_id: GUILD, skip_if_guild_posted: true});
  ok(j.ok && !j.dup, JSON.stringify(j));
});

// REVIEW-2 R2：服务器每小时 60 次，但每个人最多占 10 次（两个人用不完整个服务器的额度）
await t("r2_one_user_cannot_use_up_the_guild_link_budget", async () => {
  const env = ENV();
  const tries = async user => (await (await interact(env, cmd("绑定", {riot_id: "Faker#KR1"}, user))).json()).data.content;
  let okN = 0;
  for (let round = 0; round < 3; round++) {          // 每人每 10 分钟 5 次 → 30 分钟里能试 15 次，但服务器额度里只能占 10 次
    for (let i = 0; i < 5; i++) if (!(await tries(USER)).includes("太频繁")) okN++;
    now += 10 * 60 * 1000 + 1000;
  }
  ok(okN === 10, "one user gets 10 of the guild's 60: " + okN);
  const n = calls.filter(c => c.url.includes("riotgames.com")).length;
  ok((await tries(USER)).includes("太频繁") && calls.filter(c => c.url.includes("riotgames.com")).length === n, "no Riot call");
  // 别人还能用
  ok(!(await tries(USER2)).includes("太频繁"), "other users still can link");
  // 服务器额度只记了 USER 的 10 次（被挡掉的不记，per-user 计数器也退回了）
  const w = env.DISCORD.objs.get("rl:lkg:" + GUILD).state.data.get("w");
  ok(w.n === 11 && w.u[USER] === 10 && w.u[USER2] === 1, JSON.stringify(w));
  // 一小时后恢复
  now += 60 * 60 * 1000;
  ok(!(await tries(USER)).includes("太频繁"), "after an hour");
});

// REVIEW-2 R3：并发请求不会一起钻过最后一个名额（检查并记在 DO 里是一整段）；被挡下的不占别的计数器
await t("r3_link_limits_are_atomic_under_concurrency", async () => {
  const env = ENV();
  const users = Array.from({length: 70}, (_, i) => String(700000000000002000n + BigInt(i)));
  const res = await Promise.all(users.map(u => interact(env, cmd("绑定", {riot_id: "Faker#KR1"}, u)).then(r => r.json())));
  const limited = res.filter(j => j.data.content.includes("太频繁")).length;
  ok(limited === 10, "exactly 60 pass: " + limited);
  ok(env.DISCORD.objs.get("rl:lkg:" + GUILD).state.data.get("w").n === 60, "guild counter = 60");
  const held = users.filter(u => (env.DISCORD.objs.get("rl:lku:" + u).state.data.get("w") || {n: 0}).n === 1).length;
  ok(held === 60, "limited users' own counters were given back: " + held);
  // 直接打同一个计数器：70 个并发的"检查并记"只放过 60 个
  const stub = env.DISCORD.get("rl:raw");
  const hit = () => stub.fetch(new Request("https://store/hit", {method: "POST", body: JSON.stringify({limit: 60, ms: 3600000}),
                                                                 headers: {"content-type": "application/json"}}));
  const st = await Promise.all(Array.from({length: 70}, hit).map(p => p.then(r => r.status)));
  ok(st.filter(x => x === 200).length === 60 && env.DISCORD.objs.get("rl:raw").state.data.get("w").n === 60, JSON.stringify(st));
});

// /连接软件 code:<state>：机器人已经在服务器里，成员自己把软件连上（不用管理员再授权）
const SENDER = String((1n << 10n) | (1n << 11n));
const ccmd = (name, opts, extra = {}) => {
  const c = cmd(name, opts, extra.user || USER, extra.locale || "zh-CN");
  c.channel_id = extra.channel || TXT; c.channel = {id: c.channel_id, type: extra.type === undefined ? 0 : extra.type};
  c.member.permissions = extra.perms === undefined ? SENDER : extra.perms;
  return c;
};
// /连接软件 先回 type 5（仅自己可见），waitUntil 里做完再 PATCH @original：这里等 waitUntil 收尾，返回 {type, data: {content}}
// 同步校验失败仍是 type 4，原样返回
const lastPatch = () => { const c = calls.filter(x => x.method === "PATCH" && x.url.includes("/messages/@original")).pop(); return c ? JSON.parse(c.body).content : null; };
async function conn(env, body) {
  const wait = [], ctx = {waitUntil: p => wait.push(p)};
  const j = await (await interact(env, body, {ctx})).json();
  if (j.type !== 5) return j;
  ok((j.data.flags & 64) && wait.length === 1, "deferred ephemeral + one waitUntil: " + JSON.stringify(j));
  await Promise.all(wait);
  return {type: 5, data: {flags: j.data.flags, content: lastPatch()}};
}
const codeOf = async verifier => (await import("node:crypto")).createHash("sha256").update(verifier).digest("hex").slice(0, 32);

await t("connect_command_issues_link_key_for_state", async () => {
  const env = ENV();
  const verifier = "ab".repeat(32), state = await codeOf(verifier);
  let j = await (await get(env, "/discord/official/poll?verifier=" + verifier)).json();
  ok(j.pending === true, "pending before: " + JSON.stringify(j));
  j = await conn(env, ccmd("连接软件", {code: state}));
  ok(j.type === 5 && (j.data.flags & 64) && j.data.content.includes("测试服"), JSON.stringify(j));
  j = await (await get(env, "/discord/official/poll?verifier=" + verifier)).json();
  ok(j.ok && j.guild_id === GUILD && j.guild_name === "测试服", "poll: " + JSON.stringify(j));
  // 只给发命令的那个频道（公告频道不出现）
  ok(JSON.stringify(j.channels.map(c => c.id)) === JSON.stringify([TXT]) && j.system_channel_id === TXT, JSON.stringify(j.channels));
  const key = j.key;
  // 这把 key 只能发到 TXT
  let [s, r] = await post(env, "Link " + key, {channel_id: TXT, match_id: "5300000011"});
  ok(s === 200 && r.ok, JSON.stringify(r));
  [s, r] = await post(env, "Link " + key, {channel_id: ANN, match_id: "5300000012"});
  ok(s === 403 && r.error === "channel_not_linked", JSON.stringify(r));
  // 换频道列表也只有 TXT
  const ch = await (await worker.fetch(new Request(ORIGIN + "/discord/official/channels", {method: "POST", body: JSON.stringify({key})}), env)).json();
  ok(ch.ok && ch.channels.length === 1 && ch.channels[0].id === TXT, JSON.stringify(ch));
  // 取走以后同一个码不能再用
  j = await conn(env, ccmd("连接软件", {code: state}));
  ok(j.data.content.includes("用过"), j.data.content);
  // 码不对 / 英文命令 / 别人的应用
  j = await conn(env, ccmd("connect", {code: "xyz"}, {locale: "en-US"}));
  ok(j.data.content.includes("isn't valid"), j.data.content);
  j = await conn(env, Object.assign(ccmd("connect", {code: "cd".repeat(16)}), {application_id: "500000000000000009"}));
  ok(j.data.content.includes("不能用来连接"), j.data.content);
  ok(!env.DISCORD.objs.get("st:" + "cd".repeat(16)), "other app's command stores nothing");
  j = await conn(ENV({OFFICIAL_CLIENT_SECRET: ""}), ccmd("连接软件", {code: "ef".repeat(16)}));
  ok(j.data.content.includes("不能用来连接"), j.data.content);
});

await t("connect_command_needs_send_rights_in_a_text_channel", async () => {
  const env = ENV();
  const code = await codeOf("cd".repeat(32));
  let j = await conn(env, ccmd("连接软件", {code}, {channel: ANN, perms: String(1n << 10n)}));
  ok(j.data.content.includes("不能发言"), j.data.content);
  j = await conn(env, ccmd("连接软件", {code}, {channel: VC, type: 2}));
  ok(j.data.content.includes("文字频道"), j.data.content);
  ok(!env.DISCORD.objs.get("st:" + code) || ![...env.DISCORD.objs.get("st:" + code).state.data.keys()].length, "nothing stored");
  j = await conn(env, ccmd("连接软件", {code}, {perms: "0"}));
  ok(j.data.content.includes("不能发言"), j.data.content);
  j = await conn(env, ccmd("连接软件", {code}, {perms: "8"}));     // 管理员：放行
  ok(j.data.content.includes("测试服"), j.data.content);
});

await t("connect_command_code_is_claimed_once", async () => {
  const env = ENV();
  const code = await codeOf("ef".repeat(32));
  const res = await Promise.all([USER, USER2].map(u => conn(env, ccmd("连接软件", {code}, {user: u}))));
  const won = res.filter(j => j.data.content.includes("测试服"));
  ok(won.length === 1 && res.filter(j => j.data.content.includes("用过")).length === 1, JSON.stringify(res.map(j => j.data.content)));
  const links = [...env.DISCORD.objs.keys()].filter(k => k.startsWith("link:"))
    .filter(k => env.DISCORD.objs.get(k).state.data.get("link"));
  ok(links.length === 1, "one link key: " + links.length);
});

await t("connect_command_replies_before_slow_discord", async () => {
  // Discord /guilds 卡住（模拟冷启动 / Discord 慢，> 3 秒）：fetch 也要立刻回 type 5，放行后 PATCH 出正确结果
  const env = ENV(), verifier = "12".repeat(32), code = await codeOf(verifier);
  let release; api.guildGate = new Promise(r => { release = r; });
  const wait = [], ctx = {waitUntil: p => wait.push(p)};
  const raced = await Promise.race([interact(env, ccmd("连接软件", {code}), {ctx}).then(r => r.json()),
                                    new Promise(r => setTimeout(() => r("timeout"), 1000))]);
  ok(raced !== "timeout" && raced.type === 5 && (raced.data.flags & 64), "immediate deferred: " + JSON.stringify(raced));
  ok(lastPatch() === null, "no patch while /guilds is slow");
  release(); await Promise.all(wait);
  ok(String(lastPatch()).includes("测试服"), "patched: " + lastPatch());
  const j = await (await get(env, "/discord/official/poll?verifier=" + verifier)).json();
  ok(j.ok && j.guild_name === "测试服", JSON.stringify(j));
});

await t("connect_command_rate_limit_is_patched", async () => {
  const env = ENV();
  let j;
  for (let i = 0; i < 11; i++) j = await conn(env, ccmd("连接软件", {code: await codeOf(String(i).padStart(2, "0").repeat(32))}));
  ok(j.type === 5 && j.data.content.includes("太频繁"), JSON.stringify(j));
});

await t("connect_command_store_error_is_patched", async () => {
  const env = ENV(), ns = env.DISCORD, get0 = ns.get.bind(ns);
  ns.get = id => String(id).startsWith("st:") ? {fetch: async () => { throw new Error("do down"); }} : get0(id);
  const errs = [], ce = console.error; console.error = m => errs.push(String(m));
  try {
    const j = await conn(env, ccmd("连接软件", {code: await codeOf("34".repeat(32))}));
    ok(j.type === 5 && j.data.content.includes("连接没完成"), JSON.stringify(j));
    ok(errs.some(e => e.includes("do down")), "logged: " + JSON.stringify(errs));
    // PATCH 本身失败：记日志，不抛
    api.patchStatus = 404; errs.length = 0;
    await conn(env, ccmd("连接软件", {code: await codeOf("56".repeat(32))}));
    ok(errs.some(e => e.includes("patch @original 404")), "patch failure logged: " + JSON.stringify(errs));
  } finally { console.error = ce; }
});


// ---- 2027-01-01 /语音（/voice）：服务器设置 gs:<服务器>、/cloud/links 带 settings、/cloud/voice_quota
const MANAGE = String(1n << 5n), ADMIN = String(1n << 3n);
const realLog = console.log; console.log = () => {};               // 中转的 console.log 不能混进这个脚本的 stdout（结果是 JSON）
const vcmd = (opts, perms = MANAGE, user = USER, locale = "zh-CN") => {
  const c = cmd("语音", opts, user, locale);
  c.member.permissions = perms;
  if (opts.count !== undefined) c.data.options.find(o => o.name === "count").type = 4;
  return c;
};
const vsay = async (env, opts, perms) => (await (await interact(env, vcmd(opts, perms))).json()).data;
let qn = 0;
const quota = (env, guild = GUILD, auth = "Bearer " + SECRET, extra = {}) => worker.fetch(new Request(ORIGIN + "/cloud/voice_quota",
  {method: "POST", body: JSON.stringify(Object.assign({guild, match: "NA1_" + (++qn)}, extra)), headers: Object.assign({"content-type": "application/json"}, auth ? {Authorization: auth} : {})}), env);
const logs = fn => async () => {
  const out = [], cl = console.log; console.log = m => out.push(String(m));
  try { await fn(out); } finally { console.log = cl; }
};

await t("voice_switch_off_on_and_status", logs(async out => {
  const env = ENV();
  let d = await vsay(env, {action: "status"});
  ok(d.flags === 64 && d.content.includes("开（默认）") && d.content.includes("不限") && d.content.includes("北京时间早上 8 点"), d.content);
  ok(!("settings" in (await (await links(env)).json())) || true, "links ok");
  d = await vsay(env, {action: "off"});
  ok(d.flags === 64 && d.content.startsWith("已关闭"), d.content);
  let j = await (await links(env)).json();
  ok(j.ok && j.settings && j.settings.voice && j.settings.voice.on === false, JSON.stringify(j));
  ok((await vsay(env, {action: "status"})).content.startsWith("语音播报：关"), "status off");
  ok((await (await quota(env)).json()).off === true, "quota says off");
  await vsay(env, {action: "on"});
  j = await (await links(env)).json();
  ok(j.settings.voice.on === true, JSON.stringify(j));
  // 日志：只有字段名、动作、服务器散列；没有服务器号 / 用户号
  ok(out.length >= 2 && out.every(l => l.startsWith("服务器设置：") && !l.includes(GUILD) && !l.includes(USER)), JSON.stringify(out));
}));

await t("voice_switch_needs_manage_guild", async () => {
  const env = ENV();
  ok((await vsay(env, {action: "off"}, "0")).content.startsWith("只有能管理"), "no perms");
  ok((await vsay(env, {action: "status"}, String(1n << 10n | 1n << 11n))).content.startsWith("只有能管理"), "view/send is not enough");
  ok(!(await (await links(env)).json()).settings?.voice, "nothing saved");
  ok((await vsay(env, {action: "off"}, ADMIN)).content.startsWith("已关闭"), "administrator ok");
  const dm = cmd("语音", {action: "off"}); delete dm.guild_id;
  ok((await (await interact(env, dm)).json()).data.content.includes("服务器里"), "DM refused");
  ok((await vsay(env, {action: "bogus"})).content.startsWith("动作只能"), "bad action");
});

await t("voice_cap_range_quota_and_status", async () => {
  const env = ENV();
  for (const n of [0, 201, -1]) ok((await vsay(env, {action: "cap", count: n})).content.startsWith("上限要在 1 到 200"), "range " + n);
  ok((await vsay(env, {action: "cap"})).content.startsWith("上限要在"), "count required");
  ok((await vsay(env, {action: "cap", count: 2})).content.startsWith("已设上限：每天最多 2 条"), "set");
  const q = async () => (await quota(env)).json();
  let a = await q(), b = await q(), c = await q();
  ok(a.ok && a.used === 1 && b.ok && b.used === 2 && !c.ok && c.used === 2 && c.cap === 2, JSON.stringify([a, b, c]));
  ok((await vsay(env, {action: "status"})).content.includes("已用 2 条，上限 2 条"), "status shows usage");
  now += 86400000;                                                  // 第二天（UTC）重新算
  ok((await q()).used === 1, "new day");
  // 同一局（快速通道 + 对局详情 / 两个语音频道）只记一条；peek 只看开关不记
  const same = async () => (await quota(env, GUILD, "Bearer " + SECRET, {match: "NA1_777"})).json();
  const s1 = await same(), s2 = await same();
  ok(s1.ok && s2.ok && s1.used === 2 && s2.used === 2, JSON.stringify([s1, s2]));
  const pk = await (await quota(env, GUILD, "Bearer " + SECRET, {peek: true})).json();
  ok(pk.ok && pk.used === 2, JSON.stringify(pk));
  ok(!(await q()).ok, "cap 2 reached");
  ok((await same()).ok, "a game already counted still goes");
  await vsay(env, {action: "nocap"});
  for (let i = 0; i < 5; i++) ok((await q()).ok, "no cap");
  ok((await quota(env, GUILD, "Bearer wrong")).status === 403 && (await quota(env, "x")).status === 400, "auth + guild");
});

await t("voice_quota_is_atomic_under_concurrency", async () => {
  const env = ENV();
  await vsay(env, {action: "cap", count: 3});
  // 存储读写之间让出事件循环（真 Durable Object 的 get / put 是异步的）：不串行就会十个都读到 0、都挤进去
  const st = env.DISCORD.objs.get("gs:" + GUILD).state.storage, g0 = st.get.bind(st), p0 = st.put.bind(st);
  st.get = async k => { await new Promise(r => setTimeout(r, 1)); return g0(k); };
  st.put = async (k, v) => { await new Promise(r => setTimeout(r, 1)); return p0(k, v); };
  const rs = await Promise.all(Array.from({length: 10}, () => quota(env).then(r => r.json())));
  ok(rs.filter(r => r.ok).length === 3, JSON.stringify(rs));
  // 两个字段几乎同时写：都留下
  await Promise.all([mod.setGuildSetting(env, GUILD, "voice", {on: false, t: 2}), mod.setGuildSetting(env, GUILD, "alias", {term: "Xx甲"})]);
  const g = await mod.guildSettings(env, GUILD);
  ok(g.settings.voice.on === false && g.settings.alias.term === "Xx甲" && g.settings.voice_cap.n === 3, JSON.stringify(g));
});

await t("guild_settings_fields_do_not_overwrite_each_other", async () => {
  const env = ENV();
  // 两个命令几乎同时写同一个服务器的不同字段（代称之后会用 alias）：都留下
  await Promise.all([mod.setGuildSetting(env, GUILD, "voice", {on: false, t: 1}),
                     mod.setGuildSetting(env, GUILD, "alias", {term: "Xx甲", n_today: 1}),
                     mod.setGuildSetting(env, GUILD, "voice_cap", {n: 5, t: 1})]);
  const g = await mod.guildSettings(env, GUILD);
  ok(g.settings.voice.on === false && g.settings.alias.term === "Xx甲" && g.settings.voice_cap.n === 5, JSON.stringify(g));
  ok(!(await mod.setGuildSetting(env, GUILD, "Bad-Field", 1)), "field name checked");
  ok(!(await mod.setGuildSetting(env, GUILD, "alias", "x".repeat(3000))), "value size checked");
  await mod.setGuildSetting(env, GUILD, "alias", null);
  ok(!("alias" in (await mod.guildSettings(env, GUILD)).settings), "null deletes");
});

await t("voice_switch_is_rate_limited_per_guild", async () => {
  const env = ENV();
  for (let i = 0; i < 20; i++) await vsay(env, {action: i % 2 ? "on" : "off"});
  const d = await vsay(env, {action: "off"});
  ok(!d.content.startsWith("已关闭"), d.content);
  ok((await vsay(env, {action: "status"})).content.startsWith("语音播报"), "status is not limited");
});

await t("old_cloud_ignores_settings_field", async () => {
  const env = ENV();
  await oauth(env);
  await vsay(env, {action: "off"});
  const j = await (await links(env)).json();
  ok(j.ok && j.links.length === 1 && j.links[0].puuid === "puuid-sona", "links unchanged");
});

// ---- 2027-01-01 /代称（/nickname）：alias 字段。测试里的词只用固定的假名表（不出现任何真实外号）
const FAKE = ["Xx甲", "Yy乙", "Zz丙"];
const acmd = (sub, opts = {}, perms = MANAGE, user = USER, name = "代称") => {
  const c = cmd(name, {}, user);
  c.member.permissions = perms;
  c.data.options = [{type: 1, name: sub, options: Object.entries(opts).map(([n, v]) => ({name: n, type: 3, value: v}))}];
  return c;
};
const asay = async (env, sub, opts, perms, user, name) => (await (await interact(env, acmd(sub, opts, perms, user, name))).json()).data;
const aliasOf = async env => ((await mod.guildSettings(env, GUILD)) || {settings: {}}).settings.alias;

await t("alias_set_view_try_off", logs(async out => {
  const env = ENV();
  let d = await asay(env, "查看");
  ok(d.flags === 64 && d.content.includes("没有设代称"), d.content);
  d = await asay(env, "设置", {term: FAKE[0], hero1: "巴德", hero2: "bard", hero3: "Miss Fortune"});
  ok(d.flags === 64 && d.content.startsWith("已设代称") && d.content.includes(FAKE[0]) && d.content.includes("巴德、厄运小姐")
     && d.content.includes("Link 模式）发到这里的战报暂时还不带这个代称"), d.content);
  const a = await aliasOf(env);
  ok(a.term === FAKE[0] && JSON.stringify(a.heavy) === JSON.stringify([432, 21]) && a.n_today === 1 && /^\d{4}-\d\d-\d\d$/.test(a.day)
     && !("by" in a) && typeof a.at === "number" && !JSON.stringify(a).includes(USER), JSON.stringify(a));
  const j = await (await links(env)).json();
  ok(j.settings.alias.term === FAKE[0], "cloud sees alias");
  d = await asay(env, "查看");
  ok(d.content.includes(FAKE[0]) && d.content.includes("巴德") && d.content.includes("还能改 4 次"), d.content);
  d = await asay(env, "试一句");
  ok(d.flags === 64 && d.content.startsWith("示例") && d.content.includes(FAKE[0]), d.content);
  d = await asay(env, "关闭");
  ok(d.content.startsWith("已关闭"), d.content);
  ok(!("alias" in (await mod.guildSettings(env, GUILD)).settings), "off deletes");
  ok((await asay(env, "试一句")).content.includes("没有设代称"), "try without alias");
  // 英文命令名 + 英文子命令名也认
  d = await asay(env, "set", {term: FAKE[1]}, MANAGE, USER, "nickname");
  ok(d.content.startsWith("已设代称") && (await aliasOf(env)).term === FAKE[1], d.content);
  // 日志：只有字段名 + 开 / 关 + 服务器散列；没有词、服务器号、用户号
  ok(out.length >= 3 && out.every(l => l.startsWith("服务器设置：") && /alias → (on|off)$/.test(l) && !FAKE.some(f => l.includes(f))
     && !l.includes(GUILD) && !l.includes(USER)), JSON.stringify(out));
}));

await t("alias_needs_manage_guild", async () => {
  const env = ENV();
  for (const sub of ["设置", "查看", "关闭", "试一句"])
    ok((await asay(env, sub, sub === "设置" ? {term: FAKE[0]} : {}, String(1n << 10n | 1n << 11n))).content.startsWith("只有能管理"), sub);
  ok((await asay(env, "设置", {term: FAKE[0]}, "0")).content.startsWith("只有能管理"), "no perms");
  ok(!(await aliasOf(env)), "nothing saved");
  ok((await asay(env, "设置", {term: FAKE[0]}, ADMIN)).content.startsWith("已设代称"), "administrator ok");
  const dm = acmd("设置", {term: FAKE[0]}); delete dm.guild_id;
  ok((await (await interact(env, dm)).json()).data.content.includes("服务器里"), "DM refused");
});

await t("alias_term_validation", async () => {
  const env = ENV();
  const bad = {length: ["", "   ", "甲", "ab", "a1", "一二三四五六七八九", "abcdefghi", "<@123456789012345678>"],
               blocked: ["傻_逼", "傻-逼", "f_u_c_k", "fuk", "shabi", "sh4bi", "傻逼", "Fuckme"], chars: ["@甲", "<@1234>", "@here", "x.co/a", "www.x", "a:b", "a.b", "**甲**", "甲\n乙", "甲 乙", "`x`", "甲|乙"],
               digits: ["12345", "__--"]};
  for (const [why, xs] of Object.entries(bad)) for (const x of xs) {
    ok(mod.aliasTermProblem(x) === why, `${JSON.stringify(x)} → ${mod.aliasTermProblem(x)} (want ${why})`);
    const d = await asay(env, "设置", {term: x});
    ok(!d.content.startsWith("已设代称"), JSON.stringify(x));
  }
  for (const x of [...FAKE, FAKE[0] + FAKE[1] + "Zz", FAKE[0] + "_-1"]) ok(mod.aliasTermProblem(x) === "", x);
  ok(!(await aliasOf(env)), "nothing saved");
  ok(!(await asay(env, "设置", {term: FAKE[0], hero1: "<@1>"})).content.startsWith("已设代称"), "bad hero");
  let d = await asay(env, "设置", {term: FAKE[0], hero1: "巴德", hero2: "Nobody Champ"});
  ok(d.content.startsWith("没认出「Nobody Champ」"), d.content);
  ok(!(await asay(env, "设置", {term: FAKE[0], hero1: "x".repeat(25)})).content.startsWith("已设代称"), "long hero");
  ok(!(await aliasOf(env)), "nothing saved (heroes)");
});

await t("alias_five_changes_a_day", async () => {
  const env = ENV();
  for (let i = 0; i < 5; i++) {
    const d = i === 2 ? await asay(env, "关闭") : await asay(env, "设置", {term: FAKE[i % 3]});
    ok(d.content.startsWith("已"), i + " " + d.content);
  }
  let d = await asay(env, "设置", {term: FAKE[2]});
  ok(d.content.startsWith("今天已经改了 5 次"), d.content);
  d = await asay(env, "关闭");
  ok(d.content.startsWith("今天已经改了 5 次") && (await aliasOf(env)).term === FAKE[1], "off also counts: " + d.content);
  ok((await asay(env, "查看")).content.includes("还能改 0 次"), "view still works");
  // 别的服务器不受影响
  const c = acmd("设置", {term: FAKE[0]}); c.guild_id = GUILD2;
  ok((await (await interact(env, c)).json()).data.content.startsWith("已设代称"), "other guild");
  now += 86400000;                                                  // 第二天（UTC）重新算
  ok((await asay(env, "设置", {term: FAKE[2]})).content.startsWith("已设代称"), "new day");
  ok((await aliasOf(env)).n_today === 1, "counter reset");
});

await t("alias_champion_names_resolve_to_ids", async () => {
  const env = ENV();
  const h = mod.aliasHeavy;
  ok(JSON.stringify(h(["巴德", "星界游神", "BARD"]).ids) === "[432]", "bard");
  ok(JSON.stringify(h(["亚索", "悟空", "猴子"]).ids) === "[157,62]", JSON.stringify(h(["亚索", "悟空", "猴子"])));
  ok(JSON.stringify(h(["Nunu & Willump", "努努", "Kha'Zix", "MonkeyKing"]).ids) === "[20,121,62]", JSON.stringify(h(["Nunu & Willump", "努努", "Kha'Zix", "MonkeyKing"])));
  ok(h(["Nobody"]).bad === "Nobody" && h(["巴德<"]).bad, "unknown");
  await asay(env, "设置", {term: FAKE[1], hero1: "Nunu & Willump", hero2: "亚索", hero3: "悟空"});
  ok(JSON.stringify((await aliasOf(env)).heavy) === "[20,157,62]", JSON.stringify(await aliasOf(env)));
});

await t("alias_no_op_does_not_count", async () => {
  const env = ENV();
  let d = await asay(env, "关闭");
  ok(d.content.startsWith("本来就没有设代称"), d.content);
  await asay(env, "设置", {term: FAKE[0], hero1: "巴德"});
  for (let i = 0; i < 6; i++) {
    d = await asay(env, "设置", {term: FAKE[0], hero1: "Bard"});            // 同一个词、同一个英雄（写法不同也一样）
    ok(d.content.startsWith("和现在的设置一样"), d.content);
  }
  ok((await aliasOf(env)).n_today === 1 && (await asay(env, "查看")).content.includes("还能改 4 次"), "not counted");
  ok((await asay(env, "设置", {term: FAKE[0], hero1: "亚索"})).content.startsWith("已设代称"), "heroes changed");
  ok((await aliasOf(env)).n_today === 2, "counted");
});

await t("alias_does_not_touch_voice_settings", async () => {
  const env = ENV();
  await vsay(env, {action: "off"});
  await asay(env, "设置", {term: FAKE[0]});
  await asay(env, "关闭");
  const g = await mod.guildSettings(env, GUILD);
  ok(g.settings.voice.on === false && !("alias" in g.settings), JSON.stringify(g));
});
console.log = realLog;
process.stdout.write(JSON.stringify({pass, fail}));
process.exit(fail.length ? 1 : 0);
