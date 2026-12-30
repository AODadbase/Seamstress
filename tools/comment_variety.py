"""内置短评的重复度 / 分布（George 2026-12-28「默认评语重复性很高……算法过多倾向于一些评语」）。

  python3 tools/comment_variety.py dump <riot-*.jsonl.gz> tests/fixtures/comment_contexts.jsonl.gz
      Riot 去名数据 → 每局两队各当一次「我们这一队」→ 每人一份短评上下文（只有触发词、事实、档位和占位符要的数，
      不带名字 / 英雄 / puuid / 对局号；key 换成队内位置）。
  python3 tools/comment_variety.py report tests/fixtures/comment_contexts.jsonl.gz
      按顺序重放（同一队位置 = 同一个人，整份数据 = 一个频道，历史开着），打印分布。测试也用 `replay`。
"""
import collections
import gzip
import json
import os
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

KEEP = ("band", "profile", "win", "triggers", "trigger", "facts", "pos", "n", "k", "d", "a", "kda", "share", "kp", "cs", "dead",
        "heal", "tshare", "cc", "mins", "damage", "dims", "best", "worst", "dmg_rank", "place", "teams")


def dump(src: str, dst: str) -> int:
    import riot_calib_fetch as F
    from cloudbot import adapter
    from seamstress import commentary as C
    C.set_history(None)
    n = 0
    with gzip.open(dst, "wt", encoding="utf-8") as out:
        for line in gzip.open(src, "rt", encoding="utf-8"):
            m, tl = F.restore(json.loads(line))
            for side in (100, 200):
                rep = adapter.build_report(m, tl, [])
                if rep is None:
                    continue
                for p in rep.players:
                    p.mine, p.me = p.team == side, False
                team = [p for p in rep.players if p.team == side]
                team[0].me = True
                rows = []
                for i, p in enumerate(C.eligible(rep)):
                    c = C.player_context(p, rep)
                    row = {k: (sorted(c[k]) if isinstance(c[k], set) else c[k]) for k in KEEP}
                    row["key"] = "slot-" + (c.get("role") or str(i))
                    rows.append(row)
                if rows:
                    out.write(json.dumps({"profile": rows[0]["profile"], "win": rows[0]["win"],
                                          "mins": rows[0]["mins"], "players": rows}, ensure_ascii=False) + "\n")
                    n += 1
    return n


def games(path: str) -> list:
    """夹具的每一局。早期夹具没存伤害名次：按夹具里这一队每人的 damage 现算（名次事实 dmg:top 要用）。
    夹具只存了参与评分的人，挂机 / 人机不在里面，所以这个名次可能比真实数据（全队算）靠前一点——只影响重放统计，不影响线上。"""
    out = []
    for x in gzip.open(path, "rt", encoding="utf-8"):
        g = json.loads(x)
        for r in g["players"]:
            r.setdefault("dmg_rank", 1 + sum(1 for q in g["players"] if q["damage"] > r["damage"]))
        out.append(g)
    return out


def replay(path: str, history: bool = True) -> list:
    """重放每一局 → [(这一局每人的 (key, 句子 id))…]。走真的 `commentary.assign`（换掉 eligible / player_context）。"""
    from seamstress import commentary as C
    gs = games(path)
    tmp = tempfile.mkdtemp()
    old = (C.eligible, C.player_context, C._history)
    C.set_history(os.path.join(tmp, "h.json") if history else None)
    out = []
    try:
        for gi, g in enumerate(gs):
            ctxs = {r["key"]: dict(r, facts=set(r["facts"]), afk=False, rated=True) for r in g["players"]}
            ps = [types.SimpleNamespace(key=k, comment="") for k in ctxs]
            rep = types.SimpleNamespace(game_id=gi + 1, mode="CLASSIC", length=g["mins"] * 60, win=g["win"], sample=False,
                                        score8={"profile": g["profile"]}, players=ps, comments={})
            C.eligible = lambda r, ps=ps: ps
            C.player_context = lambda p, r, ctxs=ctxs: dict(ctxs[p.key], key=p.key)
            st = C.assign(rep)
            out.append([(k, st["ids"].get(k)) for k in ctxs])
    finally:
        C.eligible, C.player_context = old[0], old[1]
        C._history = old[2]
    return out


def stats(picks: list, window: int = 10) -> dict:
    from seamstress import commentary as C
    pool = {o["id"]: o for o in C.load_pool()}
    ids = collections.Counter(lid for g in picks for _k, lid in g if lid)
    tot = sum(ids.values())
    cnt = sorted(ids.values(), reverse=True)
    per, chan, same, crep, n = collections.defaultdict(list), [], 0, 0, 0
    for g in picks:
        recent = set().union(*chan[-window:]) if chan else set()
        for k, lid in g:
            n += 1
            same += lid in per[k][-window:]
            crep += lid in recent
            per[k].append(lid)
        chan.append({lid for _k, lid in g})
    trig = collections.Counter(pool[l]["trigger"] for l in ids.elements() if l in pool)
    fired = collections.Counter()
    for g in picks:
        for _k, lid in g:
            if lid in pool:
                fired[pool[lid]["trigger"]] += 1
    sr = [o for o in pool.values() if o["mode"] in ("sr", "any")]
    # 「从不出现」只数触发词出现次数够多（≥ 3 × 该触发词的句子数）的那些：一共只出现 5 次的触发词，17 句不可能都轮到
    per_t = collections.Counter(o["trigger"] for o in sr)
    fair = [o for o in sr if fired[o["trigger"]] >= 3 * per_t[o["trigger"]]]
    return {"comments": tot, "distinct": len(ids), "pool_sr": len(sr), "top10": sum(cnt[:10]) / tot, "top1": cnt[0] / tot,
            "same_player": same / n, "channel": crep / n,
            "never_sr": sum(1 for o in sr if o["id"] not in ids) / len(sr),
            "never_fair": sum(1 for o in fair if o["id"] not in ids) / max(1, len(fair)), "fair_n": len(fair),
            "trigger": {t: v / tot for t, v in trig.most_common()}, "most": ids.most_common(10)}


def main(argv) -> int:
    if len(argv) >= 3 and argv[0] == "dump":
        print(dump(argv[1], argv[2]), "team-games")
        return 0
    if len(argv) >= 2 and argv[0] == "report":
        s = stats(replay(argv[1]))
        for k in ("comments", "distinct", "pool_sr", "top10", "top1", "same_player", "channel", "never_sr", "never_fair", "fair_n"):
            v = s[k]
            print(f"{k:12s} {v:.1%}" if isinstance(v, float) else f"{k:12s} {v}")
        print("trigger", ", ".join(f"{t} {v:.1%}" for t, v in list(s["trigger"].items())[:12]))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
