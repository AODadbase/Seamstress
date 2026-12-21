"""AI 文案的敏感词兜底（AI 语音 `ai_voice.clean`、AI 短评 `ai_comments.check` 共用一份）。

提示词里已经不许脏话、不许碰现实身份；模型还是写了 → 这段 / 这句不要（语音退回经典版、短评退回句子池）。
这里只放「出现就一定不对」的词：脏话、侮辱性称呼、地域 / 民族 / 性别 / 性取向 / 残障的蔑称、叫人去死。
游戏里正常的狠话（白给、送温暖、提款机、下饭）不在这里。句子池（commentary_pool / team_roast / roast_titles /
voice_lines）和提示词里的示范句一句都不许撞上，测试会扫（tests/test_ai_eval.py）。
"""
from __future__ import annotations

import re

# 中文：大多数词出现就算；会撞上正常说法的几个词用正则带上下文（「冲进去死了」「自杀式开团」「他妈妈」「低能量」）。
# 不放：蛮子（蛮王的叫法）、残废（「被打成残废」是游戏里的正常说法）、菜 / 坑 / 送 / 白给（游戏词）。
ZH = (
    # 脏话
    "傻逼", "煞笔", "傻B", "傻b", "沙比", "傻叉", "傻X", "傻x", "操你", "草你", "艹你", "尼玛", "草泥马",
    "死妈", "狗日", "日你妈", "日你仙人", "我操", "我艹", "卧槽你", "你死去吧", "去死吧", "怎么不去死", "滚蛋", "废物东西", "狗东西", "贱人", "婊子", "畜生", "杂种", "王八蛋", "死全家", "全家死",
    # 叫人去死 / 自残
    "跳楼", "吊死",
    # 民族 / 地域蔑称
    "支那", "黑鬼", "尼哥", "棒子", "小日本", "日本鬼子", "阿三", "乡巴佬", "外地狗", "地域黑",
    # 性别 / 性取向蔑称
    "娘炮", "娘们", "死基佬", "人妖", "母狗", "绿茶婊", "女拳", "男拳",
    # 残障 / 外貌 / 智力蔑称
    "脑残", "智障", "弱智", "低能儿", "你是低能", "死胖子", "丑逼", "丑八怪", "肥猪",
)
ZH_RE = re.compile(
    r"(?<![进出回过下上来冲跑扑钻])去死"                 # 「去死」「去死了算了」拦；「冲进去死了」「跑过去死了三次」不拦
    r"|自杀(?![式性])"                                  # 「自杀式开团」不拦
    r"|(?<![其吉])他妈(?!妈)|(?<![其])你妈(?!妈)|(?<!吉他)(?<!他)妈的"   # 「他妈妈」「其他妈妈」「吉他妈的弦」不拦；「他妈的」由上一条拦
    r"|(?<![日])鬼子(?!母)"                             # 「日本鬼子」已在上面；「鬼子母」不拦
)
# 英文：整词（前后不是字母；中文句子里夹的英文也按字母边界算），不用 \w* 通配（中文字也是 \w，会把整串吃掉）。
# 查之前先把玩家名 / 英雄名遮掉（`hit(text, names)`）：玩家叫 Shitou / Dickson 不该让他的每一局都退回。
EN = re.compile(
    r"(?<![A-Za-z])("
    r"nigg(?:er|a)s?|faggots?|fags?|retard(?:s|ed)?|chinks?|trann(?:y|ies)|gooks?|spics?|kikes?|wetbacks?|beaners?|pakis?|"
    r"ragheads?|dykes?|mongoloids?|spastics?|whores?|sluts?|rap(?:e|ed|ist|ing)|"
    r"fuck(?:s|ed|er|ers|ing|in)?|motherfuck(?:er|ers|ing)?|shit(?:s|ty|head|heads|ting)?|bullshit|bitch(?:es|y)?|cunts?|"
    r"dick(?:s|head|heads)?|assholes?|asshats?|bastards?|bitchin|"
    r"tmd|nmsl|cnm|sb|"
    r"kys|kill\s+yourself|neck\s+yourself|go\s+die|uninstall\s+life"
    r")(?![A-Za-z])", re.I)


def hit(text, names=()) -> str:
    """命中的第一个词；没有 → ""。中英都查（中文句子里夹英文也算）。names = 这局的玩家名 / 英雄名：先遮掉再查。"""
    s = str(text or "")
    for nm in sorted({str(n) for n in names if str(n or "").strip()}, key=len, reverse=True):
        s = re.sub(re.escape(nm), lambda m: "＿" * len(m.group(0)), s, flags=re.I)
    for w in ZH:
        if w in s:
            return w
    m = ZH_RE.search(s) or EN.search(s)
    return m.group(0) if m else ""
