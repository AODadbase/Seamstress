// Seamstress 组队中转（Cloudflare Worker + Durable Object），proto 2。
// 每个组队房间一个 Durable Object：记住谁在房间里、谁是领队，把消息转发给房间里的其他人。
// proto 2（2.0.2）另管：压注 / 单挑的 round 与注码快照（bet_snapshot）、名人堂占有记录（hof_sync），
// 并原样转发 profile / settle / bal / debrief（加 from = 发送者 pid，不存）。
// 只经过：随机房间码、Seamstress 的随机 ID、pid（puuid 的哈希，不是 puuid）、游戏昵称、歌曲 ID、注码、时间。
// 房间空了就全部清掉。行为与 tests/mock_relay.py 逐条一致（对照表 tests/relay_parity.md）。
// 2.2 flow：官方中转 + 官方机器人（George 部署的这一份配了 OFFICIAL_BOT_TOKEN / OFFICIAL_CLIENT_SECRET / OFFICIAL_APP_ID）；
// 自部署的中转不配这三项，行为和以前一样。见下面 Discord 段落末尾的说明。

const PROTO = 2;

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    if (url.pathname === "/" || url.pathname === "/ping") {
      return new Response(JSON.stringify({app: "seamstress-relay", ok: true, proto: PROTO, discord: !!env.DISCORD,
                                       discord_v: env.DISCORD ? DISCORD_V : 0, discord_late: env.DISCORD ? 1 : 0,
                                       // discord_voice：1 = 语音认领；2 = 还能 peek（只查不认领，2026-12-27）
                                       discord_voice: env.DISCORD ? 2 : 0, discord_gif: env.DISCORD ? 1 : 0,
                                       // 2.2 flow：official = 这个中转配了官方机器人（/discord/official/*、Authorization: Link）；
                                       // setup_v = 有 /discord/setup（自带机器人一步连接）
                                       official: officialOn(env), setup_v: env.DISCORD ? SETUP_V : 0, update_v: UPDATE_V,
                                       // 2026-12-19：官方应用 id（公开信息，邀请链接里本来就有）：软件用它向本机 Discord 问"你是谁"
                                       ...(officialOn(env) && SNOWFLAKE_RE.test(String(env.OFFICIAL_APP_ID || "")) ? {official_app_id: String(env.OFFICIAL_APP_ID)} : {})}),
        {headers: {"content-type": "application/json"}});
    }
    // 2.3.1：国内网络连不上 GitHub 时，软件经中转查最新版本、下载安装包（只认官方仓库的两个安装包，见下面"自动更新"一段）
    if (url.pathname === "/update/latest" && req.method === "GET") return updateLatest(env);
    if (url.pathname.startsWith("/update/dl/") && req.method === "GET") return updateDownload(req, env, url);
    if (url.pathname === "/dl" && (req.method === "GET" || req.method === "HEAD")) return dlRoute(req, env, url);
    if (url.pathname.startsWith("/discord/")) return discordRoute(req, env, url, ctx);
    // 离线称号（2026-12-21）：没开软件的人也在战报里显示装备的称号（见下面"离线称号"一段）
    if (url.pathname.startsWith("/titles/") || url.pathname.startsWith("/cloud/titles")) {
      if (!env.DISCORD || !env.TITLES) return jres({error: "titles_not_enabled"}, 501);
      return titlesRoute(req, env, url);
    }
    // 云端机器人：Riot ID 绑定（OAuth / 斜杠命令）与绑定表（见下面"云端机器人"一段）
    if (url.pathname === "/link/start" || url.pathname === "/link/callback" || url.pathname === "/cloud/links" || url.pathname === "/cloud/jobs"
        || url.pathname === "/cloud/voice_report" || url.pathname === "/cloud/voice_quota") {
      if (!env.DISCORD) return jres({error: "discord_not_enabled"}, 501);
      if (url.pathname === "/cloud/jobs") return cloudJobs(req, env);
      if (url.pathname === "/cloud/voice_report" && req.method === "GET") return cloudVoiceReport(req, env, url);
      if (url.pathname === "/link/start" && req.method === "GET") return linkStart(env, url);
      if (url.pathname === "/link/callback" && req.method === "GET") return linkCallback(env, url);
      if (url.pathname === "/cloud/links" && req.method === "GET") return cloudLinks(req, env, url);
      if (url.pathname === "/cloud/voice_quota" && req.method === "POST") return cloudVoiceQuota(req, env);
      return jres({error: "not_found"}, 404);
    }
    const m = url.pathname.match(/^\/room\/([a-f0-9]{16,64})$/);
    if (!m) return new Response("not found", {status: 404});
    if (req.headers.get("Upgrade") !== "websocket") return new Response("expected websocket", {status: 426});
    const stub = env.ROOMS.get(env.ROOMS.idFromName(m[1]));
    return stub.fetch(req);
  },
};

// ---- 自动更新（2.3.1）：国内网络 github.com / api.github.com 时通时不通（DNS 污染），workers.dev 一般是通的。
// /update/latest：官方仓库最新 Release 的版本号 + 两个安装包的 sha256（GitHub 服务端算的 asset digest，不改发版流程）。
// /update/dl/v<X.Y.Z>/<文件名>：流式转发 GitHub 上的那个安装包。仓库、文件名、版本号格式全部写死，不是开放代理；
// 转发时只带固定的 User-Agent，不带调用方的任何请求头、也不带中转自己的任何凭据。按 IP 限流 + 全局限流，保护免费额度。
// 软件只在哈希对得上时安装：哈希来自同一次 /update/latest 响应（直连 GitHub 时来自 GitHub API）。
export const UPDATE_V = 1;
export const UPDATE_REPO = "AODadbase/seamstress";
export const UPDATE_ASSETS = {win: "Seamstress-Setup.exe", mac: "Seamstress.dmg"};
export const UPDATE_VER_RE = /^\d{1,4}\.\d{1,4}\.\d{1,4}$/;
const UPDATE_DL_RE = /^\/update\/dl\/v(\d{1,4}\.\d{1,4}\.\d{1,4})\/([A-Za-z0-9.-]{1,64})$/;
const UPDATE_FRESH_MS = 10 * 60 * 1000;       // 10 分钟内直接用缓存
const UPDATE_STALE_MS = 7 * 86400 * 1000;     // GitHub 暂时问不到（限流 / 出错）：7 天内的旧结果照样给（某个确定版本和它自己的哈希，旧一点不影响安全；响应里的 age 用来观察）
export const RL_UPDATE_IP = {limit: 20, ms: 60 * 60 * 1000};     // 每个 IP 每小时 20 次下载（国内运营商 / 校园网常有很多人共用一个出口 IP）
export const RL_UPDATE_ALL = {limit: 300, ms: 60 * 60 * 1000};   // 所有人合计每小时 300 次
const UPDATE_UA = {"User-Agent": "seamstress-relay-update"};
const UPDATE_FAIL_MS = 2 * 60 * 1000;          // GitHub 失败后 2 分钟内不再去问（不把每个请求都打到 GitHub 上）
const UPDATE_TIMEOUT_MS = 8000;
let updateMem = null;                          // 本 isolate 内的缓存 {t, data}
let updateFailT = 0;                           // 本 isolate 内最近一次问 GitHub 失败的时间

function updateParse(rel) {                    // GitHub release JSON → {version, notes, url, assets: {win|mac: {name, size, sha256}}} | null
  const version = String((rel && rel.tag_name) || "").replace(/^[vV]/, "");
  if (!UPDATE_VER_RE.test(version) || rel.draft || rel.prerelease) return null;
  const assets = {};
  for (const [plat, name] of Object.entries(UPDATE_ASSETS)) {
    const a = (rel.assets || []).find(x => x && x.name === name);
    const m = /^sha256:([0-9a-f]{64})$/.exec(String((a && a.digest) || ""));
    if (a && m) assets[plat] = {name, size: Math.max(0, Number(a.size) || 0), sha256: m[1]};
  }
  return {version, notes: String(rel.body || "").slice(0, 4000), url: `https://github.com/${UPDATE_REPO}/releases/tag/v${version}`, assets};
}

// 失败原因的简短代码（只给 503 响应和观察用，不含任何机密）：timeout | fetch_error | no_latest_json | latest_json_<状态码> |
// bad_latest_json | github_<状态码> | bad_release
const updateWhy = (e, fallback) => (e && (e.name === "TimeoutError" || e.name === "AbortError")) ? "timeout"
  : (e && e.updCode) || fallback;
const updErr = code => Object.assign(new Error(code), {updCode: code});

export function updateFromManifest(m) {        // latest.json（tools/release_manifest.py 生成）→ 与 updateParse 同形 | null
  const version = String((m && m.version) || "");
  if (!UPDATE_VER_RE.test(version) || !m.assets || typeof m.assets !== "object") return null;
  const assets = {};
  for (const [plat, name] of Object.entries(UPDATE_ASSETS)) {
    const a = m.assets[plat];
    if (!a) continue;
    const size = Number(a.size);
    if (a.name !== name || !HEX64_RE.test(String(a.sha256 || "")) || !Number.isInteger(size) || size <= 0) return null;   // 有一项不对就整份不要
    assets[plat] = {name, size, sha256: a.sha256};
  }
  if (!Object.keys(assets).length) return null;
  return {version, notes: "", url: `https://github.com/${UPDATE_REPO}/releases/tag/v${version}`, assets};
}

async function updateFetchManifest() {         // github.com 下载通道（不占 API 额度）。2.3.1 起每个 Release 都带 latest.json
  const r = await fetch(`https://github.com/${UPDATE_REPO}/releases/latest/download/latest.json`,
                        {headers: UPDATE_UA, redirect: "follow", signal: AbortSignal.timeout(UPDATE_TIMEOUT_MS)});
  if (r.status !== 200) {
    try { if (r.body) await r.body.cancel(); } catch (e) { /* 不要它 */ }
    throw updErr(r.status === 404 ? "no_latest_json" : "latest_json_" + r.status);
  }
  const text = await r.text();
  if (text.length > 16384) throw updErr("bad_latest_json");
  let m;
  try { m = JSON.parse(text); } catch (e) { throw updErr("bad_latest_json"); }
  const d = updateFromManifest(m);
  if (!d) throw updErr("bad_latest_json");
  return d;
}

async function updateFetchApi(env) {
  // 可选 GH_TOKEN（只读、只用于这个 API 请求；Workers 共用出口 IP，不带 token 容易被 GitHub 限流）。/update/dl 绝不带。
  const auth = /^[A-Za-z0-9_]{20,255}$/.test(String(env.GH_TOKEN || "")) ? {"Authorization": "Bearer " + env.GH_TOKEN} : {};
  const r = await fetch(`https://api.github.com/repos/${UPDATE_REPO}/releases/latest`,
                        {headers: {...UPDATE_UA, "Accept": "application/vnd.github+json", ...auth},
                         signal: AbortSignal.timeout(UPDATE_TIMEOUT_MS)});
  if (r.status !== 200) {
    try { if (r.body) await r.body.cancel(); } catch (e) { /* 不要它 */ }
    throw updErr("github_" + r.status);
  }
  const d = updateParse(await r.json().catch(() => null));
  if (!d) throw updErr("bad_release");
  return d;
}

async function updateFetch(env) {              // 先 latest.json，再 API；都失败 → 抛出，updCode = "latest_json:<原因>,api:<原因>"
  let why1;
  try { return await updateFetchManifest(); } catch (e) { why1 = updateWhy(e, "fetch_error"); }
  try { return await updateFetchApi(env); } catch (e) { throw updErr(`latest_json:${why1},api:${updateWhy(e, "fetch_error")}`); }
}

let updateWhyLast = "";                         // 本 isolate 内最近一次失败的原因

async function updateCached(env) {             // → {data, age} | {why}。内存 → Durable Object（"upd" 实例）→ GitHub
  const now = Date.now();
  if (updateMem && now - updateMem.t < UPDATE_FRESH_MS) return {data: updateMem.data, age: now - updateMem.t};
  let stored = null;
  if (env.DISCORD) {
    try { const r = await storeCall(env, "upd", "/ucache"); if (r.status === 200) stored = await r.json(); } catch (e) { stored = null; }
    if (stored && stored.data && now - stored.t < UPDATE_FRESH_MS) { updateMem = stored; return {data: stored.data, age: now - stored.t}; }
  }
  const old = why => {
    const o = [updateMem, stored].filter(x => x && x.data && now - x.t < UPDATE_STALE_MS).sort((a, b) => b.t - a.t)[0];
    return o ? {data: o.data, age: now - o.t} : {why: why || "unknown"};
  };
  if (now - updateFailT < UPDATE_FAIL_MS) return old(updateWhyLast);
  if (stored && now - (Number(stored.failT) || 0) < UPDATE_FAIL_MS) return old(String(stored.why || ""));
  try {
    const data = await updateFetch(env);
    updateMem = {t: now, data};
    if (env.DISCORD) { try { await storeCall(env, "upd", "/ucache", updateMem); } catch (e) { /* 只是缓存 */ } }
    return {data, age: 0};
  } catch (e) {
    updateFailT = now;
    updateWhyLast = updateWhy(e, "fetch_error");
    if (env.DISCORD) { try { await storeCall(env, "upd", "/ucache", {fail: now, why: updateWhyLast}); } catch (e2) { /* 只是缓存 */ } }
    return old(updateWhyLast);
  }
}

async function updateLatest(env) {
  const c = await updateCached(env);
  if (!c.data) return jres({error: "unavailable", reason: String(c.why || "unknown").slice(0, 120)}, 503);
  return new Response(JSON.stringify({...c.data, repo: UPDATE_REPO, age: Math.round(c.age / 1000)}),
    {headers: {"content-type": "application/json", "cache-control": "no-store"}});
}

async function updateLimit(req, env) {        // → null | {scope, retry_after}。自动更新和 /dl 共用这两个计数器
  const ip = String(req.headers.get("CF-Connecting-IP") || "unknown").slice(0, 64);
  return linkLimits(env, [["ip", "rl:upd:" + (await sha256Hex(ip)).slice(0, 32), RL_UPDATE_IP], ["all", "rl:upd:all", RL_UPDATE_ALL]]);
}

async function updateStream(ver, name, extra = {}) {   // → {resp} | {status}   // 流式转发官方 Release 的安装包（ver / name 已经过白名单）
  const up = await fetch(`https://github.com/${UPDATE_REPO}/releases/download/v${ver}/${name}`, {headers: UPDATE_UA, redirect: "follow"});
  if (up.status !== 200 || !up.body) {
    try { if (up.body) await up.body.cancel(); } catch (e) { /* 不要它 */ }
    return {status: up.status};                   // 失败：调用方按上游状态码处理
  }
  const h = {"content-type": "application/octet-stream", "content-disposition": `attachment; filename="${name}"`, "cache-control": "no-store", ...extra};
  const len = up.headers.get("content-length");
  if (len && /^\d+$/.test(len)) h["content-length"] = len;
  return {resp: new Response(up.body, {status: 200, headers: h})};
}

async function updateDownload(req, env, url) {
  const m = UPDATE_DL_RE.exec(url.pathname);
  if (!m || !Object.values(UPDATE_ASSETS).includes(m[2])) return jres({error: "not_found"}, 404);
  const [, ver, name] = m;
  if (!env.DISCORD) return jres({error: "unavailable"}, 503);          // 没有计数器就不放行（不能不限流）
  const lim = await updateLimit(req, env);
  if (lim) return new Response(JSON.stringify({error: "rate_limited", scope: lim.scope, retry_after: lim.retry_after}),
    {status: 429, headers: {"content-type": "application/json", "retry-after": String(lim.retry_after)}});
  const r = await updateStream(ver, name);
  if (r.resp) return r.resp;
  return jres({error: "upstream", status: r.status}, r.status === 404 ? 404 : 502);
}

// ---- /dl（2.3.x，Discord /下载 的按钮指向这里）：按设备给最新安装包。
// 设备看 User-Agent：手机 / 平板 → 小页面（不自动下载）；Windows → .exe；Mac → .dmg；认不出 → 小页面。?os=win|mac 强制，其他值当没传。
// 地区看 Cloudflare 的 request.cf.country：CN 或判断不了 → 中转代下（GitHub 在国内打不开）；其他国家 → 302 到 GitHub（不占中转流量）。
// 查不到最新版本 → 302 到 Releases 页面。不接受任何外部地址，不是开放跳转。所有响应 no-store。
export const DL_RELEASES = `https://github.com/${UPDATE_REPO}/releases/latest`;
const DL_NOSTORE = {"cache-control": "no-store"};
export function dlDevice(ua) {
  ua = String(ua || "");
  if (/bot|crawl|spider|preview|facebookexternalhit|embedly|slurp/i.test(ua)) return "";   // 链接预览 / 爬虫：给小页面，不代下整个安装包
  if (/Android|iPhone|iPad|iPod|Mobile|Windows Phone/i.test(ua)) return "mobile";
  // 已知：iPad 的"桌面版网页"自称 Macintosh，第一次请求分不出来，会拿到 dmg；页面旁边有 Windows / Mac 按钮兜底
  if (/Windows NT/.test(ua)) return "win";
  if (/Macintosh|Mac OS X/.test(ua)) return "mac";
  return "";
}
export function dlViaRelay(cf) {                // true = 走中转代下
  const c = String((cf && cf.country) || "").toUpperCase();
  return !/^[A-Z]{2}$/.test(c) || c === "CN" || c === "XX" || c === "T1";
}
const dlZh = req => /^zh\b/i.test(String(req.headers.get("Accept-Language") || "").trim());
const escHtml = s => String(s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

function dlPage(req, status, title, body, buttons, extraHeaders = {}, foot = null) {
  const zh = dlZh(req);
  const btn = buttons.map(([href, label, main]) =>
    `<a class="b${main ? " m" : ""}" href="${escHtml(href)}">${escHtml(label)}</a>`).join("")
    + (foot ? `<p class="s">${escHtml(foot[0])}<a href="${escHtml(foot[1])}">${escHtml(foot[2])}</a></p>` : "");
  const html = `<!DOCTYPE html><html lang="${zh ? "zh-CN" : "en"}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>${escHtml(title)}</title><style>
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#0d1330;color:#e9eeff;font:16px/1.6 system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
main{max-width:360px;padding:32px 24px;text-align:center}h1{font-size:20px;margin:0 0 8px;color:#f0d79a}p{margin:0 0 20px;color:#aab3d6}
.b{display:block;margin:10px 0;padding:12px;border:1px solid #3a4677;border-radius:8px;color:#e9eeff;text-decoration:none}
.m{background:#f0d79a;border-color:#f0d79a;color:#141a3a;font-weight:600}.s{font-size:13px;color:#7d88b5;margin-top:18px}.s a{color:#7d88b5}
</style></head><body><main><h1>${escHtml(title)}</h1><p>${escHtml(body)}</p>${btn}</main></body></html>`;
  return new Response(html, {status, headers: {"content-type": "text/html; charset=utf-8", ...DL_NOSTORE, ...extraHeaders}});
}

function dlChooser(req, url, ver) {             // 手机 / 认不出的设备：不自动下载，只给两个明确的链接
  const zh = dlZh(req), base = url.origin + "/dl?os=";
  return dlPage(req, 200, zh ? "请在电脑上打开" : "Open this on a computer",
    zh ? `Seamstress ${ver} 只有 Windows 和 Mac 版。在电脑上打开这个页面，或直接选：` : `Seamstress ${ver} runs on Windows and Mac. Open this page on a computer, or pick one:`,
    [[base + "win", zh ? "Windows 版" : "Windows", false], [base + "mac", zh ? "Mac 版" : "Mac", false]]);
}

function dlBusy(req, url, lim) {               // 国内用户打不开 GitHub：主按钮是"稍后重试"，Releases 放在次要位置
  const zh = dlZh(req), w = waitText(lim.retry_after)[zh ? 0 : 1];
  const retry = url.origin + url.pathname + url.search;
  const r = dlPage(req, 429, zh ? "下载的人太多了" : "Too many downloads right now",
    zh ? `请 ${w}后再试。` : `Please try again in ${w}.`, [[retry, zh ? "稍后重试" : "Try again", true]],
    {"retry-after": String(lim.retry_after)},
    [zh ? "能打开 GitHub 的话，也可以去 " : "If GitHub works for you, try ", DL_RELEASES, zh ? "Releases 页面" : "the Releases page"]);
  return r;
}

async function dlRoute(req, env, url) {
  const q = String(url.searchParams.get("os") || "");
  const dev = q === "win" || q === "mac" ? q : dlDevice(req.headers.get("User-Agent"));
  const c = await updateCached(env);
  if (!c.data) return new Response(null, {status: 302, headers: {location: DL_RELEASES, ...DL_NOSTORE}});
  const ver = c.data.version;
  if (dev !== "win" && dev !== "mac") return dlChooser(req, url, ver);
  const name = UPDATE_ASSETS[dev];
  if (req.method === "HEAD") {                  // 下载工具先发 HEAD：不计限流、不去 GitHub 拉文件
    return new Response(null, {status: 200, headers: {"content-type": "application/octet-stream",
      "content-disposition": `attachment; filename="${name}"`, ...DL_NOSTORE}});
  }
  if (!dlViaRelay(req.cf)) {
    return new Response(null, {status: 302, headers: {location: `https://github.com/${UPDATE_REPO}/releases/download/v${ver}/${name}`, ...DL_NOSTORE}});
  }
  if (!env.DISCORD) return new Response(null, {status: 302, headers: {location: DL_RELEASES, ...DL_NOSTORE}});
  const lim = await updateLimit(req, env);
  if (lim) return dlBusy(req, url, lim);
  const r = await updateStream(ver, name);
  if (r.resp) return r.resp;
  return new Response(null, {status: 302, headers: {location: DL_RELEASES, ...DL_NOSTORE}});
}

// Discord /下载 /download：只有本人可见，三个链接按钮。不发任何网络请求（3 秒内必回）。
function downloadCommand(d, url) {
  const zh = zhOf(d), base = url.origin + "/dl";
  return jres({type: 4, data: {flags: F_EPHEMERAL, allowed_mentions: {parse: []},
    content: zh ? "点下面的按钮下载 Seamstress 最新版。会按你的设备自动选 Windows 或 Mac 版；认错了就点旁边的按钮。"
                : "Download the latest Seamstress below. It picks Windows or Mac for your device; if it guesses wrong, use the other buttons.",
    components: [{type: 1, components: [
      {type: 2, style: 5, url: base, label: zh ? "下载最新版" : "Download"},
      {type: 2, style: 5, url: base + "?os=win", label: "Windows"},
      {type: 2, style: 5, url: base + "?os=mac", label: "Mac"}]}]}});
}

export const downloadCommandForTest = (d, url) => downloadCommand(d, url);

const MAX_PEERS = 8;
const MAX_MSG = 8192;                       // 单条消息上限（JS 字符数）
const ROUND_RE = /^(\d{1,24}|cs-[0-9a-f]{12})$/;
const GAME_RE = /^\d{1,24}$/;
const PID_RE = /^[0-9a-f]{16}$/;
const WH_RE = /^[0-9a-f]{12}$/;
const SK_RE = /^[0-9a-f]{32}$/;             // hello.sk：每个软件进程的随机密钥（只留在中转，peers 里不发出去）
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
      .filter(a => a && a.id)
      .map(a => { const {sk, ...pub} = a; return pub; });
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
      // 同一台电脑上的同一个账号（同 pid、同密钥 sk）又连上来了：旧连接是断线 / 崩溃 / 重启前留下、还没被回收的"幽灵"，
      // 踢掉旧的、收下新的。以前一律拒绝新的（dup_pid），要等幽灵超时，期间自己看不到队友、队友那边挂着一个失联的自己。
      // sk 存在那台电脑上、不出中转（peers 里去掉了）：房间里别人拿得到 pid 也冒充不了、踢不掉人；
      // 同一个账号在另一台电脑上 sk 不同，照旧 dup_pid（m10）。不带 sk 的旧客户端行为不变。
      const sk = SK_RE.test(String(d.sk || "")) ? String(d.sk) : "";
      if (pid && sk) {
        for (const w of this.state.getWebSockets()) {
          if (w === ws) continue;
          const a = w.deserializeAttachment();
          if (a && a.pid === pid && a.sk === sk) {
            try { w.serializeAttachment({}); } catch (e) {}
            try { w.close(4010, "replaced"); } catch (e) {}
          }
        }
      }
      if (pid && this.peers(ws).some(p => p.pid === pid)) {     // 同一个 pid 已在房间里（m10：另一个进程）
        this.send(ws, {type: "hello_err", reason: "dup_pid"});
        try { ws.close(4009, "dup_pid"); } catch (e) {}
        return;
      }
      const proto = Number.isInteger(d.proto) ? Math.max(0, Math.min(99, d.proto)) : 0;
      const hof = TITLE_RE.test(String(d.hof || "")) ? String(d.hof) : "";
      ws.serializeAttachment({id: s64(d.id), name: s64(d.name), setup: s64(d.setup), player: s64(d.player),
        version: s64(d.version), pid, tag: s64(d.tag), level: Number.isInteger(d.level) ? Math.max(0, Math.min(1e6, d.level)) : 0,
        proto, hof, wh: WH_RE.test(String(d.wh || "")) ? String(d.wh) : "", sk});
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
//   （2.2.x，/ping 的 discord_gif = 1：整卡也可以是 /<钥匙>/card.gif、cardcm.gif——GIF 动图，content-type 按字节认）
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
// - R212 fix（/ping 的 discord_voice = 1）：POST /discord/voice = 赛后语音播报的"谁来说"。同一局（match_id）在同一个语音频道
//   只播一次：第一个认领的客户端得到 {ok, speak: true}，之后的都是 {ok, speak: false}（各自跳过，不出声）。认领用和战报去重
//   同一种 Durable Object，1 天后清空。调用者要带有效的机器人 token（向 Discord 核对，不保存）。
//   R212 fix S6：只接受**能进这个语音频道的机器人**的认领：GET /users/@me（是机器人）+ GET /channels/<语音频道>（这个机器人
//   看得到它、它确实是语音 / 舞台频道，顺便拿到所在服务器）；看不到 → 403，不占认领。认领按 服务器 + 语音频道 + 对局 记
//   （vc:服务器:语音频道:对局）；客户端带了 guild_id 就必须和频道所在的服务器一致。这样别人拿自己的机器人 token、知道你的
//   语音频道 id 和对局 id 也抢不走认领（他的机器人不在你的服务器里）。
// - 2.2 flow（/ping 的 setup_v = 1）：POST /discord/setup = 自带机器人"一步连接"：只要 token（Authorization: Bot …），
//   这里向 Discord 查应用 id / 公钥（和 /discord/post 存到同一处），交互端点不是本中转就顺手 PATCH 上（失败不致命），
//   再列出机器人所在的服务器（≤ 20 个）和每个服务器的文字频道。设置页因此不再需要 Application ID / Public Key。
// - 2.2 flow（/ping 的 official = true）：官方机器人。中转的主人用 wrangler secret 配 OFFICIAL_BOT_TOKEN / OFFICIAL_CLIENT_SECRET，
//   wrangler.toml [vars] 配 OFFICIAL_APP_ID。用户在浏览器里走 OAuth2（/discord/official/start → Discord 授权页 →
//   /discord/official/callback）：**只信 code 换回来的 guild**（不信地址栏里的 guild_id），生成一把 Link key（32 hex）
//   永久绑定到这个服务器；软件按 state 轮询（/discord/official/poll）拿到 key 和频道列表。之后 /discord/post、/edit、/players
//   带 `Authorization: Link <key>`：这里换成官方机器人的 token 发，**频道必须属于这个 key 的服务器**（先 GET /channels/<id> 核对，
//   否则 403 channel_not_linked）；/edit、/players 另外要求这条战报是同一个服务器的 Link 发的（meta.guild）。
//   /discord/voice 对 Link 一律 501 official_no_voice：语音播报是软件在本机拿机器人 token 连网关，官方 token 不出中转。
// 存的只有：显示名、英雄名、本局数字和图片；没有 puuid、token、Webhook。Link key 只对应 {服务器 id, 服务器名}。
// 例外（云端机器人）：用户自己用 /绑定 或 OAuth 绑定的 {Riot ID, puuid, 服务器} 按 Discord 服务器存（"lk:<服务器>"），/解绑 即删。
// =====================================================================================================
const DISCORD_API = "https://discord.com/api/v10";
const DISCORD_V = 5;                          // 5 = 走势下拉（按所选的线在这里合成图，round 4）
//                         // /ping 的 discord_v：2 = 整局图 / 全场排名 / 成就按钮（R210）；3 = 下拉框 / 八维对比 / 押注（rework）；4 = 维度明细 / 每人走势 / 编辑核对调用者（round 3）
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
// 2.2 flow
const SETUP_V = 1;                            // /ping 的 setup_v：1 = 有 /discord/setup
const SETUP_GUILDS_MAX = 20;                  // /discord/setup 最多列出这么多个服务器
const LINK_KEY_RE = /^[0-9a-f]{32}$/;
const STATE_RE = /^[0-9a-f]{32}$/;
const STATE_TTL_MS = 60 * 60 * 1000;          // OAuth 回调结果等软件来取，最多 1 小时
const VERIFIER_RE = /^[0-9a-f]{64}$/;         // 2.2 fix B1：poll 只认 verifier（state = sha256(verifier) 前 32 hex，链接里只有 state）
const LINK_IDLE_MS = 365 * 86400000;          // Link key 一年没用过就清掉（每用一次往后顺延）
// 2.2 fix B2 / R2-S1：Link（官方机器人）限流。只数真正发给 Discord 的战报（去重命中 dup 不算）：
// 每把 key 每分钟 10 条、每个频道每小时 40 条（按频道而不是服务器：同一服务器里几个车队各用各的频道互不挤占；
// 同一频道里 3–4 个车队同时打大乱斗 ≈ 每小时 12–16 局，也够用）。
// 同一把 key 一小时里 20 次频道核对失败（channel_not_linked）→ 这一小时里先封掉。计数在 Durable Object 里（"rl:…" 实例）。
// 界面文案（i18n dc_err_rate_limited*）要和这里的数字一致。
const RL_KEY = {limit: 10, ms: 60 * 1000};
const RL_CHANNEL = {limit: 40, ms: 60 * 60 * 1000};
const RL_BAD = {limit: 20, ms: 60 * 60 * 1000};
const CHG_TTL_MS = 86400000;                  // 频道 → 服务器 的核对结果缓存 1 天（"chg:<频道>" 实例）
// George 2026-12-19（方案甲）：海克斯大乱斗这类 Riot 不给对局详情的模式，客户端随 Link 战报带一小包结构化结果（voice_report），
// 存 "vr:<服务器>:<局>"：先写为准（之后的写入丢弃）、15 分钟过期、云端机器人 GET /cloud/voice_report 读一次即删。
// 包里只有 puuid 和编号（名次、MVP、档位、触发词、句子 id、称号 id），没有自由文本；名字 / 英雄由云端用自己的参赛名单补。
// 规则和 seamstress/voice_relay.py 的 parse() 一致。
const VR_MAX = 2048;
const VR_TTL_MS = 15 * 60 * 1000;
const VR_PLAYERS = 5;
const VR_PUUID_RE = /^[A-Za-z0-9_-]{40,100}$/;
const VR_ID_RE = /^[A-Za-z0-9_.:-]{1,48}$/;
const VR_TRIG_RE = /^[a-z_]{1,32}$/;
// 2026-12-20 快速播报：第 2 版（voice_report_v2）= 第 1 版 + "pf"（评分档案）+ 每人 k / d / a（0–99 整数）和 s（{维度名: 0–100 整数}，
// 维度名单正好是这个档案的维度）。和 seamstress/voice_relay.py 的 parse() / score8.PROFILES 一致。两版存在同一个 vr: 实例里，
// 云端带 ?v=2 取第 2 版（没有就给第 1 版），旧云端不带 v 只拿第 1 版。存成功后经 cloudjobs 的 WebSocket 推一条 {t:"vr"} 通知。
const VR_DIMS = {sr: ["kda", "dmg", "tank", "farm", "support", "cc", "map", "survive"],
                 aram: ["kda", "dmg", "tank", "farm", "support", "cc", "survive"],
                 generic: ["kda", "dmg", "tank", "farm", "support", "cc", "map", "survive"]};
const VR_KDA_MAX = 99, VR_SCORE_MAX = 100;
const LINK_TEXT_MAX = 4000;                   // Link 主消息里文字的总量上限
const OFFICIAL_PERMS = 3197952;               // 查看频道 1024 + 发送消息 2048 + 嵌入链接 16384 + 附加文件 32768 + 连接 1048576 + 说话 2097152（= voice.INVITE_PERMS；云端机器人要进语音念、在语音频道的聊天里发）

const jres = (obj, status = 200) => new Response(JSON.stringify(obj), {status, headers: {"content-type": "application/json"}});

async function sha256Hex(s) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(String(s)));
  return Array.from(new Uint8Array(d), x => x.toString(16).padStart(2, "0")).join("");
}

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

