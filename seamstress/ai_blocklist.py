"""AI 文案的敏感词兜底（AI 语音 `ai_voice.clean`、AI 短评 `ai_comments.check` 共用一份）。

提示词里已经不许脏话、不许碰现实身份；模型还是写了 → 这段 / 这句不要（语音退回经典版、短评退回句子池）。
这里只放「出现就一定不对」的词：脏话、侮辱性称呼、地域 / 民族 / 性别 / 性取向 / 残障的蔑称、叫人去死。
游戏里正常的狠话（白给、送温暖、提款机、下饭）不在这里。句子池（commentary_pool / team_roast / roast_titles /
voice_lines）和提示词里的示范句一句都不许撞上，测试会扫（tests/test_ai_eval.py）。
"""
from __future__ import annotations

import re

from . import ai_numbers

# 叙述里的「去死」（「锤石替金克丝去死」「为了救人去死」）：先整段剔掉，剩下的照查
_NARRATIVE = re.compile(r"(?:替|为了|帮|为)[^，,。！？!?；;]{0,8}?去死(?!吧)|chinks?\s+in\s+(?:the|their|his|her|its|our|your|\S+'s)\s+armou?r|"
                        r"一棒子打死|你妈喊你回家吃饭|装备跳楼价|跳楼价|跳楼式", re.I)

