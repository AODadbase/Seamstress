"""门禁：改了 AI 文案的提示词或者换了模型，必须重跑评测（PM RULING-ai-eval §6.4）。

`tools/ai_eval.py fingerprint` 算的是提示词模板、示范、黑名单、拼提示词的函数源码、模型和参数的指纹。
evals/ai_text/BASELINE.json 记的指纹和现在的对不上 → 这里红。怎么变绿：
- 有密钥：跑 live（GitHub 上的 AI eval workflow，或者本机 `python tools/ai_eval.py live`），过线后 `baseline RUN`；
- 缺密钥，或者真跑时接口不稳（DeepSeek 超时 / 判定跳过，PM 12-29 签）：PM 在 PR 里写明豁免，`python tools/ai_eval.py waive --by PM --reason "…"`。
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tools import ai_eval as E  # noqa: E402


def test_prompt_changes_were_evaluated():
    with open(E.BASELINE, encoding="utf-8") as f:
        base = json.load(f)
    assert isinstance(base, dict), "BASELINE.json 顶层要是对象"
    fp = E.fingerprint()
    assert base.get("fingerprint") == fp, (
        f"AI 文案的提示词或模型参数变了（指纹 {base.get('fingerprint')} → {fp}），要重跑评测："
        "python tools/ai_eval.py live，过线后 python tools/ai_eval.py baseline <这次跑的目录>；"
        "缺密钥时由 PM 豁免：python tools/ai_eval.py waive --by PM --reason \"缺密钥：…\"")
    assert base.get("status") in ("passed", "waived"), base.get("status")
    if base["status"] == "waived":
        w = base.get("waiver") or {}
        assert w.get("by") == "PM" and any(x in str(w.get("reason", "")) for x in ("密钥", "接口不稳")), \
            "只有 PM 能豁免，而且只能因为缺密钥或者接口不稳（PM 12-29）"
    else:
        # 要带这次跑的结果，而且结果本身过线：题库每一项都跑够次数、用的是线上那个模型。
        # 照着格式手写一份假的结果拦不住——BASELINE.json 的改动在 PR 里由 PM 看 run 目录和 workflow 构件对得上。
        assert base.get("run") and base.get("totals") and base.get("by"), "passed 的 BASELINE 要带 run / totals / by"
        assert E.gate(base) == [], E.gate(base)
        assert not base.get("gate_failures")
