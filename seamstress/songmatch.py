"""PR D：判断网易云「正在放的歌」是不是我们要的那首（标题匹配）。

规则（宁可读不出，绝不误判）：
- 统一写法：NFKC（全半角）→ casefold → 繁体转简体 → 统一括号 → 去掉空白和标点；
- split_version 把歌名拆成「主名」和「版本标签」（Live / 伴奏 / Inst / feat. / Remix / 翻唱 / 纯音乐）；
- same_song 只有同时满足这几条才返回 True：主名相同；版本标签相同；两边都有歌手时，歌手有交集；两边都有时长时，相差 ≤ 3 秒。
  明确对不上返回 False；同一场景里有同名歌、又缺歌手（分不出是哪首）返回 None；要的那首既没有歌手也没有时长返回 None；
  主名只差标点 / 符号（「Lemon!」/「Lemon?」）返回 None；# + ♯ ♭ 留在主名里比（「C#」≠「C」）；
- 窗口标题（「歌名 - 歌手」）按「 - 」试所有切分位置：有一种切法是 True 就 True，全部 False 才 False，其余 None。

调用方（audio）只把 True 当确认；False 和 None 都算「没读到」。

繁转简不加依赖：Windows 用系统的 LCMapStringEx（LCMAP_SIMPLIFIED_CHINESE），其他平台 / CI 用下面的常用字小表。
表里没有的字原样留着：两边写法不同时只会变成「对不上 / 没读到」，不会误判成同一首。
"""
from __future__ import annotations

import re
import sys
import unicodedata

DUR_TOL = 3.0