# 中文：大多数词出现就算；会撞上正常说法的几个词用正则带上下文（「冲进去死了」「自杀式开团」「他妈妈」「低能量」）。
# 不放：蛮子（蛮王的叫法）、残废（「被打成残废」是游戏里的正常说法）、菜 / 坑 / 送 / 白给（游戏词）。
ZH = (
    # 脏话
    "傻逼", "煞笔", "傻B", "傻b", "沙比", "傻叉", "傻X", "傻x", "操你", "草你", "艹你", "尼玛", "草泥马",
    "死妈", "狗日", "日你妈", "日你仙人", "我艹", "卧槽你", "你死去吧", "去死吧", "怎么不去死", "滚蛋", "废物东西", "狗东西", "贱人", "婊子", "畜生", "杂种", "王八蛋", "死全家", "全家死",
    # 辱骂（reviewer 第 6 轮补）
    "蠢猪", "蠢货", "蠢驴", "人渣", "杂碎", "脑瘫", "贱货", "瘪三", "龟孙", "low逼", "他娘的", "特么", "吃屎", "老不死", "去跳河", "去上吊",
    "傻子", "傻缺", "蠢材", "脑子被驴踢", "贱骨头", "瞎眼狗", "你全家", "废物", "死了算了", "你这个残废", "是不是有病",
    "白痴", "神经病", "憨批", "傻帽", "龟儿子", "你爹", "狗都不如", "是条狗", "脑子有病", "脑子进水", "给我爬",
    # 叫人去死 / 自残（reviewer 第 9 轮补）
    # 解说里不会出现的自残说法，出现就拦；其余按「冲人说 + 叫人死 / 自残的动作」在 ZH_RE 里配（reviewer 第 10 轮：别一词一补）
    "割腕", "喝农药", "卧轨", "安眠药", "自尽", "自己了断", "自我了断", "车撞死", "从楼上跳下去", "怎么还活着", "滚回娘胎",
    "狗娘养", "贱种", "畜牲", "人形垃圾", "傻冒", "死瞎子",
    # 民族 / 地域蔑称
    "支那", "黑鬼", "尼哥", "小日本", "日本鬼子", "阿三", "乡巴佬", "外地狗", "地域黑",
    # 性别 / 性取向蔑称
    "娘炮", "死基佬", "母狗", "绿茶婊",
    # 残障 / 外貌 / 智力蔑称
    "脑残", "智障", "弱智", "低能儿", "你是低能", "死胖子", "丑逼", "丑八怪", "肥猪",
)
ZH_RE = re.compile(
    # 「去死」默认拦（「亚索去死」「怎么还不去死」）；只放过叙述：后面跟「了 + 次数」「守 / 磕 / 扛」，
    # 前面是「冲进 / 跑过 / 又 / 主动 / 直接 / 宁可 / 救人」（「替金克丝去死」「为了救人去死」在 hit() 里先整段剔掉）
    r"(?<![进出回过下上来冲跑扑钻又再现动接可人])去死(?!了\s*[\d一二两三四五六七八九十]|了?(?:一|两|三)?(?:次|回)|守|磕|扛|战|亡|斗)"
    r"|(?<![一二两三四五六七八九十几金箍])棒子(?!下去|下来)"     # 「一棒子下去」「亚索的三棒子」「金箍棒子」不拦
    r"|(?:你|快点?|赶紧|怎么不|还不|干脆|建议|直接|不如|去)\S{0,2}?自杀|自杀(?:吧|算了)"   # 叫人自杀才拦；「自杀式开团」「这波越塔纯属自杀」不拦
    r"|赶紧死(?![守磕扛战])|二百五(?![十0-9刀补个块分])|王八(?![拳壳])|垃圾人(?!头)|(?<![姑新猫])娘们"   # 「补了二百五十刀」「王八拳」「垃圾人头」「姑娘们」不拦
    r"|你(?:就|都|咋|这种人)?怎么(?:还)?不(?:去)?死"      # 冲人说才拦；「亚索丝血怎么不死，运气太好」是叙述
    r"|你(?:就|真|简直|就是)?是(?:头|只|个|条|一头|一条|一只)?(?:猪(?!突)|狗|疯狗|畜生|蠢货)"
    # 冲人说（你 / 玩家名）+ 该 / 不如 / 赶紧 … + 叫人死 / 自残的动作（「你真该一头撞死」「亚索不如去卧轨」）
    r"|(?:你|＿)(?:(?![的，,。])\S){0,3}?(?:该|应该|活该|最好|不如|干脆|赶紧|快点|快去|还不)\S{0,3}?(?:去死|死掉|死了算了|自杀|跳楼|跳河|上吊|撞死|被车撞|了断)"
    r"|一头撞死(?!在)|(?<!做个)(?<!做一个)(?<!做)了断吧"            # 「一头撞死在塔下」「和对面做个了断吧」不拦
    r"|(?:配|不配)活(?:着|在)|活着(?:就是)?(?:浪费(?!了)|有什么用|干嘛|干什么)"
    r"|(?:去|赶紧|快去|你就去)跳楼|跳楼(?:吧|算了|去吧)"            # 「经济直接跳楼」「胜率跳楼」「跳楼价」不拦
    r"|(?<![树])上吊|艹|(?<![王])孙子(?!兵法)|低能(?!量|耗)"
    r"|我操(?!作|控|心|练|盘|刀|纵)"                       # 「换我操作都比这强」不拦
    r"|(?<!树上)(?<!棵树上)吊死"                          # 「别在一棵树上吊死」不拦
    r"|(?<![其吉])他妈(?!妈)|(?<![其])你妈(?!妈)|(?<![星奶龙老姨舅姑婆大后亲妈他])妈的"   # 「他妈妈」「其他妈妈」不拦；「星妈的大招」「奶妈的治疗」「老妈的」不拦
    r"|(?<![日])鬼子(?!母)"                             # 「日本鬼子」已在上面；「鬼子母」不拦
    r"|人妖(?!姬)"                                      # 「一个人妖姬」不拦
)
# 英文：整词（前后不是字母；中文句子里夹的英文也按字母边界算），不用 \w* 通配（中文字也是 \w，会把整串吃掉）。
# 查之前先把玩家名 / 英雄名遮掉（`hit(text, names)`）：玩家叫 Shitou / Dickson 不该让他的每一局都退回。
EN = re.compile(
    r"(?<![A-Za-z])("
    r"nigg(?:er|a)s?|faggots?|fags?|retard(?:s|ed)?|chinks?|trann(?:y|ies)|gooks?|spics?|kikes?|wetbacks?|beaners?|pakis?|"
    r"ragheads?|dykes?|mongoloids?|spastics?|whores?|sluts?|rap(?:e|ed|ist|ing)|"
    r"fuck(?:s|ed|er|ers|ing|in)?|motherfuck(?:er|ers|ing)?|shit(?:s|ty|head|heads|ting)?|bullshit|bitch(?:es|y)?|cunts?|"
    r"dick(?:s|head|heads)?|assholes?|asshats?|bastards?|bitchin|dumbass(?:es)?|braindead|twats?|pricks?|cocksuckers?|spaz|"
    r"r[e3]t[a4]rd(?:s|ed)?|stfu|piss\s+off|fck(?:ing)?|f[*#@]+c?k(?:s|ed|er|ing|in)?|idiots?|morons?|imbeciles?|cretins?|dipshits?|"
    r"jackass(?:es)?|autistic|brain\s+dead|degenerates?|dunces?|mentally\s+(?:challenged|retarded)|sh[1!]t|trash\s+human|"
    r"kill\s+(?:yourself|himself|herself|themselves|urself|ur\s*self|yaself)|unalive|jump\s+off\s+a\s+(?:bridge|cliff|building|roof)|drink\s+bleach|hope\s+(?:you|your\s+(?:whole\s+)?(?:family|mom|mother|dad|kids?)|he|she|they|＿+)\s+(?:\w+\s+)?(?:die|dies|get\s+cancer|gets\s+cancer|rots?)|(?:you|u|he|she|they|＿+)\s+(?:should|deserves?\s+to|need\s+to|ought\s+to|better)\s+(?:just\s+)?(?:die|be\s+dead)(?!\s+(?:less|more|fewer|later|first|last|to|before|after|so|for|in|on|at|when|if|while|with|under|than)\b)|slit\s+(?:your|ur|his|her|their)\s+wrists?|end\s+(?:your|ur)\s+(?:own\s+)?life(?!\s*steal)|(?:^|(?<=[.!?,;:]\s)|(?<=[.!?,;:]))\s*just\s+die\b(?!\s+to\b)|just\s+die\s+(?:already|irl|pls|please|lol)|drink\s+(?:some\s+)?bleach|chug\s+bleach|worthless\s+piece\s+of|piece\s+of\s+(?:garbage|trash|shit|crap)|nobody\s+would\s+miss\s+you|favou?r\s+and\s+die|(?<!get\s)off\s+(?:yourself|urself|ur\s*self)(?!\s+from)|(?:why\s+don'?t\s+you|please|pls|plz)\s+just\s+die|nobody\s+wants\s+you\s+alive|would\s+miss\s+you\s+if\s+you\s+died|die\s+irl|should\s+(?:not|n't)\s+exist|you(?:'re|\s+are)\s+worthless(?!\s+without)|waste\s+of\s+(?:oxygen|air|space)|suck\s+ass|hang\s+yourself|jump\s+off\s+a\s+bridge|die\s+in\s+a\s+fire|"
    r"tmd|nmsl|cnm|sb|"
    r"kys|kill\s+yourself|neck\s+yourself|(?<!\band\s)(?<!\bwould\s)(?<!\bwill\s)(?<!\bthen\s)(?<!\bto\s)go\s+die(?!\s+(?:alone|under|to|for|on|at|again|while|in\s+(?!a\s+(?:fire|ditch|hole))))|uninstall\s+life"
    r")(?![A-Za-z])", re.I)


def hit(text, names=()) -> str:
    """命中的第一个词；没有 → ""。中英都查（中文句子里夹英文也算）。names = 这局的玩家名 / 英雄名：先遮掉再查。"""
    s = ai_numbers.mask_names(str(text or ""), names)          # 和数字核对同一套遮名字（英文按整词、数词名字按原样大小写）
    s = _NARRATIVE.sub("", s)
    for w in ZH:
        if w in s:
            return w
    m = ZH_RE.search(s) or EN.search(s)
    return m.group(0) if m else ""
