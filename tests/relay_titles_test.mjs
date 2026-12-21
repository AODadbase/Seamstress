// relay/src/index.js 的"离线称号"一段在 node 里跑：/titles/put、/titles/get、/cloud/titles、/cloud/titles/clear。
// 假 Durable Object（TitleStore / DiscordStore 真类 + 内存存储 + 手动触发 alarm）。给 tests/test_relay_titles.py 用。
// 用法（仓库根目录）：node tests/relay_titles_test.mjs [index.js 路径] [随机种子] [畸形输入条数]。输出 {"pass":[…], "fail":[[名字, 原因]…], "stats":{…}}。
import {createHash} from "node:crypto";
import {fileURLToPath, pathToFileURL} from "node:url";
import path from "node:path";

const SRC = process.argv[2] || path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "relay", "src", "index.js");
const SEED = Number(process.argv[3] || 20261221);
const FUZZ_N = Number(process.argv[4] || 12000);
const mod = await import(pathToFileURL(path.resolve(SRC)).href);
const worker = mod.default, {DiscordStore, TitleStore, EQ_TTL_MS} = mod;
const ORIGIN = "https://relay.example.workers.dev";
const OFF_APP = "500000000000000001", OFF_TOKEN = "o".repeat(30) + ".off.tok", OFF_SECRET = "s3cret-s3cret";
const SECRET = "cloud-secret-123", RIOT_KEY = "RGAPI-test";

let now = 1700000000000;
Date.now = () => now;
const sha = s => createHash("sha256").update(s).digest("hex");
const pidOf = puuid => sha("seamstress-pid:" + puuid).slice(0, 16);
let seed = SEED >>> 0;
const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
const key = () => Array.from({length: 64}, () => "0123456789abcdef"[Math.floor(rnd() * 16)]).join("");

function makeNs(Cls) {
  const objs = new Map();
  const ns = {
    objs, calls: 0,
    idFromName: n => n,
    get(id) {
      if (!objs.has(id)) {
        const data = new Map();
        const state = {alarm: null, data, storage: {
          async get(k) {
            if (Array.isArray(k)) { const m = new Map(); for (const x of k) if (data.has(x)) m.set(x, structuredClone(data.get(x))); return m; }
            return data.has(k) ? structuredClone(data.get(k)) : undefined;
          },
          async put(k, v) { data.set(k, structuredClone(v)); },
          async delete(k) { if (Array.isArray(k)) { let n = 0; for (const x of k) n += data.delete(x) ? 1 : 0; return n; } return data.delete(k); },
          async deleteAll() { data.clear(); },
          async list({prefix = ""} = {}) { return new Map([...data].filter(([k]) => k.startsWith(prefix)).sort().map(([k, v]) => [k, structuredClone(v)])); },
          async setAlarm(t) { state.alarm = t; },
          async getAlarm() { return state.alarm; },
        }};
        objs.set(id, {state, obj: new Cls(state, {})});
      }
      const o = objs.get(id);
      return {fetch: req => { ns.calls += 1; return o.obj.fetch(req); }};
    },
  };
  return ns;
}
async function runAlarms(env) {                     // 到点的 alarm 全部触发
  for (const [, o] of env.TITLES.objs) if (o.state.alarm !== null && o.state.alarm <= now) { o.state.alarm = null; await o.obj.alarm(); }
}

let calls = [];
function reset() { calls = []; }
globalThis.fetch = async (url) => { calls.push(String(url)); throw new Error("unexpected fetch " + url); };   // 这一段不该访问任何外部服务

const ENV = (extra = {}) => Object.assign({DISCORD: makeNs(DiscordStore), TITLES: makeNs(TitleStore), OFFICIAL_BOT_TOKEN: OFF_TOKEN, OFFICIAL_APP_ID: OFF_APP,
                                           OFFICIAL_CLIENT_SECRET: OFF_SECRET, RIOT_API_KEY: RIOT_KEY, CLOUD_SECRET: SECRET}, extra);
