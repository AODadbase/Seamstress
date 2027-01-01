# Seamstress 云端机器人：不开软件也自动发战报

官方 Seamstress 机器人另开一个**常驻进程**，放在一台永久免费的云服务器上。它一直连着 Discord，
看到「已绑定 Riot ID 的人在语音频道里打英雄联盟」，就在对局结束后：

1. 向 Riot 官方接口取这一局的完整数据（match-v5 + 时间线），用和 Seamstress 软件**同一套**评分 / 称号 / 画图代码生成战报；
2. 把战报整卡（图片 + 下拉 / 按钮）发到**这些人所在语音频道自带的文字聊天**里（经官方中转发，按钮、去重都和软件一样）；
3. 进语音频道念一段播报，念完离开（配了 Azure 用 Azure 的声音；没配 Azure 只发文字，见「只用听得懂的声音」）。

玩家要做的只有一次：在服务器里用 `/绑定`（英文 `/link`）。不用装软件、不用开着电脑。

> 和软件自己发的战报是同一个 `match_id`（对局的纯数字 gameId），发到同一个频道时中转只留第一条。
> **同一个服务器里软件已经发过这一局，云端就不再发文字战报**：软件结算时立刻发，云端最早在结束后 60 秒才发，
> 中转记下"这个服务器发过这一局"，云端来的时候让路。软件那份更完整（成就、名人堂、押注……）。例外见文末「已知限制」。
> **语音照常念**（2026-12-19 起）：官方机器人模式的软件自己进不了语音，所以由云端念；软件用自己的机器人已经念过这个频道 → 云端认领不到，不重复念。
> 这一局的人都离开了那个语音频道、或者都已经进了下一局，就不念；兜底是对局结束超过 45 分钟（`VOICE_FRESH_S`）也不念。
> Riot 不开放详情的模式（例如海克斯大乱斗）云端拿不到这一局的数据，不发文字战报。**语音**（2026-12-19 起）：开着软件、用官方机器人模式的人
> 发战报时会顺带一小包结构化结果（只有 puuid 和编号，没有文字），云端在对局结束后去中转取来念（经典版台词，名字用云端开局时记下的名单）；
> 没人开着软件就不念。

---

## 你（George）要做的事：从零开始，一共 9 步

> 这一版按"什么都还没有"的顺序写：先建 Discord 应用 → 拿 Riot 密钥 → 部署官方中转 → 开一台免费云服务器（Google Cloud）装机器人 → 注册命令 → 拉进服务器 → 试。
> 已经做过的步骤（比如已经有官方 Seamstress 应用、已经部署过中转）直接跳过，按里面写的"检查"核对一下就行。
> 全部做完大约 1 小时（不算等 Riot 批长期密钥的时间）。**标 ✋ 的是只能你自己动手的**（要登录你的账号、绑卡、点授权）。

**先准备一个记事本**，下面会陆续拿到这些值，都记进去（除了最后两列，其余都是机密，别发到群里）：

| 名字 | 在哪拿 | 用在哪 |
|---|---|---|
| Application ID（应用 ID） | 第 1 步 | 中转 `wrangler.toml` 的 `OFFICIAL_APP_ID`、邀请链接 |
| Bot Token | 第 1 步 | 中转 `OFFICIAL_BOT_TOKEN` + 服务器 `DISCORD_TOKEN`（同一个） |
| Client Secret | 第 1 步 | 中转 `OFFICIAL_CLIENT_SECRET` |
| Riot API 密钥 `RGAPI-…` | 第 2 步 | 中转 `RIOT_API_KEY` + 服务器 `RIOT_API_KEY` |
| 官方中转地址 `https://seamstress-relay.….workers.dev` | 第 3 步 | 服务器 `RELAY_URL`、Discord 的 Redirect、软件 |
| CLOUD_SECRET | 第 6 步自动生成 | 中转 + 服务器（同一串） |
| （Oracle 才需要）服务器公网 IP、ssh 私钥 | 第 5 步 | 自己电脑上 ssh 登录 |

> ⚠️ **关于旧版（`db44a06`）**：目前**还没有人装过**旧版云端机器人，这一条可以跳过。用 `db44a06` 的安装脚本装过的机器：
> **不要运行那台机器上本地的 `/opt/seamstress/cloudbot/update.sh`**（旧脚本、没有任何检查），**直接重跑第 6 步的 `curl` 命令**——
> 它会把旧目录挪走、重新拉一份归 root 的代码、换上加固的 systemd 服务，并删掉旧版加的 `safe.directory=/opt/seamstress`。

### 第 1 步 ✋：Discord 开发者后台，建（或检查）官方 Seamstress 应用

打开 <https://discord.com/developers/applications> ，用你的 Discord 账号登录。

1. 还没有应用：右上角 **New Application** → 名字填 `Seamstress` → 勾同意 → **Create**。已经有了就点进去。
2. 左边 **General Information**：复制 **Application ID**，记下来。（**Interactions Endpoint URL** 先不用管，第 7 步脚本会自动填。）
   顺便可以上传头像（仓库里 `assets/` 有图标）。
3. 左边 **Bot**：
   - **Reset Token** → 确认 → 复制 Token，记下来（只显示这一次；以后重置了，旧的立刻失效，中转和服务器两处都要换）。
     如果中转里已经设过 `OFFICIAL_BOT_TOKEN`、你手上还有那个 token，就别重置，直接用它。
   - **Public Bot**：想让别人也能把机器人拉进他们的服务器就开着；只给自己的服务器用可以关掉。
   - 往下找到 **Privileged Gateway Intents**，打开 **PRESENCE INTENT** 和 **SERVER MEMBERS INTENT** → 页面底部 **Save Changes**。
     （**MESSAGE CONTENT INTENT** 不用开。语音状态 Voice States 不是特权意图，不用在这里开。）
     100 个服务器以内直接开就能用；超过 100 个服务器 Discord 要求做应用验证（Verification）并单独申请这两个意图。
4. 左边 **OAuth2**：
   - **Client Secret** → **Reset Secret** → 复制，记下来。（Client ID 就是 Application ID。）
   - **Redirects** → **Add Redirect**，加**两条**（第 3 步拿到中转地址后再回来填也行）：
     `https://<官方中转地址>/discord/official/callback`（软件里"一键加官方机器人"用）
     `https://<官方中转地址>/link/callback`（Discord 关联绑定用；目前 Discord 不返回 Riot 关联，这条留着备用）
     → **Save Changes**。

### 第 2 步 ✋：申请 Riot API 密钥

1. 打开 <https://developer.riotgames.com> ，右上角 **LOGIN** 用你的 Riot 账号登录。
2. 首页（Dashboard）就有 **Development API Key**：点 **Regenerate API Key** → 复制 `RGAPI-…`。**这个 24 小时就过期**，先拿来把整套装起来、测试。
3. 长期用：上面菜单 **Register Product** → 选 **Personal API Key** → 写产品名（Seamstress Discord Bot）和用途
   （"Discord bot for my own community: after a game ends, fetch match-v5 / spectator-v5 for players who linked their Riot ID, to post a match summary"）→ 提交。
   批下来以后在 **Apps** 里能看到不过期的密钥，到时候按「日常维护 › 换 Riot 密钥」两处都换掉。个人密钥的额度是每秒 20 次、每 2 分钟 100 次，机器人默认就按这个限流。
   用户多了（同时在线打游戏的绑定用户超过几十人）要申请 **Production API Key**，批下来后在 `/etc/seamstress-cloudbot.env` 加一行
   `RIOT_RATE=500:10,30000:600`（按批给你的额度填）。