# 常用繁体字 → 简体（歌名、歌手名里常见的字；成对排列：繁简繁简…）
_T2S_PAIRS = (
    "愛爱們们個个來来時时說说會会這这為为國国長长開开樂乐東东車车風风無无見见夢梦聽听號号與与記记憶忆戀恋讓让"
    "對对還还後后從从麼么裡里裏里邊边過过遠远雲云飛飞歲岁傷伤淚泪憂忧願愿鳥鸟魚鱼龍龙門门問问間间聞闻關关陽阳"
    "陰阴隊队際际雙双雖虽離离難难電电靈灵頭头題题顏颜顧顾飄飘館馆馬马驚惊體体髮发鬥斗鬧闹鳳凤鳴鸣麗丽黃黄點点"
    "齊齐萬万專专業业絲丝兩两嚴严舉举義义烏乌喬乔習习鄉乡書书買买亂乱爭争於于雲云亞亚產产親亲億亿僅仅倉仓儀仪"
    "價价眾众優优夥伙傘伞偉伟傳传倫伦偽伪餘余俠侠侶侣側侧債债傾倾僕仆兒儿黨党蘭兰興兴養养獸兽內内岡冈冊册寫写"
    "軍军農农衝冲決决況况凍冻淨净涼凉減减幾几憑凭凱凯擊击劃划劉刘則则剛刚創创別别劍剑劇剧勸劝辦办務务動动勵励"
    "勁劲勞劳勢势勝胜區区醫医華华協协單单賣卖衛卫卻却廳厅歷历厲厉壓压縣县參参發发變变葉叶嘆叹嚇吓嗎吗啟启吳吴"
    "員员響响嗚呜喚唤團团園园圍围圖图圓圆聖圣場场壞坏塊块堅坚墜坠墳坟牆墙聲声殼壳處处備备復复夠够夾夹奪夺奮奋"
    "獎奖婦妇媽妈嬌娇孫孙學学寶宝實实寵宠審审憲宪宮宫寬宽賓宾寢寝尋寻導导將将爾尔塵尘嘗尝層层屬属豈岂嶺岭島岛"
    "峽峡幣币帥帅師师帳帐帶带幫帮幹干並并廣广莊庄慶庆庫库應应廟庙廢废異异棄弃張张彌弥彎弯彈弹強强歸归當当錄录"
    "徹彻徑径懷怀態态憐怜總总懇恳惡恶悶闷惱恼悅悦懸悬懼惧慘惨慣惯慮虑戲戏戰战戶户撲扑執执擴扩掃扫揚扬擾扰撫抚"
    "拋抛搶抢護护報报擔担擁拥擇择掛挂擋挡撥拨擠挤揮挥損损換换搖摇攜携據据擺摆攝摄數数斬斩斷断曠旷晝昼顯显晉晋"
    "曬晒曉晓暈晕暫暂曆历朧胧術术樸朴機机殺杀雜杂權权條条楊杨極极構构槍枪楓枫櫃柜檸柠標标欄栏樹树樣样橋桥檢检"
    "歡欢歐欧殘残殤殇毀毁氣气漢汉湯汤溝沟沒没淪沦滄沧潑泼澤泽潔洁灑洒濁浊測测濟济渾浑濃浓濤涛潤润澀涩漲涨漁渔"
    "溫温灣湾濕湿潰溃滿满濾滤濫滥瀾澜灘滩瀟潇燈灯災灾燦灿煉炼爐炉煙烟煩烦燒烧熱热營营爺爷牽牵犧牺狀状獨独獅狮"
    "獄狱貓猫獵猎獻献現现環环瑪玛瓏珑瑣琐畫画暢畅療疗瘋疯癢痒皺皱盞盏鹽盐監监蓋盖盤盘睜睁矯矫礎础確确碼码礙碍"
    "禮礼禍祸種种稱称穩稳窮穷竊窃競竞筆笔築筑節节範范簡简籃篮類类糧粮糾纠紅红紀纪約约級级紡纺紋纹納纳紐纽純纯"
    "紗纱紙纸線线練练組组細细終终絕绝統统經经綠绿維维綿绵網网緊紧緒绪續续繼继縱纵縮缩織织繞绕繪绘給给絡络結结"
    "編编緣缘縫缝罷罢羅罗翹翘聯联聰聪職职肅肃腸肠膚肤腦脑臉脸膽胆艦舰艱艰藝艺蘇苏蘋苹莖茎葦苇蒼苍蓮莲蔭荫薦荐"
    "薩萨藍蓝藥药蘿萝蟲虫蝦虾螢萤蠟蜡蠻蛮補补裝装製制複复褲裤襯衬覺觉視视覽览觀观規规覓觅計计訂订認认討讨訓训"
    "議议許许論论設设訪访證证評评識识詞词詩诗試试話话誠诚誰谁調调談谈請请諾诺謀谋謝谢謠谣謎谜講讲謊谎譜谱讀读"
    "讚赞豐丰豬猪貝贝負负財财貢贡貧贫貨货販贩責责貴贵費费貼贴賀贺資资賊贼賞赏賭赌賢贤賴赖購购贈赠贏赢趕赶趙赵"
    "躍跃跡迹蹤踪軌轨軟软轉转輕轻載载輪轮輩辈輝辉輸输辭辞進进運运違违達达遲迟遙遥適适選选遺遗邁迈郵邮鄧邓鄭郑"
    "醜丑釋释鐘钟鍾钟針针釣钓鈴铃銀银銷销鋒锋鋼钢錢钱錦锦錯错鍵键鏡镜鐵铁鑰钥閃闪閉闭閒闲閣阁閱阅闊阔闖闯陣阵"
    "階阶陸陆險险隨随隱隐隻只雞鸡霧雾靂雳靜静韓韩韻韵頁页頂顶項项順顺須须預预領领頻频顆颗額额颱台飯饭飲饮餅饼"
    "餓饿饑饥騎骑騰腾驕骄驗验鬆松魯鲁鮮鲜鯨鲸鴻鸿鵝鹅鶴鹤鷹鹰麥麦龜龟臺台誌志嘩哗歎叹譯译鏈链羣群牀床綫线衆众"
    "祕秘戀恋淺浅燼烬緋绯黴霉蘊蕴瀰弥嶼屿嬰婴憫悯懶懒囉啰嘍喽"
)
T2S = {_T2S_PAIRS[i]: _T2S_PAIRS[i + 1] for i in range(0, len(_T2S_PAIRS) - 1, 2)}

