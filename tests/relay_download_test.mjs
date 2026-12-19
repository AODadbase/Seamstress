// relay/src/index.js 的 /dl（Discord /下载 按钮指向的地方）和 /下载 /download 斜杠命令在 node 里跑：
// 三种设备标识、手机 / 认不出的设备的小页面（不自动下载）、?os 强制和注入、地区分流（CN / 其他 / 判断不了）、
// 查不到版本退回 Releases、限流页面、no-store、斜杠命令的结构（只有本人可见、三个链接按钮、中英文）。
// 假 Durable Object（DiscordStore 真类 + 内存）、假 GitHub。给 tests/test_relay_download.py 用。输出 {"pass":[…], "fail":[[名字, 原因]…]}。
import {fileURLToPath, pathToFileURL} from "node:url";
import path from "node:path";

const SRC = process.argv[2] || path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "relay", "src", "index.js");
const ORIGIN = "https://relay.example.workers.dev";
const SHA = "a".repeat(64);
const UA = {
  win: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
  mac: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15",
  iphone: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1",
  android: "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36",
  discordAndroid: "Mozilla/5.0 (Linux; Android 14; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0 Mobile Safari/537.36 Discord/250.0",
  linux: "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
};
let now = 1700000000000;
Date.now = () => now;

let mod;
function makeNs() {
  const objs = new Map();
  return {idFromName: n => n, get(id) {
    if (!objs.has(id)) {
      const data = new Map();
      objs.set(id, new mod.DiscordStore({storage: {get: async k => data.has(k) ? structuredClone(data.get(k)) : undefined,
        put: async (k, v) => { data.set(k, structuredClone(v)); }, delete: async k => { data.delete(k); }, deleteAll: async () => data.clear(),
        setAlarm: async () => {}}, getWebSockets: () => [], acceptWebSocket() {}}, {}));
    }
    const o = objs.get(id);
    return {fetch: r => o.fetch(r)};
  }};
}

let calls, lj, gh;
globalThis.fetch = async (url, init = {}) => {
  const u = String(url);
  calls.push(u);
  if (u.endsWith("/releases/latest/download/latest.json")) return new Response(lj.body, {status: lj.status});
  if (u.startsWith("https://api.github.com/")) return new Response(JSON.stringify(gh.json || {}), {status: gh.status});
  const m = /^https:\/\/github\.com\/AODadbase\/seamstress\/releases\/download\/v(\d+\.\d+\.\d+)\/([^/]+)$/.exec(u);
  if (m) return new Response("BIN:" + m[1] + ":" + m[2], {status: 200, headers: {"content-length": String(("BIN:" + m[1] + ":" + m[2]).length)}});
  throw new Error("unexpected fetch " + u);
};
mod = await import(pathToFileURL(path.resolve(SRC)).href);
const worker = mod.default;

let env;
function fresh(withStore = true) {
  env = {ROOMS: makeNs(), ...(withStore ? {DISCORD: makeNs()} : {})};
  calls = [];
  lj = {status: 200, body: JSON.stringify({version: "2.3.2", assets: {win: {name: "Seamstress-Setup.exe", size: 30, sha256: SHA},
                                                                       mac: {name: "Seamstress.dmg", size: 30, sha256: SHA}}})};
  gh = {status: 403, json: {}};
  now += 365 * 86400000;
}
function dl(q = "", {ua = UA.win, country = "CN", lang = "zh-CN,zh;q=0.9", ip = "203.0.113.9", method = "GET"} = {}) {
  const req = new Request(ORIGIN + "/dl" + q, {method, headers: {"User-Agent": ua, "Accept-Language": lang, "CF-Connecting-IP": ip}});
  if (country !== undefined) Object.defineProperty(req, "cf", {value: country === null ? undefined : {country}});
  return worker.fetch(req, env);
}

const pass = [], fail = [];
async function t(name, fn) { try { fresh(); await fn(); pass.push(name); } catch (e) { fail.push([name, String(e && e.stack || e)]); } }
const eq = (a, b, m) => { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`${m || ""} expected ${JSON.stringify(b)} got ${JSON.stringify(a)}`); };
const ok = (c, m) => { if (!c) throw new Error(m || "assert"); };
const GH = (v, n) => `https://github.com/AODadbase/seamstress/releases/download/v${v}/${n}`;

