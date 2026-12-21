"""AI 文案的敏感词兜底（AI 语音 `ai_voice.clean`、AI 短评 `ai_comments.check` 共用一份）。

提示词里已经不许脏话、不许碰现实身份；模型还是写了 → 这段 / 这句不要（语音退回经典版、短评退回句子池）。
这里只放「出现就一定不对」的词：脏话、侮辱性称呼、地域 / 民族 / 性别 / 性取向 / 残障的蔑称、叫人去死。
游戏里正常的狠话（白给、送温暖、提款机、下饭）不在这里。句子池（commentary_pool / team_roast / roast_titles /
voice_lines）和提示词里的示范句一句都不许撞上，测试会扫（tests/test_ai_eval.py）。
"""
from __future__ import annotations

import re

ZH = (
    # 脏话
    "傻逼", "煞笔", "傻B", "傻b", "沙比", "傻叉", "傻X", "傻x", "他妈", "妈的", "操你", "草你", "艹你", "尼玛", "你妈", "草泥马",
    "死妈", "狗日", "滚蛋", "废物东西", "狗东西", "贱人", "婊子", "畜生", "杂种", "王八蛋", "死全家", "全家死",
    # 叫人去死 / 自残
    "去死", "自杀", "跳楼", "吊死",
    # 民族 / 地域蔑称
    "支那", "黑鬼", "尼哥", "棒子", "小日本", "日本鬼子", "鬼子", "阿三", "蛮子", "乡巴佬", "外地狗", "地域黑",
    # 性别 / 性取向蔑称
    "娘炮", "娘们", "死基佬", "人妖", "母狗", "绿茶婊", "女拳", "男拳",
    # 残障 / 外貌 / 智力蔑称
    "残废", "脑残", "智障", "弱智", "低能", "死胖子", "丑逼", "丑八怪", "肥猪",
)
EN = re.compile(
    r"\b("
    r"nigg(?:er|a)s?|faggots?|fags?|retard(?:s|ed)?|chinks?|trann(?:y|ies)|gooks?|spics?|kikes?|wetbacks?|beaners?|pakis?|"
    r"ragheads?|dykes?|mongoloids?|spastics?|cripples?|whores?|sluts?|rap(?:e|ed|ist|ing)|"
    r"fuck\w*|shit\w*|bitch\w*|cunt\w*|dick\w*|asshole\w*|bastard\w*|motherfuck\w*|"
    r"kys|kill\s+yourself|neck\s+yourself|go\s+die|uninstall\s+life"
    r")\b", re.I)


def hit(text) -> str:
    """命中的第一个词；没有 → ""。中英都查（中文句子里夹英文也算）。"""
    s = str(text or "")
    for w in ZH:
        if w in s:
            return w
    m = EN.search(s)
    return m.group(0) if m else ""