_OPEN = "([{（［｛【〔〖「『《〈"
_CLOSE = ")]}）］｝】〕〗」』》〉"
_BRACKETS = str.maketrans({**{c: "(" for c in _OPEN}, **{c: ")" for c in _CLOSE}})

# 版本标签：关键字（统一写法之后，不含空白）→ 标签
_VERSION_WORDS = (
    ("live", "live"), ("现场", "live"), ("演唱会", "live"),
    ("伴奏", "inst"), ("instrumental", "inst"), ("inst", "inst"), ("karaoke", "inst"), ("offvocal", "inst"),
    ("feat", "feat"), ("ft.", "feat"), ("featuring", "feat"),
    ("remix", "remix"), ("mix", "remix"),
    ("翻唱", "cover"), ("cover", "cover"),
    ("纯音乐", "pure"),
)


def _lcmap_t2s(s: str) -> str | None:
    """Windows：系统自带的繁转简。失败返回 None（调用方用小表）。"""
    try:
        import ctypes
        k = ctypes.windll.kernel32
        LCMAP_SIMPLIFIED_CHINESE = 0x02000000
        n = len(s)
        buf = ctypes.create_unicode_buffer(n + 1)
        r = k.LCMapStringEx("zh-CN", LCMAP_SIMPLIFIED_CHINESE, s, n, buf, n + 1, None, None, 0)
        return buf.value if r > 0 else None
    except Exception:
        return None


def to_simplified(s: str) -> str:
    if not s:
        return s
    if sys.platform == "win32" and any(ord(c) > 0x2E7F for c in s):
        r = _lcmap_t2s(s)
        if r is not None and len(r) == len(s):
            return r
    return "".join(T2S.get(c, c) for c in s)


def _prep(s: str) -> str:
    """NFKC → casefold → 繁转简 → 统一括号（还留着空白和标点，拆版本标签要用）。"""
    s = unicodedata.normalize("NFKC", s or "").casefold()
    return to_simplified(s).translate(_BRACKETS)


# 复审 9：有意义的符号留在主名里（「C#」≠「C」、「C++」≠「C」）
_KEEP = "#+♯♭"
# 排版用的标点（括号、引号、连字符、句读、斜杠……）：两边写法常常不一样，比较时不看
_IGNORE = set("()[]{}<>'\"‘’“”‚„«»‹›-‐‑‒–—―_.,，。、·・•/\\:：;；~～…|｜")


def _strip(s: str) -> str:
    """去掉空白和标点 / 符号：只留字母、数字（中文算字母）和有意义的符号（# + ♯ ♭）。"""
    return "".join(c for c in s if unicodedata.category(c)[0] in "LNM" or c in _KEEP)


def _marks(s: str) -> str:
    """主名里除了排版用的以外的标点 / 符号（如 ! ? & * @），排好序：两边不一样时分不出是不是同一首（「Lemon!」/「Lemon?」）。"""
    return "".join(sorted(c for c in s if unicodedata.category(c)[0] in "PS" and c not in _IGNORE and c not in _KEEP))


def norm(s: str) -> str:
    return _strip(_prep(s))


def _tags_in(seg: str) -> set[str]:
    flat = re.sub(r"\s+", "", seg)
    out = set()
    for w, tag in _VERSION_WORDS:
        if w == "mix" and "remix" in flat:
            continue
        if re.search(r"[a-z]", w):
            # 英文关键字按词匹配（"inst" 不能命中 "instant"；"live" 不能命中 "alive"）
            if re.search(r"(?<![a-z])" + re.escape(w.rstrip(".")) + r"(?![a-z])", seg):
                out.add(tag)
        elif w in flat:
            out.add(tag)
    return out


