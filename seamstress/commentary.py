"""每人一句短评（2.1.0 R210 round 2，ui-spec v6 §2.6）。**一局没有全队那一句**：每位自家玩家各有一句，
画在整卡里他自己那一行的第三层；Discord 战报、App 战报面板、以后的语音播报读的是同一句。

长度：中文 ≤ 18 字、英文 ≤ 36 字符（`MAX_LEN`；按清洗后的可见字符计），只占一行。谁有短评：峡谷 / 大乱斗 = 我们这一队；
斗魂 = 我方两人；对面、电脑、挂机、没评分的局都没有（`eligible`）。

接口：`generate(game_ctx, player_ctx, tone) -> str`（`Provider.generate` 同签名）。
- game_ctx：{"lang", "game_id", "mode", "profile", "win", "mins", "used": set()}——`used` 记本局已经用过的模板，保证一局内不重样；
- player_ctx：`player_context(p, rep)` 整理出的本局事实（分路、最强 / 最弱维度、击杀死亡、伤害占比、参团率……）；
- tone：现在只有 "roast"（损友吐槽：夸 MVP、损垫底，其余按表现轻重拿捏）。

两个 provider，由设置 `commentary_provider` 选：
- "template"（默认）：下面 180 多条模板，按 身份（MVP / 垫底 / 中游）× 胜负 × 最强 / 最弱维度 × 分路 × 本局事实 × 模式 挑；
  同一局同一个人永远挑到同一句（按 game_id + 玩家 key 定种子），一局内不重复。模板里**不写评分和名次数字**。
- "ai"：留的接口（`AIProvider`）。2.1.0 **不联网、不带任何 key**，直接返回空串 → 自动退回模板。慢的 provider（`slow = True`）
  在后台线程里出句：`assign()` 先把 `rep.comments["status"]` 记成 "pending"，发送方 `wait()` 最多等 8 秒；没等到就先发
  不带短评的卡，120 秒内到了再编辑原消息一次（postgame.PostGame / discord_bot.edit）。

provider 给的句子超长 → 同一个 provider 重写一次（`game_ctx["retry"] = True`）→ 仍超长 → `clean_comment` 在分句标点处截。

文案边界：只说**这一局游戏里的表现**；不涉及现实身份、外貌、性别、地域，不用脏话和歧视性词汇。
"""
from __future__ import annotations

import logging
import random
import re
import threading
import time

log = logging.getLogger(__name__)

MAX_LEN = {"zh": 18, "en": 36}        # 可见字符上限（ui-spec §2.6）；提示词按 16 / 32 留余量
PROMPT_LEN = {"zh": 16, "en": 32}
WAIT_S = 8.0                           # 发送前最多等短评这么久
EDIT_S = 120.0                         # 首发之后这么久内到了 → 编辑原消息一次；再晚就不补
TONES = ("roast",)
DIM_ORDER = ("kda", "dmg", "tank", "farm", "support", "cc", "map", "survive")

