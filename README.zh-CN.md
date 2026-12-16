<p align="center">
  <img src="docs/icon.png" width="128" alt="Seamstress">
</p>

<h1 align="center">Seamstress</h1>

<p align="center">英雄联盟关键时刻配乐：在对的时刻，自动换上你自己的歌</p>

<p align="center">
  <a href="README.md">English</a> · <b>简体中文</b>
</p>

<p align="center">
  <a href="../../releases/latest">下载最新版</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#功能一览">功能一览</a> ·
  <a href="#选歌">选歌</a> ·
  <a href="#设置">设置</a> ·
  <a href="#配合-pengu-loader-使用">配合 Pengu</a> ·
  <a href="#常见问题">常见问题</a>
</p>

---

## 这是什么

Seamstress 会在你玩英雄联盟时，盯着客户端和对局里发生的事。从大厅、匹配、选英雄，到拿下一血、抢到大龙、打出五杀、胜利结算，每到一个关键节点，它都会关掉游戏自带的音乐，用你的音乐播放器或本地文件放你为这个时刻挑的歌。

- 不修改游戏文件，不注入客户端。只读取 Riot 官方提供的本地接口（客户端 LCU 接口和对局 Live Client Data 接口）。
- 每个时刻都自带一套赛事风格的预设，装好就能用；也可以随时换成自己的歌和歌单。
- 切歌会踩在音乐的小节开头或停顿处，几件事接连发生时也不会来回乱切。
- 界面支持简体中文、English、Español、日本語、한국어。

![主界面](docs/main-zh.jpg)

---

## 快速开始

### 1. 下载安装

到 [Releases](../../releases/latest) 页面下载：

| 系统 | 文件 | 安装方式 |
|---|---|---|
| Windows 10 / 11 | `Seamstress-Setup.exe` | 双击安装，不需要管理员权限。 |
| Windows（免安装） | `Seamstress-Windows-portable.zip` | 解压后运行 `Seamstress.exe`。 |
| macOS 14.2 及以上（Apple 芯片） | `Seamstress.dmg` | 把 Seamstress 拖进“应用程序”。第一次打开如果被拦截，右键 → 打开。 |

### 2. 第一次打开

第一次打开时，会有一个简短的新手教程，分四步：

1. **界面语言**：默认选中英语，五种语言随便选，之后可以在设置里改。
2. **用哪个播放器**：选好后点“试播”，Seamstress 会在后台打开它并放一首歌。听到声音就点“听到了，就用它”。之后就一直默认用这个播放器。
3. **场景**（可跳过）：介绍会自动换歌的所有时刻，点一下就能关掉不想要的。
4. **切歌规则**（可跳过）：说明每条规则是干什么的，默认值可以直接改。

![首次打开向导](docs/wizard.jpg)

在 Mac 上，弹出“录制系统音频”权限时请允许，Seamstress 用它来调节音量和分析节拍。

### 3. 开打

照常打开英雄联盟客户端。顶部“客户端”指示灯变绿，就表示已经连上了。之后进大厅、排队、开局，音乐都会自动跟上。

> Seamstress 运行期间，只会关掉英雄联盟声音设置里的“音乐”一项（技能音效、语音、环境音都保留），退出时自动恢复。

---

## 功能一览

### 能识别的时刻

| 分组 | 时刻 | 什么时候触发 |
|---|---|---|
| 客户端 | 大厅 | 客户端主页和组队房间 |
| | 匹配中 | 排队中、找到对局 |
| | BP / 载入 | 英雄选择，以及进入对局前的加载界面 |
| 峡谷 | 峡谷常态 | 对局进行中的背景音乐，替代游戏自带的音乐 |
| | 第一滴血 | 默认**只在你自己击杀或助攻时**触发 |
| | 小龙 / 虚空巢虫 / 大龙 / 远古龙 | 分开设置，可以只在我方拿到时触发 |
| 团战时刻 | 单杀 | 你自己击杀、没有任何队友助攻 |
| | 双杀 / 三杀 / 四杀 | 默认只算你自己，可以改成我方 / 敌方 / 任何人 |
| | Still here | 队友全部阵亡，只剩你还活着 |
| | 己方团灭 / 对方团灭 | 一方五人全部阵亡 |
| | 五杀 | 默认只算我方 |
| 对局结算 | 胜利 / 战败 | 对局结束时立即切换 |

