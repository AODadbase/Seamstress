// R210 round 4：中转的走势下拉——软件交上来的图层包 → 交互回执 → 按所选的线合成 PNG。
// 用法：node tests/relay_trend_test.mjs <bundle.json> <输出目录> [index.js]
//   bundle.json = discord_bot.bundle() 的整包（带 trend）；输出目录里写 <位图名>.png，供 Python 那边和软件自己画的图逐像素比对。
// 输出（stdout）：{"pass": [...], "fail": [[名字, 堆栈]], "replies": {...}}
import {readFileSync, writeFileSync} from "node:fs";
import path from "node:path";
import {fileURLToPath, pathToFileURL} from "node:url";

const SRC = process.argv[4] || path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "relay", "src", "index.js");
const mod = await import(pathToFileURL(path.resolve(SRC)).href);
const worker = mod.default, {DiscordStore, spreadLabels} = mod;
const data = JSON.parse(readFileSync(process.argv[2], "utf8"));
const OUT = process.argv[3];
const ORIGIN = "https://relay.example.workers.dev";
const APP_ID = "123456789012345678", TOKEN = "Bot " + "x".repeat(30) + ".yy-zz";
const hex = b => Buffer.from(new Uint8Array(b)).toString("hex");

function makeNs() {
  const objs = new Map();
  return {objs, idFromName: n => n, get(id) {
    if (!objs.has(id)) {
      const d = new Map();
      const state = {alarm: null, data: d, storage: {
        async get(k) { return d.has(k) ? structuredClone(d.get(k)) : undefined; },
        async put(k, v) { d.set(k, structuredClone(v)); },
        async delete(k) { d.delete(k); },
        async deleteAll() { d.clear(); },
        async setAlarm(t) { state.alarm = t; },
      }};
      objs.set(id, {state, obj: new DiscordStore(state, {})});
    }
    const o = objs.get(id);
    return {fetch: req => o.obj.fetch(req)};
  }};
}
const kp = await crypto.subtle.generateKey({name: "Ed25519"}, true, ["sign", "verify"]);
const PUB = hex(await crypto.subtle.exportKey("raw", kp.publicKey));
let calls = [];
globalThis.fetch = async (url, init = {}) => {
  const u = String(url);
  calls.push({url: u, init});
  if (u.endsWith("/applications/@me")) return new Response(JSON.stringify({id: APP_ID, verify_key: PUB}), {status: 200});
  if (/\/channels\/\d+\/messages$/.test(u)) return new Response(JSON.stringify({id: "345678901234567890"}), {status: 200});
  throw new Error("unexpected fetch " + u);
};
const req = (p, init = {}) => new Request(ORIGIN + p, init);
const env = {DISCORD: makeNs()};
async function interact(payload) {
  const body = JSON.stringify(payload), ts = "1700000000";
  const sig = hex(await crypto.subtle.sign({name: "Ed25519"}, kp.privateKey, new TextEncoder().encode(ts + body)));
  return (await worker.fetch(req("/discord/interactions", {method: "POST", body,
    headers: {"X-Signature-Ed25519": sig, "X-Signature-Timestamp": ts, "content-type": "application/json"}}), env)).json();
}
const pass = [], fail = [], replies = {};
async function t(name, fn) { try { await fn(); pass.push(name); } catch (e) { fail.push([name, String(e && e.stack || e)]); } }
function ok(c, m) { if (!c) throw new Error(m || "assert"); }

const body = {...data, channel_id: "234567890123456789", app_id: APP_ID, public_key: PUB};
delete body.alt;
let key = "";
const slots = data.trend.options.map(o => o.value);
const pick = (values, flags = 0) => interact({type: 3, application_id: APP_ID, token: "itok", message: {flags},
                                               data: {custom_id: `ss|${key}|0|l`, component_type: 3, values}});

