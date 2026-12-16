"""R210 final tester: every cached real match through the Discord bundle path (both languages, win and loss side).

    python -m tests.r210_tester.final_limits [n_matches] [stride]      (all matches take about half an hour)

Checks, per bundle: no exception, render time, payload size, Discord hard limits on every path (main message,
downgrades v1-v4, player replies, selects, alt texts), and a scan of every string for scale-explaining phrases,
lane codes, emoji and 0-100 wording. Raw data never enters the repo.
"""
from __future__ import annotations

import collections
import json
import re
import sys
import time

from seamstress import discord_bot as B, postgame as P
from tests.r210_tester import round2 as R2
from tests.r210_tester.final_audit import views

BAD = ("权重", "基线", "满分", "基准", "评分标准", "评分区间", "映射", "百分位", "分位", "标准差", "weight", "baseline", "percentile", "0–100", "0-100",
       "/ 100", "/100", "out of 16", "满分 16", "3.0–16.0", "3.0-16.0", "AI 点评", "AI comment", "AI 评价", "benchmark", "normaliz")
OK_IDIOM = ("pulled your weight", "real weight to it", "weighed")          # pool idioms, checked by hand
CODES = re.compile(r"\b(TOP|JG|MID|BOT|SUP|UTILITY|JUNGLE|MIDDLE|BOTTOM)\b")
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️⭐⬆]")


def strings(o, path=""):
    if isinstance(o, str):
        yield path, o
    elif isinstance(o, dict):
        for k, v in o.items():
            if k in ("png", "pages", "images", "pack", "d", "ld", "base"):
                continue
            yield from strings(v, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from strings(v, f"{path}[{i}]")


def selects(o):
    if isinstance(o, dict):
        if o.get("type") == 3:
            yield o
        for v in o.values():
            yield from selects(v)
    elif isinstance(o, list):
        for v in o:
            yield from selects(v)


def galleries(o):
    if isinstance(o, dict):
        if o.get("type") == 12:
            yield o
        for v in o.values():
            yield from galleries(v)
    elif isinstance(o, list):
        for v in o:
            yield from galleries(v)


def check_msg(msg, tag, flags):
    if B.count_components(msg) > 40:
        flags["components > 40"].append(tag)
    if B.text_total(msg) > 4000:
        flags["text > 4000"].append(tag)
    for s in selects(msg):
        opts = s.get("options") or []
        if len(opts) > 25 or len(s.get("placeholder", "")) > 150 or len(s.get("custom_id", "")) > 100:
            flags["select shape"].append(tag)
        if s.get("max_values", 1) > len(opts) or s.get("min_values", 1) > s.get("max_values", 1):
            flags["select min/max"].append(tag)
        for o in opts:
            if not (0 < len(o.get("label", "")) <= 100) or len(o.get("description", "")) > 100 or not (0 < len(o.get("value", "")) <= 100):
                flags["select option length"].append(f"{tag} {o}")
        if len({o["value"] for o in opts}) != len(opts):
            flags["select duplicate values"].append(tag)
    for g in galleries(msg):
        for it in g.get("items") or []:
            if len(it.get("description") or "") > 1024:
                flags["media description > 1024"].append(tag)


def main():
    lim = int(sys.argv[1]) if len(sys.argv) > 1 else 999
    flags = collections.defaultdict(list)
    times = collections.defaultdict(list)
    sizes = collections.defaultdict(list)
    n = 0
    stride = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    for mid, d in list(R2.ids().items())[::stride][:lim]:
        m, _t = R2.load(mid, d)
        for me in views(m)[:2]:
            rep, _m, _ = R2.rep_of(mid, d, me=me)
            for lang in ("zh", "en"):
                g = {"language": lang, "discord_channel_id": "123456789012345678"}
                tag = f"{mid} me={me} {lang} {rep.mode}"
                try:
                    t0 = time.perf_counter()
                    pack = P.card_bundle(rep, lang, g)
                    t1 = time.perf_counter()
                    b = B.bundle(rep, g, with_images=True)
                    t2 = time.perf_counter()
                except Exception as e:
                    flags["EXCEPTION"].append(f"{tag} {e!r}")
                    continue
                n += 1
                times[rep.mode + " card_bundle"].append(t1 - t0)
                times[rep.mode + " bot bundle"].append(t2 - t1)
                js = json.dumps(b)
                sizes[rep.mode + " bundle MB"].append(len(js) / 1e6)
                if b.get("trend"):
                    sizes["trend pack MB"].append(len(json.dumps(b["trend"])) / 1e6)
                if len(js) > 8 * 1024 * 1024:
                    flags["bundle > 8 MB"].append(tag)
                for k in ("card", "trends", "matrix"):
                    if pack.get(k):
                        sizes[k + " KB"].append(len(pack[k]) / 1e3)
                check_msg(b["message"], tag, flags)
                for v in (1, 2, 3, 4):
                    check_msg(B.downgrade(b, v)["message"], f"{tag} v{v}", flags)
                    if any(s.get("custom_id", "").endswith("|l") for s in selects(B.downgrade(b, v)["message"])):
                        flags["trend select reaches an old relay"].append(f"{tag} v{v}")
                for i, pl in enumerate(b["players"]):
                    rp = pl.get("reply")
                    rs = rp if isinstance(rp, str) else json.dumps(rp, ensure_ascii=False)
                    if len(rs) > 24000:
                        flags["player reply > REPLY_MAX"].append(f"{tag} #{i} {len(rs)}")
                    try:
                        ro = json.loads(rs) if isinstance(rp, str) else rp
                        check_msg({"components": [{"components": ro}]} if isinstance(ro, list) else ro, f"{tag} reply{i}", flags)
                    except Exception as e:
                        flags["reply not json"].append(f"{tag} {e!r}")
                    if len(pl.get("full", "")) > 3900 or len(pl.get("short", "")) > 3900:
                        flags["detail text > 3900"].append(tag)
                    if len(pl.get("pages") or []) > 3:
                        flags["pages > 3"].append(tag)
                for path, s in strings(b):
                    low = s.lower()
                    for w in BAD:
                        if w.lower() in low and not any(i in low for i in OK_IDIOM):
                            flags[f"phrase {w!r}"].append(f"{tag} {path}: {s[:90]!r}")
                    if CODES.search(s) and ".custom_id" not in path:
                        flags["lane code"].append(f"{tag} {path}: {CODES.search(s).group(0)} in {s[:80]!r}")
                    if EMOJI.search(s) and (path.startswith(".message") or ".trend" in path or ".reply" in path):
                        flags["emoji in message / select / reply"].append(f"{tag} {path}: {s[:80]!r}")
                # the app panel's data
                gd = P.game_detail(rep, with_thread=True)
                for path, s in strings(gd):
                    low = s.lower()
                    for w in BAD:
                        if w.lower() in low and not any(i in low for i in OK_IDIOM):
                            flags[f"panel phrase {w!r}"].append(f"{tag} {path}: {s[:90]!r}")
    print("bundles:", n)
    for k, v in sorted(times.items()):
        v = sorted(v)
        print(f"  {k:24} n={len(v)} median {v[len(v) // 2]:.2f}s  p90 {v[int(len(v) * .9)]:.2f}s  max {v[-1]:.2f}s")
    for k, v in sorted(sizes.items()):
        v = sorted(v)
        print(f"  {k:24} n={len(v)} median {v[len(v) // 2]:.2f}  max {v[-1]:.2f}")
    for k, v in flags.items():
        print(f"\n## {k}: {len(v)}")
        for t in v[:8]:
            print("  ", t)
    print("\nflag kinds:", len(flags))


if __name__ == "__main__":
    main()