### 切歌规则

每个时刻有自己的重要程度：大事件马上切，小事件不来回乱切。

- **阶段变化马上换**：进大厅、匹配、BP、进峡谷时，最多等 4 秒找小节开头，找不到也照样切。
- **胜负立刻切**，胜负歌放完整首：回到大厅、开始匹配都不切，进入选人才提前切。
- **更重要的事件一定能打断**：从低到高是 小龙 / 虚空巢虫 / 一血 → Still here → 大龙 / 远古龙 → 团灭 → 五杀 → 胜负。团灭、五杀最多等 1.5 秒找小节开头，其他事件最多等 3 秒。
- **同级事件不乱切**：比如小龙的歌正在放，紧接着拿了虚空巢虫，当前这首至少放够 20 秒才换。
- **不如当前重要的事件排队**：最多等 8 秒，轮不到就这次不放。
- **同一首歌接着放**：新场景的歌单里正好有当前这首，就不换，直接继续。
- **放完回到底色音乐**：事件歌放完后，直接接回当前阶段的音乐（比如峡谷常态）。
- **默认不淡入淡出**：换歌直接切，不再调播放器音量，不会忽大忽小。想要淡入淡出可以在“设置 → 声音”里打开。
- **不打扰游戏**：网易云的歌由网易云客户端播放（会员歌、版权歌都能放），但它的窗口不会出现：换歌前先把网易云的窗口“隐身”（看不见、不在任务栏、抢不到焦点），声音照常。你自己点开网易云（托盘图标）时，窗口会恢复正常；退出 Seamstress 时也会恢复。设置里还有一个实验选项“由 Seamstress 自己下载播放”，打开后完全不用网易云客户端，但会员歌和你所在地区没版权的歌放不了。

以上时间都可以在“设置 → 切歌规则”里调。

### 支持的播放器

| 播放器 | Seamstress 能做什么 |
|---|---|
| **网易云音乐** | 完整控制：搜索、粘贴链接、同步歌单、每个时刻指定歌或歌单。 |
| **Spotify** | 粘贴歌曲 / 专辑 / 歌单链接（Spotify 没有免登录的搜索）。Seamstress 会让 Spotify 放指定的那一首：Mac 上在后台放，Windows 上通过 `spotify:` 链接放并把窗口藏起来。 |
| **Apple Music**（仅 Mac） | 搜索你 Apple Music 资料库里的歌、导入你的歌单。在后台放指定的那一首。 |
| QQ音乐、酷狗音乐 | 只能播放 / 暂停和调音量。这两个软件没有能指定放哪首歌的接口，放的是它们自己的队列。想给每个时刻指定歌，可以导入本地文件。 |

每个播放器都有**自己独立的**歌曲库、歌单、场景设置和音乐文件夹（`music/<播放器>/<时刻>`，网易云还是 `music/<时刻>`），切换播放器不会混在一起。导入的本地文件哪个播放器都能用。

退出 Seamstress 时：如果播放器是 Seamstress 帮你打开的，会一起关掉；如果你本来就开着，只会暂停。网易云是 Seamstress 打开的（Windows 上也包括原本只缩在托盘里的情况）时，它的窗口一出现就会被最小化。

### 组队同步

同一个英雄联盟队伍里的朋友也开着 Seamstress 时，大家会在同一时刻听到同一首歌。

- 组好队后，Seamstress 会比较每个人的设置（场景、歌单、播放器）。一样就自动选一个领队；不一样会弹出窗口，让大家**选用其中一个人的设置**，所有人都按这套设置放歌。之后想换，点顶栏的**组队**标签。
- 领队的 Seamstress 照常选歌。领队换歌或停止时，其他人跟着换、跟着停。领队离开后，其他人回到自己的设置。
- 跟随需要用网易云音乐（按网易云的歌曲 ID 同步）。用别的播放器的朋友会留在房间里，但放自己的音乐。

