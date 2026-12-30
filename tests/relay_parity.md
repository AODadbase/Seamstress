# 中转 proto 2 行为对照表（`relay/src/index.js` ↔ `tests/mock_relay.py`）

F.1 / M14 要求的对照清单。每一格写的是**中转**对该消息的行为；JS 与 mock 必须一致。

- 自动对照：`tests/test_relay_parity.py` 用 `tests/relay_harness.mjs` 在 node 里跑真实的 `Room` 类（假 Durable Object、固定时钟与随机数），
  再用同一组脚本跑 `mock_relay.RoomCore`，逐步比较“谁收到了什么 / 谁被关闭”。5 个脚本：
  `round_open_and_bets`、`late_cancel_does_not_switch`、`stale_rounds_and_hint`、`forward_hold_dup`、`old_client_and_music`、`b1_hint_equals_cur_and_prev`（P7）。
  另有 `node --check relay/src/index.js`。没有 node 时这两组 skip，mock 侧断言（`test_mock_scripts_behave`）仍运行。
- “脚本”列写覆盖这一格的脚本（缩写：RB = round_open_and_bets，LC = late_cancel_does_not_switch，SR = stale_rounds_and_hint，
  FH = forward_hold_dup，OC = old_client_and_music，B1H = b1_hint_equals_cur_and_prev）。
- 通用规则（所有消息）：原始文本 > 8192 个 JS 字符（UTF-16 单元）→ 整条丢弃；不是 JSON 对象 → 丢弃；
  连接还没 hello → 除 hello 外全部丢弃（OC）。

## 1. 每种消息 × 状态

| 消息 | 未锁（round = cur） | 已锁 | round ≠ cur | amount 变小 | amount = 0 | 无 pid（旧客户端 / 无 hello pid） | 超长 / 字段非法 |
|---|---|---|---|---|---|---|---|
| `bet` | 写 `rounds[cur].bets[pid][market]`（绝对值），广播 `bet_snapshot` 给所有人含发送者（RB） | 只回发送者 `bet_err{reason:"locked",cur}`（RB） | `amount>0`：只回发送者 `bet_err{reason:"round",cur}`，不切换、不写（RB） | 忽略，不回（RB） | `rounds[round]` 存在且未锁且有该盘记录 → 删；删的是 cur 才广播；**永不切换 cur**；已锁 / 没记录 → 忽略（LC、RB） | 忽略（OC） | round 不合 `^(\d{1,24}\|cs-[0-9a-f]{12})$` / market 不在 dmg·tank·both / amount 非 0–1e6 整数 → 忽略（RB）；> 8192 丢弃（OC） |
| `duel` | 写 `duels[title][pid]={name,amount,rematch,ts}`，`rematch` 一旦为真保持，广播快照（RB） | `bet_err{reason:"locked",cur}`（同 bet） | `bet_err{reason:"round",cur}`（同 bet） | 忽略（RB） | 同 bet：只删自己的 `duels[title][pid]`，空 title 键一并删；不切换（LC） | 忽略 | title 不合 `^hf_[a-z0-9_]{1,21}$` → 忽略；其余同 bet |
| `lock` | round = cur 且未锁 → 置锁、`lock_ts`、**冻结 equip**（当时在线 peers 的 hof），广播快照（RB） | 忽略（RB） | 忽略（RB） | — | — | 忽略 | 没有 cur → 忽略 |
| `round_open` | 四条件之一（cur 空 / cur == prev / 已锁 > 30 分钟 / 未锁 > 2 小时）→ 新 round：hint 是合法 gameId 用 hint，否则 `cs-`+12 hex；**B1（P7）：hint 等于 prev、等于 cur 或已在 `rounds` 里 → 一律换新 `cs-`**；广播快照。否则只回发送者当前快照（RB、SR） | 已锁 ≤ 30 分钟 → 只回发送者（SR） | prev ≠ cur → 只回发送者（RB） | — | — | 忽略（OC） | hint 非法 → 当 `""`（SR）；storage 只留 2 个 round（按 opened_ts，cur 永远保留） |
| `bet_rebind` | cur == old、old 以 `cs-` 开头、new 合法 gameId → 改名、`cur=new`，广播快照带 `rebind:old`（RB） | 忽略 | cur ≠ old → 忽略（RB） | — | — | 忽略 | new 非数字串 / old 非 `cs-` → 忽略 |
| `hof_equip` | 更新附件 hof，广播 `peers`；未锁时再广播一次快照（equip 实时）（RB） | 更新附件、广播 `peers`；快照里的 equip 仍是锁定时冻结的（RB） | 同左（与 round 无关） | — | — | **允许**（只要已 hello），不要求 pid | hof 非法 → 存 `""` |
| `hof_sync` | 过滤合法条目（≤16 条，title / pid / round 为数字且 ≤ `Number.MAX_SAFE_INTEGER`（B1 ④，B1H）/ 0 ≤ stake ≤ 1e6），存 `holds[day]`（同 title 取 round 最大，只留最近 2 个 day），转发给其他人加 `from`（FH） | 同左（与锁无关） | 同左 | 不按 stake 比较，只比 round | stake 0 合法（FH） | 忽略 | day 非 `YYYY-MM-DD` / holds 非数组 / 过滤后为空 → 忽略（FH） |
| `profile` | 原样转发给其他人，加 `from=pid`，不存（FH） | 同左 | 同左 | — | — | 忽略（OC 的 `bal`） | > 8192 丢弃；客户端发送前按稀有度截断（`party.fit_profile`） |
| `settle` | 原样转发加 `from`，不存（FH） | 同左 | 同左 | — | — | 忽略 | > 8192 丢弃 |
| `bal` | 原样转发加 `from`，不存；`{hidden:true}` 同样转发（FH） | 同左 | 同左 | — | — | 忽略（OC） | > 8192 丢弃；**消息里没有欠款字段**（客户端测试断言） |
| `debrief` | 原样转发加 `from`，不存（FH） | 同左 | 同左 | — | — | 忽略 | > 8192 丢弃；客户端 ≤ 6000 字符，超了先删白银再删黄金 |
| `play` / `stop` | 只有领队能发，转发给其他人加 `from`、`ts`（OC） | — | — | — | — | 允许（proto 1 行为不变）（OC） | — |
| `leader` | id 在房间里 → 存并广播（OC） | — | — | — | — | 允许 | id 不在房间 → 忽略 |
| 未知 type | 忽略（FH 的 `ping`） | | | | | | |

