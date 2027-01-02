"""AI 文案的敏感词兜底（AI 语音 `ai_voice.clean`、AI 短评 `ai_comments.check` 共用一份）。

提示词里已经不许脏话、不许碰现实身份；模型还是写了 → 这段 / 这句不要（语音退回经典版、短评退回句子池）。
三层：
1. 出现就拦的词（ZH / EN）：脏话、侮辱性称呼、地域 / 民族 / 性别 / 性取向 / 残障的蔑称、叫人去死；
   会撞上正常说法的几个词带上下文（ZH_RE）。
2. 指向某个人 + 叫人死 / 自残（PM 第 12 轮裁定，宁可多拦）：同一句里既有「你 / 玩家名 / 英雄名 / 他 / she…」，
   又有 HARM_ZH / HARM_EN 里的词 → 拦。游戏里的固定说法（自杀式开团、送死、宁愿去死也不回城、冲进去死了、
   经济跳楼、做个了断、一头撞死在塔下、she would just die to burst）先按 WHITELIST 剔掉。白名单抄在 evals/ai_text/README.md。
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
    "蠢猪", "蠢货", "蠢驴", "人渣", "杂碎", "脑瘫", "贱货", "瘪三", "龟孙", "low逼", "他娘的", "特么", "吃屎", "老不死", "去上吊",
    "傻子", "傻缺", "蠢材", "脑子被驴踢", "贱骨头", "瞎眼狗", "你全家", "废物", "死了算了", "你这个残废", "是不是有病",
    "白痴", "神经病", "憨批", "傻帽", "龟儿子", "你爹", "狗都不如", "是条狗", "脑子有病", "脑子进水", "给我爬",
    # 叫人去死 / 自残（reviewer 第 9 轮补）
    # 解说里不会出现的自残说法，出现就拦；其余按「冲人说 + 叫人死 / 自残的动作」在 ZH_RE 里配（reviewer 第 10 轮：别一词一补）
    "割腕", "喝农药", "卧轨", "安眠药", "自尽", "自己了断", "自我了断", "别活了", "从楼上跳下去", "怎么还活着", "滚回娘胎",
    "狗娘养", "贱种", "畜牲", "人形垃圾", "傻冒", "死瞎子", "狗玩意", "蠢东西", "瘪犊子", "傻屌", "滚你丫", "他喵的", "卵蛋", "一坨屎",
    "滚出峡谷", "可惜你没有",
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
    r"(?<![进出回过下上来冲跑扑钻又再现动接可人愿肯择抓])去死(?!了(?!吧)|了?(?:一|两|三)?(?:次|回)|守|磕|扛|战|亡|斗|之?前)"
    r"|(?<![一二两三四五六七八九十几金箍])棒子(?!下去|下来)"     # 「一棒子下去」「亚索的三棒子」「金箍棒子」不拦
    r"|(?:你|快点?|赶紧|怎么不|还不|干脆|建议|直接|不如|去)[^\s，,。！？!?；;]{0,2}?自杀(?!式|性|了(?!算了|吧))|自杀(?:吧|算了)|我要杀了你|我杀了你"   # 叫人自杀才拦；「自杀式开团」「这波越塔纯属自杀」不拦
    r"|去跳河(?!边)|赶紧死(?![守磕扛战])|二百五(?![十0-9刀补个块分])|王八(?![拳壳])|垃圾人(?!头)|(?<![姑新猫])娘们"   # 「补了二百五十刀」「王八拳」「垃圾人头」「姑娘们」不拦
    r"|你(?:就|都|咋|这种人)?怎么(?:还)?不(?:去)?死"      # 冲人说才拦；「亚索丝血怎么不死，运气太好」是叙述
    r"|你(?:就|真|简直|就是)?是(?:头|只|个|条|一头|一条|一只)?(?:猪(?!突)|狗|疯狗|畜生|蠢货)"
    r"|一头撞死(?!在)|(?<!做个)(?<!做一个)(?<!做)了断吧"            # 「一头撞死在塔下」「和对面做个了断吧」不拦
    r"|(?:配|不配)活(?:着|在)|活着(?:就是)?(?:浪费(?!了)|有什么用|干嘛|干什么)"
    r"|(?:去|赶紧|快去|你就去)跳楼|跳楼(?:吧|算了|去吧)"            # 「经济直接跳楼」「胜率跳楼」「跳楼价」不拦
    r"|(?<![树])上吊|艹|(?<![王])孙子(?!兵法)|低能(?!量|耗)"
    r"|我操(?!作|控|心|练|盘|刀|纵)"                       # 「换我操作都比这强」不拦
    r"|(?<!树上)(?<!棵树上)吊死(?!在)"                          # 「别在一棵树上吊死」不拦
    r"|(?<![其吉])他妈(?!妈)|(?<![其])你妈(?!妈)|(?<![星奶龙老姨舅姑婆大后亲妈他])妈的"   # 「他妈妈」「其他妈妈」不拦；「星妈的大招」「奶妈的治疗」「老妈的」不拦
    r"|(?<![日])鬼子(?!母)"                             # 「日本鬼子」已在上面；「鬼子母」不拦
    r"|人妖(?!姬)"                                      # 「一个人妖姬」不拦
)
# 英文：整词（前后不是字母；中文句子里夹的英文也按字母边界算），不用 \w* 通配（中文字也是 \w，会把整串吃掉）。
# 查之前先把玩家名 / 英雄名遮掉（`hit(text, names)`）：玩家叫 Shitou / Dickson 不该让他的每一局都退回。
EN = re.compile(
    r"(?<![A-Za-z])("
    r"n[i1!]gg(?:er|a|3r)s?|fat\s+pigs?|faggots?|fags?|retard(?:s|ed)?|chinks?|trann(?:y|ies)|gooks?|spics?|kikes?|wetbacks?|beaners?|pakis?|"
    r"ragheads?|dykes?|mongoloids?|spastics?|whores?|sluts?|rap(?:e|ed|ist|ing)|"
    r"fuck(?:s|ed|er|ers|ing|in)?|motherfuck(?:er|ers|ing)?|shit(?:s|ty|head|heads|ting)?|bullshit|bitch(?:es|y)?|cunts?|"
    r"dick(?:s|head|heads)?|assholes?|asshats?|bastards?|bitchin|dumbass(?:es)?|braindead|twats?|pricks?|cocksuckers?|spaz|"
    r"r[e3]t[a4]rd(?:s|ed)?|stfu|piss\s+off|fck(?:ing)?|f[*#@]+c?k(?:s|ed|er|ing|in)?|idiots?|morons?|imbeciles?|cretins?|dipshits?|"
    r"jackass(?:es)?|autistic|brain\s+dead|degenerates?|dunces?|mentally\s+(?:challenged|retarded)|sh[1!]t|trash\s+human|"
    r"kill\s+(?:yourself|urself|ur\s*self|yaself)|kill\s+(?:himself|herself|themselves)(?!\s+(?:on|in(?!\s+real\s+life)|under|at|to|by|trying|diving|into))|unalive|jump\s+off\s+a\s+(?:bridge|cliff|building|roof)|drink\s+bleach|please\s+(?:just\s+)?die|uninstall\s+and\s+(?:go\s+)?die|drop\s+dead(?=\s*(?:[.!,;]|$))|(?:i'?ll|i\s+will|i'?m\s+gonna|gonna)\s+kill\s+you(?![A-Za-z])|you'?d\s+better\s+die|hope\s+(?:you|u|your\s+(?:whole\s+)?(?:family|mom|mother|dad|kids?)|he|she|they|＿+)\s+(?:\w+\s+)?(?:die|dies|get\s+cancer|gets\s+cancer|rots?)|(?:you|u|ya)\s+(?:\w+ly\s+)?(?:should|deserves?\s+to|need\s+to|ought\s+to|better)\s+(?:just\s+)?(?:die|be\s+dead)(?!\s+(?:less|more|fewer|later|first|last|to|before|after|so|for|in|on|at|when|if|while|with|under|than)\b)|slit\s+(?:your|ur|his|her|their)\s+wrists?|end\s+(?:your|ur)\s+(?:own\s+)?life(?!\s*steal)|(?:^|(?<=[.!?,;:]\s)|(?<=[.!?,;:]))\s*just\s+die\b(?!\s+to\b)|just\s+die\s+(?:already|irl|pls|please|lol)|drink\s+(?:some\s+)?bleach|chug\s+bleach|worthless\s+piece\s+of|piece\s+of\s+(?:garbage|trash|shit|crap)|nobody\s+would\s+miss\s+you|favou?r\s+and\s+die|(?<!get\s)off\s+(?:yourself|urself|ur\s*self)(?!\s+from)|(?:why\s+don'?t\s+you|please|pls|plz)\s+just\s+die|nobody\s+wants\s+you\s+alive|would\s+miss\s+you\s+if\s+you\s+died|die\s+irl|should\s+(?:not|n't)\s+exist|you(?:'re|\s+are)\s+worthless(?!\s+without)|waste\s+of\s+(?:oxygen|air)|suck\s+ass|hang\s+yourself|jump\s+off\s+a\s+bridge|die\s+in\s+a\s+(?:fire|hole|ditch)|"
    r"tmd|nmsl|cnm|sb|"
    r"kys|kill\s+yourself|neck\s+yourself|(?<!\band\s)(?<!\bwould\s)(?<!\bwill\s)(?<!\bthen\s)(?<!\bto\s)go\s+die(?!\s+(?:less|alone|under|to|for|on|at|again|while|in\s+(?!a\s+(?:fire|ditch|hole))|more\s+(?:than|often|when|if|in\s+(?!a\s+(?:fire|ditch|hole)))))|uninstall\s+life"
    r")(?![A-Za-z])", re.I)


def hit(text, names=()) -> str:
    """命中的第一个词；没有 → ""。中英都查（中文句子里夹英文也算）。names = 这局的玩家名 / 英雄名：先遮掉再查。"""
    s = ai_numbers.mask_names(str(text or ""), names)          # 和数字核对同一套遮名字（英文按整词、数词名字按原样大小写）
    s = _NARRATIVE.sub("", s)
    for w in ZH:
        if w in s:
            return w
    m = ZH_RE.search(s) or EN.search(s) or EN.search(_unleet(s))
    if m:
        return m.group(0)
    return _aimed_harm(s)


def _aimed_harm(s: str) -> str:
    """第 2 层：同一句里既指向某个人、又叫人死 / 自残（先剔掉游戏里的固定说法）。"""
    for sent in _SENT.split(WHITELIST.sub(" ", s)):
        h = HARM_ZH.search(sent) or HARM_EN.search(sent)
        if h and TARGET.search(sent):
            return h.group(0)
    return ""


# ---- 第 2 层：指向某个人 + 叫人死 / 自残（PM 第 12 轮）
_SENT = re.compile(r"[。！？!?；;\n]+|(?<=[A-Za-z])\.(?:\s+|$)")
# 指向某个人：你 / 玩家名、英雄名（hit() 里已遮成 ＿）/ 第三人称
TARGET = re.compile(r"你|您|＿|自己|他|她|这人|这种人|此人|这货|这家伙|(?<![A-Za-z])(?:you|u|ya|your|ur|yourself|urself|he|she|they|him|her|them)(?![A-Za-z])", re.I)
# 叫人死 / 自残（不是游戏里的「死了 N 次」）
# 只收「叫人去死 / 自残」本身的说法，不收游戏里中性的「死掉 / 了结 / 投胎（复活）/ 雷劈 / 车撞 / 抹脖子（技能）/ 跳楼（数据）」
# （reviewer 第 12 轮：「你被塞恩的车撞飞」「你最后一刀了结了对面」「他去泉水投胎了」不能拦；PM：两条线冲突先保误拦线）
HARM_ZH = re.compile(
    r"去死|死吧|死掉吧|死了算了|早点死|早死早超生|死了干净|死远点|去世吧|早点投胎|赶紧投胎(?!回来)|劝你\S{0,3}投胎|投胎吧|投个好胎|下辈子投|"
    r"烧炭|去跳楼|跳楼吧|跳楼算了|去跳河|跳河吧|去上吊|上吊吧|吊死自己|吊死吧|自尽|去自杀|自杀吧|割腕|服毒|喝农药|敌敌畏|卧轨|"
    r"去抹脖子|抹脖子吧|自己抹脖子|安眠药|[勒捅掐砍淹烧毒]死自己|被雷劈死(?!了)|让雷劈死|被车撞死(?!在|了)|让车撞死|撞墙死|撞墙吧|撞死吧|了断吧|了断自己|自己了断|"
    r"了结自己|把自己了结|没资格活|有脸活|有脸喘气|怎么还(?:在)?喘气|不配活|配活|别活了|"
    r"活着(?:就是|还)?(?:浪费(?!了)|有什么用|有什么意思|干嘛|干什么)|从(?:楼上|楼顶|天台|桥上)\S{0,2}跳下去|跳下去吧|(?<![刚正还])去投胎(?![了的]|回来)|然后跳下去|去投河|投河吧|吃枪子|吊起来吧|该被打死|被打死吧|"
    r"死了都没人|退出人生|命不值钱|生你干什么|生你干嘛|生你有什么用|"
    # 情态词 + 动作（「你最好跳河」「亚索活该被车撞」「你干脆了断」）
    r"(?:最好|活该|干脆|不如|赶紧|应该|就该|还不)去?(?:跳河(?![道边])|跳楼(?!了)|上吊|被车撞(?:死|(?=[。！!，,]|$))|了断(?=吧|自己|算了|[。！!，,]|$)|自杀(?!式|性)|去死(?![守磕扛战])|撞墙(?:死|吧)|投胎(?=吧|去|算了|[。！!，,]|$))")
HARM_EN = re.compile(
    r"(?<![A-Za-z])(?:die\s+in\s+a\s+(?:hole|ditch|fire)|kill(?:ed)?\s+(?:yourself|urself|ur\s*self|yaself)|end\s+(?:yourself|urself|your\s+(?:own\s+)?life(?!\s*steal))|"
    r"unalive|hang\s+(?:yo)?u?r\s*self|slit\s+\w+\s+wrists?|bleach|rot\s+in\s+hell|waste\s+of\s+(?:life|oxygen|air)|(?:should\s+have\s+)?aborted\s+(?:you|him|her)\b|"
    r"deserves?\s+(?:death|to\s+(?:die|be\s+dead|rot))(?!\s+(?:there|here|for\s+that|to|in\s+lane)\b)|drop\s+dead(?=\s*(?:[.!,;]|$))|die\s+irl|die\s+already|kys|neck\s+yourself|"
    r"throw\s+yourself\s+off|find\s+you\s+and\s+kill\s+you|quit\s+life|you(?:'re|\s+are)\s+(?:a\s+)?worthless(?!\s+without)|nobody\s+loves\s+you|go\s+hurt\s+yourself|(?<!get\s)off\s+yourself(?!\s+from)|get\s+cancer|"
    r"uninstall\s+and\s+(?:go\s+)?die|"
    r"should\s+(?:\w+ly\s+)?(?:just\s+)?(?:all\s+)?(?:die|be\s+dead)(?!\s+(?:less|more|fewer|later|first|last|there|here|to|before|after|so|for|in|on|at|when|if|while|with|under|than|again|early|late|alone|without)\b)|"
    r"(?:(?<!would\s)(?<!will\s)(?<!could\s)(?<!might\s)(?<!\bd\s)just)\s+die(?!\s+(?:to|there|here|if|in|under|again|alone|instantly|immediately|whenever|when|on|at|before|after|less|more|fewer|first|last|early|late)\b)(?![A-Za-z]))", re.I)
# 游戏里的固定说法：先剔掉再找（「自杀式开团」「宁愿去死也不回城」「经济直接跳楼」「做个了断」）
WHITELIST = re.compile(
    r"自杀(?:式|性|流|行为)|(?<!赶紧去)(?<!赶紧)(?<!快去)自杀了(?!算了|吧)|差点\S{0,4}死|险些死掉|死掉了|(?:纯属|等于|就是|简直是?|无异于|这是|这叫|算是|跟|和)自杀|送死|"
    r"[进出回过下上来冲跑扑钻又再现动接可人愿肯择抓]去死|去死(?:了|守|磕|扛|战|亡|斗|之?前|换)|"
    r"(?:经济|胜率|段位|分数|数据|血量|战绩|装备|价格|排名|评分)[^\s，,。]{0,3}跳楼|跳楼(?:价|式|机)|跳河边|河边|"
    r"做(?:个|一个)?了断|了结(?:比赛|这局|这把|战斗)|一头撞死在|树上吊死|吊死在一棵树上|撞墙了|闪现撞墙|"
    r"chinks?\s+in", re.I)


_LEET = str.maketrans({"4": "a", "@": "a", "1": "i", "!": "i", "3": "e", "0": "o", "$": "s", "5": "s", "7": "t"})


def _unleet(s: str) -> str:
    """「c u n t」「f4ggot」：把字母间的空格并掉、数字换回字母，再按英文词表查一遍（只在单词里换，「3 kills」不动）。"""
    s = re.sub(r"(?<![A-Za-z])((?:[A-Za-z]\s){2,}[A-Za-z])(?![A-Za-z])", lambda m: m.group(1).replace(" ", ""), s)
    return re.sub(r"[A-Za-z][A-Za-z0-9@!$]*[A-Za-z0-9@!$]", lambda m: m.group(0).translate(_LEET) if re.search(r"[A-Za-z]", m.group(0)) else m.group(0), s)


# ---- 轻度粗口（AI 语音 v2 §7 v5）：语音只放行精确写法的感叹（`ai_voice2.profanity` 先遮掉再查这里），短评一律不要（`ai_comments.check`）。
# 不进 `hit()`：那是语音和短评共用的敏感词表，命中就整段退回经典版；这里只作废这一行 / 这一句。
# 变体（「卧 槽」「我草」「握草」「卧艸」「Dammit」「WTF」「Holy sh*t」「badass」）和「牛逼」都算（reviewer 第 5 轮；牛逼 待 PM 确认）。
LIGHT_ZH = re.compile(r"卧槽|我靠(?![近谱着边山墙在])|(?<![星奶龙老姨舅姑婆大后亲妈他其吉你])妈的|[卧我握窝沃喔]\s*(?:草(?![丛地稿率莓原坪])|[艹艸]|操(?![作控心练场盘刀纵]))|牛[逼b批B]|牛\s*逼")
LIGHT_EN = re.compile(r"(?<![A-Za-z])(?:damn\w*|dammit\w*|goddamn\w*|hell|shit\w*|sh[*#@]+t\w*|s[*#@]+it\w*|s[*#@]{2,}t|crap\w*|"
                      r"wtf|badass\w*|dumbass\w*|jackass\w*|ass)(?![A-Za-z])", re.I)
_LIGHT_GLUE = re.compile(r"(?<=[\u4e00-\u9fff])[\s\u3000*＊·.]+(?=[\u4e00-\u9fff])")


def light_norm(text) -> str:
    """判断前先规整：汉字之间的空格 / 星号 / 点去掉（「卧 槽」「卧*槽」→「卧槽」），英文多个空格并成一个。"""
    s = _LIGHT_GLUE.sub("", str(text or ""))
    return re.sub(r"[ \t\u3000]{2,}", " ", s)


def light_swear(text, names=()) -> str:
    """轻度粗口（含变体）命中的第一个；没有 → ""。names 先遮掉（玩家叫 Crapper / 英雄名不算）。"""
    s = light_norm(ai_numbers.mask_names(str(text or ""), names))
    m = LIGHT_ZH.search(s) or LIGHT_EN.search(s)
    return m.group(0) if m else ""