组队同步要经过一个很小的中转服务，部署在你自己的 Cloudflare 账号上，免费，不用装任何东西。一个队伍里只需要一个人做一次，**设置 → 组队同步** 里有一步一步的引导：

1. 点“打开 Cloudflare”，用邮箱注册一个免费账号。
2. 点“打开令牌页面”，用 **Edit Cloudflare Workers** 模板建一个令牌，复制下来。
3. 把令牌粘贴回 Seamstress，点 **一键部署**。地址会自动填好并保存（令牌只用这一次，不会保存）。
4. 点 **复制给队友** 发给他们，队友把地址粘贴到同一个地方，点保存。

喜欢命令行的话，也可以运行 `relay/deploy_windows.bat` 或 `relay/deploy_mac.command`（需要 Node.js）。

组队同步只经过中转：party ID 的哈希、每次启动随机生成的 ID、游戏昵称和网易云歌曲 ID，房间空了这些就都不留。Discord 战报不一样：用机器人方式发战报（见下）时，每条战报的图片和下拉框、按钮后面的文字（包括玩家的游戏昵称）会在中转上保存 14 天，这样下拉框和按钮才一直能用，到期自动删除。中转还会记住机器人的应用 ID 和公钥，用来校验 Discord 发来的请求；机器人 token 本身不会保存。Cloudflare 免费额度对一个队伍绰绰有余。如果你所在的地区打不开 `workers.dev`，可以在 Cloudflare 后台给这个 Worker 绑定自己的域名。

### Discord 赛后战报

一局打完，Seamstress 可以把战报发到 Discord 频道：用 Webhook，或者通过你自己的中转用机器人方式发（在 **设置 → 战报 / 小窗** 里配置）。2.1.0 起战报是这样的：

- **一张整卡**：我方按名次排好，每人有评分和本局称号，旁边是领先曲线。
- **每人一句短评和一个称号**：每位队友在卡上有一句短评。排在最后而且确实打得差的人，拿到的是毒舌短评和毒舌称号；全队都输得很惨时，还有一句送给全队的话。短评可以在设置里关掉。
- **走势**：第二张图是每个人整局的评分走势。机器人方式下，图下面有一个下拉框，谁都可以选要看哪几条线，重画的图只有选的人自己看得到。
- **每人的维度**：机器人方式下，在下拉框里选一名玩家，可以看他的雷达图和每个维度的明细，同样只有自己看得到。

同一份战报也会在软件的 **组排** 屏打开，可以展开每个人的维度、开关走势线。

机器人方式需要中转。如果你的中转是 2.1.0 之前部署的，请再部署一次（**设置 → 组排同步**，点 **一键部署**），才有选线下拉和每人的明细图；旧中转照常发整卡和默认的走势图。

### 更公平的评分（2.1.1）

2.1.1 起，评分会把你用的英雄、这一局的段位和你的对位考虑进去：辅助、坦克、被克制的对位，都能和其他人公平地比。

- **可选的 OP.GG 参考数据**：赛后 Seamstress 可以去 OP.GG 查这一局里出现的英雄和对位的公开统计。只发英雄和对位，不发任何玩家名字或 ID。可以在 **设置 → 战报 / 小窗** 里关掉。
- **本机数据只在本机**：Seamstress 还会在你电脑上记一份匿名的累计数据，用来校准评分。旧数据随版本更新逐渐淡出，超过一年的自动清掉。同一个地方可以关掉。

### Discord 赛后语音播报（2.1.2）

在 **设置 → 战报 / 小窗 → 赛后语音播报** 打开后，每局结束时你的机器人会进入你所在的 Discord 语音频道，念 10–20 秒的赛后点评，然后离开。赢了夸 MVP、点名垫底的人；输了点名垫底的人、心疼被拖下水的最强者（全队都打得差时念全队那一句）。后两名都打得差时，两个都点名。念的就是战报整卡上的那几句短评和称号；新的一局开始或者退出 Seamstress 时会立刻停下。