## 2. 连接规则

| 规则 | 行为 | 脚本 |
|---|---|---|
| hello（proto 2） | 附件存 `id name setup player version pid tag level proto hof wh`（字符串字段截到 64 字符；level 整数夹到 0–1e6；pid 16 hex / wh 12 hex / hof 合法才存，否则 `""`），广播 `peers{proto:2}`；有 cur → 单独发当前快照；再按 day 发 `hof_sync{from:""}` | FH、OC |
| hello 重复 pid | 同 pid 且同 `sk`（hello 里那台电脑的 32 位随机密钥，存在本机 `party_key`、重启不变；不出中转、`peers` 里去掉）＝同一台电脑重连 / 重启：先关掉旧连接（4010 replaced）再收下新的；同 pid 不同 id：只回该连接 `hello_err{reason:"dup_pid"}` 并关闭（4009），其他人收到的 `peers` 不变 | FH |
| hello 无 pid（2.0.1 客户端） | 进房、出现在 `peers`（客户端按无 pid / 无 proto 不计入人数），所有 proto 2 消息被忽略 | OC |
| 重复 hello（同连接） | 覆盖附件，重新广播 `peers` | OC |
| 关闭 | 广播 `peers`（不含离开者）；领队离开 → 清领队；房间空 → `deleteAll()`（rounds、holds 一并清，下一个人进房什么都收不到） | FH |
| 附件大小 | 约 1 KB / 2 KB 上限；**不再往附件里加字段** | — |

## 3. 客户端侧对应测试（`tests/test_party.py`）

round_open 四条件与忽略分支、迟到取消与新下注交错、两端 hint 不同只认快照、`bet_rebind` 丢失靠 `round_alias` 结算、
round 非法丢弃、`bet_err{round}`、dup pid、bal 不带欠款、8192 自查与 puuid 不出本机，均在 `test_party.py` 的 P6 段。

**P7 补一行（B1，gate P6 条件 1）**：脚本 `b1_hint_equals_cur_and_prev`（缩写 B1H）——`round_open{hint:"111",prev:"111"}` 且 cur = 111（已锁）→ 新 round 是 `cs-…`，不重开 111；hint 已在 `rounds` 里（prev ≠ hint）→ 同样换 `cs-`；全新 gameId 照用；`hof_sync` 的 round 超过 2^53 − 1（数字或长数字串）→ 该条丢弃。JS 与 mock 逐步一致。