let ipN = 0;
const post = (env, p, body, {ip = "1.2.3.4", raw = null, ctype = "application/json"} = {}) =>
  worker.fetch(new Request(ORIGIN + p, {method: "POST", body: raw !== null ? raw : JSON.stringify(body),
    headers: {"content-type": ctype, "CF-Connecting-IP": ip}}), env);
const freshIp = () => "10.0." + (++ipN >> 8 & 255) + "." + (ipN & 255);
const put = (env, pid, k, title, ip) => post(env, "/titles/put", {pid, key: k, title}, {ip: ip || freshIp()});
const getT = async (env, pids, ip) => { const r = await post(env, "/titles/get", {pids}, {ip: ip || freshIp()}); return [r.status, await r.json()]; };
const cloud = (env, pids, auth = "Bearer " + SECRET) =>
  worker.fetch(new Request(ORIGIN + "/cloud/titles?pids=" + pids.join(","), {headers: auth ? {Authorization: auth} : {}}), env);

const recs = env => { const o = env.TITLES.objs.get("titles"); return o ? o.state.data : new Map(); };
const pass = [], fail = [], stats = {};
async function t(name, fn) {
  reset();
  try { await fn(); pass.push(name); } catch (e) { fail.push([name, String(e && e.stack || e)]); }
}
function ok(c, m) { if (!c) throw new Error(m || "assert"); }

const P1 = pidOf("puuid-sona"), P2 = pidOf("puuid-faker"), P3 = "0123456789abcdef";

await t("put_then_get_roundtrip", async () => {
  const env = ENV(), k = key();
  let r = await put(env, P1, k, "hf_spike");
  ok(r.status === 200, "put " + r.status);
  const [s, j] = await getT(env, [P1, P2]);
  ok(s === 200 && j.titles[P1] === "hf_spike" && !(P2 in j.titles), JSON.stringify(j));
});

await t("first_writer_locks_the_pid", async () => {
  const env = ENV(), k1 = key(), k2 = key();
  ok((await put(env, P1, k1, "hf_a")).status === 200);
  const r = await put(env, P1, k2, "hf_b");
  ok(r.status === 403 && (await r.json()).error === "pid_claimed", "status " + r.status);
  const [, j] = await getT(env, [P1]);
  ok(j.titles[P1] === "hf_a", JSON.stringify(j));
  ok((await put(env, P1, k1, "hf_c")).status === 200, "owner can change");
  ok((await getT(env, [P1]))[1].titles[P1] === "hf_c");
});

await t("clear_keeps_the_lock_and_hides_the_title", async () => {
  const env = ENV(), k1 = key(), k2 = key();
  await put(env, P1, k1, "hf_a");
  ok((await put(env, P1, k1, "")).status === 200);
  ok(!(P1 in (await getT(env, [P1]))[1].titles), "cleared");
  ok((await put(env, P1, k2, "hf_x")).status === 403, "lock survives the clear");
});

await t("records_expire_after_90_days_without_renewal", async () => {
  const env = ENV(), k1 = key(), k2 = key();
  await put(env, P1, k1, "hf_a");
  now += EQ_TTL_MS - 1000;
  ok((await getT(env, [P1]))[1].titles[P1] === "hf_a", "still there");
  ok((await put(env, P1, k1, "hf_a")).status === 200, "renew");
  now += EQ_TTL_MS - 1000;
  ok((await getT(env, [P1]))[1].titles[P1] === "hf_a", "renewed");
  now += 2000;
  ok(!(P1 in (await getT(env, [P1]))[1].titles), "expired on read");
  await runAlarms(env);
  ok(!recs(env).has("eq:" + P1), "daily sweep removed the expired record");
  ok((await put(env, P1, k2, "hf_b")).status === 200, "new key can claim after expiry");
});

await t("expired_lock_can_be_taken_before_alarm_runs", async () => {
  const env = ENV(), k1 = key(), k2 = key();
  await put(env, P1, k1, "hf_a");
  now += EQ_TTL_MS + 5;
  ok((await put(env, P1, k2, "hf_b")).status === 200);
  ok((await put(env, P1, k1, "hf_a")).status === 403, "old key locked out");
});

