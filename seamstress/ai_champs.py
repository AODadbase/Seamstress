"""AI 台词里提到的英雄 → 核对本局阵容（离线，不用 DeepSeek）。

George 12-30：云端 AI 语音说到了提莫，那局根本没有提莫。台词里出现**这局双方阵容以外**的英雄 → 这句不要
（语音退回经典版，短评交给重写）。对面阵容里的英雄可以提；斗魂按整个大厅（所有小队）算。

名表 `champ_names.json`（英文代号 / 英文名 / 中文名 / 中文称号）由 `tools/gen_champ_names.py` 生成（数据来源写在脚本里）、打包进仓库，
运行时不联网；新英雄上线时重生成。外号是人工核过的，写在这里。

误拦比漏拦更要小心（PM 12-30）：
- 强名字（中文名两个字以上、称号、明确的外号、英文名）：出现就算；
- 弱名字（单字中文名「劫」「蔚」、普通词外号「石头」「猴子」「瞎子」「蘑菇」、像普通英文词的英文名 Jinx / Brand / Karma……）：
  只在明显指英雄的搭配里才算（「玩劫」「拿猴子」「瞎子的大招」「对面的石头」「on Jinx」「Brand's ult」）；
- 本局有人的名字里就带这个词（玩家叫 Teemo）→ 不算；
- 先把本局阵容里英雄的名字从句子里抹掉，再找别的英雄（「李青」不会被当成别的英雄的一部分）。
"""
from __future__ import annotations

import json
import os
import re
import unicodedata

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "champ_names.json")