- 只在 Seamstress 开着时进行，用你在机器人方式里已经设置好的那个机器人；不需要任何常驻服务。
- 声音来自电脑自带的语音，免费、离线：Windows 的语音（中文用 Huihui；没有的话在 **设置 → 时间和语言 → 语音 → 添加语音 → 中文(简体，中国)** 添加），macOS 的「朗读内容」（Tingting、Meijia、Samantha 等；更多声音在 **系统设置 → 辅助功能 → 朗读内容 → 系统声音 → 管理声音** 里添加）。本来要念中文但电脑上没有中文语音时，会用英文播报，设置页会告诉你怎么添加中文语音。

设置步骤：

1. 先把机器人方式的 Discord 机器人设置好（同一个机器人、同一个 token）。
2. 在设置页点 **复制邀请链接（含连接、说话权限）**，在浏览器打开，选你的服务器再授权一次。链接只要 查看频道、发送消息、嵌入链接、附加文件、连接、说话 这几个权限。不需要打开任何特权意图。
3. 语音频道如果单独设过权限，在那里给机器人允许 查看频道、连接、说话。
4. 填你的 Discord 用户 ID：点 **从 Discord 读取** 会从同一台电脑上的 Discord 桌面版读取，也可以手动粘贴（开发者模式 → 右键自己的头像 → 复制用户 ID）。
5. 打开 **赛后语音播报**，保存，进一个语音频道，点 **现在试播**。

你不在机器人所在服务器的语音频道里时，什么都不会发生。请把中转再部署一次（**设置 → 组排同步 → 一键部署**），这样几个朋友都开着语音播报时，每局只有一个人的机器人来念。

### AI 赛后语音（2.1.4，可选）

**设置 → 战报 / 小窗 → 赛后语音播报 → 播报版本** 可以在两种之间切换：

- **经典**（默认）：和 2.1.2 一样，题库台词 + 电脑自带声音，免费、离线。
- **AI 版**：DeepSeek 现写一段点评，Azure 语音来念。密钥由你自己填，只存在你这台电脑上，不会进安装包，也不会写进日志。每次调用按你自己的账户计费，一局大约几分钱；Azure 每月有 50 万字的免费额度。

AI 版设有 **每日上限**（默认 30 局，0 表示不限），设置页会显示今天已用了多少局、大约花了多少钱。AI 出任何问题（没填密钥、密钥错、超时、额度用完、到了每日上限）时，这一局会自动退回经典版，不会冷场。只填了 DeepSeek 没填 Azure 时，用电脑自带的声音念 AI 写的词。

Discord 设置页也一起整理了：**Discord 频道（Webhook）** 列表只在发送方式选 Webhook 时显示；语音播报要靠机器人，所以只在机器人方式下显示。

### 自动更新

每次启动时，Seamstress 会到 GitHub Releases 检查有没有新版本，有的话顶部会出现提示。点“下载并安装”：

- **Windows**：自动下载安装包并静默安装，装完后 Seamstress 自动以新版本重新打开。
- **Mac**：自动下载并打开新的 `.dmg`，把 Seamstress 拖进“应用程序”替换旧版即可。

可以在“设置 → 更新”里关掉自动检查，或者手动检查。

---

### 配乐 / 组排两屏

窗口分两屏：**配乐**（场景卡片）和**组排**（压注、币榜和好友，还在缝制中）。可以点顶栏的 `配乐 | 组排`、点屏幕边缘的接缝把手、用鼠标左右拖，或者在触控板上两指横扫来切换。快捷键（在输入框里打字时不生效）：

| 按键 | 作用 |
| --- | --- |
| `Ctrl+1` / `Ctrl+←`（macOS `⌘1` / `⌘←`） | 配乐 |
| `Ctrl+2` / `Ctrl+→`（macOS `⌘2` / `⌘→`） | 组排 |
| `Ctrl+3`（macOS `⌘3`） | 名人堂 |

Seamstress 会记住你上次停在哪一屏。切换动画跟随 **设置 → 常规 → 动效强度**：“简化”时是一次短淡入淡出，“关闭”时直接切换。