await t("storage_holds_no_raw_key_or_puuid", async () => {
  const env = ENV(), k1 = key();
  await put(env, P1, k1, "hf_a");
  const dump = JSON.stringify([...env.DISCORD.objs, ...env.TITLES.objs].map(([n, o]) => [n, [...o.state.data]]));
  ok(!dump.includes(k1), "raw key stored");
  ok(!dump.includes("puuid-sona"), "puuid stored");
  ok(dump.includes(sha("seamstress-eq:" + k1)), "key hash stored");
});

await t("bad_inputs_are_rejected", async () => {
  const env = ENV(), k = key();
  const cases = [
    {pid: "XYZ", key: k, title: "hf_a"}, {pid: P1, key: "short", title: "hf_a"}, {pid: P1, key: k, title: "evil"},
    {pid: P1, key: k, title: "hf_" + "a".repeat(30)}, {pid: P1, key: k.toUpperCase(), title: "hf_a"}, {pid: P1 + "0", key: k, title: "hf_a"},
  ];
  for (const c of cases) { const r = await put(env, c.pid, c.key, c.title); ok(r.status === 400, JSON.stringify(c) + " → " + r.status); }
  ok((await post(env, "/titles/put", null, {raw: "not json"})).status === 400);
  ok((await post(env, "/titles/put", null, {raw: "[1,2]"})).status === 400);
  ok((await post(env, "/titles/put", null, {raw: JSON.stringify({pid: P1, key: k, title: "hf_a", pad: "x".repeat(3000)})})).status === 400, "too big");
  ok((await post(env, "/titles/put", {pid: P1, key: k, title: "hf_a"}, {ctype: "text/plain"})).status === 400, "content type");
  ok((await post(env, "/titles/put", {pid: P1, key: k, title: "hf_a"}, {ctype: "application/jsonx"})).status === 400, "jsonx");
  ok((await post(env, "/titles/put", {pid: P1, key: k, title: "hf_a"}, {ctype: "application/json; charset=utf-8"})).status === 200, "charset ok");
  ok((await post(env, "/titles/put", {pid: P1, key: k, title: "hf_a"}, {ctype: "APPLICATION/JSON"})).status === 200, "case-insensitive");
  ok((await post(env, "/titles/put", {pid: P1, key: k, title: "hf_a"}, {ctype: "text/plain; application/json"})).status === 400, "anchored");
  ok((await post(env, "/titles/put", {pid: P1, key: k, title: "hf_a"}, {ctype: "application/json ; charset=utf-8"})).status === 200, "space before ;");
  for (const body of [{pid: P1, key: {toString: 1}, title: "hf_a"}, {pid: {toString: 1}, key: k}, {pid: P1, key: k, title: {toString: 1}},
                      {pid: [P1], key: k}, {pid: P1, key: [k]}, {pid: P1, key: k, title: 5}]) {
    const r = await post(env, "/titles/put", body);
    ok(r.status === 400, "non-string field → " + r.status + " " + JSON.stringify(body));
  }
  ok((await post(env, "/titles/get", {pids: [{toString: 1}]})).status === 400 && (await post(env, "/titles/get", {pids: [[P1]]})).status === 400, "non-string pids");
  ok((await post(env, "/titles/put", null, {raw: JSON.stringify({pid: P1, key: k, title: "hf_a", pad: "汉".repeat(700)})})).status === 400, "bytes, not chars");
  ok((await getT(env, []))[0] === 400);
  ok((await getT(env, Array.from({length: 11}, (_, i) => i.toString(16).padStart(16, "0"))))[0] === 400, "max 10");
  ok((await getT(env, ["nothex!!nothex!!"]))[0] === 400);
  const g = await worker.fetch(new Request(ORIGIN + "/titles/get"), env);
  ok(g.status === 404, "GET not allowed");
});

