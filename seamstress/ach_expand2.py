"""主线 3 第 ④b 期新成就（规格 seamstress-design/achv-expand/SPEC.md §6、§7.1–7.2、§7.4、§12；skill seamstress-achv-skill）。

三块，全部新 id（不改任何现有 id / 门槛），src 标 "S.5"：
- 排位系列 §6（mode ranked；单双排 420 / 灵活组排 440）：只奖励打得好和坚持，不看段位涨跌，不用段位图标。
  「以下克上」不做：rep.avg_rank 是**全场 10 人混在一起**的平均段位（matchdata.average_rank），没有分队，
  而且段位查询连续失败两次就停（只有前几个人的段位），判不出「我方比敌方低一大段」。
- 战报数据 §7.1 + §7.2：八维专精 8 族 × 3 档、曲线与名次 7 条。「金色时刻」不做：代码里没有 MVP 特效分档
  （只有胜方实冠 / 败方描边冠两种，ui/recap.js），规格写明等分档定稿再定门槛。
- 惨剧 / 行为 §7.4 第 1–14 条（第 15 条「一控一杀」等数据核实，不在本期）。条目带 `roast: True`：
  公开 Discord 战报里，单人短评开关（`discord_comments`）关掉的人不显示惨剧成就（postgame._ach_items），本机图鉴照记。

时间线类的判定（对线期、团战、经济差、对线期快照总分）读 score8.ach_facts 写在 `p.afx` 里的事实：
只有峡谷、有时间线、分路齐的局才有；没有就不判（不近似）。领先曲线只在峡谷画（score8 PROFILES：大乱斗 curve=False），
所以曲线类成就都是 sub rift。

计数来源和 ach_expand 同一套（achgen.per_game / meta / counter_sources 接进来，只对"我"跑）：
- `COUNTERS[name](p, g) -> int`；`SPECIAL[id](p, g, st) -> bool`（st 是本局记录**之前**的状态）；`META[id](st, ctx) -> int`。
本文件自己的状态 `st["ax2"]`：由 `advance(st, p, g)` 算出新值（纯函数），postgame 在每局判定**之后**写回。
重开 / 早投（ach_expand._real）既不延续也不打断任何连续类状态。
"""
from __future__ import annotations

from . import titles as T
from .ach_expand import _int, _real

SIL, GLD, PRM = T.SIL, T.GLD, T.PRM
SRC = "S.5"
RANKED_QUEUES = {420: "solo", 440: "flex"}
DIMS = ("kda", "dmg", "tank", "farm", "support", "cc", "map", "survive")     # = score8.DIMS
HI = 90                      # 八维内部分 90 = 显示 14.7（score8.disp）
LOSER_FLOOR = 5.0            # 「躺着也赢」：显示量纲（3.0–16.0）的总分低于这个（v3 总分 / 非峡谷）
LOSER_FLOOR_V4 = 4.1         # 峡谷 v4 总分（playstyle.py）：按赢方前 0.5% 定，2026-12-27 PM 定；Riot 数据复核
# 下面都是显示量纲（玩家在战报上看到的数）；规格的内部分：15 → 1.95、20 → 2.6、25 → 3.25、95 → 15.35，取到说明里写的一位小数
LANE_GAP = 2.0               # 对线赢家 / 全面压制：比对位高（规格 15 分）
RK_BACK = 2.6                # 排位翻盘：领先曲线最低落后（规格 20 分）
ABYSS = 3.3                  # 绝境回响：领先曲线最低落后（规格 25 分）
SCORE_TOP = 15.4             # 九五至尊：总分（规格 95 分；v3 总分 / 非峡谷）
SCORE_TOP_V4 = 15.4          # 峡谷 v4 总分：按前 0.5% 定（OP.GG 4,779 人样本，上尾压缩后最高 15.7），2026-12-27；Riot 数据复核

# 八维专精：(维, 中文族名, English)。名字平实，跟维度走
DIM_NAMES = (
    ("kda", "KDA 达人", "KDA Ace"),
    ("dmg", "输出达人", "Damage Ace"),
    ("tank", "承伤达人", "Tank Ace"),
    ("farm", "发育达人", "Economy Ace"),
    ("support", "支援达人", "Support Ace"),
    ("cc", "控制达人", "Control Ace"),
    ("map", "地图达人", "Map Ace"),
    ("survive", "存活达人", "Survival Ace"),
)
DIM_ZH = {"kda": "KDA", "dmg": "输出", "tank": "承伤", "farm": "发育", "support": "支援", "cc": "控制", "map": "地图控制",
          "survive": "存活"}