4. 能再登记一个产品（例如 "Seamstress Relay (linking)"）的话，**中转和服务器用两把不同的密钥更好**：Riot 额度按密钥算，
   玩家刷 `/绑定` 挤不到云端查战报的额度。拿不到第二把就用同一把（中转那边已经限流，遇到 429 也会整体停下来等）。

### 第 3 步：部署官方中转（Cloudflare Workers，免费）

在**你自己的电脑**上做。要先装 **Node.js LTS**（<https://nodejs.org>）和 git，有一个 Cloudflare 账号（免费的就行，✋ 注册在 <https://dash.cloudflare.com/sign-up>）。

1. 拿到代码并进 `relay` 目录：
   ```bash
   git clone https://github.com/AODadbase/seamstress.git
   cd seamstress/relay
   ```
2. 用记事本 / VS Code 打开 `relay/wrangler.toml`，把 `OFFICIAL_APP_ID = ""` 改成你的 Application ID，例如 `OFFICIAL_APP_ID = "1234567890123456789"`；
   `DEFAULT_REGION = "na1"` 改成你们大多数人在的服（`na1` / `euw1` / `kr` / `jp1` / `oc1` / `sg2` …）。保存。
3. 登录 Cloudflare 并设机密（每条命令回车后提示 `Enter a secret value`，粘贴对应的值再回车；输入时不显示）：
   ```bash
   npx --yes wrangler@3 login                              # ✋ 浏览器里登录 Cloudflare、点 Allow
   npx --yes wrangler@3 deploy                             # 第一次部署（先把 Worker 建出来，才能设机密）
   npx --yes wrangler@3 secret put OFFICIAL_BOT_TOKEN      # 第 1 步的 Bot Token
   npx --yes wrangler@3 secret put OFFICIAL_CLIENT_SECRET  # 第 1 步的 Client Secret
   npx --yes wrangler@3 secret put RIOT_API_KEY            # 第 2 步的 RGAPI-…（中转用的那把）
   ```
   `wrangler deploy` 最后会打印 `https://seamstress-relay.<你的子域>.workers.dev`：这就是**官方中转地址**，记下来。
   第一次用 Workers 时 Cloudflare 会让你起一个 `workers.dev` 子域，随便起。
4. **检查**：浏览器打开 `https://<官方中转地址>/ping`，看到 `"official":true` 就对了。是 `false` → 机密没设上或 `OFFICIAL_APP_ID` 没改，重做 2–3。
5. 回到第 1 步的 OAuth2 › Redirects，把两条地址填好保存（如果刚才没填）。

`CLOUD_SECRET` 先不设，第 6 步服务器会生成一串，再回来设。

### 第 4 步 ✋：注册 Google Cloud（免费层）

> 推荐 Google Cloud：注册审核比 Oracle 宽松。免费层的 **e2-micro**（2 个共享 vCPU、1 GB 内存、x86）够跑机器人：安装脚本发现内存不到 2 GB，
> 会自动加一个 2 GB 的交换文件（swap），装依赖和运行时都不会被内存撑爆。Oracle 的做法放在本节最后，作为备选。

1. 打开 <https://cloud.google.com/free> ，点 **Get started for free**（开始免费使用），用你的 Google 账号登录。
2. 选国家 / 地区、同意条款；填地址和信用卡（**身份验证用**）。新账号送 **300 美元、90 天**的试用额度。
3. 进到控制台 <https://console.cloud.google.com> 后，它会自动建一个项目（`My First Project`），用它就行。
4. **90 天试用结束前要点一次升级**：控制台顶上横幅（或 **Billing › Overview**）点 **Upgrade / Activate full account**。
   不升级的话，试用到期后 Google 会**停掉并在 30 天后删掉**这台机器。升级后免费层照样免费，只按超出部分收费。

**会花的钱（说清楚）**：e2-micro 本身、30 GB 标准硬盘都在永久免费层里；但 **公网 IPv4 地址不在免费层**，约 **0.005 美元 / 小时 ≈ 每月 3.65 美元**。
机器人要往外连 Discord / Riot，这个地址省不掉（不用公网地址就得买 Cloud NAT，更贵）。前 90 天由 300 美元额度抵掉，之后每月 3–4 美元。
下面第 5 步里的几个选项**一定要按写的选**（地区、硬盘类型、网络层级），选错了会多花钱。

### 第 5 步 ✋：建一台免费的虚拟机（VM）

1. 控制台左上角 **☰ → Compute Engine → VM instances**。第一次会让你 **Enable**（启用）Compute Engine API，点了等一两分钟。
2. 点 **Create instance**（创建实例）：
   - **Name**：`seamstress-bot`
   - **Region**：只能选这三个之一，其他地区不免费：`us-west1`（俄勒冈，离北美西岸玩家近）、`us-central1`（爱荷华）、`us-east1`（南卡罗来纳）。**Zone** 随便。
   - **Machine configuration**：系列选 **E2**，类型选 **e2-micro**（右边价格估算会写 free tier / 每月 X 美元都没关系，免费额度在账单里抵）。
3. 左边 **OS and storage**（或 **Boot disk**）点 **Change**：
   - **Operating system**：`Ubuntu`；**Version**：**Ubuntu 24.04 LTS**（选 **x86/64** 的那个，不要选带 Pro 的，也不要选 Arm64）。
   - **Boot disk type**：改成 **Standard persistent disk**（默认的 Balanced 不免费，每月约 1–3 美元）。
   - **Size**：`30` GB（免费上限）。→ **Select**。
4. 左边 **Networking**：
   - 防火墙的 **Allow HTTP / HTTPS traffic** 都**不要勾**（机器人只往外连，不需要开任何端口）。
   - **Network interfaces** 展开 `default` → **Network Service Tier** 改成 **Standard**（流量免费额度大很多）。External IPv4 address 保持 **Ephemeral**。
5. 其他都不用动（**Data protection / 备份快照**如果默认勾了就取消：快照不免费）。点最下面 **Create**。
6. 等一会儿列表里出现绿色勾 ✅，就建好了。

> 不需要自己管 ssh 密钥：Google 在网页里就能直接登录（第 6 步）。

<details>
<summary>备选：Oracle Cloud（注册被风控拒了就别折腾，用上面的 Google Cloud）</summary>