## 选歌

点任意一张时刻卡片，右侧会打开选歌面板。卡片上的 ▶ **试听** 可以马上播放这个时刻。

面板有三个标签页。

**歌单**：所有能用的歌单，并标出哪些时刻在用：

- **预设**：内置的赛事歌单，可以刷新，不能删除。
- **网易云同步**：你自己的网易云歌单。在上方粘贴歌单链接或 ID，点“同步”；之后随时点 ⟳ 拉取最新的歌。
- **自建**：你在 Seamstress 里自己建的歌单。

点一个歌单就设为这个时刻的音乐。同一个歌单可以给任意多个时刻共用。

同步在后台进行，会显示进度条；一次同步完成之前，同步按钮会变成不可点。

![歌单](docs/playlists.jpg)

**歌曲库**：Seamstress 知道的所有歌，包括预设单曲和同步歌单里的歌，可以按歌名或歌手筛选。

- 点一首歌，就把它单独设为这个时刻的音乐。
- 勾选几首歌，可以**用选中的歌新建歌单**，或者**加入**已有的自建歌单。
- 歌单上的 ✎ 可以改名、移出歌曲。

![歌曲库](docs/library.jpg)

**添加歌曲**里还可以**导入本地文件**（mp3 / ogg / wav / flac，可以直接把文件拖进来），分两种：

- **BGM**：和网易云的歌一样，可以单独设给某个时刻，也可以放进自建歌单，和网易云的歌混在一起随机播放、正常切换。
- **音效**：比如一声号角、一句台词。只能用在事件时刻（第一滴血、大龙等）。触发时立刻播放，不等小节；正在放的 BGM 先压低，音效放完再恢复。如果一个事件的歌单里既有 BGM 又有音效，每次随机挑一个。

歌曲库里本地文件会标“本地 BGM”或“本地音效”，点这个标签可以在两种之间切换。导入的文件会复制到 `音乐/Seamstress/music/imported`。组队同步时，领队放本地文件不会同步给队友（队友没有这个文件）。

**添加歌曲**：在网易云里按歌名、歌手搜索单曲，也可以搜歌单。

- 单曲：“加入”放进歌曲库；“使用”加入并直接设为这个时刻的音乐。
- 歌单：“同步”加进你的歌单；“同步并使用”同时设为这个时刻的音乐。
- 也可以在最下面直接粘贴网易云的歌曲或歌单分享链接。

![搜索](docs/search.jpg)

右下角的**恢复赛事预设**会把所有时刻恢复成赛事预设，歌曲库和自建歌单都会保留。

**本地文件**：点“音乐文件夹”，把歌放进对应时刻的子文件夹（mp3 / ogg / wav / flac），有本地文件的时刻会优先放本地文件。

### 今日塔罗

底栏的 **☾ 今日塔罗**：选一个歌单绑定为专属歌单，每天早上 7 点会从里面抽最多 22 首歌，各自藏在一张大阿卡纳牌背后。你只看得到“愚者”“太阳”这些牌，看不到是哪首歌。

- 每天第一次打开会洗牌、发牌，牌背面朝上，点一下翻开（或点“全部翻开”）。
- 把喜欢的牌拖到下面的时刻上（或点牌再点时刻），今天这个时刻就放牌背后的歌；拖出来或点 ✕ 就恢复原来的设置。
- 歌第一次放出来以后，牌上会显示歌名。
- 在设置里关掉的时刻不会出现在这里。

牌面是 Rider–Waite–Smith 塔罗（1909 年，Pamela Colman Smith 绘，已进入公有领域）。

---

## 设置

点窗口底部的 **⚙ 设置**。