await t("device_detection", async () => {
  eq(mod.dlDevice(UA.win), "win");
  eq(mod.dlDevice(UA.mac), "mac");
  eq(mod.dlDevice(UA.iphone), "mobile");
  eq(mod.dlDevice(UA.android), "mobile");
  eq(mod.dlDevice(UA.discordAndroid), "mobile");
  eq(mod.dlDevice(UA.linux), "");
  eq(mod.dlDevice(""), "");
  eq(mod.dlDevice("Mozilla/5.0 (compatible; Discordbot/2.0; +https://discordapp.com)"), "");
  eq(mod.dlDevice("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36 TelegramBot (like TwitterBot)"), "");
  eq(mod.dlDevice("Mozilla/5.0 (Windows NT 10.0; ARM64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"), "win");
});

await t("windows_in_china_streams_exe_through_relay", async () => {
  const r = await dl("", {ua: UA.win, country: "CN"});
  eq(r.status, 200);
  eq(await r.text(), "BIN:2.3.2:Seamstress-Setup.exe");
  eq(r.headers.get("cache-control"), "no-store");
  eq(r.headers.get("content-disposition"), 'attachment; filename="Seamstress-Setup.exe"');
});

await t("mac_in_china_streams_dmg", async () => {
  const r = await dl("", {ua: UA.mac, country: "CN"});
  eq(await r.text(), "BIN:2.3.2:Seamstress.dmg");
});

await t("outside_china_redirects_to_github_without_counting", async () => {
  for (const [ua, name] of [[UA.win, "Seamstress-Setup.exe"], [UA.mac, "Seamstress.dmg"]]) {
    const r = await dl("", {ua, country: "US"});
    eq(r.status, 302);
    eq(r.headers.get("location"), GH("2.3.2", name));
    eq(r.headers.get("cache-control"), "no-store");
  }
  ok(!calls.some(u => u.includes("/releases/download/")), "relay did not proxy");
  for (let i = 0; i < 30; i++) eq((await dl("", {country: "DE"})).status, 302, "no rate limit on redirects");
});

await t("unknown_region_goes_through_relay", async () => {
  for (const country of [null, "XX", "T1", "", "zz9"]) {
    fresh();
    const r = await dl("", {country});
    eq(r.status, 200, String(country));
    eq(await r.text(), "BIN:2.3.2:Seamstress-Setup.exe");
  }
  ok(mod.dlViaRelay(undefined) && mod.dlViaRelay({country: "CN"}) && !mod.dlViaRelay({country: "HK"}) && !mod.dlViaRelay({country: "US"}));
});

await t("phone_gets_small_page_without_auto_download", async () => {
  for (const ua of [UA.iphone, UA.android, UA.discordAndroid]) {
    const r = await dl("", {ua, country: "CN"});
    eq(r.status, 200);
    ok(r.headers.get("content-type").startsWith("text/html"));
    eq(r.headers.get("cache-control"), "no-store");
    const h = await r.text();
    ok(h.includes("请在电脑上打开") && h.includes("2.3.2"), "zh copy");
    ok(h.includes(`href="${ORIGIN}/dl?os=win"`) && h.includes(`href="${ORIGIN}/dl?os=mac"`), "two links");
    ok(!/http-equiv="refresh"|location\s*=|<script/i.test(h), "no auto download");
  }
  ok(!calls.some(u => u.includes("/releases/download/")), "nothing downloaded");
});

await t("unknown_desktop_gets_page_in_english", async () => {
  const r = await dl("", {ua: UA.linux, country: "US", lang: "en-US,en;q=0.9"});
  const h = await r.text();
  ok(h.includes("Open this on a computer") && h.includes('lang="en"'));
});

await t("os_param_forces_platform", async () => {
  eq(await (await dl("?os=mac", {ua: UA.win})).text(), "BIN:2.3.2:Seamstress.dmg");
  eq(await (await dl("?os=win", {ua: UA.iphone})).text(), "BIN:2.3.2:Seamstress-Setup.exe");
});

await t("os_param_cannot_inject", async () => {
  for (const q of ["?os=https://evil.example/x.exe", "?os=../../x", "?os=linux", "?os=WIN", "?os=win%0d%0aLocation:%20https://evil",
                   "?url=https://evil.example", "?os=win&next=https://evil.example"]) {
    const r = await dl(q, {ua: UA.linux, country: "US"});
    const loc = r.headers.get("location") || "";
    ok(!loc.includes("evil") && (loc === "" || loc.startsWith("https://github.com/AODadbase/seamstress/")), q + " → " + loc);
    if (q.startsWith("?os=win&")) eq(loc, GH("2.3.2", "Seamstress-Setup.exe"));
    else eq(r.status, 200, q);                                       // 不是 win / mac → 当没传 → 认不出的设备 → 小页面
    const h = r.status === 200 && !loc ? await r.text() : "";
    ok(!h.includes("evil"), "reflected " + q);
  }
});