# 外号（人工核过）：代号 → (强, 弱)。强 = 出现就算；弱 = 普通词，只在明显指英雄的搭配里才算。
NICK_ZH: dict = {
    "Teemo": (("提莫队长",), ("蘑菇",)), "LeeSin": ((), ("瞎子",)), "Malphite": (("石头人",), ("石头",)),
    "MonkeyKing": (("悟空",), ("猴子",)), "MasterYi": (("剑圣", "易大师"), ()), "Fiora": (("剑姬",), ()), "Aatrox": (("剑魔",), ()),
    "Irelia": (("刀妹",), ()), "Tryndamere": (("蛮王",), ()), "JarvanIV": ((), ("皇子",)), "Garen": ((), ("德玛",)),
    "Darius": (("诺手",), ()), "Tristana": ((), ("小炮",)), "Alistar": ((), ("牛头",)), "Janna": (("风女",), ()),
    "Sona": (("琴女",), ()), "FiddleSticks": ((), ("稻草人",)), "Cassiopeia": (("蛇女",), ()), "Talon": (("男刀",), ()),
    "Akali": (("女刀",), ()), "Fizz": (("小鱼人",), ()), "Yasuo": (("快乐风男",), ("风男",)), "Rengar": (("狮子狗",), ()),
    "Nidalee": (("豹女",), ()), "Diana": ((), ("皎月",)), "Orianna": ((), ("发条",)), "Ziggs": ((), ("炸弹人",)),
    "MissFortune": (("女枪",), ()), "Leona": (("日女",), ()), "Azir": ((), ("沙皇",)), "Katarina": ((), ("卡特",)),
    "Leblanc": (("妖姬",), ()), "Anivia": (("冰鸟",), ()), "Veigar": ((), ("小法",)), "Brand": (("火男",), ()),
    "Sejuani": (("猪妹",), ()), "Shyvana": (("龙女",), ()), "Caitlyn": ((), ("女警",)), "TwistedFate": ((), ("卡牌",)),
    "Ashe": ((), ("寒冰",)), "Jax": ((), ("武器",)), "Twitch": ((), ("老鼠",)), "Nasus": ((), ("狗头",)),
    "Renekton": ((), ("鳄鱼",)), "Blitzcrank": ((), ("机器人",)), "Ahri": ((), ("狐狸",)), "Khazix": ((), ("螳螂",)),
    "KogMaw": ((), ("大嘴",)), "Gangplank": ((), ("船长",)), "Maokai": ((), ("大树",)), "Taric": ((), ("宝石",)),
    "Warwick": ((), ("狼人",)), "Trundle": ((), ("巨魔",)), "Heimerdinger": ((), ("大头",)), "Evelynn": ((), ("寡妇",)),
    "RekSai": ((), ("挖掘机",)), "Skarner": ((), ("蝎子",)), "Elise": ((), ("蜘蛛",)), "Chogath": ((), ("大虫子",)),
    "Vayne": (("VN",), ()), "Gragas": ((), ("酒桶",)), "Olaf": ((), ("狂战士",)), "Ezreal": (("伊泽",), ("探险家",)),
    "Singed": ((), ("炼金术士", "炼金")), "Karma": ((), ("天启者",)), "Sylas": ((), ("解脱者",)), "Volibear": ((), ("狗熊",)),
}
NICK_EN: dict = {
    "LeeSin": (("Lee Sin",), ("Lee",)), "JarvanIV": (("J4", "Jarvan"), ()), "MissFortune": ((), ("MF",)),
    "Caitlyn": (("Cait",), ()), "TwistedFate": ((), ("TF",)), "KogMaw": (("Kog",), ()), "MasterYi": ((), ("Yi",)),
    "Tryndamere": (("Trynd",), ()), "Blitzcrank": ((), ("Blitz",)), "Mordekaiser": (("Morde",), ()),
    "Heimerdinger": (("Heimer", "Donger"), ()), "FiddleSticks": (("Fiddle",), ()), "Cassiopeia": ((), ("Cass",)),
    "Kassadin": ((), ("Kass",)), "Nocturne": ((), ("Noc",)), "Gangplank": ((), ("GP",)), "DrMundo": (("Mundo",), ()),
    "AurelionSol": (("ASol",), ()), "TahmKench": (("Tahm",), ()), "Volibear": (("Voli",), ()), "MonkeyKing": (("Wukong",), ()),
    "Malzahar": (("Malz",), ()), "Seraphine": ((), ("Sera",)), "Ezreal": ((), ("Ez",)), "Hecarim": (("Heca",), ()),
    "Katarina": ((), ("Kat",)), "Leblanc": ((), ("LB",)), "Renekton": (("Renek",), ()), "Khazix": (("Kha",), ()),
    "Belveth": (("Bel'Veth", "Belveth"), ()), "Velkoz": (("Vel'Koz", "Velkoz"), ()),
}
# 称号里像普通短语的（「你真是个大发明家」「法外狂徒」）：当弱名字
WEAK_TITLES_ZH = frozenset(("狂战士", "探险家", "炼金术士", "天启者", "解脱者", "酒桶", "大发明家", "法外狂徒", "堕落天使", "时间刺客",
                            "曙光女神", "赏金猎人", "武器大师", "正义天使", "战争女神", "众星之子", "蛮族之王", "寒冰射手", "暴走萝莉",
                            "魔法猫咪", "沙漠玫瑰", "冰霜女巫", "元素女皇", "暗夜猎手", "光辉女郎", "九尾妖狐", "皮城女警", "卡牌大师",
                            "恶魔小丑", "时光守护者", "未来守护者", "星界游神", "戏命师", "万花通灵", "异画师", "牧魂人", "不祥之刃",
                            "刀锋舞者", "风暴之怒", "海洋之灾", "天启者", "盲僧", "影哨", "岩雀", "翠神", "幻翎", "逆羽", "腕豪", "明烛",
                            "痛苦之拥", "瘟疫之源", "远古恐惧", "黑暗之女", "诡术妖姬", "复仇焰魂", "生化魔人", "爆破鬼才", "虚空之女",
                            "迷失之牙", "铁血狼母", "不羁之悦", "含羞蓓蕾", "灵罗娃娃", "炼金男爵", "愁云使者", "镕铁少女", "疾风剑豪",
                            "无极剑圣", "荣耀行刑官", "惩戒之箭", "探险家", "龙血武姬", "圣枪游侠", "奥术先驱", "大发明家"))
WEAK_TITLES_ZH = WEAK_TITLES_ZH | {"祖安狂人", "机械公敌"}
# 普通名词里正好含英雄名：先抹掉再找（「兰博基尼」里的兰博、「德玛西亚！」里的德玛）
_PLAIN_ZH = re.compile(r"兰博基尼|凯尔特|扎克伯格|德玛西亚(?!之力|之翼|皇子)|小龙女|洛克王国|洛克人|洛克菲勒|维克托[·・]?雨果|梅尔[·・]?吉布森|格温[·・]?史蒂芬妮")
# 中文台词里念这个名字（名表里的中文名是单字、念出来不像人话的）
ZH_SPOKEN = {"MasterYi": "易大师"}
# 像普通英文词的英雄名：只在明显指英雄的搭配里才算
WEAK_EN = frozenset(("Jinx", "Brand", "Karma", "Twitch", "Bard", "Fizz", "Vex", "Poppy", "Talon", "Smolder", "Briar", "Aurora",
                     "Graves", "Rumble", "Thresh", "Annie", "Diana", "Quinn", "Mel", "Lux", "Nami", "Sett", "Zed", "Vi", "Gwen",
                     "Shen", "Jax", "Rell", "Senna", "Ivern", "Olaf", "Sion", "Galio", "Lucian", "Ashe", "Kayn", "Zoe", "Hwei",
                     "Zac", "Pyke", "Swain", "Janna", "Sona", "Lulu", "Neeko", "Yone", "Ekko", "Kindred", "Nunu", "Udyr",
                     "Nasus", "Garen", "Riven", "Varus", "Viego", "Milio", "Locke", "Naafiri", "Nilah", "Kled", "Ornn", "Taric"))