# ---------------------------------------------------------------- 模板：(池, 中文, 英文)
# 占位符：{k} {d} {a} 击杀 / 死亡 / 助攻，{kda}，{share} 伤害占比 %，{kp} 参团率 %，{cs} 分均补刀，{dead} 黑屏分钟，
# {lcs} 对线期补刀差（绝对值），{obj} 资源参与率 %，{heal} 治疗 + 护盾，{gk} 一塔前 gank 次数，
# {tshare} 承伤占比 %，{cc} 控制秒数，{min} 对局分钟，{place} 斗魂名次，{dmgk} 伤害（k）
T = (
    # ---- MVP · 赢
    ("mvp_win", "这把你带的，其他人记得道谢。", "You carried. They owe you thanks."),
    ("mvp_win", "{k}/{d}/{a}，队友跟着走就行。", "{k}/{d}/{a}. Team just followed."),
    ("mvp_win", "手感在线，对面下把先禁你。", "Hot hands. They'll ban you next."),
    ("mvp_win", "带着四个人把水晶推了，辛苦。", "Dragged four players to the Nexus."),
    ("mvp_win", "该杀的杀，该活的活，教科书。", "Kill, survive, repeat. Textbook."),
    ("mvp_win", "剧本是你写的，别人演配角。", "Your script. Everyone else: extras."),
    ("mvp_win", "从头压到尾，对面没敢想翻盘。", "Ahead all game. No comeback allowed."),
    ("mvp_win", "全票最佳，评委席没人反对。", "Best on the team. Nobody objected."),
    # ---- MVP · 输
    ("mvp_lose", "{k}/{d}/{a} 还是输了，不赖你。", "{k}/{d}/{a}, still lost. Not on you."),
    ("mvp_lose", "一根针缝不住四个窟窿。", "One needle can't patch four holes."),
    ("mvp_lose", "尽力了，赛后清点一下队友。", "Did your part. Audit the teammates."),
    ("mvp_lose", "拉满也带不动，这局算工伤。", "Maxed out, still lost. Work injury."),
    ("mvp_lose", "你在打比赛，队友在体验生活。", "You came to play. They toured."),
    ("mvp_lose", "一拖四没拖动，腰还好吗？", "Tried to carry four. How's the back?"),
    # ---- 垫底 · 赢
    ("bottom_win", "赢了，主要靠队友，躺得安详。", "A win, courtesy of the other four."),
    ("bottom_win", "恭喜上分，贡献是没有掉线。", "Your contribution: staying online."),
    ("bottom_win", "垫底也能赢，队友是真的强。", "Last on the team, won anyway. Nice."),
    ("bottom_win", "跟着大部队走，走着走着赢了。", "Followed the group into a win."),
    ("bottom_win", "胜利有你一份，最小的那份。", "You get a share. The smallest one."),
    ("bottom_win", "队友带飞，你负责系好安全带。", "They flew. You wore the seatbelt."),
    ("bottom_win", "{k}/{d}/{a} 也能赢，划算。", "{k}/{d}/{a} and a win. Great value."),
    # ---- 垫底 · 输
    ("bottom_lose", "{k}/{d}/{a}，对面打野想加你。", "{k}/{d}/{a}. Their jungler says hi."),
    ("bottom_lose", "全队最低，这口锅尺寸刚好。", "Lowest on the team. The blame fits."),
    ("bottom_lose", "和对面的配合比和队友默契。", "Better synergy with their team."),
    ("bottom_lose", "输了不全怪你，但你出了大力。", "Not all on you. You helped a lot."),
    ("bottom_lose", "下把换位置或换英雄，或都换。", "New role or new champ. Or both."),
    ("bottom_lose", "都尽力了，你的方向不太一样。", "Everyone tried. You, the other way."),
    ("bottom_lose", "像在给对面上新手教程。", "Played like their tutorial bot."),
    ("bottom_lose", "短板找到了，量了一下，是你。", "Found the weak seam. It's you."),
    # ---- 最强一维：夸
    ("best_kda", "KDA {kda}，进场收割出场干净。", "{kda} KDA. In clean, out cleaner."),
    ("best_kda", "{k} 杀 {d} 死，这账算得明白。", "{k} kills, {d} deaths. Good math."),
    ("best_kda", "每波都有你，每波你都活着。", "In every fight, alive after each."),
    ("best_dmg", "全队 {share}% 的伤害是你打的。", "{share}% of team damage was yours."),
    ("best_dmg", "对面血条见了你自觉变短。", "Their HP bars shrank on sight."),
    ("best_dmg", "技能没白放，下下打在人身上。", "Nothing wasted. Every spell landed."),
    ("best_tank", "技能全吃了还没死，标准前排。", "Ate every spell, lived. Frontline."),
    ("best_tank", "对面的技能都交给你保管了。", "They gave you every cooldown."),
    ("best_tank", "脸接技能还能走回家，皮厚。", "Face-tanked it all, walked home."),
    ("best_farm", "分均 {cs} 刀，小兵见你绕路。", "{cs} CS a minute. Minions detour."),
    ("best_farm", "装备永远比对面早一件。", "Always one item ahead of them."),
    ("best_farm", "线上的钱没漏，野区的也没放过。", "Lane gold, jungle gold, all yours."),
    ("best_support", "哪里打架哪里有你，参团 {kp}%。", "Every fight had you in it. {kp}% KP."),
    ("best_support", "队友被抓时，你总在路上。", "Lane dived? You were on the way."),
    ("best_support", "三条路都去过，都记你的好。", "All three lanes remember you fondly."),
    ("best_cc", "控制链接上了，对面动弹不得。", "CC chain held. They couldn't move."),
    ("best_cc", "你一出手，对面就原地罚站。", "You press a key, someone stops."),
    ("best_cc", "先手找得准，团战从你开始赢。", "Clean engages won those fights."),
    ("best_map", "眼位铺满地图，对面打野裸奔。", "Wards everywhere. No hiding spots."),
    ("best_map", "龙坑像你家后院，想进就进。", "The dragon pit was your backyard."),
    ("best_map", "资源团次次在场，一个没丢。", "At every objective. None given up."),
    ("best_survive", "全场只倒 {d} 次，命比谁都硬。", "Only {d} deaths. Hard to kill."),
    ("best_survive", "对面抓你抓得很没成就感。", "Ganking you was a waste of time."),
    ("best_survive", "该走就走，绝不多送，稳。", "Left on time. Donated nothing."),
    # ---- 最弱一维：损
    ("worst_kda", "{k}/{d}/{a}，这战绩别截图。", "{k}/{d}/{a}. Don't screenshot it."),
    ("worst_kda", "死的次数比杀的还勤快。", "Better at dying than at killing."),
    ("worst_kda", "打架第一个到，也第一个倒。", "First into fights, first out too."),
    ("worst_dmg", "伤害只占 {share}%，在刮痧吗？", "{share}% of team damage. A massage?"),
    ("worst_dmg", "技能是不是都放给小兵了？", "Did every spell go into minions?"),
    ("worst_dmg", "打了一整局，对面血条没感觉。", "Their HP bars barely noticed you."),
    ("worst_tank", "团战站得比后排还靠后。", "Stood behind the backline."),
    ("worst_tank", "一下都不肯挨，队友替你挨了。", "Took no hits. Your team took them."),
    ("worst_tank", "前排空着，你在后面看得认真。", "Frontline empty. You watched it."),
    ("worst_farm", "分均 {cs} 刀，小兵寿终正寝。", "{cs} CS/min. Minions died old."),
    ("worst_farm", "对面两件套了，你还在攒首件。", "They had two items. You had hopes."),
    ("worst_farm", "补刀漏的比补的多，全靠工资。", "Missed more CS than you hit."),
    ("worst_support", "参团 {kp}%，打架的时候你在哪？", "{kp}% KP. Where were you in fights?"),
    ("worst_support", "全程单机，网线倒是没断。", "Single-player mode, good ping."),
    ("worst_support", "团战打完你才到，来收尸的？", "Arrived after the fight. Cleanup?"),
    ("worst_cc", "控制技能全放给空气了。", "The air ate most of your CC."),
    ("worst_cc", "对面全程自由活动，没人管。", "They roamed free. Nobody stopped it."),
    ("worst_cc", "控制是打算留到下把用？", "Saving the CC for next game?"),
    ("worst_map", "饰品栏是摆着好看的吗？", "Is the trinket slot decoration?"),
    ("worst_map", "一个眼都舍不得，全队摸黑打。", "Zero wards. Team played in the dark."),
    ("worst_map", "龙和先锋刷了几轮，你都没到。", "Dragons spawned. You never came."),
    ("worst_survive", "{d} 次阵亡，读秒够泡碗面了。", "{d} deaths. Timers add up to lunch."),
    ("worst_survive", "泉水的地板都被你躺热了。", "You kept the fountain floor warm."),
    ("worst_survive", "黑屏 {dead} 分钟，观战视角很熟。", "{dead} min gray screen. Nice view?"),
    # ---- 本局事实
    ("f_deaths", "{d} 次阵亡，对面打野靠你发家。", "{d} deaths. Their jungler got rich."),
    ("f_deaths", "{d} 次阵亡，泉水给你留了床位。", "{d} deaths. The fountain kept a bed."),
    ("f_deaths", "倒了 {d} 次，复活点比线上熟。", "{d} deaths. Spawn is home now."),
    ("f_deaths", "送了 {d} 次，对面该给你分红。", "{d} deaths. Ask them for a cut."),
    ("f_deathless", "零死亡，对面连你衣角都没摸到。", "Deathless. They never touched you."),
    ("f_deathless", "{k}/0/{a}，一次没倒，稳得离谱。", "{k}/0/{a}. Not one death. Unreal."),
    ("f_deathless", "全程没黑过屏，泉水只回过城。", "Never saw the gray screen once."),
    ("f_kp_low", "参团 {kp}%，这局你在打单机。", "{kp}% KP. A single-player game?"),
    ("f_kp_low", "队友打团，你在别处补兵。", "Team fought. You farmed elsewhere."),
    ("f_kp_low", "五个人的游戏，你玩成了一个人。", "Five-player game, played solo."),
    ("f_kp_high", "参团 {kp}%，哪波都少不了你。", "{kp}% KP. No fight without you."),
    ("f_kp_high", "人头助攻全有份，劳模。", "In on every kill. Model worker."),
    ("f_share_high", "{share}% 的伤害你包了，队友省心。", "{share}% of the damage. Team relaxed."),
    ("f_share_high", "伤害一个人打了快一半。", "Nearly half the damage, alone."),
    ("f_share_high", "队友负责喊，你负责打。", "They made calls. You made damage."),
    ("f_share_low", "核心位伤害 {share}%，核心在哪？", "{share}% damage from a carry role?"),
    ("f_share_low", "这输出，辅助看了都想换位置。", "Even the support wants your role."),
    ("f_share_low", "伤害垫底的核心，装备白出了。", "Carry items, support damage."),
    ("f_tank_share", "全队 {tshare}% 的伤害是你扛的。", "Took {tshare}% of the team's beating."),
    ("f_tank_share", "技能都往你身上招呼，你还站着。", "Every spell aimed at you. Still up."),
    ("f_cs_lead", "对线压了 {lcs} 刀，线权归你。", "+{lcs} CS in lane. You owned it."),
    ("f_cs_lead", "对线把对面压得只能喝经验。", "Lane opponent lived on XP alone."),
    ("f_cs_behind", "对线被压 {lcs} 刀，塔下很忙吧。", "{lcs} CS behind in lane. Rough."),
    ("f_cs_behind", "对线期补刀让对面笑出了声。", "Your lane CS made them smile."),
    ("f_vision_low", "视野全靠队友，饰品忘了按？", "Vision by teammates. Trinket key?"),
    ("f_vision_low", "眼位稀缺，草丛里全是惊喜。", "Few wards. Every bush a surprise."),
    ("f_obj_high", "资源团参与 {obj}%，龙见你就躺。", "{obj}% at objectives. Dragons fold."),
    ("f_obj_high", "龙和先锋像是按你的日程刷的。", "Objectives spawned on your schedule."),
    ("f_obj_low", "龙团总缺个打野，惩戒留着过年？", "Dragon fights missed a jungler."),
    ("f_obj_low", "资源参与 {obj}%，野区上班不打卡。", "{obj}% at objectives. Clocked out?"),
    ("f_gank", "一塔前抓了 {gk} 次，线上都记得。", "{gk} early ganks. Lanes remember."),
    ("f_gank", "前期到处串门，三路都受益。", "Early visits paid off in every lane."),
    ("f_roam_death", "游走是好事，别总死在半路。", "Roaming is good. Dying midway, less."),
    ("f_roam_death", "出门支援，人没到，先阵亡了。", "Left to help, died on the way."),
    ("f_lane_lost", "对线赢了，然后呢？", "Won lane. And then?"),
    ("f_lane_lost", "线上优势很大，可惜没带回家。", "Big lane lead, never brought home."),
    ("f_zero_kill", "零击杀打完全场，和平主义者。", "Zero kills all game. A pacifist."),
    ("f_zero_kill", "人头数是零，慈善局打满全场。", "0 kills. Charity work, full game."),
    ("f_stomp", "{min} 分钟结束，对面没来得及打。", "Over in {min} min. They barely played."),
    ("f_stomp", "速战速决，这局像在赶时间。", "Quick work. Somewhere to be?"),
    ("f_heal", "奶量 {heal}，队友血条你来续。", "{heal} healed. Team HP on you."),
    ("f_heal", "治疗量够把全队再奶活一遍。", "Enough healing to revive the team."),
    ("f_cc", "控了对面 {cc} 秒，够他们泡杯茶。", "{cc}s of CC. Time for their tea."),
    ("f_cc", "对面一半时间在看自己被控。", "They spent half the game stunned."),
    ("f_penta", "五杀到手，这局可以直接收藏。", "Pentakill. Save this replay."),
    ("f_quadra", "四杀，差一个，够讲一星期。", "Quadra. One short, still a story."),
    ("f_triple", "三杀拿了不止一回，手很热。", "Multiple triples. Hands on fire."),
    ("f_afk", "人在泉水，心在别处。", "Body in fountain, mind elsewhere."),
    ("f_afk", "这局缺席，下把记得上线。", "Absent this game. Show up next."),
    ("f_afk", "挂机一局，队友多打了一份工。", "AFK. The team covered your shift."),
    # ---- 分路（峡谷）
    ("role_TOP_good", "上路这座岛，你守得很稳。", "Top island held. Well guarded."),
    ("role_TOP_good", "对线到团战都靠得住的上单。", "Solid top, lane to teamfight."),
    ("role_TOP_bad", "上路成了对面的提款机。", "Top lane became their ATM."),
    ("role_TOP_bad", "上路失守，对面上单横着走。", "Top lost. Their top walked freely."),
    ("role_JUNGLE_good", "野区节奏带得好，三路都舒服。", "Good pathing. All lanes felt it."),
    ("role_JUNGLE_good", "该抓的抓，该控的控，明白人。", "Right ganks, right objectives."),
    ("role_JUNGLE_bad", "打野全程刷野，线上自生自灭。", "Full clears all game. Lanes alone."),
    ("role_JUNGLE_bad", "野区被反了个遍，节奏全无。", "Jungle invaded, tempo gone."),
    ("role_MIDDLE_good", "中路压得住，还能两边游走。", "Won mid and roamed both sides."),
    ("role_MIDDLE_good", "中路这根轴，你稳稳撑住了。", "Mid was the axle. You held it."),
    ("role_MIDDLE_bad", "中路被打穿，两边跟着遭殃。", "Mid collapsed. Sides paid for it."),
    ("role_MIDDLE_bad", "中单全程隐身，对面随便游。", "Invisible mid. Theirs roamed free."),
    ("role_BOTTOM_good", "下路发育拉满，团战准时接管。", "Farmed up, took over on schedule."),
    ("role_BOTTOM_good", "输出位站得稳，伤害打得足。", "Safe position, full damage."),
    ("role_BOTTOM_bad", "下路被压出经验区，后期没你。", "Zoned off XP bot. No late game."),
    ("role_BOTTOM_bad", "射手全程在逃，输出环境为零。", "Carry ran all game. Zero uptime."),
    ("role_UTILITY_good", "辅助做得到位，下路才打得顺。", "Bot lane was easy thanks to you."),
    ("role_UTILITY_good", "开团保人都在线，放心辅助。", "Engage and peel both on point."),
    ("role_UTILITY_bad", "辅助全程游离，射手独自成长。", "Support wandered. Carry grew alone."),
    ("role_UTILITY_bad", "保人没保住，开团没开到。", "No peel landed, no engage found."),
    # ---- 中游
    ("mid_win", "中规中矩，赢了就好。", "Did the job. A win is a win."),
    ("mid_win", "没拖后腿，也没抢戏，稳。", "No drag, no spotlight. Steady."),
    ("mid_win", "不功不过，胜利照单全收。", "Nothing flashy. Win collected."),
    ("mid_win", "存在感一般，好在方向没错。", "Quiet game, right direction."),
    ("mid_win", "该到的都到了，赢得踏实。", "Showed up where needed. Solid win."),
    ("mid_win", "打得不亮眼，但这局不缺你。", "Not flashy, still needed."),
    ("mid_lose", "打得还行，离翻盘差一口气。", "Decent. One step from a comeback."),
    ("mid_lose", "不是你的锅，也没到背功的份。", "Not your fault, not your credit."),
    ("mid_lose", "中游水平，输得不冤也不亏。", "Mid-table game. Fair loss."),
    ("mid_lose", "尽了本分，这局缺的不是你。", "Did your part. Others were missing."),
    ("mid_lose", "没犯大错，可惜也没出奇迹。", "No big errors, no miracles."),
    ("mid_lose", "输了，你这份答卷勉强及格。", "A loss. Your paper barely passed."),
    # ---- 大乱斗
    ("aram_dmg", "大乱斗伤害王，技能没停过。", "ARAM damage king. Never stopped."),
    ("aram_dmg", "桥上数你最吵，伤害也最高。", "Loudest on the bridge. Top damage."),
    ("aram_tank", "肚子装过全队，前排沙包合格。", "Soaked it all. Proper frontline."),
    ("aram_low", "桥这么窄，伤害还能打这么少。", "Narrow bridge, damage still missed."),
    ("aram_mid", "桥上混战一局，戏份中等。", "A bridge brawl. Medium screen time."),
    ("aram_mid", "雪球扔了不少，命中看缘分。", "Many snowballs. Hits by luck."),
    ("aram_deaths", "倒了 {d} 次，桥头成了打卡点。", "{d} deaths. Bridge check-in point."),
    ("aram_deaths", "复活就冲，冲了就倒，循环。", "Respawn, charge, die. Repeat."),
    # ---- 斗魂竞技场
    ("arena_first", "一路赢到底，决赛都没悬念。", "Won every round. No suspense."),
    ("arena_first", "这把斗魂，你们俩说了算。", "This arena belonged to you two."),
    ("arena_top", "活到后半程，输出大半是你的。", "Deep run, mostly your damage."),
    ("arena_top", "带着队友走到后面，辛苦了。", "Carried the duo deep. Good work."),
    ("arena_mid", "走到半程稳了，再往上差点增幅。", "Solid run. One augment short."),
    ("arena_mid", "不上不下，这把增幅没选对。", "Mid finish. Wrong augments?"),
    ("arena_low", "早早出局，这把下班真早。", "Out early. Short shift today."),
    ("arena_low", "没撑过几轮，下把换个组合。", "Out early. Try a new combo."),
    ("arena_carried", "队友在打，你在旁边加油。", "Partner fought. You cheered."),
    # ---- 兜底
    ("any", "一局平淡的比赛，平淡的发挥。", "Plain game, plain performance."),
    ("any", "像没来过，结算上倒是有你。", "Barely seen, yet on the scoreboard."),
    ("any", "回放看了一遍，没找到镜头。", "Replay checked. No highlights."),
    ("any", "没出彩，也没出错，过。", "Nothing great, nothing broken."),
    ("any", "这局的你，主打一个陪伴。", "This game you provided company."),
    ("any", "表现中等，记忆点有待开发。", "Average. Memorable parts pending."),
)
POOLS: dict = {}
for _i, (_pool, _zh, _en) in enumerate(T):
    POOLS.setdefault(_pool, []).append(_i)


