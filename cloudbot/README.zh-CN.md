# Seamstress 云端机器人：不开软件也自动发战报

官方 Seamstress 机器人另开一个**常驻进程**，放在一台永久免费的云服务器上。它一直连着 Discord，
看到「已绑定 Riot ID 的人在语音频道里打英雄联盟」，就在对局结束后：

1. 向 Riot 官方接口取这一局的完整数据（match-v5 + 时间线），用和 Seamstress 软件**同一套**评分 / 称号 / 画图代码生成战报；
2. 把战报整卡（图片 + 下拉 / 按钮）发到**这些人所在语音频道自带的文字聊天**里（经官方中转发，按钮、去重都和软件一样）；
3. 进语音频道用系统声音（espeak-ng）念一段经典版播报，念完离开。

玩家要做的只有一次：在服务器里用 `/绑定`（英文 `/link`）。不用装软件、不用开着电脑。

> 和软件自己发的战报是同一个 `match_id`（对局的纯数字 gameId），发到同一个频道时中转只留第一条。
> **同一个服务器里软件已经发过这一局，云端就不发**（也不进语音念）：软件结算时立刻发，云端最早在结束后 60 秒才发，
> 中转记下"这个服务器发过这一局"，云端来的时候让路。软件那份更完整（成就、名人堂、押注……）。例外见文末「已知限制」。

---

## 你（George）要做的事，一共 8 步

> ⚠️ **关于旧版（`db44a06`）**：目前**还没有人装过**旧版云端机器人，正常按下面 8 步全新安装就行，这一条可以跳过。
> 但凡有哪台机器是用 `db44a06` 的安装脚本装过的：**不要运行那台机器上本地的 `/opt/seamstress/cloudbot/update.sh`**
> （那份还是旧脚本，归服务用户所有、没有任何检查，以 root 运行它不安全，也不会把服务换成加固版），**直接重跑第 3 步的 `curl` 命令**。
> 安装脚本会把旧目录挪走、重新拉一份归 root 的代码、换上加固的 systemd 服务，并删掉旧版往 `/root/.gitconfig` 里加的
> `safe.directory=/opt/seamstress`。如果已经误跑了旧的 `update.sh`，机器人启动时日志里会有一行
> `代码目录可被服务用户写入……`：照样重跑第 3 步的命令就好。

下面每一步都写了点哪里。全部做完大约 40 分钟（不算等 Riot 批密钥的时间）。

### 第 1 步：注册 Oracle Cloud 永久免费账号

1. 打开 <https://www.oracle.com/cloud/free/> ，点 **Start for free**。
2. 填邮箱、国家 / 地区，验证邮箱；设置密码、账户名（Cloud Account Name，随便起，例如 `seamstress`）。
3. **Home Region（主区域）选了就不能改**：选离你的玩家近、容量比较多的，例如 `US West (San Jose)`、`US East (Ashburn)`、`Japan East (Tokyo)`。
4. 填地址、手机，最后一步要绑信用卡做身份验证（**不会扣钱**：只用 Always Free 的东西就不会产生费用）。
5. 等几分钟，收到 "Your Oracle Cloud account is fully provisioned" 邮件后登录 <https://cloud.oracle.com> 。

### 第 2 步：建一台永久免费的服务器（实例）

1. 登录后点左上角 **☰ → Compute（计算）→ Instances（实例）**，左边 **Compartment** 用默认（root），点 **Create instance**。
2. **Name**：`seamstress-bot`。
3. **Image and shape** 这一栏点 **Edit**：
   - **Image** → **Change image** → 选 **Canonical Ubuntu** → 版本选 **24.04**（22.04 也行）→ **Select image**。
   - **Shape** → **Change shape** → **Ampere** → 勾 **VM.Standard.A1.Flex**，OCPU 填 **1**、内存填 **6 GB**（有 "Always Free-eligible" 标签）→ **Select shape**。
     如果提示 *Out of capacity*：过几个小时再试，或者换一个 **Availability domain**；实在不行选 **Specialty and previous generation → VM.Standard.E2.1.Micro**（AMD，也是永久免费，慢一些但够用）。
