// relay/src/index.js 的自动更新接口（2.3.1）在 node 里跑：/update/latest（缓存、旧结果兜底、只认写死的仓库和文件名、
// 没有 digest 的安装包不给）和 /update/dl（白名单、版本号格式、按 IP + 全局限流、不转发调用方请求头、不带中转凭据）。
// 假 Durable Object（DiscordStore 真类 + 内存）、假 GitHub。给 tests/test_relay_update.py 用。
// 用法：node tests/relay_update_test.mjs [index.js 路径]。输出 {"pass":[…], "fail":[[名字, 原因]…]}。
import {fileURLToPath, pathToFileURL} from "node:url";
import path from "node:path";

const SRC = process.argv[2] || path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "relay", "src", "index.js");
const ORIGIN = "https://relay.example.workers.dev";
const SHA_W = "a".repeat(64), SHA_M = "b".repeat(64);
const SECRETS = {OFFICIAL_BOT_TOKEN: "bot-token-SECRET", OFFICIAL_CLIENT_SECRET: "client-SECRET", RIOT_API_KEY: "RGAPI-SECRET",
                 CLOUD_SECRET: "cloud-SECRET", OFFICIAL_APP_ID: "500000000000000001"};

let now = 1700000000000;
Date.now = () => now;

function makeNs() {
  const objs = new Map();
  return {
    idFromName: n => n,
    get(id) {
      if (!objs.has(id)) {
        const data = new Map();
        const state = {storage: {
          async get(k) { return data.has(k) ? structuredClone(data.get(k)) : undefined; },
          async put(k, v) { data.set(k, structuredClone(v)); },
          async delete(k) { data.delete(k); },
          async deleteAll() { data.clear(); },
          async setAlarm() {},
        }, getWebSockets: () => [], acceptWebSocket: () => {}};
        objs.set(id, new mod.DiscordStore(state, {}));
      }
      const o = objs.get(id);
      return {fetch: req => o.fetch(req)};
    },
  };
}

const release = (over = {}) => ({
  tag_name: "v2.3.1", draft: false, prerelease: false, body: "notes",
  assets: [
    {name: "Seamstress-Setup.exe", size: 36000000, digest: "sha256:" + SHA_W},
    {name: "Seamstress.dmg", size: 44000000, digest: "sha256:" + SHA_M},
    {name: "Seamstress-Windows-portable.zip", size: 1, digest: "sha256:" + "c".repeat(64)},
  ], ...over});

let calls, gh, lj;  // gh = {status, json} | function；lj = latest.json 的回应 {status, body} | "timeout"
globalThis.fetch = async (url, init = {}) => {
  const u = String(url);
  calls.push({url: u, init});
  if (u === "https://github.com/AODadbase/seamstress/releases/latest/download/latest.json") {
    if (lj === "timeout") throw new DOMException("timed out", "TimeoutError");
    return new Response(lj.body, {status: lj.status});
  }
  if (u === "https://api.github.com/repos/AODadbase/seamstress/releases/latest") {
    if (gh === "timeout") throw new DOMException("timed out", "TimeoutError");
    const g = typeof gh === "function" ? gh() : gh;
    return new Response(JSON.stringify(g.json || {}), {status: g.status});
  }
  const m = /^https:\/\/github\.com\/AODadbase\/seamstress\/releases\/download\/v(\d+\.\d+\.\d+)\/([^/]+)$/.exec(u);
  if (m) {
    if (m[1] === "9.9.9") return new Response("nope", {status: 404});
    return new Response("BINARY:" + m[2], {status: 200, headers: {"content-length": String(("BINARY:" + m[2]).length)}});
  }
  throw new Error("unexpected fetch " + u);
};

const mod = await import(pathToFileURL(path.resolve(SRC)).href);
const worker = mod.default;
let env;
function fresh(withStore = true) {
  env = {...SECRETS, ROOMS: makeNs(), ...(withStore ? {DISCORD: makeNs()} : {})};
  calls = [];
  gh = {status: 200, json: release()};
  lj = {status: 404, body: "Not Found"};       // 默认：Release 里没有 latest.json（v2.3.0 及更早）→ 走 API
  now += 365 * 86400000;            // 跨过模块里的内存缓存（isolate 级）
}
const get = (p, headers = {}) => worker.fetch(new Request(ORIGIN + p, {headers}), env);
const ghCalls = () => calls.filter(c => c.url.startsWith("https://api.github.com/")).length;
const ljCalls = () => calls.filter(c => c.url.endsWith("/latest.json")).length;
const manifest = (over = {}) => JSON.stringify({version: "2.3.2", assets: {
  win: {name: "Seamstress-Setup.exe", size: 36000001, sha256: SHA_W}, mac: {name: "Seamstress.dmg", size: 44000001, sha256: SHA_M}}, ...over});