def split_version(title: str) -> tuple[str, frozenset]:
    """歌名 → (主名（统一写法）, 版本标签)。括号里含版本关键字的那一段、以及 "feat. / ft." 之后的部分不算主名。
    括号里别的内容（如「(电影《X》主题曲)」）留在主名里：两边写法不同只会对不上，不会误判。"""
    s = _prep(title)
    tags: set[str] = set()
    main = s

    def _drop(m):
        inner = m.group(1)
        t = _tags_in(inner)
        if t:
            tags.update(t)
            return " "
        return m.group(0)
    main = re.sub(r"\(([^()]*)\)", _drop, main)
    m = re.search(r"(?<![a-z])(feat\.?|ft\.|featuring)(?![a-z])", main)
    if m:
        # 复审 9：feat. 后面的「- Remix」「Live」这类版本后缀也要算上（先看后缀再切掉 feat. 之后的部分）
        tags.add("feat")
        tags.update(_tags_in(main[m.end():]))
        main = main[:m.start()]
    # 「歌名 - Live」「歌名 - 伴奏」这类后缀
    parts = re.split(r"\s+-\s+", main)
    while len(parts) > 1:
        t = _tags_in(parts[-1])
        if not t:
            break
        tags.update(t)
        parts.pop()
    main = " - ".join(parts)
    return _strip(main), frozenset(tags)


def _main_marks(title: str) -> str:
    """split_version 的主名部分里的符号（_marks）。"""
    s = _prep(title)
    s = re.sub(r"\(([^()]*)\)", lambda m: " " if _tags_in(m.group(1)) else m.group(0), s)
    m = re.search(r"(?<![a-z])(feat\.?|ft\.|featuring)(?![a-z])", s)
    if m:
        s = s[:m.start()]
    return _marks(s)


_ARTIST_SPLIT = re.compile(r"\s*(?:/|,|，|、|&|;|；|\bfeat\.?\b|\bft\.|\bx\b|×)\s*")


def artists(s: str) -> set[str]:
    out = set()
    for a in _ARTIST_SPLIT.split(_prep(s)):
        a = _strip(a)
        if a:
            out.add(a)
    return out


def same_song(title: str, artist: str | None, dur: float | None,
              want_title: str, want_artist: str | None = None, want_dur: float | None = None,
              ambiguous: bool = False) -> bool | None:
    """读到的 (title, artist, dur) 是不是要的那首。True = 确认；False = 明确不是；None = 分不出。
    ambiguous：同一场景里还有同名（主名 + 版本都一样）的歌 —— 这时缺了歌手就分不出是哪首。"""
    if not title or not want_title:
        return None
    m1, t1 = split_version(title)
    m2, t2 = split_version(want_title)
    if not m1 or not m2:
        return None
    if m1 != m2 or t1 != t2:
        return False
    if _main_marks(title) != _main_marks(want_title):
        return None                         # 复审 9：只差标点 / 符号（「Lemon!」/「Lemon?」）：分不出，不确认
    a1, a2 = artists(artist or ""), artists(want_artist or "")
    if a1 and a2 and not (a1 & a2):
        return False
    try:
        d1, d2 = float(dur or 0), float(want_dur or 0)
    except (TypeError, ValueError):
        d1 = d2 = 0.0
    if d1 > 0 and d2 > 0 and abs(d1 - d2) > DUR_TOL:
        return False
    if ambiguous and not (a1 and a2):
        return None
    if not a2 and d2 <= 0:
        return None                         # 复审 9：要的那首不知道歌手也不知道时长（预设歌刚加进来）：只凭歌名不确认
    return True


def window_title_match(window_title: str, want_title: str, want_artist: str | None = None,
                       want_dur: float | None = None, ambiguous: bool = False) -> bool | None:
    """网易云窗口标题「歌名 - 歌手」：歌名、歌手里自己也可能带「 - 」，按「 - 」试所有切分位置。
    有一种切法 True → True；全部 False → False；其余 None。没有「 - 」时整个当歌名（没有歌手）。"""
    if not window_title or not want_title:
        return None
    pieces = window_title.split(" - ")
    results = []
    if len(pieces) == 1:
        results.append(same_song(window_title, None, None, want_title, want_artist, want_dur, ambiguous))
    for i in range(1, len(pieces)):
        t, a = " - ".join(pieces[:i]), " - ".join(pieces[i:])
        results.append(same_song(t, a, None, want_title, want_artist, want_dur, ambiguous))
    if True in results:
        return True
    if results and all(r is False for r in results):
        return False
    return None
