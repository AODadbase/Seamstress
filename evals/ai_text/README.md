# AI 文案评测（语音播报 + 战报短评）

George 12-21：给语音播报的 AI 建测试框架，轻量就够。PM 裁定：`seamstress-design/pm-review/RULING-ai-eval.md`。
流程和门槛的长期说明在 skill：`seamstress-design/seamstress-ai-text-skill/SKILL.md`。

## 有什么

| 东西 | 在哪 | 干什么 |
|---|---|---|
| 运行时检查 | `seamstress/ai_numbers.py`、`seamstress/ai_blocklist.py`、`ai_voice.VOICE_WHITELIST` | 念到的击杀 / 死亡 / 助攻要和数据对上；敏感词兜底；只用白名单里的声音。不合格 → 语音退回经典版、短评退回句子池 |
| 题库 | `cases.py` | 14 题 × 中英：大胜、惨败、斗魂第 8、斗魂第 1、大乱斗、数据缺失、乱码名字、挂机、0/0/0、长名字、大数字…… |
| 检查器 | `checks.py` | 线上的检查原样跑一遍，再量线上不拦的问题（挂机的人被点名、有人没被提到） |
| 已知坏句 | `known_bad.json` | 每类 ≥ 5 条，必须全部被**它那一类的检查**拦下（检查器自己的变异测试） |
| 回放 | `replay/*.jsonl` | 记下的输出和当时的判定；判定变了 CI 会报 |
| 基线 | `BASELINE.json` | 最近一次过线的真跑结果（或者 PM 的缺密钥豁免），带提示词指纹 |
| 脚本 | `tools/ai_eval.py` | `fingerprint` / `offline` / `live` / `compare` / `baseline` / `waive` |
| 真跑 | `.github/workflows/ai-eval.yml` | 改到 AI 文案文件的 PR 自动跑；也能手动跑 |

## 改了提示词或者换了模型怎么办

`tests/test_ai_eval_gate.py` 会红：提示词指纹和 BASELINE 对不上。

1. 跑 live：GitHub › Actions › AI eval › Run workflow（或者 PR 自动跑），下载构件 `ai-eval-run`。
   本机也行：`DEEPSEEK_API_KEY=… python tools/ai_eval.py live -n 5`。
2. 过线（事故 0 条、语音退回率 ≤ 15%）→ 构件里有新的 `BASELINE.json`，提交它；本机跑的用 `python tools/ai_eval.py baseline <目录>`。
3. 和上一次比掉了 > 10 个百分点的项会列在 `drops_vs_previous`：PR 里写原因。
4. 想听：手动跑时勾 tts，构件里有 `listen.html` 和 8 条 WAV；听完导出 `listen.json` 放回目录再跑 `baseline`。没听就写「未听」。
5. 只有缺密钥可以豁免：PM 在 PR 里写明，`python tools/ai_eval.py waive --by PM --reason "缺密钥：…"`。

## 密钥

只放在仓库 Settings › Secrets and variables › Actions：`DEEPSEEK_API_KEY`（必须）、`AZURE_TTS_KEY`、`AZURE_TTS_REGION`（配音，可选）。
不要发到聊天里、不要写进任何文件。脚本只从环境变量读，记录里不存请求头。