await t("put_rate_limits_per_pid_and_per_ip", async () => {
  const env = ENV(), k = key();
  for (let i = 0; i < 20; i++) ok((await put(env, P1, k, "hf_a")).status === 200, "put " + i);
  ok((await put(env, P1, k, "hf_a")).status === 429, "21st put for the pid");
  now += 3600 * 1000;
  ok((await put(env, P1, k, "hf_a")).status === 200, "window resets");
  const env2 = ENV();
  let last = 0;
  for (let i = 0; i < 61; i++) last = (await put(env2, i.toString(16).padStart(16, "0"), key(), "hf_a", "9.9.9.9")).status;
  ok(last === 429, "61st put from one ip → " + last);
});

await t("s1_wrong_keys_cannot_burn_the_owners_write_budget", async () => {
  const env = ENV(), k = key();
  ok((await put(env, P1, k, "hf_a")).status === 200);
  for (let i = 0; i < 40; i++) {                    // 攻击者换 IP、换钥匙乱写（同一把错钥匙也写满）
    const r = await put(env, P1, i < 20 ? key() : "f".repeat(64), "hf_x");
    ok(r.status === 403 || r.status === 429, "attacker " + r.status);
  }
  for (let i = 0; i < 5; i++) ok((await put(env, P1, k, "hf_b")).status === 200, "owner still writes " + i);
  ok((await getT(env, [P1]))[1].titles[P1] === "hf_b");
});

const doCalls = env => env.DISCORD.calls + env.TITLES.calls;

await t("g1_each_request_costs_two_do_calls_and_a_blocked_ip_one", async () => {
  const env = ENV();
  let c0 = doCalls(env);
  ok((await put(env, P1, key(), "hf_a", "7.7.7.7")).status === 200);
  ok(doCalls(env) - c0 === 2, "put = ip counter + store: " + (doCalls(env) - c0));
  c0 = doCalls(env);
  await getT(env, [P1, P2], "7.7.7.8");
  ok(doCalls(env) - c0 === 2, "get = ip counter + store: " + (doCalls(env) - c0));
  for (let i = 0; i < 59; i++) await put(env, i.toString(16).padStart(16, "0"), key(), "hf_a", "7.7.7.7");
  const inst = env.DISCORD.objs.size, tb = recs(env).size;
  c0 = doCalls(env);
  for (let i = 0; i < 100; i++) ok((await put(env, (1000 + i).toString(16).padStart(16, "0"), key(), "hf_a", "7.7.7.7")).status === 429);
  ok(doCalls(env) - c0 === 100, "blocked = 1 DO call each: " + (doCalls(env) - c0));
  ok(env.DISCORD.objs.size === inst && recs(env).size === tb, "nothing new created");
});

await t("put_and_get_ip_budgets_are_separate", async () => {
  const env = ENV();
  for (let i = 0; i < 60; i++) await put(env, i.toString(16).padStart(16, "0"), key(), "hf_a", "5.5.5.5");
  ok((await put(env, P1, key(), "hf_a", "5.5.5.5")).status === 429, "writes spent");
  ok((await getT(env, [P1], "5.5.5.5"))[0] === 200, "reads unaffected");
  for (let i = 0; i < 6; i++) await getT(env, [P1], "5.5.5.6");
  ok((await getT(env, [P1], "5.5.5.6"))[0] === 429, "7th read in a minute");
  ok((await put(env, P2, key(), "hf_a", "5.5.5.6")).status === 200, "writes unaffected by reads");
});

await t("g1_ip_counter_is_never_refunded", async () => {
  const env = ENV(), k = key();
  const st = [];
  for (let i = 0; i < 80; i++) st.push((await put(env, P1, k, "hf_a", "6.6.6.6")).status);
  ok(st.slice(0, 20).every(x => x === 200) && st.slice(20, 60).every(x => x === 429) && st.slice(60).every(x => x === 429), st.join(","));
  ok((await put(env, P2, key(), "hf_a", "6.6.6.6")).status === 429, "the ip budget is spent even though the pid limit blocked first");
});

