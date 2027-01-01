"""服务器自定义代称（2027-01-01）：一个词 = 「打得菜」的圈内代称。管理员在 Discord 里用 /代称（中转存、云端读），
或者在本机设置 › 战报里填（`comment_alias`，只存本机设置文件；只用在软件里的战报和自己的 Webhook / 自带机器人，
官方机器人 / Link 模式的服务器只认那个服务器的 /代称，见 `discord_allowed`）。配了以后，句子池 / AI 短评可以说后段里
数据确实差的那个人「打得像 {代称}」（整局最多一次，`commentary.apply_alias`、`ai_comments`）；这个人用的是「加重英雄」
之一 → 说得更重。语音播报永远不念代称句（`commentary.voice_line`）。

这里只做校验和英雄匹配，任何地方读到代称都先过 `clean()`（中转写的时候已经查过形状和敏感词；云端 / 软件读的时候再查一遍，
不合格的词直接丢掉 = 当没配）。
- 词：2–8 个可见字符（纯拉丁字母 / 数字的至少 3 个）；只许汉字、拉丁字母、数字、_、-；不能全是数字 / 符号；
  不能撞 `ai_blocklist`：原样查一遍，去掉 _ / - 再查，数字按常见写法换回字母（0→o 1→i/l 3→e 4→a 5→s 7→t）再查，
  英文还查词里面的片段（≥ 4 个字母）。@、<@…>、网址、Markdown 符号、换行都不在允许的字符里。
- 加重英雄：最多 3 个，按随包英雄表（`champ_names.json`：中文名 / 称号 / 英文名 / 代号 / 常见叫法）认成英雄 id；
  认不出的丢掉。中转存的是 id。
词本身不进日志、不进测试样张；日志只写「代称 开 / 关」。不存、不算任何真实名字或人的散列。
"""
from __future__ import annotations

import json
import os
import re
import unicodedata

TERM_MIN, TERM_MIN_LATIN, TERM_MAX = 2, 3, 8
HEAVY_MAX = 3
HEAVY_LEN = 24
SETTING = "comment_alias"
DEFAULT = {"on": False, "term": "", "heavy": []}
BARD_ID = 432

_CJK = "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
_TERM_RE = re.compile(r"^[A-Za-z0-9_\-" + _CJK + r"]+$")
_LETTER_RE = re.compile(r"[A-Za-z" + _CJK + r"]")
_CJK_RE = re.compile(r"[" + _CJK + r"]")
_HEAVY_RE = re.compile(r"^[A-Za-z0-9 .'&\u00b7" + _CJK + r"]+$")
_FOLDS = (str.maketrans("013457", "oieast"), str.maketrans("013457", "oleast"))


def latin(term: str) -> bool:
    """纯拉丁字母 / 数字 / _ / - 的词（没有汉字）：匹配时按整词算。"""
    return not _CJK_RE.search(term or "")


def _blocked(s: str) -> bool:
    from . import ai_blocklist as B
    bare = s.replace("_", "").replace("-", "")
    for v in {s, bare} | {bare.translate(t) for t in _FOLDS}:
        if B.hit(v) or B.hit(v.lower()):
            return True
        low = v.lower()
        for i in range(len(low)):                          # 英文词表按整词：词里面夹着的脏词也要拦（片段至少 4 个字母）
            for j in range(i + 4, len(low) + 1):
                if B.EN.fullmatch(low[i:j]):
                    return True
    return False


def term_problem(raw) -> str:
    """词不合格的原因（空串 = 合格）：type / length / chars / digits / blocked。和中转 aliasTermProblem 同一套。"""
    if not isinstance(raw, str):
        return "type"
    s = raw.strip()
    if not TERM_MIN <= len(s) <= TERM_MAX or (latin(s) and len(s) < TERM_MIN_LATIN):
        return "length"
    if not _TERM_RE.match(s):
        return "chars"
    if not _LETTER_RE.search(s):
        return "digits"
    if _blocked(s):
        return "blocked"
    return ""


def clean_term(raw) -> str:
    return raw.strip() if not term_problem(raw) else ""


def key(s) -> str:
    """英雄名比较用：NFKC、小写、只留字母和数字（Miss Fortune = missfortune；Kha'Zix = khazix；Nunu & Willump = nunuwillump）。"""
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return "".join(ch for ch in s if unicodedata.category(ch)[0] in "LN")


# ---------------------------------------------------------------- 英雄表
_NAMES: dict | None = None
_INDEX: dict | None = None
_CLASSES: dict | None = None


def _here(name: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), name)


def names_table() -> dict:
    """{id: [中文名, 中文称号, 英文名, 代号, [常见叫法]]}（随包 champ_names.json）。"""
    global _NAMES
    if _NAMES is None:
        try:
            with open(_here("champ_names.json"), encoding="utf-8") as f:
                _NAMES = {int(k): v for k, v in (json.load(f).get("champs") or {}).items()}
        except (OSError, ValueError, TypeError, AttributeError):
            _NAMES = {}
    return _NAMES