const pass = [], fail = [];
async function t(name, fn) {
  try { fresh(); await fn(); pass.push(name); } catch (e) { fail.push([name, String(e && e.stack || e)]); }
}
function eq(a, b, msg) { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`${msg || ""} expected ${JSON.stringify(b)} got ${JSON.stringify(a)}`); }
function ok(c, msg) { if (!c) throw new Error(msg || "assert"); }

await t("ping_advertises_update_v", async () => {
  const j = await (await get("/ping")).json();
  eq(j.update_v, 1);
});

await t("latest_returns_version_and_hashes", async () => {
  const r = await get("/update/latest");
  eq(r.status, 200);
  const j = await r.json();
  eq(j.version, "2.3.1");
  eq(j.repo, "AODadbase/seamstress");
  eq(j.assets.win, {name: "Seamstress-Setup.exe", size: 36000000, sha256: SHA_W});
  eq(j.assets.mac, {name: "Seamstress.dmg", size: 44000000, sha256: SHA_M});
  eq(Object.keys(j.assets).sort(), ["mac", "win"], "only the two installers");
});

await t("latest_is_cached_ten_minutes", async () => {
  await get("/update/latest");
  await get("/update/latest");
  now += 9 * 60 * 1000;
  await get("/update/latest");
  eq(ghCalls(), 1, "cached within 10 min");
  now += 2 * 60 * 1000;
  await get("/update/latest");
  eq(ghCalls(), 2, "refreshed after 10 min");
});

await t("latest_serves_stale_when_github_fails", async () => {
  await get("/update/latest");
  now += 3 * 3600 * 1000;
  gh = {status: 403, json: {message: "rate limited"}};
  const r = await get("/update/latest");
  eq(r.status, 200);
  const j = await r.json();
  eq(j.version, "2.3.1");
  ok(j.age >= 3 * 3600, "age reported");
  now += 6 * 86400 * 1000;
  const j2 = await (await get("/update/latest")).json();
  eq(j2.version, "2.3.1", "still served after 6 days");
  ok(j2.age >= 6 * 86400, "age in seconds");
  now += 2 * 86400 * 1000;
  eq((await get("/update/latest")).status, 503, "older than 7 days → unavailable");
});

await t("latest_unavailable_without_any_data", async () => {
  gh = {status: 500, json: {}};
  eq((await get("/update/latest")).status, 503);
});

await t("asset_without_digest_is_left_out", async () => {
  gh = {status: 200, json: release({assets: [{name: "Seamstress-Setup.exe", size: 5}, {name: "Seamstress.dmg", size: 5, digest: "sha1:" + "d".repeat(40)}]})};
  const j = await (await get("/update/latest")).json();
  eq(j.assets, {});
});

await t("bad_tag_or_prerelease_is_rejected", async () => {
  gh = {status: 200, json: release({tag_name: "v2.3.1-beta"})};
  eq((await get("/update/latest")).status, 503);
  fresh();
  gh = {status: 200, json: release({prerelease: true})};
  eq((await get("/update/latest")).status, 503);
});

await t("github_failure_is_not_retried_for_two_minutes", async () => {
  gh = {status: 403, json: {}};
  eq((await get("/update/latest")).status, 503);
  eq((await get("/update/latest")).status, 503);
  eq(ghCalls(), 1, "second request inside the backoff does not hit GitHub");
  now += 3 * 60 * 1000;
  gh = {status: 200, json: release()};
  eq((await get("/update/latest")).status, 200);
  eq(ghCalls(), 2);
});

await t("gh_token_only_on_api_call", async () => {
  env.GH_TOKEN = "ghp_" + "x".repeat(36);
  await get("/update/latest");
  await get("/update/dl/v2.3.1/Seamstress-Setup.exe");
  const api = calls.find(c => c.url.startsWith("https://api.github.com/")), dl = calls.find(c => c.url.startsWith("https://github.com/"));
  eq(api.init.headers.Authorization, "Bearer " + env.GH_TOKEN);
  ok(!JSON.stringify(dl.init).includes(env.GH_TOKEN), "token sent to download");
  ok(api.init.signal, "api call has a timeout signal");
});