# ---------------------------------------------------------------- 上下文
def _sub(p, mid):
    for rows in (getattr(p, "subs", None) or {}).values():
        for row in rows:
            if row[0] == mid:
                return float(row[1])
    return None


def player_context(p, rep) -> dict:
    """PlayerLine + Report → 模板要用的本局事实（只有游戏内数据）。"""
    from . import postgame as P
    m = rep.score8 or {}
    na = set(m.get("na") or ())
    team = P.squad(rep) if p in P.squad(rep) else [q for q in rep.players if q.team == p.team]
    dims = {k: int(v) for k, v in (p.six or {}).items() if k not in na}
    order = sorted(dims, key=lambda k: (-dims[k], DIM_ORDER.index(k) if k in DIM_ORDER else 9))
    td = sum(q.damage for q in team) or 1.0
    tt = sum(q.taken + q.mitigated for q in team) or 1.0
    tk = sum(q.kills for q in team)
    mins = max(1.0, float(rep.length or 0) / 60.0)
    rated = P.rated(rep)
    n = len(team)
    scored = [q for q in team if not getattr(q, "afk", False)]
    low = min((q.total for q in scored), default=0.0)
    return {
        "key": p.key, "name": p.name, "champion": p.champion, "role": getattr(p, "role", "") or "",
        "win": bool(p.win), "mvp": bool(p.mvp), "afk": bool(getattr(p, "afk", False)), "rated": rated,
        "total": float(p.total or 0), "grank": int(getattr(p, "grank", 0) or 0), "n": n,
        "bottom": rated and n >= 3 and not p.mvp and p.total <= low + 1e-9,
        "k": p.kills, "d": p.deaths, "a": p.assists, "kda": (p.kills + p.assists) / max(1, p.deaths),
        "best": order[0] if order else "", "worst": order[-1] if len(order) > 1 else "", "dims": dims,
        "share": p.damage / td, "tshare": (p.taken + p.mitigated) / tt, "kp": min(1.0, (p.kills + p.assists) / tk) if tk else 0.0,
        "team_kills": tk, "cs": p.cs / mins, "dead": P.dead_time(p, rep) / 60.0, "mins": mins,
        "damage": float(p.damage or 0), "heal": float(p.heal_team or 0), "cc": float(p.cc or 0),
        "pentas": p.pentas, "quadras": p.quadras, "triples": p.triples,
        "lane_cs": _sub(p, "lane_cs"), "lane_adv": _sub(p, "lane_adv"), "obj": _sub(p, "obj_part"),
        "roam_death": _sub(p, "roam_death"), "vis": next((r[2] for r in (p.subs or {}).get("map", []) if r[0] == "vis_pm"), None),
        "ganks": sum(v for z, v in (getattr(p, "gank_lanes", None) or {}).items() if z != "OBJ"),
        "place": int(getattr(p, "place", 0) or 0), "teams": len({(q.sub or q.team) for q in rep.players}) if rep.mode == "CHERRY" else 2,
    }


