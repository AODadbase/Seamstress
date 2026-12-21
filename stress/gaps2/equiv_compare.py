"""gaps2 第 3 项：比较 equiv_worker.py 在 2.3.3 和 main 上的逐局输出（同一种子、同一组输入），逐字段找差异并归类。
  python3 stress/gaps2/equiv_compare.py A.jsonl(2.3.3) B.jsonl(main) [--json out.json]
归类：先按路径 / 内容套「预期内」规则（2.4.0 有意改动），套不上的一律算「意外」，原样列出前几条。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict

FIELDS = ("unlocked", "hof_delta", "coins", "card", "card_img", "relay", "relay_old", "pipeline_err", "relay_err", "card_err")
KIWI_RE = re.compile(r"kiwi_(tier|codex)_")
MILE_RE = re.compile(r"(ach_found|coin_peak)_\d+k?$")


def ddiff(a, b, path="", out=None):
    out = [] if out is None else out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            ddiff(a.get(k, "<无>"), b.get(k, "<无>"), f"{path}/{k}", out)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            ddiff(x, y, f"{path}[{i}]", out)
    elif a != b:
        out.append((path, a, b))
    return out


def norm(path: str) -> str:
    p = re.sub(r"\[\d+\]", "[*]", path)
    p = re.sub(r"/(pu-[^/]+|p:[^/]+|[0-9a-f]{16,})", "/<pid>", p)
    p = KIWI_RE.sub("kiwi_<季成就>_", p)
    p = re.sub(r"kiwi_<季成就>_[a-z0-9_]+", "kiwi_<季成就>", p)
    p = re.sub(r"/\d{3,}", "/<n>", p)
    return p


def kiwi_only(v) -> bool:
    s = json.dumps(v, ensure_ascii=False)
    return bool(KIWI_RE.search(s))


CASCADE = "预期（连锁）：前面局多发的海克斯季成就币 / 多解锁的成就 → "


def cascade(field, path, a, b, ctx):
    """海克斯季成就（2.4.0 新增）发的币和成就数会一路带到后面的局：逐条用数量关系核对，对得上才算预期，否则仍是「意外」。"""
    if not ctx["k_cum"]:
        return ""
    num = isinstance(a, int) and isinstance(b, int) and not isinstance(a, bool)
    if path.endswith("/counters/ach_found") and num and 0 < b - a <= ctx["k_cum"] + 3:
        return CASCADE + "ach_found 多出的数 = 累计多解锁的海克斯季成就数"
    if path.endswith("/counters/coin_peak") and num and 0 < b - a <= max(ctx["off_prev"], ctx["off_now"]):
        return CASCADE + "余额高峰 coin_peak 高出的部分 ≤ 当前余额差"
    if "coin_peak_" in path and (ctx["off_prev"] or ctx["off_now"]):
        return CASCADE + "余额高峰类成就（coin_peak_*）因余额更高而更早解锁"
    if re.search(r"/ach/ach_found_\d+", path):
        return CASCADE + "成就数里程碑（ach_found_*）因多了海克斯季成就而提前解锁"
    if field == "coins" and re.search(r"^/log_tail/[^/]+/bal$", path) and num and b - a in {ctx["off_prev"], ctx["off_now"], *ctx.get("recent", ())}:
        return CASCADE + "流水里的余额快照 bal 差 = 当时的余额差"
    if field == "coins" and path == "/balance" and num and ctx["peak_ach"] and b - a > 0:
        return CASCADE + "本局多解锁了 coin_peak_* 成就，奖励进余额"
    m0 = re.match(r"^/log_tail/(\d+)\|[^/]+$", path)
    if field == "coins" and m0 and (a == "<无>" or b == "<无>") and int(m0.group(1)) <= ctx.get("edge_t", 0):
        return CASCADE + "流水尾巴（每局只记最后 8 条）因前面多了一条解锁流水而窗口错位：这一条在另一边已滑出窗口"
    m = re.match(r"/log_tail/(\d+)\|", path)
    if field == "coins" and m and int(m.group(1)) in ctx["kiwi_t"]:
        return CASCADE + "流水条目属于多解锁了海克斯季成就的那一局"
    m = re.match(r"/detail/(\d+)", path)
    if field == "hof_delta" and m and int(m.group(1)) in ctx["kiwi_gid"]:
        return CASCADE + "被海克斯季成就首次记录引用的局：超出 100 局窗口后瘦身保留（2.3.3 里直接删）"
    return ""


def classify(field, path, a, b, game_kiwi_unlock: bool, ctx=None):
    if ctx is not None:
        c = cascade(field, path, a, b, ctx)
        if c:
            return c
    s_a, s_b = json.dumps(a, ensure_ascii=False), json.dumps(b, ensure_ascii=False)
    if "voice_report_v2" in path:
        return "预期：快速播报 v2（voice_report_v2，2.4.0 新增字段；旧中转 v1–4 由 V_DROP 去掉）"
    if field == "hof_delta" and re.search(r"/kx(/|$)", path):
        return "预期：海克斯计数存档格式 {s: 季} → {v: 补丁}（ach_expand3 ④c-2）"
    if KIWI_RE.search(path) or (KIWI_RE.search(s_b) and not KIWI_RE.search(s_a)):
        return "预期：④c-2 海克斯季成就（kiwi_tier_* / kiwi_codex_*，2.4.0 新增）"
    if game_kiwi_unlock and field in ("coins", "unlocked", "relay", "relay_old", "card", "hof_delta"):
        return "预期（后果）：本局多解锁了 ④c-2 海克斯季成就 → 解锁数 / 发币 / 战报成就段跟着变"
    if "app_version" in path or "version" in path.lower():
        return "预期：版本号"
    return "意外"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    A = [json.loads(x) for x in open(args.a, encoding="utf-8")]
    Bv = [json.loads(x) for x in open(args.b, encoding="utf-8")]
    ma, mb = A[0]["meta"], Bv[0]["meta"]
    print("A:", ma)
    print("B:", mb)
    ga = {r["i"]: r for r in A[1:] if "i" in r}
    gb = {r["i"]: r for r in Bv[1:] if "i" in r}
    print(f"局数 A {len(ga)} / B {len(gb)}")
    byte_same = Counter()
    cats = Counter()
    pat = defaultdict(Counter)                 # 类别 → 归一化路径计数
    ex = defaultdict(list)                     # (类别, 字段, 归一化路径) → 例子
    games_cat = defaultdict(set)
    bal_off = 0
    first_unexp = None
    ctx = {"k_cum": 0, "off_prev": 0, "off_now": 0, "kiwi_t": set(), "kiwi_gid": set(), "peak_ach": False, "tail_t": {}, "mile_seen": set()}
    for i in sorted(set(ga) & set(gb)):
        ra, rb = ga[i], gb[i]
        if ra.get("in") != rb.get("in"):
            print("输入不一致！", i, ra.get("in"), rb.get("in"))
            return 2
        ua = {x[0]: set(x[1]) for x in ra.get("unlocked", [])}
        ub = {x[0]: set(x[1]) for x in rb.get("unlocked", [])}
        extra = set().union(*[ub.get(k, set()) - ua.get(k, set()) for k in ub]) if ub else set()
        missing = set().union(*[ua.get(k, set()) - ub.get(k, set()) for k in ua]) if ua else set()
        kiwi_unlock = bool(extra) and all(KIWI_RE.match(x) for x in extra) and not missing
        # 连锁：ach_found_* / coin_peak_* 里程碑成就因为多了海克斯季成就（数量 / 币）而提前一局解锁
        mile = {x for x in extra if MILE_RE.match(x)}
        mile_late = {x for x in missing if MILE_RE.match(x)} and missing <= ctx["mile_seen"] and not (extra - {x for x in extra if KIWI_RE.match(x) or MILE_RE.match(x)})
        mile_early = bool(mile) and ctx["k_cum"] > 0 and all(KIWI_RE.match(x) or MILE_RE.match(x) for x in extra) and not missing
        if mile_early or mile_late:
            kiwi_unlock = True
        ctx["mile_seen"] |= mile
        ca, cb = ra.get("coins") or {}, rb.get("coins") or {}
        nk = sum(1 for x in extra if KIWI_RE.match(x))
        if nk:
            ctx["k_cum"] += nk
            ctx["kiwi_gid"].add(ra["in"]["gid"])
            for x in rb.get("hof_delta") or []:          # 这一局的时间（流水条目的 t）
                if x[0].endswith("/t") and isinstance(x[2], int):
                    pass
        ctx["off_prev"] = bal_off
        if isinstance(ca.get("balance"), int) and isinstance(cb.get("balance"), int):
            ctx["off_now"] = cb["balance"] - ca["balance"]
        ctx["peak_ach"] = any("coin_peak_" in x[0] for x in rb.get("hof_delta") or [])
        ctx["tail_t"] = {j: e.get("t") for j, e in enumerate(cb.get("log_tail") or [])}
        ctx["peak_ach"] = ctx["peak_ach"] or bool(mile_late)
        if nk or mile_early or mile_late or ctx["peak_ach"]:   # 这一局（main / 2.3.3）的新流水条目时间戳
            ta = {json.dumps(e, sort_keys=True) for e in ca.get("log_tail") or []}
            tb_ = {json.dumps(e, sort_keys=True) for e in cb.get("log_tail") or []}
            for e in (cb.get("log_tail") or []) + (ca.get("log_tail") or []):
                if (json.dumps(e, sort_keys=True) not in ta or json.dumps(e, sort_keys=True) not in tb_) and e.get("kind") == "unlock":
                    ctx["kiwi_t"].add(e.get("t"))
            if mile_early or mile_late:
                ctx["kiwi_gid"].add(ra["in"]["gid"])
        for f in FIELDS:
            va, vb = ra.get(f), rb.get(f)
            if f == "coins" and isinstance(va, dict) and isinstance(vb, dict):
                # 流水尾巴按 (时间, 类型, 同键序号) 对齐，只比两边窗口重叠的部分（多一条流水会让 8 条窗口整体错位）
                def keyed(tail, lo):
                    out, seen = {}, Counter()
                    for e in tail or []:
                        if e.get("t", 0) < lo:
                            continue
                        k = f"{e.get('t')}|{e.get('kind')}"
                        seen[k] += 1
                        out[f"{k}|{seen[k]}"] = e
                    return out
                ta, tb = va.get("log_tail") or [], vb.get("log_tail") or []
                lo = max([min((e.get("t", 0) for e in ta), default=0), min((e.get("t", 0) for e in tb), default=0)])
                ts_ = sorted(e.get("t", 0) for e in ta + tb if e.get("t", 0) >= lo)
                ctx["edge_t"] = ts_[2] if len(ts_) > 2 else lo
                va = dict(va, log_tail=keyed(ta, lo))
                vb = dict(vb, log_tail=keyed(tb, lo))
            if f == "hof_delta":                  # [[路径, 旧, 新], …] → {路径: 新}（路径就是名人堂里的真实位置）
                va = {x[0]: x[2] for x in va or []}
                vb = {x[0]: x[2] for x in vb or []}
            if json.dumps(va, sort_keys=True, ensure_ascii=False) == json.dumps(vb, sort_keys=True, ensure_ascii=False):
                byte_same[f] += 1
                continue
            for path, x, y in ddiff(va, vb, ""):
                c = classify(f, path, x, y, kiwi_unlock, ctx)
                if f == "coins" and path == "/balance" and c == "意外" and isinstance(x, int) and isinstance(y, int) \
                        and y - x == bal_off + (cb.get("got", 0) - ca.get("got", 0)):
                    c = "预期（后果）：前面局多发的海克斯季成就币累计到余额"
                np_ = norm(path)
                cats[c] += 1
                pat[c][(f, np_)] += 1
                games_cat[c].add(i)
                if len(ex[(c, f, np_)]) < 2:
                    ex[(c, f, np_)].append({"i": i, "in": ra.get("in"), "path": path, "233": x, "main": y})
                if c == "意外" and first_unexp is None:
                    first_unexp = (i, f, path, x, y)
        if isinstance(ca.get("balance"), int) and isinstance(cb.get("balance"), int):
            bal_off = cb["balance"] - ca["balance"]
            ctx.setdefault("offs", set()).add(bal_off)
            ctx["recent"] = (ctx.get("recent", []) + [bal_off])[-9:]     # 流水尾巴 8 条最多跨这么多局
    n = len(set(ga) & set(gb))
    print("\n逐字段：两版完全相同的局数 / 总局数")
    for f in FIELDS:
        print(f"  {f:<13} {byte_same[f]}/{n}")
    print("\n差异条目按类别（条数 / 涉及局数）：")
    for c, k in cats.most_common():
        print(f"  [{k:>6} 条 / {len(games_cat[c]):>4} 局] {c}")
        for (f, p), m in pat[c].most_common(12):
            e = ex[(c, f, p)][0]
            print(f"        {m:>5} × {f}{p}   例：第 {e['i']} 局 {json.dumps(e['233'], ensure_ascii=False)[:90]} → "
                  f"{json.dumps(e['main'], ensure_ascii=False)[:90]}")
    fa = next((r for r in A if "final" in r), None)
    fb = next((r for r in Bv if "final" in r), None)
    final_unexp = []
    if fa and fb:
        print("\n最后落盘的存档（逐键差异，归一化路径前 15 类）：")
        squeezed = set()
        ha, hb = fa["final"].get("hall_of_fame.json") or {}, fb["final"].get("hall_of_fame.json") or {}
        da_, db_ = set((ha.get("detail") or {})), set((hb.get("detail") or {}))
        a_only, b_only = da_ - db_, db_ - da_
        if a_only and len(da_) == len(db_) and {int(x) for x in b_only} <= ctx["kiwi_gid"]:
            squeezed = a_only
        print(f"  detail 局数：2.3.3 {len(da_)} / main {len(db_)}；只在 2.3.3 {len(a_only)} 局、只在 main {len(b_only)} 局"
              f"（main 多出的都是海克斯季成就引用局：{ {int(x) for x in b_only} <= ctx['kiwi_gid'] }）")
        for name in sorted(set(fa["final"]) | set(fb["final"])):
            d = ddiff(fa["final"].get(name), fb["final"].get(name))
            cc = Counter()
            fctx = dict(ctx, off_prev=max(ctx.get("offs") or {0}), off_now=bal_off, tail_t={}, peak_ach=False)
            for path, x, y in d:
                if re.search(r"^/log\[\d+\]/bal$", path) and isinstance(x, int) and isinstance(y, int) and y - x in (ctx.get("offs") or ()):
                    c = CASCADE + "流水里的余额快照 bal 差 = 当时的余额差"
                elif path in ("/balance", "/peak", "/peak_earned") and isinstance(x, int) and isinstance(y, int) \
                        and 0 < y - x <= max(ctx.get("offs") or {0}):
                    c = CASCADE + "余额 / 余额高峰高出的部分 ≤ 累计多发的币"
                elif name.startswith("hall") and re.match(r"^/detail/(\d+)$", path) and path.split("/")[2] in squeezed:
                    c = CASCADE + "瘦身保留局上限 KEPT_MAX=400：main 多了海克斯季成就引用局，最旧的引用局被挤出（按设计的丢弃顺序）"
                else:
                    c = classify("hof_delta" if name.startswith("hall") else "coins", path, x, y, False, fctx)
                cc[(c, norm(path))] += 1
                if c == "意外":
                    final_unexp.append((name, path, x, y))
            print(f"  {name}: {len(d)} 处差异")
            for (c, p), m in cc.most_common(15):
                print(f"      {m:>5} × {p}  → {c}")
    if first_unexp:
        i, f, path, x, y = first_unexp
        print(f"\n第一条「意外」：第 {i} 局 {f}{path}\n  2.3.3: {json.dumps(x, ensure_ascii=False)[:400]}\n  main : {json.dumps(y, ensure_ascii=False)[:400]}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fo:
            json.dump({"n": n, "same": byte_same, "cats": cats, "games": {c: len(v) for c, v in games_cat.items()},
                       "examples": {f"{c} | {f}{p}": v for (c, f, p), v in ex.items()}}, fo, ensure_ascii=False, indent=1,
                      default=list)
    unexp = cats.get("意外", 0) + len(final_unexp)
    for name, path, x, y in final_unexp[:5]:
        print(f"  落盘意外：{name}{path}: {json.dumps(x, ensure_ascii=False)[:200]} → {json.dumps(y, ensure_ascii=False)[:200]}")
    print(f"\n结论：意外差异 {unexp} 条（逐局 {cats.get('意外', 0)}，落盘 {len(final_unexp)}）")
    return 1 if unexp else 0


if __name__ == "__main__":
    sys.exit(main())