1. 打开 <https://www.oracle.com/cloud/free/> → **Start for free**，填邮箱、国家、密码、账户名；**Home Region 选了不能改**；绑信用卡验证（不扣钱）。
2. 登录后 **☰ → Compute → Instances → Create instance**：Image 选 **Canonical Ubuntu 24.04**；Shape 选 **Ampere › VM.Standard.A1.Flex**（1 OCPU、6 GB），
   没容量就换 Availability domain 或选 **VM.Standard.E2.1.Micro**；Networking 默认、勾 **Assign a public IPv4 address**；
   SSH keys 选 **Generate a key pair for me** 并 **Save private key**；**Create**，记下 Public IP。
3. 第 6 步用"自己电脑上 ssh"的方式登录（用户名 `ubuntu`）。Oracle 会回收长期闲置的免费实例，机器人常驻一般不会被判闲置。

</details>

### 第 6 步：登录服务器，执行一条命令装机器人

**Google Cloud（最简单）**：在 **VM instances** 列表里，`seamstress-bot` 那一行右边点 **SSH**，浏览器弹出一个黑色终端窗口（第一次要点 **Authorize**）。
用户名是你 Google 账号的名字，可以直接用 `sudo`。

**或者用自己电脑上的 ssh**（Oracle 必须这样；`ssh-key-日期.key` 是第 5 步存的私钥）：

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

第一次连会问 `Are you sure you want to continue connecting`，输入 `yes`。

登录进去以后（两种方式都一样）执行（`REF` 换成最新的版本 tag，
在 <https://github.com/AODadbase/seamstress/tags> 看；要包含这份说明对应的改动，小内存机器自动加 swap 是 `v2.2.2` **之后**才合进来的：比 `v2.2.2` 新的 tag 还没出来时，
填 main 上最新一次提交的 40 位 commit，在 <https://github.com/AODadbase/seamstress/commits/main> 点右边的复制按钮）：

```bash
REF=<最新的 tag，或者 main 上最新的 40 位 commit>
curl -fsSL "https://raw.githubusercontent.com/AODadbase/seamstress/${REF}/cloudbot/install.sh" | sudo SEAMSTRESS_REF="$REF" bash
```

> **固定到一个 tag 或 commit**（不要用 `main`）：下载的安装脚本和它拉下来的代码是同一份，之后 `update.sh` 也默认跟着这个版本，
> 要升级时明确换一个新的 tag / commit（见「日常维护」）。commit 在 GitHub 上点开那次提交，地址栏里那串 40 位的就是。
> 仓库如果是私有的，raw 链接打不开：先 `git clone` 到服务器（用 GitHub 的个人访问令牌），`git -C /home/ubuntu/seamstress checkout <tag或commit>`，
> 再 `sudo SEAMSTRESS_REPO=/home/ubuntu/seamstress SEAMSTRESS_REF=<tag或commit> bash /home/ubuntu/seamstress/cloudbot/install.sh`。

脚本会先看内存（不到 2 GB 就自动建 2 GB 的 `/swapfile`），再装好 Python、ffmpeg、libopus、espeak-ng，把代码放到 `/opt/seamstress`（几分钟），然后**依次问你**（密钥输入时不显示，粘贴后直接回车）：

| 问什么 | 填什么 |
|---|---|
| 官方 Seamstress 机器人的 Token | 第 1 步的 Bot Token（和中转里 `OFFICIAL_BOT_TOKEN` 同一个） |
| 官方中转地址 | 第 3 步的 `https://seamstress-relay.….workers.dev` |
| CLOUD_SECRET | **直接回车**让它生成一串；屏幕上会打印出来，马上要用 |
| Riot API 密钥 | 第 2 步的 `RGAPI-…`（最好和中转用的不是同一把） |
| 默认服务器 | 和第 3 步 `DEFAULT_REGION` 一样 |
| 战报语言 | `zh` 或 `en` |

这些写进 `/etc/seamstress-cloudbot.env`（只有 root 能读，权限 600）。最后脚本装好 systemd 服务 `seamstress-cloudbot`（开机自启，挂了 10 秒后自动重启）。

**接着马上**回到你电脑上第 3 步的 `relay` 目录，把屏幕上打印的那串设进中转：

```bash
npx --yes wrangler@3 secret put CLOUD_SECRET     # 粘贴服务器上打印的那串
```

在这之前机器人日志里会有 `取绑定表失败（HTTP 501）`，正常；设好以后一分钟内自己就好了（还在报就 `sudo systemctl restart seamstress-cloudbot`）。
设好以后在 ssh 窗口输入 `clear` 清屏（以后要再看：`sudo grep CLOUD_SECRET /etc/seamstress-cloudbot.env`）。
`CLOUD_SECRET` 也用来给 `/绑定` 的授权按钮签名，所以一定要设。想单独用一串签名密钥也可以：`wrangler secret put LINK_TOKEN_SECRET`（可选）。

还没准备好某个密钥也没关系：随便填，之后 `sudo nano /etc/seamstress-cloudbot.env` 改，改完 `sudo systemctl restart seamstress-cloudbot`；
或者重新问一遍：`curl … | sudo RECONFIGURE=1 SEAMSTRESS_REF="$REF" bash`。

安全上做了这些（不用你管，知道就行）：代码目录 `/opt/seamstress`（含 `.venv` 和这几个脚本）归 root，机器人进程用的 `seamstress`
用户只能读；它唯一能写的是 `/var/lib/seamstress-cloudbot` 和自己的临时目录。systemd 里开了 `ProtectSystem=strict`、`ProtectHome`、
`NoNewPrivileges`、`PrivateTmp`、`PrivateDevices`、不给任何特权等。`update.sh` / `register.sh` 用 sudo 运行，但只执行 root 自己的文件；
如果发现代码目录里有不属于 root、或者属组 / 其他人可写的文件，它们会拒绝运行，让你重新跑一次安装命令（会把旧目录挪走、重新拉一份干净的）。
安装脚本整个包在一个函数里、最后一行才执行：下载到一半断了不会执行半截。

### 第 7 步：注册斜杠命令 + 交互端点

回到 ssh 窗口：

```bash
sudo /opt/seamstress/cloudbot/register.sh
```

看到这两行就好了：

```
已注册：/link、/绑定、/unlink、/解绑、/connect、/连接软件、/recent、/最近对战、/download、/下载、/voice、/语音、/nickname、/代称
交互端点已设为 https://seamstress-relay.….workers.dev/discord/interactions
```

第二行是把官方应用的 **Interactions Endpoint URL** 指到中转（`/绑定` 和战报上的按钮、下拉框都靠它；Discord 保存前会先 ping 一下中转）。
如果第二行报"交互端点没设上"：确认第 3 步的 `/ping` 是 `"official":true`，再跑一次；还不行就到开发者后台 › General Information ›
**Interactions Endpoint URL** 手动填那个地址 → **Save Changes**。

斜杠命令在 Discord 客户端里可能要过一两分钟（或者重开 Discord）才看得到。想先在一个服务器里试：
`sudo /opt/seamstress/cloudbot/register.sh --guild 服务器ID`（立刻生效）。

### 第 8 步 ✋：把机器人拉进你的 Discord 服务器

浏览器打开（`应用ID` 换成第 1 步的 Application ID），选服务器 → **授权**：

```
https://discord.com/oauth2/authorize?client_id=应用ID&scope=bot&permissions=3197952
```