## 4. 2.2 flow：HTTP 设置接口（`relay/src/index.js` ↔ `tests/mock_relay.py` 的 `ping_body` / `FakeHttpRelay`）

Worker 本身由 `tests/relay_official_test.mjs`（`tests/test_relay_official.py` 调起）在 node 里测；`FakeHttpRelay` 是同一套回执的内存版，
给 Python 侧（`tests/test_flow_simplify.py`：`discord_setup` / `discord_official_*` / Link 发战报）当 requests 的替身。
`test_mock_relay_ping_matches_worker_fields` 核对两边 /ping 字段一致。

| 路由 | 行为（JS 与 mock 一致） | node 测试 |
|---|---|---|
| `GET /ping` | 加 `official`（绑了 DISCORD 且配了 `OFFICIAL_BOT_TOKEN`）、`setup_v: 1`（没绑 DISCORD → 0）；proto 不变 | `ping_official_and_setup_v` |
| `POST /discord/setup`（`Bot <token>`） | GET /applications/@me → 公钥存 "apps"；交互端点 ≠ `<origin>/discord/interactions` → PATCH（失败不致命：`endpoint_set:false, endpoint_error`）；列 ≤ 20 个服务器 + 每个的文字 / 公告频道（按 position）。错误 `bad_token` 401 / `discord` 502 / `discord_unreachable` 502 | `setup_*` |
| `GET /discord/official/start?state=` | 302 → Discord 授权页（client_id、scope=bot、permissions=52224、response_type=code、redirect_uri、state）；没配官方 → 501 `official_not_enabled`；state 非 32 hex → 400 `bad_state` | `official_start_redirects_to_discord` |
| `GET /discord/official/callback` | 用 code 换 token，**只信换回来的 `guild.id`**；生成 Link key（永久），state 结果存 1 小时；同一 state 第二次回调 → 409，不覆盖；返回中英双语 HTML | `official_callback_*` |
| `GET /discord/official/poll?verifier=` | 2.2 fix B1：只认 verifier（64 hex），中转算 `sha256(verifier)` 前 32 hex 当 state 去查；只带 state → 400 `bad_verifier`。没完成 `{pending:true}`；完成 `{ok,key,guild_id,guild_name,channels,system_channel_id}`，取一次即删（Discord 列频道失败时不删，502） | 同上 |
| `POST /discord/official/channels {key}` | `{ok,guild_id,guild_name,channels,system_channel_id}`；key 不认识 → 401 `bad_link`。频道按机器人权限过滤（看不到 / 不能发言的去掉；权限算不出来 → 全保留） | `official_channels_by_key`、`channels_filtered_by_bot_permissions` |
| `POST /discord/official/unlink {key}` | 吊销 key（删 `link:<key>`）→ `{ok:true}`；格式不对 → 401 `bad_link`。Link key 一年没用过自动清掉 | `official_unlink` |
| `/discord/post` `/edit` `/players`（`Link <key>`） | 换成官方机器人 token 发；先 GET /channels/<id>：不在这个 key 的服务器 → 403 `channel_not_linked`；未知 key → 401 `bad_link`；自部署中转 → 501 `official_not_enabled`。`/edit` `/players` 另外要求战报的 `meta.guild` = 这个 key 的服务器（官方 token 当 Bot 用、别的服务器的 key、自带机器人都 403 `forbidden`） | `link_post_only_into_its_guild`、`link_edit_and_players_check_the_caller` |
| `/discord/voice`（`Link <key>`） | 501 `official_no_voice`（语音只能用自己的机器人） | `link_voice_is_501` |
| `/discord/voice` 带 `peek: true`（`Bot`，/ping `discord_voice` = 2，2026-12-27） | 只查 `vc:服务器:频道:局` 有没有被认领 → `{ok, claimed}`，不占认领；旧中转（`discord_voice` = 1）会当认领，所以客户端先看 /ping。mock：永远 `claimed: false`（不记认领） | `r212_voice_one_speaker_per_channel_and_match`、`test_voice_peek_only_on_a_relay_that_knows_it` |
| `/discord/post`（`Link <key>`，2.2 fix B2） | 主消息只放行战报结构（Container / 文字 / 本局图片 / 分隔 / 按钮行：非链接按钮、`ss\|{K}\|…` 的 custom_id、下拉），不收 content / embeds，`flags` 只留 V2，`allowed_mentions {parse: []}`，文字去掉链接和 @everyone / @here；不合规 → 400 `bad_payload`。每把 key 每分钟 6 条、每个服务器每小时 60 条 → 429 `rate_limited`；频道 → 服务器缓存 1 天；同一把 key 一小时 20 次 `channel_not_linked` → 429 `link_blocked` | `link_message_whitelist`、`link_rate_limits`、`link_channel_cache_and_block` |
| `/discord/post`（`Bot <token>`，2.2 fix S4） | 应用的交互端点不是本中转 → PATCH 成本中转；失败照发，回执 `endpoint_set:false` | `bot_post_repoints_interactions_endpoint` |
| `/discord/post`：同一服务器里云端机器人让路（CLOUDBOT-REVIEW-1 S4） | 包里新字段 `guild_id`（客户端：所选频道所在服务器；`discord_guild_id` / `discord_official_guild_id`）、`skip_if_guild_posted`（只有云端机器人带）。服务器怎么定：Link → key 绑定的服务器（不看包里的）；`Bot` + `skip_if_guild_posted` → 直接用包里的 `guild_id`（只影响自己这条）；`Bot` 不带 skip → 包里的 `guild_id` 要和频道实际所在服务器一致（`chg:<频道>` 缓存 / GET /channels），不一致就当不知道。**不带 skip 的帖子发成功**（且有 `match_id`、知道服务器）→ 记 `dg:<服务器>:<局>`（24 小时）；**带 skip** 且 `dg` 已有 → `{ok:true, dup:true, reason:"guild_posted"}`，不认领 `dd`、不发；带 skip 的帖子自己不记 `dg`。Webhook 不经过中转，不记。mock：`FakeHttpRelay.guild_posts` | `s4_*`（`tests/relay_cloud_test.mjs`） |
| `/discord/post` 的 `ach_by` + DO `/achby` + "成就"按钮（`ss\|<key>\|0\|a`，2026-12-18） | 包里新字段 `ach_by = {键: 文字}`：键 = `"p:" + friends.pid(puuid)`（16 hex；报告里没有 puuid 时 = Riot ID 去空白小写），`achByOf` 规整（键 ≤ 64、值非空字符串截 3900、最多 10 份）→ DO 单独存 `"achby"`，`meta.achn` = 份数；Link 模式下值和 `ach` 一样过 `cleanText`（只去链接 / @everyone，表情、`-#`、粗体原样）。点"成就"：在服务器里 + 点的人在 `lk:<服务器>` 有绑定 → 先按 `"p:" + sha256("seamstress-pid:" + 绑定的 puuid)[:16]`、再按绑定的 `riot_id` 挑一份；没绑定 / 对不上 / 私信 / 没有 `ach_by` → 默认 `meta.ach`。中转不存 puuid。`discord_v` 不变（5）：旧 v5 中转不认识这个字段 → 忽略、照常回默认版；客户端对 v1–4 中转 `V_DROP` 掉 `ach_by`。mock：`FakeHttpRelay.ach_by`（match_id → 规整后的 ach_by）、`mock_relay.ach_by_of` / `ach_for` | `ach_button_per_viewer`（`tests/relay_discord_test.mjs`）、`link_achievements_text_survives_sanitizing`（`tests/relay_official_test.mjs`）、`tests/test_discord_achv.py` |