async function discordRoute(req, env, url, ctx) {
  if (!env.DISCORD) return jres({error: "discord_not_enabled"}, 501);
  const p = url.pathname;
  if (p === "/discord/interactions" && req.method === "POST") return interactions(req, env, url, ctx);
  if (p === "/discord/post" && req.method === "POST") return postReport(req, env, url);
  if (p === "/discord/edit" && req.method === "POST") return editReport(req, env, url);
  if (p === "/discord/players" && req.method === "POST") return latePlayers(req, env, url);
  if (p === "/discord/voice" && req.method === "POST") return voiceClaim(req, env);
  if (p === "/discord/setup" && req.method === "POST") return setupBot(req, env, url);
  if (p === "/discord/official/start" && req.method === "GET") return officialStart(env, url);
  if (p === "/discord/official/callback" && req.method === "GET") return officialCallback(env, url);
  if (p === "/discord/official/poll" && req.method === "GET") return officialPoll(env, url);
  if (p === "/discord/official/channels" && req.method === "POST") return officialChannels(req, env);
  if (p === "/discord/official/unlink" && req.method === "POST") return officialUnlink(req, env);
  const m = p.match(new RegExp("^/discord/img/([0-9a-f]{24})/" + IMG_SLOT + "\\.(png|gif)$"));
  if (m && req.method === "GET") {
    // 走势重画图（t + 3 个字母 = 所选线的位图）是现算的：同一组选择 10 分钟内直接用边缘缓存
    const drawn = TREND_SLOT_RE.test(m[2]);
    const cache = drawn && typeof caches !== "undefined" && caches.default ? caches.default : null;
    if (cache) {
      const hit = await cache.match(req).catch(() => null);
      if (hit) return hit;
    }
    const r = await storeCall(env, "g:" + m[1], "/img/" + m[2]);
    if (!r.ok) return new Response("not found", {status: 404});
    // 2.2.x（/ping 的 discord_gif = 1）：整卡可以是 GIF 动图（胜 / 负字标扫光）。类型按存的字节认，不按地址后缀
    const bytes = new Uint8Array(await r.arrayBuffer());
    const gif = bytes.length > 3 && bytes[0] === 0x47 && bytes[1] === 0x49 && bytes[2] === 0x46;
    const res = new Response(bytes, {headers: {"content-type": gif ? "image/gif" : "image/png", "cache-control": drawn ? "public, max-age=600" : "public, max-age=86400"}});
    if (cache) await cache.put(req, res.clone()).catch(() => {});
    return res;
  }
  return new Response("not found", {status: 404});
}

async function postReport(req, env, url) {
  const who = await callerOf(req, env);                   // 2.2 flow：Bot <token> 或 Link <key>
  if (who.res) return who.res;
  const auth = who.auth, link = who.link;
  const raw = await req.text();
  if (raw.length > POST_MAX) return jres({error: "too_large"}, 413);
  let d;
  try { d = JSON.parse(raw); } catch (e) { return jres({error: "bad_json"}, 400); }
  let channel = String(d.channel_id || "");
  if (!SNOWFLAKE_RE.test(channel)) return jres({error: "bad_channel"}, 400);
  if (!d.message || typeof d.message !== "object" || !Array.isArray(d.players) || d.players.length > PLAYERS_MAX) return jres({error: "bad_payload"}, 400);
  let inVoice = false;
  if (link) {                                             // Link：只能发到这个 key 绑定的服务器里的频道
    // George 2026-12-19：「我所在的语音频道」：发帖人此刻在这个服务器的语音里、机器人在那儿能发言 → 改发到语音频道自带的文字聊天；
    // 否则（不在语音 / 查不到 / 没权限 / key 绑死在一个频道）照发到原来选的频道，不报错。
    const vc = await voiceChannelOf(env, auth, link, d);
    if (vc) { channel = vc; inVoice = true; }
    const bad = await linkChannel(env, auth, link, channel);
    if (bad) return bad;
    // 2.2 fix B2：只放行战报用得到的组件结构、强制不提及、去掉链接；按 key / 服务器限流
    const msg = linkMessage(d.message);
    if (!msg) return jres({error: "bad_payload"}, 400);
    d.message = msg;
    linkTexts(d);
  }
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
  // 2.2 fix S4：自带机器人换了中转（官方 ↔ 自己的）以后，交互端点还指着旧中转 → 按钮会"交互失败"。发帖时顺手对一下，
  // 不一致就改成本中转（失败不影响发帖，回执里 endpoint_set = false）。官方机器人的端点由中转主人在开发者后台配，不动。
  let endpointSet = true;
  if (!link) endpointSet = await ensureEndpoint(auth, app, url);
  // 2) 去重：同一局（match_id）在同一个频道只发第一条。认领是一个 Durable Object 里的单线程操作，先到先得。
  const matchId = MATCH_ID_RE.test(String(d.match_id || "")) ? String(d.match_id) : "";
  // 云端机器人 S4：同一服务器里软件（客户端）已经发过这一局 → 云端让路。
  // - 客户端发帖（不带 skip_if_guild_posted）成功后记 dg:<服务器>:<局>。服务器：Link → key 绑定的服务器；自带机器人 → 频道实际所在
  //   的服务器（频道 → 服务器缓存 1 天）；包里带了 guild_id 就必须一致，没带（老客户端）就用查到的；Webhook 不经过这里，不记。
  // - 云端发帖带 guild_id + skip_if_guild_posted: true → dg 已有 → {ok, dup: true, reason: "guild_posted"}，不发。
  //   这个标记只会让调用方自己的这条战报不发，不用核对是谁；云端自己的帖子不记 dg（同一局同一服务器的两个语音频道都要发）。
  const skipIfGuild = d.skip_if_guild_posted === true;
  const wantGuild = SNOWFLAKE_RE.test(String(d.guild_id || "")) ? String(d.guild_id) : "";
  let postGuild = link ? link.guild_id : "";
  // REVIEW-2 R1：自带机器人的客户端没带 guild_id（老版本 / 升级后没打开过设置）→ 中转自己用 channelGuild 查（1 天缓存）补上
  if (!link && matchId && skipIfGuild) postGuild = wantGuild;
  else if (!link && matchId) {
    const real = await channelGuild(env, auth, channel);
    postGuild = !wantGuild || real === wantGuild ? real : "";
  }
  const guildMark = matchId && postGuild ? `dg:${postGuild}:${matchId}` : "";
  if (skipIfGuild && guildMark) {
    const seen = await storeCall(env, guildMark, "/claimed");
    if (seen.ok) return jres({ok: true, dup: true, reason: "guild_posted"});
  }
  // 方案甲：Link 战报带的 voice_report（只有 Link：key 绑定的服务器就是存放的服务器）。发出去了、或者队友先发了（dup）都存；先写为准
  const vr1 = link && matchId ? voiceReportOf(d.voice_report) : null;
  const vr2 = link && matchId ? voiceReportOf(d.voice_report_v2) : null;
  const vrBody = {vr: vr1 && vr1.v === 1 ? vr1 : null, vr2: vr2 && vr2.v === 2 ? vr2 : null};
  const vr = vrBody.vr || vrBody.vr2;
  const saveVr = async () => {
    if (!vr) return false;
    if (!(await storeCall(env, `vr:${link.guild_id}:${matchId}`, "/vput", vrBody)).ok) return false;
    // 快速播报：告诉云端"这一局有素材了"（只有服务器和局号；云端只理会自己正在跟踪的对局）。推不出去（云端不在线）不影响发帖
    try { await storeCall(env, "cloudjobs", "/jobs/note", {t: "vr", guild: link.guild_id, match: matchId}); } catch (e) { /* 不影响 */ }
    return true;
  };
  const claimName = matchId ? `dd:${channel}:${matchId}` : "";
  if (claimName) {
    const c = await storeCall(env, claimName, "/claim", {hours: DEDUP_HOURS});
    if (c.status === 409) return jres(Object.assign({ok: true, dup: true}, vr && await saveVr() ? {voice_report: true} : {}));
  }
  const unclaim = async () => { if (claimName) await storeCall(env, claimName, "/drop", {}); };
  if (link) {                                   // R2-S1：认领成功（这一局确实要由这条请求发出）以后才计数；超了就放掉认领，队友稍后还能补发
    const lim = await linkLimit(env, link, channel);
    if (lim) { await unclaim(); return lim; }
  }
  // 方案甲：认领成功、没超限 → 先存语音素材再发 Discord（客户端画图 / 等短评慢时云端也能早点取到；发帖失败的话素材 15 分钟后自己过期）
  const vrSaved = vr ? await saveVr() : false;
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
  const put = await storeCall(env, "g:" + key, "/put", {ttl_days: ttl, labels, players, images, app: appId, guild: link ? link.guild_id : "",
                                                         trend: trendOf(d.trend),
                                                         board: String(d.board || "").slice(0, 3900), ach: String(d.ach || "").slice(0, 3900),
                                                         ach_by: achByOf(d.ach_by),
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
  if (guildMark && !skipIfGuild) await storeCall(env, guildMark, "/claim", {hours: DEDUP_HOURS});   // S4：这个服务器里已经有一份了
  const out = {ok: true, key, message_id: String(msg.id || ""), app_id: appId, edit: true, channel_id: channel};
  if (inVoice) out.voice_channel = true;
  if (vrSaved) out.voice_report = true;
  if (!endpointSet) out.endpoint_set = false;
  return jres(out);
}

// ---------- 2.2 flow：调用者（Bot / Link）----------
// → {auth: 发给 Discord 的 Authorization, link: null | {key, guild_id, guild_name}}；不行 → {res: 错误响应}
async function callerOf(req, env) {
  const h = req.headers.get("Authorization") || "";
  if (/^Bot [\w.-]{20,200}$/.test(h)) return {auth: h, link: null};
  const m = h.match(/^Link ([0-9a-f]{32})$/);
  if (!m) return {res: jres({error: "bad_token"}, 401)};
  if (!env.OFFICIAL_BOT_TOKEN) return {res: jres({error: "official_not_enabled"}, 501)};
  const link = await linkOf(env, m[1]);
  if (!link) return {res: jres({error: "bad_link"}, 401)};
  return {auth: "Bot " + env.OFFICIAL_BOT_TOKEN, link};
}

async function linkOf(env, key) {
  if (!LINK_KEY_RE.test(String(key || ""))) return null;
  const r = await storeCall(env, "link:" + key, "/link");
  if (!r.ok) return null;
  const j = await r.json().catch(() => null);
  if (!j || !SNOWFLAKE_RE.test(String(j.guild_id || ""))) return null;
  return {key, guild_id: String(j.guild_id), guild_name: String(j.guild_name || ""),
          channel_id: SNOWFLAKE_RE.test(String(j.channel_id || "")) ? String(j.channel_id) : ""};
}

// George 2026-12-19：Link 发帖带 voice_first: true + voice_user_id（雪花）→ 这个用户此刻在 key 绑定的服务器里的哪个语音频道
// （GET /guilds/<服务器>/voice-states/<用户>，只查这一个服务器）→ 语音 / 舞台频道的 id；官方机器人在那儿看得到、能发消息才算。
// 任何一步不行（不在语音 404、频道不在这个服务器、权限算不出来或不够、key 是 /连接软件 绑死在一个频道的）→ ""（调用方照发原频道）。
async function voiceChannelOf(env, auth, link, d) {
  if (d.voice_first !== true || link.channel_id) return "";
  const uid = String(d.voice_user_id || "");
  if (!SNOWFLAKE_RE.test(uid)) return "";
  try {
    const r = await fetch(`${DISCORD_API}/guilds/${link.guild_id}/voice-states/${uid}`, {headers: {Authorization: auth}});
    if (!r.ok) return "";
    const vs = await r.json().catch(() => null);
    const vc = String((vs || {}).channel_id || "");
    if (!SNOWFLAKE_RE.test(vc)) return "";
    if (vs.guild_id != null && String(vs.guild_id) !== link.guild_id) return "";
    const [c, perms] = await Promise.all([fetch(`${DISCORD_API}/channels/${vc}`, {headers: {Authorization: auth}}),
                                          botPerms(auth, link.guild_id)]);
    if (!c.ok) return "";
    const ch = await c.json().catch(() => null);
    if (!ch || String(ch.guild_id || "") !== link.guild_id || ![2, 13].includes(Number(ch.type))) return "";
    if (!perms || perms.base == null || !canSend(perms, link.guild_id, ch)) return "";   // 算不出权限也不冒险：退回原频道
    await storeCall(env, "chg:" + vc, "/chg", {guild_id: link.guild_id, ms: CHG_TTL_MS});
    return vc;
  } catch (e) { return ""; }
}

// 频道 → 服务器（"chg:<频道>" 缓存 1 天；没缓存 → 用调用者的 token GET /channels/<id>）；不知道 → ""（S4 用，失败不影响发帖）
async function channelGuild(env, auth, channel) {
  const hit = await storeCall(env, "chg:" + channel, "/chg");
  if (hit.ok) return String((await hit.json().catch(() => ({}))).guild_id || "");
  try {
    const c = await fetch(DISCORD_API + "/channels/" + channel, {headers: {Authorization: auth}});
    if (!c.ok) return "";
    const gid = String(((await c.json().catch(() => ({}))) || {}).guild_id || "");
    if (!SNOWFLAKE_RE.test(gid)) return "";
    await storeCall(env, "chg:" + channel, "/chg", {guild_id: gid, ms: CHG_TTL_MS});
    return gid;
  } catch (e) { return ""; }
}

// Link：频道必须在这个 key 绑定的服务器里（用官方机器人问 Discord）。通过 → null；否则错误响应。
// 2.2 fix B2：核对结果（频道 → 服务器）缓存 1 天，少打 Discord；同一把 key 核对失败太多次 → 先封一小时（429 link_blocked），
// 免得乱猜频道 id 的请求把官方机器人在 Discord 那边的"无效请求"额度用光。
async function linkChannel(env, auth, link, channel) {
  const badName = "rl:bad:" + link.key;
  const blocked = await storeCall(env, badName, "/hit", {limit: RL_BAD.limit, ms: RL_BAD.ms, peek: true});
  if (blocked.status === 429) return jres({error: "link_blocked"}, 429);
  const fail = async () => { await storeCall(env, badName, "/hit", {limit: RL_BAD.limit, ms: RL_BAD.ms}); return jres({error: "channel_not_linked"}, 403); };
  if (link.channel_id && channel !== link.channel_id) return fail();     // /连接软件 拿到的 key 只能发到发命令的那个频道
  let gid = "";
  const hit = await storeCall(env, "chg:" + channel, "/chg");
  if (hit.ok) gid = String((await hit.json().catch(() => ({}))).guild_id || "");
  if (!gid) {
    try {
      const c = await fetch(DISCORD_API + "/channels/" + channel, {headers: {Authorization: auth}});
      if (c.status === 403 || c.status === 404) return fail();
      if (!c.ok) return jres({error: "discord", status: c.status}, 502);
      const ch = await c.json().catch(() => ({}));
      gid = String((ch || {}).guild_id || "");
    } catch (e) { return jres({error: "discord_unreachable"}, 502); }
    if (SNOWFLAKE_RE.test(gid)) await storeCall(env, "chg:" + channel, "/chg", {guild_id: gid, ms: CHG_TTL_MS});
  }
  if (gid !== link.guild_id) return fail();
  return null;
}

// 2.2 fix B2 / R2-S1：Link 限流（/post）。超了 → 429 {error: rate_limited, scope: "key"|"channel", retry_after 秒}。
// 每个计数器原子地检查并记；后一个满了就把前一个退回（REVIEW-2 R3，同 linkLimits），免得一边满了另一边白记一次。
async function linkLimit(env, link, channel) {
  const lim = await linkLimits(env, [["key", "rl:key:" + link.key, RL_KEY], ["channel", "rl:ch:" + channel, RL_CHANNEL]]);
  if (!lim) return null;
  const rl = lim.scope === "key" ? RL_KEY : RL_CHANNEL;
  return jres({error: "rate_limited", scope: lim.scope, limit: rl.limit, per: rl.ms >= 3600000 ? "hour" : "minute",
               retry_after: lim.retry_after || 60}, 429);
}

// 2.2 fix B2：Link 调用的主消息白名单。只认战报用到的 Components V2 结构：
// Container(17) / 文字(10) / 图(12，地址只能是本局图片 {IMG}/<名>.png 或 .gif) / 分隔(14) / 按钮行(1)：按钮(2，非链接样式，custom_id 必须是 ss|{K}|…) /
// 下拉(3，custom_id 同上)。不收 content / embeds / 附件；flags 只留 V2；allowed_mentions 一律 {parse: []}；文字里的 @everyone / @here /
// 链接去掉。结构不对 → null（400 bad_payload）。
const CID_RE = /^ss\|\{K\}\|\d{1,2}\|[a-z]$/;
const IMG_URL_RE = new RegExp("^\\{IMG\\}/" + IMG_SLOT + "\\.(png|gif)$");   // 和取图路由一致：discord_gif = 1 时整卡是 .gif
// 2026-12-18："成就"按钮的每人版 {键: 文字}，键 = "p:" + pid(puuid)（16 hex，同 friends.pid；没有 puuid 时退回 Riot ID 小写去空白）：
// 最多 10 份、键 ≤ 64、文字 ≤ 3900；点按钮的人在这个服务器 /绑定 过、puuid（或 Riot ID）对得上 → 给他自己的成就在最前的那份；
// 没绑定 / 对不上 / 私信里 → 默认版 meta.ach。不存 puuid。
const ACH_BY_MAX = 10;
function achRid(s) { return String(s || "").replace(/\s+/g, "").toLowerCase(); }
function achByOf(v) {
  const out = {};
  if (!v || typeof v !== "object" || Array.isArray(v)) return out;
  for (const [k, t] of Object.entries(v).slice(0, 4 * ACH_BY_MAX)) {
    const rid = achRid(k);
    if (rid && rid.length <= 64 && typeof t === "string" && t) out[rid] = t.slice(0, 3900);
    if (Object.keys(out).length >= ACH_BY_MAX) break;
  }
  return out;
}
async function achFor(env, d, key, meta) {
  if (!meta || !meta.achn) return "";
  const guild = String((d || {}).guild_id || ""), user = String((((d || {}).member || {}).user || {}).id || "");
  if (!SNOWFLAKE_RE.test(guild) || !SNOWFLAKE_RE.test(user)) return "";
  try {
    const r = await storeCall(env, "lk:" + guild, "/ulinks");
    const rec = r.ok ? (((await r.json().catch(() => ({}))).links || {})[user]) : null;
    if (!rec || (!rec.puuid && !rec.riot_id)) return "";
    const a = await storeCall(env, "g:" + key, "/achby");
    const by = a.ok ? ((await a.json().catch(() => ({}))).by || {}) : {};
    // 先按 puuid 对（客户端的键 = "p:" + friends.pid(puuid)；改名也对得上），再按绑定时的 Riot ID（报告里没有 puuid 时）
    const pk = rec.puuid ? "p:" + (await sha256Hex("seamstress-pid:" + rec.puuid)).slice(0, 16) : "";
    return String((pk && by[pk]) || (rec.riot_id && by[achRid(rec.riot_id)]) || "");
  } catch (e) { return ""; }
}
function cleanText(s, max = 4000) {
  return String(s == null ? "" : s).slice(0, max)
    .replace(/\[([^\]\n]{0,200})\]\(\s*<?[a-z][a-z0-9+.-]*:[^)\s]*>?\s*\)/gi, "$1")       // [文字](链接) → 文字
    .replace(/<?\b[a-z][a-z0-9+.-]{1,20}:\/\/[^\s<>]*>?/gi, "")                              // 裸链接
    .replace(/\b(?:discord(?:app)?\.com\/invite|discord\.gg)\/[\w-]+/gi, "")                  // 邀请链接（不带协议也会被认出来）
    .replace(/@(everyone|here)/gi, "@\u200b$1")
    .replace(/<@[!&]?\d{1,21}>/g, "@\u200b");
}
function linkComponent(c, depth, budget) {
  if (!c || typeof c !== "object" || Array.isArray(c) || depth > 3) return null;
  const type = Number(c.type);
  const kids = list => {
    if (!Array.isArray(list) || list.length > 40) return null;
    const out = [];
    for (const k of list) { const v = linkComponent(k, depth + 1, budget); if (!v) return null; out.push(v); }
    return out;
  };
  if (type === 17) {
    const components = kids(c.components);
    if (!components) return null;
    const o = {type, components};
    if (Number.isInteger(c.accent_color) && c.accent_color >= 0 && c.accent_color <= 0xffffff) o.accent_color = c.accent_color;
    if (c.spoiler === true) o.spoiler = true;
    return o;
  }
  if (type === 10) {
    const content = cleanText(c.content, 4000);
    budget.n -= content.length;
    return budget.n < 0 ? null : {type, content};
  }
  if (type === 14) return {type, divider: c.divider !== false, spacing: c.spacing === 2 ? 2 : 1};
  if (type === 12) {
    if (!Array.isArray(c.items) || !c.items.length || c.items.length > 10) return null;
    const items = [];
    for (const it of c.items) {
      const u = String(((it || {}).media || {}).url || "");
      if (!IMG_URL_RE.test(u)) return null;
      const o = {media: {url: u}};
      if (it.description) o.description = cleanText(it.description, 1000);
      if (it.spoiler === true) o.spoiler = true;
      items.push(o);
    }
    return {type, items};
  }
  if (type === 1) {
    const components = kids(c.components);
    if (!components || !components.length || components.length > 5 || components.some(k => k.type !== 2 && k.type !== 3)) return null;
    return {type, components};
  }
  if (type === 2) {
    const style = Number(c.style), cid = String(c.custom_id || "");
    if (![1, 2, 3, 4].includes(style) || !CID_RE.test(cid)) return null;
    const o = {type, style, label: cleanText(c.label, 80), custom_id: cid};
    if (c.disabled === true) o.disabled = true;
    return o;
  }
  if (type === 3) {
    const cid = String(c.custom_id || "");
    if (!CID_RE.test(cid) || !Array.isArray(c.options) || !c.options.length || c.options.length > 25) return null;
    const options = c.options.map(op => {
      const o = {label: cleanText((op || {}).label, 100) || "-", value: String((op || {}).value || "").slice(0, 100)};
      if (op && op.description) o.description = cleanText(op.description, 100);
      if (op && op.default === true) o.default = true;
      return o;
    });
    const o = {type, custom_id: cid, options};
    if (c.placeholder) o.placeholder = cleanText(c.placeholder, 150);
    if (Number.isInteger(c.min_values) && c.min_values >= 0 && c.min_values <= 25) o.min_values = c.min_values;
    if (Number.isInteger(c.max_values) && c.max_values >= 1 && c.max_values <= 25) o.max_values = c.max_values;
    return o;
  }
  return null;
}
function linkComponents(list, budget) {
  if (!Array.isArray(list) || !list.length || list.length > 40) return null;
  const out = [];
  for (const c of list) { const v = linkComponent(c, 0, budget); if (!v) return null; out.push(v); }
  return out;
}
export function linkMessage(m) {      // export：tests/test_relay_link_gif.py 拿客户端真实主消息过一遍白名单
  if (!m || typeof m !== "object") return null;
  const components = linkComponents(m.components, {n: LINK_TEXT_MAX});
  return components ? {flags: F_V2, components, allowed_mentions: {parse: []}} : null;
}
// 按钮之后"仅你可见"的文字 / 回执也是官方机器人发的：同样去掉链接和 @everyone；回执组件不合规 → 不要（走文字版）
function linkTexts(d) {
  for (const k of ["board", "ach", "extra", "mtext"]) if (typeof d[k] === "string") d[k] = cleanText(d[k], 3900);
  if (d.ach_by && typeof d.ach_by === "object") for (const k of Object.keys(d.ach_by)) d.ach_by[k] = cleanText(d.ach_by[k], 3900);
  if (d.labels && typeof d.labels === "object") for (const k of Object.keys(d.labels)) d.labels[k] = cleanText(d.labels[k], 80);
  for (const pl of d.players) {
    if (!pl || typeof pl !== "object") continue;
    pl.name = cleanText(pl.name, 64); pl.short = cleanText(pl.short, 3900); pl.full = cleanText(pl.full, 3900);
    if (Array.isArray(pl.reply)) pl.reply = linkComponents(pl.reply, {n: 8000}) || [];
  }
}