`3197952` = 查看频道、发送消息、嵌入链接、附加文件、**连接、说话**。机器人在**语音频道**里要有这些权限才能在语音频道的聊天里发战报、进来念。
（软件里"一键加官方机器人"走的也是这套权限。）已经用旧链接（只有文字权限）加过的服务器：服务器设置 › 角色 › Seamstress，勾上 **连接** 和 **说话**，
或者用上面的链接再授权一次。语音频道单独设了权限的，记得那个频道里也给 Seamstress 角色放开。

### 第 9 步：试一下

1. **检查机器人在线**：Discord 成员列表里 Seamstress 是绿点。服务器上看日志：
   ```bash
   sudo journalctl -u seamstress-cloudbot -n 50 --no-pager
   ```
   有 `已连上 Discord：Seamstress#…，N 个服务器` 就对了。
2. **绑定**：在服务器里输入 `/绑定 riot_id:名字#tag`，机器人会显示这个号现在的召唤师头像，确认是自己的号就在 10 分钟内点 **是我，绑定**。
   （不再要求换头像验证；理论上可以绑别人的号，只影响战报发给谁，不涉及账号安全。）
   - 不填 riot_id 会提示你填。以前的"用 Discord 关联一键绑定"用不了：Discord 不把 Riot 关联开放给第三方应用（实测只返回 Steam 等）。
   - 不想要了：`/解绑`。
   - **用桌面软件发带按钮的战报，但机器人早就被管理员加进来了、自己又没有"管理服务器"权限**：软件 设置 › 战报 › 带按钮的战报 里点
     **复制连接码**，到服务器里**要发战报的那个文字频道**输入 `/连接软件`（英文 `/connect`），把连接码粘到 `code` 里发出去，软件会自动连上。
     这样连上的只能往这个频道发（发命令的人自己在这个频道要能发言），所以普通成员没法借机器人往公告之类的频道发。连接码 1 小时内有效、只能用一次。
3. **打一局**：进一个语音频道，开一局英雄联盟（不是云顶）。打完后 1–8 分钟，**语音频道自带的文字聊天**里出现战报，机器人进来念一段再离开。
4. 实时看日志（Ctrl+C 退出）：
   ```bash
   sudo journalctl -u seamstress-cloudbot -f
   ```
   打完一局后应该有 `对局 … 的战报已发出`、`语音播报：ok`。
5. **每一局念没念、为什么**（2026-12-28 起）：每局每个语音频道最后都有一行固定格式的
   `播报结果：<原因码> 队列=… 路径=… 结束后=…秒`（不含名字、对局号、频道号、密钥）。一条命令统计：
   ```bash
   sudo journalctl -u seamstress-cloudbot --since "7 days ago" | grep -oE "播报结果：[a-z0-9_]+" | sort | uniq -c
   ```
   `ok` 是念出来了；其他原因码的意思见 `cloudbot/main.py` 的 `OUTCOME_CODES`（例如 `no_azure` = 没配 Azure、`left` = 人走了、
   `no_listener` = 结束时谁都不在机器人所在服务器的语音里、`vr_bad_not_in_roster` = 软件交的素材和名单对不上）。
   素材里只有 MVP 对不上名单（比如他刚改了名）时：只靠素材的模式（海克斯大乱斗）念不点 MVP 的经典版，日志里多一行
   `MVP 对不上名单，念不点 MVP 的经典版`；普通队列交给对局详情念。

**出问题先看这几条：**

| 现象 | 多半是 |
|---|---|
| `/绑定` 打出来没反应 / "此交互失败" | 交互端点没设（第 7 步第二行）或中转里 `OFFICIAL_*` 机密没设（`/ping` 不是 `official:true`） |
| 绑定页面报 redirect_uri 错误 | 第 1 步 OAuth2 › Redirects 少了 `/link/callback` 那条 |
| 日志里有 `privileged intents`，服务一直重启 | 第 1 步的 PRESENCE / SERVER MEMBERS 两个开关没开或没 Save |
| 日志里 `Riot 密钥无效或过期` | 开发密钥过了 24 小时：两处都换（见「日常维护」） |
| 日志里 `取绑定表失败（HTTP 403）` / `（HTTP 501）` | 403 = 服务器和中转的 `CLOUD_SECRET` 不一样；501 = 中转里还没设 `CLOUD_SECRET` 或 `RIOT_API_KEY`（第 6 步、第 3 步） |
| 战报发了但机器人不进语音 | 语音频道里 Seamstress 没有"连接 / 说话"（第 8 步） |

### 最后（可选）：让 Seamstress 软件也用上官方中转

软件里"官方中转 / 官方机器人"要知道中转地址：把 `seamstress/config.py` 里的 `OFFICIAL_RELAY = ""` 填成第 3 步的地址，发一个新版本。
不填的话，软件里"官方"选项显示"即将推出"，用户继续用自己的中转 / Webhook；云端机器人照样能用（它只认服务器上的 `RELAY_URL`）。

---

## 日常维护

> ⚠️ 用 `db44a06` 装过的机器（目前还没有）：**不要运行本地的 `update.sh`**，直接重跑第 6 步的 `curl` 命令（见第 1 步前的提示）。
> 下面的 `update.sh` 只适用于用新版安装脚本装的机器。

| 要做的 | 命令 |
|---|---|
| 更新并重启（同一个 tag / 分支） | `sudo /opt/seamstress/cloudbot/update.sh` |
| 升级到新版本 | `sudo SEAMSTRESS_REF=<新 tag 或 commit> /opt/seamstress/cloudbot/update.sh`（记下来，之后的 update.sh 都跟着它） |
| 重启 / 停止 / 状态 | `sudo systemctl restart seamstress-cloudbot` / `stop` / `status` |
| 改密钥 | `sudo nano /etc/seamstress-cloudbot.env`，然后重启 |
| 换 Riot 密钥（开发密钥 24 小时过期 / 长期密钥批下来） | 服务器：`sudo nano /etc/seamstress-cloudbot.env` 改 `RIOT_API_KEY` 再重启；电脑上 `relay` 目录：`npx --yes wrangler@3 secret put RIOT_API_KEY` |
| 让服务器自己每天更新（跟 main） | `sudo /opt/seamstress/cloudbot/update.sh --enable-auto`：每天北京时间 4–5 点检查 main，有新提交就更新、重新注册斜杠命令、重启；关掉用 `--disable-auto`；记录 `journalctl -u seamstress-cloudbot-update -n 30` |
| 改了 `wrangler.toml` / 中转代码 | 电脑上 `relay` 目录：`npx --yes wrangler@3 deploy` |
| 关掉语音播报 | env 文件里 `VOICE=0`，然后重启 |
| 语音改用 AI 版（DeepSeek 写词 + Azure 配音） | 见下面「AI 版语音」 |
| 看日志 | `sudo journalctl -u seamstress-cloudbot -f` |

日志里出现 `Riot 密钥无效或过期`：开发密钥 24 小时过期了，换成新的（服务器 env 文件 + `wrangler secret put RIOT_API_KEY`）。