await t("latest_json_is_preferred_over_api", async () => {
  lj = {status: 200, body: manifest()};
  const r = await get("/update/latest");
  eq(r.status, 200);
  const j = await r.json();
  eq(j.version, "2.3.2");
  eq(j.assets.win, {name: "Seamstress-Setup.exe", size: 36000001, sha256: SHA_W});
  eq(j.assets.mac, {name: "Seamstress.dmg", size: 44000001, sha256: SHA_M});
  eq(ghCalls(), 0, "API not used");
  eq(ljCalls(), 1);
  const c = calls.find(x => x.url.endsWith("/latest.json"));
  eq(Object.keys(c.init.headers), ["User-Agent"]);
  ok(c.init.signal, "timeout signal");
});

await t("bad_latest_json_falls_back_to_api", async () => {
  const bad = [
    "not json", JSON.stringify([1]), manifest({version: "2.3"}), manifest({version: "v2.3.2"}),
    manifest({assets: {win: {name: "evil.exe", size: 5, sha256: SHA_W}}}),
    manifest({assets: {win: {name: "Seamstress-Setup.exe", size: 5, sha256: "XYZ"}}}),
    manifest({assets: {win: {name: "Seamstress-Setup.exe", size: -1, sha256: SHA_W}}}),
    manifest({assets: {win: {name: "Seamstress-Setup.exe", size: 5, sha256: SHA_W}, mac: {name: "Seamstress.dmg", size: 5, sha256: "0"}}}),
    manifest({assets: {}}), JSON.stringify({version: "2.3.2", assets: {win: {}}, pad: "x".repeat(20000)}),
  ];
  for (const body of bad) {
    fresh();
    lj = {status: 200, body};
    const r = await get("/update/latest");
    eq(r.status, 200, body.slice(0, 60));
    eq((await r.json()).version, "2.3.1", "came from API: " + body.slice(0, 60));
    eq(ghCalls(), 1);
  }
});

await t("manifest_with_only_one_platform_is_ok", async () => {
  lj = {status: 200, body: manifest({assets: {win: {name: "Seamstress-Setup.exe", size: 5, sha256: SHA_W}}})};
  const j = await (await get("/update/latest")).json();
  eq(Object.keys(j.assets), ["win"]);
  eq(ghCalls(), 0);
});

await t("both_fail_503_has_reason_code", async () => {
  gh = {status: 403, json: {message: "API rate limit exceeded"}};
  const r = await get("/update/latest");
  eq(r.status, 503);
  eq(await r.json(), {error: "unavailable", reason: "latest_json:no_latest_json,api:github_403"});
  const r2 = await get("/update/latest");                         // 退避窗口内：不再问，原因照样给
  eq((await r2.json()).reason, "latest_json:no_latest_json,api:github_403");
  eq(ghCalls(), 1);
});

await t("timeouts_are_reported", async () => {
  lj = "timeout"; gh = "timeout";
  const j = await (await get("/update/latest")).json();
  eq(j.reason, "latest_json:timeout,api:timeout");
});

await t("other_status_and_bad_json_codes", async () => {
  lj = {status: 502, body: "x"}; gh = {status: 200, json: {tag_name: "nope"}};
  eq((await (await get("/update/latest")).json()).reason, "latest_json:latest_json_502,api:bad_release");
  fresh();
  lj = {status: 200, body: "{"};
  gh = {status: 500, json: {}};
  eq((await (await get("/update/latest")).json()).reason, "latest_json:bad_latest_json,api:github_500");
});

await t("reason_survives_isolate_restart_via_store", async () => {
  gh = {status: 403, json: {}};
  await get("/update/latest");
  const mod2 = await import(pathToFileURL(path.resolve(SRC)).href + "?fresh=" + Math.random());   // 新 isolate：内存缓存为空，DO 还在
  const r = await mod2.default.fetch(new Request(ORIGIN + "/update/latest"), env);
  eq(r.status, 503);
  eq((await r.json()).reason, "latest_json:no_latest_json,api:github_403");
  eq(ghCalls(), 1, "new isolate respects the stored backoff");
});

await t("stale_used_when_both_fail_and_reason_has_no_secrets", async () => {
  lj = {status: 200, body: manifest()};
  await get("/update/latest");
  now += 3 * 3600 * 1000;
  lj = {status: 404, body: ""}; gh = {status: 403, json: {}};
  env.GH_TOKEN = "ghp_" + "s".repeat(36);
  const j = await (await get("/update/latest")).json();
  eq(j.version, "2.3.2");
  ok(j.age >= 3 * 3600);
  now += 8 * 86400 * 1000;
  const r = await get("/update/latest");
  const body = await r.text();
  eq(r.status, 503);
  for (const v of [...Object.values(SECRETS), env.GH_TOKEN]) ok(!body.includes(v), "leaked " + v);
});

await t("latest_works_without_store", async () => {
  fresh(false);
  eq((await get("/update/latest")).status, 200);
});

