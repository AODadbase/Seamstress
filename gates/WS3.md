# WS3 验收（2.0.3）：播报称号 / 六维复合评分 / Discord 机器人 / 配乐

| 项 | 结果 | 位置 | 测试 |
|---|---|---|---|
| 1 播报称号 ≥200 | 215 个（9 传说 8 / 8 史诗 10 / 7 精英 20 / 6 突出 37 / 5 亮眼 49 / 4 扎实 25 / 3 位置局势 16 / 2 情境 6 / 1 强项兜底 24 / 0 通用兜底 20），每个有条件 + 中英文案 + 条件说明 | `seamstress/broadcast.py` | `tests/test_broadcast.py`（几百局合成对局的性质测试：每人一个、同局不重复、稀有表现优先、全 0 / 相同数据 / 斗魂 16 人 / 缺字段都不报错、结果确定） |
| 分配 | 候选值 = 优先级 + 贴合度（0–1）；全场候选从高到低，依次给还没拿到的人发还没发出的称号（贪心稳定匹配）；最后是 20 个无条件兜底（≥ 斗魂 16 人） | `broadcast.assign` | 同上 |
| 2 六维复合评分 | 每维 3–4 个子指标，按本局全场最好归一后加权，0–100；名次按评分；全场都读不到的子指标不参与、权重重分 | `seamstress/sixdim.py` | `tests/test_sixdim.py` |
| 拆解展示 | 回顾页（组队战报）队友折页里"六维拆解"折页（复用 RECAP `fold`）；Discord"详情"按钮 | `ui/debrief.js` `sixFold`、`discord_bot.detail` | `test_debrief.py`、UI 夹具 |
| 3 Discord 机器人 | 主消息 Components V2：总览 / 全场第一 / 每人一段 + "六维图""详情"两个按钮；没有剧透块、没有说明小字 | `seamstress/discord_bot.py` | `tests/test_discord_bot.py`（假中转 / 假 Discord） |
| 中转 | `/discord/post`（Bot token 核对应用 id / 公钥 → 存本局 → 发消息）、`/discord/interactions`（Ed25519 校验，PING→PONG，按钮→仅自己可见）、`/discord/img/<钥匙>/<i>.png`；每局一个 `DiscordStore`，TTL 14 天闹钟清空；token 不落盘 | `relay/src/index.js`、`wrangler.toml`（迁移 v2）、`relay_deploy.py` | `tests/test_relay_discord.py` → `tests/relay_discord_test.mjs`（真 Ed25519 密钥；错签 / 改包 / 换钥 / 缺头 → 401） |
| Webhook 后备 | 机器人没配好或发送失败 → 原 Webhook；剧透块（`\|\|…\|\|`）全部去掉 | `PostGame.send` | `test_discord_bot.py`、`test_postgame.py` |
| 4 团战时刻 | 单杀 / 双杀 / 三杀 / 四杀默认隐藏，设置可开 | 4bde699 | `tests/test_ws3_music.py` |
| 5/6 配乐 | 见下"歌曲核对" | 4bde699 | `tests/test_ws3_music.py` |

**中转没有部署**（George 自己在 设置 › 组排 里重新部署一次；部署会带 v1→v2 迁移）。

## 六维公式（score = 100 × Σ wᵢ·nᵢ / Σ wᵢ；越大越好 nᵢ = 本人 / 全场最高，越小越好 nᵢ = 1 − 本人 / 全场最高）