await t("ns1_new_record_cap_counts_only_new_records", async () => {
  const env = ENV(), owner = key();
  ok((await put(env, P1, owner, "hf_a")).status === 200);
  for (let i = 0; i < 3000; i++) ok((await put(env, P1, key(), "hf_x")).status === 403, "wrong key " + i);   // 3,000 次错钥匙
  ok((await put(env, P1, owner, "hf_b")).status === 200, "owner renews after the flood");
  let n = 1, last = 0;
  for (let i = 0; i < 400 && last !== 429; i++) { last = (await put(env, (5000 + i).toString(16).padStart(16, "0"), key(), "hf_a")).status; if (last === 200) n++; }
  ok(n === 300 && last === 429, "new records per hour: " + n + " then " + last);
  ok((await put(env, P1, owner, "hf_c")).status === 200, "owners keep renewing while new records are capped");
  now += 3600 * 1000;
  ok((await put(env, "ffffffffffffff00", key(), "hf_a")).status === 200, "next hour");
});

await t("ipv6_is_counted_per_64", async () => {
  const B = mod.ipBucketForTest;
  ok(B("2001:db8:1:2:aaaa::1") === B("2001:0db8:0001:0002:ffff:ffff:ffff:ffff"), "same /64");
  ok(B("2001:db8:1:2::") === B("2001:db8:1:2:0:0:0:9"), "compressed");
  ok(B("2001:db8:1:3::1") !== B("2001:db8:1:2::1"), "other /64");
  ok(B("::1") === "0:0:0:0::/64" && B("1.2.3.4") === "1.2.3.4" && B("") === "unknown" && B(null) === "unknown", [B("::1"), B("")].join());
  ok(B("2001:db8::1:2:3:4:5") === "2001:db8:0:1::/64", "'::' inside the first 64 bits: " + B("2001:db8::1:2:3:4:5"));
  ok(B("::ffff:1.2.3.4") === "1.2.3.4" && B("0:0:0:0:0:ffff:5.6.7.8") === "5.6.7.8", "ipv4-mapped: " + B("::ffff:1.2.3.4"));
  ok(B("fe80::1%eth0") === B("fe80::2"), "zone dropped");
  const env = ENV();
  let last = 0;
  for (let i = 0; i < 61; i++) last = (await put(env, i.toString(16).padStart(16, "0"), key(), "hf_a", "2001:db8:9:9:" + i.toString(16) + "::1")).status;
  ok(last === 429, "61st write from one /64 → " + last);
});

await t("get_rate_limit_per_ip", async () => {
  const env = ENV();
  let s = 0;
  const got = [];
  for (let i = 0; i < 7; i++) got.push((await getT(env, [P1], "8.8.8.8"))[0]);
  ok(got.slice(0, 6).every(x => x === 200) && got[6] === 429, "6 per minute: " + got.join(","));
  now += 61 * 1000;
  ok((await getT(env, [P1], "8.8.8.8"))[0] === 200, "next minute");
  ok((await getT(env, [P1], "8.8.4.4"))[0] === 200, "other ip fine");
});

await t("cloud_titles_requires_the_shared_secret", async () => {
  const env = ENV(), k = key();
  await put(env, P1, k, "hf_a");
  ok((await cloud(env, [P1], "")).status === 403);
  ok((await cloud(env, [P1], "Bearer nope")).status === 403);
  const r = await cloud(env, [P1, P2]);
  const j = await r.json();
  ok(r.status === 200 && j.titles[P1] === "hf_a" && Object.keys(j.titles).length === 1, JSON.stringify(j));
  ok((await cloud(env, ["bad"])).status === 400);
  ok((await cloud(ENV({CLOUD_SECRET: ""}), [P1])).status === 501);
});

await t("not_enabled_without_store", async () => {
  ok((await post(ENV({DISCORD: undefined}), "/titles/get", {pids: [P1]})).status === 501);
  ok((await post(ENV({TITLES: undefined}), "/titles/put", {pid: P1, key: key(), title: "hf_a"})).status === 501);
});

const clear = (env, pid, auth = "Bearer " + SECRET) => worker.fetch(new Request(ORIGIN + "/cloud/titles/clear",
  {method: "POST", body: JSON.stringify({pid}), headers: Object.assign({"content-type": "application/json"}, auth ? {Authorization: auth} : {})}), env);