// voice_report → 规整后的包；不合规（任何一项）→ null（战报照发，只是不存）
export function voiceReportOf(v) {
  if (!v || typeof v !== "object" || Array.isArray(v)) return null;
  let raw;
  try { raw = JSON.stringify(v); } catch (e) { return null; }
  if (raw.length > VR_MAX || (v.v !== 1 && v.v !== 2) || (v.w !== 0 && v.w !== 1)) return null;
  const v2 = v.v === 2, pf = v.pf;
  if (v2 && !Object.prototype.hasOwnProperty.call(VR_DIMS, pf)) return null;
  const tc = v.tc == null ? "" : v.tc;
  if (typeof tc !== "string" || (tc && !VR_ID_RE.test(tc))) return null;
  if (!Array.isArray(v.p) || v.p.length < 1 || v.p.length > VR_PLAYERS) return null;
  const n = v.p.length, out = [], us = new Set(), rs = new Set();
  let mvps = 0;
  const idOk = x => typeof x === "string" && (x === "" || VR_ID_RE.test(x));
  for (const p of v.p) {
    if (!p || typeof p !== "object" || Array.isArray(p)) return null;
    const m = p.m == null ? 0 : p.m, b = p.b == null ? "" : p.b, t = p.t == null ? "" : p.t;
    const c = p.c == null ? "" : p.c, h = p.h == null ? "" : p.h;
    if (typeof p.u !== "string" || !VR_PUUID_RE.test(p.u) || us.has(p.u)) return null;
    if (!Number.isInteger(p.r) || p.r < 1 || p.r > n || rs.has(p.r)) return null;
    if (m !== 0 && m !== 1) return null;
    if (b !== "" && b !== "top" && b !== "bottom") return null;
    if (typeof t !== "string" || (t && !VR_TRIG_RE.test(t)) || !idOk(c) || !idOk(h)) return null;
    us.add(p.u); rs.add(p.r); mvps += m;
    const row = {u: p.u, r: p.r, m, b, t, c, h};
    if (v2) {
      const num = x => Number.isInteger(x) && x >= 0 && x <= VR_KDA_MAX;
      if (!num(p.k) || !num(p.d) || !num(p.a)) return null;
      const sc = p.s, dims = VR_DIMS[pf];
      if (!sc || typeof sc !== "object" || Array.isArray(sc) || Object.keys(sc).length !== dims.length) return null;
      const s2 = {};
      for (const k of dims) {
        if (!Number.isInteger(sc[k]) || sc[k] < 0 || sc[k] > VR_SCORE_MAX) return null;
        s2[k] = sc[k];
      }
      Object.assign(row, {k: p.k, d: p.d, a: p.a, s: s2});
    }
    out.push(row);
  }
  if (mvps > 1) return null;
  // MVP 不能排在最后两名（会同时被夸和被点名垫底）：2 人时只能是第 1，3 人以上不能是倒数一、二
  const mvp = out.find(p => p.m === 1);
  if (mvp && n >= 2 && mvp.r > Math.max(1, n - 2)) return null;
  out.sort((a, b) => a.r - b.r);
  return v2 ? {v: 2, w: v.w, tc, pf, p: out} : {v: 1, w: v.w, tc, p: out};
}

// 2.2 fix S4：自带机器人的交互端点指向本中转；不是就 PATCH。→ 现在是不是本中转
async function ensureEndpoint(auth, app, url) {
  const endpoint = url.origin + "/discord/interactions";
  if (String((app || {}).interactions_endpoint_url || "") === endpoint) return true;
  try {
    const r = await fetch(DISCORD_API + "/applications/@me", {method: "PATCH", headers: {Authorization: auth, "content-type": "application/json"},
                                                              body: JSON.stringify({interactions_endpoint_url: endpoint})});
    return r.ok;
  } catch (e) { return false; }
}

// 一个服务器的文字频道（文字 0 / 公告 5），按 position 排 → {channels, system_channel_id} 或 {status}（Discord 的 HTTP 状态；0 = 连不上）。
// 2.2 fix：按机器人在这个服务器里的权限去掉它发不了言的频道（看不到 / 不能发消息）；权限算不出来（读不到角色等）→ 全部保留。
// system_channel_id = 服务器的系统消息频道（界面优先选它）。
const P_ADMIN = 1n << 3n, P_VIEW = 1n << 10n, P_SEND = 1n << 11n;
const big = v => { try { return BigInt(String(v || "0")); } catch (e) { return 0n; } };
async function botPerms(auth, guildId) {         // → {base, roles: Set, me, guild} | null
  try {
    const [g, me] = await Promise.all([fetch(`${DISCORD_API}/guilds/${guildId}`, {headers: {Authorization: auth}}),
                                       fetch(`${DISCORD_API}/users/@me`, {headers: {Authorization: auth}})]);
    if (!g.ok || !me.ok) return null;
    const guild = await g.json().catch(() => null), user = await me.json().catch(() => null);
    const uid = String((user || {}).id || "");
    if (!guild || !SNOWFLAKE_RE.test(uid)) return null;
    const m = await fetch(`${DISCORD_API}/guilds/${guildId}/members/${uid}`, {headers: {Authorization: auth}});
    if (!m.ok) return {guild, base: null};
    const member = await m.json().catch(() => null);
    const roles = new Set((member && Array.isArray(member.roles) ? member.roles : []).map(String));
    let base = 0n;
    for (const r of Array.isArray(guild.roles) ? guild.roles : []) {
      if (String(r.id) === String(guildId) || roles.has(String(r.id))) base |= big(r.permissions);
    }
    return {guild, base, roles, me: uid};
  } catch (e) { return null; }
}
function canSend(p, guildId, c) {
  if (!p || p.base == null) return true;                 // 算不出来：保留
  if (p.base & P_ADMIN) return true;
  let perm = p.base;
  const ow = Array.isArray(c.permission_overwrites) ? c.permission_overwrites : [];
  const everyone = ow.find(o => String(o.id) === String(guildId));
  if (everyone) perm = (perm & ~big(everyone.deny)) | big(everyone.allow);
  let allow = 0n, deny = 0n;
  for (const o of ow) if (Number(o.type) === 0 && p.roles.has(String(o.id))) { allow |= big(o.allow); deny |= big(o.deny); }
  perm = (perm & ~deny) | allow;
  const mine = ow.find(o => Number(o.type) === 1 && String(o.id) === p.me);
  if (mine) perm = (perm & ~big(mine.deny)) | big(mine.allow);
  return (perm & P_VIEW) === P_VIEW && (perm & P_SEND) === P_SEND;
}
async function textChannels(auth, guildId) {
  try {
    const [r, perms] = await Promise.all([fetch(`${DISCORD_API}/guilds/${guildId}/channels`, {headers: {Authorization: auth}}),
                                          botPerms(auth, guildId)]);
    if (!r.ok) return {status: r.status};
    const list = await r.json().catch(() => []);
    const out = (Array.isArray(list) ? list : [])
      .filter(c => c && (c.type === 0 || c.type === 5) && SNOWFLAKE_RE.test(String(c.id || "")) && canSend(perms, guildId, c))
      .sort((a, b) => (Number(a.position) || 0) - (Number(b.position) || 0) || (BigInt(a.id) < BigInt(b.id) ? -1 : 1))
      .map(c => ({id: String(c.id), name: String(c.name || "").slice(0, 100)}));
    const sys = String(((perms || {}).guild || {}).system_channel_id || "");
    return {channels: out, system_channel_id: out.some(c => c.id === sys) ? sys : ""};
  } catch (e) { return {status: 0}; }
}

// /连接软件 拿到的 key 绑在发命令的那个频道：频道列表只留它（机器人在那儿发不了言 → 空列表）
function onlyChannel(ch, channelId) {
  if (!ch.channels || !SNOWFLAKE_RE.test(String(channelId || ""))) return ch;
  const out = ch.channels.filter(c => c.id === String(channelId));
  return {channels: out, system_channel_id: out.length ? out[0].id : ""};
}

// POST /discord/setup（2.2 flow）：自带机器人一步连接。Authorization: Bot <token>，没有请求体。
// → {ok, app_id, bot_name, endpoint_set, [endpoint_error], guilds: [{id, name, channels: [{id, name}]}]}
async function setupBot(req, env, url) {
  const auth = req.headers.get("Authorization") || "";
  if (!/^Bot [\w.-]{20,200}$/.test(auth)) return jres({error: "bad_token"}, 401);
  let app;
  try {
    const r = await fetch(DISCORD_API + "/applications/@me", {headers: {Authorization: auth}});
    if (r.status === 401 || r.status === 403) return jres({error: "bad_token"}, 401);
    if (!r.ok) return jres({error: "discord", status: r.status}, 502);
    app = await r.json();
  } catch (e) { return jres({error: "discord_unreachable"}, 502); }
  const appId = String((app || {}).id || ""), verifyKey = String((app || {}).verify_key || "").toLowerCase();
  if (!SNOWFLAKE_RE.test(appId) || !HEX64_RE.test(verifyKey)) return jres({error: "discord", status: 0}, 502);
  await storeCall(env, "apps", "/app", {id: appId, key: verifyKey});      // 和 /discord/post 同一处：交互签名用
  // 交互端点：不是本中转就设上（Discord 会马上发一个 PING 来验，上一行已经存好公钥）。失败不致命：用户可以手动填
  const endpoint = url.origin + "/discord/interactions";
  let endpointSet = String(app.interactions_endpoint_url || "") === endpoint, endpointError = "";
  if (!endpointSet) {
    try {
      const r = await fetch(DISCORD_API + "/applications/@me", {method: "PATCH", headers: {Authorization: auth, "content-type": "application/json"},
                                                                body: JSON.stringify({interactions_endpoint_url: endpoint})});
      endpointSet = r.ok;
      if (!r.ok) {
        let detail = "";
        try { detail = JSON.stringify(await r.json()).slice(0, 300); } catch (e) {}
        endpointError = `discord ${r.status}` + (detail ? " " + detail : "");
      }
    } catch (e) { endpointError = "discord_unreachable"; }
  }
  let guilds;
  try {
    const r = await fetch(`${DISCORD_API}/users/@me/guilds?limit=${SETUP_GUILDS_MAX}`, {headers: {Authorization: auth}});
    if (r.status === 401 || r.status === 403) return jres({error: "bad_token"}, 401);
    if (!r.ok) return jres({error: "discord", status: r.status}, 502);
    guilds = await r.json().catch(() => []);
  } catch (e) { return jres({error: "discord_unreachable"}, 502); }
  const out = [];
  for (const g of (Array.isArray(guilds) ? guilds : []).slice(0, SETUP_GUILDS_MAX)) {
    if (!g || !SNOWFLAKE_RE.test(String(g.id || ""))) continue;
    const ch = await textChannels(auth, String(g.id));
    out.push({id: String(g.id), name: String(g.name || "").slice(0, 100), channels: ch.channels || [], system_channel_id: ch.system_channel_id || ""});
  }
  const res = {ok: true, app_id: appId, bot_name: String(((app.bot || {}).username) || app.name || "").slice(0, 100),
               endpoint_set: endpointSet, guilds: out};
  if (!endpointSet) res.endpoint_error = endpointError;
  return jres(res);
}

// ---------- 2.2 flow：官方机器人（OAuth2 加进服务器 → Link key）----------
const officialOn = env => !!(env.DISCORD && env.OFFICIAL_BOT_TOKEN && env.OFFICIAL_APP_ID && env.OFFICIAL_CLIENT_SECRET);
const callbackUrl = url => url.origin + "/discord/official/callback";
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[c]);

function page(zh, en, status = 200, note) {     // 回调给浏览器看的一页（中英双语）；note = [中文, 英文] 小字说明
  const extra = note ? `<p class="n">${note[0]}</p><p class="n en">${note[1]}</p>` : "";
  const body = `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">` +
    `<title>Seamstress</title><style>body{font:16px/1.6 system-ui,sans-serif;max-width:32em;margin:12vh auto;padding:0 1em;color:#222}` +
    `p{margin:.4em 0}.en{color:#666}.n{font-size:14px;color:#444;margin-top:1.2em}.n.en{color:#777;margin-top:.2em}</style></head>` +
    `<body><h2>Seamstress</h2><p>${zh}</p><p class="en">${en}</p>${extra}<p class="n">可以关闭此页。</p><p class="n en">You can close this page.</p></body></html>`;
  return new Response(body, {status, headers: {"content-type": "text/html; charset=utf-8", "cache-control": "no-store",
                                               "x-frame-options": "DENY", "referrer-policy": "no-referrer",
                                               "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'"}});
}

// GET /discord/official/start?state=<32 hex> → 302 到 Discord 的授权页（加官方机器人进服务器）
function officialStart(env, url) {
  if (!officialOn(env)) return jres({error: "official_not_enabled"}, 501);
  const state = url.searchParams.get("state") || "";
  if (!STATE_RE.test(state)) return jres({error: "bad_state"}, 400);
  const q = new URLSearchParams({client_id: String(env.OFFICIAL_APP_ID), scope: "bot", permissions: String(OFFICIAL_PERMS),
                                 response_type: "code", redirect_uri: callbackUrl(url), state});
  return new Response(null, {status: 302, headers: {Location: "https://discord.com/oauth2/authorize?" + q.toString(), "cache-control": "no-store"}});
}

// GET /discord/official/callback?code&state&guild_id（Discord 跳回来）。只信 code 换回来的 guild；地址栏里的 guild_id 不用。
async function officialCallback(env, url) {
  const sp = url.searchParams;
  if (!officialOn(env)) return page("这个中转没有开启官方机器人。", "This relay has no official bot.", 501);
  const state = sp.get("state") || "", code = sp.get("code") || "";
  if (sp.get("error")) return page("已取消。回到 Seamstress 再点一次“把 Seamstress 加到服务器”。",
                                   "Cancelled. Go back to Seamstress and try again.", 200);
  if (!STATE_RE.test(state) || !/^[\w-]{6,200}$/.test(code)) return page("链接不完整，请回到 Seamstress 重新开始。",
                                                                         "This link is incomplete. Start again from Seamstress.", 400);
  const seen = await storeCall(env, "st:" + state, "/state");
  if (seen.ok) return page("这个链接已经用过了。回到 Seamstress 选频道即可。", "This link was already used. Go back to Seamstress.", 409);
  let tok;
  try {
    const r = await fetch(DISCORD_API + "/oauth2/token", {method: "POST", headers: {"content-type": "application/x-www-form-urlencoded"},
      body: new URLSearchParams({grant_type: "authorization_code", code, redirect_uri: callbackUrl(url),
                                 client_id: String(env.OFFICIAL_APP_ID), client_secret: String(env.OFFICIAL_CLIENT_SECRET)}).toString()});
    if (!r.ok) return page("Discord 没有确认这次授权（可能已过期）。回到 Seamstress 再试一次。",
                           "Discord did not confirm this authorization (it may have expired). Try again from Seamstress.", 502);
    tok = await r.json().catch(() => ({}));
  } catch (e) {
    return page("连不上 Discord，请稍后再试。", "Can't reach Discord. Try again later.", 502);
  }
  const guild = (tok && tok.guild) || {};
  const gid = String(guild.id || ""), gname = String(guild.name || "").slice(0, 100);
  if (!SNOWFLAKE_RE.test(gid)) return page("Discord 没有返回服务器信息。回到 Seamstress 再试一次。",
                                           "Discord returned no server. Try again from Seamstress.", 502);
  const key = randHex(32);
  const claim = await storeCall(env, "st:" + state, "/state", {key, guild_id: gid, guild_name: gname});   // 先占 state（先到先得），再建 key
  if (!claim.ok) return page("这个链接已经用过了。回到 Seamstress 选频道即可。", "This link was already used. Go back to Seamstress.", 409);
  await storeCall(env, "link:" + key, "/link", {guild_id: gid, guild_name: gname});
  // 2.2 fix B1：告诉点链接的管理员，这一步授权给了谁、能做什么
  return page(`已连接到 <b>${esc(gname || gid)}</b>，回到 Seamstress 选频道。`,
              `Connected to <b>${esc(gname || gid)}</b>. Go back to Seamstress and pick a channel.`, 200,
              ["发起人将能用 Seamstress 机器人在本服务器发战报。不认识发起人的话，把 Seamstress 机器人移出服务器即可。",
               "Whoever sent you this link can now post match reports in this server with the Seamstress bot. " +
               "If you don't know them, just remove the Seamstress bot from the server."]);
}

// GET /discord/official/poll?verifier=<64 hex> → {pending: true} | {ok, key, guild_id, guild_name, channels, system_channel_id}（取一次就删）。
// 2.2 fix B1（PKCE 式）：授权链接里只有 state = sha256(verifier) 的前 32 hex；verifier 只在发起人的电脑上。
// 看到"发给管理员"那条消息的旁人只知道 state，取不到 key。只带 state 来 poll → 400 bad_verifier。
async function officialPoll(env, url) {
  if (!officialOn(env)) return jres({error: "official_not_enabled"}, 501);
  const verifier = url.searchParams.get("verifier") || "";
  if (!VERIFIER_RE.test(verifier)) return jres({error: "bad_verifier"}, 400);
  const state = (await sha256Hex(verifier)).slice(0, 32);
  const r = await storeCall(env, "st:" + state, "/state");
  if (!r.ok) return jres({pending: true});
  const st = await r.json().catch(() => ({}));
  const ch = onlyChannel(await textChannels("Bot " + env.OFFICIAL_BOT_TOKEN, String(st.guild_id || "")), st.channel_id);
  if (!ch.channels) return jres(ch.status ? {error: "discord", status: ch.status} : {error: "discord_unreachable"}, 502);   // 不删：软件可以再取
  await storeCall(env, "st:" + state, "/stdone", {});
  return jres({ok: true, key: String(st.key), guild_id: String(st.guild_id), guild_name: String(st.guild_name || ""), channels: ch.channels,
               system_channel_id: ch.system_channel_id || ""});
}

// POST /discord/official/channels {key} → {ok, guild_id, guild_name, channels}（之后换频道用）
async function officialChannels(req, env) {
  if (!officialOn(env)) return jres({error: "official_not_enabled"}, 501);
  let d;
  try { d = JSON.parse((await req.text()).slice(0, 4096)); } catch (e) { return jres({error: "bad_json"}, 400); }
  const link = await linkOf(env, String((d || {}).key || ""));
  if (!link) return jres({error: "bad_link"}, 401);
  const ch = onlyChannel(await textChannels("Bot " + env.OFFICIAL_BOT_TOKEN, link.guild_id), link.channel_id);
  if (!ch.channels) return jres(ch.status ? {error: "discord", status: ch.status} : {error: "discord_unreachable"}, 502);
  return jres({ok: true, guild_id: link.guild_id, guild_name: link.guild_name, channels: ch.channels, system_channel_id: ch.system_channel_id || ""});
}

// POST /discord/official/unlink {key} → {ok}（2.2 fix：设置页"换服务器"时吊销旧 key；不认识的 key 也回 ok）
async function officialUnlink(req, env) {
  if (!officialOn(env)) return jres({error: "official_not_enabled"}, 501);
  let d;
  try { d = JSON.parse((await req.text()).slice(0, 4096)); } catch (e) { return jres({error: "bad_json"}, 400); }
  const key = String((d || {}).key || "");
  if (!LINK_KEY_RE.test(key)) return jres({error: "bad_link"}, 401);
  await storeCall(env, "link:" + key, "/drop", {});
  return jres({ok: true});
}

// POST /discord/voice（R212 fix）：{channel_id: 语音频道, match_id} → 第一个来的 {ok, speak: true}，之后 {ok, speak: false}。
// 带 peek: true → 只查 {ok, claimed}，不占认领（/ping discord_voice >= 2 才有；旧中转会把它当成认领，所以调用方先看 /ping）。
async function voiceClaim(req, env) {
  const auth = req.headers.get("Authorization") || "";
  // 2.2 flow：官方机器人不做语音（语音是软件在本机用自己的机器人 token 连网关；官方 token 不出中转）
  if (/^Link /.test(auth)) return jres({error: "official_no_voice"}, 501);
  if (!/^Bot [\w.-]{20,200}$/.test(auth)) return jres({error: "bad_token"}, 401);
  const raw = await req.text();
  if (raw.length > 4096) return jres({error: "too_large"}, 413);
  let d;
  try { d = JSON.parse(raw); } catch (e) { return jres({error: "bad_json"}, 400); }
  const channel = String((d || {}).channel_id || ""), matchId = String((d || {}).match_id || "");
  const guild = String((d || {}).guild_id || "");
  if (!SNOWFLAKE_RE.test(channel) || !MATCH_ID_RE.test(matchId) || (guild && !SNOWFLAKE_RE.test(guild))) return jres({error: "bad_payload"}, 400);
  if ((d || {}).peek !== undefined && typeof d.peek !== "boolean") return jres({error: "bad_payload"}, 400);   // 别把写错的 peek 当成认领
  let gid;
  try {
    const r = await fetch(DISCORD_API + "/users/@me", {headers: {Authorization: auth}});
    if (r.status === 401 || r.status === 403) return jres({error: "bad_token"}, 401);
    if (!r.ok) return jres({error: "discord", status: r.status}, 502);
    const me = await r.json().catch(() => ({}));
    if (!me || me.bot !== true || !SNOWFLAKE_RE.test(String(me.id || ""))) return jres({error: "not_a_bot"}, 403);
    const c = await fetch(DISCORD_API + "/channels/" + channel, {headers: {Authorization: auth}});
    if (c.status === 401) return jres({error: "bad_token"}, 401);
    if (c.status === 403 || c.status === 404) return jres({error: "no_access"}, 403);
    if (!c.ok) return jres({error: "discord", status: c.status}, 502);
    const ch = await c.json().catch(() => ({}));
    gid = String((ch || {}).guild_id || "");
    if (!SNOWFLAKE_RE.test(gid) || ![2, 13].includes(Number((ch || {}).type))) return jres({error: "not_voice"}, 403);
    if (guild && guild !== gid) return jres({error: "guild_mismatch"}, 403);
  } catch (e) { return jres({error: "discord_unreachable"}, 502); }
  const name = `vc:${gid}:${channel}:${matchId}`;
  if ((d || {}).peek === true) {                   // 2026-12-27（/ping 的 discord_voice = 2）：只查有没有人认领过，不认领（云端「念不了改发文字」用）
    const k = await storeCall(env, name, "/claimed");
    if (k.status !== 200 && k.status !== 404) return jres({error: "store_failed"}, 500);
    return jres({ok: true, claimed: k.status === 200});
  }
  const c = await storeCall(env, name, "/claim", {hours: DEDUP_HOURS});
  if (c.status === 409) return jres({ok: true, speak: false});
  if (!c.ok) return jres({error: "store_failed"}, 500);
  return jres({ok: true, speak: true});
}