DIM_EN = {"kda": "KDA", "dmg": "Damage", "tank": "Tank", "farm": "Economy", "support": "Support", "cc": "Control",
          "map": "Map control", "survive": "Survival"}


def _dim_rows() -> list:
    out = []
    for d, zh, en in DIM_NAMES:
        fam = f"rep_dim_{d}"
        for need, rar, sz, se in ((1, SIL, "", ""), (10, GLD, " ×10", " ×10"), (50, PRM, " ×50", " ×50")):
            dz = (f"一局{DIM_ZH[d]}评分 14.7 以上" if need == 1 else f"{need} 局{DIM_ZH[d]}评分 14.7 以上")
            de = (f"Rated 14.7+ in {DIM_EN[d]} in a game" if need == 1 else f"Rated 14.7+ in {DIM_EN[d]} in {need} games")
            out.append((f"{fam}_{need}", fam, "a_fight", rar, False, zh + sz, en + se, dz, de, fam, need))
    return out


# (id, 族, 分类, 档位, 隐藏, 中文, English, 中文说明, English 说明, 计数项, 门槛)
ROWS = [
    # ---- 排位 §6（mode ranked）----
    ("rk_games_3", "rk_games", "a_games", SIL, False, "排位征途 I", "Ranked Journey I",
     "排位打满 3 局（单双排或灵活组排）", "Play 3 ranked games (Solo/Duo or Flex)", "rk_games", 3),
    ("rk_games_50", "rk_games", "a_games", GLD, False, "排位征途 II", "Ranked Journey II",
     "排位打满 50 局", "Play 50 ranked games", "rk_games", 50),
    ("rk_games_300", "rk_games", "a_games", GLD, False, "排位征途 III", "Ranked Journey III",
     "排位打满 300 局", "Play 300 ranked games", "rk_games", 300),
    ("rk_games_1000", "rk_games", "a_games", PRM, False, "排位征途 IV", "Ranked Journey IV",
     "排位打满 1,000 局", "Play 1,000 ranked games", "rk_games", 1000),
    ("rk_wins_10", "rk_wins", "a_games", SIL, False, "排位胜场 I", "Ranked Victories I",
     "排位赢 10 局", "Win 10 ranked games", "rk_wins", 10),
    ("rk_wins_100", "rk_wins", "a_games", GLD, False, "排位胜场 II", "Ranked Victories II",
     "排位赢 100 局", "Win 100 ranked games", "rk_wins", 100),
    ("rk_wins_500", "rk_wins", "a_games", PRM, False, "排位胜场 III", "Ranked Victories III",
     "排位赢 500 局", "Win 500 ranked games", "rk_wins", 500),
    ("rk_mvp_3", "rk_mvp", "a_flow", SIL, False, "排位 MVP I", "Ranked MVP I",
     "排位里当 3 次队内 MVP", "Be team MVP in 3 ranked games", "rk_mvp", 3),
    ("rk_mvp_30", "rk_mvp", "a_flow", GLD, False, "排位 MVP II", "Ranked MVP II",
     "排位里当 30 次队内 MVP", "Be team MVP in 30 ranked games", "rk_mvp", 30),
    ("rk_mvp_150", "rk_mvp", "a_flow", PRM, False, "排位 MVP III", "Ranked MVP III",
     "排位里当 150 次队内 MVP", "Be team MVP in 150 ranked games", "rk_mvp", 150),
    ("rk_streak_3", "rk_streak", "a_flow", SIL, False, "排位连胜 I", "Ranked Streak I",
     "排位连胜 3 局（只数排位的局）", "Win 3 ranked games in a row (only ranked games count)", "rk_streak_3", 1),
    ("rk_streak_5", "rk_streak", "a_flow", GLD, False, "排位连胜 II", "Ranked Streak II",
     "排位连胜 5 局（只数排位的局）", "Win 5 ranked games in a row (only ranked games count)", "rk_streak_5", 1),
    ("rk_streak_8", "rk_streak", "a_flow", PRM, False, "排位连胜 III", "Ranked Streak III",
     "排位连胜 8 局（只数排位的局）", "Win 8 ranked games in a row (only ranked games count)", "rk_streak_8", 1),
    ("rk_flex5", "rk_flex5", "a_games", SIL, False, "五人成军", "Full Flex Squad",
     "灵活组排五排赢一局", "Win a Flex game as a full five-stack", "rk_flex5", 1),
    ("rk_lane_win", "rk_lane_win", "a_role", GLD, False, "对线赢家", "Lane Winner",
     "20 局排位对线期结束时评分高出对位 2.0", "Out-rate your lane opponent by 2.0+ at the end of laning in 20 ranked games",
     "rk_lane_win", 20),
    ("rk_comeback", "rk_comeback", "a_flow", GLD, False, "排位翻盘", "Ranked Turnaround",
     "排位领先曲线一度落后 2.6 以上仍获胜", "Win a ranked game after trailing by 2.6+ on the lead curve", "rk_comeback", 1),
    ("rk_clean", "rk_clean", "a_flow", PRM, False, "十局不倒", "Ten Steady Games",
     "排位连续 10 局每局最多死 4 次（只数排位的局）", "10 ranked games in a row with 4 or fewer deaths each (only ranked games count)",
     "rk_clean", 1),
    ("hx_rk_promo", "hx_rk_promo", "a_special", PRM, True, "全胜之夜", "Unbeaten Night",
     "同一天排位 5 胜 0 负（按本机时间，早上 7 点换日）", "Go 5–0 in ranked in one day (your local time; days start at 7 AM)", "hx_rk_promo", 1),
    # ---- 战报：八维专精 §7.1（24 条）----
    *_dim_rows(),
    # ---- 战报：曲线与名次 §7.2（金色时刻不做，见文件头）----
    ("rep_wire", "rep_wire", "a_flow", SIL, False, "曲线不坠", "Never Behind",
     "领先曲线从第 5 分钟起始终在 0 以上并获胜", "Win with the lead curve above 0 from minute 5 to the end", "rep_wire", 1),
    ("rep_seesaw", "rep_seesaw", "a_flow", GLD, False, "拉锯战", "Tug of War",
     "领先曲线正负翻转 4 次以上", "The lead curve flips between ahead and behind 4+ times", "rep_seesaw", 1),
    ("rep_abyss", "rep_abyss", "a_flow", PRM, False, "绝境回响", "Long Way Back",
     "领先曲线一度落后 3.3 以上仍获胜", "Win after trailing by 3.3+ on the lead curve", "rep_abyss", 1),
    ("rep_rise", "rep_rise", "a_flow", GLD, False, "触底反弹", "Bounce Back",
     "上一局队内垫底，这一局队内第一", "Rank last in your team one game and first the next", "rep_rise", 1),
    ("rep_all_round", "rep_all_round", "a_fight", GLD, False, "无短板", "No Weak Spot",
     "一局里适用的每一项（至少 6 项）评分都在 10.8 以上", "Rate 10.8+ in every stat that applies (at least 6) in one game", "rep_all_round", 1),
    ("rep_score_95", "rep_score_95", "a_fight", PRM, False, "近乎完美", "Near Perfect",
     "一局总评分 15.4 以上", "Overall rating of 15.4+ in a game", "rep_score_95", 1),
    ("rep_crush", "rep_crush", "a_role", GLD, False, "全面压制", "Across the Board",
     "峡谷里 5 项以上八维评分高出对位 2.0", "On the Rift, out-rate your lane opponent by 2.0+ in 5 or more of the 8 stats", "rep_crush", 1),
    # ---- 惨剧 / 行为 §7.4（roast：损友式自嘲）----
    ("rs_throw_1", "rs_throw", "a_fun", SIL, False, "到手的又飞了 I", "Slipped Away I",
     "我方经济领先 3,000 以上达 3 分钟却输了", "Lose a Rift game after your team held a 3,000+ gold lead for 3 minutes",
     "rs_throw_1", 1),
    ("rs_throw_2", "rs_throw", "a_fun", GLD, False, "到手的又飞了 II", "Slipped Away II",
     "我方经济领先 5,000 以上达 3 分钟却输了", "Lose a Rift game after your team held a 5,000+ gold lead for 3 minutes",
     "rs_throw_2", 1),
    ("rs_throw_3", "rs_throw", "a_fun", GLD, False, "到手的又飞了 III", "Slipped Away III",
     "我方经济领先 10,000 以上达 3 分钟却输了", "Lose a Rift game after your team held a 10,000+ gold lead for 3 minutes",
     "rs_throw_3", 1),
    ("rs_lucky_win", "rs_lucky_win", "a_fun", GLD, True, "躺着也赢", "Along for the Ride",
     "总评分不到 4.1（其他模式 5.0），队友把这局赢了", "Your team wins while your overall rating is under 4.1 (5.0 outside Summoner's Rift)", "rs_lucky_win", 1),
    ("rs_lucky_win_10", "rs_lucky_win", "a_fun", PRM, True, "躺着也赢 ×10", "Along for the Ride ×10",
     "10 局总评分不到 4.1（其他模式 5.0）但赢了", "Your team wins 10 games while your overall rating is under 4.1 (5.0 outside Summoner's Rift)", "rs_lucky_win", 10),
    ("rs_lane_bully", "rs_lane_bully", "a_fun", GLD, True, "对线噩梦", "Lane Nightmare",
     "对线期（以战报里的对线期为准）被对位单杀 2 次以上", "Get solo-killed by your lane opponent 2+ times during laning (as shown in the post-game report)",
     "rs_lane_bully", 1),
    ("rs_again_3", "rs_again", "a_fun", GLD, True, "他又来了", "Here We Go Again",
     "连续 3 局峡谷对线期都被对位单杀过（只数有时间线的峡谷局）",
     "Get solo-killed by your lane opponent during laning in 3 Rift games in a row (only Rift games with a timeline count)",
     "rs_again_3", 1),
    ("rs_again_5", "rs_again", "a_fun", PRM, True, "他又来了 ×5", "Here We Go Again ×5",
     "连续 5 局峡谷对线期都被对位单杀过（只数有时间线的峡谷局）",
     "Get solo-killed by your lane opponent during laning in 5 Rift games in a row (only Rift games with a timeline count)",
     "rs_again_5", 1),
    ("rs_dragon_gone", "rs_dragon_gone", "a_fun", GLD, True, "龙没了", "Dragon's Gone",
     "你打野时对面偷走了龙或大龙（只算开着软件打的对局）",
     "You're the jungler and the enemy steals a dragon or Baron (only counts games played with the app open)",
     "rs_dragon_gone", 1),
    ("rs_first_in_10", "rs_first_in", "a_fun", SIL, False, "冲锋号 I", "First In I",
     "累计 10 场团战是本方第一个倒下的", "Be your team's first death in a Rift teamfight 10 times", "rs_first_in", 10),
    ("rs_first_in_50", "rs_first_in", "a_fun", GLD, False, "冲锋号 II", "First In II",
     "累计 50 场团战是本方第一个倒下的", "Be your team's first death in a Rift teamfight 50 times", "rs_first_in", 50),
    ("rs_first_in_3x", "rs_first_in_3x", "a_fun", GLD, True, "先走一步", "Gone Ahead",
     "一局里 3 场团战都是本方第一个倒下的", "Be your team's first death in 3 teamfights in one Rift game", "rs_first_in_3x", 1),
    ("rs_nemesis", "rs_nemesis", "a_fun", SIL, False, "老冤家", "Old Rival",
     "同一个敌人一局里击杀你 5 次以上", "The same enemy kills you 5+ times in one game", "rs_nemesis", 1),
    ("rs_grey", "rs_grey", "a_fun", GLD, True, "灰屏常驻", "Grey Screen Regular",
     "阵亡等待占对局时长 25% 以上", "Spend 25%+ of a game waiting to respawn", "rs_grey", 1),
    ("rs_fb_then", "rs_fb_then", "a_fun", GLD, True, "一血之后", "After First Blood",
     "拿了一血，之后死 8 次以上还输了", "Take first blood, then die 8+ times and lose", "rs_fb_then", 1),
    ("rs_loss_mvp_1", "rs_loss_mvp", "a_fun", SIL, False, "败方 MVP I", "MVP in Defeat I",
     "输了，但你是队内 MVP", "Lose a game as your team's MVP", "rs_loss_mvp", 1),
    ("rs_loss_mvp_30", "rs_loss_mvp", "a_fun", GLD, False, "败方 MVP II", "MVP in Defeat II",
     "30 局输了但你是队内 MVP", "Lose 30 games as your team's MVP", "rs_loss_mvp", 30),
    ("rs_cs_behind", "rs_cs_behind", "a_fun", SIL, False, "补刀被压", "Out-Farmed",
     "对线期结束时补刀落后对位 50 以上", "Trail your lane opponent by 50+ CS when laning ends on the Rift", "rs_cs_behind", 1),
    ("rs_button_mash", "rs_button_mash", "a_fun", GLD, False, "手比脑快", "Itchy Fingers",
     "一局 QWER 技能合计放了 600 次以上", "Cast Q, W, E and R 600+ times in total in a game", "rs_button_mash", 1),
    ("rs_no_ult", "rs_no_ult", "a_fun", GLD, True, "惜技如金", "Saving It for Later",
     "20 分钟以上的对局，一次大招都没放", "Never cast your ultimate in a game of 20+ minutes", "rs_no_ult", 1),
]
IDS = tuple(r[0] for r in ROWS)
assert len(IDS) == len(set(IDS)) == 69, len(IDS)