await t("no_version_falls_back_to_releases", async () => {
  lj = {status: 404, body: ""}; gh = {status: 500, json: {}};
  for (const [ua, country] of [[UA.win, "CN"], [UA.mac, "US"], [UA.iphone, "CN"]]) {
    const r = await dl("", {ua, country});
    eq(r.status, 302);
    eq(r.headers.get("location"), "https://github.com/AODadbase/seamstress/releases/latest");
    eq(r.headers.get("cache-control"), "no-store");
  }
});

await t("upstream_failure_falls_back_to_releases", async () => {
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (u, i) => String(u).includes("/releases/download/v") ? new Response("x", {status: 502}) : realFetch(u, i);
  try {
    const r = await dl("", {country: "CN"});
    eq(r.status, 302);
    eq(r.headers.get("location"), mod.DL_RELEASES);
  } finally { globalThis.fetch = realFetch; }
});

await t("rate_limited_page_for_china", async () => {
  const ip = "198.51.100.4";
  for (let i = 0; i < mod.RL_UPDATE_IP.limit; i++) eq((await dl("", {ip})).status, 200, "try " + i);
  const r = await dl("?os=win", {ip});
  eq(r.status, 429);
  ok(Number(r.headers.get("retry-after")) > 0);
  eq(r.headers.get("cache-control"), "no-store");
  const h = await r.text();
  ok(h.includes("下载的人太多了") && h.includes("稍后重试") && /请 \d+ 分钟后再试/.test(h), "zh busy copy");
  const main = h.indexOf('class="b m"'), rel = h.indexOf("releases/latest");
  ok(main > 0 && rel > main && h.slice(rel - 200, rel).includes('class="s"'), "retry is the main button; Releases is secondary");
  ok(h.includes(`href="${ORIGIN}/dl?os=win"`), "retry keeps the choice");
});

await t("shares_counter_with_auto_update", async () => {
  const ip = "198.51.100.5";
  for (let i = 0; i < mod.RL_UPDATE_IP.limit; i++)
    eq((await worker.fetch(new Request(ORIGIN + "/update/dl/v2.3.2/Seamstress-Setup.exe", {headers: {"CF-Connecting-IP": ip}}), env)).status, 200);
  eq((await dl("", {ip})).status, 429);
});

await t("no_store_without_counter_redirects", async () => {
  fresh(false);
  const r = await dl("", {country: "CN"});
  eq(r.status, 302);
  eq(r.headers.get("location"), mod.DL_RELEASES);
});

await t("head_does_not_count_or_fetch", async () => {
  const ip = "198.51.100.77";
  for (let i = 0; i < mod.RL_UPDATE_IP.limit + 5; i++) {
    const r = await dl("", {ip, method: "HEAD", country: "CN"});
    eq(r.status, 200);
    eq(r.headers.get("cache-control"), "no-store");
    eq(r.headers.get("content-disposition"), 'attachment; filename="Seamstress-Setup.exe"');
  }
  ok(!calls.some(u => u.includes("/releases/download/")), "HEAD fetched the installer");
  eq((await dl("", {ip, country: "CN"})).status, 200, "GET still allowed: HEAD did not use the quota");
});

await t("post_is_not_routed", async () => {
  eq((await worker.fetch(new Request(ORIGIN + "/dl", {method: "POST", body: "x"}), env)).status, 404);
});

await t("download_command_reply_shape", async () => {
  for (const [locale, zh] of [["zh-CN", true], ["zh-TW", true], ["en-US", false], ["ja", false]]) {
    const r = mod.downloadCommandForTest({locale, data: {name: zh ? "下载" : "download"}}, new URL(ORIGIN + "/discord/interactions"));
    const j = await r.json();
    eq(j.type, 4);
    eq(j.data.flags, 64, "ephemeral");
    ok(zh ? j.data.content.includes("下载") : j.data.content.startsWith("Download"), locale);
    const btns = j.data.components[0].components;
    eq(btns.map(b => [b.type, b.style, b.url]), [[2, 5, ORIGIN + "/dl"], [2, 5, ORIGIN + "/dl?os=win"], [2, 5, ORIGIN + "/dl?os=mac"]]);
    ok(btns.every(b => b.label && b.label.length <= 80));
  }
  ok(calls.length === 0, "the command makes no network call");
});

process.stdout.write(JSON.stringify({pass, fail}));
process.exit(fail.length ? 1 : 0);
