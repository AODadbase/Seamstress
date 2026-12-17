# Seamstress 云端机器人：不开软件也自动发战报

官方 Seamstress 机器人另开一个**常驻进程**，放在一台永久免费的云服务器上。它一直连着 Discord，
看到「已绑定 Riot ID 的人在语音频道里打英雄联盟」，就在对局结束后：

1. 向 Riot 官方接口取这一局的完整数据（match-v5 + 时间线），用和 Seamstress 软件**同一套**评分 / 称号 / 画图代码生成战报；
2. 把战报整卡（图片 + 下拉 / 按钮）发到**这些人所在语音频道自带的文字聊天**里（经官方中转发，按钮、去重都和软件一样）；
3. 进语音频道用系统声音（espeak-ng）念一段经典版播报，念完离开。

玩家要做的只有一次：在服务器里用 `/绑定`（英文 `/link`）。不用装软件、不用开着电脑。

> 和软件自己发的战报是同一个 `match_id`（对局的纯数字 gameId），发到同一个频道时中转只留第一条；
> 软件发到它设置的文字频道、云端发到语音频道的聊天里，这两处是不同的频道，所以都会有（见文末「已知限制」）。

---

## 你（George）要做的事，一共 8 步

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
curl -fsSL https://raw.githubusercontent.com/AODadbase/seamstress/main/cloudbot/install.sh | sudo bash
```

> 这个功能还没合进 main 时，用分支：`curl -fsSL https://raw.githubusercontent.com/AODadbase/seamstress/flow/cloudbot/cloudbot/install.sh | sudo SEAMSTRESS_BRANCH=flow/cloudbot bash`
> 仓库如果是私有的，raw 链接打不开：先 `git clone` 到服务器（用 GitHub 的个人访问令牌），再 `sudo SEAMSTRESS_REPO=/home/ubuntu/seamstress bash /home/ubuntu/seamstress/cloudbot/install.sh`。

脚本会自己装好 Python、ffmpeg、libopus、espeak-ng，把代码放到 `/opt/seamstress`，然后**依次问你**（密钥输入时不显示）：

| 问什么 | 填什么 |
|---|---|
| 官方 Seamstress 机器人的 Token | 和中转里 `OFFICIAL_BOT_TOKEN` 是同一个（见第 4 步） |
| 官方中转地址 | 例如 `https://seamstress-relay.你的子域.workers.dev` |
| CLOUD_SECRET | **直接回车**让它生成一串；屏幕上会打印出来，第 6 步要用 |
| Riot API 密钥 | `RGAPI-…`（第 5 步） |
| 默认服务器 | 你们大多数人在的服：`na1`（北美）/ `euw1` / `kr` / `jp1` / `oc1` / `sg2` … |
| 战报语言 | `zh` 或 `en` |

这些写进 `/etc/seamstress-cloudbot.env`（只有 root 能读，权限 600）。最后脚本装好 systemd 服务 `seamstress-cloudbot`（开机自启，挂了 10 秒后自动重启）。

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

### 第 6 步：中转里设两个机密，重新部署中转

在你自己电脑上，进仓库的 `relay` 目录（之前部署官方中转的地方）：

```bash
cd relay
npx wrangler secret put RIOT_API_KEY     # 粘贴 RGAPI-…，回车
npx wrangler secret put CLOUD_SECRET     # 粘贴第 3 步屏幕上打印的那串（和服务器上 /etc/seamstress-cloudbot.env 里的一样）
npx wrangler deploy                      # 部署新版中转（带 /link 和 /cloud/links）
```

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

| 要做的 | 命令 |
|---|---|
| 更新到仓库最新代码并重启 | `sudo /opt/seamstress/cloudbot/update.sh` |
| 重启 / 停止 / 状态 | `sudo systemctl restart seamstress-cloudbot` / `stop` / `status` |
| 改密钥 | `sudo nano /etc/seamstress-cloudbot.env`，然后重启 |
| 关掉语音播报 | env 文件里 `VOICE=0`，然后重启 |
| 看日志 | `sudo journalctl -u seamstress-cloudbot -f` |

日志里出现 `Riot 密钥无效或过期`：开发密钥 24 小时过期了，换成新的（服务器 env 文件 + `wrangler secret put RIOT_API_KEY`）。

## 它是怎么判断的（给以后改代码的人）

- 只处理**绑定过的人**的语音 / 在线状态；其他人的事件直接丢掉，不记日志。没有人"已绑定 + 在语音 + 在玩英雄联盟"时不发任何 Riot 请求。
- Discord 在线状态里英雄联盟那一项**带富状态**（关联了 Riot 账号的人会显示"游戏中 / 选择英雄"这类文字）→ 看文字变化判断开始 / 结束，
  开局只问一次 spectator（拿对局 id 和名单）；**没有富状态** → 每 10 分钟问一次 spectator，进了对局改成每 60 秒，英雄联盟从状态里消失也立刻问一次。
- 同一局里所有绑定了的人只问一次（spectator 的参赛名单 = 组排）；结束后每个人所在的语音频道各发一份。
- 对局结束后第 60、120、240、480 秒查 match-v5，拿到就发，四次都没有就放弃（日志里有一行）。
- 代码：`cloudbot/presence.py`（状态机）、`riot.py`（限流 / 429 退避）、`adapter.py`（match-v5 → 战报数据，降级清单在文件开头）、
  `main.py`（入口）；中转里的绑定在 `relay/src/index.js` 的「云端机器人」一段。

## 已知限制

- 软件（官方机器人模式）把战报发到它设置的**文字频道**，云端发到**语音频道的聊天**；中转按「频道 + 对局」去重，所以两处都会出现一份。
- 云端拿不到的（只有本机软件才有）：成就、名人堂、SS币、押注 / 单挑、平均段位、本机评分修正、AI 短评、偷龙标记。详见 `adapter.py` 开头。
- 富状态的真实文字（"In Game" 等）是按 Riot 客户端的说法猜的；认不出的文字会退回 10 分钟轮询，不会漏，只是慢一点。