# 惨剧 / 行为（§7.4）：公开战报受 discord_comments 控制
# 惨剧标记：rs_* 里去掉两条表扬性质的（败方 MVP、手比脑快，PM 2026-12-19）
ROAST = frozenset(r[0] for r in ROWS if r[0].startswith("rs_") and r[1] not in ("rs_loss_mvp", "rs_button_mash"))

# ---- ach_standard 并进它的集合（mode / sub / stateless / beyond）----
RANKED_COUNTERS = frozenset({"rk_games", "rk_wins", "rk_mvp", "rk_streak_3", "rk_streak_5", "rk_streak_8", "rk_flex5",
                             "rk_lane_win", "rk_comeback", "rk_clean", "hx_rk_promo"})
RANKED_SUB = {"rk_flex5": "flex"}               # 其余排位成就单双排 / 灵活都算 → sub ""
RIFT_COUNTERS = frozenset({
    "rep_wire", "rep_seesaw", "rep_abyss", "rep_crush",
    "rs_throw_1", "rs_throw_2", "rs_throw_3", "rs_lane_bully", "rs_again_3", "rs_again_5", "rs_dragon_gone",
    "rs_first_in", "rs_first_in_3x", "rs_cs_behind"})
# 只靠这一局就能判定、云端也拿得到（match-v5 + timeline）的单局判定。要历史（连胜 / 连续 / 上一局）或只有 Live Client（偷龙）的不算
STATELESS = frozenset({
    "rk_comeback",
    "rep_wire", "rep_seesaw", "rep_abyss", "rep_all_round", "rep_score_95", "rep_crush",
    "rs_button_mash"})