def game_context(rep, lang: str = "zh") -> dict:
    m = rep.score8 or {}
    return {"lang": "zh" if str(lang).startswith("zh") else "en", "game_id": rep.game_id, "mode": rep.mode or "",
            "profile": m.get("profile") or "sr", "win": bool(rep.win), "mins": float(rep.length or 0) / 60.0, "used": set()}


def _values(c: dict) -> dict:
    """模板占位符的值（都是游戏内的原始数据；短评里不写评分和名次）。"""
    return {"k": c["k"], "d": c["d"], "a": c["a"], "kda": f"{c['kda']:.1f}", "share": round(c["share"] * 100),
            "kp": round(c["kp"] * 100), "cs": f"{c['cs']:.1f}", "dead": round(c["dead"]),
            "lcs": abs(round(c["lane_cs"] or 0)), "obj": round((c["obj"] or 0) * 100),
            "heal": f"{c['heal'] / 1000:.1f}k" if c["heal"] >= 1000 else str(round(c["heal"])), "gk": c["ganks"],
            "tshare": round(c["tshare"] * 100), "cc": round(c["cc"]), "min": round(c["mins"]), "place": c["place"],
            "dmgk": f"{c['damage'] / 1000:.1f}k"}


# ---------------------------------------------------------------- 挑模板
def _fact_pools(c: dict, g: dict) -> tuple[list, list]:
    """(正面事实池, 负面事实池)。"""
    pos, neg = [], []
    sr = g["profile"] == "sr"
    if c["pentas"]:
        pos.append("f_penta")
    elif c["quadras"]:
        pos.append("f_quadra")
    elif c["triples"] >= 2:
        pos.append("f_triple")
    if c["d"] == 0 and c["k"] + c["a"] >= 5 and c["mins"] >= 12:
        pos.append("f_deathless")
    if c["d"] >= 10 or (c["d"] >= 8 and c["d"] / c["mins"] >= 0.33):
        neg.append("aram_deaths" if g["profile"] == "aram" else "f_deaths")
    if g["profile"] != "arena":
        if c["team_kills"] >= 15 and c["kp"] < 0.30:
            neg.append("f_kp_low")
        if c["team_kills"] >= 15 and c["kp"] >= 0.80:
            pos.append("f_kp_high")
        if c["share"] >= 0.38:
            pos.append("f_share_high")
        if c["tshare"] >= 0.38 and c["d"] / c["mins"] < 0.3:
            pos.append("f_tank_share")
    if sr:
        if c["role"] in ("MIDDLE", "BOTTOM") and c["share"] < 0.15:
            neg.append("f_share_low")
        if c["lane_cs"] is not None and c["lane_cs"] >= 25:
            pos.append("f_cs_lead")
        if c["lane_cs"] is not None and c["lane_cs"] <= -25:
            neg.append("f_cs_behind")
        if c["role"] in ("UTILITY", "JUNGLE") and c["vis"] is not None and c["vis"] < 0.25:
            neg.append("f_vision_low")
        if c["role"] == "JUNGLE" and c["obj"] is not None:
            if c["obj"] >= 0.85:
                pos.append("f_obj_high")
            elif c["obj"] <= 0.35:
                neg.append("f_obj_low")
        if c["role"] in ("JUNGLE", "UTILITY", "MIDDLE") and c["ganks"] >= 5:
            pos.append("f_gank")
        if (c["roam_death"] or 0) >= 2.5:
            neg.append("f_roam_death")
        if not c["win"] and (c["lane_adv"] or 0) >= 1500:
            neg.append("f_lane_lost")
        if c["k"] == 0 and c["role"] in ("TOP", "JUNGLE", "MIDDLE", "BOTTOM") and c["mins"] >= 15:
            neg.append("f_zero_kill")
        if c["win"] and g["mins"] < 20:
            pos.append("f_stomp")
    if c["heal"] >= 12000:
        pos.append("f_heal")
    if c["cc"] >= 90:
        pos.append("f_cc")
    return pos, neg