4. **Networking**：用默认的（会新建一个 VCN 和公共子网），确认 **Assign a public IPv4 address** 是选中的（只为了你能 ssh 上去）。
   **不需要开任何入站端口**：机器人只往外连 Discord / Riot / 中转；默认安全规则只开了 22（ssh），不用改。
5. **Add SSH keys**：选 **Generate a key pair for me**，点 **Save private key** 把私钥（`ssh-key-日期.key`）存好——丢了就登录不上了。
6. **Boot volume** 不用改。点最下面 **Create**。等状态变成绿色 **RUNNING**，记下右边的 **Public IP address**。

### 第 3 步：ssh 上去，执行一条命令

**Windows**（PowerShell）：

```powershell
icacls "$HOME\Downloads\ssh-key-日期.key" /inheritance:r /grant:r "$($env:USERNAME):R"
ssh -i "$HOME\Downloads\ssh-key-日期.key" ubuntu@公网IP
```

**macOS**（终端）：

```bash
chmod 600 ~/Downloads/ssh-key-日期.key
ssh -i ~/Downloads/ssh-key-日期.key ubuntu@公网IP
```

第一次连会问 `Are you sure you want to continue connecting`，输入 `yes`。登录进去以后执行：

```bash
REF=<版本 tag 或完整 commit，例如 v2.2.0>
curl -fsSL "https://raw.githubusercontent.com/AODadbase/seamstress/${REF}/cloudbot/install.sh" | sudo SEAMSTRESS_REF="$REF" bash
```

> **固定到一个 tag 或 commit**（不要用 `main`）：下载的安装脚本和它拉下来的代码是同一份，之后 `update.sh` 也默认跟着这个版本，
> 要升级时明确换一个新的 tag / commit（见「日常维护」）。commit 在 GitHub 上点开那次提交，地址栏里那串 40 位的就是。
> 这个功能还没合进 main 时，用分支：`REF=flow/cloudbot`（分支会变，只在测试时用）。
> 仓库如果是私有的，raw 链接打不开：先 `git clone` 到服务器（用 GitHub 的个人访问令牌），`git -C /home/ubuntu/seamstress checkout <tag或commit>`，
> 再 `sudo SEAMSTRESS_REPO=/home/ubuntu/seamstress SEAMSTRESS_REF=<tag或commit> bash /home/ubuntu/seamstress/cloudbot/install.sh`。
> 安装脚本整个包在一个函数里、最后一行才执行：下载到一半断了不会执行半截。

脚本会自己装好 Python、ffmpeg、libopus、espeak-ng，把代码放到 `/opt/seamstress`，然后**依次问你**（密钥输入时不显示）：

| 问什么 | 填什么 |
|---|---|
| 官方 Seamstress 机器人的 Token | 和中转里 `OFFICIAL_BOT_TOKEN` 是同一个（见第 4 步） |
| 官方中转地址 | 例如 `https://seamstress-relay.你的子域.workers.dev` |
| CLOUD_SECRET | **直接回车**让它生成一串；屏幕上会打印出来，第 6 步要用（设好以后输入 `clear` 清屏） |
| Riot API 密钥 | `RGAPI-…`（第 5 步；最好和中转用的不是同一把） |
| 默认服务器 | 你们大多数人在的服：`na1`（北美）/ `euw1` / `kr` / `jp1` / `oc1` / `sg2` … |
| 战报语言 | `zh` 或 `en` |

这些写进 `/etc/seamstress-cloudbot.env`（只有 root 能读，权限 600）。最后脚本装好 systemd 服务 `seamstress-cloudbot`（开机自启，挂了 10 秒后自动重启）。

