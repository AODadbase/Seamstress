"""重新生成 seamstress/champ_names.json（英雄 id → 英文代号 / 英文名 / 中文名 / 中文称号）。

开发工具，新英雄上线时手动跑：python tools/gen_champ_names.py
要联网（raw.communitydragon.org，两个请求）；软件运行时从不联网取这份表。
用途：AI 台词里提到的英雄核对本局阵容（`seamstress/ai_champs.py`），云端中文台词直接给中文英雄名。
外号不在这里：外号是人工核过的，写在 `ai_champs.py` 里（生成脚本不会覆盖）。
"""
from __future__ import annotations

import json
import os
import urllib.request

BASE = "https://raw.communitydragon.org/latest"
SUMMARY = BASE + "/plugins/rcp-be-lol-game-data/global/{loc}/v1/champion-summary.json"
META = BASE + "/content-metadata.json"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "seamstress", "champ_names.json")
VARIANT_MIN_ID = 10000            # 和 champs.VARIANT_MIN_ID 一样：上万的是同一英雄的模式变体


def fetch(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "seamstress-gen-champ-names"})   # 默认的 Python-urllib 会被拒（403）
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def build(en: list, zh: list, patch: str) -> dict:
    """两份 champion-summary → 表。中文客户端里 name 是称号（迅捷斥候），description 是名字（提莫）。"""
    zh_by = {int(r["id"]): r for r in zh}
    champs = {}
    for r in sorted(en, key=lambda r: int(r["id"])):
        cid = int(r["id"])
        if cid <= 0 or cid >= VARIANT_MIN_ID:
            continue
        z = zh_by.get(cid) or {}
        champs[str(cid)] = {"alias": r["alias"], "en": r["name"], "zh": str(z.get("description") or "").strip(),
                            "zh_title": str(z.get("name") or "").strip()}
    return {"v": 1, "patch": patch, "source": "tools/gen_champ_names.py（见脚本说明）",   # seamstress/ 里不许出现 CDN 名（test_assets_license）
            "note": "Regenerate with tools/gen_champ_names.py when new champions ship. Nicknames live in seamstress/ai_champs.py.",
            "champs": champs}


def main() -> None:
    patch = str(fetch(META).get("version") or "").split("+")[0]
    data = build(fetch(SUMMARY.format(loc="default")), fetch(SUMMARY.format(loc="zh_cn")), patch)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    print(f"{len(data['champs'])} 个英雄，版本 {patch} → {OUT}")


if __name__ == "__main__":
    main()