| `/discord/post` 的 `voice_report`（`Link <key>`，2026-12-19 方案甲） | 海克斯大乱斗这类 Riot 不给对局详情的模式：客户端随战报带结构化包 `{v:1, w, tc, p:[{u: puuid, r, m, b, t, c, h}]}`（规则 = `voiceReportOf` = `seamstress/voice_relay.parse`：≤ 2048 字符、1–5 人、名次 1–n 不重复、最多一个 MVP 且不在最后两名、id 只许 `[A-Za-z0-9_.:-]{1,48}`，任何一项不合规整包丢掉、战报照发）。认领成功且没超限（发 Discord 之前）或 dup（队友先发）都存 `vr:<key 绑定的服务器>:<局>`：先写为准、15 分钟、被取走后不再收；回执 `voice_report: true` = 这次存上了。`Bot` / Webhook 不存。mock：`FakeHttpRelay.vr` / `save_vr`（mock 的 Link 发帖不模拟 dd 去重，dup 一路只在 node 测试里） | `link_post_stores_voice_report_first_write_wins`、`voice_report_rejects_malformed` |
| `GET /cloud/voice_report?guild=&match=` | `Authorization: Bearer <CLOUD_SECRET>`（比哈希），错 → 403；没设 → 501；参数格式错 → 400；有 → `{ok, vr, t: 写入毫秒}` 并删除（读一次；云端丢掉对局结束前写入的）；没有 / 过期 → 404 | `cloud_voice_report_requires_the_shared_secret` |