def _classes() -> dict:
    global _CLASSES
    if _CLASSES is None:
        try:
            with open(_here("champ_classes.json"), encoding="utf-8") as f:
                _CLASSES = {int(k): str(v[0]) for k, v in (json.load(f).get("champs") or {}).items()}
        except (OSError, ValueError, TypeError, IndexError, AttributeError):
            _CLASSES = {}
    return _CLASSES


def _index() -> dict:
    global _INDEX
    if _INDEX is None:
        _INDEX = {}
        for cid, row in names_table().items():
            for n in list(row[:4]) + list(row[4] if len(row) > 4 else []) + [_classes().get(cid, "")]:
                if key(n):
                    _INDEX.setdefault(key(n), cid)
    return _INDEX


def resolve(name) -> int:
    """英雄名 / 称号 / 代号 / 常见叫法 / id → 英雄 id；认不出 → 0。"""
    if isinstance(name, int) and not isinstance(name, bool):
        return name if name in names_table() else 0
    s = str(name or "").strip()
    if s.isdigit():
        return int(s) if int(s) in names_table() else 0
    return _index().get(key(s), 0)


def display(cid: int, lang: str = "zh") -> str:
    row = names_table().get(int(cid or 0))
    return "" if not row else (row[0] if lang == "zh" else row[2])


def clean_heavy(raw) -> list:
    """→ 英雄 id 列表（去重、最多 3 个）；认不出 / 形状不对的丢掉。"""
    out = []
    for x in raw if isinstance(raw, (list, tuple)) else ():
        if isinstance(x, bool):
            continue
        if isinstance(x, str):
            s = " ".join(x.split())
            if not s or len(s) > HEAVY_LEN or not _HEAVY_RE.match(s):
                continue
            x = s
        cid = resolve(x) if isinstance(x, (str, int)) else 0
        if cid and cid not in out:
            out.append(cid)
        if len(out) >= HEAVY_MAX:
            break
    return out


def clean(value) -> dict | None:
    """中转的 alias 字段 / 本机的 comment_alias → {"term", "heavy": [英雄 id]}；没配、关着、词不合格 → None。"""
    if not isinstance(value, dict) or value.get("on") is False:
        return None
    term = clean_term(value.get("term"))
    if not term:
        return None
    return {"term": term, "heavy": clean_heavy(value.get("heavy"))}


def clean_setting(v) -> dict:
    """本机设置文件里的 comment_alias（可能被手改）：形状收好；词不合格 → 关掉、清空；加重英雄只留认得出的（存中文名，界面直接显示）。"""
    if not isinstance(v, dict):
        return dict(DEFAULT, heavy=[])
    term = v.get("term") if isinstance(v.get("term"), str) else ""
    term = term.strip()[:TERM_MAX * 4]
    bad = bool(term_problem(term))
    return {"on": bool(v.get("on")) and not bad, "term": "" if bad else term,
            "heavy": [display(c) or str(c) for c in clean_heavy(v.get("heavy"))]}


# ---------------------------------------------------------------- 玩家
def player_champ(p) -> int:
    cid = int(getattr(p, "champion_id", 0) or 0)
    return cid if cid > 0 else resolve(getattr(p, "champion", ""))


def champ_names(p) -> dict:
    """这名玩家的英雄名：{"zh": 中文名, "en": 英文名}（随包表；表里没有 → 战报里显示的名字 / 念得出来的英文名）。"""
    cid = player_champ(p)
    row = names_table().get(cid)
    if row:
        return {"zh": row[0], "en": row[2]}
    from . import voice_script as VS
    champ = str(getattr(p, "champion", "") or "")
    zh = VS.champ_spoken(champ, "zh", cid) or champ
    en = VS.champ_spoken(champ, "en", cid)
    if not en and cid in _classes():
        en = " ".join(w.capitalize() for w in _classes()[cid].split("_"))
    return {"zh": zh if zh and zh != "?" and not zh.startswith("#") else "", "en": en}


def is_heavy(p, alias: dict | None) -> bool:
    return bool(alias) and player_champ(p) in (alias.get("heavy") or ())


def is_bard(p) -> bool:
    return player_champ(p) == BARD_ID


def heavy_bard(alias: dict | None) -> bool:
    return bool(alias) and BARD_ID in (alias.get("heavy") or ())


def of_rep(rep) -> dict | None:
    """这一局用的代称（`rep.comment_alias`，软件 / 云端按服务器放上去）；再校验一遍。"""
    return clean(getattr(rep, "comment_alias", None))


def pattern(term: str):
    """找这个词：有汉字 → 照原样找（不分大小写）；纯拉丁 → 整词（前后不是字母 / 数字），「Xxx」不算用了「xx」。"""
    t = re.escape(term)
    return re.compile(t if not latin(term) else r"(?<![A-Za-z0-9])" + t + r"(?![A-Za-z0-9])", re.I)


def mentions(text: str, term: str) -> bool:
    return bool(term) and bool(pattern(term).search(str(text or "")))


def discord_allowed(g: dict | None) -> bool:
    """本机的代称能不能进发到 Discord 的战报：自己的 Webhook / 自带机器人（token）可以；官方机器人（Link 模式，
    discord_mode = official）的服务器只认那个服务器管理员的 /代称（不然成员在本机设一个就绕过了「只有管理员能设」）。"""
    return str((g or {}).get("discord_mode") or "webhook") != "official"
