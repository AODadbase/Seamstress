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
    if (p === "/users/@me" && h.Authorization === "Bearer user-at") return J(200, api.me);
    if (p === "/users/@me/connections" && h.Authorization === "Bearer user-at") return J(200, api.conns);
    if (p === "/applications/@me" && h.Authorization === "Bot " + OFF_TOKEN) return J(200, api.appMe);
    return J(404, {});
  }
  if (!/^https:\/\/[a-z0-9]+\.api\.riotgames\.com\//.test(u)) throw new Error("unexpected fetch " + u);
  if (h["X-Riot-Token"] !== RIOT_KEY) return J(401, {});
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
async function interact(env, body, {pub = true} = {}) {
  const raw = JSON.stringify(body), ts = String(Math.floor(now / 1000));
  const sig = hex(await crypto.subtle.sign({name: "Ed25519"}, kp.privateKey, new TextEncoder().encode(ts + raw)));
  if (pub) env.DISCORD_PUBLIC_KEY = PUB;
  return worker.fetch(new Request(ORIGIN + "/discord/interactions", {method: "POST", body: raw,
    headers: {"X-Signature-Ed25519": sig, "X-Signature-Timestamp": ts, "content-type": "application/json"}}), env);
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

await t("oauth_start_redirects_with_connections_scope", async () => {
  const env = ENV();
  const r = await get(env, `/link/start?guild=${GUILD}`);
  ok(r.status === 302, "status " + r.status);
  const loc = new URL(r.headers.get("Location"));
  const q = Object.fromEntries(loc.searchParams);
  ok(loc.origin + loc.pathname === "https://discord.com/oauth2/authorize", loc.href);
  ok(q.client_id === OFF_APP && q.scope === "identify connections" && q.response_type === "code", JSON.stringify(q));
  ok(q.redirect_uri === ORIGIN + "/link/callback" && /^[0-9a-f]{32}$/.test(q.state), JSON.stringify(q));
  ok(!loc.href.includes(OFF_SECRET) && !loc.href.includes(RIOT_KEY), "no secrets in URL");
  ok((await get(env, "/link/start?guild=abc")).status === 400, "bad guild");
  const off = await get(ENV({RIOT_API_KEY: ""}), `/link/start?guild=${GUILD}`);
  ok(off.status === 501 && (await off.json()).error === "link_not_enabled", "needs RIOT_API_KEY");
  ok((await get({}, `/link/start?guild=${GUILD}`)).status === 501, "no DISCORD binding");
});

async function oauth(env) {
  const r = await get(env, `/link/start?guild=${GUILD}`);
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

await t("slash_link_with_riot_id_requires_icon_change", async () => {
  const env = ENV();
  let r = await interact(env, cmd("绑定", {riot_id: "Faker#KR1"}));
  let j = await r.json();
  ok(j.type === 4 && (j.data.flags & 64) === 64, "ephemeral: " + JSON.stringify(j));
  const icon = Number((j.data.content.match(/#(\d+)/g) || []).map(x => x.slice(1)).find(x => Number(x) !== 588 && Number(x) < 29));
  ok(Number.isInteger(icon) && icon >= 0 && icon < 29 && icon !== 588, j.data.content);
  ok(j.data.embeds[0].image.url.endsWith(`/${icon}.jpg`), "icon picture");
  ok(j.data.components[0].components[0].custom_id === "lk|c", "confirm button");
  ok(calls.some(c => c.url.startsWith("https://kr.api.riotgames.com/lol/summoner/v4/")), "summoner-v4 on the detected server");
  // 还没换 → 原地更新，提示还是旧头像
  j = await (await interact(env, btn())).json();
  ok(j.type === 7 && j.data.content.includes("#588") && j.data.components.length === 1, JSON.stringify(j));
  ok((await (await links(env)).json()).links.length === 0, "not linked yet");
  // 换好了 → 绑定
  api.icons["kr|puuid-faker"] = icon;
  j = await (await interact(env, btn())).json();
  ok(j.type === 7 && j.data.content.includes("Faker#KR1") && j.data.components.length === 0, JSON.stringify(j));
  const l = (await (await links(env)).json()).links[0];
  ok(l.puuid === "puuid-faker" && l.region === "kr" && l.via === "manual", JSON.stringify(l));
  // 待确认已删：再点 = 超时
  j = await (await interact(env, btn())).json();
  ok(j.data.content.includes("2 分钟"), "pending dropped");
});

await t("slash_link_pending_expires_after_two_minutes", async () => {
  const env = ENV();
  const j = await (await interact(env, cmd("link", {riot_id: "Faker#KR1"}, USER, "en-US"))).json();
  ok(j.data.content.includes("Done"), j.data.content);
  now += 2 * 60 * 1000 + 1;
  const b = await (await interact(env, btn(USER, "en-US"))).json();
  ok(b.type === 7 && b.data.content.includes("2 minutes"), JSON.stringify(b));
  // 别人点不到我的待确认
  now -= 60 * 1000;
  await interact(env, cmd("link", {riot_id: "Faker#KR1"}));
  const other = await (await interact(env, btn(USER2))).json();
  ok(other.data.content.includes("2 分钟"), "other user has no pending");
});

await t("slash_link_errors_and_oauth_button", async () => {
  const env = ENV();
  let j = await (await interact(env, cmd("绑定"))).json();
  const b = j.data.components[0].components[0];
  ok(b.style === 5 && b.url === `${ORIGIN}/link/start?guild=${GUILD}`, JSON.stringify(j));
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

process.stdout.write(JSON.stringify({pass, fail}));
process.exit(fail.length ? 1 : 0);