await t("admin_clear_frees_a_claimed_pid", async () => {
  const env = ENV(), squat = key(), mine = key();
  await put(env, P1, squat, "hf_fake");
  ok((await put(env, P1, mine, "hf_real")).status === 403);
  ok((await clear(env, P1, "")).status === 403, "needs secret");
  ok((await clear(env, P1, "Bearer x")).status === 403, "wrong secret");
  ok((await clear(env, "zz")).status === 400);
  const r = await clear(env, P1);
  ok(r.status === 200 && (await r.json()).had === true);
  ok((await (await clear(env, P2)).json()).had === false, "nothing to clear");
  await put(env, P2, key(), "hf_q");
  now += EQ_TTL_MS + 1;
  ok((await (await clear(env, P2)).json()).had === false, "an expired record does not count as had");
  ok(!(P1 in (await getT(env, [P1]))[1].titles));
  ok((await put(env, P1, mine, "hf_real")).status === 200, "owner takes it after the clear");
  ok((await put(env, P1, squat, "hf_fake")).status === 403, "squatter locked out");
  ok((await clear(ENV({CLOUD_SECRET: ""}), P1)).status === 501);
});

await t("g3_admin_clear_with_owner_key_hash_locks_it_to_the_owner", async () => {
  const env = ENV(), squat = key(), mine = key();
  for (let i = 0; i < 20; i++) await put(env, P1, squat, "hf_fake");      // 抢占者先把这个 pid 本小时的写入额度用完
  const r = await worker.fetch(new Request(ORIGIN + "/cloud/titles/clear", {method: "POST", body: JSON.stringify({pid: P1, kh: sha("seamstress-eq:" + mine)}),
    headers: {"content-type": "application/json", Authorization: "Bearer " + SECRET}}), env);
  ok(r.status === 200 && (await r.json()).locked === true);
  ok((await put(env, P1, squat, "hf_fake")).status === 403, "squatter cannot re-take it after the clear");
  ok((await put(env, P1, key(), "hf_fake")).status === 403, "nor with a fresh key");
  ok((await put(env, P1, mine, "hf_real")).status === 200, "owner writes right away (squatter's budget was reset)");
  for (const kh of ["nothex", 0, false, null, "", "a".repeat(63)]) {
    const bad = await worker.fetch(new Request(ORIGIN + "/cloud/titles/clear", {method: "POST", body: JSON.stringify({pid: P1, kh}),
      headers: {"content-type": "application/json", Authorization: "Bearer " + SECRET}}), env);
    ok(bad.status === 400, "kh " + JSON.stringify(kh) + " → " + bad.status);
  }
  ok((await put(env, P1, mine, "hf_real")).status === 200, "bad clears changed nothing");
  for (const kh of [{toString: 1}, [sha("x")]]) {
    const bad = await worker.fetch(new Request(ORIGIN + "/cloud/titles/clear", {method: "POST", body: JSON.stringify({pid: P1, kh}),
      headers: {"content-type": "application/json", Authorization: "Bearer " + SECRET}}), env);
    ok(bad.status === 400, "non-string kh");
  }
  const up = await worker.fetch(new Request(ORIGIN + "/cloud/titles/clear", {method: "POST", body: JSON.stringify({pid: P1, kh: sha("seamstress-eq:" + mine).toUpperCase()}),
    headers: {"content-type": "application/json", Authorization: "Bearer " + SECRET}}), env);
  ok(up.status === 200 && (await put(env, P1, mine, "hf_real")).status === 200, "upper-case kh accepted and normalised");
});

await t("store_is_not_reachable_from_outside", async () => {
  const env = ENV();
  for (const pth of ["/put", "/get", "/clear", "/titles", "/titles/clear", "/cloud/titles/put"]) {
    const r = await post(env, pth, {pid: P1, key: key(), kh: sha("x"), title: "hf_a"});
    ok(r.status === 404 || r.status === 426 || r.status === 403, pth + " → " + r.status);
  }
  ok(recs(env).size === 0, "nothing written");
});