`LOG_LEVEL=DEBUG` 只会让机器人自己的日志更详细；Discord 库和网络库的日志固定在 INFO 以上（DEBUG 时它们会把每个网关事件、
包括没绑定的人的在线状态原样写进日志，所以关掉了）。

### AI 版语音（可选）

和软件里「播报版本 = AI 版」同一套：DeepSeek 按这一局的数据写台词，Azure 用真人感的声音念。不填就是经典版（题库台词 + espeak-ng）。

1. 拿密钥：
   - DeepSeek：<https://platform.deepseek.com/api_keys> → **创建 API key**（`sk-…`），账户里充一点余额（一局不到一分钱）。
   - Azure 语音：<https://portal.azure.com> → 创建资源 **Speech**（语音服务），**Pricing tier 选 Free F0**，区域选 `East US` 之类；
     建好后在资源的 **Keys and Endpoint** 页复制 **KEY 1** 和 **Location/Region**（例如 `eastus`）。
2. 服务器上打开 env 文件：`sudo nano /etc/seamstress-cloudbot.env`，在最后加（换成你的值）：
   ```
   DEEPSEEK_API_KEY=sk-...
   AZURE_SPEECH_KEY=...
   AZURE_SPEECH_REGION=eastus
   ```
   `Ctrl+O` 回车保存，`Ctrl+X` 退出。
3. `sudo systemctl restart seamstress-cloudbot`，再 `sudo journalctl -u seamstress-cloudbot -n 20 --no-pager`：
   看到 `语音播报：AI 版（DeepSeek 写词 + Azure 配音）` 就对了。打完一局后日志是 `语音播报：ok（ai）`。

- 只填 DeepSeek → AI 台词，没有 Azure 念 → 不念（见下）；只填 Azure → 题库台词、Azure 念。
- 任何一边出错（密钥错、余额不够、超时）→ 这一局用经典版台词，同样交给 Azure 念，日志里 `语音播报：ok（ai_fallback:原因，错误码）`。
- AI 台词念之前会再请 DeepSeek 判一次（和软件里同一套）：判成叫人死 / 自残或人身攻击 → 这一局退回经典版，日志里是 `ai_fallback:text_judge`。判定最多等 3 秒，失败或超时就放行（敏感词表兜底）。每局多一次很小的请求，约多 ¥0.001。更新代码后要跑一次 `update.sh` 才生效。

#### 只用听得懂的声音（2026-12-20 起，`VOICE_CLEAR_ONLY`，默认开）

espeak-ng（服务器自带的系统声音）念中文基本听不懂。现在本来要用它念的台词（海克斯大乱斗、AI 当日额度用完、AI 出错）一律改用 Azure 念；
**服务器没配 Azure → 云端完全不念，只发文字**（启动日志会写一条 WARNING「没配 Azure，云端不会念，只发文字」；只配了 DeepSeek 也一样，而且不会白让它写词）；Azure 这一次失败（超时 10 秒以内放弃）也是只发文字，文字战报不受影响。
- 字数（2027-01-01 起按 **计费字符** 记，和 Azure 账单同一口径）：Azure 把一个汉字算 **2 个**计费字符，字母、数字、标点、空格算 1 个。
  以前用量文件按「一个字算 1 个」记，中文台词少记了一半；升级后同样的局数，`ai_usage.json` 里的 `chars` 会变成以前的约 2 倍，这是改对了，不是多念了。
  经典台词一局约 80 字 ≈ 160 计费字符（最长约 240）。Azure 免费档（F0）每月 50 万计费字符，超了当月剩下的时间念不了（不扣钱）。
  `AZURE_DAILY_CHARS`（默认 15000 计费字符，约每天 90 局中文经典台词）给这一路设了每天上限，到了日志写一条 WARNING
  「Azure 今天已经念了 N 计费字符，到了 AZURE_DAILY_CHARS 的上限」，当天其余对局只发文字。
  AI 版本身受 `AI_DAILY_CAP`（默认 30 局）限制，一局 AI 台词约 60–100 字 ≈ 120–200 计费字符。
  上限按两路合计查（两路记在同一个用量文件），但 AI 那一路不受它限：经典台词先把上限用满、AI 再念，最多每天约 1.5 万 + 0.6 万 = 2.1 万计费字符，一个月约 63 万，超过免费档；实际用量以 Azure 门户 Speech 资源「指标」里的
  「已合成字符数」（Synthesized Characters）为准。要压在免费档里，`AZURE_DAILY_CHARS` 调到 10000 左右，或者换付费档。
- 写 `VOICE_CLEAR_ONLY=0` 回到以前（没有 Azure 时用 espeak-ng 念）。
  启动日志写 AI 版、但每局都是 `ai_fallback:no_key`：密钥格式不对（多了空格 / 引号），重新粘一次。
- 可选：`AZURE_VOICE=zh-CN-XiaoxiaoNeural`（换声音；只能用声音白名单 `seamstress/ai_voice.py` 的 `VOICE_WHITELIST` 里的：
  标准普通话、美式 / 英式英语的 Neural 声音，不要方言、童声、Multilingual。写了别的启动日志会有一条 WARNING，按默认声音念）、`AI_DAILY_CAP=30`（每天最多几局用 AI，0 = 不限，最多 200；
  用量记在 `/var/lib/seamstress-cloudbot/ai_usage.json`）、`VOICE_AI=0`（填了密钥也只用题库台词，配了 Azure 仍用 Azure 念）。
- 音量：`VOICE_VOLUME`（0–1，2026-12-20 起默认 1.0，以前 0.8；峰值归一化到约 -1 dBFS 再乘这个数）。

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
- **`/最近对战`（`/recent`）**：中转收命令、回"正在思考"，经一条常驻 WebSocket（`<RELAY_URL>/cloud/jobs`，`CLOUD_SECRET` 鉴权，新连接顶掉旧的）
  把任务推给云端机器人；云端拉这个人最近 N 场（`count` 5–`RECENT_MAX`，默认 10）排位（单双 + 灵活）/ 单双 / 灵活 / 大乱斗的详情**和时间线**
  （每场 2 个请求，和自动战报同一份输入、同一个 `adapter.build_report`，所以总分和八维和战报完全一样），算出胜负、KDA、常用英雄、分路、
  八维均分和总评，配一张走势 + 雷达合成图（`cloudbot/recent_chart.py`），再改写那条回复。不写盘：同一局十个人的评分行按对局 id 缓存在内存里
  （最多 3000 局，LRU），中转那边任务只在内存里，不写存储。
  **额度**：`/最近对战` 自己一个限流器 `RECENT_BUDGET`（默认 = `RIOT_RATE` 最长窗口的一半 → 个人密钥 50 次 / 2 分钟；比它短的窗口也只用一半），
  在 asyncio 里排队等，不占 Riot 工作线程；全局限流器剩不到最紧窗口的一半时也等 → 自动战报永远有一半额度。
  **换生产密钥**：只改 `/etc/seamstress-cloudbot.env` 的 `RIOT_RATE`（`RECENT_BUDGET` 跟着变，也可以单独写 `RECENT_BUDGET=次数:秒`），
  想放开到 100 场再加 `RECENT_MAX=100`，然后跑一次 `update.sh`（重新注册命令，`count` 的上限跟着变）。
  **慢的任务**：预计超过 20 秒 → 先回"正在查，预计 …"，之后每 2 分钟把已算的部分发一次（标"已算 x/N 场"），最多 13 分钟就收尾；
  每次都给中转发 `{"t":"ack"}`，中转把兜底计时往后推（最长 14 分钟，交互 token 15 分钟失效）。个人密钥下 30 场大约 2–3 分钟。
  **冷却**（内存，重启清零）：10 场以内 1 分钟、20 场以内 2 分钟、30 场 5 分钟（50 场 10 分钟、100 场 20 分钟）；每人同时一个任务；
  超过 20 场的任务全局同时一个；全局同时 4 个。冷却从任务结束时算起；名字打错 / 没有对局不扣冷却。
  拿不到详情的场次在胜负条里显示 ⬛ 占位（不计入统计）。云端断线时中转给 90 秒重连宽限，进行中的任务在新连接上照常收尾。日志每次一行：模式、场数、缓存命中几局、用时（不记 puuid / token）。
  云端不在线 → 立刻回"暂时离线"。代码：`cloudbot/recent.py`、`recent_chart.py`、中转里的 `recentCommand`。