安全上做了这些（不用你管，知道就行）：代码目录 `/opt/seamstress`（含 `.venv` 和这几个脚本）归 root，机器人进程用的 `seamstress`
用户只能读；它唯一能写的是 `/var/lib/seamstress-cloudbot` 和自己的临时目录。systemd 里开了 `ProtectSystem=strict`、`ProtectHome`、
`NoNewPrivileges`、`PrivateTmp`、`PrivateDevices`、不给任何特权等。（新版的）`update.sh` / `register.sh` 用 sudo 运行，但只执行 root 自己的文件；
如果发现代码目录里有不属于 root、或者属组 / 其他人可写的文件，它们会拒绝运行，让你重新跑一次安装命令（会把旧目录挪走、重新拉一份干净的）。
**注意**：这个检查只在新版脚本里有。用 `db44a06` 装过的机器上，磁盘上的 `update.sh` 还是旧的——见本节开头的提示，直接重跑上面的 `curl` 命令。

还没准备好密钥也没关系：随便填，之后 `sudo nano /etc/seamstress-cloudbot.env` 改，改完 `sudo systemctl restart seamstress-cloudbot`；
或者重新问一遍：`curl … | sudo RECONFIGURE=1 bash`。

### 第 4 步：Discord 开发者后台（官方 Seamstress 应用）

打开 <https://discord.com/developers/applications> → 点官方 Seamstress 应用：

1. 左边 **Bot**：
   - 往下找到 **Privileged Gateway Intents**，打开 **PRESENCE INTENT** 和 **SERVER MEMBERS INTENT** 两个开关 → 页面底部 **Save Changes**。
     机器人在 100 个服务器以内直接打开就能用；超过 100 个服务器 Discord 要求做应用验证（Verification）并单独申请这两个意图。
   - **Token**：用中转里 `OFFICIAL_BOT_TOKEN` 那一个。找不到了才点 **Reset Token**——重置后旧 token 立刻失效，
     要同时更新中转（`npx wrangler secret put OFFICIAL_BOT_TOKEN`）和服务器（`/etc/seamstress-cloudbot.env`）。
2. 左边 **OAuth2** → **Redirects** → **Add Redirect**，填 `<官方中转地址>/link/callback`（例如 `https://seamstress-relay.xxx.workers.dev/link/callback`）→ **Save Changes**。
   （原来的 `<官方中转>/discord/official/callback` 保留。）
3. **语音权限**：现在的"加到服务器"链接只有发消息的权限。要在语音频道的聊天里发战报、进语音念，机器人在**语音频道**里要有
   **查看频道、发送消息、连接、说话**。已经加过机器人的服务器：服务器设置 › 角色 › Seamstress 角色勾上 **连接 / 说话**；
   或者让管理员用这个链接重新授权一次（把 `应用ID` 换成官方应用的 Application ID）：
   `https://discord.com/oauth2/authorize?client_id=应用ID&scope=bot&permissions=3197952`

### 第 5 步：申请 Riot API 密钥

1. 打开 <https://developer.riotgames.com> ，右上角 **LOGIN** 用你的 Riot 账号登录。
2. 首页（Dashboard）就有 **Development API Key**：点 **Regenerate API Key** → 复制 `RGAPI-…`。**这个 24 小时就过期**，先拿来测试。
3. 长期用：上面菜单 **Register Product** → 选 **Personal API Key** → 写产品名（Seamstress Discord Bot）和用途
   （"Discord bot for my own community: after a game ends, fetch match-v5 / spectator-v5 for players who linked their Riot ID, to post a match summary"）→ 提交。
   批下来以后在 **Apps** 里能看到不过期的密钥。个人密钥的额度是每秒 20 次、每 2 分钟 100 次，机器人默认就按这个限流。
   用户多了（同时在线打游戏的绑定用户超过几十人）要申请 **Production API Key**（Register Product → Production），批下来后在
   `/etc/seamstress-cloudbot.env` 加一行 `RIOT_RATE=500:10,30000:600`（按批给你的额度填）。