def pools_for(c: dict, g: dict) -> list:
    """[(池, 权重)]，按这个人这一局的身份和事实；越靠前越贴切（挑的时候按权重随机，但同一局同一人结果固定）。"""
    if c["afk"]:
        return [("f_afk", 1)]
    if not c["rated"]:
        return [("any", 1)]
    pos, neg = _fact_pools(c, g)
    prof = g["profile"]
    best, worst = c["best"], c["worst"]
    hi = c["total"] >= 58
    lo = c["total"] <= 45
    out: list = []
    if prof == "arena" and c["place"]:
        half = max(2, c["teams"] // 2)
        if c["place"] == 1:
            out.append(("arena_first", 4))
        elif c["place"] <= half:
            out.append(("arena_top" if c["share"] >= 0.3 or c["mvp"] else "arena_mid", 3))
        else:
            out.append(("arena_low", 3))
        if c["share"] < 0.22 and c["n"] >= 2:
            out.append(("arena_carried", 3))
    if prof == "aram":
        if best == "dmg" and (c["mvp"] or hi):
            out.append(("aram_dmg", 3))
        if best == "tank" and not lo:
            out.append(("aram_tank", 3))
        if c["share"] < 0.12:
            out.append(("aram_low", 3))
        if not hi and not lo:
            out.append(("aram_mid", 2))
    if c["mvp"]:
        out += [(p, 3) for p in pos]
        out.append(("mvp_win" if c["win"] else "mvp_lose", 4))
        if best:
            out.append((f"best_{best}", 2))
    elif c["bottom"]:
        out += [(p, 4) for p in neg]
        out.append(("bottom_win" if c["win"] else "bottom_lose", 4))
        if worst:
            out.append((f"worst_{worst}", 3))
    elif hi:
        out += [(p, 3) for p in pos]
        if best:
            out.append((f"best_{best}", 3))
        if prof == "sr" and c["role"]:
            out.append((f"role_{c['role']}_good", 2))
    elif lo:
        out += [(p, 3) for p in neg]
        if worst:
            out.append((f"worst_{worst}", 3))
        if prof == "sr" and c["role"]:
            out.append((f"role_{c['role']}_bad", 2))
    else:
        out += [(p, 3) for p in pos + neg]
        out.append(("mid_win" if c["win"] else "mid_lose", 2))
        if best and c["dims"].get(best, 0) >= 65:
            out.append((f"best_{best}", 2))
        if worst and c["dims"].get(worst, 100) <= 35:
            out.append((f"worst_{worst}", 2))
    out.append(("any", 0.2))
    return [(p, w) for p, w in out if p in POOLS]


def render(i: int, c: dict, lang: str) -> str:
    _pool, zh, en = T[i]
    return (zh if lang == "zh" else en).format(**_values(c))


class Provider:
    name = "base"
    slow = False            # True = 要联网 / 可能要等：assign() 放到后台线程里跑，发送方按 WAIT_S / EDIT_S 等

    def generate(self, game_ctx: dict, player_ctx: dict, tone: str = "roast") -> str:
        raise NotImplementedError


class TemplateProvider(Provider):
    name = "template"

    def pick(self, game_ctx: dict, player_ctx: dict) -> int:
        used = game_ctx.setdefault("used", set())
        lang = game_ctx.get("lang") or "zh"
        rng = random.Random(f"{game_ctx.get('game_id')}|{player_ctx.get('key')}")
        fits = lambda i: len(render(i, player_ctx, lang)) <= MAX_LEN[lang]          # noqa: E731
        cands = []
        for pool, w in pools_for(player_ctx, game_ctx):
            for i in POOLS[pool]:
                if i not in used and fits(i):
                    cands.append((i, w))
        if not cands:                                  # 这个人能用的都被别人用了 / 都超长：从没用过的通用模板里拿
            cands = [(i, 1) for i in POOLS["any"] + POOLS["mid_win"] + POOLS["mid_lose"] if i not in used] or [(POOLS["any"][0], 1)]
        tot = sum(w for _i, w in cands)
        x = rng.random() * tot
        for i, w in cands:
            x -= w
            if x <= 0:
                break
        used.add(i)
        return i

    def generate(self, game_ctx: dict, player_ctx: dict, tone: str = "roast") -> str:
        return render(self.pick(game_ctx, player_ctx), player_ctx, game_ctx.get("lang") or "zh")


class AIProvider(Provider):
    """给以后的模型生成留的接口。2.1.0 不联网、不读任何 key：永远返回空串，调用方退回模板。
    实现时：把 game_ctx / player_ctx（都是游戏内数据）和 tone 组织成提示词（`prompt()`），返回一句话；
    `game_ctx["retry"]` 为真 = 上一句超长，请重写得更短。超长 / 为空 / 出错都由 `generate()` 兜底。"""
    name = "ai"

    def generate(self, game_ctx: dict, player_ctx: dict, tone: str = "roast") -> str:
        return ""


def prompt(lang: str = "zh") -> str:
    """给模型的固定要求（ui-spec §2.6；宁可生成时就限长）。"""
    if str(lang).startswith("zh"):
        return (f"给每位队友各写一句不超过 {PROMPT_LEN['zh']} 个汉字的赛后短评，一句话、一个句号，不用 emoji、不用 @、不带网址、"
                "不写玩家名、不写分数和名次数字；损友语气，可以玩梗，不骂人、不涉及外貌 / 地域 / 性别 / 家人；只说本局表现；"
                "每人一句，返回 JSON 数组，顺序与输入的 puuid 一致。")
    return (f"Write one post-game line per teammate, at most {PROMPT_LEN['en']} characters each: one sentence, no emoji, no @, "
            "no URLs, no player names, no scores or rank numbers. Tone: a friend roasting a friend; no insults, nothing about "
            "looks, origin, gender or family; only this game's play. One per player, as a JSON array in input puuid order.")


PROVIDERS = {"template": TemplateProvider, "ai": AIProvider}
_provider_name = "template"


def set_provider(name: str) -> None:
    """设置里的 `commentary_provider`；认不出的名字按 template。"""
    global _provider_name
    _provider_name = name if name in PROVIDERS else "template"


CUT = "。！？；，.!?;,"                     # 分句标点：超长时在这里截
SENT_END = "。！？.!?"
_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.I)
_MENTION_RE = re.compile(r"@everyone|@here|<[@#][!&]?\d+>|<a?:\w+:\d+>|@")
_EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍\U000E0020-\U000E007F]")


