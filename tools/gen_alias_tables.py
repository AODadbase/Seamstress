"""代称（/代称、comment_alias）用到的两张随包表，开发时手动跑：

    python tools/gen_alias_tables.py champs <zh_cn champion-summary.json> <default champion-summary.json>
        → seamstress/champ_names.json：英雄 id → [中文名, 中文称号, 英文名, 英文代号, [常见叫法…]]
          数据来自 CommunityDragon（https://raw.communitydragon.org/latest/plugins/rcp-be-lol-game-data/global/
          {zh_cn,default}/v1/champion-summary.json，和客户端 LCU 同一份）。新英雄上线后重跑。
    python tools/gen_alias_tables.py relay
        → 把 champ_names.json 和 seamstress/ai_blocklist 的词表（中文词、中文正则、英文正则）写进 relay/src/index.js 里
          「GENERATED alias tables」两行标记之间（中转只能是一个文件：软件里一键部署只上传 index.js）。
          tests/test_comment_alias.py 会按这里的写法重新生成一遍，和中转里的逐字比。
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

OUT = os.path.join(ROOT, "seamstress", "champ_names.json")
RELAY = os.path.join(ROOT, "relay", "src", "index.js")
BEGIN = "// ---- BEGIN GENERATED alias tables (python tools/gen_alias_tables.py relay; do not edit by hand) ----"
END = "// ---- END GENERATED alias tables ----"
NOTE = ("Champion id -> [zh name, zh title, en name, id name, [common nicknames]]. From the public champion-summary "
        "(zh_cn + default, same data the League client serves). Regenerate with tools/gen_alias_tables.py champs.")
# 常见叫法（玩家嘴里的名字；只放不会和别的英雄撞的）
AKA = {62: ["悟空", "猴子", "猴哥", "Monkey King"], 20: ["努努", "Nunu", "Willump"], 11: ["剑圣"], 36: ["蒙多"], 21: ["女枪"],
       24: ["武器"], 5: ["赵信"], 64: ["盲僧", "瞎子"], 157: ["快乐风男"], 222: ["金克丝"], 432: ["巴德"],
       # 2027-01-01 review：常见外号（test_comment_alias 查：不撞别的英雄的名字 / 称号 / 代号，也不会一个外号两个英雄）
       59: ["皇子"], 7: ["妖姬"], 51: ["女警"], 105: ["小鱼人"], 266: ["剑魔"], 121: ["螳螂"], 39: ["刀妹"], 81: ["EZ"],
       54: ["石头人"], 75: ["狗头"], 58: ["鳄鱼"], 4: ["卡牌", "TF"], 104: ["男枪"], 18: ["小炮"], 53: ["机器人"], 89: ["日女"],
       37: ["琴女"], 40: ["风女"], 96: ["大嘴"], 29: ["老鼠"], 28: ["寡妇"], 76: ["豹女"], 60: ["蜘蛛"], 103: ["狐狸"],
       63: ["火男"], 127: ["冰女"], 69: ["蛇女"], 102: ["龙女"], 136: ["龙王"], 35: ["小丑"], 91: ["男刀"], 16: ["奶妈"],
       99: ["光辉"], 23: ["蛮王"], 86: ["德玛"], 122: ["诺手"], 114: ["剑姬"], 41: ["船长"], 421: ["挖掘机"], 113: ["猪妹"],
       12: ["牛头"], 131: ["皎月"], 55: ["卡特"], 61: ["发条"], 67: ["VN"], 15: ["轮子妈"], 45: ["小法"], 43: ["扇子妈"],
       57: ["大树"], 8: ["吸血鬼"]}


def champs(zh_path: str, en_path: str) -> dict:
    with open(zh_path, encoding="utf-8") as f:
        zh = {int(x["id"]): x for x in json.load(f)}
    with open(en_path, encoding="utf-8") as f:
        en = {int(x["id"]): x for x in json.load(f)}
    out = {}
    for cid in sorted(en):
        if not 0 < cid < 10000 or cid not in zh:                 # -1 = 没选；≥ 10000 = 模式变体
            continue
        z, e = zh[cid], en[cid]
        aka = [a for a in AKA.get(cid, []) if a not in (z["description"], z["name"], e["name"], e["alias"])]
        out[str(cid)] = [z["description"], z["name"], e["name"], e["alias"], aka]
    return out


def write_champs(zh_path: str, en_path: str) -> None:
    table = champs(zh_path, en_path)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write('{"v":1,"note":' + json.dumps(NOTE) + ',"champs":{\n')
        f.write(",\n".join(f'"{k}":' + json.dumps(v, ensure_ascii=False) for k, v in table.items()))
        f.write("\n}}\n")
    print(f"{len(table)} 个英雄 → {OUT}")


def relay_block() -> str:
    """中转里那一段（两行标记之间，含标记）。"""
    from seamstress import ai_blocklist as B
    with open(OUT, encoding="utf-8") as f:
        ch = json.load(f)["champs"]
    tables = {"champs": {k: v[:4] + [v[4]] for k, v in ch.items()},
              "block": {"zh": list(B.ZH), "zh_re": B.ZH_RE.pattern, "en_re": B.EN.pattern}}
    return BEGIN + "\nconst ALIAS_TABLES = " + json.dumps(tables, ensure_ascii=False, separators=(",", ":")) + ";\n" + END


def write_relay() -> None:
    with open(RELAY, encoding="utf-8") as f:
        src = f.read()
    a, b = src.index(BEGIN), src.index(END) + len(END)
    with open(RELAY, "w", encoding="utf-8") as f:
        f.write(src[:a] + relay_block() + src[b:])
    print("已更新 " + RELAY)


if __name__ == "__main__":
    if sys.argv[1:2] == ["champs"] and len(sys.argv) == 4:
        write_champs(sys.argv[2], sys.argv[3])
    elif sys.argv[1:2] == ["relay"]:
        write_relay()
    else:
        raise SystemExit(__doc__)