# 惨剧条目一律不进 STATELESS：云端 1.5 步还没有每人的「单人短评」开关，先不播报（reviewer 2026-12-19）
# 长期目标（PM 2026-12-18 08:42 批）：连续 5 局被对线单杀，约 1/3,000 以上。隐藏；名人堂不引用（只能进任一组，实际不用）
BEYOND = frozenset({"rs_again_5"})


# ---------------------------------------------------------------- 判定
def _rep(g):
    return getattr(g, "_rep", None) if g is not None else None


def queue_of(g) -> int:
    """队列 id：结算块的 queueId，没有时看对局详情。"""
    rep = _rep(g)
    if rep is None:
        return 0
    q = _int(getattr(rep, "queue_id", 0))
    if not q and isinstance(getattr(rep, "match", None), dict):
        q = _int((rep.match.get("info") or {}).get("queueId"))
    return q


def _ranked(g) -> bool:
    return g is not None and g.mode == "CLASSIC" and queue_of(g) in RANKED_QUEUES


def _rated(g) -> bool:
    rep = _rep(g)
    if rep is None:
        return False
    from .postgame import rated
    return rated(rep) and not (rep.score8 or {}).get("remake")


def _fx(p) -> dict:
    v = getattr(p, "afx", None)
    return v if isinstance(v, dict) else {}