await t("ping_v5", async () => {
  const j = await (await worker.fetch(req("/ping"), env)).json();
  ok(j.discord_v === 5, "discord_v " + j.discord_v);
});
await t("post_keeps_select", async () => {
  const r = await worker.fetch(req("/discord/post", {method: "POST", body: JSON.stringify(body), headers: {Authorization: TOKEN}}), env);
  const j = await r.json();
  ok(r.status === 200 && j.ok, JSON.stringify(j));
  key = j.key;
  const sent = JSON.parse(calls.find(c => /\/messages$/.test(c.url)).init.body);
  const sel = sent.components[0].components.filter(c => c.type === 1).map(c => c.components[0]).find(c => String(c.custom_id).endsWith("|l"));
  ok(sel && sel.custom_id === `ss|${key}|0|l` && sel.min_values === 0 && sel.max_values === slots.length, "select in the main message");
  ok(sel.options.filter(o => o.default).length === data.trend.pack.default.length, "defaults = default view");
  const meta = await (await env.DISCORD.get("g:" + key).fetch(req("/meta"))).json();
  ok(!JSON.stringify(meta).includes(data.trend.pack.base.slice(0, 64)), "pixels are not kept in meta");
});
await t("pick_from_main_message_is_a_new_ephemeral", async () => {
  const values = [slots[1], slots[slots.length - 1], slots[0]];
  const k = await pick(values);
  replies.some = k;
  ok(k.type === 4 && (k.data.flags & 64) && (k.data.flags & (1 << 15)), "new ephemeral V2 message");
  const [txt, gal, row] = k.data.components;
  ok(txt.type === 10 && txt.content.startsWith("-# ") && txt.content.includes("3"), "summary line");
  ok(gal.type === 12 && /\/discord\/img\/[0-9a-f]{24}\/t[a-p]{3}\.png$/.test(gal.items[0].media.url), "image url");
  ok(gal.items[0].description && gal.items[0].description.length <= 1000, "alt text");
  const sel = row.components[0];
  ok(sel.options.length === slots.length && sel.options.filter(o => o.default).map(o => o.value).sort().join() === [...values].sort().join(), "select keeps the picked set");
  replies.url = gal.items[0].media.url;
});
await t("pick_inside_the_reply_updates_it", async () => {
  const k = await pick(slots.slice(0, 2), 64 | (1 << 15));
  ok(k.type === 7 && !(k.data.flags & 64), "update in place");
});
await t("empty_selection", async () => {
  const k = await pick([]);
  replies.none = k;
  ok(k.type === 4 && k.data.components.length === 2 && k.data.components[0].type === 10 && k.data.components[1].type === 1, "one line + the select");
  ok(k.data.components[1].components[0].options.every(o => !o.default), "nothing selected");
});
await t("unknown_values_ignored", async () => {
  const k = await pick(["nope", slots[0]]);
  ok(k.data.components[0].content.includes("1"), "only known slots count");
});
const draws = {};
await t("images_compose", async () => {
  const sets = {default: data.trend.pack.default, all: slots, enemy: slots.filter(s => s.startsWith("them") || s.startsWith("avg")), one: [slots[1]]};
  for (const [name, values] of Object.entries(sets)) {
    const k = await pick(values);
    const url = k.data.components[1].items[0].media.url;
    const r = await worker.fetch(req(url.slice(ORIGIN.length)), env);
    ok(r.status === 200 && r.headers.get("content-type") === "image/png", name + " " + r.status);
    const png = Buffer.from(await r.arrayBuffer());
    ok(png.readUInt32BE(16) === data.trend.pack.w && png.readUInt32BE(20) === data.trend.pack.h, "size");
    writeFileSync(path.join(OUT, name + ".png"), png);
    draws[name] = {values, bytes: png.length};
  }
});
await t("same_selection_same_url", async () => {
  const a = await pick([slots[2], slots[0]]), b = await pick([slots[0], slots[2]]);
  ok(a.data.components[1].items[0].media.url === b.data.components[1].items[0].media.url, "order of values does not matter");
});
await t("spread_labels", async () => {
  const ys = spreadLabels([10, 12, 13, 80, 82], 15.5, 0, 100);
  for (let i = 1; i < ys.length; i++) ok(ys[i] - ys[i - 1] >= 15.5 - 1e-9, "gap");
  ok(ys[ys.length - 1] <= 100 + 1e-9 && ys[0] >= 0, "bounds");
});
await t("bad_pack_is_dropped_not_fatal", async () => {
  calls = [];
  const bad = {...body, trend: {...body.trend, pack: {...body.trend.pack, w: 99999}}};
  delete bad.match_id;
  const j = await (await worker.fetch(req("/discord/post", {method: "POST", body: JSON.stringify(bad), headers: {Authorization: TOKEN}}), env)).json();
  ok(j.ok, "report still posted");
  const k = await interact({type: 3, application_id: APP_ID, token: "itok", message: {flags: 0}, data: {custom_id: `ss|${j.key}|0|l`, values: [slots[0]]}});
  ok(k.type === 4 && k.data.components[0].type === 17, "no pack → a text box, not a crash");
  ok((await worker.fetch(req(`/discord/img/${j.key}/taaa.png`), env)).status === 404, "no image without a pack");
});
await t("ttl_clears_layers", async () => {
  await env.DISCORD.objs.get("g:" + key).obj.alarm();
  ok((await worker.fetch(req(`/discord/img/${key}/tppp.png`), env)).status === 404, "gone after TTL");
});
process.stdout.write(JSON.stringify({pass, fail, draws, replies}));
process.exit(fail.length ? 1 : 0);