await t("sweep_keeps_live_records_and_reschedules", async () => {
  const env = ENV(), k1 = key(), k2 = key();
  await put(env, P1, k1, "hf_a");
  now += 60 * 24 * 3600 * 1000;
  await put(env, P2, k2, "hf_b");
  now += 40 * 24 * 3600 * 1000;                     // P1 91 天、P2 40 天
  await runAlarms(env);
  ok(!recs(env).has("eq:" + P1) && recs(env).has("eq:" + P2), "only the old one swept");
  ok(env.TITLES.objs.get("titles").state.alarm > now, "rescheduled while records remain");
  now += 60 * 24 * 3600 * 1000;
  await runAlarms(env);
  ok(recs(env).size === 0 && env.TITLES.objs.get("titles").state.alarm === null, "empty store, no alarm");
  await put(env, P1, k1, "hf_c");
  ok(env.TITLES.objs.get("titles").state.alarm !== null, "alarm re-armed on write");
});

await t("clock_two_years_ahead", async () => {
  const env = ENV(), k = key();
  await put(env, P1, k, "hf_a");
  now += 2 * 365 * 24 * 3600 * 1000;
  ok(!(P1 in (await getT(env, [P1]))[1].titles), "two years later: gone");
  ok((await put(env, P1, key(), "hf_b")).status === 200, "stale lock does not block");
});

await t("concurrent_first_writes_only_one_wins", async () => {
  const env = ENV();
  const ks = Array.from({length: 12}, key);
  const rs = await Promise.all(ks.map(k => put(env, P3, k, "hf_a")));
  const okN = rs.filter(r => r.status === 200).length;
  ok(okN === 1, "winners " + okN + " statuses " + rs.map(r => r.status).join(","));
  const kh = recs(env).get("eq:" + P3).kh;
  const winner = ks[rs.findIndex(r => r.status === 200)];
  ok(kh === sha("seamstress-eq:" + winner), "lock = the winner's key");
});

// ---- L4：同一 pid、两把钥匙并发 1,000 次（直接打存储，绕开限流）：只能一把赢，存储里只有一条
await t("l4_two_keys_1000_concurrent_puts_one_winner", async () => {
  const env = ENV(), ka = key(), kb = key();
  const stub = env.TITLES.get("titles");
  const [ha, hb] = [sha("seamstress-eq:" + ka), sha("seamstress-eq:" + kb)];
  const khs = Array.from({length: 1000}, () => rnd() < .5 ? ha : hb);
  const reqs = khs.map((kh, i) => stub.fetch(new Request("https://titles/put", {method: "POST",
    body: JSON.stringify({pid: P3, kh, title: "hf_t" + (i % 7)})})));
  const t0 = performance.now();
  const rs = await Promise.all(reqs);
  const ms = performance.now() - t0;
  const bodies = await Promise.all(rs.map(r => r.json()));
  const winKh = recs(env).get("eq:" + P3).kh;
  const okStatus = rs.filter(r => r.status === 200).length, claimed = bodies.filter(b => b.error === "pid_claimed").length;
  const limited = rs.filter(r => r.status === 429).length;
  ok(okStatus + claimed + limited === 1000, "other statuses");
  ok(okStatus === 20, "owner budget per hour: " + okStatus);
  ok(recs(env).size === 1, "one record");
  ok(winKh === ha || winKh === hb, "winner is one of the keys");
  ok(rs.every((r, i) => (r.status === 403) === (khs[i] !== winKh)), "every 403 is the loser's key, every 200 / 429 the winner's");
  stats.l4_concurrency = {n: 1000, ok: okStatus, claimed, limited, ms: Math.round(ms)};
  // 再经过 Worker（限流在前）：同一 pid 一小时只放 20 次写
  const env2 = ENV();
  const rs2 = await Promise.all(Array.from({length: 1000}, (_, i) => put(env2, P3, i % 2 ? ka : kb, "hf_a")));
  const c = {};
  rs2.forEach(r => { c[r.status] = (c[r.status] || 0) + 1; });
  ok(c[200] === 20 && c[200] + (c[403] || 0) + (c[429] || 0) === 1000 && recs(env2).size === 1, JSON.stringify(c));
  const w2 = recs(env2).get("eq:" + P3).kh;
  stats.l4_worker = {n: 1000, statuses: c, winner_is_one_key: w2 === ha || w2 === hb};
});