def _num(v) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def _na(g) -> set:
    rep = _rep(g)
    return set(((rep.score8 or {}) if rep is not None else {}).get("na") or ())


def _six(p) -> dict:
    v = getattr(p, "six", None)
    return v if isinstance(v, dict) else {}


def _dim_hi(p, g, d) -> int:
    return int(_rated(g) and not p.afk and d not in _na(g) and _num(_six(p).get(d)) >= HI)


def _lead(g) -> list | None:
    """领先曲线（显示量纲，postgame.curve_of 的 lead；只有峡谷有时间线时才有）。同一局只算一次。"""
    rep = _rep(g)
    if rep is None or not (rep.score8 or {}).get("curve"):
        return None
    key = id(rep.score8)
    memo = getattr(rep, "_ax2_curve", None)
    if not (isinstance(memo, tuple) and memo[0] == key):
        from .postgame import curve_of
        c = curve_of(rep)
        memo = (key, list(c["lead"]) if c and c.get("lead") else None)
        try:
            rep._ax2_curve = memo
        except AttributeError:
            pass
    return memo[1]


def _flips(lead) -> int:
    signs = [1 if v > 0 else -1 for v in lead or () if v]
    return sum(1 for a, b in zip(signs, signs[1:]) if a != b)


def _behind(n_internal: float) -> float:
    from .score8 import disp_diff
    return disp_diff(n_internal)