| 分区 | 可以改什么 |
|---|---|
| 常规 | 界面语言 |
| 播放器 | 用哪个音乐播放器，带“试播”按钮 |
| 切歌规则 | 每首最少播放时长、事件后 / 阶段变化后最多等多久找切换点、是否按节拍切换 |
| 声音 | 游戏音量淡出 / 恢复时间、本地音乐音量、是否关闭游戏自带音乐 |
| 场景 | 每个时刻的开关（关掉的时刻卡片会变成暗红色）、触发条件（任何一方 / 我方 / 敌方 / 我自己）、播放时的游戏音量 |
| 组队同步 | 开关、中转地址、复制给队友、一步一步部署中转 |
| 更新 | 启动时自动检查更新、立即检查 |
| 高级 | 英雄联盟安装文件夹（自动找不到时才需要填）、**调试模式**（在底栏显示日志和诊断）、打开原始配置文件 |

![设置](docs/settings.jpg)

打开**调试模式**后，底栏还会显示：

- **日志**：实时显示程序在做什么，比如识别到了哪个阶段、为什么换或不换歌。
- **诊断**：一步步检查能不能连上英雄联盟客户端、播放器是否正常，结果可以一键复制。
- **退出**：完全关闭 Seamstress，同时恢复游戏内的音乐设置。

用户数据都在 `音乐/Seamstress` 文件夹里（Windows：`%USERPROFILE%\Music\Seamstress`，Mac：`~/Music/Seamstress`），包括设置 `settings.json`、歌曲库 `library.json`、日志 `seamstress.log` 和本地音乐文件夹。

### 卸载

- **Windows**：设置 → 应用 → 已安装的应用 → Seamstress → 卸载。
- **Mac**：退出 Seamstress，把它从“应用程序”拖进废纸篓。
- 想连设置和本地音乐一起删掉，再删除 `音乐/Seamstress` 文件夹即可。

---

## 配合 Pengu Loader 使用

