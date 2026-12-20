/**
 * Seamstress 启动器（Pengu Loader 插件）
 *
 * 只做一件事：英雄联盟客户端打开时，如果 Seamstress 还没运行，就把它启动起来。
 * 不修改客户端界面，不涉及对局。没有 Pengu 时 Seamstress 也可以照常单独使用。
 */
const PORT = 47231;

async function isRunning() {
  try {
    const r = await fetch(`http://127.0.0.1:${PORT}/api/ping`, { cache: 'no-store' });
    const j = await r.json();
    return j && j.app === 'Seamstress';
  } catch (e) {
    return false;
  }
}

function openShortcut() {
  // 让系统打开插件文件夹里的快捷方式（指向 seamstress://launch）。
  // 不用 iframe 直接打开 seamstress://：客户端里的浏览器不放行外部协议，那一步从来没生效过，只会让用户白等。
  // 这个 .url 如果带着"来自 Internet"的标记（从网上下载的 zip 解压出来）会弹安全警告；
  // Seamstress 每次正常打开都会在本机重写它（不带标记），之后就不再弹了。
  try {
    if (typeof window.openPluginsFolder === 'function') {
      window.openPluginsFolder('seamstress/Launch Seamstress.url');
      return true;
    }
  } catch (e) {}
  return false;
}

function toast(msg) {
  try { window.Toast && window.Toast.success && window.Toast.success(msg); } catch (e) {}
}

const WAIT_MS = 15000;   // 拉起后最多等这么久（每秒问一次），通了就提示

export async function waitRunning(ping = isRunning, sleep = ms => new Promise(r => setTimeout(r, ms)), total = WAIT_MS) {
  for (let t = 0; t < total; t += 1000) {
    await sleep(1000);
    if (await ping()) return true;
  }
  return false;
}

export async function load() {
  if (await isRunning()) return;
  if (!openShortcut()) return;          // 只走这一条路：不会连着起两个 Seamstress
  if (await waitRunning()) toast('Seamstress 已启动');
}