**云端机器人（cloudbot/）的绑定路由**只在 Worker 里（`tests/relay_cloud_test.mjs`，`tests/test_relay_cloud.py` 调起）；
mock_relay 不需要（Python 侧只有云端机器人调 `/cloud/links`，`tests/test_cloudbot_main.py` 用假 session）。

| 路由 | 行为 | node 测试 |
|---|---|---|
| `GET /link/start?t=<token>` | CLOUDBOT-REVIEW-1 S7：token = `<服务器>.<用户>.<过期秒>.<HMAC-SHA256 hex>`，只由 `/绑定`（不带 riot_id）的回复签发（密钥 `LINK_TOKEN_SECRET`，没设就由 `CLOUD_SECRET` / `OFFICIAL_CLIENT_SECRET` 派生），10 分钟有效；验签失败 / 过期 → 403 页面；每用户每 10 分钟 10 次。通过 → state（`ls:<state>`：服务器 + 用户，1 小时）→ 302 Discord 授权（scope `identify connections`，redirect `<origin>/link/callback`）；没配官方机器人或没有 `RIOT_API_KEY` → 501 `link_not_enabled` | `oauth_start_redirects_with_connections_scope`、`s7_link_token_is_bound_to_the_user` |
| `GET /link/callback` | state **取出即删**（`/ltake`，DO 内串行，并发重放只有一个 200，其余 409）→ code 换 token → /users/@me 必须 = token 里的用户（否则 403 页面）+ /users/@me/connections → `riotgames` 且 **`verified: true`** 的关联的 `name#tag` → account-v1 → puuid，account-v1 region/by-game/lol → 服务器（没有 → `DEFAULT_REGION`）；存 `lk:<服务器>`（via oauth；每用户每小时 10 次写入，每服务器 2000 条上限 → 「已满」）；没有已验证的 Riot 关联 → 页面引导 /绑定 | `oauth_callback_*`、`s7_*` |
| `GET /cloud/links?guild=[&user=]` | `Authorization: Bearer <CLOUD_SECRET>`（比哈希），错 → 403；没设 → 501 `cloud_not_enabled`；→ `{ok, guild, links:[{user_id, riot_id, puuid, region, via, t}]}` | `cloud_links_requires_the_shared_secret` |
| 交互 type 2：`/绑定` `/link` | 不带 riot_id → OAuth 按钮（链接带 S7 token）；带 → 限流（S2：每用户每 10 分钟 5 次，和 OAuth 回调共用；每服务器每小时 60 次，和按钮共用）→ account-v1 + summoner-v4（region 选项或自动判断）→ 指定 0–28 号默认头像，存待确认 2 分钟（`lp:<服务器>:<用户>`），按钮 `lk\|c`；全部仅自己可见 | `slash_link_*`、`s2_*` |
| 交互 type 3：`lk\|c` | 限流（两次之间 5 秒、每用户每 10 分钟 10 次、服务器共用 60 次 / 小时）→ summoner-v4 头像 = 指定的 → 存（via manual）、删待确认；不是 → 原地更新提示；超时 → 让重新 /绑定 | `slash_link_with_riot_id_requires_icon_change`、`s2_link_commands_are_rate_limited` |
| Riot 429（中转侧） | 按 `Retry-After`（没有 → 10 秒）记全局冷却（`riotcool`），冷却中不打 Riot，回"Riot 现在请求太多，请 N 秒后再试" | `s2_riot_429_is_respected` |
| 交互 type 2：`/解绑` `/unlink` | 删 `lk:<服务器>` 里这个人 | `slash_unlink` |
| 交互签名 | 没有 `DISCORD_PUBLIC_KEY`、"apps" 里也没有，且 application_id = `OFFICIAL_APP_ID`（必须是真的 id）→ 用官方 token 问一次公钥并存；两次之间至少 5 秒，失败后 60 秒内不再问（"apps" 里 `/ovk`） | `official_app_key_fetched_for_slash_commands`、`verify_key_lookup_is_not_amplified` |
