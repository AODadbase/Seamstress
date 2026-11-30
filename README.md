# Seamstress

英雄联盟关键时刻配乐：大厅、匹配、BP / 载入、峡谷常态、一血、小龙 / 虚空巢虫 / 大龙 / 远古龙、只剩自己、团灭、五杀、胜负结算时，自动淡出游戏音乐并播放你自己的歌（支持网易云）。

个人自用、非商业的同人项目，与 Riot Games 无关。

## 下载

到 **Releases** 页面下载最新版：

- Windows：`Seamstress-Setup.exe`（双击安装，可在“设置 → 应用”里卸载）
- Mac（Apple 芯片，macOS 14.2+）：`Seamstress.dmg`（打开后把 Seamstress 拖进“应用程序”；第一次打开如被拦截：右键 → 打开）

每次推送代码，GitHub Actions 都会自动打包；打一个 `v*` 标签（如 `v1.0.0`）就会自动发布 Release。

## 目录

- `seamstress/` 程序源码（`ui/` 是界面）
- `mac/lolduck.swift` Mac 上控制 / 分析其他程序声音的小工具
- `packaging/` 打包配置与本地打包脚本
- `pengu-plugin/` 可选的 Pengu Loader 插件：客户端启动时自动打开 Seamstress（仅 Windows；注入客户端有违反 Riot 条款的风险）
- `tests/` 自动测试（`python -m pytest tests`）
