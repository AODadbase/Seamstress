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

function openScheme() {
  // seamstress:// 链接由 Seamstress 第一次运行（或安装程序）时注册
  const f = document.createElement('iframe');
  f.style.display = 'none';
  f.src = 'seamstress://launch';
  document.body.appendChild(f);
  setTimeout(() => f.remove(), 3000);
}

function openShortcut() {
  // 备用方案：让系统打开插件文件夹里的快捷方式（它同样指向 seamstress://）
  try {
    if (typeof window.openPluginsFolder === 'function') {
      window.openPluginsFolder('seamstress/Launch Seamstress.url');
    }
  } catch (e) {}
}

function toast(msg) {
  try { window.Toast && window.Toast.success && window.Toast.success(msg); } catch (e) {}
}

export async function load() {
  if (await isRunning()) return;
  openScheme();
  setTimeout(async () => {
    if (await isRunning()) { toast('Seamstress 已启动'); return; }
    openShortcut();
    setTimeout(async () => { if (await isRunning()) toast('Seamstress 已启动'); }, 6000);
  }, 6000);
}