4. 密钥要放两处：服务器（第 3 步问过的 `RIOT_API_KEY`）和中转（第 6 步）。换密钥时两处都换。
5. **建议中转和服务器用两把不同的密钥**（如果 Riot 允许你再登记一个产品，例如再 Register Product 一个 "Seamstress Relay (linking)"）：
   Riot 的额度按密钥算，中转只在有人 `/绑定` 时用一点点，分开以后玩家刷绑定命令也挤不到云端查战报的额度。
   拿不到第二把就用同一把：中转那边已经限流（每人每 10 分钟 5 次；每个服务器每小时 60 次，其中每个人最多占 10 次，一两个人刷不完整个服务器的额度），
   遇到 Riot 的 429 也会整体停下来等。

### 第 6 步：中转里设两个机密，重新部署中转

在你自己电脑上，进仓库的 `relay` 目录（之前部署官方中转的地方）：

```bash
cd relay
npx wrangler secret put RIOT_API_KEY     # 粘贴 RGAPI-…，回车
npx wrangler secret put CLOUD_SECRET     # 粘贴第 3 步屏幕上打印的那串（和服务器上 /etc/seamstress-cloudbot.env 里的一样）
npx wrangler deploy                      # 部署新版中转（带 /link 和 /cloud/links）
```

`RIOT_API_KEY` 这里填第 5 步说的"中转用的那把"（只有一把就填同一把）。`CLOUD_SECRET` 现在还用来给 `/绑定` 的授权按钮签名
（按钮只对点命令的那个人有效、10 分钟过期），所以一定要设。想单独用一串签名密钥也可以：`npx wrangler secret put LINK_TOKEN_SECRET`（可选）。

可选：`wrangler.toml` 的 `[vars]` 里 `DEFAULT_REGION = "na1"` 改成你们的服（查不到玩家在哪个服时用）。

### 第 7 步：注册斜杠命令

回到 ssh 窗口：

```bash
sudo /opt/seamstress/cloudbot/register.sh
```

看到 `已注册：/link、/绑定、/unlink、/解绑` 就好了。Discord 客户端里可能要过一两分钟（或者重开 Discord）才看得到。
想先在一个服务器里试：`sudo /opt/seamstress/cloudbot/register.sh --guild 服务器ID`（立刻生效）。

### 第 8 步：试一下

1. 在服务器里输入 `/绑定`，不填参数 → 点 **用 Discord 关联绑定** → 浏览器里授权 → 页面写"已绑定 名字#tag"。
   - Discord 里没关联 Riot 账号（用户设置 › 关联 › 英雄联盟）的人：用 `/绑定 riot_id:名字#tag`，按提示把召唤师头像换成指定的默认头像，
     2 分钟内点 **我换好了**（防止冒充别人；绑定后可以换回去）。
   - 不想要了：`/解绑`。
2. 进一个语音频道，开一局英雄联盟。打完后 1–8 分钟，语音频道的聊天里出现战报，机器人进来念一段再离开。
3. 看日志：

```bash
sudo journalctl -u seamstress-cloudbot -f            # 实时（Ctrl+C 退出）
sudo journalctl -u seamstress-cloudbot -n 200 --no-pager
```

正常的日志：`已连上 Discord：Seamstress#…，N 个服务器`；打完一局后 `对局 … 的战报已发出`、`语音播报：ok`。

---

## 日常维护

> ⚠️ 用 `db44a06` 装过的机器（目前还没有）：**不要运行本地的 `update.sh`**，直接重跑第 3 步的 `curl` 命令（见第 1 步前的提示）。
> 下面的 `update.sh` 只适用于用新版安装脚本装的机器。

| 要做的 | 命令 |
|---|---|
| 更新并重启（同一个 tag / 分支） | `sudo /opt/seamstress/cloudbot/update.sh` |
| 升级到新版本 | `sudo SEAMSTRESS_REF=<新 tag 或 commit> /opt/seamstress/cloudbot/update.sh`（记下来，之后的 update.sh 都跟着它） |
| 重启 / 停止 / 状态 | `sudo systemctl restart seamstress-cloudbot` / `stop` / `status` |
| 改密钥 | `sudo nano /etc/seamstress-cloudbot.env`，然后重启 |
| 关掉语音播报 | env 文件里 `VOICE=0`，然后重启 |
| 看日志 | `sudo journalctl -u seamstress-cloudbot -f` |