def _lang(lang) -> str:
    return "zh" if str(lang or "").startswith("zh") else "en"


def scrub(s, name: str = "") -> str:
    """清洗（ui-spec §2.6，顺序固定）：① 换行 → 空格、连续空白合一；② 删除 emoji、URL、@ 提及、自定义表情；
    ③ 句首是这名玩家的名字 + 冒号 / 逗号 → 删掉（名字已经在同一行）。不截断、不转义。"""
    s = " ".join(str(s or "").split())
    s = _EMOJI_RE.sub("", _MENTION_RE.sub("", _URL_RE.sub("", s)))
    s = " ".join(s.split())
    nm = str(name or "").split("#")[0].strip()
    if nm and s.lower().startswith(nm.lower()):
        rest = s[len(nm):].lstrip()
        if rest[:1] in "：:，,、":
            s = rest[1:].lstrip()
    return s


def cut(s: str, limit: int) -> str:
    """超过 limit 个字符 → 在上限内最后一个分句标点处截（句末标点保留，逗号类去掉）；没有、或截完不足 5 个字 → 硬截到
    limit − 1 加 …。"""
    if len(s) <= limit:
        return s
    head = s[:limit]
    k = max(head.rfind(c) for c in CUT)
    if k >= 4:
        return head[:k + 1] if head[k] in SENT_END else head[:k].rstrip()
    return s[:limit - 1].rstrip() + "…"