# 明显指英雄的搭配（弱名字只在这里算）
# reviewer 12-30：「你这个瞎子」「开发条件」「拿武器」「瞎子大概」「容易被秒了」都不算；弱名字后面接着别的汉字（「石头脑袋」「宝石不值钱」）也不算
# 复审：「对面那个瞎子都看不见」「我们那个船长又在乱指挥」是骂人的常用句式 → 不要「那个」，弱名字后面只认句读或技能 / 动作
_ZH_PRE = r"(?:玩|选|锁|ban\s?|BAN\s?|对面的?|敌方的?|我们的|我方的)"
_ZH_AFTER = r"(?=[，。！？!?,.、…~～\s]|$|的(?:那位|大招|技能|一套))"
_ZH_POST = r"(?:的?(?:大招|技能|[QWER]技能|一套连招|连招|被动)|(?:这把|这局)?(?:开大|放大|闪现进场|进场开团|开团))"
_CJK = r"[\u4e00-\u9fff]"
_EN_PRE = r"(?:\bon|\bas|\bplayed|\bplaying|\bpicked|\blocked\s+in|\bthe\s+enemy|\btheir|\bour|\benemy)\s+"
_EN_POST = r"(?:'s\s+(?:ult|ultimate|[QWER]|combo|kit|passive|engage|hook|skin)|\s+(?:ult(?:ed)?|ulted|engaged|dove|flashed|ganked|main))\b"


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKC", str(s or ""))


_TABLE: dict | None = None


def table() -> dict:
    """{代号: {alias, en, zh, zh_title, id}}，按代号；读不到表 → {}（不查，宁可漏）。"""
    global _TABLE
    if _TABLE is None:
        try:
            with open(_PATH, encoding="utf-8") as f:
                raw = json.load(f).get("champs") or {}
            _TABLE = {r["alias"]: {**r, "id": int(cid)} for cid, r in raw.items()}
        except Exception:
            _TABLE = {}
    return _TABLE


def version() -> str:
    try:
        with open(_PATH, encoding="utf-8") as f:
            return str(json.load(f).get("patch") or "")
    except Exception:
        return ""


