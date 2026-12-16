"""R212 tester: voice scripts on real Match-V5 games (not collected by pytest; needs /tmp/riot_george, /tmp/riot).

    python -m tests.r212_tester.script_eval [--synth] [--names]
Prints zh + en scripts for a varied set of real games, who is called MVP / worst vs the card order, estimate vs
espeak-ng measured length (--synth), word checks, and opener repeats across consecutive games (with history on).
--names: swaps in long / emoji / CJK / tag names to check the name cleaning.
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
import tempfile

from seamstress import commentary as C, postgame as P, tts, voice_script as VS
from tests.r210_tester import harness as H

DIRS = ("/tmp/riot_george", "/tmp/riot")
OWNER = "AOD"
NAMES = ["凯尔希的狗🐶", "xX_ShadowSlayer_Xx", "Tyler1", "我是一个非常非常长的中文名字啊", "Ｌｅｅ　Ｓｉｎ", "@everyone",
         "Faker#KR1", "ㅋㅋㅋ", "12345", "Dr.Mundo.Main", "αβγ", "<b>Bob</b> & [[rate 999]]"]
SR_ZH = ("打野", "对线", "龙", "塔", "补刀", "兵线", "视野", "线上", "峡谷", "上单", "中单", "下路", "辅助")
SR_EN = re.compile(r"\b(jungl\w*|lane\w*|dragon|baron|tower|turret|cs|farm|vision|wards?|rift|top|mid|bot)\b", re.I)


def load_all():
    seen, out = set(), []
    for d in DIRS:
        for f in sorted(glob.glob(os.path.join(d, "m_*.json"))):
            mid = os.path.basename(f)[2:-5]
            if mid in seen:
                continue
            seen.add(mid)
            H.REAL_DIR = d
            m, t = H.load(mid, anon=False)
            parts = m["info"]["participants"]
            me = next((i for i, p in enumerate(parts) if p.get("riotIdGameName") == OWNER), 0)
            out.append((m["info"].get("gameCreation", 0), mid, m, t, me))
    out.sort(key=lambda x: x[0])
    return out


def rep_of(m, t, me, names=None, party=()):
    m = json.loads(json.dumps(m))
    ps = m["info"]["participants"]
    for i, p in enumerate(ps):                    # anonymise everyone but the owner
        if i != me:
            p["riotIdGameName"] = f"Player{i + 1}"
        p["puuid"] = f"puuid-{i + 1}"
    if names:
        mine = [i for i, p in enumerate(ps) if p["teamId"] == ps[me]["teamId"] and i != me]
        for k, i in enumerate(mine):
            nm = names[k % len(names)]
            ps[i]["riotIdGameName"], ps[i]["riotIdTagline"] = (nm.split("#") + ["T"])[:2]
    if t:
        t = json.loads(json.dumps(t))
        t["metadata"]["participants"] = [f"puuid-{i + 1}" for i in range(len(ps))]
    return H.rated(m, t, me=me, party=party)


def checks(rep, sc, lang):
    out = []
    txt = sc["text"]
    prof = C._profile(rep)
    if VS.has_score_words(txt):
        out.append("SCORE-WORD")
    conn = " ".join(t for k, t in sc["parts"] if not k.endswith("_line"))
    if prof != "sr":
        if lang == "zh" and any(w in conn for w in SR_ZH):
            out.append("SR-WORD(conn)")
        if lang == "en" and SR_EN.search(conn):
            out.append("SR-WORD(conn)")
        if lang == "zh" and any(w in txt for w in SR_ZH):
            out.append("sr-word(any part)")
    if prof == "arena" and (VS.ARENA_COUNT_ZH.search(txt) or VS.ARENA_COUNT_EN.search(txt)):
        out.append("HEADCOUNT")
    if re.search(r"[·•…「」【】《》/\\|#@*_~]", txt):
        out.append("VISUAL-PUNCT")
    if re.search(r"\d", txt):
        out.append("DIGITS:" + ",".join(re.findall(r"\d+\w*", txt)))
    if not (VS.MIN_S <= sc["est"] <= VS.MAX_S):
        out.append(f"EST-OUT {sc['est']}")
    return out


def synth_len(text, lang):
    e = tts.EspeakEngine()
    if not e.available():
        return None
    v = tts.pick(e.voices(), lang)
    return tts.synth(text, v, e).seconds


def main(argv):
    synth = "--synth" in argv
    names = NAMES if "--names" in argv else None
    G = load_all()
    hist = tempfile.mktemp(suffix=".json")
    C.set_history(hist)
    prev_open = {"zh": [], "en": []}
    rows = []
    for _, mid, m, t, me in G:
        try:
            rep = rep_of(m, t, me, names)
        except Exception as e:
            print("FAIL", mid, e)
            continue
        sq = P.squad(rep)
        cs = VS.cast(rep)
        print(f"\n=== {mid} {rep.mode} q{m['info'].get('queueId')} {'WIN' if rep.win else 'LOSS'} "
              f"{m['info']['gameDuration'] // 60}m  squad={[(p.name, p.champion, round(p.total or 0, 1), p.mvp) for p in sq]}")
        print(f"    mvp={getattr(cs['mvp'], 'name', None)} worst={getattr(cs['worst'], 'name', None)} "
              f"band_worst={VS._band(rep, cs['worst']) if cs['worst'] else ''} team_line={bool(rep.team_comment)}")
        for lang in ("zh", "en"):
            sc = VS.build(rep, lang)
            if sc["skip"]:
                print(f"  [{lang}] SKIP {sc['skip']}")
                continue
            meas = synth_len(sc["text"], lang) if synth else None
            flags = checks(rep, sc, lang)
            op = next((t for k, t in sc["parts"] if k == "open"), "")
            if op in prev_open[lang][-3:]:
                flags.append("OPEN-REPEAT")
            prev_open[lang].append(op)
            print(f"  [{lang}] est={sc['est']}" + (f" espeak={meas:.1f}" if meas else "") + f" {flags or ''}")
            print("      " + sc["text"])
            rows.append((mid, lang, sc["est"], meas, flags))
            C.remember(rep, sc["ids"])           # as if broadcast succeeded
    ms = [(r[2], r[3]) for r in rows if r[3]]
    if ms:
        print("\nest vs espeak: n=%d  max|diff|=%.1f s  max measured=%.1f  min measured=%.1f" % (
            len(ms), max(abs(a - b) for a, b in ms), max(b for _, b in ms), min(b for _, b in ms)))
    print("flags:", sum(1 for r in rows if r[4]), "of", len(rows))
    try:
        os.remove(hist)
    except OSError:
        pass


if __name__ == "__main__":
    main(sys.argv[1:])