def _thrown(p, g, k: int) -> bool:
    """峡谷里本队经济领先 ≥ k 且连续保持 ≥ 3 分钟（时间线每分钟一帧，按帧时间算），最后输了。"""
    if g is None or not g.rift or p.win or not _real(g):
        return False
    start = None
    for t, d in _fx(p).get("gold_lead") or ():
        if d >= k:
            start = t if start is None else start
            if t - start >= 180_000:
                return True
        else:
            start = None
    return False


def _v4(g, v3: float, v4: float) -> float:
    """这一局总分是 v4（峡谷，score8 写的 scv = 4）→ v4 门槛；其他模式 / 旧记录 → 原门槛。"""
    rep = _rep(g)
    return v4 if rep is not None and int((getattr(rep, "score8", None) or {}).get("scv") or 0) >= 4 else v3


def _total_disp(p) -> float:
    from .score8 import disp
    return disp(getattr(p, "total", 0))


def _opp(p, g):
    """对位：峡谷分路齐（score8 role_based）时，对面和我同一个评分分路的人。"""
    rep = _rep(g)
    if rep is None or not (rep.score8 or {}).get("role_based") or not getattr(p, "role", ""):
        return None
    return next((q for q in rep.players if q.team != p.team and getattr(q, "role", "") == p.role), None)


def _crush(p, g) -> bool:
    o = _opp(p, g)
    if o is None or not _rated(g) or p.afk or o.afk:
        return False
    na = _na(g)
    from .score8 import disp
    return sum(1 for d in DIMS if d not in na and disp(_six(p).get(d)) - disp(_six(o).get(d)) >= LANE_GAP - 1e-9) >= 5


def _all_round(p, g) -> bool:
    if not _rated(g) or p.afk:
        return False
    dims = [d for d in DIMS if d not in _na(g)]
    return len(dims) >= 6 and all(_num(_six(p).get(d)) >= 60 for d in dims)


def _group(p, g) -> list:
    rep = _rep(g)
    if rep is None:
        return []
    return [q for q in rep.players if q.team == p.team and not q.afk and getattr(q, "grank", 0)]


def _rank_scope(p, g) -> bool:
    """「队内名次」类：已评分、不是斗魂（小队只有 2 人，名次没意义）、本队至少 4 个计分的人。"""
    return _rated(g) and g.mode != "CHERRY" and not p.afk and getattr(p, "grank", 0) > 0 and len(_group(p, g)) >= 4


def _bottom(p, g) -> bool:
    ranks = [q.grank for q in _group(p, g)]
    return bool(ranks) and p.grank == max(ranks) and p.grank > 1


def _jungler(p) -> bool:
    return (getattr(p, "pos", "") or getattr(p, "role", "")) == "JUNGLE"


def _stolen_from(p, g) -> int:
    """对面偷走的龙（含远古）和大龙：Live Client 事件里的 Stolen（战报已在用）。没有事件（没开软件 / 补算 / 云端）→ 0。"""
    rep = _rep(g)
    if rep is None or rep.thread is None:
        return 0
    return sum(int(q.tl.get("dragon_steals", 0) or 0) + int(q.tl.get("baron_steals", 0) or 0)
               for q in rep.players if q.team != p.team)


def _killed_by_max(p) -> int:
    """同一个敌人击杀我的最多次数：Live Client 事件的 killed_by 和时间线击杀事件取大的（两个都是精确计数）。"""
    live = p.tl.get("killed_by") or {}
    a = max((int(v) for v in live.values() if isinstance(v, (int, float))), default=0)
    return max(a, _int(_fx(p).get("killed_by_max")))


def _dead_share(p, g) -> float | None:
    """阵亡等待时长 ÷ 对局时长；客户端没给死亡时长（dead_estimated）→ None：不估算。"""
    rep = _rep(g)
    if rep is None or float(g.length or 0) <= 0:
        return None
    from .postgame import dead_estimated, dead_time
    if dead_estimated(p):
        return None
    return dead_time(p, rep) / float(g.length)


SPELLS = (("SPELL1_CAST", "spell1Casts"), ("SPELL2_CAST", "spell2Casts"), ("SPELL3_CAST", "spell3Casts"),
          ("SPELL4_CAST", "spell4Casts"))