日志里出现 `Riot 密钥无效或过期`：开发密钥 24 小时过期了，换成新的（服务器 env 文件 + `wrangler secret put RIOT_API_KEY`）。

`LOG_LEVEL=DEBUG` 只会让机器人自己的日志更详细；Discord 库和网络库的日志固定在 INFO 以上（DEBUG 时它们会把每个网关事件、
包括没绑定的人的在线状态原样写进日志，所以关掉了）。

## 它是怎么判断的（给以后改代码的人）

- 只处理**绑定过的人**的语音 / 在线状态；其他人的事件直接丢掉，不记日志（`LOG_LEVEL=DEBUG` 也一样）。没有人"已绑定 + 在语音 + 在玩英雄联盟"时不发任何 Riot 请求。
  绑定表每个服务器缓存 60 秒：`/解绑` 最多 1 分钟后生效。
- 云顶之弈（富状态文字里有 TFT / 云顶）不算英雄联盟，不查。
- Discord 在线状态里英雄联盟那一项**带富状态**（关联了 Riot 账号的人会显示"游戏中 / 选择英雄"这类文字）→ 看文字变化判断开始 / 结束，
  开局只问一次 spectator（拿对局 id 和名单）；**没有富状态** → 每 10 分钟问一次 spectator，进了对局改成每 60 秒，英雄联盟从状态里消失也立刻问一次。
- 同一局里所有绑定了的人只问一次（spectator 的参赛名单 = 组排）。
- **发到哪里**：对局结束时，每个绑定了的人——**此刻在某个语音频道里** → 那个频道；不在语音、但**结束前 10 分钟内**从某个语音频道离开 →
  那个频道；都不是（这局根本没进语音、或者早走了）→ 他不触发发送。一个人在几个服务器都绑定了，只算他**当前（或最近）所在**的那个服务器，
  其他服务器什么都不会收到。"最后待过的频道"离开 15 分钟就忘掉（对局还没判定结束的人不忘，等判定完）。每个语音频道发一份；谁都不在语音里 → 这局不查也不发。
  "结束前 10 分钟"从最后一次确认这局还在打的时刻算（Riot 长时间出错、很晚才发现结束时，打完就挂语音的人照样能收到）。
  **跨服务器跳频道**：一个人在结束前从服务器 A 的语音跳到服务器 B 的语音，按"此刻在哪就发哪"，B 会收到一份（他本人）；A 里还在语音的队友
  照样触发 A 的那一份——**两边各收一份**，这是故意的。
- Gateway 重连时还没恢复（unavailable）的服务器先不动，等 Discord 说它恢复了再按当时的语音状态重建；重连后才发现离开了语音的人，
  离开时刻按"最后一次确认他还在语音里"算，不按重连的时刻。
- 同一服务器里软件已经发过这一局 → 云端让路（见开头）。
- **Riot 出错**：只有 Riot 明确回"查不到"（404）才算对局结束。Riot 偶尔出 5xx、连不上、被限流时当"不知道"，按原来的节奏接着问
  （对局中 60 秒一次）；连续 30 分钟都是"不知道"才放弃这一局（日志里有一行）。
- 对局结束后第 60、120、240、480 秒查 match-v5，拿到就发，四次都是"还没有"就放弃（日志里有一行）；查的时候 Riot 出错不算次数。
- 重开局（提前投降）只发一张文字卡，不进语音念。
- 代码：`cloudbot/presence.py`（状态机）、`riot.py`（限流 / 429 退避）、`adapter.py`（match-v5 → 战报数据，降级清单在文件开头）、
  `main.py`（入口）；中转里的绑定在 `relay/src/index.js` 的「云端机器人」一段。