- 代码：`cloudbot/presence.py`（状态机）、`riot.py`（限流 / 429 退避）、`adapter.py`（match-v5 → 战报数据，降级清单在文件开头）、
  `main.py`（入口）；中转里的绑定在 `relay/src/index.js` 的「云端机器人」一段。

## 已知限制

- 云端让路只对**经官方中转发的软件战报**有效：官方机器人（Link）模式中转从 key 知道服务器；自带机器人模式软件没带服务器 id 时
  （旧版软件、升级后没打开过设置），中转自己查频道属于哪个服务器（每个频道每天最多问 Discord 一次）。
  用 Webhook 发、软件用的是自己部署的中转（云端看不到那边的记录）、或者软件比云端发得晚时，同一局在文字频道和语音频道聊天里还是会各有一份。
- 云端拿不到的（只有本机软件才有）：成就、名人堂、SS币、押注 / 单挑、平均段位、本机评分修正、战报卡上的 AI 短评、偷龙标记（语音的 AI 版可以用，见「AI 版语音」）。详见 `adapter.py` 开头。
- 名人堂称号（2.5.0 起）：绑定者在软件里装备的称号，软件会同步到官方中转（只存 pid 和称号 id，90 天不开软件过期）；云端出图前用 `GET /cloud/titles` 查一次本队绑定者，整卡上画称号胶囊、本队第一名 ≥ 铂金时换整卡皮肤。查不到 / 中转是旧版就照发默认卡。文字段落里的点名仍然不写（`fame_announce` 关）。
- 有人反映「称号被别人占用」：软件里会显示一个诊断码，格式是 `pid.kh`（16 位 + 64 位，kh 是他本机钥匙的哈希，不是钥匙本身，拿到也写不进去）。（软件里让用户到 GitHub 的 AODadbase/Seamstress 开 Issue，附诊断码和游戏名#tag。）
  **先确认对方就是这个 Riot 账号的主人**（例如他在你的 Discord 里、平时就用这个号），再在服务器上跑（脚本会先核对诊断码确实属于这个账号，
  防止有人拿别人的 pid 配上自己的 kh 来申诉）：
  `set -a; . /etc/seamstress-cloudbot.env; set +a; cd /opt/seamstress && python3 -m cloudbot.titles_admin 名字 tag 诊断码`（只核对），
  一致后加 `--lock` 再跑一次。
  这样锁直接换成他的钥匙，抢占的人清完也抢不回去；他重开软件就会写入称号。
  （底层是 `POST <中转>/cloud/titles/clear {"pid", "kh"}`，带 CLOUD_SECRET。只给 pid、不带 kh 只是删掉这一条，抢占的人能马上再占，只在本人还没装新版时用。）
- 富状态的真实文字（"In Game" 等）是按 Riot 客户端的说法猜的；认不出的文字会退回 10 分钟轮询，不会漏，只是慢一点。
- 手动绑定：2026-12-18 起改成展示这个 Riot ID 当前的头像、本人点「是我，绑定」即可（换头像核对因为 summoner-v4 要 1–3 分钟才更新、很多人过不了，已去掉）。
- 斗魂（Arena）对局数据里偶尔缺 `playerSubteamId` 时，整卡不出（只有八维对比），不会崩；Riot 正常都带这个字段，暂不处理。
- `/最近对战` 只有排位和大乱斗：海克斯大乱斗的对局详情同样是 403（见下一条）。拿到生产密钥后可以用
  `sudo /opt/seamstress/.venv/bin/python /opt/seamstress/tools/riot_probe_match.py <对局 id>` 复测（只读一局、不打印密钥），
  返回 200 再把它加回模式表（`cloudbot/recent.py` 的 `MODES`、中转的 `RECENT_MODES`、`register_commands.py` 的选项）。
- **海克斯大乱斗等轮换模式云端发不了文字战报**：Riot 对这类对局的 match-v5 详情返回 403（2026-12-18 实测：同一把 Personal key 读排位 200、读海克斯大乱斗 403），换密钥也没用。开着桌面软件的话软件照发（数据来自本机客户端）。
  语音（2026-12-19 起）：`VOICE_RELAY_QUEUES`（默认 `2400`）里的队列结束后云端不等 match-v5，10 秒后去中转取软件交的语音素材，取不到每 15 秒再取，共 6 次，
  之后安静放弃（日志一条 INFO「中转里也没有软件交的语音素材」）。其他队列碰到 403 也会退到这一路。哪天密钥能读这些对局的详情了，
  在 `/etc/seamstress-cloudbot.env` 写 `VOICE_RELAY_QUEUES=`（空）再重启，就恢复完整战报。只对官方机器人模式的软件有效（自带机器人模式的软件自己念）。
