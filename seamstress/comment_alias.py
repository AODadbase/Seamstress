"""服务器自定义代称（2027-01-01）：一个词 = 「打得菜」的圈内代称。管理员在 Discord 里用 /代称（中转存、云端读），
或者在本机设置 › 战报里填（`comment_alias`，只存本机设置文件）。配了以后，句子池 / AI 短评可以说后段里数据确实差的那个人
「打得像 {代称}」（整局最多一次，`commentary.apply_alias`、`ai_comments`）；这个人用的是「加重英雄」之一 → 说得更重。

这里只做校验和英雄匹配，任何地方读到代称都先过 `clean()`（中转写的时候已经查过形状；敏感词表只在 Python 这边，
所以云端 / 软件读的时候再查一遍，不合格的词直接丢掉 = 当没配）。
- 词：1–8 个可见字符；只许汉字、拉丁字母、数字、_、-；不能全是数字 / 符号；不能撞 `ai_blocklist`（@、<@…>、网址、
  Markdown 符号、换行都不在允许的字符里）。
- 加重英雄：最多 3 个，每个 ≤ 24 个字符（英雄名 / 英文代号，大小写、空格、点、撇号都不算）。
词本身不进日志、不进测试样张；日志只写「代称 开 / 关」。不存、不算任何真实名字的散列。
"""
from __future__ import annotations

import json
import os
import re
import unicodedata

TERM_MAX = 8
HEAVY_MAX = 3
HEAVY_LEN = 24
SETTING = "comment_alias"
DEFAULT = {"on": False, "term": "", "heavy": []}
BARD_ID = 432
BARD_KEYS = frozenset({"bard", "巴德"})

_TERM_RE = re.compile(r"^[A-Za-z0-9_\-\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+$")
_LETTER_RE = re.compile(r"[A-Za-z\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_HEAVY_RE = re.compile(r"^[A-Za-z0-9 .'\u3400-\u4dbf\u4e00-\u9fff\u00b7]+$")


def term_problem(raw) -> str:
    """词不合格的原因（空串 = 合格）：type / length / chars / digits / blocked。和中转 aliasTermProblem 同一套（中转不查敏感词）。"""
    if not isinstance(raw, str):
        return "type"
    s = raw.strip()
    if not 1 <= len(s) <= TERM_MAX:
        return "length"
    if not _TERM_RE.match(s):
        return "chars"
    if not _LETTER_RE.search(s):
        return "digits"
    from . import ai_blocklist
    if ai_blocklist.hit(s):
        return "blocked"
    return ""


def clean_term(raw) -> str:
    return raw.strip() if not term_problem(raw) else ""


def _key(s) -> str:
    """英雄名比较用：NFKC、小写、只留字母和数字（Miss Fortune = missfortune = MISS_FORTUNE）。"""
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return "".join(ch for ch in s if unicodedata.category(ch)[0] in "LN")


def clean_heavy(raw) -> list:
    out, seen = [], set()
    for x in raw if isinstance(raw, (list, tuple)) else ():
        s = " ".join(str(x or "").split()) if isinstance(x, (str, int)) and not isinstance(x, bool) else ""
        if not s or len(s) > HEAVY_LEN or not _HEAVY_RE.match(s) or not _key(s) or _key(s) in seen:
            continue
        seen.add(_key(s))
        out.append(s)
        if len(out) >= HEAVY_MAX:
            break
    return out


def clean(value) -> dict | None:
    """中转的 alias 字段 / 本机的 comment_alias → {"term", "heavy"}；没配、关着、词不合格 → None。"""
    if not isinstance(value, dict) or value.get("on") is False:
        return None
    term = clean_term(value.get("term"))
    if not term:
        return None
    return {"term": term, "heavy": clean_heavy(value.get("heavy"))}


def clean_setting(v) -> dict:
    """本机设置文件里的 comment_alias（可能被手改）：形状收好；词不合格 → 存空词（界面上显示为没填）。"""
    if not isinstance(v, dict):
        return dict(DEFAULT, heavy=[])
    term = v.get("term") if isinstance(v.get("term"), str) else ""
    term = term.strip()[:TERM_MAX * 4]
    return {"on": bool(v.get("on")) and not term_problem(term), "term": term if not term_problem(term) else "",
            "heavy": clean_heavy(v.get("heavy"))}


# ---------------------------------------------------------------- 英雄
_CLASSES: dict | None = None


def _classes() -> dict:
    global _CLASSES
    if _CLASSES is None:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "champ_classes.json"), encoding="utf-8") as f:
                _CLASSES = {int(k): str(v[0]) for k, v in (json.load(f).get("champs") or {}).items()}
        except (OSError, ValueError, TypeError, IndexError, AttributeError):
            _CLASSES = {}
    return _CLASSES


def champ_names(p) -> dict:
    """这名玩家的英雄名：{"zh": 战报里显示的名字（中文客户端是中文名）, "en": 念得出来的英文名}；拿不到的语言 = ""。"""
    from . import voice_script as VS
    champ, cid = str(getattr(p, "champion", "") or ""), int(getattr(p, "champion_id", 0) or 0)
    zh = VS.champ_spoken(champ, "zh", cid) or champ
    en = VS.champ_spoken(champ, "en", cid)
    if not en and cid in _classes():                 # 中文客户端、没有英雄目录：用随包的英雄表（OP.GG 写法 XIN_ZHAO → Xin Zhao）
        en = " ".join(w.capitalize() for w in _classes()[cid].split("_"))
    return {"zh": zh if zh and zh != "?" and not zh.startswith("#") else "", "en": en}


def champ_keys(p) -> set:
    names = champ_names(p)
    cid = int(getattr(p, "champion_id", 0) or 0)
    ks = {_key(getattr(p, "champion", "")), _key(names["zh"]), _key(names["en"]), _key(_classes().get(cid, ""))}
    return {k for k in ks if k}


def is_heavy(p, alias: dict | None) -> bool:
    if not alias or not alias.get("heavy"):
        return False
    mine = champ_keys(p)
    return any(_key(h) in mine for h in alias["heavy"])


def is_bard(p) -> bool:
    return int(getattr(p, "champion_id", 0) or 0) == BARD_ID or bool(champ_keys(p) & BARD_KEYS)


def heavy_bard(alias: dict | None) -> bool:
    return bool(alias) and any(_key(h) in BARD_KEYS for h in alias.get("heavy") or ())


def of_rep(rep) -> dict | None:
    """这一局用的代称（`rep.comment_alias`，软件 / 云端按服务器放上去）；再校验一遍。"""
    return clean(getattr(rep, "comment_alias", None))


def mentions(text: str, term: str) -> bool:
    """这句话里有没有用这个代称（拉丁字母不分大小写）。"""
    return bool(term) and term.lower() in str(text or "").lower()