def _casts(p) -> list | None:
    """Q / W / E / R 释放次数（赛后数据 SPELL1..4_CAST，和 qcast 等计数同源）；缺任何一项 → None。"""
    out = [T.S(p, *ks) for ks in SPELLS]
    return None if any(v is None for v in out) else out


def _lane_solo(p):
    v = _fx(p).get("lane_solo_by_opp")
    return None if v is None else _int(v)


COUNTERS = {
    "rk_games": lambda p, g: int(_ranked(g) and _real(g)),
    "rk_wins": lambda p, g: int(_ranked(g) and _real(g) and p.win),
    "rk_mvp": lambda p, g: int(_ranked(g) and _real(g) and bool(p.mvp)),
    "rk_flex5": lambda p, g: int(_ranked(g) and queue_of(g) == 440 and _real(g) and p.win and T.party_size(p, g) == 5),
    "rk_lane_win": lambda p, g: int(_ranked(g) and _real(g) and "lane_total_diff" in _fx(p)
                                    and round(_behind(_fx(p)["lane_total_diff"]), 1) >= LANE_GAP - 1e-9),
    **{f"rep_dim_{d}": (lambda d: lambda p, g: _dim_hi(p, g, d))(d) for d in DIMS},
    "rs_lucky_win": lambda p, g: int(_rated(g) and _real(g) and p.win and not p.afk and _total_disp(p) < _v4(g, LOSER_FLOOR, LOSER_FLOOR_V4)),
    "rs_first_in": lambda p, g: _int(_fx(p).get("fight_first")) if g is not None and g.rift else 0,
    "rs_loss_mvp": lambda p, g: int(_real(g) and not p.win and bool(p.mvp)),
}

SPECIAL = {
    "rk_streak_3": lambda p, g, st: _ranked(g) and _real(g) and p.win and _ax2(st)["rk_w"] + 1 >= 3,
    "rk_streak_5": lambda p, g, st: _ranked(g) and _real(g) and p.win and _ax2(st)["rk_w"] + 1 >= 5,
    "rk_streak_8": lambda p, g, st: _ranked(g) and _real(g) and p.win and _ax2(st)["rk_w"] + 1 >= 8,
    "rk_comeback": lambda p, g, st: (_ranked(g) and _real(g) and p.win and bool(_lead(g))
                                     and round(min(_lead(g)), 1) <= -RK_BACK + 1e-9),
    "rk_clean": lambda p, g, st: _ranked(g) and _real(g) and p.deaths <= 4 and _ax2(st)["rk_clean"] + 1 >= 10,
    "hx_rk_promo": lambda p, g, st: _ranked(g) and _real(g) and p.win and _promo(st, g),
    "rep_wire": lambda p, g, st: _real(g) and p.win and bool(_lead(g)) and min(_lead(g)) > 0,
    "rep_seesaw": lambda p, g, st: _real(g) and _flips(_lead(g)) >= 4,
    "rep_abyss": lambda p, g, st: _real(g) and p.win and bool(_lead(g)) and round(min(_lead(g)), 1) <= -ABYSS + 1e-9,
    "rep_rise": lambda p, g, st: _real(g) and _rank_scope(p, g) and p.grank == 1 and _ax2(st)["bottom"],
    "rep_all_round": lambda p, g, st: _all_round(p, g),
    "rep_score_95": lambda p, g, st: _rated(g) and not p.afk and _total_disp(p) >= _v4(g, SCORE_TOP, SCORE_TOP_V4) - 1e-9,
    "rep_crush": lambda p, g, st: g is not None and g.rift and _crush(p, g),
    "rs_throw_1": lambda p, g, st: _thrown(p, g, 3000),
    "rs_throw_2": lambda p, g, st: _thrown(p, g, 5000),
    "rs_throw_3": lambda p, g, st: _thrown(p, g, 10000),
    "rs_lane_bully": lambda p, g, st: g is not None and g.rift and (_lane_solo(p) or 0) >= 2,
    "rs_again_3": lambda p, g, st: _real(g) and (_lane_solo(p) or 0) >= 1 and _ax2(st)["lane_run"] + 1 >= 3,
    "rs_again_5": lambda p, g, st: _real(g) and (_lane_solo(p) or 0) >= 1 and _ax2(st)["lane_run"] + 1 >= 5,
    "rs_dragon_gone": lambda p, g, st: g is not None and g.rift and _jungler(p) and _stolen_from(p, g) >= 1,
    "rs_first_in_3x": lambda p, g, st: g is not None and g.rift and _int(_fx(p).get("fight_first")) >= 3,
    "rs_nemesis": lambda p, g, st: _killed_by_max(p) >= 5,
    "rs_grey": lambda p, g, st: (g is not None and g.mode != "CHERRY" and _real(g)
                                 and (_dead_share(p, g) or 0) >= 0.25),
    "rs_fb_then": lambda p, g, st: (_real(g) and not p.win and p.deaths >= 8
                                    and bool(p.tl.get("fb") or _fx(p).get("fb"))),
    "rs_cs_behind": lambda p, g, st: g is not None and g.rift and "lane_cs_diff" in _fx(p) and _num(_fx(p)["lane_cs_diff"]) <= -50,
    "rs_button_mash": lambda p, g, st: _real(g) and sum(_casts(p) or [0]) >= 600,
    "rs_no_ult": lambda p, g, st: (g is not None and _real(g) and float(g.length or 0) >= 1200 and not p.afk
                                   and (_casts(p) or [0, 0, 0, 1])[3] == 0),
}