- **语音播报的快慢（2026-12-20 起）**：
  - 查对局详情的节奏改成对局结束后第 20、40、70、120、240、480 秒（拿到就停；以前是 60、120、240、480），`MATCH_DELAYS` 可调，
    写 `MATCH_DELAYS=60,120,240,480` 就回到旧节奏。额度：对局中的 spectator 轮询（每局每分钟 1 次）不变；查详情从平均约 2 次变成约 3 次，
    最坏多 2 次。个人密钥 100 次 / 2 分钟，大约同时 40 局在打也不撞额度；429 的退避不变。
  - 快速播报（`VOICE_FAST`，默认开）：官方机器人模式的软件（2.4.0 起）发战报时顺带交一份语音素材，中转存下后通知云端，
    云端确认对局结束后马上取来念，不等对局详情；对局详情照常查、照常发文字，只是不再念第二遍。斗魂不走这一路。
    没开软件、软件连不上中转（国内不开 VPN 时 workers.dev 连不上）、旧版软件 → 和以前一样等对局详情。
    写 `VOICE_FAST=0` 关掉。
  - 什么时候不念（George 2026-12-20，通用规则）：只要这一局的人**还没开下一局**、也还在这个语音频道里，数据一到就照常念，不管晚了多久。
    「已开下一局」= 已经进了下一局的游戏内（Discord 富状态「游戏中」或 spectator 问到新的一局）；选英雄、排队、结算页都不算。
    判断只用状态机手上已有的信息，不为这个多问 Riot。没有富状态、只靠轮询的人，下一局最晚 10 分钟一次的轮询才发现，这段时间里数据到了仍会念。
    斗魂只看战报里那个小队的人，结束时刻也按这个小队自己离开游戏的时刻算。斗魂有人离开游戏后 spectator 按 0、20、40 秒各问一次再回到 60 秒（spectator 常滞后二三十秒），每次有人离开多 2 次调用。
    兜底：结束 45 分钟（`VOICE_FRESH_S`，60–7200 秒可调）还没念就不念了，
    斗魂早出局的从他离开游戏那一刻算（斗魂的对局详情最多查到结束后 30 分钟，45 分钟留了余量）。
  - 最坏情况：中转通知送不到云端时，云端发现结束最多晚一个轮询间隔（60 秒），再加 10 秒取素材；
    有通知时约为软件发帖后几秒。spectator 有时比真正结束晚二三十秒才查不到，通知后的三次查询（0、20、40 秒）不更新"最后一次还在打"，
    所以这段时间里写进来的素材不会被当成"结束前写入"丢掉（代价：对局中伪造的包，如果对局在它写入后约 40–60 秒内结束，挡不住；
    伪造者要有本服务器的 Link key，内容只有名次和固定句子）。
- systemd 没加 `MemoryDenyWriteExecute`：语音用到的 PyNaCl（cffi）和 ctypes 回调需要可写可执行的内存，加了会让语音播报失败。

### 按服务器开关语音播报（`/语音`，2027-01-01）

服务器管理员（有「管理服务器」权限）在 Discord 里用 `/语音 动作:关` 关掉这个服务器的语音播报，`/语音 动作:开` 再打开，
`/语音 动作:状态` 看现在是开是关、今天 AI 语音用了几条。关着时文字战报照发，机器人不进语音、不写 AI 语音稿、不调语音合成，
日志里这一局写 `播报结果：voice_off`。默认是开。

`/语音 动作:上限 count:N`（1–200）：这个服务器每天最多 N 条 AI 语音，超过的念经典台词（不调 DeepSeek，照样进语音）。
`/语音 动作:取消上限` 恢复不限。按 UTC 日期算，**每天北京时间早上 8 点重置**（和 `AI_DAILY_CAP` 同一个日界：GCE 虚拟机默认 UTC）。

开关存在中转（`gs:<服务器>`），云端跟绑定表一起取，最多 1 分钟后生效。中转连不上时用上一次的；关着的服务器另存在
`$STATE_DIRECTORY/voice_off.json`（权限 600，只有服务器号），重启后也不会又开始念。

### 服务器自定义代称（`/代称`，2027-01-01）

服务器管理员（「管理服务器」权限）用 `/代称 设置 词:… 加重英雄1:…`（加重英雄最多 3 个，可不填）设一个「打得菜」的圈内说法。
之后这个服务器的战报短评里，后段、数据确实差的那一个人（送 / 没输出 / 对线崩 / 隐身 / 像挂机 / 肉没用；斗魂：输了下半区出局、
赢了被带着走；「打得不差只是垫底」的不算）可能被说「打得像 它」，**一局最多一次**；他用的是加重英雄之一就换更重的句子。
`/代称 查看` 看现在的设置和今天还能改几次，`/代称 关闭` 关掉，`/代称 试一句` 回一句示例（中转里拿固定模板现填，只有你看得到）。
所有回复只有发命令的人看得到。

- 词：2–8 个字（纯字母 / 数字的至少 3 个），只能用汉字、字母、数字、`_`、`-`，不能全是数字；`@`、提及、链接、Markdown 符号、
  空格、换行都不行。敏感词在中转「设置」时就拒（和 Python 的 `ai_blocklist` 同一份词表，由 `tools/gen_alias_tables.py relay`
  生成进 `relay/src/index.js`，测试逐字比对）；查的时候去掉 `_` / `-`、把 0/1/3/4/5/7 折回字母再查一遍（拆开、换数字绕不过去）。
  中转只搬了 `ai_blocklist` 里的 ZH（中文词）、ZH_RE（中文正则）、EN（英文正则）三张表；`ai_blocklist` 的其余规则（伤害句式 HARM_ZH / HARM_EN、白名单、叙述例外等）
  不在中转里，所以云端读到以后用 Python 再查一遍，撞上的当没配。纯字母的词按整词找：句子里普通单词里夹着这几个字母不算用了它。
- 每个服务器每天（UTC，北京时间早上 8 点重置）最多改 5 次，设置和关闭都算；关了再开照算。和现在一样的设置、本来就关着再关：
  不改、不算次数。
- 加重英雄按英雄 id 比：中文名、称号、英文名、英文代号和常见叫法（悟空 / 猴子 / Wukong、努努 …）都认，中转存的是 id
  （表在 `seamstress/champ_names.json`，同样生成进中转）。认不出的名字直接拒：「没认出 X」。
- 只进这个服务器的文字战报：同一局发到几个服务器时，别的服务器用原来的句子；**语音播报（本机和云端）永远不念代称**，
  念的是这个人换句之前的那一句（语音包里发的也是那一句的 id）。
- 云端只用最近 5 分钟内真从中转拿到的设置：中转连不上超过 5 分钟 = 没有代称，战报照常（不会一直拿缓存里的旧词发）。
- AI 短评：和句子池用同一个每局开关（`ALIAS_RATE`，按对局定种子），而且这一局得有人够格才在提示词里加那一段，并列出能用在谁身上；
  用在前段的人 / 后段但没有真毛病的人 / 第二次都会被退回重写。没配代称时提示词和以前一字不差（评测指纹不变）。
- 日志里只有「代称 开 / 关」和服务器号的散列，不写词。中转的设置里只有词、加重英雄 id 和时间，不存是谁设的。
- 软件里的本机设置（设置 › 战报短评 › 代称）只用于软件里的战报页和你自己的 Webhook / 自带机器人：发到官方机器人（Link 模式）
  的服务器时不带本机代称，那里只认服务器管理员的 `/代称`。
- 暂时的缺口：成员自己的软件在官方机器人（Link 模式）下发到服务器的战报，**还不带**服务器的 `/代称`（只有云端发的带；`/代称 设置`
  的回复里也这么写）。以后可以让中转按 Link key 把这个服务器的代称给软件。

## 修订记录

- 2027-01-01 新增 `/代称`（`/nickname`）：服务器自定义代称（`gs:` 里的 `alias` 字段，和 `/语音` 共用服务器设置）。上线顺序同 `/语音`：
  先 Deploy relay，再 `update.sh`（重新注册命令）。没有新机密、没有新的 Durable Object 迁移。回滚：云端退回上一版（不再读 alias），中转退回上一版。
