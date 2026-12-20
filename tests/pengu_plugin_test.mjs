// node tests/pengu_plugin_test.mjs —— Pengu 插件：只走 .url 一条路、立刻打开、每秒 ping 最多 15 秒
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
import path from 'node:path';

const calls = [];
let up = false;
globalThis.window = { openPluginsFolder: p => { calls.push(p); }, Toast: { success: m => calls.push('toast:' + m) } };
globalThis.document = { createElement() { throw new Error('不该再用 iframe'); } };
globalThis.fetch = async () => ({ json: async () => (up ? { app: 'Seamstress' } : {}) });
const realSetTimeout = globalThis.setTimeout;
let virt = 0;
globalThis.setTimeout = (fn, ms) => { virt += ms; if (virt >= 3000) up = true; return realSetTimeout(fn, 0); };

const mod = await import(pathToFileURL(path.resolve('pengu-plugin/seamstress/index.js')).href);
await mod.load();
assert.deepEqual(calls, ['seamstress/Launch Seamstress.url', 'toast:Seamstress 已启动']);   // 立刻打开 .url，3 秒后通了就提示
assert.ok(virt <= 4000, `通了就停，不该等满 15 秒（等了 ${virt}ms）`);

// 一直不通：最多问 15 次就放弃，不再走第二条路
let n = 0;
const ok = await mod.waitRunning(async () => { n++; return false; }, async () => {});
assert.equal(ok, false); assert.equal(n, 15);

// 已经在运行：什么都不做
calls.length = 0; up = true;
await mod.load();
assert.deepEqual(calls, []);
console.log('pengu plugin ok');