def clean_comment(s, lang: str = "zh", name: str = "") -> str:
    """一句短评的清洗 + 限长（中文 18 / 其他 36）。Markdown 转义不在这里做（图里画原文；进 Discord 文字时由
    postgame.md_escape 转义）。"""
    lang = _lang(lang)
    s = scrub(s, name)
    if len(s) > MAX_LEN[lang]:
        log.warning("短评超过 %d 个字符，已截断", MAX_LEN[lang])
        s = cut(s, MAX_LEN[lang])
    return s


def generate(game_ctx: dict, player_ctx: dict, tone: str = "roast") -> str:
    """一句短评（已清洗，≤ MAX_LEN）。选中的 provider 超长 → 让它重写一次 → 仍超长 → 截断；给不出来（空 / 抛异常）→ 模板。"""
    tone = tone if tone in TONES else "roast"
    lang = _lang(game_ctx.get("lang"))
    name = player_ctx.get("name") or ""
    if _provider_name != "template":
        try:
            prov = PROVIDERS[_provider_name]()
            s = scrub(prov.generate(game_ctx, player_ctx, tone), name)
            if len(s) > MAX_LEN[lang]:
                s = scrub(prov.generate(dict(game_ctx, retry=True), player_ctx, tone), name) or s
        except Exception:
            log.info("短评 provider %s 出错，改用模板", _provider_name, exc_info=True)
            s = ""
        if s:
            game_ctx["by"] = _provider_name
            return clean_comment(s, lang)
    return clean_comment(TemplateProvider().generate(game_ctx, player_ctx, tone), lang, name)