[Pengu Loader](https://pengu.lol) 是英雄联盟客户端的插件加载器，仅支持 Windows。Seamstress 附带一个很小的 Pengu 插件，**只做一件事：客户端启动时，如果 Seamstress 还没开，就自动把它打开。** 这样你只要打开英雄联盟，配乐就自动就位了。

插件不会修改客户端界面，也不会读取或改动对局里的任何东西。不装插件，Seamstress 的所有功能照样完整可用。

**安装步骤**

1. 先安装 Seamstress，并至少打开过一次。这一步会注册 `seamstress://` 启动链接。
2. 安装并激活 Pengu Loader。
3. 从 Releases 下载 `Seamstress-Pengu-Plugin.zip` 并解压（或直接用仓库里的 [`pengu-plugin/seamstress`](pengu-plugin/seamstress)），把 `seamstress` 整个文件夹复制到 Pengu Loader 的 `plugins` 文件夹中。
4. 重启英雄联盟客户端。之后每次打开客户端，Seamstress 都会自动启动。

> ⚠️ **风险提示**：Pengu Loader 的原理是向英雄联盟客户端注入代码，严格来说违反 Riot 的服务条款。虽然很多人在用，但不能保证永远不会被检测或处罚。是否使用请自行判断；如果介意，就不要装插件，手动打开 Seamstress 即可。

---

## 常见问题

**顶部“客户端”一直是灰色？**
先确认英雄联盟客户端已经打开并登录，然后点底部的“诊断”，把结果复制下来反馈。

**播放器没有自动播放？**
打开“设置 → 播放器”点“试播”。网易云需要装好桌面客户端并登录过一次，“诊断”里会显示它的启动链接有没有注册好。其他播放器请先打开一次、随便放一首歌，让它有播放队列。

**有的歌没放出来，或者自己换成了别的歌？**
网易云上有些歌在部分地区没有版权，或者需要会员。网易云 8 秒没出声时，Seamstress 会换成这个时刻歌单里的另一首，并在日志里记一笔。

**游戏里还是能听到原来的背景音乐？**
关闭游戏音乐的设置要到**下一局**才生效。

**用 Spotify 能给每个时刻指定歌吗？**
能。在 Spotify 里右键歌曲 / 专辑 / 歌单 → 分享 → 复制链接，粘贴到“添加歌曲”或“歌单”里。需要装好并登录 Spotify；没有 Premium 时 Spotify 自己可能不让放指定的歌。

---

## 从源码构建

需要 Python 3.11–3.13。

```bash
pip install -r requirements.txt pywebview pytest
python -m pytest tests          # 运行测试
python main.py                  # 直接运行
```

打包：

- Windows：`pyinstaller packaging/Seamstress_win.spec`，再用 Inno Setup 编译 `packaging/seamstress.iss`。
- Mac：先 `swiftc mac/lolduck.swift -o mac/lolduck`，再 `pyinstaller packaging/Seamstress_mac.spec`。

推送到 `main` 分支后，GitHub Actions 会自动在 Windows 和 Mac 上打包，并按 `seamstress/app.py` 里的 `APP_VERSION` 发布 Release。

---

## 声明

Seamstress 是个人自用、非商业的粉丝项目，与 Riot Games、网易云音乐、Spotify 及其他音乐服务都没有任何关联。《英雄联盟》及相关名称是 Riot Games 的商标。软件不附带任何受版权保护的音乐，所有歌曲都由你自己的播放器账号或本地文件播放。

## 致谢

<!-- credits:start -->

Seamstress 附带的第三方素材（由 `tools/gen_credits.py` 从 `assets/manifest.json` 生成）：

- Lorc, Delapouite and contributors：[CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)，来源 <https://game-icons.net>（`seamstress/ui/hof_icons.js`）
- Eric Chadwick / Wayfair LLC (Khronos glTF-Sample-Assets: SheenChair)：[CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)，来源 <https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/SheenChair>（`seamstress/ui/assets/tex/nap.png`, `seamstress/ui/assets/tex/weave.png`）
- Pamela Colman Smith (Rider–Waite–Smith tarot, 1909)：公有领域，来源 <https://www.npmjs.com/package/@cometpisces/tarot-kit-images>（`seamstress/ui/tarot/*.jpg` ×78）
- Seamstress (hand redraw of Riot Games' design of Gwen's scissors)：[Riot Games「Legal Jibber Jabber」粉丝作品政策](https://www.riotgames.com/en/legal)（`seamstress/ui/assets/shears/gwen-scissors-r35.svg`）
- 格温插画（应用图标与 logo）：用户提供，作者未知（`assets/Seamstress.icns`, `assets/Seamstress.ico`, `assets/icon-source.jpg`, `assets/icon-1024.png`, `assets/icon-128.png`, `assets/icon-256.png`, `seamstress/ui/logo.png`）
- Adobe; Google (Noto Sans SC)：[SIL Open Font License 1.1](https://openfontlicense.org/)，来源 <https://github.com/notofonts/noto-cjk>（`seamstress/ui/assets/fonts/report-sans-400.ttf`, `seamstress/ui/assets/fonts/report-sans-500.ttf`）
- LXGW; The Klee Project Authors：[SIL Open Font License 1.1](https://openfontlicense.org/)，来源 <https://github.com/lxgw/LxgwWenKai>（`seamstress/ui/assets/fonts/wenkai-subset.ttf`）
- The Barlow Project Authors：[SIL Open Font License 1.1](https://openfontlicense.org/)，来源 <https://github.com/jpt/barlow>（`seamstress/ui/assets/fonts/report-num-500.ttf`, `seamstress/ui/assets/fonts/report-num-600.ttf`）
- atelierAnchor：[SIL Open Font License 1.1](https://openfontlicense.org/)，来源 <https://github.com/atelier-anchor/smiley-sans>（`seamstress/ui/assets/fonts/report-display.ttf`）

**Legal / 法律声明**

Seamstress was created under Riot Games' "Legal Jibber Jabber" policy using assets owned by Riot Games. Riot Games does not endorse or sponsor this project.

（译文，仅供参考：Seamstress 根据 Riot Games 的 "Legal Jibber Jabber" 政策、使用 Riot Games 拥有的素材创作。Riot Games 不认可也不赞助本项目。）

<!-- credits:end -->

赛后语音播报用到 discord.py（MIT）、davey（MIT）、PyNaCl（Apache-2.0，内含 libsodium，ISC）和 libopus（BSD-3-Clause，用的是 pygame-ce 自带的那一份）。许可证全文随软件附带：`licenses/VOICE-THIRD-PARTY.txt`。