## 已知限制

- 云端让路只对**经官方中转发的软件战报**有效：官方机器人（Link）模式中转从 key 知道服务器；自带机器人模式软件没带服务器 id 时
  （旧版软件、升级后没打开过设置），中转自己查频道属于哪个服务器（每个频道每天最多问 Discord 一次）。
  用 Webhook 发、软件用的是自己部署的中转（云端看不到那边的记录）、或者软件比云端发得晚时，同一局在文字频道和语音频道聊天里还是会各有一份。
- 云端拿不到的（只有本机软件才有）：成就、名人堂、SS币、押注 / 单挑、平均段位、本机评分修正、AI 短评、偷龙标记。详见 `adapter.py` 开头。
- 富状态的真实文字（"In Game" 等）是按 Riot 客户端的说法猜的；认不出的文字会退回 10 分钟轮询，不会漏，只是慢一点。
- 手动绑定（换头像确认）仍是 2 分钟：summoner-v4 的头像有缓存，换完可能要等一会儿才变；按钮会提示"再点一次"，等真机实测后再决定要不要放宽到 5 分钟。
- 斗魂（Arena）对局数据里偶尔缺 `playerSubteamId` 时，整卡不出（只有八维对比），不会崩；Riot 正常都带这个字段，暂不处理。
- systemd 没加 `MemoryDenyWriteExecute`：语音用到的 PyNaCl（cffi）和 ctypes 回调需要可写可执行的内存，加了会让语音播报失败。

## 修订记录

- 2026-12-17 审查第 1 轮（CLOUDBOT-REVIEW-1）修复：Riot 临时错误不再当成对局结束（B1）；战报只发到结束时（或结束前 10 分钟内）真的在语音里的人的频道，
  不跨服务器（B2）；安装脚本代码目录归 root、systemd 加固、固定 tag / commit 安装（S1）；中转 `/绑定` 和「我换好了」限流、尊重 Riot 429（S2）；
  DEBUG 日志不写原始网关事件（S3）；同一服务器里软件发过的局云端让路（S4）；Gateway 重连后按缓存重建语音状态（S5）；对局结束待查时不把人挂住（S6）；
  `/绑定` 授权按钮带签名 token、只认已验证的 Riot 关联、state 一次性（S7）；绑定表缓存 60 秒、TFT 跳过、重开局不念等。
  **部署步骤的变化**：第 3 步改成带 `SEAMSTRESS_REF` 的固定版本安装命令；第 5 步建议中转和服务器各用一把 Riot 密钥；第 6 步 `CLOUD_SECRET` 现在必须设
  （给授权按钮签名），可选 `LINK_TOKEN_SECRET`；「日常维护」里升级要带新的 `SEAMSTRESS_REF`。已经用老脚本装过的服务器：重新跑一次第 3 步的命令。
- 2026-12-17 审查第 2 轮（CLOUDBOT-REVIEW-2）修复：重连时 unavailable 的服务器不再被当成"所有人离开语音"，恢复时（`on_guild_available`）再重建（N1）；
  "结束前 10 分钟"从最后一次确认还在打的时刻算，进行中对局的人不清"最后待过的频道"（N2）；老安装迁移：README 醒目提示、启动时发现代码目录
  可被服务用户写入就报错、安装脚本删掉旧版加的 `safe.directory`（N3）；中转在自带机器人客户端没带服务器 id 时自己查（R1）；服务器绑定额度
  每人最多占 10 次（R2）；限流计数在 Durable Object 里原子地检查并记（R3）；所有权检查也拒绝属组 / 其他人可写的文件，并且不再因为 `.venv`
  里的符号链接（权限位永远是 777）误判（R4）；重连后离开时刻用最后一次看到在语音的时刻（R5）；重建时空的在线状态不喂（R6）；跨服务器两边各一份的说明（R7）。
  **部署步骤的变化**：没有新步骤；中转要重新 `npx wrangler deploy` 一次（第 6 步）。