// ---- L3：畸形 / 伪造请求（固定种子）。不变量：不抛异常；状态码只有 200/400/403/404/409/429/501/503；
// 錯钥匙永远写不进；存储里的 title 永远过 TITLE_RE；存储里永远没有原始钥匙。
await t("fuzz_malformed_and_forged_requests", async () => {
  const env = ENV();
  const owners = Array.from({length: 8}, (_, i) => [i.toString(16).padStart(16, "0"), key()]);
  for (const [p, k] of owners) ok((await put(env, p, k, "hf_own")).status === 200);
  const TITLE_RE = /^hf_[a-z0-9_]{1,21}$/;
  const junk = () => { const r = rnd(); if (r < .1) return null; if (r < .2) return 12345; if (r < .3) return ["x"]; if (r < .4) return {a: 1};
    if (r < .5) return "hf_" + "z".repeat(Math.floor(rnd() * 40)); if (r < .6) return "\u0000\uFFFF💥"; if (r < .7) return "";
    if (r < .8) return key(); return String.fromCharCode(...Array.from({length: Math.floor(rnd() * 70)}, () => 32 + Math.floor(rnd() * 90))); };
  const paths = ["/titles/put", "/titles/get", "/titles/nope", "/cloud/titles/clear"];
  const allowed = new Set([200, 400, 403, 404, 409, 429, 501, 503]);
  const seen = {};
  for (let i = 0; i < FUZZ_N; i++) {
    const pth = paths[Math.floor(rnd() * paths.length)];
    const own = owners[Math.floor(rnd() * owners.length)];
    let body;
    const r = rnd();
    if (r < .35) body = {pid: own[0], key: key(), title: "hf_hack"};                      // 伪造：对的 pid、错的钥匙
    else if (r < .5) body = {pid: own[0], key: own[1].slice(0, 63) + "x", title: "hf_hack"};
    else if (r < .65) body = {pids: Array.from({length: Math.floor(rnd() * 14)}, () => rnd() < .7 ? own[0] : junk())};
    else body = {pid: junk(), key: junk(), title: junk(), pids: junk(), name: junk(), tag: junk()};
    const raw = rnd() < .08 ? String(junk() ?? "") : null;
    let res;
    try { res = await post(env, pth, body, {ip: freshIp(), raw}); }
    catch (e) { throw new Error("threw on " + pth + " " + JSON.stringify(body) + ": " + e); }
    seen[res.status] = (seen[res.status] || 0) + 1;
    ok(allowed.has(res.status), "status " + res.status + " for " + pth);
    if (i % 997 === 0) now += 61 * 1000;
  }
  for (const [p, k] of owners) {
    const rec = recs(env).get("eq:" + p);
    ok(rec && rec.kh === sha("seamstress-eq:" + k) && rec.title === "hf_own", "owner record changed for " + p + ": " + JSON.stringify(rec));
  }
  for (const [n, rec] of recs(env)) {
    ok(n.startsWith("eq:") && /^[0-9a-f]{16}$/.test(n.slice(3)), "bad key " + n);
    ok(rec.title === "" || TITLE_RE.test(rec.title), "bad title stored " + JSON.stringify(rec));
    ok(/^[0-9a-f]{64}$/.test(rec.kh) && Object.keys(rec).sort().join() === "at,kh,title", "bad record " + JSON.stringify(rec));
  }
  ok(calls.length === 0, "external fetches: " + calls.length);
  stats.fuzz = {n: FUZZ_N, seed: SEED, statuses: seen};
});

process.stdout.write(JSON.stringify({pass, fail, stats}));
process.exit(fail.length ? 1 : 0);
