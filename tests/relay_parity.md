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
| hello 重复 pid | 只回该连接 `hello_err{reason:"dup_pid"}` 并关闭（4009），其他人收到的 `peers` 不变 | FH |
| hello 无 pid（2.0.1 客户端） | 进房、出现在 `peers`（客户端按无 pid / 无 proto 不计入人数），所有 proto 2 消息被忽略 | OC |
| 重复 hello（同连接） | 覆盖附件，重新广播 `peers` | OC |
| 关闭 | 广播 `peers`（不含离开者）；领队离开 → 清领队；房间空 → `deleteAll()`（rounds、holds 一并清，下一个人进房什么都收不到） | FH |
| 附件大小 | 约 1 KB / 2 KB 上限；**不再往附件里加字段** | — |

## 3. 客户端侧对应测试（`tests/test_party.py`）

round_open 四条件与忽略分支、迟到取消与新下注交错、两端 hint 不同只认快照、`bet_rebind` 丢失靠 `round_alias` 结算、
round 非法丢弃、`bet_err{round}`、dup pid、bal 不带欠款、8192 自查与 puuid 不出本机，均在 `test_party.py` 的 P6 段。

**P7 补一行（B1，gate P6 条件 1）**：脚本 `b1_hint_equals_cur_and_prev`（缩写 B1H）——`round_open{hint:"111",prev:"111"}` 且 cur = 111（已锁）→ 新 round 是 `cs-…`，不重开 111；hint 已在 `rounds` 里（prev ≠ hint）→ 同样换 `cs-`；全新 gameId 照用；`hof_sync` 的 round 超过 2^53 − 1（数字或长数字串）→ 该条丢弃。JS 与 mock 逐步一致。