| 维 | 子指标（权重） | 字段（LCU eog-stats-block / Live Client 事件） |
|---|---|---|
| KDA | KDA (K+A)/max(1,D) 0.30 · 参团率 (K+A)/队伍击杀 0.30 · 每 10 分钟死亡（越少越好）0.25 · 单杀 0.15 | KILLS/DEATHS/ASSISTS；单杀 = ChampionKill 事件无 Assisters（无事件时此项不参与） |
| 输出 | 分均对英雄伤害 0.35 · 伤害占比 0.30 · 伤害 / 金币 0.20 · 分均目标伤害 0.15 | TOTAL_DAMAGE_DEALT_TO_CHAMPIONS、GOLD_EARNED、TOTAL_DAMAGE_DEALT_TO_OBJECTIVES（退回 BUILDINGS / TURRETS） |
| 承伤 | 分均承伤 0.35 · 分均自我减伤 0.25 · 承伤占比（承伤 + 减伤）0.25 · 分均自我治疗 0.15 | TOTAL_DAMAGE_TAKEN、TOTAL_DAMAGE_SELF_MITIGATED、TOTAL_HEAL − TOTAL_HEAL_ON_TEAMMATES |
| 发育 | 分均补刀 0.35 · 经济占比 0.25 · 分均金币 0.20 · 等级 0.20 | MINIONS_KILLED + NEUTRAL_MINIONS_KILLED、GOLD_EARNED、LEVEL |
| 控制 | 分均控制时长 0.45 · 控制占比 0.25 · 分均总控制 0.15 · 分均队友治疗 + 护盾 0.15 | TIME_CCING_OTHERS、TOTAL_TIME_CROWD_CONTROL_DEALT、TOTAL_HEAL_ON_TEAMMATES + TOTAL_DAMAGE_SHIELDED_ON_TEAMMATES |
| 视野 | 分均视野得分 0.45 · 分均插眼 0.25 · 分均排眼 0.20 · 真眼购买 0.10 | VISION_SCORE、WARD_PLACED、WARD_KILLED、VISION_WARDS_BOUGHT_IN_GAME |
| 存活（大乱斗 / 斗魂代替视野） | 存活时间占比 0.50 · 平均每条命 (时长 − 阵亡)/(D+1) 0.25 · 最长存活 0.25 | TOTAL_TIME_SPENT_DEAD（没有时按死亡次数估算，标"≈"）、LONGEST_TIME_SPENT_LIVING |

"经验差 / 对位差"没有做：结算数据里没有分时经验 / 对位快照，不编造。

## 机器人设置步骤（设置 › Discord › 发送方式 = 机器人；设置页里有同样的 6 步，五种语言）

1. https://discord.com/developers/applications › New Application，起名（如 Seamstress）。
2. General Information：复制 **Application ID**、**Public Key** 填进设置。
3. Bot 页：Reset Token，复制 **Token** 填进设置；不需要任何 Privileged Gateway Intent。
4. 设置页"复制邀请链接"：`https://discord.com/oauth2/authorize?client_id=<APP_ID>&scope=bot&permissions=52224`
   （scope 只有 `bot`；权限 52224 = 查看频道 1024 + 发送消息 2048 + 嵌入链接 16384 + 附加文件 32768），浏览器打开，选服务器授权。
5. 填频道 ID（Discord 开发者模式 › 右键频道 › 复制 ID），点"机器人测试发送"——这一步同时把应用 id / 公钥登记到中转。
6. 设置页"复制交互端点地址"：`https://<你的中转>.workers.dev/discord/interactions`，粘贴到 General Information › **Interactions Endpoint URL** 并保存（Discord 立即发签名 PING 验证，另发一次错签名，中转分别回 PONG / 401）。最后保存设置。

前提：中转是 2.0.3 部署的（`/ping` 返回 `discord: true`）；旧中转发送时报 `discord_not_enabled`，自动退回 Webhook。
可选：在 Worker 环境变量里设 `DISCORD_PUBLIC_KEY`，第 5、6 步顺序就无所谓了。

## 歌曲核对

- 大厅 `song 2684869167`：music.163.com/song?id=2684869167 页面核对 = **Spin The Wheel** · Arcane / League of Legends · 专辑《Arcane League of Legends: Season 2 (Soundtrack from the Animated Series)》。✅
- 五杀 `albums 2891046, 35889032, 178441727` = Pentakill《Smite and Ignite》(2014) /《II: Grasp of the Undying》(2017) /《III: Lost Chapter》(2020)：这三个专辑页是前端渲染，本环境抓不到正文，**id ↔ 专辑名未能在线复核**（沿用 4bde699 写入时的对应关系；`test_ws3_music.py` 只用假网易云验证了拼接逻辑）。发版前请在客户端里试听一次"五杀"，确认三张专辑的曲目都是 Pentakill。
- 预览：`seamstress-preview/r203-discord-message.png`（主消息 + 详情收起 / 展开模拟）、`r203-discord-radar.png`（"六维图"按钮的单人高清图，900×1080）。