- 2027-01-01 新增 `/语音`（`/voice`）：按服务器开关云端语音播报 + 每日 AI 语音上限。**上线顺序**（每一步单独做完都不会更差）：
  1. 合并 PR；2. GitHub › Actions › **Deploy relay**（新中转多了命令处理、`/cloud/voice_quota` 和 `/cloud/links` 里的 `settings`，
  旧云端不认这个字段，照旧念；没有新的机密、没有新的 Durable Object 迁移）；3. 服务器上 `sudo /opt/seamstress/cloudbot/update.sh`
  （会重新注册命令，`/语音` 这时才出现）。**一定先中转后云端**：命令先注册、中转还是旧的，点了只会回"—"。
  **回滚**：服务器上退回上一版再跑 `register.sh`（`/语音` 消失，全部照念），然后中转退回上一版；已经存下的 `gs:` 记录留着无害。

- 2026-12-19 `/最近对战` 第二版（第一期）：`count` 场次（5–30，`RECENT_MAX`）、单双 / 灵活分开选、每局取时间线（评分和战报完全一致）、
  走势 + 八维合成图、分段回复、按场次分档冷却、`RECENT_BUDGET`。**部署顺序**：先云端（`update.sh`，会重新注册命令），再中转（Actions › Deploy relay）。
  先云端后中转的这段时间里：新命令里选单双 / 灵活会被旧中转回"模式只能选排位或大乱斗"，`count` 被旧中转忽略（查 10 场），都不会出错。

- 2026-12-19 新增 `/下载`（`/download`）：中转直接回一条只有本人可见的消息，按钮指向中转的 `/dl`（按设备给安装包；国内或判断不了地区经中转代下，其他地区 302 到 GitHub）。代码：中转里的 `downloadCommand`、`dlRoute`。

- 2026-12-19 新增 `/最近对战`（`/recent`）：查某人（自己 / @成员 / Riot ID）最近 10 场排位或大乱斗的汇总，默认只有自己看得到，`public` 选项发到频道（George 12-19 定）。
  **部署步骤的变化**：中转重新 `npx --yes wrangler@3 deploy`（`relay` 目录；没有新的机密、没有新的 Durable Object 迁移）；服务器自动更新拉到新版本后
  会自动重新注册命令（多出 `/recent`、`/最近对战`），日志里出现「/最近对战：已连上中转领任务」就是连上了。

- 2026-12-18 `update.sh`：更新后自动重新注册斜杠命令；支持短 SHA（在 main 最近 300 个提交里解析）；`--enable-auto` 装每日自动更新的 systemd timer（跟 main），`--auto` 远端没变就不动。

- 2026-12-18 新增 `/连接软件`（`/connect`）：机器人已经在服务器里时，任何成员不用管理员再授权，就能把自己的桌面软件连上官方机器人（见第 9 步）。
  连接码 = 软件里 `sha256(verifier)` 前 32 位（和"加机器人"链接里的 state 一样，verifier 不出本机）；拿到的 Link key 只绑定发命令的频道，
  发命令的人在该频道要有查看 + 发言权限；连接码先到先得、取走后到期前不能再用（OAuth 回调也改成先占 state 再建 key）。
  **部署步骤的变化**：中转重新 `npx --yes wrangler@3 deploy`（`relay` 目录）；服务器按「日常维护」升级到带这次改动的 REF 后，
  再跑一次 `sudo /opt/seamstress/cloudbot/register.sh`（多出 `/connect`、`/连接软件`）。软件端要发新版才有「复制连接码」按钮。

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
- 2026-12-17 部署说明重写（从零开始）：按"Discord 应用 → Riot 密钥 → 官方中转 → Oracle → 安装 → 注册命令 → 拉进服务器 → 试"重排成 9 步（上面两条记录里的"第 N 步"是旧编号）。
  补上了之前漏的：部署官方中转本身（`OFFICIAL_APP_ID`、`OFFICIAL_BOT_TOKEN`、`OFFICIAL_CLIENT_SECRET`）、`/discord/official/callback` redirect、
  交互端点（`register.sh` 现在会自动把 Interactions Endpoint URL 指到 `<中转>/discord/interactions`，`--no-endpoint` 跳过）、
  官方 OAuth 加机器人的权限加上 连接 / 说话（`OFFICIAL_PERMS` 52224 → 3197952）、排错表。
- 2026-12-17 服务器换成 Google Cloud（Oracle 注册被风控拒）：第 4–5 步改成 Google Cloud 免费层 e2-micro（us-west1 / us-central1 / us-east1、
  Standard persistent disk 30 GB、Standard 网络层级；公网 IPv4 每月约 3.65 美元不在免费层），Oracle 收进折叠的备选；第 6 步加网页 SSH。
  `install.sh`：内存不到 2 GB 且 swap 不到 1 GB 时自动建 2 GB `/swapfile` 并写 `/etc/fstab`。安装命令的 REF 要用 v2.2.2 之后的 tag 或 commit。
- 2026-12-17 云端语音支持 AI 版：env 里填 `DEEPSEEK_API_KEY` / `AZURE_SPEECH_KEY` + `AZURE_SPEECH_REGION` 就用（`voice.cloud_clip`，和客户端同一套 `make_clip`），出错这一局退回经典版；每日上限 `AI_DAILY_CAP`，用量在服务数据目录。
- 2026-12-19 海克斯大乱斗也能念（方案甲）：软件（官方机器人模式）随战报带结构化语音素材（`seamstress/voice_relay.py`），中转存 `vr:<服务器>:<局>`
  15 分钟、先写为准、`GET /cloud/voice_report` 读一次即删；云端用开局时 spectator 的名单补名字 / 英雄，名次 / 人数 / MVP 不合理就整份不念。
  2026-12-28：素材里的人改按 Riot ID 对（`rid-` + 规整后「名字#tag」的 sha256 前 40 位；本机客户端的 puuid 是 36 位 UUID，和云端密钥看到的
  加密 puuid 永远对不上，以前素材每局都整包作废）。规整 = NFKC + 不分大小写 + 去空白；对不上名单的人只丢那一个，MVP 对不上才整份不念。
  文字战报没发出去、或这个频道已经有人发过，语音也照样念（去重靠语音认领）。
  **部署步骤的变化**：中转要重新 `npx wrangler deploy` 一次；云端 `update.sh`；软件要升级到带这个功能的版本。
- 2026-12-28 内置短评避重复：云端按服务器记"最近用过的短评句子"，存在服务数据目录 `commentary_history.json`，重启后保留。文件里只有加盐散列和句子 id，
  没有玩家名、对局号、服务器 id；每个服务器留最近 30 局，最多 1000 个服务器（约 7 MB），超过时最久没出战报的服务器先被忘掉。
  盐默认存在同一个文件里；想把盐和数据分开，可以在 env 文件里加一行 `SEAMSTRESS_COMMENT_SALT=<任意 32 位以上随机串>`（加了之后文件里不再存盐，
  换盐等于清空历史）。机器人启动时读完这个变量就从环境里删掉，子进程拿不到。
  **部署步骤的变化**：没有必须的新步骤；云端 `update.sh` 一次。
