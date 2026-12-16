// R210 final tester: time the relay's trend redraw (interaction reply and image compose) on a real bundle.
// usage: node tests/r210_tester/final_relay_time.mjs <bundle.json>
import {readFileSync} from "node:fs";
import path from "node:path";
import {fileURLToPath, pathToFileURL} from "node:url";
const SRC = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "relay", "src", "index.js");
const mod = await import(pathToFileURL(SRC).href);
const worker = mod.default, {DiscordStore} = mod;
const data = JSON.parse(readFileSync(process.argv[2], "utf8"));
const ORIGIN = "https://relay.example.workers.dev", APP_ID = "123456789012345678", TOKEN = "Bot " + "x".repeat(30) + ".yy-zz";
const hex = b => Buffer.from(new Uint8Array(b)).toString("hex");
let maxVal = 0, puts = 0;
function makeNs() {
  const objs = new Map();
  return {idFromName: n => n, get(id) {
    if (!objs.has(id)) {
      const d = new Map();
      const state = {storage: {
        async get(k) { return d.has(k) ? structuredClone(d.get(k)) : undefined; },
        async put(k, v) { puts++; const n = v instanceof Uint8Array ? v.length : Buffer.byteLength(JSON.stringify(v)); if (n > maxVal) maxVal = n; d.set(k, structuredClone(v)); },
        async delete(k) { d.delete(k); }, async deleteAll() { d.clear(); }, async setAlarm() {} }};
      objs.set(id, {obj: new DiscordStore(state, {})});
    }
    return {fetch: req => objs.get(id).obj.fetch(req)};
  }};
}
const kp = await crypto.subtle.generateKey({name: "Ed25519"}, true, ["sign", "verify"]);
const PUB = hex(await crypto.subtle.exportKey("raw", kp.publicKey));
globalThis.fetch = async url => {
  const u = String(url);
  if (u.endsWith("/applications/@me")) return new Response(JSON.stringify({id: APP_ID, verify_key: PUB}), {status: 200});
  return new Response(JSON.stringify({id: "345678901234567890"}), {status: 200});
};
const env = {DISCORD: makeNs()};
const body = {...data, channel_id: "234567890123456789", app_id: APP_ID, public_key: PUB};
delete body.alt;
let t0 = performance.now(), c0 = process.cpuUsage();
const r = await worker.fetch(new Request(ORIGIN + "/discord/post", {method: "POST", body: JSON.stringify(body), headers: {Authorization: TOKEN}}), env);
const j = await r.json();
let c = process.cpuUsage(c0);
console.log("post", r.status, (performance.now() - t0).toFixed(0), "ms wall", ((c.user + c.system) / 1000).toFixed(0), "ms cpu; storage puts", puts, "largest value", maxVal, "bytes");
const slots = data.trend.options.map(o => o.value);
const payload = JSON.stringify({type: 3, application_id: APP_ID, token: "t", message: {flags: 0}, data: {custom_id: `ss|${j.key}|0|l`, component_type: 3, values: slots}});
const sig = hex(await crypto.subtle.sign({name: "Ed25519"}, kp.privateKey, new TextEncoder().encode("1700000000" + payload)));
t0 = performance.now(); c0 = process.cpuUsage();
const k = await (await worker.fetch(new Request(ORIGIN + "/discord/interactions", {method: "POST", body: payload,
  headers: {"X-Signature-Ed25519": sig, "X-Signature-Timestamp": "1700000000"}}), env)).json();
c = process.cpuUsage(c0);
console.log("interaction (all 12)", "type", k.type, (performance.now() - t0).toFixed(0), "ms wall", ((c.user + c.system) / 1000).toFixed(0), "ms cpu");
const url = k.data.components[1].items[0].media.url;
for (const u of [url, url.replace(/t[a-p]{3}\.png/, "tbaa.png"), url.replace(/t[a-p]{3}\.png/, "taaa.png")]) {
  t0 = performance.now(); c0 = process.cpuUsage();
  const img = await worker.fetch(new Request(u), env);
  const n = (await img.arrayBuffer()).byteLength;
  c = process.cpuUsage(c0);
  console.log("image", u.slice(-8), img.status, n, "bytes", (performance.now() - t0).toFixed(0), "ms wall", ((c.user + c.system) / 1000).toFixed(0), "ms cpu", "rss", (process.memoryUsage().rss / 1e6).toFixed(0), "MB");
}
// unauthenticated / malformed
for (const p of ["/discord/img/" + j.key + "/tzzz.png", "/discord/img/" + j.key + "/tpppp.png", "/discord/img/" + "0".repeat(24) + "/tabc.png"]) {
  const x = await worker.fetch(new Request(ORIGIN + p), env);
  console.log(p.slice(-12), x.status);
}