def eligible(rep) -> list:
    """本局有短评的人：我们这一队（斗魂 = 我方小队）里计分的真人。重开 / 没评分的局 → []。按 MVP、总分排（先挑模板的先后）。"""
    from . import postgame as P
    if not P.rated(rep) or (rep.score8 or {}).get("remake"):
        return []
    ps = [p for p in P.squad(rep) if not getattr(p, "afk", False) and not getattr(p, "bot", False)]
    return sorted(ps, key=lambda p: (not p.mvp, -float(p.total or 0)))


def _fill(rep, tone: str, state: dict) -> None:
    ps = eligible(rep)
    ctxs = [(p, player_context(p, rep)) for p in ps]
    by = "template"
    for lang in ("zh", "en"):
        g = game_context(rep, lang)
        state[lang] = {p.key: s for p, s in ((p, generate(g, c, tone)) for p, c in ctxs) if s}
        by = g.get("by") or by
    state["by"] = by                     # 实际出句的 provider（只进读屏替代文字的前缀与日志；可见文字里不署名）
    have = min(len(state["zh"]), len(state["en"]))
    state["status"] = "ok" if have >= len(ps) else ("partial" if have else "failed")
    state["at"] = time.time()
    for p in rep.players:
        p.comment = state["zh"].get(p.key, "")


_PENDING: dict = {}


def assign(rep, tone: str = "roast") -> dict:
    """给本局有短评的人（`eligible`）各生成中英一句，写到 `rep.comments`：
    {"zh": {key: 句}, "en": {key: 句}, "by": provider, "status": "ok" | "partial" | "pending" | "failed" | "late", "at": 到达时刻}
    和 `p.comment`（中文）。快的 provider 当场出句；慢的（`Provider.slow`）放后台线程，先返回 status = "pending"，
    发送方用 `wait()` 等。"""
    state: dict = {"zh": {}, "en": {}, "by": "template", "status": "pending", "at": 0.0}
    rep.comments = state
    for p in rep.players:
        p.comment = ""
    slow = bool(getattr(PROVIDERS.get(_provider_name, TemplateProvider), "slow", False))
    if not slow:
        _fill(rep, tone, state)
        return state
    done = threading.Event()
    _PENDING[id(state)] = done            # 事件不放进 rep.comments（那份字典会被复制 / 存盘）

    def run():
        try:
            _fill(rep, tone, state)
        except Exception:
            log.warning("短评生成出错", exc_info=True)
            state["status"] = "failed"
        finally:
            done.set()
            _PENDING.pop(id(state), None)
    threading.Thread(target=run, name="commentary", daemon=True).start()
    return state


def wait(rep, timeout: float = WAIT_S) -> bool:
    """等后台的短评最多 timeout 秒。返回 True = 已经有结果（成功或失败都算），False = 还在等。"""
    st = getattr(rep, "comments", None) or {}
    ev = _PENDING.get(id(st))
    if ev is None or st.get("status") != "pending":
        return True
    return bool(ev.wait(max(0.0, timeout)))


def status(rep, on: bool = True) -> str:
    """规格的 `comments.status`：off（设置关）/ ok / partial / pending / failed / late。"""
    if not on:
        return "off"
    return str((getattr(rep, "comments", None) or {}).get("status") or "failed")
