"""AI 文案里和这局数据明摆着矛盾的说法（离线规则，不用 DeepSeek，没配 key 也拦）。

George 12-24：机器人念过一次「这把我方都没有英雄」——这种一听就错的话不能再出现。语义判定（`ai_judge`）只管
伤人 / 攻击，管不了事实；数字核对（`ai_numbers`）只管击杀 / 死亡 / 助攻。这里补上三类：

- no_champ：说我们这边没有英雄 / 一个英雄都没有（每个上场的人都有英雄，这句话不可能对）；
- unknown：把「未知 / unknown」当英雄念出来（输入里没读到英雄名时漏进来的占位字）；
- result：整局的输赢说反（输了说赢了、赢了说输了）。斗魂竞技场按名次算，不查输赢。
- foreign_champ：提到了这局双方阵容以外的英雄（George 12-30：云端语音说了提莫，那局没有提莫）。规则在 `ai_champs`。

只认明确的说法，宁可漏也不误杀：
- 「没有英雄能挡住他」「对面没有英雄扛得住」是正常解说，不拦：没有英雄那句要以我们这边起头、而且说完就收句；
- 输赢只认整局：主语是这局 / 这把 / 比赛 / 我们，说完就收句或者接着「这局 / 比赛」；「赢了团战」「输了对线」不算；
- 前面是「差点 / 险些 / 要是 / 如果 / 没 / 不」这类（「差点就输了」「要是这把赢了」）不算。
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

TEXT_REASONS = ("no_champ", "unknown", "result")      # 只看句子本身就能判的（回归集 tests/ai_facts_cases.json 每类各 ≥ 15 条）
REASONS = TEXT_REASONS + ("foreign_champ",)            # 外来英雄要看阵容，用例在 tests/test_ai_champs.py


@dataclass(frozen=True)
class Game:
    """检查要用的这局事实。win = None → 不查输赢（斗魂、测试接通那一句）。
    names = 这局所有人的名字（小写）：有人就叫 Unknown / 未知 → 不查 unknown 那一类（念他的名字不算漏占位字）。"""
    win: bool | None = None
    names: frozenset = field(default_factory=frozenset)
    champs: frozenset = field(default_factory=frozenset)   # 这局能提的英雄（代号，`ai_champs.lineup`）；空 = 不查外来英雄

    @property
    def unknown_named(self) -> bool:
        return any("未知" in n or "unknown" in n for n in self.names)


def of(rep, profile: str = "") -> Game:
    """战报 → Game。profile = sr / aram / arena；斗魂（arena）按名次，不查输赢。"""
    if rep is None:
        return Game()
    names = frozenset(norm(str(getattr(p, "name", "") or "")).lower() for p in (getattr(rep, "players", None) or ()))
    from . import ai_champs
    champs = ai_champs.lineup(rep)
    if profile == "arena" or str(getattr(rep, "mode", "") or "") == "CHERRY":
        return Game(win=None, names=names, champs=champs)
    w = getattr(rep, "win", None)
    return Game(win=None if w is None else bool(w), names=names, champs=champs)


# 繁体（规则里用到的那几个字）→ 简体；全角 → 半角（NFKC）；零宽字符去掉
_TRAD = str.maketrans("沒們場贏輸勝敗隊對這個無選參戰結終屬於邊陣營遊戲麼裡臺為給擊殺頭雙點險敵團龍後線節經濟視雖紅藍說誰鋒開幾萬還別會嗎過讓來時鍵發機",
                      "没们场赢输胜败队对这个无选参战结终属于边阵营游戏么里台为给击杀头双点险敌团龙后线节经济视虽红蓝说谁锋开几万还别会吗过让来时键发机")   # 拦的字和放行的字（差點、敵方、小龍團、最後……）都要映射


def norm(text: str) -> str:
    s = unicodedata.normalize("NFKC", str(text or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Cf")
    return s.translate(_TRAD)


# ---------------------------------------------------------------- 中文
_END_ZH = r"(?=[。！？!?，,…；;、~～—\s]|$)"
_OURS_ZH = r"(?:我方|我们|咱们|己方|我们队|咱们队|我们这队|我们这边|我们这一队|咱这边|我们这帮人|队里|全队|整队)"
_WHEN_ZH = r"(?:这把|这局|本局|这一局|这场|今天)?"
_OURS2_ZH = r"(?:我方|我们|咱们|咱队|我队|本队|己方|我们队|咱们队|我们这队|我们这边|我们这一队|咱这边|队里|全队|整队|队伍|阵容|这边|五个位置|五个人)"
_PICK_ZH = r"(?:任何|一个|半个|选择|选|拿|带|玩|上|用|了|在)*"
# 「没有英雄」后面只许跟「上场 / 可用 / 出战……」再收句：「没有英雄带控制」「没有英雄能挡住他」是说阵容缺什么，不拦
_CAN_ZH = r"(?=(?:可用|可玩|可选|上场|出战|参战|进游戏|进场|在场|在玩)?(?:啊|呀|了|呢|吧|嘛)?(?:[。！？!?，,…；;~～—\s]|$))"
_NO_CHAMP_ZH = (
    # 我方都没有英雄 / 本局我方没有任何英雄上场 / 我方五个位置全都没有选择英雄 / 我方阵容：无英雄
    re.compile(_OURS2_ZH + r"[^。！？!?，,]{0,10}?(?:没有|没|无|零|并没有|并无)" + _PICK_ZH + r"英雄" + _CAN_ZH),
    # 我们这局一个英雄都没有 / 我们一个英雄也没带进游戏
    re.compile(_OURS2_ZH + r"[^。！？!?，,]{0,10}?(?:一个|半个)英雄(?:都|也)(?:没|不)"),
    # 我们这边的英雄全是空的
    re.compile(_OURS2_ZH + r"[^。！？!?，,]{0,6}?英雄(?:都|全|全都)?(?:是空的|空着|空缺|没选|不存在)" + _END_ZH),
    # 我们队一个人都没玩英雄 / 我们这边没人选英雄
    re.compile(_OURS2_ZH + r"[^。！？!?，,]{0,10}?(?:没人|没有人|一个人都没|一个人也没|谁都没|谁也没)(?:选|玩|拿|带|用|上)(?:了)?英雄"),
    # 我方英雄数量为零 / 零英雄出战
    re.compile(r"英雄(?:数量|数|个数)?(?:为|是|等于)?(?:零|0)(?:个)?" + _END_ZH + r"|零个?英雄(?!阵亡|死亡|伤亡|被|倒|死|掉|损失)"),
    re.compile(_OURS2_ZH + r"[^。！？!?，,]{0,10}?一个(?:玩|选|拿|用|带)(?:了)?英雄的(?:人)?(?:都|也)(?:没有|没)"),
    re.compile(r"(?:没有|零个|一个都没有)英雄的(?:我方|我们|一队|队伍)"),
    re.compile(r"(?:我方|我们|咱们|我们这边)(?:的)?阵容(?:是)?(?:空空如也|空的|是空的|一片空白)" + _END_ZH),
    re.compile(_OURS_ZH + _WHEN_ZH + r"(?:都|全|全都)?(?:一个人都没有|一个人也没有|没有人上场|没人上场|空无一人)" + _END_ZH),
)
_UNKNOWN_ZH = (
    # 输入里已经不写「英雄：未知」；台词里把「未知」当人名用（后面接动作 / 他的大招，前面是位置 / 给到 / 为）= 占位字漏进来。
    # 「局势未知」「风险是未知的」「未知的阵容」这种形容词用法不算
    re.compile(r"未知(?:的)?英雄|英雄(?:是|叫|为)?[：:]?未知|玩(?:的)?(?:是)?未知|(?:用|拿|选)(?:了|的)未知"),
    re.compile(r"未知的(?:大招|技能|发挥|操作|伤害|输出|表现|走位|开团|支援|人头|战绩|击杀|助攻|一血|五杀|四杀|三杀|双杀|KDA|双人组|组合|配合)"),
    re.compile(r"(?<![是势况险置果途负向满属仍还切片个种些对很太全点然都])未知(?=在|也|和|跟|一个|拿|收|扛|保|配|打|前期|后期|！|!|这|carry|上|开|被|又|还|就|直接|全场|带|居然|真|太|连|，?一波|今天|简直|闪现|抢|顶|秀|，?他|，?[一二三四五六七八九十零\d]+杀)"),
    re.compile(r"(?:给到|给|感谢|别怪|怪|鼓掌|为|我们的|我方的|咱们的|上单|中单|中路|下路|打野|辅助|位的|上路|ADC|射手|选手[：:]|最佳[：:])未知"
               r"(?!的(?:阵容|召唤师|领域|区域|变数|因素|风险|视野|地方|方向|结局|结果|未来|情况|局面|位置|动向|状态|危险|东西|敌人|眼位|草丛|威胁|打野|对手|信息|路线|节奏))"),
    re.compile(r"不知道(?:玩|用|选|拿)(?:的|了)?(?:是)?(?:什么|啥|哪个)英雄"),
)
_GAME_ZH = r"(?:这局|这把|本局|这一局|这场|比赛|游戏|这一把)"
_SUBJ_ZH = r"(?:" + _GAME_ZH + r"|我们|咱们|我方|我们队|咱们队)"
_AFTER_ZH = r"(?:不怪|怪|也|但|可|可惜|没关系|别灰心|大家|辛苦|功劳)"     # 「这局输了不怪你」「这把赢了大家辛苦」：说完输赢紧接着评论
_ADV_ZH = r"(?:最后|最终|还是|总算|终于|轻松|成功|稳稳|又|就这么|直接|硬是|也|翻盘|逆风|顺风|惨|又一次)?"
_WIN_ZH = (
    re.compile(_SUBJ_ZH + _ADV_ZH + r"(?:赢麻了|赢了|赢啦|获胜了?|取胜了?|胜利了|赢下来了)" + r"(?=[。！？!?，,…；;~～\s]|$|" + _GAME_ZH + r"|" + _AFTER_ZH + r")"),
    re.compile(r"(?:赢下|拿下|赢)(?:了)?" + _GAME_ZH + r"(?!的(?:前|中|后)|里|中)"),
    re.compile(r"(?:拿下|收获|取得)(?:了)?(?:这局的|本局的|这把的)?胜利"),
)
_LOSS_ZH = (
    re.compile(_SUBJ_ZH + _ADV_ZH + r"(?:输麻了|输了|输啦|败了|落败了?|失败了|输掉了?|被推了)" + r"(?=[。！？!?，,…；;~～\s]|$|" + _GAME_ZH + r"|" + _AFTER_ZH + r")"),
    re.compile(r"输(?:掉了|掉|了)" + _GAME_ZH + r"(?!的(?:前|中|后)|里|中)"),
    re.compile(r"(?:吞下|吃了|迎来)(?:了)?(?:这局的|本局的|这把的|一场)?(?:败仗|失败|败局)"),
)
_WIN_ZH = _WIN_ZH + (
    re.compile(_SUBJ_ZH + _ADV_ZH + r"赢得(?:很|太|真|挺|好|这么|那么|有点|相当)?(?:漂亮|轻松|舒服|干脆|艰难|精彩|爽|没悬念|毫无悬念|不容易)"),
    re.compile(r"(?:取得|拿到|赢得|迎来)(?:了)?(?:最终|最后)?(?:的)?胜利|胜利(?:属于|是)我们|属于我们的胜利|以胜利(?:告终|收场)"),
    re.compile(r"(?:最后|最终)(?:还是|也|总算|终于)?(?:赢了|赢下来了|拿下了)" + r"(?=[。！？!?，,…；;~～\s]|$)"),
)
_LOSS_ZH = _LOSS_ZH + (
    re.compile(r"(?:^|[。！？!?，,])\s*(?:输了|败了|输啦)[！!。]"),
    re.compile(_SUBJ_ZH + _ADV_ZH + r"输得(?:很|太|真|挺|好|这么|那么|有点|相当)?(?:惨|难看|憋屈|窝囊|冤|不冤|彻底|干脆|没脾气)"),
    re.compile(r"(?:可惜|遗憾的是|很遗憾|遗憾)(?:还是|最后|最终)?(?:输了|输掉了|败了)(?=[。！？!?，,…；;~～\s]|$)"),
    re.compile(r"以失败(?:告终|收场)|(?:最后|最终)(?:还是|也|就这么)?(?:输了|败了|输掉了|落败)(?=[。！？!?，,…；;~～\s]|$)"),
    re.compile(r"被(?:对面|对手|敌方)?推平了|被(?:对面|对手|敌方)?(?:推掉|拆掉)了?(?:水晶|基地|老家)"),
)
_WIN_ZH = _WIN_ZH + (
    re.compile(r"(?:^|[。！？!?，,])\s*(?:胜利|赢了|赢啦|拿下)[！!。]"),
    re.compile(r"(?:轻松|漂亮|完美|成功|顺利)(?:地)?(?:拿下|取得|收获)(?:了)?(?:这场|这局|本局|最终的?)?胜利"),
)
_LOSS_ZH = _LOSS_ZH + (
    re.compile(r"(?:遗憾|惜|又|再次|最终|最后|这把|这局|本局|我们|一场)(?:地)?(?:落败|败北|失利|告负)|(?:又是|又一场|一场)(?:失利|败仗|惨败)"),
)
# PM 初审（12-28）补的：分句开头直说输赢、没能赢下来、虽败犹荣、稳稳拿下
_P_ZH = r"(?:^|[。！？!?，,；;])\s*"
_TAILC_ZH = r"(?=[。！？!?，,…；;~～\s]|$|也|就|别|不|没|但|可|啦|咯|喽)"
_LOSS_ZH = _LOSS_ZH + (
    re.compile(_P_ZH + r"(?:输了|败了|输啦|输掉了)" + _TAILC_ZH),
    re.compile(r"没(?:能|有)?(?:赢下来|赢下|拿下)(?:了)?" + _GAME_ZH + r"?(?=[。！？!?，,…；;~～\s]|$)"),
    re.compile(r"虽败犹荣|败也光荣|输也输得(?:光荣|值)"),
)
_WIN_ZH = _WIN_ZH + (
    re.compile(_P_ZH + r"(?:稳稳|轻松|顺利|成功)?(?:地)?(?:赢了|赢啦|拿下了?)" + _TAILC_ZH),
    re.compile(_SUBJ_ZH + _ADV_ZH + r"(?:拿下了|拿下啦)" + r"(?=[。！？!?，,…；;~～\s]|$|" + _AFTER_ZH + r")"),
    re.compile(r"(?:稳稳|轻松|顺利)(?:地)?拿下(?=[。！？!?，,…；;~～\s]|$)"),
)
_ENEMY_ZH = re.compile(r"对面|敌方|对手|他们|敌人|对方|人家|红色方|蓝色方|红方|蓝方")
_HERE_ZH = re.compile(r"我们|我方|咱们|己方")
_OWN_ZH = re.compile(r"我们|我方|咱们|己方|这局|这把|本局|这一局|这场|这一把")   # 小句里自己写了主语：不再往前找对面
_FIGHT_ZH = re.compile(r"团|波|龙|先锋|塔|线|前期|中期|开局|节奏|经济|视野|野区|单杀|对拼|小规模")
_HEDGE_ZH = re.compile(r"(?:差点|差一点|险些|几乎|要是|如果|假如|万一|本来|本该|以为|就差|想(?!不到|到)|能不能|会不会|没(?!想到)|不(?![过管得到出愧说])|别|怕|快要|差不多)[^。！？!?，,]{0,4}$")


# 宾语位置的一方不是主语：「我们打爆了对面」「推平了我们」「被对面」「We crushed the enemy」「beaten by them」
# 转述：前面有个说话的人（他 / 队友 / 解说 / 对面……说 / 喊 / 觉得）。「说实话」「不得不说」「讲真」「我觉得」是自己下断言，照拦
_SPEAKER_ZH = re.compile(r"(?:他|她|它|队友|解说|主播|观众|弹幕|大家|别人|有人|路人|网友|对面|敌方|对手|他们|她们|对方|人家|辅助|打野|上单|中单|射手)"
                         r"(?:们)?(?:都|也|一直|还|就|老|总|在公屏|在聊天框|公屏)?[^，,。！？!?]{0,4}?"
                         r"(?:(?:说|讲|觉得|认为|以为|嘲笑|打字|公屏打|在公屏打|刷屏|叫嚣|嘴硬|吹嘘|吹牛|发消息|发弹幕|发问号)[^，,。！？!?]{0,4}|(?:喊|嘲讽|刷|吹)(?:着|说|道)?(?:我们|咱们|我方|这把|这局|这盘|这一把|今天){0,2})$"
                         r"|(?:嘲笑|调侃|笑话|阴阳)[^，,。！？!?]{0,4}$|嘲讽(?:着|说|道)?(?:我们|咱们|我方|这把|这局|这盘|这一把|今天){0,2}$")
_OBJ_ZH = re.compile(r"(?:被|把|和|跟|对|爆|压|赢|打|杀|推|平|穿|育|虐|教|碾压|输给|击败|干掉|带走|拖垮|(?<![不经超有为除到])(?:了|过))$")
# 「让对面赢了」「给对面」：对面是赢的那一方，不算宾语；「不过我们」「经过我们」「有了我们」里的过 / 了不是谓语
_OBJ_EN = re.compile(r"(?:\b\w+ed|\bbeat|\bby|\bwith|\bagainst|\bover|\bthan|\bvs\.?|\bpast|\bthrough|\bfought|\boutplayed|\bcrushed|"
                     r"\bsmashed|\bstomped|\bgave|\bto|\bfor|\bat|\bof)\s+$", re.I)


def _side(text: str, enemy, own, obj, which: str) -> str:
    """这段话里不在宾语位置、最后（which="last"）/ 最先提到的是哪一方 → "enemy" / "own" / ""。
    「对面中单很猛，最后还是赢了」= 对面；「我们打爆了对面，赢了这局」= 我们（对面在动词后面，是宾语）；
    「对面很猛，不过我们最后还是赢了」= 我们。"""
    hits = [(m.start(), "enemy") for m in enemy.finditer(text)
            if not obj.search(text[:m.start()]) and not re.match(r"(?:的)?(?:上单|打野|中单|中路|下路|上路|辅助|射手|ADC|AD|野辅|双人组|C位|核心)?被", text[m.end():])]
    # 「对面（打野）被我们打崩了」：对面不是动手的一方
    hits += [(m.start(), "own") for m in own.finditer(text) if not obj.search(text[:m.start()])
             and not re.search("(?:" + enemy.pattern + r")(?:的)?\s*$", text[:m.start()], enemy.flags)]      # 「对面这把」的这把是对面的
    if not hits:
        return ""
    hits.sort()
    return hits[0][1] if which == "first" else hits[-1][1]


def _zh(text: str, g: Game) -> str:
    for rx in _NO_CHAMP_ZH:
        if rx.search(text):
            return "no_champ"
    for rx in () if g.unknown_named else _UNKNOWN_ZH:
        if rx.search(text):
            return "unknown"
    if g.win is not None:
        for rx in (_LOSS_ZH if g.win else _WIN_ZH):
            for m in rx.finditer(text):
                st = m.start() + (1 if text[m.start():m.start() + 1] in "。！？!?，," else 0)
                head = re.split(r"[。！？!?，,；;…]", text[:st])[-1]     # 同一小句里前面的话
                sent = re.split(r"[。！？!?]", text[:st])[-1]           # 这一整句前面的话
                end = re.search(r"[。！？!?]", text[m.end():])
                here = _HERE_ZH.match(text, st)                                         # 这一处就以我们起头：「对面很强但我们赢了」
                if not here and _OWN_ZH.match(text, st) and _side(head, _ENEMY_ZH, _OWN_ZH, _OBJ_ZH, "last") != "enemy":
                    here = True                                                         # 「不过这局还是赢了」算我们；「敌人这局赢了」不算
                own = here or _side(head, _ENEMY_ZH, _OWN_ZH, _OBJ_ZH, "last") == "own"
                after = re.split(r"[。！？!?，,；;…]", text[m.end():])[0]
                if (_HEDGE_ZH.search(text[max(0, st - 6):st]) or _SPEAKER_ZH.search(sent) or _FIGHT_ZH.search(head) or (not here and _side(head, _ENEMY_ZH, _OWN_ZH, _OBJ_ZH, "last") == "enemy")
                        or re.match(r"的(?:是|人是)?" , after) and _ENEMY_ZH.search(after)
                        or (not own and _side(sent, _ENEMY_ZH, _OWN_ZH, _OBJ_ZH, "last") == "enemy")
                        or (end and end.group(0) in "？?") or re.search(r"(?:谁说|谁讲|难道)[^，,]*$", head)):
                    continue                    # 「差点就输了」「小龙团我们赢了」「对面中单很猛，最后还是赢了」「谁说这局我们输了？」不算
                return "result"
    return ""


# ---------------------------------------------------------------- 英文
_I = re.IGNORECASE
_OURS_EN = r"(?:we|us|our\s+(?:team|side|squad|five|lineup|comp)|my\s+team|this\s+team)"
_NONE_EN = r"(?:no|zero|not\s+a\s+single|not\s+one|not\s+any)"
_CHAMP_EN = r"(?:champions?|champs?|heroes?|picks?)"
# 「no champions」后面只许收句 / this game / at all / and：「no champions with hard CC」「no champs for the late game」是说阵容缺什么，不拦
_END_CHAMP_EN = r"(?=\s*(?:[.!?,;:]|$|this\s+(?:game|match|time)|at\s+all|whatsoever|on\s+(?:our|the)\s+(?:team|side|board|rift|map)|in\s+(?:the|our)\s+(?:lineup|draft|game)|in\s+(?:this|that)\s+(?:game|match)|and\b|today))"
_NO_CHAMP_EN = (
    re.compile(r"\b" + _OURS_EN + r"\s+(?:had|have|has|got|fielded|picked|brought|played|ran|were\s+running)\s+" + _NONE_EN + r"\s+" + _CHAMP_EN + r"\b"
               + _END_CHAMP_EN, _I),
    re.compile(r"\b" + _OURS_EN + r"\s+(?:didn'?t|did\s+not|never)\s+(?:have|get|pick|field|bring)\s+(?:a\s+single|any|one|a)\s+" + _CHAMP_EN + r"\b"
               + _END_CHAMP_EN, _I),
    re.compile(r"\b" + _NONE_EN + r"\s+" + _CHAMP_EN + r"\s+(?:at\s+all\s+)?(?:on|in|for)\s+(?:our|my)\s+(?:team|side|squad)\b(?=\s*[.!?,;]|\s*$)", _I),
    re.compile(r"\b(?:without|with\s+no)\s+(?:a\s+single\s+|any\s+)?" + _CHAMP_EN + r"\b(?=\s*[.!?,;]|\s*$|\s+(?:on|in)\s+(?:the\s+board|our|my|the\s+team)|\s+and\b)", _I),
    # nobody on our team played a champion / none of us had a champion / not one of our five players picked a champion
    re.compile(r"\b(?:nobody|no\s+one|none\s+of\s+(?:us|our\s+\w+(?:\s+\w+)?)|not\s+(?:a\s+single\s+)?one\s+of\s+(?:us|our\s+\w+(?:\s+\w+)?))"
               r"(?:\s+(?:on|in)\s+(?:our|my)\s+(?:team|side|squad))?(?:\s+(?:even|actually|really))?\s+"
               r"(?:played|picked|had|locked\s+in|took|chose|brought|ran|(?:was|were)\s+(?:playing|on|using))\s+(?:a|any|one|their)?\s*" + _CHAMP_EN + r"\b"
               r"(?!\s+(?:that|who|which|like|as|well|better|right|properly|correctly|worth)\b)", _I),
    # our lineup: no champions / our team composition was empty / not a champion in sight / your team doesn't have any champions
    re.compile(r"\b(?:our|my)\s+(?:lineup|line-up|roster|team\s+comp(?:osition)?|comp|team|side|squad|draft)(?:\s+this\s+(?:game|match))?\s*(?::|was|is|had|has)?\s*"
               r"(?:empty|completely\s+empty|(?:no|zero)\s+" + _CHAMP_EN + r"(?:\s+at\s+all)?(?=\s*[.!?,;]|\s*$))", _I),
    re.compile(r"\bnot\s+a\s+(?:single\s+)?" + _CHAMP_EN + r"\s+in\s+sight\b", _I),
    re.compile(r"\b(?:team|side|squad)\s+(?:doesn'?t|does\s+not|didn'?t|did\s+not)\s+have\s+(?:any|a\s+single)\s+" + _CHAMP_EN + r"\b"
               r"(?!\s+(?:that|who|which|could|can|able|to)\b)", _I),
    re.compile(r"\b(?:our|my)\s+(?:team|side|squad)\s+(?:was|is)\s+(?:empty|completely\s+empty)\b", _I),
)
_ACT_EN = (r"(?:with|was|is|did|had|went|got|carried|popped|played|kept|dove|landed|cleaned|followed|tried|missed|died|took|stole|saved|"
           r"he|she|absolutely|just|really|single-handedly|turned|hit|flashed|engaged|ganked|roamed|farmed|dodged|tanked|peeled)")
_UNKNOWN_EN = (
    # 「Unknown」当名字用：句首 / 句中大写、our / the / to / for + unknown、unknown 's
    re.compile(r"(?<![.!?]\s)(?<!^)(?<!Whereabouts\s)(?<!Status\s)(?<!Origin\s)(?<!Location\s)(?<!Cause\s)(?<!Fate\s)\bUnknown\b(?!\s+(?:territory|factor|reasons?|variable|quantity|outcome|future|area|path)\b)"),
    # 句首的 Unknown：后面接动作 / 's / 标点才是名字（「Unknown ward spots」是形容词）
    re.compile(r"(?:^|[.!?]\s+|[\"“(]\s*)Unknown(?=\s*(?:[,.!?;:]|$|'s)|\s+(?:" + _ACT_EN + r"|and|on|in)\b)"),
    re.compile(r"(?<!remains\s)(?<!remain\s)(?<!still\s)(?<!is\s)(?<!was\s)(?<!are\s)(?<!were\s)(?<!completely\s)(?<!totally\s)(?<!largely\s)"
               r"(?<!reasons\s)(?<!outcome\s)(?<!whereabouts\s)(?<!Whereabouts\s)(?<!status\s)(?<!cause\s)(?<!fate\s)(?<![.!?]\s)(?<!^)\bunknown\b"
               r"(?=\s*(?:,\s*(?:with|who)\b|$|!)|\s+(?:" + _ACT_EN + r"|for\s+the|on\s+(?:top|mid|bot|support|jungle)|in\s+the\s+(?:top|mid|bot|jungle))\b)", _I),
    re.compile(r"\b(?:our|your|for|to|from|and|by|at)\s+unknown(?=\s*(?:[,.!?;:]|$)|\s+(?:" + _ACT_EN + r")\b)", _I),
    re.compile(r"\bunknown'?s\b", _I),
    re.compile(r"\b(?:an?\s+|the\s+)?unknown\s+(?:champion|champ|hero|pick)s?\b|\b(?:champion|champ|hero|pick)s?\s*(?:was|is|were|are|:)?\s*unknown\b", _I),
    re.compile(r"\b(?:on|playing|as)\s+unknown(?=\s*(?:[,.!?;:]|$)|\s+(?:" + _ACT_EN + r")\b)", _I),
    re.compile(r"\bno\s+idea\s+what\s+(?:champion|champ|hero)\b", _I),
)
_GAME_EN = r"(?:the|this|that)\s+(?:game|match|one)"
_TAIL_EN = r"(?=\s*(?:[.!?,;:]|$|" + _GAME_EN + r"\b|in\s+the\s+end\b|after\s+all\b|to\s+them\b|against\s+them\b|anyway\b|again\b|easily\b|comfortably\b|today\b|gg\b))"
_WIN_EN = (
    re.compile(r"\b(?:victory|a\s+win)\s+is\s+(?:a\s+)?(?:victory|win)\b", _I),
    re.compile(r"\b(?:we|we've|we\s+have|our\s+team|my\s+team)\s+(?:finally\s+|easily\s+|still\s+|just\s+|actually\s+|somehow\s+)?(?:won|win|clinched\s+it|took\s+it|got\s+the\s+win|secured\s+the\s+win)" + _TAIL_EN, _I),
    re.compile(r"\b(?:won|took|clinched|secured)\s+" + _GAME_EN + r"\b", _I),
    re.compile(r"\b(?:victory|the\s+win|a\s+win|the\s+dub)\s+(?:is|was)\s+ours\b|\bwe\s+got\s+the\s+(?:win|dub|w)\b|\bwhat\s+a\s+win\b", _I),
)
_WIN_EN = _WIN_EN + (
    re.compile(r"(?:^|[.!?]\s+)(?:victory|we\s+win)\s*[!.]", _I),
    re.compile(r"\b(?:sealed|secured|clinched|locked\s+in|carried\s+us\s+to|got\s+us|brought\s+(?:us|home))\s+(?:the|a|this)\s+(?:win|victory|w|dub)\b", _I),
    re.compile(r"\b(?:that'?s|it\s+was|what)\s+an?\s+(?:well-deserved|deserved|clean|easy|huge|big|great|solid|dominant|comfortable|convincing|hard-fought|massive)\s+victory\b", _I),
    re.compile(r"\b(?:to|for)\s+(?:the|our)\s+win\b|\bvictory\s+for\s+(?:us|our\s+team)\b", _I),
)
_WIN_EN = _WIN_EN + (
    re.compile(r"\bwe\s+won\s+(?:big|huge|easy|hard|clean)\b|\b(?:huge|big|easy|massive|clean|free)\s+w\b|\bthat'?s\s+a\s+w\b|\bwe\s+came\s+out\s+on\s+top\b", _I),
    re.compile(r"\b(?:took|take|got|grabbed)\s+the\s+(?:w|dub)\b|\bclosed\s+(?:out\s+)?(?:the|this)\s+(?:win|game|match)\b|"
               r"\b(?:sealed|secured|clinched)\s+(?:our|the)\s+(?:victory|win)\b|"
               r"\b(?:easy|clean|big|huge|comfortable|dominant|great|solid)\s+(?:win|victory)\s+for\s+(?:us|our\s+team)\b|"
               r"\bwinning\s+(?:the|this)\s+(?:match|game)\b", _I),
)
_LOSS_EN = (
    re.compile(r"\b(?:defeat|a\s+loss)\s+is\s+(?:a\s+)?(?:defeat|loss)\b", _I),
    re.compile(r"\b(?:our|my)\s+(?:nexus|base)\s+(?:fell|went\s+down|exploded|died|got\s+destroyed|was\s+destroyed)\b", _I),
    re.compile(r"\b(?:took|take|got)\s+the\s+l\b|\b(?:another|a\s+bitter)\s+defeat\b|\bdefeat\s+for\s+(?:us|our\s+team)\b|"
               r"\blosing\s+(?:the|this)\s+(?:match|game)\b", _I),
    re.compile(r"\b(?:tough|rough|painful|brutal|close|heartbreaking|bitter|ugly|sad|hard)\s+(?:loss|defeat)\b(?!\s+(?:of|in|at)\b)", _I),
    re.compile(r"\b(?:that'?s|it\s+was|it'?s|this\s+was|ended\s+(?:in|with))\s+(?:a|an)?\s*(?:\w+\s+)?(?:loss|defeat)\b(?!\s+(?:of|in|at)\b)", _I),
    re.compile(r"\b(?:it\s+was|ended\s+in|ended\s+with)\s+(?:a\s+)?defeat\b|\ba\s+loss\s+for\s+(?:us|our\s+team)\b", _I),
    re.compile(r"\b(?:we|we've|we\s+have|our\s+team|my\s+team)\s+(?:finally\s+|still\s+|just\s+|actually\s+|somehow\s+)?(?:lost|lose)" + _TAIL_EN, _I),
    re.compile(r"\b(?:lost|dropped|threw)\s+" + _GAME_EN + r"\b", _I),
    re.compile(r"\b(?:defeat|the\s+loss)\s+(?:is|was)\s+ours\b|\bwe\s+took\s+the\s+(?:loss|l)\b|\bwhat\s+a\s+loss\b", _I),
)
_ENEMY_EN = re.compile(r"\b(?:they|they've|they'd|their|the\s+enemy|enemy|enemies|opponents?|the\s+other\s+team|red\s+side|blue\s+side)\b", _I)
_OWN_SUBJ_EN = re.compile(r"\b(?:we|we've|our)\b", _I)
_FOR_THEM_EN = re.compile(r"^\s*for\s+(?:them|the\s+enemy|their)\b", _I)    # 「a defeat for them」；「lost to them」是我们输
_HEDGE_EN = re.compile(r"\b(?:almost|nearly|could(?:'ve|\s+have)?|would(?:'ve|\s+have)?|should(?:'ve|\s+have)?|might(?:'ve|\s+have)?|if|unless|"
                       r"didn'?t|did\s+not|never|not|can'?t|cannot|won'?t|wouldn'?t|whether|until|before|when|thought|thinking|figured|feared|afraid|worried|expected|said|says|saying|claimed|claims|claiming|joked|joking|typed|typing|insisted|thinks|believed|believes|bet)\b[^.!?,]{0,14}$", _I)


def _en(text: str, g: Game) -> str:
    for rx in _NO_CHAMP_EN:
        if rx.search(text):
            return "no_champ"
    for rx in () if g.unknown_named else _UNKNOWN_EN:
        if rx.search(text):
            return "unknown"
    if g.win is not None:
        for rx in (_LOSS_EN if g.win else _WIN_EN):
            for m in rx.finditer(text):
                head = re.split(r"[.!?;,]|\b(?:but|while|and|so|yet|though|although)\b", text[:m.start()], flags=re.I)[-1]
                tail = re.split(r"[.!?;,]", text[m.end():])[0]
                sent = re.split(r"[.!?;]", text[:m.start()])[-1]
                end = re.search(r"[.!?]", text[m.end():])
                here = re.match(r"(?:we|we've|our)\b", m.group(0), re.I) or re.search(r"\b(?:us|our|ours)\b", m.group(0), re.I)
                own = here or _side(head, _ENEMY_EN, _OWN_SUBJ_EN, _OBJ_EN, "last") == "own"
                if (_HEDGE_EN.search(text[max(0, m.start() - 24):m.start()]) or (not here and _side(head, _ENEMY_EN, _OWN_SUBJ_EN, _OBJ_EN, "last") == "enemy") or _FOR_THEM_EN.search(tail)
                        or (not own and _side(sent, _ENEMY_EN, _OWN_SUBJ_EN, _OBJ_EN, "last") == "enemy")
                        or (end and end.group(0) == "?") or re.search(r"\bwho\s+said\b", head, re.I)):
                    continue                    # 「almost lost」「The enemy took the L」「a defeat for them」不算我们的整局输赢
                return "result"
    return ""


def contradicts(text, lang: str, g: Game | None) -> str:
    """和这局事实矛盾的说法 → 原因（REASONS 之一）；没有 → ""。g = None → 不查。
    先归一化（全角 → 半角、去零宽字符、规则用到的繁体字 → 简体），「這把我方都沒有英雄」照样拦。"""
    if g is None:
        return ""
    s = norm(text)
    why = _zh(re.sub(r"(?:\.\s?){2,}|[⋯‥]+", "…", s), g) if lang == "zh" else _en(s, g)   # NFKC 把「…」拆成 "..."
    if why:
        return why
    if g.champs:
        from . import ai_champs
        if ai_champs.foreign(text, lang, g.champs, g.names):
            return "foreign_champ"
    return ""