META: dict = {}


def _guard(name, fn, empty):
    """一条判定出错（缺字段、坏数据）只让这一条本局不算，不连累 per_game 里其余几千条计数。"""
    def run(*a):
        try:
            return fn(*a)
        except Exception:
            import logging
            logging.getLogger(__name__).debug("④b 成就判定 %s 出错", name, exc_info=True)
            return empty
    run.__name__ = f"ax2_{name}"
    return run


COUNTERS = {k: _guard(k, fn, 0) for k, fn in COUNTERS.items()}
SPECIAL = {k: _guard(k, fn, False) for k, fn in SPECIAL.items()}


# ---------------------------------------------------------------- 状态（postgame 接线）
CAP = 100_000


def _ax2(st) -> dict:
    """存档里的 st["ax2"]，坏数据当 0 / 空，不让整局计数出错。"""
    a = (st or {}).get("ax2")
    a = a if isinstance(a, dict) else {}
    day = a.get("rk_day")
    return {"rk_w": min(CAP, _int(a.get("rk_w"))), "rk_clean": min(CAP, _int(a.get("rk_clean"))),
            "rk_day": day[:16] if isinstance(day, str) else "", "rk_dw": min(CAP, _int(a.get("rk_dw"))),
            "rk_dl": min(CAP, _int(a.get("rk_dl"))), "lane_run": min(CAP, _int(a.get("lane_run"))),
            "bottom": a.get("bottom") is True}


def _day(g) -> str:
    return T.day_of(T.end_t(g))


def _promo(st, g) -> bool:
    a = _ax2(st)
    if a["rk_day"] != _day(g):
        return False                                  # 今天第一局排位：1 胜，还不够 5 胜
    return a["rk_dl"] == 0 and a["rk_dw"] + 1 >= 5


def advance(st, p, g) -> dict:
    """本局记完之后 st["ax2"] 的新值（纯函数，不改 st）：
    {"rk_w": 排位当前连胜, "rk_clean": 排位连续死亡 ≤ 4 的局数, "rk_day" / "rk_dw" / "rk_dl": 今天（07:00 为界）的排位胜 / 负,
     "lane_run": 连续几局峡谷对线期被对位单杀过（只数能判的局：峡谷、有时间线、有对位）,
     "bottom": 上一局（已评分、本队 ≥ 4 人）是不是队内最后一名}。
    重开 / 早投：什么都不动。各项只在自己的范围里更新（别的模式的局不打断也不延续）。"""
    a = _ax2(st)
    if not _real(g):
        return a
    if _ranked(g):
        a["rk_w"] = min(CAP, a["rk_w"] + 1) if p.win else 0
        a["rk_clean"] = min(CAP, a["rk_clean"] + 1) if p.deaths <= 4 else 0
        d = _day(g)
        if d != a["rk_day"]:
            a["rk_day"], a["rk_dw"], a["rk_dl"] = d, 0, 0
        if p.win:
            a["rk_dw"] = min(CAP, a["rk_dw"] + 1)
        else:
            a["rk_dl"] = min(CAP, a["rk_dl"] + 1)
    ls = _lane_solo(p)
    if ls is not None and g is not None and g.rift:
        a["lane_run"] = min(CAP, a["lane_run"] + 1) if ls >= 1 else 0
    if _rank_scope(p, g):
        a["bottom"] = _bottom(p, g)
    return a