// POST /discord/edit（ui-spec v6 §2.6）：每人短评在首发之后才到 → 软件重新画整卡，把原消息里的图换掉，只做一次。
// 请求 {key, channel_id, message_id, message, card: <base64 png>, players: [{short, full}]}；key / 频道 / 消息 id 必须和首发时
// 存下的一致。新图存成 cardcm（换了地址 Discord 才会重新取图），PATCH 原消息：完整组件树（custom_id 里的 {K} 仍是同一把钥匙）、
// IS_COMPONENTS_V2、**allowed_mentions 一律 {parse: []}**（编辑也不产生提及）；429 按 retry_after 重试一次。成功后删旧图 card。
async function editReport(req, env, url) {
  const who = await callerOf(req, env);                   // 2.2 flow：Bot <token> 或 Link <key>
  if (who.res) return who.res;
  const auth = who.auth, link = who.link;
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
  const meta0 = await cur.json().catch(() => ({}));
  const owner = String(meta0.app || "");
  if (!SNOWFLAKE_RE.test(owner)) return jres({error: "forbidden"}, 403);
  // 2.2 flow：官方机器人发的战报（meta.guild）只认同一个服务器的 Link；自带机器人发的只认 Bot（应用 id 再在下面核对）
  if (String(meta0.guild || "") !== (link ? link.guild_id : "")) return jres({error: "forbidden"}, 403);
  if (link) {
    const bad = await linkChannel(env, auth, link, channel);
    if (bad) return bad;
  }
  let caller = "";
  try {
    const a = await fetch(DISCORD_API + "/applications/@me", {headers: {Authorization: auth}});
    if (a.status === 401 || a.status === 403) return jres({error: "bad_token"}, 401);
    if (!a.ok) return jres({error: "discord", status: a.status}, 502);
    caller = String((await a.json().catch(() => ({}))).id || "");
  } catch (e) { return jres({error: "discord_unreachable"}, 502); }
  if (caller !== owner) return jres({error: "forbidden"}, 403);
  let comps = d.message.components;
  if (link) {                                             // 2.2 fix B2：官方机器人的编辑也只放行战报结构
    comps = linkComponents(comps, {n: LINK_TEXT_MAX});
    if (!comps) return jres({error: "bad_payload"}, 400);
    players.forEach(pl => { pl.short = cleanText(pl.short, 3900); pl.full = cleanText(pl.full, 3900); });
  }
  const st = await storeCall(env, "g:" + key, "/edit", {channel, id: mid, card: d.card, players});
  if (!st.ok) return jres({error: st.status === 404 ? "expired" : st.status === 409 ? "already_edited" : "bad_payload"}, st.status);
  const undo = () => storeCall(env, "g:" + key, "/unedit", {});
  const body = JSON.stringify({flags: F_V2, components: comps, allowed_mentions: {parse: []}})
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

// POST /discord/players（R210 final）：主消息先发，每人的雷达卡 / 维度明细图 / 带图的回执随后补上（/ping 的 discord_late = 1）。
// 请求 {key, channel_id, message_id, players: [{png, pages: [..], reply: [...]}]}，顺序 = 首发时的 players。和 /discord/edit 一样：
// 钥匙 / 频道 / 消息 id 必须和首发时存下的一致，调用者的 token 必须是首发那个应用的。只往已有的玩家上补图，不改名字和文字，
// 不碰主消息；到期时间不变。补到之前，下拉回执是首发时的文字版。
async function latePlayers(req, env, url) {
  const who = await callerOf(req, env);                   // 2.2 flow：Bot <token> 或 Link <key>
  if (who.res) return who.res;
  const auth = who.auth, link = who.link;
  const raw = await req.text();
  if (raw.length > POST_MAX) return jres({error: "too_large"}, 413);
  let d;
  try { d = JSON.parse(raw); } catch (e) { return jres({error: "bad_json"}, 400); }
  const key = String(d.key || ""), channel = String(d.channel_id || ""), mid = String(d.message_id || "");
  if (!KEY_RE.test(key) || !SNOWFLAKE_RE.test(channel) || !SNOWFLAKE_RE.test(mid)) return jres({error: "bad_payload"}, 400);
  if (!Array.isArray(d.players) || !d.players.length || d.players.length > PLAYERS_MAX) return jres({error: "bad_payload"}, 400);
  const cur = await storeCall(env, "g:" + key, "/meta");
  if (!cur.ok) return jres({error: "expired"}, 404);
  const meta0 = await cur.json().catch(() => ({}));
  const owner = String(meta0.app || "");
  if (!SNOWFLAKE_RE.test(owner)) return jres({error: "forbidden"}, 403);
  // 2.2 flow：官方机器人发的战报（meta.guild）只认同一个服务器的 Link；自带机器人发的只认 Bot（应用 id 再在下面核对）
  if (String(meta0.guild || "") !== (link ? link.guild_id : "")) return jres({error: "forbidden"}, 403);
  if (link) {
    const bad = await linkChannel(env, auth, link, channel);
    if (bad) return bad;
  }
  let caller = "";
  try {
    const a = await fetch(DISCORD_API + "/applications/@me", {headers: {Authorization: auth}});
    if (a.status === 401 || a.status === 403) return jres({error: "bad_token"}, 401);
    if (!a.ok) return jres({error: "discord", status: a.status}, 502);
    caller = String((await a.json().catch(() => ({}))).id || "");
  } catch (e) { return jres({error: "discord_unreachable"}, 502); }
  if (caller !== owner) return jres({error: "forbidden"}, 403);
  const players = d.players.map(pl => {
    pl = pl && typeof pl === "object" ? pl : {};
    let reply = "";
    if (link && Array.isArray(pl.reply)) pl.reply = linkComponents(pl.reply, {n: 8000}) || [];
    if (Array.isArray(pl.reply) && pl.reply.length && pl.reply.length <= 40) {
      const s = JSON.stringify(pl.reply);
      if (s.length <= REPLY_MAX) reply = s;
    }
    return {png: typeof pl.png === "string" ? pl.png : "",
            pages: (Array.isArray(pl.pages) ? pl.pages : []).filter(b => typeof b === "string" && b).slice(0, PAGES_MAX), reply};
  });
  const st = await storeCall(env, "g:" + key, "/players", {channel, id: mid, players});
  if (!st.ok) return jres({error: st.status === 404 ? "expired" : st.status === 403 ? "forbidden" : "store_failed"}, st.status === 404 || st.status === 403 ? st.status : 500);
  return jres({ok: true});
}

// ---------- 走势下拉（ui-spec v6.3 §2.2 / §2.4）：软件把走势图拆成层（底图 + 每条线 + 每条线的图例行）交上来，
// 这里按所选的线把层叠成一张 PNG——不需要软件在线，也不用预先画 4096 种组合。图是在 Discord 来取图片地址时现算的
// （`/discord/img/<钥匙>/t<abc>.png`，abc = 12 位选择位图，每 4 位一个 a–p 的字母），所以交互本身立刻就能回。
const TREND_SLOT_RE = /^t[a-p]{3}$/;
const TREND_LINES_MAX = 12;
const TREND_PX_MAX = 1700 * 1100;
const maskName = mask => "t" + [0, 4, 8].map(sh => String.fromCharCode(97 + ((mask >> sh) & 15))).join("");
const nameMask = name => [0, 1, 2].reduce((a, i) => a | ((name.charCodeAt(i + 1) - 97) << (4 * i)), 0);

function trendOf(t) {                           // 校验软件交上来的图层包；不合规 → null（主消息照发，只是下拉后面没有图）
  if (!t || typeof t !== "object" || !t.pack || typeof t.pack !== "object") return null;
  const pk = t.pack, int = v => Number.isFinite(Number(v)) ? Number(v) : 0;
  const w = int(pk.w) | 0, h = int(pk.h) | 0;
  if (w < 16 || h < 16 || w * h > TREND_PX_MAX || typeof pk.base !== "string") return null;
  const lines = Array.isArray(pk.lines) ? pk.lines.slice(0, TREND_LINES_MAX) : [];
  const opts = Array.isArray(t.options) ? t.options.slice(0, TREND_LINES_MAX) : [];
  if (!lines.length || opts.length !== lines.length) return null;
  const str = (v, n) => String(v == null ? "" : v).slice(0, n);
  const box = o => ({x: int(o.x) | 0, y: int(o.y) | 0, w: int(o.w) | 0, h: int(o.h) | 0});
  const out = {w, h, base: pk.base, geo: {}, key: [], lines: [], options: [], labels: {}};
  for (const k of ["key_r", "key_y", "key_gap", "row_x", "lead_x", "lead_me_x", "lh", "top", "bottom", "lead_w"]) out.geo[k] = int((pk.geo || {})[k]);
  for (const kb of (Array.isArray(pk.key) ? pk.key : []).slice(0, 3)) {
    if (typeof kb.d === "string" && ["us", "them", "avg"].includes(kb.cls)) out.key.push({cls: kb.cls, w: int(kb.w) | 0, h: int(kb.h) | 0, d: kb.d});
  }
  for (const ln of lines) {
    if (typeof ln.d !== "string" || typeof ln.ld !== "string" || !/^[a-z0-9:]{1,24}$/.test(String(ln.slot || ""))) return null;
    const b = box(ln);
    if (b.w < 1 || b.h < 1 || b.x < 0 || b.y < 0 || b.x + b.w > w || b.y + b.h > h) return null;
    out.lines.push({slot: String(ln.slot), cls: str(ln.cls, 8), side: str(ln.side, 8), z: int(ln.z), order: int(ln.order), ex: int(ln.ex), ey: int(ln.ey),
                    col: (Array.isArray(ln.col) ? ln.col : [200, 200, 200]).slice(0, 3).map(c => Math.max(0, Math.min(255, int(c) | 0))),
                    me: !!ln.me, ...b, lw: int(ln.lw) | 0, lh: int(ln.lh) | 0, d: ln.d, ld: ln.ld});
  }
  for (const [i, o] of opts.entries()) {
    if (String(o.value || "") !== out.lines[i].slot) return null;
    out.options.push({value: out.lines[i].slot, label: str(o.label, 100) || out.lines[i].slot, description: str(o.description, 100),
                      default: !!o.default, alt: str(o.alt, 200), short: str(o.short, 40)});
  }
  for (const k of ["placeholder", "picked", "none", "fail", "alt", "sep"]) out.labels[k] = str((t.labels || {})[k], 150);
  return out;
}

function trendSelect(key, tr, mask) {            // 同一个下拉，默认选中 = 这次的选择（mask < 0 → 软件给的默认视图）
  const options = tr.options.map((o, i) => {
    const out = {label: o.label, value: o.value, default: mask < 0 ? !!o.default : !!(mask & (1 << i))};
    if (o.description) out.description = o.description;
    return out;
  });
  return {type: 1, components: [{type: 3, custom_id: `ss|${key}|0|l`, min_values: 0, max_values: options.length,
                                 placeholder: tr.labels.placeholder || "Lines", options}]};
}

function trendReply(origin, key, tr, mask) {     // 仅你可见：一行已选说明 → 按所选重画的图 → 同一个下拉
  const picked = tr.options.filter((_o, i) => mask & (1 << i));
  if (!picked.length) return [{type: 10, content: "-# " + (tr.labels.none || "—")}, trendSelect(key, tr, mask)];
  const head = (tr.labels.picked || "{n}: ").replace("{n}", String(picked.length)) + picked.map(o => o.short || o.label).join(" · ");
  const alt = ((tr.labels.alt || "") + picked.map(o => o.alt).filter(Boolean).join(tr.labels.sep || "; ")).slice(0, 1000);
  const item = {media: {url: `${origin}/discord/img/${key}/${maskName(mask)}.png`}};
  if (alt) item.description = alt;
  return [{type: 10, content: ("-# " + head).slice(0, 300)}, {type: 12, items: [item]}, trendSelect(key, tr, mask)];
}

export async function inflate(bytes, max) {      // 解压一层像素；**边解边数**，超过这一层该有的大小（max 字节）立刻停——不让小包炸成大内存
  if (!(max > 0) || max > TREND_PX_MAX * 4) throw new Error("layer_too_large");
  const rd = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate")).getReader();
  const out = new Uint8Array(max);
  let n = 0;
  for (;;) {
    const {done, value} = await rd.read();
    if (done) break;
    if (n + value.length > max) {
      await rd.cancel().catch(() => {});
      throw new Error("layer_too_large");
    }
    out.set(value, n);
    n += value.length;
  }
  return n === max ? out : out.subarray(0, n);
}

export function spreadLabels(ys, h, lo, hi) {    // 保序回归防重叠（charts.spread_labels 同一个算法）
  const blocks = [];
  ys.forEach((y, i) => {
    blocks.push([y - i * h, 1]);
    while (blocks.length > 1 && blocks[blocks.length - 2][0] > blocks[blocks.length - 1][0]) {
      const b = blocks.pop(), a = blocks.pop();
      blocks.push([(a[0] * a[1] + b[0] * b[1]) / (a[1] + b[1]), a[1] + b[1]]);
    }
  });
  const z = [];
  for (const [v, k] of blocks) for (let i = 0; i < k; i++) z.push(v);
  const top = Math.max(lo, hi - (ys.length - 1) * h);
  return z.map((v, i) => Math.min(Math.max(v, lo), top) + i * h);
}

function blit(dst, dw, dh, src, sw, sh, x, y) {  // 预乘 RGBA 叠到预乘 RGBA 上
  x |= 0; y |= 0;
  for (let r = 0; r < sh; r++) {
    const dy = y + r;
    if (dy < 0 || dy >= dh) continue;
    let si = r * sw * 4, di = (dy * dw + x) * 4;
    for (let c = 0; c < sw; c++, si += 4, di += 4) {
      const a = src[si + 3];
      if (!a || x + c < 0 || x + c >= dw) continue;
      if (a === 255) { dst[di] = src[si]; dst[di + 1] = src[si + 1]; dst[di + 2] = src[si + 2]; dst[di + 3] = 255; continue; }
      const k = 255 - a;
      // 缩小时的滤波会让颜色分量略微超过 alpha：和要夹到 255，不然 Uint8Array 回绕成错的颜色（字边发黄）
      dst[di] = Math.min(255, Math.min(a, src[si]) + ((dst[di] * k + 127) / 255 | 0));
      dst[di + 1] = Math.min(255, Math.min(a, src[si + 1]) + ((dst[di + 1] * k + 127) / 255 | 0));
      dst[di + 2] = Math.min(255, Math.min(a, src[si + 2]) + ((dst[di + 2] * k + 127) / 255 | 0));
      dst[di + 3] = Math.min(255, a + ((dst[di + 3] * k + 127) / 255 | 0));
    }
  }
}

function aaSegment(dst, dw, dh, xa, ya, xb, yb, wd, col) {   // 抗锯齿线段：覆盖率 = clamp(半宽 + 0.5 − 到线段的距离)
  const hw = wd / 2, dx = xb - xa, dy = yb - ya, L2 = dx * dx + dy * dy;
  const X0 = Math.max(0, Math.floor(Math.min(xa, xb) - hw - 1)), X1 = Math.min(dw - 1, Math.ceil(Math.max(xa, xb) + hw + 1));
  const Y0 = Math.max(0, Math.floor(Math.min(ya, yb) - hw - 1)), Y1 = Math.min(dh - 1, Math.ceil(Math.max(ya, yb) + hw + 1));
  for (let py = Y0; py <= Y1; py++) for (let px = X0; px <= X1; px++) {
    const cx = px + 0.5, cy = py + 0.5;
    const t = L2 <= 0 ? 0 : Math.max(0, Math.min(1, ((cx - xa) * dx + (cy - ya) * dy) / L2));
    const a = Math.max(0, Math.min(1, hw + 0.5 - Math.hypot(cx - (xa + t * dx), cy - (ya + t * dy))));
    if (a <= 0) continue;
    const o = (py * dw + px) * 4;
    for (let k = 0; k < 3; k++) dst[o + k] = Math.min(255, Math.round(col[k] * a + dst[o + k] * (1 - a)));
    dst[o + 3] = Math.min(255, Math.round(255 * a + dst[o + 3] * (1 - a)));
  }
}

let CRC_T = null;
function crc32(bytes, crc = 0xffffffff) {
  if (!CRC_T) {
    CRC_T = new Uint32Array(256);
    for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; CRC_T[n] = c >>> 0; }
  }
  for (let i = 0; i < bytes.length; i++) crc = CRC_T[(crc ^ bytes[i]) & 255] ^ (crc >>> 8);
  return crc;
}

async function encodePng(px, w, h) {             // 预乘 RGBA → PNG（RGBA 8 位；每行"上一行差"滤波，平涂底色压得很小）
  const raw = new Uint8Array(h * (w * 4 + 1));
  const row = new Uint8Array(w * 4), prev = new Uint8Array(w * 4);
  for (let y = 0, o = 0; y < h; y++) {
    const s = y * w * 4;
    for (let i = 0; i < w * 4; i += 4) {
      const a = px[s + i + 3];
      if (a === 255 || a === 0) { row[i] = px[s + i]; row[i + 1] = px[s + i + 1]; row[i + 2] = px[s + i + 2]; }
      else { row[i] = Math.min(255, px[s + i] * 255 / a | 0); row[i + 1] = Math.min(255, px[s + i + 1] * 255 / a | 0); row[i + 2] = Math.min(255, px[s + i + 2] * 255 / a | 0); }
      row[i + 3] = a;
    }
    // 每行在"不滤波 / 左差 / 上差"里挑绝对值和最小的（平涂底色、横线、竖线都能压得很小）
    let s0 = 0, s1 = 0, s2 = 0;
    for (let i = 0; i < w * 4; i++) {
      const v = row[i], a1 = (v - (i >= 4 ? row[i - 4] : 0)) & 255, a2 = (v - prev[i]) & 255;
      s0 += v < 128 ? v : 256 - v; s1 += a1 < 128 ? a1 : 256 - a1; s2 += a2 < 128 ? a2 : 256 - a2;
    }
    const f = s2 <= s1 && s2 <= s0 ? 2 : s1 <= s0 ? 1 : 0;
    raw[o++] = f;
    if (f === 2) for (let i = 0; i < w * 4; i++) raw[o++] = (row[i] - prev[i]) & 255;
    else if (f === 1) for (let i = 0; i < w * 4; i++) raw[o++] = (row[i] - (i >= 4 ? row[i - 4] : 0)) & 255;
    else { raw.set(row, o); o += w * 4; }
    prev.set(row);
  }
  const z = new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new CompressionStream("deflate"))).arrayBuffer());
  const chunk = (type, data) => {
    const out = new Uint8Array(12 + data.length), dv = new DataView(out.buffer);
    dv.setUint32(0, data.length);
    for (let i = 0; i < 4; i++) out[4 + i] = type.charCodeAt(i);
    out.set(data, 8);
    dv.setUint32(8 + data.length, (crc32(out.subarray(4, 8 + data.length)) ^ 0xffffffff) >>> 0);
    return out;
  };
  const ihdr = new Uint8Array(13), dv = new DataView(ihdr.buffer);
  dv.setUint32(0, w); dv.setUint32(4, h); ihdr[8] = 8; ihdr[9] = 6;
  const parts = [new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]), chunk("IHDR", ihdr), chunk("IDAT", z), chunk("IEND", new Uint8Array(0))];
  const out = new Uint8Array(parts.reduce((a, b) => a + b.length, 0));
  let off = 0;
  for (const b of parts) { out.set(b, off); off += b.length; }
  return out;
}

// tr = 图层的说明（meta.trend）；blob(name) → 那一层压着的字节。mask 的第 i 位 = 第 i 条线（下拉选项的顺序）。
export async function composeTrend(tr, blob, mask) {
  const w = tr.w, h = tr.h, g = tr.geo;
  const need = async (name, n) => {
    if (!(n > 0) || n > w * h * 4) throw new Error("bad_layer " + name);
    const b = await inflate(await blob(name), n);          // n ≤ w × h × 4：每一层都不比整张图大
    if (b.length !== n) throw new Error("bad_layer " + name);
    return b;
  };
  const full = w * h * 4;
  if (!(full > 0) || full > TREND_PX_MAX * 4) throw new Error("bad_size");
  const px = await need("base", full);
  const lines = tr.lines.filter((_l, i) => mask & (1 << i));
  const classes = new Set(lines.map(l => l.side));
  if (lines.some(l => l.cls === "avg")) classes.add("avg");
  let x = g.key_r;
  for (const [i, kb] of [...tr.key.entries()].reverse()) {           // 线型说明：只列图里出现的类别，右对齐
    if (!classes.has(kb.cls)) continue;
    x -= kb.w;
    blit(px, w, h, await need("k" + i, kb.w * kb.h * 4), kb.w, kb.h, x, g.key_y);
    x -= g.key_gap;
  }
  const idx = new Map(tr.lines.map((l, i) => [l, i]));
  for (const l of [...lines].sort((a, b) => a.z - b.z || b.order - a.order)) blit(px, w, h, await need("l" + idx.get(l), l.w * l.h * 4), l.w, l.h, l.x, l.y);
  const leg = [...lines].sort((a, b) => a.order - b.order);
  const ys = spreadLabels(leg.map(l => l.ey), g.lh, g.top, g.bottom);
  for (const [i, l] of leg.entries()) {
    aaSegment(px, w, h, l.ex, l.ey, l.me ? g.lead_me_x : g.lead_x, ys[i], g.lead_w, l.col);
    blit(px, w, h, await need("g" + idx.get(l), l.lw * l.lh * 4), l.lw, l.lh, g.row_x, Math.round(ys[i] - l.lh / 2));
  }
  return encodePng(px, w, h);
}

function ephemeral(components, update) {
  return jres({type: update ? 7 : 4, data: {flags: update ? F_V2 : (F_EPHEMERAL | F_V2), components}});
}

function textBox(text, buttons) {
  const out = [{type: 17, components: [{type: 10, content: text || "—"}]}];
  if (buttons && buttons.length) out.push({type: 1, components: buttons});
  return out;
}

