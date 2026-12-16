"""Regenerate seamstress/champ_classes.json (champion id -> [OP.GG name, class tags]).

Dev tool, run by hand when new champions ship:  python tools/gen_champ_classes.py
Needs network (OP.GG public MCP endpoint; about 20 requests, 1.3 s apart). The app itself never runs this.
Champions the table does not know simply get no class / OP.GG adjustment (score unchanged).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from seamstress import opgg  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "seamstress", "champ_classes.json")
NOTE = ("Champion id -> [OP.GG name, tags]. Tags are the public champion classes (Fighter/Tank/Mage/Assassin/Marksman/Support). "
        "Regenerate with tools/gen_champ_classes.py.")
ALIASES = {"MONKEY_KING": "WUKONG", "NUNU": "NUNU_WILLUMP", "KOG_MAW": "KOGMAW", "REK_SAI": "REKSAI", "RENATA": "RENATA_GLASC", "K_SANTE": "KSANTE"}
MAX_CALLS = 40


def og_name(key: str) -> str:
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", key).upper()
    return ALIASES.get(s, s)


def call(name: str, args: dict):
    time.sleep(1.3)
    return opgg.http_post(opgg._call(name, args))


def main() -> int:
    res = call("lol_list_champions", {"desired_output_fields": ["data.champions[].{champion_id,key,name}"]})
    rows = [c for c in opgg.parse_compact(opgg.tool_text(res))["data"]["champions"] if 0 < int(c["champion_id"]) < 10000]
    names = {int(c["champion_id"]): og_name(c["key"]) for c in rows}
    try:
        with open(OUT, encoding="utf-8") as f:
            old = json.load(f)["champs"]
    except (OSError, ValueError, KeyError):
        old = {}
    for cid, row in old.items():                      # names that worked last time win over the guess
        names[int(cid)] = row[0]
    out, pending, calls, bad = {}, sorted(names), 1, []
    while pending and calls < MAX_CALLS:
        batch, pending = pending[:10], pending[10:]
        while batch and calls < MAX_CALLS:
            calls += 1
            res = call("lol_list_champion_details", {"champions": [names[c] for c in batch],
                                                     "desired_output_fields": ["data.champions[].{id,tags[]}"]})
            if res.get("error"):
                m = re.search(r"Invalid champion specified: (\w+)", str(res["error"].get("message")))
                if not m:
                    print("error:", res["error"], file=sys.stderr)
                    return 1
                bad.append(m.group(1))
                batch = [c for c in batch if names[c] != m.group(1)]
                continue
            for c in opgg.parse_compact(opgg.tool_text(res))["data"]["champions"]:
                out[int(c["id"])] = [names[int(c["id"])], [str(t) for t in c.get("tags") or []]]
            break
    for cid, row in old.items():                      # keep rows we could not refresh
        out.setdefault(int(cid), row)
    text = json.dumps({"v": 1, "note": NOTE, "champs": {str(k): out[k] for k in sorted(out)}}, ensure_ascii=False, separators=(",", ":"))
    text = text.replace('"champs":{', '"champs":{\n').replace('],"', '],\n"')
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print(f"{len(out)} champions, {calls} requests; names OP.GG rejected (add to ALIASES): {bad}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