def _key(s: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", _norm(s).lower())


_BY_ANY: dict | None = None


def resolve(champion: str = "", cid: int = 0) -> str:
    """玩家那一行的英雄（id 或名字：英文代号 / 英文名 / 中文名 / 中文称号）→ 代号；认不出 → ""。"""
    global _BY_ANY
    t = table()
    if _BY_ANY is None:
        m: dict = {}
        for a, r in t.items():
            m[("id", r["id"])] = a
            for nm in (a, r["en"], r["zh"], r["zh_title"]):
                if nm:
                    m.setdefault(_key(nm), a)
        _BY_ANY = m
    if champion and _key(champion) in _BY_ANY:          # 先按名字认
        return _BY_ANY[_key(champion)]
    try:                                                # 名字认不出（繁体 / 韩文客户端）→ 用 LCU / match-v5 给的 id
        return _BY_ANY.get(("id", int(cid or 0)), "") if int(cid or 0) > 0 else ""
    except (TypeError, ValueError):
        return ""


def zh_name(champion: str = "", cid: int = 0) -> str:
    """中文台词用的英雄名（提莫，不是 Teemo / 迅捷斥候；易 → 易大师）；认不出 → ""。"""
    a = resolve(champion, cid)
    return (ZH_SPOKEN.get(a) or (table().get(a) or {}).get("zh", "")) if a else ""


def lineup(rep) -> frozenset:
    """这局能提的英雄（代号）：所有上场的人（峡谷 / 大乱斗双方十人，斗魂整个大厅）。
    有人的英雄认不出（名表里没有的新英雄）→ 空集 = 这局不查：认不出的那位可能正是台词里提到的人，宁可漏。"""
    out = set()
    for p in getattr(rep, "players", None) or ():
        a = resolve(getattr(p, "champion", "") or "", getattr(p, "champion_id", 0) or 0)
        if not a:
            return frozenset()
        out.add(a)
    return frozenset(out)


def _names(a: str, lang: str) -> tuple:
    """这个英雄在这门语言里的 (强名字, 弱名字)。"""
    r = table().get(a) or {}
    if lang == "zh":
        strong, weak = [], []
        zh = r.get("zh") or ""
        (weak if len(zh) <= 1 else strong).append(zh)
        tt = r.get("zh_title") or ""
        if tt:
            (weak if tt in WEAK_TITLES_ZH else strong).append(tt)
        s2, w2 = NICK_ZH.get(a, ((), ()))
        en_strong = _names(a, "en")[0]                  # 中文台词里夹着的英文名（云端以前给的是英文代号：Teemo）
        return tuple(x for x in strong + list(s2) + list(en_strong) if x), tuple(x for x in weak + list(w2) if x)
    en = r.get("en") or ""
    strong, weak = [], []
    for nm in {en, re.sub(r"(?<=[a-z])(?=[A-Z])", " ", a)} - {""}:
        (weak if nm in WEAK_EN else strong).append(nm)
    s2, w2 = NICK_EN.get(a, ((), ()))
    return tuple(strong + list(s2)), tuple(weak + list(w2))


def _pat(nm: str, lang: str, weak: bool):
    e = re.escape(nm)
    if lang == "zh":
        if re.fullmatch(r"[A-Za-z0-9]+", nm):           # 中文句子里的英文外号（VN）：前后不能是字母
            e = r"(?<![A-Za-z])" + e + r"(?![A-Za-z])"
        if not weak:
            return re.compile(e)
        # 「玩 / 对面的 + 弱名字」后面得是句读或明显的动作；不然弱名字得在句首 / 句读后、紧跟「的大招 / 开大……」
        return re.compile(_ZH_PRE + e + "(?:" + _ZH_POST + "|" + _ZH_AFTER + r")|(?:^|(?<=[，。！？!?,.、…~～\s]))" + e + _ZH_POST)
    e = r"\b" + e + r"\b"                               # 英文：区分大小写、整词（「a jinx」不算 Jinx）
    return re.compile(_EN_PRE + e + "|" + e + _EN_POST) if weak else re.compile(e)


def _mask_lineup(s: str, lg: str, allowed, t) -> str:
    """把本局英雄的名字抹成空格；但落在阵容外某个更长名字里面的那一处不抹（本局有洛 Rakan 时，「俄洛伊」「瓦洛兰之盾」里的洛留着，
    不然阵容外的俄洛伊就查不出来了，PM 01-01）。"""
    mine = sorted({nm for a in allowed for nm in sum(_names(a, lg), ()) if nm}, key=len, reverse=True)
    if not mine:
        return s
    others = None
    for nm in mine:
        if nm not in s:
            continue
        if others is None:                              # 句子里真有本局的名字才去取全表（省时间）
            others = {x for a in t if a not in allowed for x in sum(_names(a, lg), ()) if x}
        longer = [x for x in others if len(x) > len(nm) and nm in x and x in s]
        keep = [(m.start(), m.end()) for x in longer for m in re.finditer(re.escape(x), s)]
        rx = re.escape(nm) if lg == "zh" else r"\b" + re.escape(nm) + r"\b"
        s = re.sub(rx, lambda m: m.group(0) if any(a0 <= m.start() and m.end() <= b0 for a0, b0 in keep)
                   else " " * len(m.group(0)), s)
    return s


def foreign(text: str, lang: str, allowed: frozenset, names: frozenset = frozenset()) -> str:
    """台词里提到的、不在 allowed 里的英雄 → 代号（第一个）；没有 → ""。allowed 为空（认不出阵容）→ 不查。
    names = 这局所有人的名字（小写）：名字里就带这个词的不算。"""
    t = table()
    if not t or not allowed:
        return ""
    lg = "zh" if lang == "zh" else "en"
    s = _norm(text)
    if lg == "zh":
        s = _PLAIN_ZH.sub(lambda m: " " * len(m.group(0)), s)
    s = _mask_lineup(s, lg, allowed, t)                 # 先抹掉本局英雄的名字（不抹坏阵容外更长的名字）
    low_names = tuple(names)
    for a in t:
        if a in allowed:
            continue
        st, wk = _names(a, lg)
        for nm, weak in [(x, False) for x in st] + [(x, True) for x in wk]:
            if not nm or any(nm.lower() in n for n in low_names):
                continue
            if nm in s and _pat(nm, lg, weak).search(s):
                return a
    return ""


def mentioned(text: str, lang: str) -> frozenset:
    """台词里提到的所有英雄（代号），只给日志用（规则和 `foreign` 一样：弱名字要明显的搭配）。"""
    t = table()
    lg = "zh" if lang == "zh" else "en"
    s = _norm(text)
    if lg == "zh":
        s = _PLAIN_ZH.sub(lambda m: " " * len(m.group(0)), s)
    out = set()
    for a in t:
        st, wk = _names(a, lg)
        if any(nm and nm in s and _pat(nm, lg, w).search(s) for nm, w in [(x, False) for x in st] + [(x, True) for x in wk]):
            out.add(a)
    return frozenset(out)
