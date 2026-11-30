# Seamstress（Windows 版）

英雄联盟关键时刻配乐：大厅、匹配、BP/载入、峡谷常态、一血、各类资源、团战、五杀、胜负结算时，自动淡出游戏声音并播放你的音乐。

## 安装（只需做一次）
1. 双击 **Build-Seamstress.bat**，等它跑完（第一次大约 5~10 分钟）。
   - 电脑上没有 Python 3.12 时，脚本会自动下载安装（只装给当前用户，不需要管理员权限）。
   - 下载慢或失败时，会自动改用国内镜像。
2. 打包完成后会自动安装：程序放在 `%LocalAppData%\Programs\Seamstress`，桌面和开始菜单都会有 Seamstress 图标，并自动打开一次。
3. 以后更新：重新解压新版，再双击 Build-Seamstress.bat 即可（会覆盖旧版本，设置和歌曲不受影响）。
   已经打包过、只想重新安装的话，双击 **Install-Seamstress.bat**。
4. 出错的话，把窗口截图发给 Claude。

## 卸载
- 方法一：Windows 设置 → 应用 → 已安装的应用 → 找到 Seamstress → 卸载。
- 方法二：打开 `%LocalAppData%\Programs\Seamstress`，双击 **Uninstall-Seamstress.bat**。
- 会关闭程序（顺便恢复游戏内音乐设置），删除程序文件、桌面和开始菜单图标、注册表项，并找到并删除 Pengu 里的 Seamstress 插件。
- 你的设置和本地音乐（`%USERPROFILE%\Music\Seamstress`）会先询问再删，按 N 可以保留。
- 如果卸载时英雄联盟客户端没开，游戏内“音乐”开关需要你在游戏声音设置里手动打开。

## 日常使用
- 开着 Seamstress，正常打开英雄联盟即可，它会自动识别阶段。
- 每张卡片：试听 / 换歌（可直接搜索歌名、歌手、专辑或歌单，也可粘贴网易云链接）/ × 清除。
- 网易云的歌通过本机网易云音乐客户端播放，请先装好并登录。
- 设置和本地音乐在 `文档\..\Music\Seamstress`（即 `%USERPROFILE%\Music\Seamstress`，底部按钮可直接打开）。

## 可选：Pengu 插件（客户端启动时自动打开 Seamstress）
1. 先安装 Seamstress 并至少打开过一次（这一步会注册 `seamstress://` 启动链接）。
2. 把 `Pengu-Plugin\seamstress` 整个文件夹复制到 Pengu Loader 的 `plugins` 文件夹里，重启客户端。
3. 插件只做一件事：客户端启动时如果 Seamstress 没开，就把它打开。不装插件，Seamstress 一样完整可用。

**风险提示**：Pengu Loader 会向客户端注入代码，严格来说违反 Riot 服务条款；国服还有额外的反作弊，风险更不确定。介意的话就不要装插件，手动打开 Seamstress 即可。