await t("download_streams_whitelisted_installer", async () => {
  const r = await get("/update/dl/v2.3.1/Seamstress-Setup.exe");
  eq(r.status, 200);
  eq(await r.text(), "BINARY:Seamstress-Setup.exe");
  eq(r.headers.get("content-disposition"), 'attachment; filename="Seamstress-Setup.exe"');
  eq(calls.map(c => c.url), ["https://github.com/AODadbase/seamstress/releases/download/v2.3.1/Seamstress-Setup.exe"]);
  eq((await get("/update/dl/v2.3.1/Seamstress.dmg")).status, 200);
});

await t("download_rejects_other_files_and_versions", async () => {
  for (const p of ["/update/dl/v2.3.1/Seamstress-Windows-portable.zip", "/update/dl/v2.3.1/evil.exe",
                   "/update/dl/2.3.1/Seamstress-Setup.exe", "/update/dl/v2.3/Seamstress-Setup.exe",
                   "/update/dl/v2.3.1-beta/Seamstress-Setup.exe", "/update/dl/v2.3.1/../x/Seamstress-Setup.exe",
                   "/update/dl/v2.3.1/Seamstress-Setup.exe/x", "/update/dl/v2.3.1/seamstress-setup.exe",
                   "/update/dl/v12345.1.1/Seamstress-Setup.exe"]) {
    eq((await get(p)).status, 404, p);
  }
  eq(calls.length, 0, "never reached GitHub");
});

await t("download_upstream_404_passes_through", async () => {
  eq((await get("/update/dl/v9.9.9/Seamstress-Setup.exe")).status, 404);
});

await t("download_does_not_forward_caller_headers_or_secrets", async () => {
  await get("/update/dl/v2.3.1/Seamstress-Setup.exe", {"Authorization": "Bearer caller", "Cookie": "c=1", "X-Link": "k"});
  const h = calls[0].init.headers || {};
  eq(Object.keys(h), ["User-Agent"]);
  const all = JSON.stringify(calls.map(c => c.init));
  for (const v of Object.values(SECRETS)) ok(!all.includes(v), "leaked " + v);
  ok(!all.includes("caller") && !all.includes("c=1"), "caller headers forwarded");
});

await t("download_rate_limited_per_ip", async () => {
  const ip = {"CF-Connecting-IP": "203.0.113.7"};
  for (let i = 0; i < mod.RL_UPDATE_IP.limit; i++) eq((await get("/update/dl/v2.3.1/Seamstress-Setup.exe", ip)).status, 200, "try " + i);
  const r = await get("/update/dl/v2.3.1/Seamstress-Setup.exe", ip);
  eq(r.status, 429);
  const j = await r.json();
  eq(j.scope, "ip");
  ok(Number(r.headers.get("retry-after")) > 0, "retry-after");
  eq((await get("/update/dl/v2.3.1/Seamstress-Setup.exe", {"CF-Connecting-IP": "203.0.113.8"})).status, 200, "other IP unaffected");
  now += mod.RL_UPDATE_IP.ms;
  eq((await get("/update/dl/v2.3.1/Seamstress-Setup.exe", ip)).status, 200, "window resets");
});

await t("download_global_cap", async () => {
  let blocked = null;
  for (let i = 0; i < mod.RL_UPDATE_ALL.limit + 1; i++) {
    const r = await get("/update/dl/v2.3.1/Seamstress-Setup.exe", {"CF-Connecting-IP": "198.51.100." + (i % 250) + "." + i});
    if (r.status === 429) { blocked = [i, (await r.json()).scope]; break; }
  }
  eq(blocked, [mod.RL_UPDATE_ALL.limit, "all"]);
});

await t("download_refused_without_rate_limit_store", async () => {
  fresh(false);
  eq((await get("/update/dl/v2.3.1/Seamstress-Setup.exe")).status, 503);
  eq(calls.length, 0);
});

await t("post_is_not_routed", async () => {
  const r = await worker.fetch(new Request(ORIGIN + "/update/latest", {method: "POST", body: "{}"}), env);
  eq(r.status, 404);
});

await t("repo_and_names_are_hardcoded", async () => {
  eq(mod.UPDATE_REPO, "AODadbase/seamstress");
  eq(mod.UPDATE_ASSETS, {win: "Seamstress-Setup.exe", mac: "Seamstress.dmg"});
  ok(mod.UPDATE_VER_RE.test("2.3.1") && !mod.UPDATE_VER_RE.test("2.3.1a") && !mod.UPDATE_VER_RE.test("v2.3.1"));
});

process.stdout.write(JSON.stringify({pass, fail}));
process.exit(fail.length ? 1 : 0);