async function interactions(req, env, url, ctx) {
  const raw = await req.text();
  const sig = req.headers.get("X-Signature-Ed25519") || "", ts = req.headers.get("X-Signature-Timestamp") || "";
  let d = null;
  try { d = JSON.parse(raw); } catch (e) { d = null; }
  let key = String(env.DISCORD_PUBLIC_KEY || "").toLowerCase();
  if (!key && d && SNOWFLAKE_RE.test(String(d.application_id || ""))) {
    const r = await storeCall(env, "apps", "/app/" + d.application_id);
    if (r.ok) key = String((await r.json()).key || "");
  }
  if (!key && d && env.OFFICIAL_BOT_TOKEN && String(d.application_id || "") === String(env.OFFICIAL_APP_ID || "")) {
    key = await officialVerifyKey(env);           // 云端机器人：官方应用的斜杠命令可能比第一条战报先到（"apps" 里还没有它的公钥）
  }
  if (!key || !(await verifyDiscord(key, sig, ts, raw))) return new Response("invalid request signature", {status: 401});
  if (!d || typeof d !== "object") return jres({error: "bad_json"}, 400);
  if (d.type === 1) return jres({type: 1});                                       // PING → PONG
  if (d.type === 2) return slashCommand(d, env, url, ctx);                             // 云端机器人：/绑定 /link /解绑 /unlink
  if (d.type !== 3) return jres({type: 4, data: {flags: F_EPHEMERAL, content: "—"}});
  const cid = String((d.data || {}).custom_id || "");
  if (cid.startsWith("lk|")) return linkButton(d, env);                           // 云端机器人：手动绑定的"是我，绑定"
  const m = cid.match(/^ss\|([0-9a-f]{24})\|(\d{1,2})\|([rdfctamxsvl])$/);
  const expired = "This report has expired. · 这条战报的数据已过期。";
  if (!m) return ephemeral(textBox(expired));
  const r = await storeCall(env, "g:" + m[1], "/meta");
  if (!r.ok) return ephemeral(textBox(expired), m[3] === "f" || m[3] === "c");
  const meta = await r.json();
  const L = meta.labels || {};
  if (m[3] === "t") return ephemeral(textBox(meta.board || L.expired || expired));        // 全场评分排名（10 人）
  if (m[3] === "a") return ephemeral(textBox((await achFor(env, d, m[1], meta)) || meta.ach || L.expired || expired));   // 本局成就：自己的在前（绑定了的话）
  if (m[3] === "x") return ephemeral(textBox(meta.extra || L.expired || expired));        // 押注 · 单挑
  if (m[3] === "m") {                                                                     // 八维对比表（整局图 matrix）
    if (!(meta.imgs || {}).matrix) return ephemeral(textBox(meta.mtext || L.no_image || expired));
    const box = [{type: 12, items: [{media: {url: `${url.origin}/discord/img/${m[1]}/matrix.png`}}]}];
    if (meta.mtext) box.push({type: 10, content: meta.mtext});
    return ephemeral([{type: 17, components: box}]);
  }
  if (m[3] === "v") {                                                                     // 每人走势（竖版设置下从主消息挪到按钮后面）
    if (!(meta.imgs || {}).trends) return ephemeral(textBox(L.no_image || expired));
    const out = [{type: 12, items: [{media: {url: `${url.origin}/discord/img/${m[1]}/trends.png`}}]}];
    if (meta.trend) out.push(trendSelect(m[1], meta.trend, -1));                           // 竖版：默认视图 + 同一个走势下拉
    return ephemeral(out);
  }
  if (m[3] === "l") {                                                                     // 走势下拉（多选）：按所选的线重画，只给点的人看
    const tr = meta.trend;
    if (!tr) return ephemeral(textBox(L.no_image || expired));
    const picked = new Set((Array.isArray((d.data || {}).values) ? d.data.values : []).map(String));
    let mask = 0;
    tr.options.forEach((o, i) => { if (picked.has(o.value)) mask |= 1 << i; });
    // 在自己的回执里再改选 → 原地更新那条回执；从主消息选 → 新开一条仅你可见的（主消息永远不改）
    return ephemeral(trendReply(url.origin, m[1], tr, mask), !!(((d.message || {}).flags || 0) & F_EPHEMERAL));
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


// =====================================================================================================
// 云端机器人（cloudbot/）：不开软件也自动发战报。官方 Seamstress 机器人另有一个常驻进程（George 的服务器上），它要知道
// "哪个 Discord 用户 = 哪个 Riot 账号"。绑定只在这里做（官方应用的交互端点指向本中转，斜杠命令只能由这里处理）：
// - OAuth（REVIEW-1 S7）：用户在服务器里用 /绑定（不带 riot_id）→ 中转回一个"仅自己可见"的按钮，链接是
//   GET /link/start?t=<token>。token = "<服务器>.<用户>.<过期秒>.<HMAC-SHA256>"，由中转签发、绑定到点命令的那个人（交互是
//   Discord 签过名的，所以他一定是这个服务器的成员），10 分钟有效。start 验签后才建 state（"ls:<state>"，记服务器 + 用户，1 小时），
//   → Discord 授权（scope identify connections）→ GET /link/callback：state **原子地取出并删除**（同一个 DO 里串行执行，
//   并发重放只有一个能拿到），用 code 换 token，**授权的 Discord 账号必须就是 token 里的那个人**，读他的关联账号里
//   type = riotgames、**verified = true** 的那一个（name = "名字#tag"）→ account-v1 换 puuid → region/by-game/lol 拿服务器。
// - 斜杠命令（cloudbot/register_commands.py 注册）：/绑定（/link）riot_id:名字#tag [region] →
//   展示这个 Riot ID 现在的头像，10 分钟内点"是我，绑定"就绑上（2026-12-18 起不再要求换头像核对）；不带 riot_id → 提示填 riot_id。/解绑（/unlink）。回复都是仅自己可见。
// - GET /cloud/links?guild=…[&user=…]，Authorization: Bearer <CLOUD_SECRET>：云端机器人取绑定表（它自己缓存 60 秒，这里不推送）。
// - GET /cloud/voice_report?guild=…&match=…，同一个 Bearer：取客户端随 Link 战报交的语音素材（vr:<服务器>:<局>，读一次即删，15 分钟过期；方案甲）。
// - 限流（REVIEW-1 S2，计数在 "rl:…" DO 里）：会打 Riot 的操作——/绑定 riot_id、OAuth 回调——每个用户每 10 分钟 5 次；
//   "是我，绑定"每个用户每 10 分钟 10 次、两次之间至少 5 秒；以上加起来每个服务器每小时 60 次；/link/start 每个用户每 10 分钟 10 次；
//   绑定写入每个用户每小时 10 次；每个服务器最多 LINKS_MAX 条绑定。/解绑 不限（随时都能删掉自己的数据）。
// - Riot 429：按 Retry-After（没有就 10 秒）记一个全局冷却（"riotcool" DO），冷却期间中转不再打 Riot，直接告诉用户稍后再试。
//   中转和云端最好用两把不同的 Riot 密钥（见 cloudbot/README.zh-CN.md），互不挤占额度。
// 机密：RIOT_API_KEY、CLOUD_SECRET（wrangler secret put）；token 的签名密钥 = LINK_TOKEN_SECRET，没设就从 CLOUD_SECRET（再没有就
// OFFICIAL_CLIENT_SECRET）派生。存的：每个服务器一份 {Discord 用户 id: {riot_id, puuid, region, via, t}}（"lk:<服务器>" 实例，解绑即删）；
// 手动绑定的待确认 10 分钟（"lp:<服务器>:<用户>"）；OAuth 的 state 1 小时（"ls:<state>"）。
// =====================================================================================================
const RIOT_PLATFORMS = ["na1", "br1", "la1", "la2", "euw1", "eun1", "tr1", "ru", "me1", "kr", "jp1", "oc1", "ph2", "sg2", "th2", "tw2", "vn2"];
const RIOT_ACCOUNT_HOST = "https://americas.api.riotgames.com";   // account-v1 在任何一个大区都能查全球账号
const LINK_PENDING_MS = 10 * 60 * 1000;           // 手动绑定：展示头像后等本人点确认的时限
const LINKS_MAX = 2000;                             // 每个服务器最多这么多条绑定
const LINK_TOKEN_MS = 10 * 60 * 1000;               // S7：/link/start 的 token 有效期
const LINK_TOKEN_RE = /^(\d{15,21})\.(\d{15,21})\.(\d{9,12})\.([0-9a-f]{64})$/;
const RL_LINK_USER = {limit: 5, ms: 10 * 60 * 1000};       // S2：/绑定 riot_id + OAuth 回调（会打 Riot）
const RL_LINK_BUTTON = {limit: 10, ms: 10 * 60 * 1000};    // S2："是我，绑定"
const RL_LINK_COOL = {limit: 1, ms: 5000};                 // S2："是我，绑定"两次之间
// S2 / REVIEW-2 R2：每个服务器（以上加起来）每小时 60 次，但每个人最多占其中 10 次（以前两个人就能把整个服务器的额度用完）
const RL_LINK_GUILD = {limit: 60, ms: 60 * 60 * 1000, per_user: 10};
const RL_LINK_START = {limit: 10, ms: 10 * 60 * 1000};     // S7：/link/start（每次建一个 state）
const RL_LINK_WRITE = {limit: 10, ms: 60 * 60 * 1000};     // S7：每个用户写绑定
const RIOT_COOL_DEFAULT_S = 10;
const RIOT_ID_RE = /^([^#\n]{1,32})#([^\s#]{2,8})$/u;
const linkOn = env => officialOn(env) && !!env.RIOT_API_KEY;
const iconUrl = id => `https://raw.communitydragon.org/latest/plugins/rcp-be-lol-game-data/global/default/v1/profile-icons/${id}.jpg`;

// 官方应用的公钥（斜杠命令可能比第一条战报先到，"apps" 里还没有）。建议 4：只在 OFFICIAL_APP_ID 是真的 id 时才问；
// 问的节奏由 "apps" DO 把关（/ovk：两次之间至少 5 秒，失败后 60 秒内不再问）——带官方 application_id 的垃圾请求不能放大成对 Discord 的请求。
async function officialVerifyKey(env) {
  if (!SNOWFLAKE_RE.test(String(env.OFFICIAL_APP_ID || "")) || !env.OFFICIAL_BOT_TOKEN) return "";
  const gate = await storeCall(env, "apps", "/ovk", {});
  if (!gate.ok) return "";
  try {
    const r = await fetch(DISCORD_API + "/applications/@me", {headers: {Authorization: "Bot " + env.OFFICIAL_BOT_TOKEN}});
    const app = r.ok ? await r.json().catch(() => ({})) : {};
    const id = String(app.id || ""), key = String(app.verify_key || "").toLowerCase();
    if (!SNOWFLAKE_RE.test(id) || !HEX64_RE.test(key)) { await storeCall(env, "apps", "/ovk", {fail: true}); return ""; }
    await storeCall(env, "apps", "/app", {id, key});
    return key;
  } catch (e) { await storeCall(env, "apps", "/ovk", {fail: true}); return ""; }
}

// ---- S7：/link/start 的签名 token
async function linkTokenKey(env) {
  const secret = String(env.LINK_TOKEN_SECRET || "") || "link-token|" + String(env.CLOUD_SECRET || env.OFFICIAL_CLIENT_SECRET || "");
  return crypto.subtle.importKey("raw", new TextEncoder().encode(secret), {name: "HMAC", hash: "SHA-256"}, false, ["sign", "verify"]);
}
export async function linkToken(env, guild, user, now = Date.now()) {
  const body = `${guild}.${user}.${Math.floor((now + LINK_TOKEN_MS) / 1000)}`;
  const sig = await crypto.subtle.sign("HMAC", await linkTokenKey(env), new TextEncoder().encode(body));
  return body + "." + Array.from(new Uint8Array(sig), x => x.toString(16).padStart(2, "0")).join("");
}
async function linkTokenCheck(env, t) {              // → {guild, user} | null（签名不对 / 过期）
  const m = String(t || "").match(LINK_TOKEN_RE);
  if (!m) return null;
  const ok = await crypto.subtle.verify("HMAC", await linkTokenKey(env), hexBytes(m[4]), new TextEncoder().encode(`${m[1]}.${m[2]}.${m[3]}`));
  if (!ok || Number(m[3]) * 1000 < Date.now()) return null;
  return {guild: m[1], user: m[2]};
}

// ---- S2：限流。list = [[scope, 计数器名, {limit, ms, per_user?}, 用户?]…] → null | {scope, retry_after}
// REVIEW-2 R3：每个计数器在自己的 Durable Object 里原子地"检查并记"（/hit，DO 里串行）；后面某个满了 → 把前面已经记上的退回
// （/unhit，只退同一个窗口里的那一次）。并发时不会多放过（以前先 peek 再 hit，几个请求能一起钻过最后一个名额），
// 最坏只是并发的那几次里有一次被多挡了一下。
async function linkLimits(env, list) {
  const took = [];
  for (const [scope, name, rl, user] of list) {
    const body = {limit: rl.limit, ms: rl.ms};
    if (user && rl.per_user) Object.assign(body, {user, per_user: rl.per_user});
    const r = await storeCall(env, name, "/hit", body);
    const j = await r.json().catch(() => ({}));
    if (r.status === 429) {
      for (const [n, t, u] of took) await storeCall(env, n, "/unhit", {t, user: u});
      return {scope, retry_after: Number(j.retry_after) || Math.ceil(rl.ms / 1000)};
    }
    took.push([name, j.t, body.user || ""]);
  }
  return null;
}
const waitText = s => s >= 90 ? [`${Math.ceil(s / 60)} 分钟`, `${Math.ceil(s / 60)} min`] : [`${Math.max(1, s)} 秒`, `${Math.max(1, s)} s`];

// ---- Riot（中转这一侧）。→ {status, j}；连不上 status = 0；冷却中 / 429 → status 429 + retry_after（秒）
async function riotGet(env, url) {
  const c = await storeCall(env, "riotcool", "/cool");
  const until = c.ok ? Number((await c.json().catch(() => ({}))).until) || 0 : 0;
  if (until > Date.now()) return {status: 429, j: null, retry_after: Math.ceil((until - Date.now()) / 1000)};
  try {
    const r = await fetch(url, {headers: {"X-Riot-Token": String(env.RIOT_API_KEY || "")}});
    if (r.status === 429) {                          // S2：尊重 429，所有中转请求一起停
      const ra = Math.max(1, Math.min(600, Number((r.headers && r.headers.get && r.headers.get("Retry-After")) || 0) || RIOT_COOL_DEFAULT_S));
      await storeCall(env, "riotcool", "/cool", {until: Date.now() + ra * 1000});
      return {status: 429, j: null, retry_after: ra};
    }
    return {status: r.status, j: r.ok ? await r.json().catch(() => null) : null};
  } catch (e) { return {status: 0, j: null}; }
}
async function riotAccount(env, name, tag) {
  return riotGet(env, `${RIOT_ACCOUNT_HOST}/riot/account/v1/accounts/by-riot-id/${encodeURIComponent(name)}/${encodeURIComponent(tag)}`);
}
async function riotRegion(env, puuid) {             // → "na1" … | ""
  const r = await riotGet(env, `${RIOT_ACCOUNT_HOST}/riot/account/v1/region/by-game/lol/by-puuid/${encodeURIComponent(puuid)}`);
  const reg = String(((r.j || {}).region) || "").toLowerCase();
  return RIOT_PLATFORMS.includes(reg) ? reg : "";
}
async function riotIcon(env, platform, puuid) {     // → {status, icon: profileIconId | null}（404 = 不在这个服务器）
  const r = await riotGet(env, `https://${platform}.api.riotgames.com/lol/summoner/v4/summoners/by-puuid/${encodeURIComponent(puuid)}`);
  return {status: r.status, retry_after: r.retry_after, icon: r.j && Number.isInteger(r.j.profileIconId) ? r.j.profileIconId : null};
}
const defaultRegion = env => RIOT_PLATFORMS.includes(String(env.DEFAULT_REGION || "").toLowerCase()) ? String(env.DEFAULT_REGION).toLowerCase() : "na1";

// → "ok" | "rate_limited" | "full"（这个服务器的绑定满了）| "bad"
async function saveLink(env, guild, user, rec) {
  if (await linkLimits(env, [["write", "rl:lkw:" + user, RL_LINK_WRITE]])) return "rate_limited";
  const r = await storeCall(env, "lk:" + guild, "/ulinks", {op: "set", user, rec});
  if (r.ok) return "ok";
  return (await r.json().catch(() => ({}))).error === "full" ? "full" : "bad";
}

// GET /link/start?t=<token>（S7：token 由 /绑定 签发，绑定到点命令的人）→ 302 到 Discord 授权（identify connections）
async function linkStart(env, url) {
  if (!linkOn(env)) return jres({error: "link_not_enabled"}, 501);
  const who = await linkTokenCheck(env, url.searchParams.get("t"));
  if (!who) return page("这个链接无效或已过期（10 分钟），请在服务器里重新用 /绑定。", "This link is invalid or expired (10 minutes). Use /link again in your server.", 403);
  if (await linkLimits(env, [["start", "rl:lks:" + who.user, RL_LINK_START]])) {
    return page("点得太频繁了，请过几分钟再试。", "Too many attempts. Try again in a few minutes.", 429);
  }
  const state = randHex(32);
  await storeCall(env, "ls:" + state, "/lstate", {guild: who.guild, user: who.user});
  const q = new URLSearchParams({client_id: String(env.OFFICIAL_APP_ID), scope: "identify connections", response_type: "code",
                                 redirect_uri: url.origin + "/link/callback", state, prompt: "consent"});
  return new Response(null, {status: 302, headers: {Location: "https://discord.com/oauth2/authorize?" + q.toString(), "cache-control": "no-store"}});
}

// GET /link/callback?code&state → 读 Discord 关联里的 Riot 账号 → 绑定
async function linkCallback(env, url) {
  if (!linkOn(env)) return page("这个中转没有开启 Riot 绑定。", "Riot linking is not enabled on this relay.", 501);
  const sp = url.searchParams, state = sp.get("state") || "", code = sp.get("code") || "";
  if (sp.get("error")) {
    if (STATE_RE.test(state)) await storeCall(env, "ls:" + state, "/ltake", {});
    return page("已取消。", "Cancelled.", 200);
  }
  if (!STATE_RE.test(state) || !/^[\w-]{6,200}$/.test(code)) return page("链接不完整，请在服务器里重新用 /绑定。",
                                                                         "This link is incomplete. Use /link again in your server.", 400);
  const st = await storeCall(env, "ls:" + state, "/ltake", {});          // S7：取出即删（DO 里串行），并发重放只有一个拿得到
  if (!st.ok) return page("这个链接已经过期或用过了，请在服务器里重新用 /绑定。", "This link expired or was already used. Use /link again.", 409);
  const sj = await st.json().catch(() => ({}));
  const guild = String(sj.guild || ""), want = String(sj.user || "");
  if (!SNOWFLAKE_RE.test(guild) || !SNOWFLAKE_RE.test(want)) return page("这个链接已经过期或用过了，请在服务器里重新用 /绑定。", "This link expired or was already used. Use /link again.", 409);
  let tok;
  try {
    const r = await fetch(DISCORD_API + "/oauth2/token", {method: "POST", headers: {"content-type": "application/x-www-form-urlencoded"},
      body: new URLSearchParams({grant_type: "authorization_code", code, redirect_uri: url.origin + "/link/callback",
                                 client_id: String(env.OFFICIAL_APP_ID), client_secret: String(env.OFFICIAL_CLIENT_SECRET)}).toString()});
    if (!r.ok) return page("Discord 没有确认这次授权（可能已过期），请重新用 /绑定。", "Discord did not confirm this authorization. Use /link again.", 502);
    tok = await r.json().catch(() => ({}));
  } catch (e) { return page("连不上 Discord，请稍后再试。", "Can't reach Discord. Try again later.", 502); }
  const bearer = {Authorization: "Bearer " + String((tok || {}).access_token || "")};
  let me, conns;
  try {
    const [a, b] = await Promise.all([fetch(DISCORD_API + "/users/@me", {headers: bearer}), fetch(DISCORD_API + "/users/@me/connections", {headers: bearer})]);
    if (!a.ok || !b.ok) return page("Discord 没有返回你的账号信息，请重新用 /绑定。", "Discord did not return your account. Use /link again.", 502);
    me = await a.json().catch(() => ({}));
    conns = await b.json().catch(() => []);
  } catch (e) { return page("连不上 Discord，请稍后再试。", "Can't reach Discord. Try again later.", 502); }
  const user = String((me || {}).id || "");
  if (!SNOWFLAKE_RE.test(user)) return page("Discord 没有返回你的账号信息，请重新用 /绑定。", "Discord did not return your account. Use /link again.", 502);
  if (user !== want) return page("授权的 Discord 账号和在服务器里用 /绑定 的不是同一个人。请用自己的账号在服务器里重新用 /绑定。",
                                 "The Discord account you authorized is not the one that used /link in the server. Use /link again with your own account.", 403);
  const noRiot = () => page("你的 Discord 没有关联（已验证的）Riot 账号。可以在 Discord 设置 › 关联 里关联英雄联盟账号后再试；或者回到服务器，用 " +
                            "<b>/绑定 riot_id:名字#tag</b> 手动绑定。",
                            "Your Discord account has no verified Riot connection. Link it in Discord Settings › Connections and try again, " +
                            "or go back to the server and use <b>/link riot_id:Name#TAG</b>.", 200);
  const rc = (Array.isArray(conns) ? conns : []).find(c => c && c.type === "riotgames" && c.revoked !== true && c.verified === true);
  if (!rc) {                                       // 诊断：只列类型和标记（不含名字 / id），方便看出 Discord 实际返回了什么
    const seen = (Array.isArray(conns) ? conns : []).map(c => `${esc(String((c && c.type) || "?"))}(verified=${esc(String(c && c.verified))}` +
                 `${c && c.revoked ? ",revoked" : ""})`).join(", ") || "-";
    return page("你的 Discord 没有关联（已验证的）Riot 账号。可以在 Discord 设置 › 关联 里关联英雄联盟账号后再试；或者回到服务器，用 " +
                "<b>/绑定 riot_id:名字#tag</b> 手动绑定。", "Your Discord account has no verified Riot connection. Link it in Discord " +
                "Settings › Connections and try again, or go back to the server and use <b>/link riot_id:Name#TAG</b>." +
                `<br><small>connections: ${seen}</small>`, 200);
  }
  const lim = await linkLimits(env, [["user", "rl:lku:" + user, RL_LINK_USER], ["guild", "rl:lkg:" + guild, RL_LINK_GUILD, user]]);
  if (lim) { const w = waitText(lim.retry_after); return page(`操作太频繁了，请 ${w[0]}后再试。`, `Too many attempts. Try again in ${w[1]}.`, 429); }
  // Riot ID：关联的 name 应该是 "名字#tag"（未验证；没有 # → 试着把关联 id 当 puuid 问 account-v1）
  let acc = null, busy = false;
  const m = String(rc.name || "").trim().match(RIOT_ID_RE);
  if (m) { const a = await riotAccount(env, m[1], m[2]); acc = a.j; busy = a.status === 429; }
  if (!acc && !busy && rc.id) { const a = await riotGet(env, `${RIOT_ACCOUNT_HOST}/riot/account/v1/accounts/by-puuid/${encodeURIComponent(String(rc.id))}`); acc = a.j; busy = a.status === 429; }
  if (busy) return page("Riot 现在请求太多，请过一会儿再在服务器里用 /绑定。", "Riot is rate limiting right now. Use /link again in a little while.", 503);
  if (!acc || !acc.puuid) return noRiot();
  const region = (await riotRegion(env, acc.puuid)) || defaultRegion(env);
  const riotId = `${acc.gameName || (m ? m[1] : "")}#${acc.tagLine || (m ? m[2] : "")}`;
  const saved = await saveLink(env, guild, user, {riot_id: riotId, puuid: String(acc.puuid), region, via: "oauth", t: Date.now()});
  if (saved === "full") return page("这个服务器的绑定人数已满。", "This server has reached its link limit.", 409);
  if (saved !== "ok") return page("绑定得太频繁了，请过一会儿再试。", "Too many link changes. Try again later.", 429);
  return page(`已绑定 <b>${esc(riotId)}</b>（${esc(region.toUpperCase())}）。在这个服务器的语音频道里打英雄联盟，结束后战报会自动发到语音频道的聊天里。`,
              `Linked <b>${esc(riotId)}</b> (${esc(region.toUpperCase())}). Play League while in a voice channel on this server and ` +
              "the report will be posted in that voice channel's chat after the game.", 200,
              ["不想要了：在服务器里用 /解绑。", "To stop: use /unlink in the server."]);
}

// GET /cloud/links?guild=…[&user=…]（云端机器人）
async function cloudLinks(req, env, url) {
  if (!env.CLOUD_SECRET) return jres({error: "cloud_not_enabled"}, 501);
  const h = req.headers.get("Authorization") || "";
  const [a, b] = await Promise.all([sha256Hex(h), sha256Hex("Bearer " + env.CLOUD_SECRET)]);   // 比哈希：不按字符提前返回
  if (a !== b) return jres({error: "forbidden"}, 403);
  const guild = url.searchParams.get("guild") || "", only = url.searchParams.get("user") || "";
  if (!SNOWFLAKE_RE.test(guild) || (only && !SNOWFLAKE_RE.test(only))) return jres({error: "bad_guild"}, 400);
  const r = await storeCall(env, "lk:" + guild, "/ulinks");
  const all = r.ok ? ((await r.json().catch(() => ({}))).links || {}) : {};
  const links = Object.entries(all).filter(([u]) => !only || u === only)
    .map(([user_id, x]) => ({user_id, riot_id: x.riot_id, puuid: x.puuid, region: x.region, via: x.via, t: x.t}));
  const g = await guildSettings(env, guild).catch(() => null);      // 服务器设置（读不到就不带：云端用上一次的）
  return jres(Object.assign({ok: true, guild, links}, g ? {settings: g.settings} : {}));
}

// ---- 服务器设置（2027-01-01）："gs:<服务器>" 实例里一份 {字段: 值}，各命令只改自己的字段（/gset 在实例里串行）。
// /语音（/voice）：voice = {on, t}、voice_cap = {n, t}；/代称 之后加 alias。云端从 /cloud/links 的 settings 拿到（和绑定表一起缓存 60 秒）。
// 日志只写字段名、开 / 关和服务器号的散列，不写值、不写人。
const GS_FIELD_RE = /^[a-z_]{1,16}$/;
const GS_VALUE_MAX = 2048;
const VOICE_CAP_MIN = 1, VOICE_CAP_MAX = 200;
const GS_SEEN_MAX = 400;                                        // 一天里记过的局号最多留这么多（上限最大 200）
const RL_GS_GUILD = {limit: 20, ms: 60 * 60 * 1000};          // 每个服务器每小时最多改 20 次设置
const P_MANAGE_GUILD = 1n << 5n;
const utcDay = () => new Date(Date.now()).toISOString().slice(0, 10);    // 每个服务器的上限固定按 UTC 日期（北京时间早上 8 点重置），和云端服务器本地时区无关

export async function guildSettings(env, guild) {
  const r = await storeCall(env, "gs:" + guild, "/gget");
  if (!r.ok) return null;
  const j = await r.json().catch(() => null);
  return j && typeof j.settings === "object" ? j : null;
}

export async function setGuildSetting(env, guild, field, value) {
  const r = await storeCall(env, "gs:" + guild, "/gset", {field, value: value === undefined ? null : value});
  return r.ok;
}

function canManage(d) {
  let mine = 0n;
  try { mine = BigInt(String((d.member || {}).permissions || "0")); } catch (e) { mine = 0n; }
  return Boolean((mine & P_ADMIN) || (mine & P_MANAGE_GUILD));
}

async function guildTag(guild) {                               // 日志里的服务器：散列前 8 位
  return (await sha256Hex("gs|" + guild)).slice(0, 8);
}

// POST /cloud/voice_quota {guild}（云端机器人）：这个服务器这一局能不能写 AI 语音稿。能 → 今天记一条。
// → {ok: true, used, cap} | {ok: false, off: true} | {ok: false, used, cap}（到了上限：云端改念经典台词）
async function cloudVoiceQuota(req, env) {
  const bad = await cloudAuth(req, env);
  if (bad) return bad;
  const j = await req.json().catch(() => ({}));
  const guild = String((j || {}).guild || "");
  if (!SNOWFLAKE_RE.test(guild)) return jres({error: "bad_guild"}, 400);
  const match = String((j || {}).match || "");
  const r = await storeCall(env, "gs:" + guild, "/gquota", {match: MATCH_ID_RE.test(match) ? match : "", peek: (j || {}).peek === true});
  return r.ok ? jres(await r.json()) : jres({error: "unknown"}, 502);
}

async function voiceCommand(d, env, guild, user) {
  if (!canManage(d)) return say(d, "只有能管理这个服务器的人才能改语音播报。", "Only people who can manage this server can change voice announcements.");
  const action = optOf(d, "action").toLowerCase();
  if (!["on", "off", "status", "cap", "nocap"].includes(action)) return say(d, "动作只能选开、关、状态、上限或取消上限。", "Pick on, off, status, cap or nocap.");
  const reset = ["每天北京时间早上 8 点重置", "resets daily at 00:00 UTC"];
  if (action === "status") {
    const g = await guildSettings(env, guild);
    if (!g) return say(d, "暂时读不到设置，请稍后再试。", "Can't read the settings right now. Try again later.");
    const v = g.settings.voice, c = g.settings.voice_cap;
    const on = !(v && v.on === false), cap = c && Number.isInteger(c.n) ? c.n : 0;
    const zh = `语音播报：${on ? (v ? "开" : "开（默认）") : "关"}。今天 AI 语音已用 ${g.used} 条，上限 ${cap ? cap + " 条" : "不限"}（${reset[0]}）。`;
    const en = `Voice announcements: ${on ? (v ? "on" : "on (default)") : "off"}. AI voice used today: ${g.used}, limit ${cap || "none"} (${reset[1]}).`;
    return say(d, zh, en);
  }
  let cnt = 0;
  if (action === "cap") {
    const raw = optOf(d, "count");
    cnt = Number(raw);
    if (raw === "" || !Number.isInteger(cnt) || cnt < VOICE_CAP_MIN || cnt > VOICE_CAP_MAX)
      return say(d, `上限要在 ${VOICE_CAP_MIN} 到 ${VOICE_CAP_MAX} 条之间。`, `The limit must be between ${VOICE_CAP_MIN} and ${VOICE_CAP_MAX}.`);
  }
  const lim = await linkLimits(env, [["guild", "rl:gsg:" + guild, RL_GS_GUILD, user]]);
  if (lim) return sayLimited(d, lim);
  const t = Date.now();
  const [field, value] = action === "on" ? ["voice", {on: true, t}] : action === "off" ? ["voice", {on: false, t}]
                       : action === "cap" ? ["voice_cap", {n: cnt, t}] : ["voice_cap", null];
  if (!(await setGuildSetting(env, guild, field, value))) return say(d, "没存上，请稍后再试。", "Couldn't save that. Try again later.");
  console.log(`服务器设置：${await guildTag(guild)} ${field} → ${action}`);
  if (action === "on") return say(d, "已打开。下一局起机器人会进语音念（最多 1 分钟后生效）。", "Turned on. From the next game the bot will speak in voice (within a minute).");
  if (action === "off") return say(d, "已关闭。文字战报照发，机器人不再进语音，也不再花 AI 额度写语音稿（最多 1 分钟后生效）。",
                                   "Turned off. Text reports still post; the bot won't join voice or spend AI quota on voice lines (within a minute).");
  if (action === "cap") return say(d, `已设上限：每天最多 ${cnt} 条 AI 语音，超过的念经典台词（${reset[0]}）。`,
                                   `Limit set: at most ${cnt} AI voice lines a day; after that it reads the classic lines (${reset[1]}).`);
  return say(d, "已取消上限。", "Limit removed.");
}

// ---- /代称（/nickname，2027-01-01）：服务器自定义代称。alias = {term, heavy: [英雄 id…], at, n_today, day}；关闭 = 删掉。
// 查词（和 seamstress/comment_alias.term_problem 同一套）：2–8 个字（纯拉丁字母 / 数字至少 3 个）、只许汉字 / 字母 / 数字 / _ / -、
// 不能全是数字；@、<@…>、网址、Markdown、换行都不在允许的字符里；敏感词用 seamstress/ai_blocklist 导出的词表（ALIAS_TABLES.block，
// 原样 / 去掉 _ - / 数字换回字母 / 英文词里的片段都查）。加重英雄按随包英雄表（ALIAS_TABLES.champs = seamstress/champ_names.json）
// 认成 id，认不出 → 「没认出 X」。云端 / 软件读的时候再查一遍。
// 每个服务器每天（UTC）最多改 ALIAS_DAY_MAX 次（设置和关闭都算，/gset 里原子地记，关了再开也照算）；没有变化（一样的词和英雄、
// 没设过却关闭）不写、不算次数。日志只写字段名、开 / 关、服务器散列。不存设置人的任何信息。
// ---- BEGIN GENERATED alias tables (python tools/gen_alias_tables.py relay; do not edit by hand) ----
const ALIAS_TABLES = {"champs":{"1":["安妮","黑暗之女","Annie","Annie",[]],"2":["奥拉夫","狂战士","Olaf","Olaf",[]],"3":["加里奥","正义巨像","Galio","Galio",[]],"4":["崔斯特","卡牌大师","Twisted Fate","TwistedFate",["卡牌","TF"]],"5":["赵信","德邦总管","Xin Zhao","XinZhao",[]],"6":["厄加特","无畏战车","Urgot","Urgot",[]],"7":["乐芙兰","诡术妖姬","LeBlanc","Leblanc",["妖姬"]],"8":["弗拉基米尔","猩红收割者","Vladimir","Vladimir",["吸血鬼"]],"9":["费德提克","远古恐惧","Fiddlesticks","FiddleSticks",[]],"10":["凯尔","正义天使","Kayle","Kayle",[]],"11":["易","无极剑圣","Master Yi","MasterYi",["剑圣"]],"12":["阿利斯塔","牛头酋长","Alistar","Alistar",["牛头"]],"13":["瑞兹","符文法师","Ryze","Ryze",[]],"14":["赛恩","亡灵战神","Sion","Sion",[]],"15":["希维尔","战争女神","Sivir","Sivir",["轮子妈"]],"16":["索拉卡","众星之子","Soraka","Soraka",["奶妈"]],"17":["提莫","迅捷斥候","Teemo","Teemo",[]],"18":["崔丝塔娜","麦林炮手","Tristana","Tristana",["小炮"]],"19":["沃里克","祖安怒兽","Warwick","Warwick",[]],"20":["努努和威朗普","雪原双子","Nunu & Willump","Nunu",["努努","Willump"]],"21":["厄运小姐","赏金猎人","Miss Fortune","MissFortune",["女枪"]],"22":["艾希","寒冰射手","Ashe","Ashe",[]],"23":["泰达米尔","蛮族之王","Tryndamere","Tryndamere",["蛮王"]],"24":["贾克斯","武器大师","Jax","Jax",["武器"]],"25":["莫甘娜","堕落天使","Morgana","Morgana",[]],"26":["基兰","时光守护者","Zilean","Zilean",[]],"27":["辛吉德","炼金术士","Singed","Singed",[]],"28":["伊芙琳","痛苦之拥","Evelynn","Evelynn",["寡妇"]],"29":["图奇","瘟疫之源","Twitch","Twitch",["老鼠"]],"30":["卡尔萨斯","死亡颂唱者","Karthus","Karthus",[]],"31":["科加斯","虚空恐惧","Cho'Gath","Chogath",[]],"32":["阿木木","殇之木乃伊","Amumu","Amumu",[]],"33":["拉莫斯","披甲龙龟","Rammus","Rammus",[]],"34":["艾尼维亚","冰晶凤凰","Anivia","Anivia",[]],"35":["萨科","恶魔小丑","Shaco","Shaco",["小丑"]],"36":["蒙多医生","祖安狂人","Dr. Mundo","DrMundo",["蒙多"]],"37":["娑娜","琴瑟仙女","Sona","Sona",["琴女"]],"38":["卡萨丁","虚空行者","Kassadin","Kassadin",[]],"39":["艾瑞莉娅","刀锋舞者","Irelia","Irelia",["刀妹"]],"40":["迦娜","风暴之怒","Janna","Janna",["风女"]],"41":["普朗克","海洋之灾","Gangplank","Gangplank",["船长"]],"42":["库奇","英勇投弹手","Corki","Corki",[]],"43":["卡尔玛","天启者","Karma","Karma",["扇子妈"]],"44":["塔里克","瓦洛兰之盾","Taric","Taric",[]],"45":["维迦","邪恶小法师","Veigar","Veigar",["小法"]],"48":["特朗德尔","巨魔之王","Trundle","Trundle",[]],"50":["斯维因","诺克萨斯统领","Swain","Swain",[]],"51":["凯特琳","皮城女警","Caitlyn","Caitlyn",["女警"]],"53":["布里茨","蒸汽机器人","Blitzcrank","Blitzcrank",["机器人"]],"54":["墨菲特","熔岩巨兽","Malphite","Malphite",["石头人"]],"55":["卡特琳娜","不祥之刃","Katarina","Katarina",["卡特"]],"56":["魔腾","永恒梦魇","Nocturne","Nocturne",[]],"57":["茂凯","扭曲树精","Maokai","Maokai",["大树"]],"58":["雷克顿","荒漠屠夫","Renekton","Renekton",["鳄鱼"]],"59":["嘉文四世","德玛西亚皇子","Jarvan IV","JarvanIV",["皇子"]],"60":["伊莉丝","蜘蛛女皇","Elise","Elise",["蜘蛛"]],"61":["奥莉安娜","发条魔灵","Orianna","Orianna",["发条"]],"62":["孙悟空","齐天大圣","Wukong","MonkeyKing",["悟空","猴子","猴哥","Monkey King"]],"63":["布兰德","复仇焰魂","Brand","Brand",["火男"]],"64":["李青","盲僧","Lee Sin","LeeSin",["瞎子"]],"67":["薇恩","暗夜猎手","Vayne","Vayne",["VN"]],"68":["兰博","机械公敌","Rumble","Rumble",[]],"69":["卡西奥佩娅","魔蛇之拥","Cassiopeia","Cassiopeia",["蛇女"]],"72":["斯卡纳","上古领主","Skarner","Skarner",[]],"74":["黑默丁格","大发明家","Heimerdinger","Heimerdinger",[]],"75":["内瑟斯","沙漠死神","Nasus","Nasus",["狗头"]],"76":["奈德丽","狂野女猎手","Nidalee","Nidalee",["豹女"]],"77":["乌迪尔","兽灵行者","Udyr","Udyr",[]],"78":["波比","圣锤之毅","Poppy","Poppy",[]],"79":["古拉加斯","酒桶","Gragas","Gragas",[]],"80":["潘森","不屈之枪","Pantheon","Pantheon",[]],"81":["伊泽瑞尔","探险家","Ezreal","Ezreal",["EZ"]],"82":["莫德凯撒","铁铠冥魂","Mordekaiser","Mordekaiser",[]],"83":["约里克","牧魂人","Yorick","Yorick",[]],"84":["阿卡丽","离群之刺","Akali","Akali",[]],"85":["凯南","狂暴之心","Kennen","Kennen",[]],"86":["盖伦","德玛西亚之力","Garen","Garen",["德玛"]],"89":["蕾欧娜","曙光女神","Leona","Leona",["日女"]],"90":["玛尔扎哈","虚空先知","Malzahar","Malzahar",[]],"91":["泰隆","刀锋之影","Talon","Talon",["男刀"]],"92":["锐雯","放逐之刃","Riven","Riven",[]],"96":["克格莫","深渊巨口","Kog'Maw","KogMaw",["大嘴"]],"98":["慎","暮光之眼","Shen","Shen",[]],"99":["拉克丝","光辉女郎","Lux","Lux",["光辉"]],"101":["泽拉斯","远古巫灵","Xerath","Xerath",[]],"102":["希瓦娜","龙血武姬","Shyvana","Shyvana",["龙女"]],"103":["阿狸","九尾妖狐","Ahri","Ahri",["狐狸"]],"104":["格雷福斯","法外狂徒","Graves","Graves",["男枪"]],"105":["菲兹","潮汐海灵","Fizz","Fizz",["小鱼人"]],"106":["沃利贝尔","不灭狂雷","Volibear","Volibear",[]],"107":["雷恩加尔","傲之追猎者","Rengar","Rengar",[]],"110":["韦鲁斯","惩戒之箭","Varus","Varus",[]],"111":["诺提勒斯","深海泰坦","Nautilus","Nautilus",[]],"112":["维克托","奥术先驱","Viktor","Viktor",[]],"113":["瑟庄妮","北地之怒","Sejuani","Sejuani",["猪妹"]],"114":["菲奥娜","无双剑姬","Fiora","Fiora",["剑姬"]],"115":["吉格斯","爆破鬼才","Ziggs","Ziggs",[]],"117":["璐璐","仙灵女巫","Lulu","Lulu",[]],"119":["德莱文","荣耀行刑官","Draven","Draven",[]],"120":["赫卡里姆","战争之影","Hecarim","Hecarim",[]],"121":["卡兹克","虚空掠夺者","Kha'Zix","Khazix",["螳螂"]],"122":["德莱厄斯","诺克萨斯之手","Darius","Darius",["诺手"]],"126":["杰斯","未来守护者","Jayce","Jayce",[]],"127":["丽桑卓","冰霜女巫","Lissandra","Lissandra",["冰女"]],"131":["黛安娜","皎月女神","Diana","Diana",["皎月"]],"133":["奎因","德玛西亚之翼","Quinn","Quinn",[]],"134":["辛德拉","暗黑元首","Syndra","Syndra",[]],"136":["奥瑞利安·索尔","铸星龙王","Aurelion Sol","AurelionSol",["龙王"]],"141":["凯隐","影流之镰","Kayn","Kayn",[]],"142":["佐伊","暮光星灵","Zoe","Zoe",[]],"143":["婕拉","荆棘之兴","Zyra","Zyra",[]],"145":["卡莎","虚空之女","Kai'Sa","Kaisa",[]],"147":["萨勒芬妮","星籁歌姬","Seraphine","Seraphine",[]],"150":["纳尔","迷失之牙","Gnar","Gnar",[]],"154":["扎克","生化魔人","Zac","Zac",[]],"157":["亚索","疾风剑豪","Yasuo","Yasuo",["快乐风男"]],"161":["维克兹","虚空之眼","Vel'Koz","Velkoz",[]],"163":["塔莉垭","岩雀","Taliyah","Taliyah",[]],"164":["卡蜜尔","青钢影","Camille","Camille",[]],"166":["阿克尚","影哨","Akshan","Akshan",[]],"200":["卑尔维斯","虚空女皇","Bel'Veth","Belveth",[]],"201":["布隆","弗雷尔卓德之心","Braum","Braum",[]],"202":["烬","戏命师","Jhin","Jhin",[]],"203":["千珏","永猎双子","Kindred","Kindred",[]],"221":["泽丽","祖安花火","Zeri","Zeri",[]],"222":["金克丝","暴走萝莉","Jinx","Jinx",[]],"223":["塔姆","河流之王","Tahm Kench","TahmKench",[]],"233":["贝蕾亚","狂厄蔷薇","Briar","Briar",[]],"234":["佛耶戈","破败之王","Viego","Viego",[]],"235":["赛娜","涤魂圣枪","Senna","Senna",[]],"236":["卢锡安","圣枪游侠","Lucian","Lucian",[]],"238":["劫","影流之主","Zed","Zed",[]],"240":["克烈","暴怒骑士","Kled","Kled",[]],"245":["艾克","时间刺客","Ekko","Ekko",[]],"246":["奇亚娜","元素女皇","Qiyana","Qiyana",[]],"254":["蔚","皮城执法官","Vi","Vi",[]],"266":["亚托克斯","暗裔剑魔","Aatrox","Aatrox",["剑魔"]],"267":["娜美","唤潮鲛姬","Nami","Nami",[]],"268":["阿兹尔","沙漠皇帝","Azir","Azir",[]],"350":["悠米","魔法猫咪","Yuumi","Yuumi",[]],"360":["莎弥拉","沙漠玫瑰","Samira","Samira",[]],"412":["锤石","魂锁典狱长","Thresh","Thresh",[]],"420":["俄洛伊","海兽祭司","Illaoi","Illaoi",[]],"421":["雷克塞","虚空遁地兽","Rek'Sai","RekSai",["挖掘机"]],"427":["艾翁","翠神","Ivern","Ivern",[]],"429":["卡莉丝塔","复仇之矛","Kalista","Kalista",[]],"432":["巴德","星界游神","Bard","Bard",[]],"497":["洛","幻翎","Rakan","Rakan",[]],"498":["霞","逆羽","Xayah","Xayah",[]],"516":["奥恩","山隐之焰","Ornn","Ornn",[]],"517":["塞拉斯","解脱者","Sylas","Sylas",[]],"518":["妮蔻","万花通灵","Neeko","Neeko",[]],"523":["厄斐琉斯","残月之肃","Aphelios","Aphelios",[]],"526":["芮尔","镕铁少女","Rell","Rell",[]],"555":["派克","血港鬼影","Pyke","Pyke",[]],"711":["薇古丝","愁云使者","Vex","Vex",[]],"777":["永恩","封魔剑魂","Yone","Yone",[]],"799":["安蓓萨","铁血狼母","Ambessa","Ambessa",[]],"800":["梅尔","流光镜影","Mel","Mel",[]],"804":["芸阿娜","不破之誓","Yunara","Yunara",[]],"805":["洛克","灰烬驱魔人","Locke","Locke",[]],"875":["瑟提","腕豪","Sett","Sett",[]],"876":["莉莉娅","含羞蓓蕾","Lillia","Lillia",[]],"887":["格温","灵罗娃娃","Gwen","Gwen",[]],"888":["烈娜塔 · 戈拉斯克","炼金男爵","Renata Glasc","Renata",[]],"893":["阿萝拉","双界灵兔","Aurora","Aurora",[]],"895":["尼菈","不羁之悦","Nilah","Nilah",[]],"897":["奎桑提","纳祖芒荣耀","K'Sante","KSante",[]],"901":["斯莫德","炽炎雏龙","Smolder","Smolder",[]],"902":["米利欧","明烛","Milio","Milio",[]],"904":["亚恒","不落魔锋","Zaahen","Zaahen",[]],"910":["彗","异画师","Hwei","Hwei",[]],"950":["纳亚菲利","百裂冥犬","Naafiri","Naafiri",[]]},"block":{"zh":["傻逼","煞笔","傻B","傻b","沙比","傻叉","傻X","傻x","操你","草你","艹你","尼玛","草泥马","死妈","狗日","日你妈","日你仙人","我艹","卧槽你","你死去吧","去死吧","怎么不去死","滚蛋","废物东西","狗东西","贱人","婊子","畜生","杂种","王八蛋","死全家","全家死","蠢猪","蠢货","蠢驴","人渣","杂碎","脑瘫","贱货","瘪三","龟孙","low逼","他娘的","特么","吃屎","老不死","去上吊","傻子","傻缺","蠢材","脑子被驴踢","贱骨头","瞎眼狗","你全家","废物","死了算了","你这个残废","是不是有病","白痴","神经病","憨批","傻帽","龟儿子","你爹","狗都不如","是条狗","脑子有病","脑子进水","给我爬","割腕","喝农药","卧轨","安眠药","自尽","自己了断","自我了断","别活了","从楼上跳下去","怎么还活着","滚回娘胎","狗娘养","贱种","畜牲","人形垃圾","傻冒","死瞎子","狗玩意","蠢东西","瘪犊子","傻屌","滚你丫","他喵的","卵蛋","一坨屎","滚出峡谷","可惜你没有","支那","黑鬼","尼哥","小日本","日本鬼子","阿三","乡巴佬","外地狗","地域黑","娘炮","死基佬","母狗","绿茶婊","脑残","智障","弱智","低能儿","你是低能","死胖子","丑逼","丑八怪","肥猪"],"zh_re":"(?<![进出回过下上来冲跑扑钻又再现动接可人愿肯择抓])去死(?!了(?!吧)|了?(?:一|两|三)?(?:次|回)|守|磕|扛|战|亡|斗|之?前)|(?<![一二两三四五六七八九十几金箍])棒子(?!下去|下来)|(?:你|快点?|赶紧|怎么不|还不|干脆|建议|直接|不如|去)[^\\s，,。！？!?；;]{0,2}?自杀(?!式|性|了(?!算了|吧))|自杀(?:吧|算了)|我要杀了你|我杀了你|去跳河(?!边)|赶紧死(?![守磕扛战])|二百五(?![十0-9刀补个块分])|王八(?![拳壳])|垃圾人(?!头)|(?<![姑新猫])娘们|你(?:就|都|咋|这种人)?怎么(?:还)?不(?:去)?死|你(?:就|真|简直|就是)?是(?:头|只|个|条|一头|一条|一只)?(?:猪(?!突)|狗|疯狗|畜生|蠢货)|一头撞死(?!在)|(?<!做个)(?<!做一个)(?<!做)了断吧|(?:配|不配)活(?:着|在)|活着(?:就是)?(?:浪费(?!了)|有什么用|干嘛|干什么)|(?:去|赶紧|快去|你就去)跳楼|跳楼(?:吧|算了|去吧)|(?<![树])上吊|艹|(?<![王])孙子(?!兵法)|低能(?!量|耗)|我操(?!作|控|心|练|盘|刀|纵)|(?<!树上)(?<!棵树上)吊死(?!在)|(?<![其吉])他妈(?!妈)|(?<![其])你妈(?!妈)|(?<![星奶龙老姨舅姑婆大后亲妈他])妈的|(?<![日])鬼子(?!母)|人妖(?!姬)","en_re":"(?<![A-Za-z])(n[i1!]gg(?:er|a|3r)s?|fat\\s+pigs?|faggots?|fags?|retard(?:s|ed)?|chinks?|trann(?:y|ies)|gooks?|spics?|kikes?|wetbacks?|beaners?|pakis?|ragheads?|dykes?|mongoloids?|spastics?|whores?|sluts?|rap(?:e|ed|ist|ing)|fuck(?:s|ed|er|ers|ing|in)?|motherfuck(?:er|ers|ing)?|shit(?:s|ty|head|heads|ting)?|bullshit|bitch(?:es|y)?|cunts?|dick(?:s|head|heads)?|assholes?|asshats?|bastards?|bitchin|dumbass(?:es)?|braindead|twats?|pricks?|cocksuckers?|spaz|r[e3]t[a4]rd(?:s|ed)?|stfu|piss\\s+off|fck(?:ing)?|fuk(?:s|ed|er|ing|in)?|shabi|f[*#@]+c?k(?:s|ed|er|ing|in)?|idiots?|morons?|imbeciles?|cretins?|dipshits?|jackass(?:es)?|autistic|brain\\s+dead|degenerates?|dunces?|mentally\\s+(?:challenged|retarded)|sh[1!]t|trash\\s+human|kill\\s+(?:yourself|urself|ur\\s*self|yaself)|kill\\s+(?:himself|herself|themselves)(?!\\s+(?:on|in(?!\\s+real\\s+life)|under|at|to|by|trying|diving|into))|unalive|jump\\s+off\\s+a\\s+(?:bridge|cliff|building|roof)|drink\\s+bleach|please\\s+(?:just\\s+)?die|uninstall\\s+and\\s+(?:go\\s+)?die|drop\\s+dead(?=\\s*(?:[.!,;]|$))|(?:i'?ll|i\\s+will|i'?m\\s+gonna|gonna)\\s+kill\\s+you(?![A-Za-z])|you'?d\\s+better\\s+die|hope\\s+(?:you|u|your\\s+(?:whole\\s+)?(?:family|mom|mother|dad|kids?)|he|she|they|＿+)\\s+(?:\\w+\\s+)?(?:die|dies|get\\s+cancer|gets\\s+cancer|rots?)|(?:you|u|ya)\\s+(?:\\w+ly\\s+)?(?:should|deserves?\\s+to|need\\s+to|ought\\s+to|better)\\s+(?:just\\s+)?(?:die|be\\s+dead)(?!\\s+(?:less|more|fewer|later|first|last|to|before|after|so|for|in|on|at|when|if|while|with|under|than)\\b)|slit\\s+(?:your|ur|his|her|their)\\s+wrists?|end\\s+(?:your|ur)\\s+(?:own\\s+)?life(?!\\s*steal)|(?:^|(?<=[.!?,;:]\\s)|(?<=[.!?,;:]))\\s*just\\s+die\\b(?!\\s+to\\b)|just\\s+die\\s+(?:already|irl|pls|please|lol)|drink\\s+(?:some\\s+)?bleach|chug\\s+bleach|worthless\\s+piece\\s+of|piece\\s+of\\s+(?:garbage|trash|shit|crap)|nobody\\s+would\\s+miss\\s+you|favou?r\\s+and\\s+die|(?<!get\\s)off\\s+(?:yourself|urself|ur\\s*self)(?!\\s+from)|(?:why\\s+don'?t\\s+you|please|pls|plz)\\s+just\\s+die|nobody\\s+wants\\s+you\\s+alive|would\\s+miss\\s+you\\s+if\\s+you\\s+died|die\\s+irl|should\\s+(?:not|n't)\\s+exist|you(?:'re|\\s+are)\\s+worthless(?!\\s+without)|waste\\s+of\\s+(?:oxygen|air)|suck\\s+ass|hang\\s+yourself|jump\\s+off\\s+a\\s+bridge|die\\s+in\\s+a\\s+(?:fire|hole|ditch)|tmd|nmsl|cnm|sb|kys|kill\\s+yourself|neck\\s+yourself|(?<!\\band\\s)(?<!\\bwould\\s)(?<!\\bwill\\s)(?<!\\bthen\\s)(?<!\\bto\\s)go\\s+die(?!\\s+(?:less|alone|under|to|for|on|at|again|while|in\\s+(?!a\\s+(?:fire|ditch|hole))|more\\s+(?:than|often|when|if|in\\s+(?!a\\s+(?:fire|ditch|hole)))))|uninstall\\s+life)(?![A-Za-z])"}};
// ---- END GENERATED alias tables ----
const ALIAS_TERM_MIN = 2, ALIAS_TERM_MIN_LATIN = 3, ALIAS_TERM_MAX = 8, ALIAS_HEAVY_MAX = 3, ALIAS_HEAVY_LEN = 24, ALIAS_DAY_MAX = 5;
const ALIAS_CJK = "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff";
const ALIAS_TERM_RE = new RegExp("^[A-Za-z0-9_\\-" + ALIAS_CJK + "]+$");
const ALIAS_LETTER_RE = new RegExp("[A-Za-z" + ALIAS_CJK + "]");
const ALIAS_CJK_RE = new RegExp("[" + ALIAS_CJK + "]");
const ALIAS_HEAVY_RE = new RegExp("^[A-Za-z0-9 .'&\u00b7" + ALIAS_CJK + "]+$");
const ALIAS_SUB = {set: "set", "设置": "set", view: "view", "查看": "view", off: "off", "关闭": "off", try: "try", "试一句": "try"};
// 试一句：中转里本地拿 commentary_pool.json 代称那一组里的一句原样填上词（不是真战报、不调 AI；测试逐字核对这几句在池里）
const ALIAS_SAMPLES = [["这把打得很{代称}。", "Played like a true {代称}."], ["鉴定为：{代称}本色。", "Verdict: pure {代称}."],
                       ["赢了，但打得像{代称}。", "Won, but played like {代称}."], ["{代称}浓度超标。", "{代称} levels off the charts."]];
const aliasKey = s => String(s || "").normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
let ALIAS_IDX = null, ALIAS_BLOCK = null;
function aliasIndex() {                                         // 英雄名 / 称号 / 代号 / 常见叫法 → id
  if (!ALIAS_IDX) {
    ALIAS_IDX = new Map();
    for (const [id, row] of Object.entries(ALIAS_TABLES.champs))
      for (const n of [...row.slice(0, 4), ...(row[4] || [])]) { const k = aliasKey(n); if (k && !ALIAS_IDX.has(k)) ALIAS_IDX.set(k, Number(id)); }
  }
  return ALIAS_IDX;
}
function aliasBlock() {
  if (!ALIAS_BLOCK) {
    const b = ALIAS_TABLES.block;
    ALIAS_BLOCK = {zh: b.zh, zhRe: new RegExp(b.zh_re), en: new RegExp(b.en_re, "i"), enFull: new RegExp("^(?:" + b.en_re + ")$", "i")};
  }
  return ALIAS_BLOCK;
}
const ALIAS_FOLDS = [{0: "o", 1: "i", 3: "e", 4: "a", 5: "s", 7: "t"}, {0: "o", 1: "l", 3: "e", 4: "a", 5: "s", 7: "t"}];
export function aliasBlocked(s) {
  const B = aliasBlock(), bare = s.replace(/[_-]/g, "");
  const vs = new Set([s, bare, ...ALIAS_FOLDS.map(f => bare.replace(/[013457]/g, c => f[c]))]);
  for (const v of vs) {
    for (const x of [v, v.toLowerCase()]) if (B.zh.some(w => x.includes(w)) || B.zhRe.test(x) || B.en.test(x)) return true;
    const low = v.toLowerCase();
    for (let i = 0; i < low.length; i++) for (let j = i + 4; j <= low.length; j++) if (B.enFull.test(low.slice(i, j))) return true;
  }
  return false;
}

export function aliasTermProblem(raw) {                       // → "" | length | chars | digits | blocked（和 seamstress/comment_alias.term_problem 一致）
  const s = String(raw == null ? "" : raw).trim();
  const n = [...s].length;
  if (n < ALIAS_TERM_MIN || n > ALIAS_TERM_MAX || (!ALIAS_CJK_RE.test(s) && n < ALIAS_TERM_MIN_LATIN)) return "length";
  if (!ALIAS_TERM_RE.test(s)) return "chars";
  if (!ALIAS_LETTER_RE.test(s)) return "digits";
  if (aliasBlocked(s)) return "blocked";
  return "";
}

export function aliasHeavy(list) {                              // → {ids} | {bad: 认不出的那个}
  const ids = [];
  for (const x of list) {
    const s = String(x || "").split(/\s+/).filter(Boolean).join(" ");
    if (!s) continue;
    const id = [...s].length <= ALIAS_HEAVY_LEN && ALIAS_HEAVY_RE.test(s) ? aliasIndex().get(aliasKey(s)) : undefined;
    if (!id) return {bad: s.slice(0, ALIAS_HEAVY_LEN)};
    if (!ids.includes(id)) ids.push(id);
  }
  return {ids: ids.slice(0, ALIAS_HEAVY_MAX)};
}
const aliasName = (id, zh) => { const r = ALIAS_TABLES.champs[String(id)]; return r ? (zh ? r[0] : r[2]) : String(id); };

function subOf(d) {                                             // 子命令 → [名字, 它的选项]
  const o = ((d.data || {}).options || [])[0];
  return o && o.type === 1 ? [ALIAS_SUB[String(o.name || "")] || "", o.options || []] : ["", []];
}

async function aliasCommand(d, env, guild, user) {
  if (!canManage(d)) return say(d, "只有能管理这个服务器的人才能设置代称。", "Only people who can manage this server can set the nickname.");
  const [sub, opts] = subOf(d);
  const opt = n => { const o = opts.find(x => x && x.name === n); return o ? String(o.value == null ? "" : o.value) : ""; };
  if (!sub) return say(d, "子命令只能是设置、查看、关闭或试一句。", "Pick set, view, off or try.");
  const g = await guildSettings(env, guild);
  if (!g) return say(d, "暂时读不到设置，请稍后再试。", "Can't read the settings right now. Try again later.");
  const cur = g.settings.alias && g.settings.alias.term ? g.settings.alias : null;
  const heroes = (a, zh) => (a.heavy || []).map(id => aliasName(id, zh)).join(zh ? "、" : ", ");
  if (sub === "view" || sub === "try") {
    if (!cur) return say(d, "这个服务器没有设代称。用 /代称 设置 来设一个。", "No nickname set for this server. Use /nickname set.");
    if (sub === "try") {
      const [zh, en] = ALIAS_SAMPLES[Math.floor(Math.random() * ALIAS_SAMPLES.length)];
      return say(d, `示例（只有你看得到，不是真战报）：${zh.replace("{代称}", cur.term)}\n真战报里只用在后段、数据确实差的那个人身上，一局最多一次；下一局起生效。`,
                 `Sample (only you can see this; not a real report): ${en.replace("{代称}", cur.term)}\nIn real reports it only goes to a bottom player with bad stats, at most once a game, from the next game.`);
    }
    const left = Math.max(0, ALIAS_DAY_MAX - (cur.day === utcDay() ? Number(cur.n_today) || 0 : 0));
    return say(d, `代称：${cur.term}。加重英雄：${heroes(cur, true) || "无"}。今天还能改 ${left} 次。`,
               `Nickname: ${cur.term}. Heavy champions: ${heroes(cur, false) || "none"}. Changes left today: ${left}.`);
  }
  let value = null;
  if (sub === "set") {
    const term = opt("term").trim();
    const why = aliasTermProblem(term);
    if (why === "length") return say(d, `代称要 ${ALIAS_TERM_MIN} 到 ${ALIAS_TERM_MAX} 个字（纯字母 / 数字的至少 ${ALIAS_TERM_MIN_LATIN} 个）。`,
                                     `The nickname must be ${ALIAS_TERM_MIN} to ${ALIAS_TERM_MAX} characters (at least ${ALIAS_TERM_MIN_LATIN} if it's only Latin letters / digits).`);
    if (why === "chars") return say(d, "代称只能用汉字、字母、数字、_ 和 -（不能带 @、链接、符号、空格或换行）。",
                                    "Use only letters, CJK characters, digits, _ and - (no @, links, symbols, spaces or line breaks).");
    if (why === "digits") return say(d, "代称不能全是数字或符号。", "The nickname can't be only digits or symbols.");
    if (why) return say(d, "这个词不能用。", "That word can't be used.");
    const hv = aliasHeavy(["hero1", "hero2", "hero3"].map(opt));
    if (hv.bad) return say(d, `没认出「${hv.bad}」：加重英雄填英雄名，例如 巴德 / Bard。`, `Didn't recognize "${hv.bad}": use a champion name, e.g. Bard.`);
    value = {term, heavy: hv.ids, at: Date.now()};
    if (cur && cur.term === term && JSON.stringify(cur.heavy || []) === JSON.stringify(hv.ids))
      return say(d, "和现在的设置一样，没有改动（不算今天的次数）。", "Same as the current setting; nothing changed (doesn't count toward today's limit).");
  } else if (!cur) {
    return say(d, "本来就没有设代称，没有改动（不算今天的次数）。", "No nickname is set; nothing changed (doesn't count toward today's limit).");
  }
  const lim = await linkLimits(env, [["guild", "rl:gsg:" + guild, RL_GS_GUILD, user]]);
  if (lim) return sayLimited(d, lim);
  const r = await storeCall(env, "gs:" + guild, "/gset", {field: "alias", value, day_cap: ALIAS_DAY_MAX});
  if (r.status === 429) return say(d, `今天已经改了 ${ALIAS_DAY_MAX} 次，明天再改（每天北京时间早上 8 点重置）。`,
                                   `Already changed ${ALIAS_DAY_MAX} times today. Try again tomorrow (resets at 00:00 UTC).`);
  if (!r.ok) return say(d, "没存上，请稍后再试。", "Couldn't save that. Try again later.");
  console.log(`服务器设置：${await guildTag(guild)} alias → ${value ? "on" : "off"}`);
  if (!value) return say(d, "已关闭代称（最多 1 分钟后生效）。", "Nickname turned off (within a minute).");
  return say(d, `已设代称：${value.term}${value.heavy.length ? "，加重英雄：" + heroes(value, true) : ""}。只用在后段、数据确实差的人身上，一局最多一次（最多 1 分钟后生效）。` +
             `\n注意：成员自己的软件用官方机器人（Link 模式）发到这里的战报暂时还不带这个代称，只有云端发的带。`,
             `Nickname set: ${value.term}${value.heavy.length ? "; heavy champions: " + heroes(value, false) : ""}. Only for a bottom player with bad stats, at most once a game (within a minute).` +
             `\nNote: reports that members' apps post here through the official bot (Link mode) don't carry this nickname yet; only cloud-posted reports do.`);
}

// GET /cloud/voice_report?guild=…&match=…（云端机器人，方案甲）：取一次即删；没有 / 过期 → 404
async function cloudVoiceReport(req, env, url) {
  if (!env.CLOUD_SECRET) return jres({error: "cloud_not_enabled"}, 501);
  const h = req.headers.get("Authorization") || "";
  const [a, b] = await Promise.all([sha256Hex(h), sha256Hex("Bearer " + env.CLOUD_SECRET)]);
  if (a !== b) return jres({error: "forbidden"}, 403);
  const guild = url.searchParams.get("guild") || "", match = url.searchParams.get("match") || "";
  if (!SNOWFLAKE_RE.test(guild) || !MATCH_ID_RE.test(match)) return jres({error: "bad_request"}, 400);
  const r = await storeCall(env, `vr:${guild}:${match}`, "/vtake");
  if (!r.ok) return jres({error: "unknown"}, 404);
  const j = await r.json().catch(() => ({}));
  // t = 写入时刻（毫秒）：云端丢掉对局结束之前就写进来的包（真软件只会在结算后发）
  // ?v=2（新云端）：有第 2 版给第 2 版，没有给第 1 版；不带 v（旧云端）：只给第 1 版
  const out = url.searchParams.get("v") === "2" ? (j && (j.vr2 || j.vr)) : (j && j.vr);
  return out ? jres({ok: true, vr: out, t: Number(j.t || 0)}) : jres({error: "unknown"}, 404);
}

// ---- 斜杠命令
const zhOf = d => String(d.locale || "").startsWith("zh");
const say = (d, zh, en, extra) => jres({type: 4, data: Object.assign({flags: F_EPHEMERAL, content: zhOf(d) ? zh : en, allowed_mentions: {parse: []}}, extra || {})});
const optOf = (d, name) => { const o = ((d.data || {}).options || []).find(x => x && x.name === name); return o ? String(o.value == null ? "" : o.value) : ""; };
const confirmRow = d => [{type: 1, components: [{type: 2, style: 3, custom_id: "lk|c", label: zhOf(d) ? "是我，绑定" : "That's me, link it"}]}];
const sayBusy = (d, s, upd) => {
  const w = waitText(s);
  return (upd || say)(d, `Riot 现在请求太多，请 ${w[0]}后再试。`, `Riot is rate limiting right now. Try again in ${w[1]}.`);
};
const sayLimited = (d, lim, upd) => {
  const w = waitText(lim.retry_after);
  return (upd || say)(d, `操作太频繁了，请 ${w[0]}后再试。`, `Too many attempts. Try again in ${w[1]}.`);
};

async function slashCommand(d, env, url, ctx) {
  const name = String((d.data || {}).name || "");
  if (name === "download" || name === "下载") return downloadCommand(d, url);   // 不需要服务器 / 用户信息
  const guild = String(d.guild_id || ""), user = String((((d.member || {}).user) || {}).id || "");
  if (!SNOWFLAKE_RE.test(guild) || !SNOWFLAKE_RE.test(user)) return say(d, "请在服务器里用这个命令。", "Use this command in a server.");
  if (name === "unlink" || name === "解绑") {
    const r = await storeCall(env, "lk:" + guild, "/ulinks", {op: "del", user});
    const had = r.ok && (await r.json().catch(() => ({}))).removed;
    return had ? say(d, "已解绑。之后不会再为你自动发战报（云端机器人最多 1 分钟后生效）。", "Unlinked. No more automatic reports for you (takes effect within a minute).")
               : say(d, "你在这个服务器里还没有绑定。", "You are not linked in this server.");
  }
  if (name === "connect" || name === "连接软件") return connectCommand(d, env, guild, user, ctx);
  if (name === "recent" || name === "最近对战") return recentCommand(d, env, guild, user);
  if (name === "voice" || name === "语音") return voiceCommand(d, env, guild, user);
  if (name === "nickname" || name === "代称") return aliasCommand(d, env, guild, user);
  if (name !== "link" && name !== "绑定") return say(d, "—", "—");
  if (!linkOn(env)) return say(d, "这个中转没有开启 Riot 绑定。", "Riot linking is not enabled on this relay.");
  const rid = optOf(d, "riot_id").trim();
  if (!rid) {                                          // 不带 riot_id：Discord 不把 Riot 关联开放给第三方应用（实测只返回 Steam 等），一键绑定拿不到，直接教手动绑定
    return say(d, "请带上你的 Riot ID：/绑定 riot_id:名字#tag（例如 Faker#KR1，在英雄联盟客户端右上角能看到）。之后按提示换一下召唤师头像确认是你本人。",
               "Add your Riot ID: /link riot_id:Name#TAG (e.g. Faker#KR1, shown at the top right of the League client). " +
               "Then switch your summoner icon as asked to confirm it's you.");
  }
  const m = rid.match(RIOT_ID_RE);
  if (!m) return say(d, "Riot ID 的格式是 名字#tag，例如 Faker#KR1。", "A Riot ID looks like Name#TAG, e.g. Faker#KR1.");
  const lim = await linkLimits(env, [["user", "rl:lku:" + user, RL_LINK_USER], ["guild", "rl:lkg:" + guild, RL_LINK_GUILD, user]]);
  if (lim) return sayLimited(d, lim);
  const acc = await riotAccount(env, m[1].trim(), m[2]);
  if (acc.status === 429) return sayBusy(d, acc.retry_after);
  if (acc.status === 404 || (acc.status === 200 && !(acc.j || {}).puuid)) return say(d, `找不到 ${rid}。检查一下名字和 # 后面的 tag。`, `Can't find ${rid}. Check the name and tag.`);
  if (!acc.j) return say(d, "Riot 暂时查不了，请稍后再试。", "Riot is not answering right now. Try again later.");
  const puuid = String(acc.j.puuid);
  const want = optOf(d, "region").toLowerCase();
  const region = RIOT_PLATFORMS.includes(want) ? want : ((await riotRegion(env, puuid)) || defaultRegion(env));
  const cur = await riotIcon(env, region, puuid);
  if (cur.status === 429) return sayBusy(d, cur.retry_after);
  if (cur.icon === null && cur.status !== 404) return say(d, "Riot 暂时查不了，请稍后再试。", "Riot is not answering right now. Try again later.");
  if (cur.icon === null) return say(d, `在 ${region.toUpperCase()} 服务器上找不到这个账号。用 region 选项选对服务器再试。`,
                                    `This account isn't on ${region.toUpperCase()}. Pick the right server with the region option.`);
  // George 2026-12-18：不再要求换头像验证（Riot 更新慢、很多人过不了）。展示这个 Riot ID 现在的头像，本人看一眼点「是我」就绑定。
  const riotId = `${acc.j.gameName || m[1].trim()}#${acc.j.tagLine || m[2]}`;
  await storeCall(env, `lp:${guild}:${user}`, "/pend", {rec: {riot_id: riotId, puuid, region, icon: cur.icon}, ms: LINK_PENDING_MS});
  return say(d, `找到了 ${riotId}（${region.toUpperCase()}），下面是它现在的召唤师头像。是你的号就点「是我，绑定」（10 分钟内有效）。`,
             `Found ${riotId} (${region.toUpperCase()}). This is its current summoner icon. If it's your account, press "That's me, link it" (within 10 minutes).`,
             {embeds: [{title: riotId, description: `${region.toUpperCase()} · #${cur.icon}`, thumbnail: {url: iconUrl(cur.icon)}}], components: confirmRow(d)});
}

// /连接软件（/connect）code:<32 hex>：机器人已经在服务器里时，任何成员都能把自己的 Seamstress 连上官方机器人，不用再找管理员授权。
// code = 软件生成的 state（sha256(verifier) 前 32 hex，和"发给管理员"的链接同一种）：这里像 officialCallback 一样按 state 存一把 Link key，
// 软件拿 verifier 轮询 /discord/official/poll 取走（看到命令的旁人只有 state，取不到 key）。服务器 = 交互自带的 guild_id（Discord 签过名）。
// 只认官方应用的交互（别人自带的机器人也可能把交互端点指到这个中转）。限流：每个用户每 10 分钟 RL_LINK_START 次。
// /连接软件 code:<连接码>（机器人已经在服务器里，发命令的人不需要"管理服务器"权限）：
// 连接码 = 软件里 sha256(verifier) 前 32 hex，和 OAuth 链接里的 state 一样；中转照 OAuth 回调发一把 Link key，软件照常 poll 取走。
// 这把 key 只绑定发命令的那个频道，而且发命令的人自己在这个频道里要能看、能发言：普通成员不能借机器人往公告等频道发。
async function connectCommand(d, env, guild, user, ctx) {
  if (!officialOn(env) || String(d.application_id || "") !== String(env.OFFICIAL_APP_ID || ""))
    return say(d, "这个机器人不能用来连接 Seamstress。", "This bot can't be used to connect Seamstress.");
  const code = optOf(d, "code").trim().toLowerCase();
  if (!STATE_RE.test(code)) return say(d, "连接码不对。回到 Seamstress 设置 › 战报，点「复制连接码」重新复制。",
                                       "That code isn't valid. In Seamstress, open Settings › Reports and copy the code again.");
  const channel = String(d.channel_id || ((d.channel || {}).id) || ""), ctype = Number((d.channel || {}).type);
  if (!SNOWFLAKE_RE.test(channel) || (d.channel && ctype !== 0 && ctype !== 5))
    return say(d, "请在要发战报的文字频道里发这条命令。", "Send this command in the text channel where reports should go.");
  let mine = 0n;
  try { mine = BigInt(String((d.member || {}).permissions || "0")); } catch (e) { mine = 0n; }
  if (!(mine & P_ADMIN) && ((mine & P_VIEW) !== P_VIEW || (mine & P_SEND) !== P_SEND))
    return say(d, "你在这个频道不能发言。换一个你能发言的频道再发这条命令。",
               "You can't send messages in this channel. Use a channel where you can.");
  // 2026-12-22（George：「复制连接码」后机器人"掉了"）：下面限流、查服务器名、两次存储都要走网络，冷启动时会超过 Discord 交互的 3 秒，
  // Discord 就显示「应用程序未响应」。上面只做同步校验；这里先回 type 5（仅自己可见的"正在思考"），其余放进 waitUntil，做完改写这条回复。
  const work = connectFinish(d, env, guild, user, code, channel)
    .catch(e => { console.error("connect: " + String((e && e.message) || e)); return ["连接没完成，请重试。", "Connecting didn't finish. Please try again."]; })
    .then(t => patchOriginal(d, zhOf(d) ? t[0] : t[1]));
  if (ctx && typeof ctx.waitUntil === "function") ctx.waitUntil(work);
  else await work;                                    // 没有 ctx（本地 / 测试）：做完再回
  return jres({type: 5, data: {flags: F_EPHEMERAL}});
}

// → [中文, 英文]：要改写到延迟回复里的那句话
async function connectFinish(d, env, guild, user, code, channel) {
  const lim = await linkLimits(env, [["user", "rl:cnu:" + user, RL_LINK_START], ["guild", "rl:cng:" + guild, RL_LINK_GUILD, user]]);
  if (lim) {
    const w = waitText(lim.retry_after);
    return [`操作太频繁了，请 ${w[0]}后再试。`, `Too many attempts. Try again in ${w[1]}.`];
  }
  let gname = "";
  try {
    const r = await fetch(DISCORD_API + "/guilds/" + guild, {headers: {Authorization: "Bot " + env.OFFICIAL_BOT_TOKEN}});
    if (r.ok) gname = String(((await r.json().catch(() => ({}))) || {}).name || "").slice(0, 100);
  } catch (e) { gname = ""; }
  const key = randHex(32);
  const claim = await storeCall(env, "st:" + code, "/state", {key, guild_id: guild, guild_name: gname, channel_id: channel});
  if (!claim.ok) return ["这个连接码已经用过了。需要的话回到 Seamstress 重新复制一个。",
                         "This code was already used. Copy a new one in Seamstress if needed."];
  await storeCall(env, "link:" + key, "/link", {guild_id: guild, guild_name: gname, channel_id: channel});
  return [`已把你的 Seamstress 连到 ${gname || "这个服务器"}，战报会发到这个频道。回到 Seamstress 看一眼就好。`,
          `Your Seamstress is now connected to ${gname || "this server"}; reports will go to this channel. Check Seamstress to confirm.`];
}

// 改写延迟回复（交互 token 15 分钟有效，不需要机器人 token）。改不了只记日志：用户这边 15 分钟后 Discord 自己显示失败
async function patchOriginal(d, content) {
  try {
    const r = await fetch(`${DISCORD_API}/webhooks/${d.application_id}/${d.token}/messages/@original`, {
      method: "PATCH", headers: {"content-type": "application/json"},
      body: JSON.stringify({content, allowed_mentions: {parse: []}})});
    if (!r.ok) console.error("connect: patch @original " + r.status);
  } catch (e) { console.error("connect: patch @original " + String((e && e.message) || e)); }
}

// =====================================================================================================
// /最近对战（/recent）mode:rank|solo|flex|aram [player:@成员] [riot_id:名字#tag] [count:5–RECENT_MAX] [public]：某人最近 N 场
// （默认 10）的汇总（胜负、KDA、常用英雄、分路、八维均分 + 总评均分）+ 走势图。George 2026-12-19；PM 评估：不加存储。
// v2（12-19）：单双 / 灵活分开选（rank = 两个一起算）；count 场次（上限在云端 RECENT_MAX，这里只挡 5–100）；云端发
// {"t":"ack","id","ms"} 说"还要多久"→ 这里把兜底计时延到 ms 之后（最长 JOB_MAX_MS，交互 token 15 分钟失效前一定收尾）。
// - 斜杠命令只能由这里收，八维评分在云端机器人（Python，seamstress/score8.py）。中转只做：参数校验 → 找人（@成员 / 自己 = 绑定表，
//   只读）→ 把任务经 "cloudjobs" 实例上的那条 WebSocket 推给云端机器人 → 回 deferred（type 5，George 2026-12-19 定：默认仅自己可见，public = 发到频道）。
//   云端机器人拉数据、算分，用交互 token 改写这条回复（PATCH /webhooks/<app>/<token>/messages/@original）。
// - 不落库：任务（含交互 token）只在请求体、DO 内存和 WebSocket 里走，"cloudjobs" 实例不调 storage；不写日志。
// - 云端不在线 → 立刻回一句"机器人暂时离线"（仅自己可见）。推过去 JOB_TIMEOUT_MS 没收到 done → DO 自己把回复改成失败文案
//   （云端预计超过 20 秒的任务会先回"正在查"并不断 ack；这一层只兜云端中途掉线 / 卡死）。WebSocket 断开时给 90 秒重连宽限（新连接上的 ack / done 照认），之后按"断线"收尾。
// - 冷却（按场次分档）和 Riot 额度让路在云端机器人内存里判（cloudbot/recent.py），重启清零。
// - 海克斯大乱斗：Riot 不给 Personal key 这类对局的详情（403，见 cloudbot/README.zh-CN.md），不提供这个选项。
// 模式表：和 cloudbot/recent.py 的 MODES 对应。海克斯大乱斗（"mayhem"，queue 2400）等生产密钥复测 match-v5 详情 200 后再加
// （tools/riot_probe_match.py），同时加到 cloudbot/register_commands.py 的选项里。
const RECENT_MODES = ["rank", "solo", "flex", "aram"];
const JOB_TIMEOUT_MS = 25000;
const JOB_MAX_MS = 14 * 60 * 1000;                   // ack 最多延到这里（交互 token 15 分钟）
const JOB_RECONNECT_MS = 90000;                      // 云端断线后等它重连的宽限
const JOBS_MAX = 16;                                // 同时在途的任务上限（冷却之外的兜底）

async function recentCommand(d, env, guild, user) {
  if (!officialOn(env) || !env.CLOUD_SECRET || String(d.application_id || "") !== String(env.OFFICIAL_APP_ID || ""))
    return say(d, "这个机器人没有开启 /最近对战。", "/recent is not enabled on this bot.");
  const mode = optOf(d, "mode").toLowerCase();
  if (!RECENT_MODES.includes(mode)) return say(d, "模式只能选排位、单双排、灵活排位或大乱斗。", "Pick Ranked, Solo/Duo, Flex or ARAM.");
  const cnt = optOf(d, "count");
  const count = cnt === "" ? 0 : Number(cnt);
  if (cnt !== "" && !(Number.isInteger(count) && count >= 5 && count <= 100)) return say(d, "场次要在 5 到 100 之间。", "Pick between 5 and 100 games.");
  const rid = optOf(d, "riot_id").trim(), who = optOf(d, "player").trim();
  if (rid && who) return say(d, "@成员 和 Riot ID 只填一个。", "Use either a member or a Riot ID, not both.");
  const withMe = optOf(d, "with_me") === "true";
  let target, links = null;
  const readLinks = async () => {
    if (links === null) {
      const r = await storeCall(env, "lk:" + guild, "/ulinks");
      links = r.ok ? ((await r.json().catch(() => ({}))).links || {}) : {};
    }
    return links;
  };
  if (withMe && !rid && (!who || who === user))
    return say(d, "「只看和我组排」要选另一个人（@成员 或 Riot ID）。", "\"With me\" needs another player (a member or a Riot ID).");
  if (rid) {
    const m = rid.match(RIOT_ID_RE);
    if (!m) return say(d, "Riot ID 的格式是 名字#tag，例如 Faker#KR1。", "A Riot ID looks like Name#TAG, e.g. Faker#KR1.");
    target = {riot_id: `${m[1].trim()}#${m[2]}`};
  } else {
    const uid = who || user;
    if (!SNOWFLAKE_RE.test(uid)) return say(d, "找不到这个成员。", "Can't find that member.");
    const rec = (await readLinks())[uid];
    if (!rec || !rec.puuid) {
      return uid === user
        ? say(d, "你还没有绑定 Riot ID。先用 /绑定，或者直接填 riot_id。", "You haven't linked a Riot ID. Use /link first, or fill in riot_id.")
        : say(d, `<@${uid}> 还没有绑定 Riot ID。让 TA 用 /绑定，或者直接填 riot_id。`,
              `<@${uid}> hasn't linked a Riot ID. Ask them to use /link, or fill in riot_id.`);
    }
    target = {puuid: String(rec.puuid), region: String(rec.region || ""), riot_id: String(rec.riot_id || "")};
  }
  const priv = optOf(d, "public") !== "true";
  const job = {t: "job", id: randHex(16), app: String(d.application_id), token: String(d.token || ""), lang: zhOf(d) ? "zh" : "en",
               guild, user, mode, target, private: priv};
  if (count) job.count = count;                     // 不填就不带：云端默认 10（旧云端也只会查 10 场）
  if (withMe) {                                      // 第二期：只看目标和发命令的人同队的场次（发命令的人要绑定过）
    const mine = (await readLinks())[user];
    if (!mine || !mine.puuid)
      return say(d, "「只看和我组排」要先用 /绑定 绑定你自己的 Riot ID。", "\"With me\" needs your own Riot ID. Use /link first.");
    if (target.puuid && target.puuid === String(mine.puuid))
      return say(d, "查的就是你自己，选另一个人再用「只看和我组排」。", "That's you. Pick another player for \"with me\".");
    job.me = {puuid: String(mine.puuid), riot_id: String(mine.riot_id || "")};
  }
  const r = await storeCall(env, "cloudjobs", "/jobs/push", job);
  if (r.status === 429) return say(d, "现在查的人太多了，请过一会儿再试。", "Too many lookups right now. Try again in a bit.");
  if (!r.ok) return say(d, "云端机器人暂时离线，请稍后再试。", "The cloud bot is offline right now. Try again later.");
  return jres({type: 5, data: {flags: priv ? F_EPHEMERAL : 0}});
}

// GET /cloud/jobs（WebSocket，Authorization: Bearer <CLOUD_SECRET>）：云端机器人领任务的常驻连接（新连接顶掉旧的）。
async function cloudJobs(req, env) {
  if (!env.CLOUD_SECRET) return jres({error: "cloud_not_enabled"}, 501);
  const h = req.headers.get("Authorization") || "";
  const [a, b] = await Promise.all([sha256Hex(h), sha256Hex("Bearer " + env.CLOUD_SECRET)]);
  if (a !== b) return jres({error: "forbidden"}, 403);
  if (req.headers.get("Upgrade") !== "websocket") return new Response("expected websocket", {status: 426});
  return storeStub(env, "cloudjobs").fetch(new Request("https://store/jobs/ws", {headers: req.headers}));
}

const JOB_FAIL = {
  timeout: ["这次查得太久了，请稍后再试。", "That took too long. Try again later."],
  offline: ["云端机器人刚刚断线了，请稍后再试。", "The cloud bot just disconnected. Try again later."],
};

// 任务没收尾时 DO 自己改写那条 deferred 回复（交互 token 15 分钟有效，不需要机器人 token）
async function jobFail(job, why) {
  const t = JOB_FAIL[why] || JOB_FAIL.timeout;
  try {
    await fetch(`${DISCORD_API}/webhooks/${job.app}/${job.token}/messages/@original`, {
      method: "PATCH", headers: {"content-type": "application/json"},
      body: JSON.stringify({content: job.lang === "zh" ? t[0] : t[1], allowed_mentions: {parse: []}})});
  } catch (e) { /* 改不了就算了：Discord 15 分钟后自己显示交互失败 */ }
}

async function linkButton(d, env) {
  const guild = String(d.guild_id || ""), user = String((((d.member || {}).user) || {}).id || "");
  const upd = (zh, en, more) => jres({type: 7, data: Object.assign({content: zhOf(d) ? zh : en, embeds: [], components: [], allowed_mentions: {parse: []}}, more || {})});
  if (!SNOWFLAKE_RE.test(guild) || !SNOWFLAKE_RE.test(user) || !linkOn(env)) return upd("—", "—");
  const r = await storeCall(env, `lp:${guild}:${user}`, "/pend");
  if (!r.ok) return upd("超过 10 分钟了，请重新用 /绑定。", "That took more than 10 minutes. Use /link again.");
  const p = (await r.json().catch(() => ({}))).rec || {};
  const again = more => Object.assign({embeds: [{title: String(p.riot_id || ""), thumbnail: {url: iconUrl(p.icon)}}], components: confirmRow(d)}, more || {});
  const lim = await linkLimits(env, [["cool", "rl:lkc:" + user, RL_LINK_COOL], ["button", "rl:lkb:" + user, RL_LINK_BUTTON],
                                     ["guild", "rl:lkg:" + guild, RL_LINK_GUILD, user]]);
  if (lim) return sayLimited(d, lim, (dd, zh, en) => upd(zh, en, lim.scope === "cool" ? again() : {}));
  const saved = await saveLink(env, guild, user, {riot_id: p.riot_id, puuid: p.puuid, region: p.region, via: "manual", t: Date.now()});
  if (saved === "full") return upd("这个服务器的绑定人数已满。", "This server has reached its link limit.");
  if (saved !== "ok") return upd("绑定得太频繁了，请过一会儿再试。", "Too many link changes. Try again later.");
  await storeCall(env, `lp:${guild}:${user}`, "/drop", {});
  return upd(`已绑定 ${p.riot_id}（${String(p.region).toUpperCase()}）。在这个服务器的语音频道里打英雄联盟，结束后战报会自动发到语音频道的聊天里。`,
             `Linked ${p.riot_id} (${String(p.region).toUpperCase()}). Play League while in a voice channel ` +
             "here and the report will be posted in that channel's chat after the game.");
}

// =====================================================================================================
// 离线称号（2026-12-21，seamstress-design/offline-titles/PLAN.md v2 + pm-review/RULING-offline-titles.md）：
// 没开软件的玩家，队友的战报 / 云端战报里也显示他装备的名人堂称号。
// - 一个 TitleStore 实例（"titles"），每个 pid 一条 "eq:<pid>" → {title, kh, at}：称号 id、设备密钥的 sha256、最后写入时间。
//   pid = sha256("seamstress-pid:" + puuid)[:16]（和房间里同一个）；puuid、名字、对局都不存。90 天没续期 → 读时当作没有，每天清一次。
// - 防冒用：第一次写入锁定设备密钥（kh），之后只认这把钥匙；卸下 / 关开关只清称号，锁留到过期（不让别人趁机占）。
//   被占用了：等过期，或者 George 用 /cloud/titles/clear（CLOUD_SECRET）清掉这一条（PM 裁定；第一版没有自助找回）。
// - 只有按 pid 查（一次 ≤ EQ_GET_MAX 个），没有列表、没有按称号反查。云端机器人走 /cloud/titles（CLOUD_SECRET，不限 IP）。
// - 中转只认称号 id 的格式（TITLE_RE），不维护称号表：软件和云端画图时本来就只认自己目录里有的 id。
// - 已知、接受的泄露面（PM）：拿到某人 puuid 的人能算出 pid，查到他用不用 Seamstress、装备了什么（称号本来就印在公开战报上）。
export const EQ_TTL_MS = 90 * 24 * 3600 * 1000;
export const EQ_GET_MAX = 10;
const EQ_SWEEP_MS = 24 * 3600 * 1000;
// 限流（review 1 S1 / G1，review 2 N-S1 / G1'）：
// - 每个 IP（IPv6 按 /64）一个计数器，单独记、不退回：被它挡住的请求只花 1 次 DO 调用，之后什么都不碰。
// - 其余的在 TitleStore 里、核对钥匙之后才算（不多花 DO 调用，也不能被错钥匙刷掉）：
//   同一 pid 的主人每小时最多写 EQ_PUT_PER_PID 次；**新建**记录全站每小时最多 EQ_NEW_PER_HOUR 条（主人续期、错钥匙的 403 都不算）。
// 免费额度（每天 10 万次 DO 请求，整个中转共用）：正常用量按 PLAN §7 每天 < 3,000 次。每次写 / 查 = 2 次 DO（IP 计数 + 存储），
// 被 IP 挡住的请求也要花 1 次（计数器本身在 DO 里）。允许的速率下单个 IP 每天最多 60×24×2 + 6×1440×2 ≈ 2 万次；
// 超出允许速率的大量刷请求（单个或很多 IP）和中转的其他接口一样挡不住，靠 Cloudflare 自己的防护。
const EQ_PUT_PER_PID = 20;
const EQ_NEW_PER_HOUR = 300;
const RL_EQ_PUT_IP = {limit: 60, ms: 60 * 60 * 1000};       // 每个 IP 每小时写 60 次
const RL_EQ_GET_IP = {limit: 6, ms: 60 * 1000};             // 每个 IP 每分钟查 6 次（软件只在组队大厅成员变化时查）
const eqKh = key => sha256Hex("seamstress-eq:" + key);
function ipBucket(ip) {                              // IPv4 原样；IPv6 取前 64 位（同一个 /64 往往是同一台机器 / 同一户）
  ip = String(ip || "unknown").slice(0, 64).toLowerCase().replace(/%.*$/, "");
  const v4 = ip.match(/^(?:0{0,4}:){0,5}(?:0{0,4}:)?ffff:(\d{1,3}(?:\.\d{1,3}){3})$|^::ffff:(\d{1,3}(?:\.\d{1,3}){3})$/);
  if (v4) return v4[1] || v4[2];                     // IPv4 映射地址按里面的 IPv4 算
  if (!ip.includes(":")) return ip || "unknown";
  const [a, b = ""] = ip.split("::");
  const head = a ? a.split(":") : [], tail = b ? b.split(":") : [];
  const full = ip.includes("::") ? [...head, ...Array(Math.max(0, 8 - head.length - tail.length)).fill("0"), ...tail] : head;
  return full.slice(0, 4).map(x => (x || "0").replace(/^0+(?=.)/, "")).join(":") + "::/64";
}
const eqIp = async req => "rl:eqip:" + (await sha256Hex(ipBucket(req.headers.get("CF-Connecting-IP")))).slice(0, 32);
export const ipBucketForTest = ipBucket;
// 分片的接口：现在全部在一个实例里（PM：100 个活跃用户远没到上限）；以后要分就只改这里（按 pid 首位等）
const titleStub = (env, pid) => env.TITLES.get(env.TITLES.idFromName("titles"));
async function titleCall(env, pid, path, body) {
  const r = await titleStub(env, pid).fetch(new Request("https://titles" + path, {method: "POST", headers: {"content-type": "application/json"},
                                                                                  body: JSON.stringify(body || {})}));
  return r;
}

async function titlesRoute(req, env, url) {
  const p = url.pathname;
  if (p === "/cloud/titles" && req.method === "GET") return cloudTitles(req, env, url);
  if (p === "/cloud/titles/clear" && req.method === "POST") return cloudTitlesClear(req, env);
  if (req.method !== "POST" || (p !== "/titles/get" && p !== "/titles/put")) return jres({error: "not_found"}, 404);
  if (!/^application\/json\s*(;|$)/i.test(String(req.headers.get("content-type") || ""))) return jres({error: "bad"}, 400);
  const raw = await req.text().catch(() => "");
  if (raw.length > 2048 || new TextEncoder().encode(raw).length > 2048) return jres({error: "bad"}, 400);   // 按字节
  let d = null;
  try { d = JSON.parse(raw); } catch (e) { d = null; }
  if (!d || typeof d !== "object" || Array.isArray(d)) return jres({error: "bad"}, 400);
  const ip = await eqIp(req);
  if (p === "/titles/get") {
    const pids = Array.isArray(d.pids) && d.pids.every(x => typeof x === "string") ? [...new Set(d.pids)] : null;
    if (!pids || !pids.length || pids.length > EQ_GET_MAX || !pids.every(x => PID_RE.test(x))) return jres({error: "bad"}, 400);
    const lim = await linkLimits(env, [["ip", ip + ":g", RL_EQ_GET_IP]]);
    if (lim) return jres({error: "rate_limited", retry_after: lim.retry_after}, 429);
    return jres({ok: true, titles: await eqRead(env, pids)});
  }
  if (typeof d.pid !== "string" || typeof d.key !== "string" || (d.title != null && typeof d.title !== "string")) return jres({error: "bad"}, 400);
  const pid = d.pid, key = d.key, title = d.title == null ? "" : d.title;
  if (!PID_RE.test(pid) || !HEX64_RE.test(key) || (title && !TITLE_RE.test(title))) return jres({error: "bad"}, 400);
  const lim = await linkLimits(env, [["ip", ip + ":p", RL_EQ_PUT_IP]]);      // 只有一级：不会退回
  if (lim) return jres({error: "rate_limited", retry_after: lim.retry_after}, 429);
  const kh = await eqKh(key);
  const r = await titleCall(env, pid, "/put", {pid, kh, title});
  return jres(await r.json().catch(() => ({error: "store"})), r.status);
}

async function eqRead(env, pids) {                   // → {pid: title}（只回有的）
  const r = await titleCall(env, pids[0], "/get", {pids});
  const t = r.ok ? ((await r.json().catch(() => ({}))).titles || {}) : {};
  return Object.fromEntries(Object.entries(t).filter(([k, v]) => pids.includes(k) && TITLE_RE.test(String(v))));
}

async function cloudAuth(req, env) {
  if (!env.CLOUD_SECRET) return jres({error: "cloud_not_enabled"}, 501);
  const h = req.headers.get("Authorization") || "";
  const [a, b] = await Promise.all([sha256Hex(h), sha256Hex("Bearer " + env.CLOUD_SECRET)]);   // 比哈希：不按字符提前返回
  return a === b ? null : jres({error: "forbidden"}, 403);
}

// GET /cloud/titles?pids=a,b,…（云端机器人，CLOUD_SECRET）→ {ok, titles: {pid: title}}
async function cloudTitles(req, env, url) {
  const no = await cloudAuth(req, env);
  if (no) return no;
  const pids = [...new Set(String(url.searchParams.get("pids") || "").split(",").filter(Boolean))];
  if (!pids.length || pids.length > EQ_GET_MAX || !pids.every(x => PID_RE.test(x))) return jres({error: "bad"}, 400);
  return jres({ok: true, titles: await eqRead(env, pids)});
}

// POST /cloud/titles/clear {pid, kh?}（George 手动，CLOUD_SECRET）：「被别人占用」的申诉。不做界面。
// 只给 pid → 整条删掉；带上 kh（软件诊断码里本人钥匙的 sha256，不是钥匙本身）→ 锁直接改成本人的，抢占者清完也抢不回去（review G3）。
async function cloudTitlesClear(req, env) {
  const no = await cloudAuth(req, env);
  if (no) return no;
  const d = await req.json().catch(() => null);
  if (!d || typeof d !== "object" || Array.isArray(d)) return jres({error: "bad"}, 400);
  const hasKh = Object.prototype.hasOwnProperty.call(d, "kh");
  if (typeof d.pid !== "string" || (hasKh && typeof d.kh !== "string")) return jres({error: "bad"}, 400);
  const pid = d.pid, kh = hasKh ? d.kh.toLowerCase() : "";
  if (!PID_RE.test(pid) || (hasKh && !HEX64_RE.test(kh))) return jres({error: "bad"}, 400);   // 写了 kh 就必须是对的，不悄悄变成「不锁的清除」
  const r = await titleCall(env, pid, "/clear", {pid, kh});
  return jres(await r.json().catch(() => ({error: "store"})), r.status);
}

// 离线称号的存储（SQLite 后端的 Durable Object，用 KV 接口）。只由上面几个函数调用，外部请求进不来（没有路由到它）。
// 注意：限流计数器仍在 DiscordStore（"rl:" 实例）里，所以 /titles/* 要求 DISCORD 和 TITLES 两个绑定都在。
// 规模：alarm 一次 list 全部记录；几万条以内没问题。新建上限 300 条 / 小时被刷满时 90 天最多约 65 万条，真到那一步前要改成
// 带 limit / startAfter 的分页（看 Cloudflare 后台这个 DO 的存储量）。
// 计数只在内存（this.win）：实例被回收 / 重新部署后清零，同一小时里上限可能放宽几倍；持续刷的时候实例不会被回收，上限有效，
// IP 计数在持久存储里兜底。固定窗口，跨整点时两小时的额度可以连着用。
export class TitleStore {
  constructor(state, env) {
    this.state = state;
    this.chain = Promise.resolve();
    this.win = {t: 0, perPid: new Map(), fresh: 0};   // 本小时的写入计数（只在内存：实例被回收 = 计数清零，可以接受）
  }

  window(now) {
    if (now - this.win.t >= 3600 * 1000) this.win = {t: now, perPid: new Map(), fresh: 0};
    return this.win;
  }

  serial(fn) {                                       // 读-判断-写一整段串行（同一 pid 并发写只能一把钥匙赢）
    const run = this.chain.then(fn, fn);
    this.chain = run.catch(() => {});
    return run;
  }

  async sweepSoon() {
    const st = this.state.storage;
    if (!(await st.getAlarm())) await st.setAlarm(Date.now() + EQ_SWEEP_MS);
  }

  async fetch(req) {
    const p = new URL(req.url).pathname, st = this.state.storage;
    const body = await req.json().catch(() => ({})) || {};
    const pid = String(body.pid || "");
    if (p === "/get") {
      const pids = Array.isArray(body.pids) ? body.pids.map(String).filter(x => PID_RE.test(x)).slice(0, EQ_GET_MAX) : [];
      const got = pids.length ? await st.get(pids.map(x => "eq:" + x)) : new Map();
      const now = Date.now(), titles = {};
      for (const x of pids) {
        const rec = got.get("eq:" + x);
        if (rec && now - Number(rec.at || 0) < EQ_TTL_MS && rec.title) titles[x] = String(rec.title);
      }
      return jres({titles});
    }
    if (!PID_RE.test(pid)) return jres({error: "bad"}, 400);
    if (p === "/put") {
      return this.serial(async () => {
        const kh = String(body.kh || ""), title = String(body.title || "");
        if (!HEX64_RE.test(kh) || (title && !TITLE_RE.test(title))) return jres({error: "bad"}, 400);
        const rec = await st.get("eq:" + pid);
        const now = Date.now(), live = rec && now - Number(rec.at || 0) < EQ_TTL_MS;
        if (live && rec.kh !== kh) return jres({error: "pid_claimed"}, 403);
        const w = this.window(now), retry = Math.max(1, Math.ceil((w.t + 3600 * 1000 - now) / 1000));
        const n = w.perPid.get(pid) || 0;
        if (n >= EQ_PUT_PER_PID) return jres({error: "rate_limited", retry_after: retry}, 429);
        if (!live && w.fresh >= EQ_NEW_PER_HOUR) return jres({error: "rate_limited", retry_after: retry}, 429);
        w.perPid.set(pid, n + 1);
        if (!live) w.fresh += 1;
        await st.put("eq:" + pid, {title, kh, at: now});
        await this.sweepSoon();
        return jres({ok: true});
      });
    }
    if (p === "/clear") {
      return this.serial(async () => {
        const kh = String(body.kh || "");
        if (kh && !HEX64_RE.test(kh)) return jres({error: "bad"}, 400);
        const old = await st.get("eq:" + pid);
        const had = !!old && Date.now() - Number(old.at || 0) < EQ_TTL_MS;
        this.window(Date.now()).perPid.delete(pid);   // 锁给本人后他马上就能写（不受抢占者用掉的额度影响）
        if (kh) {
          await st.put("eq:" + pid, {title: "", kh, at: Date.now()});
          await this.sweepSoon();
        } else await st.delete("eq:" + pid);
        return jres({ok: true, had: !!had, locked: !!kh});
      });
    }
    return jres({error: "not_found"}, 404);
  }

  async alarm() {                                    // 每天清一次过期的（读的时候本来就当作没有）
    const st = this.state.storage, now = Date.now();
    const all = await st.list({prefix: "eq:"});
    const dead = [...all].filter(([, v]) => !v || now - Number(v.at || 0) >= EQ_TTL_MS).map(([k]) => k);
    for (let i = 0; i < dead.length; i += 128) await st.delete(dead.slice(i, i + 128));
    if (all.size > dead.length) await st.setAlarm(now + EQ_SWEEP_MS);
  }
}

export class DiscordStore {
  constructor(state, env) {
    this.state = state;
    this.chain = Promise.resolve();
  }

  // ---- "cloudjobs" 实例（/最近对战）：云端机器人的那条 WebSocket + 在途任务。**只用内存**（PM 条件 3：不加存储），
  // 交互 token 不写 storage、不写日志。在途任务挂着 setTimeout，DO 不会在任务收尾前休眠；没有任务时可以休眠（连接由运行时保持）。
  async jobsRoute(req, p) {
    if (p === "/jobs/ws") {
      const pair = new WebSocketPair();
      const [client, server] = Object.values(pair);
      for (const old of this.state.getWebSockets()) {          // 只认一条连接：新的顶掉旧的
        try { old.close(4000, "replaced"); } catch (e) { /* 已经断了 */ }
      }
      this.state.acceptWebSocket(server);
      if (typeof this.state.setWebSocketAutoResponse === "function" && typeof WebSocketRequestResponsePair === "function")
        this.state.setWebSocketAutoResponse(new WebSocketRequestResponsePair('{"t":"ping"}', '{"t":"pong"}'));   // 心跳不唤醒 DO
      return new Response(null, {status: 101, webSocket: client});
    }
    if (p === "/jobs/push" && req.method === "POST") {
      const job = await req.json().catch(() => null);
      if (!job || !job.id || !job.token || !job.app) return jres({error: "bad"}, 400);
      const ws = this.state.getWebSockets()[0];
      if (!ws) return jres({error: "offline"}, 503);
      this.jobs = this.jobs || new Map();
      if (this.jobs.size >= JOBS_MAX) return jres({error: "busy"}, 429);
      try { ws.send(JSON.stringify(job)); } catch (e) { return jres({error: "offline"}, 503); }
      const timer = setTimeout(() => this.jobDone(job.id, "timeout"), JOB_TIMEOUT_MS);
      this.jobs.set(job.id, {app: job.app, token: job.token, lang: job.lang, timer, t0: Date.now()});
      return jres({ok: true});
    }
    if (p === "/jobs/note" && req.method === "POST") {        // 快速播报：素材到了的通知（只有服务器和局号），云端不在线就算了
      const n = await req.json().catch(() => null);
      if (!n || n.t !== "vr" || !SNOWFLAKE_RE.test(String(n.guild || "")) || !MATCH_ID_RE.test(String(n.match || ""))) return jres({error: "bad"}, 400);
      const socks = this.state.getWebSockets();
      const ws = socks[socks.length - 1];                        // 最新的那条（刚被顶掉的旧连接可能还在列表里）
      if (!ws) return jres({error: "offline"}, 503);
      try { ws.send(JSON.stringify({t: "vr", guild: String(n.guild), match: String(n.match)})); } catch (e) { return jres({error: "offline"}, 503); }
      return jres({ok: true});
    }
    return jres({error: "not_found"}, 404);
  }

  jobDone(id, fail) {
    const j = this.jobs && this.jobs.get(id);
    if (!j) return null;
    clearTimeout(j.timer);
    this.jobs.delete(id);
    return fail ? jobFail(j, fail) : null;
  }

  async webSocketMessage(ws, msg) {
    let m = null;
    try { m = JSON.parse(typeof msg === "string" ? msg : new TextDecoder().decode(msg)); } catch (e) { m = null; }
    if (!m || typeof m !== "object") return;
    if (m.t === "ping") { try { ws.send('{"t":"pong"}'); } catch (e) { /* 断了 */ } return; }
    if (m.t === "done" && typeof m.id === "string") this.jobDone(m.id, "");
    if (m.t === "ack" && typeof m.id === "string") this.jobAck(m.id, Number(m.ms));
  }

  // 云端说"还要 ms 毫秒"：兜底计时改成 ms 之后（不短于 JOB_TIMEOUT_MS，不晚于任务开始后 JOB_MAX_MS）
  jobAck(id, ms) {
    const j = this.jobs && this.jobs.get(id);
    if (!j || !Number.isFinite(ms)) return;
    const now = Date.now();
    const at = Math.min(now + Math.max(JOB_TIMEOUT_MS, ms), j.t0 + JOB_MAX_MS);
    clearTimeout(j.timer);
    j.timer = setTimeout(() => this.jobDone(id, "timeout"), Math.max(0, at - now));
  }

  async webSocketClose(ws) { await this.jobsLost(ws); }
  async webSocketError(ws) { await this.jobsLost(ws); }

  async jobsLost(ws) {
    try { ws.close(1011, "closed"); } catch (e) { /* 已经关了 */ }
    if (this.state.getWebSockets().some(w => w !== ws)) return;     // 被新连接顶掉的旧连接：手上的任务交给超时兜底（旧进程可能还会做完）
    // 断线：云端进程多半还活着、几秒内会重连，进行中的任务会在新连接上 ack / done（v2 任务最长 13 分钟）。
    // 所以不立刻判失败，给 JOB_RECONNECT_MS 的重连宽限；宽限内没有 ack / done → 按"断线"收尾（同样不晚于开始后 JOB_MAX_MS）。
    const now = Date.now();
    for (const [id, j] of (this.jobs || new Map())) {
      clearTimeout(j.timer);
      const at = Math.min(now + JOB_RECONNECT_MS, j.t0 + JOB_MAX_MS);
      j.timer = setTimeout(() => this.jobDone(id, "offline"), Math.max(0, at - now));
    }
  }

  // 同一个实例里串行执行（Durable Object 的输入门已经挡住了大部分交错；这里再明确排一次队，读-判断-写一定是一整段）
  serial(fn) {
    const run = this.chain.then(fn, fn);
    this.chain = run.catch(() => {});
    return run;
  }

  async fetch(req) {
    const url = new URL(req.url), p = url.pathname, st = this.state.storage;
    if (p.startsWith("/jobs/")) return this.jobsRoute(req, p);           // "cloudjobs" 实例：只用内存，不碰 storage
    const body = req.method === "POST" ? await req.json().catch(() => ({})) : null;
    if (p === "/app" && body) {                        // "apps" 实例：应用 id → 公钥
      if (!SNOWFLAKE_RE.test(String(body.id || "")) || !HEX64_RE.test(String(body.key || ""))) return jres({error: "bad"}, 400);
      await st.put("app:" + body.id, body.key);
      return jres({ok: true});
    }
    if (p === "/link") {                               // 2.2 flow："link:<key>" 实例：Link key → 服务器（永久）
      if (body) {
        if (!SNOWFLAKE_RE.test(String(body.guild_id || ""))) return jres({error: "bad"}, 400);
        await st.put("link", {guild_id: String(body.guild_id), guild_name: String(body.guild_name || "").slice(0, 100), used: Date.now(),
                              ...(SNOWFLAKE_RE.test(String(body.channel_id || "")) ? {channel_id: String(body.channel_id)} : {})});
        await st.setAlarm(Date.now() + LINK_IDLE_MS);
        return jres({ok: true});
      }
      const l = await st.get("link");
      if (!l) return jres({error: "unknown"}, 404);
      if (!l.used || Date.now() - l.used > 86400000) {   // 一天最多顺延一次（少写几次存储）
        l.used = Date.now();
        await st.put("link", l);
        await st.setAlarm(Date.now() + LINK_IDLE_MS);
      }
      return jres({guild_id: l.guild_id, guild_name: l.guild_name, channel_id: l.channel_id || ""});
    }
    if (p === "/hit" && body) {                        // 2.2 fix B2：限流计数（"rl:…" 实例，固定窗口）。peek = 只看不记
      // REVIEW-2 R3：检查和记数在同一个串行段里（serial），并发请求不会一起钻过最后一个名额。
      // R2：带 user + per_user → 同一个窗口里这个人最多占 per_user 次（服务器级额度不会被一两个人用完）。
      return this.serial(async () => {
        const limit = Math.max(1, Number(body.limit) || 1), ms = Math.max(1000, Number(body.ms) || 60000);
        const user = SNOWFLAKE_RE.test(String(body.user || "")) ? String(body.user) : "";
        const perUser = Math.max(0, Number(body.per_user) || 0);
        let w = await st.get("w");
        if (!w || Date.now() - w.t >= ms) w = {t: Date.now(), n: 0};
        const wait = Math.ceil((w.t + ms - Date.now()) / 1000);
        if (w.n >= limit) return jres({error: "rate_limited", retry_after: wait}, 429);
        if (user && perUser && ((w.u || {})[user] || 0) >= perUser) return jres({error: "rate_limited", per_user: true, retry_after: wait}, 429);
        if (body.peek) return jres({ok: true, n: w.n, t: w.t});
        w.n += 1;
        if (user && perUser) { w.u = w.u || {}; w.u[user] = (w.u[user] || 0) + 1; }
        await st.put("w", w);
        await st.setAlarm(w.t + ms);
        return jres({ok: true, n: w.n, t: w.t});
      });
    }
    if (p === "/unhit" && body) {                      // R3：linkLimits 后面的计数器满了 → 退回这里刚记的一次（只退同一个窗口）
      return this.serial(async () => {
        const w = await st.get("w");
        if (w && w.t === Number(body.t) && w.n > 0) {
          w.n -= 1;
          const user = String(body.user || "");
          if (user && w.u && w.u[user]) { w.u[user] -= 1; if (!w.u[user]) delete w.u[user]; }
          await st.put("w", w);
        }
        return jres({ok: true});
      });
    }
    if (p === "/chg") {                                // 2.2 fix B2："chg:<频道>" 实例：频道属于哪个服务器（缓存 1 天）
      if (body) {
        if (!SNOWFLAKE_RE.test(String(body.guild_id || ""))) return jres({error: "bad"}, 400);
        await st.put("chg", {guild_id: String(body.guild_id), ts: Date.now()});
        await st.setAlarm(Date.now() + (Number(body.ms) || 86400000));
        return jres({ok: true});
      }
      const c = await st.get("chg");
      return c && Date.now() - c.ts < 86400000 ? jres(c) : jres({error: "unknown"}, 404);
    }
    if (p === "/state") {                              // 2.2 flow："st:<state>" 实例：OAuth 回调结果，1 小时后清空
      if (body) return this.serial(async () => {
        // 先到先得：这个 state 在有效期里已经被用过（包括 poll 取走后留下的 used 记号）→ 409，不覆盖
        const old = (await st.get("state")) || (await st.get("used"));
        if (old && Date.now() - old.ts < STATE_TTL_MS) return jres({error: "used"}, 409);
        await st.put("state", {key: String(body.key || ""), guild_id: String(body.guild_id || ""), guild_name: String(body.guild_name || ""),
                               channel_id: SNOWFLAKE_RE.test(String(body.channel_id || "")) ? String(body.channel_id) : "", ts: Date.now()});
        await st.setAlarm(Date.now() + STATE_TTL_MS);
        return jres({ok: true});
      });
      const s = await st.get("state");
      return s && Date.now() - s.ts < STATE_TTL_MS ? jres(s) : jres({error: "unknown"}, 404);
    }
    if (p === "/gset" && body) {                       // 服务器设置（"gs:<服务器>" 实例，2027-01-01）：只改一个字段，读-改-写串行，几个命令不会互相覆盖
      return this.serial(async () => {
        const field = String(body.field || "");
        if (!GS_FIELD_RE.test(field)) return jres({error: "bad"}, 400);
        const all = (await st.get("gs")) || {};
        let dc = null;
        if (body.day_cap) {                              // 每天最多改几次（/代称）：计数另存在 "dc"（关掉 = 删字段，计数照留），和写值在同一个串行段里
          dc = (await st.get("dc")) || {};
          const day = utcDay(), cur = dc[field] && dc[field].day === day ? Number(dc[field].n) || 0 : 0;
          if (cur >= Number(body.day_cap)) return jres({error: "day_cap", n: cur}, 429);
          dc[field] = {day, n: cur + 1};
          if (body.value && typeof body.value === "object") body.value = Object.assign({}, body.value, {n_today: cur + 1, day});
        }
        if (body.value === null || body.value === undefined) delete all[field];
        else {
          let raw;
          try { raw = JSON.stringify(body.value); } catch (e) { return jres({error: "bad"}, 400); }
          if (raw.length > GS_VALUE_MAX) return jres({error: "too_big"}, 413);
          all[field] = body.value;
        }
        if (dc) await st.put("dc", dc);
        await st.put("gs", all);
        return jres({ok: true});
      });
    }
    if (p === "/gget") {                               // 服务器设置 + 今天用了几条 AI 语音（"q"：{day: UTC 日期, n}）
      const all = (await st.get("gs")) || {}, q = (await st.get("q")) || {};
      return jres({settings: all, used: q.day === utcDay() ? Number(q.n) || 0 : 0});
    }
    if (p === "/gquota" && body) {                     // 云端要写一条 AI 语音稿之前：关着 / 到了上限 → 不记；否则今天 +1。串行：并发两局不会都挤进最后一条
      return this.serial(async () => {
        const all = (await st.get("gs")) || {};
        const v = all.voice, c = all.voice_cap;
        if (v && v.on === false) return jres({ok: false, off: true});
        const cap = c && Number.isInteger(c.n) ? c.n : 0, day = utcDay();
        const q = (await st.get("q")) || {};
        const used = q.day === day ? Number(q.n) || 0 : 0, seen = q.day === day && Array.isArray(q.seen) ? q.seen : [];
        if (body.peek) return jres({ok: true, used, cap});                         // 只看开关，不记
        if (body.match && seen.includes(body.match)) return jres({ok: true, used, cap});   // 这一局记过了（快速通道 / 另一个语音频道）
        if (cap > 0 && used >= cap) return jres({ok: false, used, cap});
        await st.put("q", {day, n: used + 1, seen: body.match ? seen.concat([body.match]).slice(-GS_SEEN_MAX) : seen});
        return jres({ok: true, used: used + 1, cap});
      });
    }
    if (p === "/ulinks") {                             // 云端机器人："lk:<服务器>" 实例：{用户 id: 绑定记录}（永久，解绑即删）
      const all = (await st.get("links")) || {};
      if (!body) return jres({links: all});
      const user = String(body.user || "");
      if (!SNOWFLAKE_RE.test(user)) return jres({error: "bad"}, 400);
      if (body.op === "del") {
        const removed = user in all;
        delete all[user];
        await st.put("links", all);
        return jres({ok: true, removed});
      }
      const x = body.rec || {};
      if (!x.puuid) return jres({error: "bad"}, 400);
      if (Object.keys(all).length >= LINKS_MAX && !(user in all)) return jres({error: "full"}, 409);
      all[user] = {riot_id: String(x.riot_id || "").slice(0, 64), puuid: String(x.puuid).slice(0, 100), region: String(x.region || "").slice(0, 8),
                   via: x.via === "oauth" ? "oauth" : "manual", t: Number(x.t) || Date.now()};
      await st.put("links", all);
      return jres({ok: true});
    }
    if (p === "/lstate" && body) {                     // S7："ls:<state>" 实例：OAuth 绑定由谁（服务器 + 用户）发起，1 小时
      await st.put("lstate", {guild: String(body.guild || ""), user: String(body.user || ""), ts: Date.now()});
      await st.setAlarm(Date.now() + STATE_TTL_MS);
      return jres({ok: true});
    }
    if (p === "/ltake") {                              // S7：取出即删。串在本实例的队列里执行：并发的几次只有第一次拿得到
      const run = async () => {
        const x = await st.get("lstate");
        if (x) await st.deleteAll();
        return x && Date.now() - x.ts < STATE_TTL_MS ? jres({guild: x.guild, user: x.user}) : jres({error: "unknown"}, 404);
      };
      const res = (this.queue || Promise.resolve()).then(run, run);
      this.queue = res.catch(() => {});
      return res;
    }
    if (p === "/ovk" && body) {                        // 建议 4（"apps" 实例）：要不要用官方 token 问公钥。两次之间至少 5 秒，失败后 60 秒不问
      const g = (await st.get("ovk")) || {next: 0};
      if (body.fail) { await st.put("ovk", {next: Math.max(g.next, Date.now() + 60000)}); return jres({ok: true}); }
      if (Date.now() < g.next) return jres({error: "wait"}, 429);
      await st.put("ovk", {next: Date.now() + 5000});
      return jres({ok: true});
    }
    if (p === "/cool") {                               // S2："riotcool" 实例：Riot 429 之后中转一起等到 until（epoch 毫秒）
      if (body) {
        const cur = (await st.get("cool")) || 0;
        await st.put("cool", Math.max(cur, Number(body.until) || 0));
        return jres({ok: true});
      }
      return jres({until: (await st.get("cool")) || 0});
    }
    if (p === "/pend") {                               // 云端机器人："lp:<服务器>:<用户>" 实例：手动绑定待确认（10 分钟）
      if (body) {
        await st.put("pend", {rec: body.rec || {}, ts: Date.now(), ms: Number(body.ms) || LINK_PENDING_MS});
        await st.setAlarm(Date.now() + (Number(body.ms) || LINK_PENDING_MS));
        return jres({ok: true});
      }
      const x = await st.get("pend");
      return x && Date.now() - x.ts < x.ms ? jres({rec: x.rec}) : jres({error: "unknown"}, 404);
    }
    let m = p.match(/^\/app\/(\d{15,21})$/);
    if (m) {
      const k = await st.get("app:" + m[1]);
      return k ? jres({key: k}) : jres({error: "unknown"}, 404);
    }
    const putImg = async (slot, b64) => {
      let bytes, n = 0;
      try { bytes = b64Bytes(b64); } catch (e) { bytes = new Uint8Array(0); }
      for (let off = 0; off < bytes.length; off += IMG_CHUNK, n++) await st.put(`img:${slot}:${n}`, bytes.slice(off, off + IMG_CHUNK));
      return n;
    };
    if (p === "/put" && body) {
      const players = Array.isArray(body.players) ? body.players : [];
      const meta = {labels: body.labels || {}, players: [], imgs: {}, board: String(body.board || ""), ach: String(body.ach || ""),
                    extra: String(body.extra || ""), mtext: String(body.mtext || ""), app: String(body.app || ""),
                    guild: String(body.guild || "")};     // 2.2 flow：官方机器人（Link）发的 → 服务器 id；自带机器人 → ""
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
      if (body.trend && typeof body.trend === "object" && Array.isArray(body.trend.lines)) {     // 走势图层：像素切块存，说明进 meta
        const tr = body.trend;
        const putBlob = async (name, b64) => {
          let bytes, n = 0;
          try { bytes = b64Bytes(b64); } catch (e) { bytes = new Uint8Array(0); }
          for (let off = 0; off < bytes.length; off += IMG_CHUNK, n++) await st.put(`tr:${name}:${n}`, bytes.slice(off, off + IMG_CHUNK));
          return n;
        };
        const t2 = {w: tr.w, h: tr.h, geo: tr.geo, options: tr.options, labels: tr.labels, n: {base: await putBlob("base", tr.base)}, key: [], lines: []};
        for (const [i, kb] of (tr.key || []).entries()) { t2.n["k" + i] = await putBlob("k" + i, kb.d); t2.key.push({cls: kb.cls, w: kb.w, h: kb.h}); }
        for (const [i, ln] of tr.lines.entries()) {
          t2.n["l" + i] = await putBlob("l" + i, ln.d);
          t2.n["g" + i] = await putBlob("g" + i, ln.ld);
          const {d: _d, ld: _ld, ...rest} = ln;
          t2.lines.push(rest);
        }
        meta.trend = t2;
      }
      const achBy = achByOf(body.ach_by);              // 每人版"成就"单独一个键（meta 单值上限 128 KiB）
      meta.achn = Object.keys(achBy).length;
      if (meta.achn) await st.put("achby", achBy);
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
    if (p === "/players" && body) {                    // 主消息之后补每人的图：只补已有的玩家，名字 / 文字不动
      const meta = await st.get("meta");
      if (!meta) return jres({error: "expired"}, 404);
      if (!meta.msg || meta.msg.channel !== String(body.channel || "") || meta.msg.id !== String(body.id || "")) return jres({error: "mismatch"}, 403);
      const list = Array.isArray(body.players) ? body.players : [];
      for (let i = 0; i < list.length && i < meta.players.length; i++) {
        const pl = list[i] || {}, cur = meta.players[i];
        const drop = async (slot, from, to) => { for (let n = from; n < to; n++) await st.delete(`img:${slot}:${n}`); };
        if (typeof pl.png === "string" && pl.png) {
          const n = await putImg(String(i), pl.png);
          await drop(String(i), n, cur.img || 0);
          cur.img = n;
        }
        const pages = (Array.isArray(pl.pages) ? pl.pages : []).slice(0, PAGES_MAX);
        if (pages.length) {
          const pg = [];
          for (const [j, b64] of pages.entries()) {
            const n = await putImg(`${i}p${j + 1}`, b64);
            await drop(`${i}p${j + 1}`, n, (cur.pg || [])[j] || 0);
            pg.push(n);
          }
          for (let j = pages.length; j < (cur.pg || []).length; j++) await drop(`${i}p${j + 1}`, 0, cur.pg[j] || 0);
          cur.pg = pg;
        }
        if (typeof pl.reply === "string" && pl.reply && pl.reply.length <= REPLY_MAX) {
          await st.put(`reply:${i}`, pl.reply);
          cur.reply = 1;
        }
      }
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
    if (p === "/ucache") {                             // 2.3.1 自动更新："upd" 实例：最新版本信息的缓存 {t, data}
      if (body && body.fail) {                         // 问 GitHub 失败：记下时间和原因代码（其他 isolate 也先别去问），旧数据留着
        await st.put("f", Number(body.fail) || Date.now());
        await st.put("fw", String(body.why || "").replace(/[^a-z0-9_:,]/g, "").slice(0, 120));
        return jres({ok: true});
      }
      if (body) {
        if (!body.data || !UPDATE_VER_RE.test(String(body.data.version || ""))) return jres({error: "bad"}, 400);
        await st.put("u", {t: Number(body.t) || Date.now(), data: body.data});
        return jres({ok: true});
      }
      const u = await st.get("u"), f = await st.get("f"), fw = await st.get("fw");
      return (u || f) ? jres({...(u || {}), failT: f || 0, why: fw || ""}) : jres({error: "unknown"}, 404);
    }
    if (p === "/drop") { await st.deleteAll(); return jres({ok: true}); }
    if (p === "/stdone") {                             // "st:" 实例被 poll 取走：删掉 key，留一个 used 记号到原有效期结束（同一个码不能再用）
      const s0 = await st.get("state");
      await st.delete("state");
      if (s0) await st.put("used", {ts: s0.ts});
      return jres({ok: true});
    }
    if (p === "/vput" && body) {                        // 方案甲（vr:服务器:对局）：先写为准；取走以后也不再收
      if (await st.get("vr") || await st.get("taken")) return jres({error: "exists"}, 409);
      const vr = body.vr ? voiceReportOf(body.vr) : null, vr2 = body.vr2 ? voiceReportOf(body.vr2) : null;
      if ((vr && vr.v !== 1) || (vr2 && vr2.v !== 2) || (!vr && !vr2)) return jres({error: "bad"}, 400);
      await st.put("vr", vr2 ? {vr, vr2, t: Date.now()} : {vr, t: Date.now()});
      await st.setAlarm(Date.now() + VR_TTL_MS);
      return jres({ok: true});
    }
    if (p === "/vtake") {                              // 读一次即删（留一个 taken 记号到过期，之后的写入丢弃）
      const x = await st.get("vr");
      if (!x) return jres({error: "unknown"}, 404);
      await st.delete("vr");
      await st.put("taken", 1);
      if (Date.now() - Number(x.t || 0) > VR_TTL_MS) return jres({error: "expired"}, 404);   // 闹钟还没来得及清
      return jres({ok: true, vr: x.vr || null, vr2: x.vr2 || null, t: Number(x.t || 0)});
    }
    if (p === "/claimed") {                            // S4（dg:服务器:对局）：只看有没有认领过（200 / 404），不认领
      return (await st.get("claimed")) ? jres({ok: true}) : jres({error: "unknown"}, 404);
    }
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
    if (p === "/achby") return jres({by: (await st.get("achby")) || {}});
    m = p.match(/^\/reply\/(\d{1,2})$/);
    if (m) {
      const s = await st.get(`reply:${Number(m[1])}`);
      return s ? new Response(s, {headers: {"content-type": "application/json"}}) : new Response("not found", {status: 404});
    }
    m = p.match(new RegExp("^/img/" + IMG_SLOT + "$"));
    if (m && TREND_SLOT_RE.test(m[1])) {                // 走势重画图：现算（同一组选择由外层的边缘缓存兜住）
      const meta = await st.get("meta");
      if (!meta || !meta.trend) return new Response("not found", {status: 404});
      const tr = meta.trend;
      const blob = async name => {
        const parts = [];
        for (let n = 0; n < (tr.n[name] || 0); n++) parts.push(await st.get(`tr:${name}:${n}`));
        const out = new Uint8Array(parts.reduce((a, b) => a + (b ? b.length : 0), 0));
        let off = 0;
        for (const b of parts) if (b) { out.set(b, off); off += b.length; }
        return out;
      };
      try {
        return new Response(await composeTrend(tr, blob, nameMask(m[1]) & ((1 << tr.lines.length) - 1)), {headers: {"content-type": "image/png"}});
      } catch (e) { return new Response("draw failed", {status: 500}); }
    }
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
