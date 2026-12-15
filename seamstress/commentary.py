"""本局一句话评价（2.1.0 R210 rework）。每位玩家一句中文（≤ 40 字）+ 一句英文，Discord 战报和以后的语音播报读同一句。

接口：`generate(game_ctx, player_ctx, tone) -> str`（`Provider.generate` 同签名）。
- game_ctx：{"lang", "game_id", "mode", "profile", "win", "mins", "used": set()}——`used` 记本局已经用过的模板，保证一局内不重样；
- player_ctx：`player_context(p, rep)` 整理出的本局事实（名次、分路、最强 / 最弱维度、击杀死亡、伤害占比、参团率……）；
- tone：现在只有 "roast"（损友吐槽：夸 MVP、损垫底，其余按表现轻重拿捏）。

两个 provider，由设置 `commentary_provider` 选：
- "template"（默认）：下面 200 多条模板，按 身份（MVP / 垫底 / 中游）× 胜负 × 最强 / 最弱维度 × 分路 × 本局事实 × 模式 挑；
  同一局同一个人永远挑到同一句（按 game_id + 玩家 key 定种子），一局内不重复。
- "ai"：留的接口（`AIProvider`）。2.1.0 **不联网、不带任何 key**，直接返回空串 → 自动退回模板。以后接模型时只要实现
  `AIProvider.generate`，把 game_ctx / player_ctx 交给它即可。

文案边界：只说**这一局游戏里的表现**；不涉及现实身份、外貌、性别、地域，不用脏话和歧视性词汇。
"""
from __future__ import annotations

import logging
import random
import re

log = logging.getLogger(__name__)

MAX_ZH = 40
TONES = ("roast",)
DIM_ORDER = ("kda", "dmg", "tank", "farm", "support", "cc", "map", "survive")

# ---------------------------------------------------------------- 模板：(池, 中文, 英文)
# 占位符：{k} {d} {a} 击杀 / 死亡 / 助攻，{kda}，{share} 伤害占比 %，{kp} 参团率 %，{cs} 分均补刀，{dead} 黑屏分钟，
# {v} 该维度评分，{tot} 总分，{lcs} 对线期补刀差（绝对值），{obj} 资源参与率 %，{heal} 治疗 + 护盾，{gk} 一塔前 gank 次数，
# {tshare} 承伤占比 %，{cc} 控制秒数，{min} 对局分钟，{place} 斗魂名次，{dmgk} 伤害（k）
T = (
    # ---- MVP · 赢
    ("mvp_win", "这把是你带的，其他人记得说谢谢。", "You carried this one. The other four owe you a thank-you."),
    ("mvp_win", "{k}/{d}/{a}，队友只需要负责跟着走。", "{k}/{d}/{a}. All your team had to do was follow."),
    ("mvp_win", "全队最高 {tot} 分，赢得一点悬念都没有。", "Team-high {tot}. This one was never in doubt."),
    ("mvp_win", "今天手感在线，对面下把看到你要先禁人。", "Hands were warm today. They'll ban you next game."),
    ("mvp_win", "带着四个人把水晶推了，辛苦费记得收。", "Dragged four people to the Nexus. Send them the invoice."),
    ("mvp_win", "该杀的杀，该活的活，教科书就这么写。", "Killed who needed killing, lived when it mattered. Textbook."),
    ("mvp_win", "这局的剧本是你写的，别人都是配角。", "You wrote the script. Everyone else was supporting cast."),
    ("mvp_win", "MVP 没有争议，评委席全票通过。", "MVP, no debate. The panel voted unanimously."),
    ("mvp_win", "从头压到尾，对面连翻盘的念头都没敢有。", "Ahead from start to finish. They never even thought about a comeback."),
    ("mvp_win", "队友负责喊 666，你负责让他们有的喊。", "They spammed mastery emotes; you gave them a reason to."),
    # ---- MVP · 输
    ("mvp_lose", "{k}/{d}/{a} 还是输了，这把真不赖你。", "{k}/{d}/{a} and still a loss. This one isn't on you."),
    ("mvp_lose", "全队最高分，可惜一个人缝不住四个窟窿。", "Team-high score, but one needle can't patch four holes."),
    ("mvp_lose", "尽力了。建议赛后清点一下队友名单。", "You did your part. Maybe audit the friends list afterwards."),
    ("mvp_lose", "输出拉满也带不动，这局属于工伤。", "Maxed out and still couldn't carry. File it as a work injury."),
    ("mvp_lose", "虽败犹荣这四个字，这局只够发给你一个人。", "'Lost with honor' — only enough of that for one person."),
    ("mvp_lose", "你在打比赛，队友在体验生活。", "You were playing a match. The rest were sightseeing."),
    ("mvp_lose", "一拖四没拖动，腰还好吗？", "Tried to carry four. How's your back?"),
    ("mvp_lose", "分数是全队最高，结果是全队一起输。", "Highest score on the team, same defeat screen as everyone."),
    # ---- 垫底 · 赢
    ("bottom_win", "赢了，主要靠队友。躺得挺安详。", "A win, mostly thanks to the others. You rested well."),
    ("bottom_win", "恭喜上分，贡献方式：没有掉线。", "Congrats on the win. Your contribution: staying connected."),
    ("bottom_win", "全队垫底也能赢，说明队友是真的强。", "Bottom of the team and still won. Your teammates are good."),
    ("bottom_win", "全程跟着大部队走，走着走着就赢了。", "Followed the group all game and somehow ended up winning."),
    ("bottom_win", "胜利有你一份，虽然是最小的那份。", "You get a share of the win. The smallest share."),
    ("bottom_win", "队友带飞，你负责系好安全带，任务完成。", "They flew the plane; you fastened your seatbelt. Job done."),
    ("bottom_win", "{k}/{d}/{a} 混到一场胜利，性价比很高。", "{k}/{d}/{a} and a win anyway. Great value for effort."),
    ("bottom_win", "赢是赢了，回放就别看自己视角了。", "A win is a win. Skip your own POV in the replay."),
    # ---- 垫底 · 输
    ("bottom_lose", "{k}/{d}/{a}，对面打野看了都想加你好友。", "{k}/{d}/{a}. Their jungler wants to add you as a friend."),
    ("bottom_lose", "全队最低分，这口锅尺寸刚好。", "Lowest on the team. The blame fits you nicely."),
    ("bottom_lose", "这局你和对面配合得比和队友还默契。", "You had better synergy with their team than with yours."),
    ("bottom_lose", "输了不全怪你，但你确实出了大力。", "Not all your fault, but you put real work into this loss."),
    ("bottom_lose", "建议下把换个位置，或者换个英雄，或者都换。", "Next game: new role, new champion, or both."),
    ("bottom_lose", "队友尽力了，你也尽力了，方向不太一样。", "They tried. You tried too, just in another direction."),
    ("bottom_lose", "这把建议别看回放，看了影响下一把心态。", "Skip the replay. It will only tilt you for the next one."),
    ("bottom_lose", "分数垫底，责任到人，就不点名了——就是你。", "Last place, clear accountability. No names. It's you."),
    ("bottom_lose", "打得像在给对面做新手教程。", "Played like the tutorial bot for the other team."),
    ("bottom_lose", "这局的短板找到了，量了一下，是你。", "We found the weak seam in this game. Measured it. It's you."),
    # ---- 最强一维：夸
    ("best_kda", "KDA {kda}，进场收割，出场干净。", "{kda} KDA. In for the cleanup, out without a scratch."),
    ("best_kda", "{k} 杀 {d} 死，这笔账算得比对面明白。", "{k} kills, {d} deaths. You did the math better than they did."),
    ("best_kda", "人头数好看，死亡数更好看。", "The kill count looks good. The death count looks better."),
    ("best_kda", "每波都有你，而且每波你都活着。", "In every fight, and alive at the end of every one."),
    ("best_dmg", "全队 {share}% 的伤害是你打的，辛苦了。", "{share}% of the team's damage was yours. Thanks for that."),
    ("best_dmg", "输出 {v} 分，对面血条看到你就自觉变短。", "Damage {v}. Their health bars shrank when you walked up."),
    ("best_dmg", "伤害拉满，队友只用负责站着。", "Damage maxed. Your team just had to stand there."),
    ("best_dmg", "技能没白放，每一下都打在人身上。", "Nothing wasted. Every spell landed on someone."),
    ("best_tank", "技能全吃了还没死，前排就该这么当。", "Ate every spell and lived. That's what a frontline is."),
    ("best_tank", "承伤 {v} 分，对面的技能都交给你保管了。", "Tank {v}. They handed you every cooldown for safekeeping."),
    ("best_tank", "你顶在最前面挨打，后排才有得输出。", "You took the beating up front so the backline could work."),
    ("best_tank", "脸接技能还能走回家，皮是真的厚。", "Face-tanked it all and walked home. Thick hide."),
    ("best_farm", "分均 {cs} 刀，小兵看到你都绕路。", "{cs} CS a minute. The minions started taking detours."),
    ("best_farm", "发育 {v} 分，装备永远比对面早一件。", "Economy {v}. Always one item ahead."),
    ("best_farm", "线上的钱一分没漏，野区的钱也没放过。", "Missed no gold in lane, left none in the jungle either."),
    ("best_farm", "刀补得稳，塔也推得勤，经济有保障。", "Steady last hits, towers falling on time. Solid income."),
    ("best_support", "哪里打架哪里有你，参团率 {kp}%。", "Wherever the fight was, so were you. {kp}% participation."),
    ("best_support", "支援 {v} 分，队友被抓的时候你总在路上。", "Support {v}. Whenever a lane got dived, you were on the way."),
    ("best_support", "三条路都去过，三条路都记你的好。", "Visited all three lanes. All three remember you fondly."),
    ("best_support", "队友的命有一半是你给续上的。", "Half your team's lives were extended by you."),
    ("best_cc", "控制链接得上，对面想动都难。", "The CC chain held. They could barely move."),
    ("best_cc", "控制 {v} 分，对面全程在罚站。", "Control {v}. The other team spent the game standing still."),
    ("best_cc", "你一出手，对面就得原地站好。", "Every time you pressed a button, someone stopped moving."),
    ("best_cc", "先手找得准，团战从你这儿开始赢。", "Clean engages. The fights were won from your first move."),
    ("best_map", "眼位铺满地图，对面打野全程裸奔。", "Wards everywhere. Their jungler had nowhere to hide."),
    ("best_map", "地图控制 {v} 分，龙坑像你家后院。", "Map control {v}. The dragon pit was your backyard."),
    ("best_map", "视野做到位了，队友才敢往前走。", "Vision was there, so your team could actually walk forward."),
    ("best_map", "资源团次次在场，该拿的一个没丢。", "Present for every objective. Nothing got given away."),
    ("best_survive", "全场只倒了 {d} 次，命比谁都硬。", "Only {d} deaths all game. Hard to kill."),
    ("best_survive", "存活 {v} 分，对面抓你抓得很没成就感。", "Survival {v}. Ganking you was not a rewarding experience."),
    ("best_survive", "活着才有输出，这道理你是懂的。", "Dead champions deal no damage. You clearly know that."),
    ("best_survive", "该走就走，绝不多送，稳。", "Left when it was time to leave. Nothing donated."),
    # ---- 最弱一维：损
    ("worst_kda", "{k}/{d}/{a}，这战绩建议别截图。", "{k}/{d}/{a}. Maybe don't screenshot that."),
    ("worst_kda", "KDA {kda}，死的次数比杀的还勤快。", "{kda} KDA. More diligent at dying than at killing."),
    ("worst_kda", "人头没拿几个，倒是送了不少。", "Took few kills, gave away plenty."),
    ("worst_kda", "打架总是第一个到，也总是第一个倒。", "First into every fight. Also first out of it."),
    ("worst_dmg", "伤害只占全队 {share}%，是在给对面刮痧吗？", "{share}% of team damage. Were you giving them a massage?"),
    ("worst_dmg", "输出 {v} 分，技能是不是都放给小兵了。", "Damage {v}. Did every spell go into the minion wave?"),
    ("worst_dmg", "打了一整局，对面血条表示没什么感觉。", "A full game played. Their health bars barely noticed."),
    ("worst_dmg", "伤害面板建议折叠，别让队友看见。", "Collapse the damage tab before your team sees it."),
    ("worst_tank", "承伤 {v} 分，团战你站得比后排还靠后。", "Tank {v}. You stood behind the backline in fights."),
    ("worst_tank", "一下都不肯挨，队友替你挨了。", "Refused to take a single hit. Your team took them for you."),
    ("worst_tank", "前排的位置空着，你在后面看得挺认真。", "The frontline spot was empty. You watched it closely."),
    ("worst_tank", "技能全让队友吃了，你倒是挺健康。", "Your teammates ate every spell. You stayed very healthy."),
    ("worst_farm", "分均 {cs} 刀，小兵都是寿终正寝的。", "{cs} CS a minute. The minions died of old age."),
    ("worst_farm", "发育 {v} 分，装备栏比脸还干净。", "Economy {v}. The item slots stayed spotless."),
    ("worst_farm", "补刀漏得比补得多，经济全靠工资。", "Missed more last hits than you landed. Living on passive gold."),
    ("worst_farm", "对面都两件套了，你还在攒第一件。", "They finished two items while you saved for the first."),
    ("worst_support", "参团率 {kp}%，队友打架的时候你在哪儿？", "{kp}% participation. Where were you during the fights?"),
    ("worst_support", "支援 {v} 分，全程单机，网线倒是没断。", "Support {v}. Played single-player all game, connection was fine."),
    ("worst_support", "队友四打五的时候，你在另一条路看风景。", "They fought four against five. You enjoyed the view elsewhere."),
    ("worst_support", "团战打完了你才到，来收尸的吗。", "Arrived after the fight ended. Here to collect the bodies?"),
    ("worst_cc", "控制 {v} 分，技能全放空气里了。", "Control {v}. The air took most of your skillshots."),
    ("worst_cc", "对面全程自由活动，没人管管吗。", "The enemy moved freely all game. Nobody stopped them."),
    ("worst_cc", "控制技能是打算留到下把用？", "Saving the crowd control for next game?"),
    ("worst_cc", "控制交了不少，命中的没几个。", "Plenty of CC pressed, very little of it landed."),
    ("worst_map", "地图控制 {v} 分，饰品栏是装饰品吗。", "Map control {v}. Is the trinket slot just decoration?"),
    ("worst_map", "一个眼都舍不得插，全队摸黑打。", "Not one ward to spare. The team played in the dark."),
    ("worst_map", "龙和先锋刷了几轮，你一次都没到场。", "Dragons and Herald spawned several times. You attended none."),
    ("worst_map", "对面在你眼皮底下拿了龙——哦，你没眼。", "They took dragon right under your ward. Oh, there was no ward."),
    ("worst_survive", "{d} 次阵亡，复活读秒加起来够泡碗面。", "{d} deaths. The respawn timers add up to a lunch break."),
    ("worst_survive", "存活 {v} 分，泉水的地板都被你躺热了。", "Survival {v}. You kept the fountain floor warm."),
    ("worst_survive", "黑屏 {dead} 分钟，观战视角很熟了吧。", "{dead} minutes on a gray screen. You know spectator mode well."),
    ("worst_survive", "活着的时间不多，赶路的时间不少。", "Little time alive, a lot of time walking back."),
    # ---- 本局事实
    ("f_deaths", "{d} 次阵亡，对面打野靠你发家致富。", "{d} deaths. Their jungler got rich off you."),
    ("f_deaths", "死了 {d} 次，泉水守卫都认识你了。", "{d} deaths. The fountain turret knows you by name."),
    ("f_deaths", "{d} 条命送出去，对面要给你发锦旗。", "{d} lives donated. The enemy team owes you a thank-you card."),
    ("f_deaths", "阵亡 {d} 次，不是在复活就是在去送的路上。", "{d} deaths. Either respawning or on the way to the next one."),
    ("f_deaths", "对面的赏金有一半是从你身上领的。", "Half of their bounty gold was collected from you."),
    ("f_deaths", "{d} 死，建议把闪现换成复活甲。", "{d} deaths. Swap Flash for a Guardian Angel."),
    ("f_deathless", "零死亡，对面连你的衣角都没摸到。", "Zero deaths. They never laid a hand on you."),
    ("f_deathless", "{k}/0/{a}，这局的复活计时器白做了。", "{k}/0/{a}. The respawn timer had nothing to do."),
    ("f_deathless", "全程没黑过屏，对面抓了个寂寞。", "Never saw a gray screen. Their ganks caught nothing."),
    ("f_deathless", "一次没死，对面的技能全放给空气了。", "Not one death. Every spell they threw hit air."),
    ("f_kp_low", "参团率 {kp}%，这把你打的是单机模式。", "{kp}% participation. You queued for single-player."),
    ("f_kp_low", "队友团战打了十几波，你缺席了大半。", "Your team fought a dozen times. You missed most of them."),
    ("f_kp_low", "全队都在打架，就你在带线思考人生。", "Everyone else was fighting. You were split-pushing and thinking."),
    ("f_kp_low", "参团率 {kp}%，队友差点忘了还有第五个人。", "{kp}% participation. They nearly forgot there was a fifth."),
    ("f_kp_high", "参团率 {kp}%，哪儿有人头哪儿有你。", "{kp}% participation. Wherever there was a kill, there you were."),
    ("f_kp_high", "队伍的击杀你几乎场场有份，劳模。", "In on nearly every kill. Employee of the month."),
    ("f_kp_high", "{kp}% 的参团率，地图上就没有你没去过的地方。", "{kp}% participation. No corner of the map went unvisited."),
    ("f_share_high", "一个人打了全队 {share}% 的伤害，另外四个是来观战的？", "{share}% of the damage alone. Were the other four spectating?"),
    ("f_share_high", "{share}% 的伤害占比，这队的输出全压在你身上。", "{share}% damage share. The whole team's output sat on you."),
    ("f_share_high", "伤害占比 {share}%，队友欠你一顿夜宵。", "{share}% damage share. Your team owes you dinner."),
    ("f_share_high", "全队的输出你包了快一半，手不酸吗。", "Nearly half the team's damage. Hands not tired?"),
    ("f_share_low", "C 位只打了 {share}% 的伤害，辅助看了直摇头。", "A carry with {share}% of the damage. The support is shaking their head."),
    ("f_share_low", "核心位伤害占比 {share}%，这经济吃得有点亏心。", "{share}% damage share from a carry role. That gold deserved better."),
    ("f_share_low", "吃了全队的资源，伤害还没前排高。", "Took the team's resources, dealt less than the frontline."),
    ("f_share_low", "该站着输出的位置，打出了路过的伤害。", "A damage role, with drive-by damage numbers."),
    ("f_cs_lead", "对线压了 {lcs} 刀，对面补兵像在偷。", "{lcs} CS up in lane. Their last hits looked like petty theft."),
    ("f_cs_lead", "一塔前领先 {lcs} 刀，线上就把对面打穿了。", "{lcs} CS ahead by first tower. Lane was over early."),
    ("f_cs_lead", "压刀 {lcs}，对位这局打得很憋屈。", "+{lcs} CS. Your lane opponent had a miserable time."),
    ("f_cs_behind", "对线被压 {lcs} 刀，塔下的兵吃得好辛苦。", "{lcs} CS down in lane. Farming under tower looked painful."),
    ("f_cs_behind", "线上落后 {lcs} 刀，对位拿你当提款机。", "{lcs} CS behind. Your lane opponent used you as an ATM."),
    ("f_cs_behind", "被压了 {lcs} 刀，这条线是租给对面的吗。", "Down {lcs} CS. Did you rent the lane out?"),
    ("f_vision_low", "视野分低得离谱，饰品是不是忘了换。", "Vision score that low — did you forget the trinket exists?"),
    ("f_vision_low", "全图黑漆漆，对面打野来去自如。", "A dark map all game. Their jungler came and went as they pleased."),
    ("f_vision_low", "该做视野的位置不做视野，队友全程开盲盒。", "The vision role skipped vision. Every bush was a surprise box."),
    ("f_obj_high", "龙和先锋次次到场，这才叫打野。", "At every dragon and Herald. That's a jungler."),
    ("f_obj_high", "资源一个没丢，惩戒按得比对面准。", "Not one objective lost. Your Smite was the faster one."),
    ("f_obj_high", "野区资源控得死死的，对面打野白来。", "Locked down every neutral. Their jungler showed up for nothing."),
    ("f_obj_low", "龙团总是缺个打野，惩戒是留着过年吗？", "Dragon fights kept missing a jungler. Saving Smite for the holidays?"),
    ("f_obj_low", "对面拿龙的时候，你在另半张图刷野。", "While they took dragon, you farmed the other half of the map."),
    ("f_obj_low", "资源参与率 {obj}%，打野当成了野区保安。", "{obj}% objective participation. Guarding camps, not taking objectives."),
    ("f_heal", "治疗护盾 {heal}，队友的血条全靠你撑着。", "{heal} healing and shielding. You held their health bars up."),
    ("f_heal", "奶量 {heal}，全队的命是你续的。", "{heal} healed and shielded. The team was on your life support."),
    ("f_heal", "队友敢往前冲，是因为后面站着你。", "They only dared walk forward because you stood behind them."),
    ("f_gank", "一塔前抓了 {gk} 次，线上队友都想给你磕一个。", "{gk} ganks before first tower. Your laners want to hug you."),
    ("f_gank", "前期 {gk} 次支援，三条线被你盘活了。", "{gk} early ganks. You brought all three lanes to life."),
    ("f_gank", "对面线上被你抓得不敢出塔。", "Their laners stopped leaving tower range because of you."),
    ("f_roam_death", "去支援结果把自己搭进去了，还不止一次。", "Went to help, died there. More than once."),
    ("f_roam_death", "游走是好习惯，别每次都游成人头就更好了。", "Roaming is a good habit. Not dying on arrival would be better."),
    ("f_roam_death", "支援到了，人也没了，买一送一。", "The gank arrived and so did your death. Two for one."),
    ("f_penta", "五杀到手，这局可以直接裱起来。", "A pentakill. Frame this game."),
    ("f_quadra", "四杀都拿了，差一个就能发朋友圈。", "A quadra. One more and it would've been worth posting."),
    ("f_triple", "一波拿三个，团战靠你一个人打完。", "Three in one fight. You finished it yourself."),
    ("f_afk", "全程挂机，这局四打五，你欠队友一句道歉。", "AFK all game. It was a 4v5 and you owe them an apology."),
    ("f_afk", "人在泉水，心在别处，这把没有评分。", "Body in the fountain, mind elsewhere. No rating this game."),
    ("f_afk", "挂机到结束，评分给不了，队友的评价倒是有。", "AFK to the end. No score from us; your team has opinions."),
    ("f_tank_share", "全队 {tshare}% 的伤害是你扛的，肉盾界的劳模。", "You took {tshare}% of the team's damage. Model frontliner."),
    ("f_tank_share", "对面的技能有一半招呼在你身上，辛苦。", "Half their spells landed on you. Thanks for volunteering."),
    ("f_tank_share", "扛了 {tshare}% 的伤害，队友该给你报销医药费。", "{tshare}% of damage taken. The team should cover your medical bills."),
    ("f_cc", "控制时间 {cc} 秒，对面有人整局没怎么动过。", "{cc} seconds of CC. Someone over there barely moved all game."),
    ("f_cc", "被你控过的人，加起来罚站了 {cc} 秒。", "The people you caught stood still for {cc} seconds in total."),
    ("f_lane_lost", "线上赢了一大截，后面是怎么输的？", "Won lane by a mile. How did the rest go so wrong?"),
    ("f_lane_lost", "对线打出的优势，中期全还回去了。", "Built a lead in lane and returned all of it by mid game."),
    ("f_stomp", "二十分钟不到就结束，对面还没热身。", "Over in under twenty minutes. They hadn't warmed up yet."),
    ("f_stomp", "赢得太快，战绩都没来得及刷好看。", "Won too fast to pad the scoreline."),
    ("f_zero_kill", "打了 {min} 分钟零击杀，人头是留给队友的吗。", "{min} minutes, zero kills. Leaving them all for your team?"),
    ("f_zero_kill", "0 杀收场，对面的血条你一个都没清空过。", "Ended on 0 kills. You never emptied a single health bar."),
    # ---- 中游
    ("mid_win", "中规中矩，赢了就行，不挑。", "Unremarkable, but a win is a win."),
    ("mid_win", "没拖后腿也没带飞，标准的合格队友。", "Didn't feed, didn't carry. A perfectly adequate teammate."),
    ("mid_win", "该做的都做了，功劳簿上有你一行。", "Did what was needed. You get a line in the credits."),
    ("mid_win", "存在感一般，但胜利面板上有你名字。", "Low profile, but your name is on the victory screen."),
    ("mid_win", "不是最亮的那个，但也没掉过链子。", "Not the star, but you never dropped the ball."),
    ("mid_win", "存在感不高，但每波团你都在，该到的都到了。", "Quiet game, but you showed up to every fight that mattered."),
    ("mid_lose", "不功不过，输了大家一起扛。", "No credit, no blame. Everyone shares this loss."),
    ("mid_lose", "你没大问题，可惜也没解决问题。", "You weren't the problem. You weren't the solution either."),
    ("mid_lose", "打得还行，离带动这局差一口气。", "Decent game, one step short of turning it around."),
    ("mid_lose", "锅不在你，但翻盘也没指望上你。", "Not your fault, but nobody was counting on you for the comeback."),
    ("mid_lose", "中游水平，这局输得你也挺无辜。", "Middle of the pack. You're a fairly innocent bystander here."),
    ("mid_lose", "尽了本分，没能多做一点。", "Did your job. Just not one thing more."),
    # ---- 分路
    ("role_TOP_good", "上路这条线你说了算，对面只能看着。", "Top lane was yours. Your opponent could only watch."),
    ("role_TOP_good", "单带牵制到位，对面被你拖得首尾难顾。", "Good side-lane pressure. They couldn't cover both ends."),
    ("role_TOP_bad", "上路打成了孤岛，还是座沉了的岛。", "Top lane was an island. A sunken one."),
    ("role_TOP_bad", "对面上单把你当成了成长礼包。", "Their top laner treated you as a scaling package."),
    ("role_JUNGLE_good", "节奏全在你手里，三条线都吃到了红利。", "You set the pace. All three lanes cashed in."),
    ("role_JUNGLE_good", "野区刷得干净，gank 也抓得准。", "Clean clears and ganks that landed."),
    ("role_JUNGLE_bad", "打野全程刷野，线上队友望眼欲穿。", "Farmed camps all game while your laners waited."),
    ("role_JUNGLE_bad", "野区被反穿了，线上也没帮到。", "Jungle got invaded, lanes got no help."),
    ("role_MIDDLE_good", "中路打穿还能带节奏，全图都有你的事。", "Won mid and ran the map. You were in everything."),
    ("role_MIDDLE_good", "线上压着打，游走还次次有收获。", "Pressure in lane, and every roam paid off."),
    ("role_MIDDLE_bad", "中路被压进塔里，边路也没去过。", "Shoved under mid tower and never seen in a side lane."),
    ("role_MIDDLE_bad", "中单位打出了辅助的伤害。", "Mid lane role, support-tier damage."),
    ("role_BOTTOM_good", "后排站得稳，伤害一滴没漏。", "Held position in the backline and didn't waste a drop of damage."),
    ("role_BOTTOM_good", "团战的输出位交给你，放心。", "The damage in fights was in safe hands."),
    ("role_BOTTOM_bad", "团战总是第一个被切，站位是自己选的。", "First to get dived every fight. You picked that spot."),
    ("role_BOTTOM_bad", "下路对线期就崩了，后面一直在还债。", "Bot lane collapsed early and you paid it off all game."),
    ("role_UTILITY_good", "眼位、保护、开团，辅助该干的你全干了。", "Wards, peel, engage. Everything a support is for."),
    ("role_UTILITY_good", "有你跟着，下路那位这局打得很舒服。", "With you around, your lane partner had an easy game."),
    ("role_UTILITY_bad", "辅助总不在身边，ADC 一个人对线。", "Rarely near your carry. They laned alone."),
    ("role_UTILITY_bad", "保人保不住，开团开不到，这辅助有点难评。", "Couldn't peel, couldn't engage. Hard to grade this one."),
    # ---- 斗魂竞技场
    ("arena_first", "杀到最后一队，这把斗魂冠军没有争议。", "Last team standing. No argument about this Arena win."),
    ("arena_first", "每一轮都站着走出来，第一名拿得很稳。", "Walked out of every round on your feet. A steady first place."),
    ("arena_top", "一路打到第 {place} 名，前几轮就把对面打服了。", "Finished #{place}. The early rounds were never close."),
    ("arena_top", "小队的伤害你打了 {share}%，队友负责鼓掌。", "{share}% of your team's damage. Your partners clapped."),
    ("arena_mid", "第 {place} 名，不上不下，下把换套强化再来。", "#{place}. Middle of the lobby. Try different augments next time."),
    ("arena_mid", "打了几轮有来有回，可惜没能再往前走。", "A few even rounds, but no further than that."),
    ("arena_low", "第 {place} 名出局，热身赛打完就回家了。", "Out at #{place}. Warmed up and went home."),
    ("arena_low", "被淘汰得有点早，强化选得再好也没用上。", "Eliminated early. The augments never got their chance."),
    ("arena_carried", "小队伤害只占 {share}%，队友带着你打了几轮。", "{share}% of your team's damage. They carried you a few rounds."),
    # ---- 大乱斗
    ("aram_dmg", "大乱斗伤害 {dmgk}，雪球和技能一个没浪费。", "{dmgk} damage in ARAM. Not a snowball or spell wasted."),
    ("aram_dmg", "一座桥打出了统治力，对面出门就挨打。", "Owned the bridge. They got hit the moment they left base."),
    ("aram_deaths", "死了 {d} 次，大乱斗这座桥你来回跑得最熟。", "{d} deaths. Nobody knows the walk down the bridge better."),
    ("aram_deaths", "全程在复活和赶路之间循环。", "Spent the game alternating between respawning and walking back."),
    ("aram_tank", "站在最前面吃技能，后排才敢安心丢技能。", "Stood in front and ate the poke so the backline could throw theirs."),
    ("aram_low", "大乱斗只打了 {share}% 的伤害，是在桥上散步吗。", "{share}% of the damage in ARAM. Out for a walk on the bridge?"),
    ("aram_mid", "大乱斗嘛，开心就好——你看起来挺开心的。", "It's ARAM, fun comes first. You seemed to be having fun."),
    ("aram_mid", "技能都砸到人了，随机到的英雄没白给你。", "Your spells found people. The random champion wasn't wasted on you."),
    # ---- 兜底
    ("any", "这局没什么可说的，下把给点素材。", "Nothing to report from this one. Give us more to work with."),
    ("any", "数据平平，夸不出口，也骂不下去。", "Flat numbers. Nothing to praise, nothing to roast."),
    ("any", "一局平淡的比赛，一位平淡的选手。", "An uneventful game from an uneventful player."),
    ("any", "这把像没来过，结算界面上倒是有你。", "Barely noticed you this game, though the scoreboard says you were there."),
    ("any", "评委看了一遍回放，没找到你的镜头。", "The judges watched the replay and couldn't find your highlights."),
    ("any", "没出彩，也没出错，过。", "Nothing brilliant, nothing broken. Next."),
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
    """模板占位符的值。{tot} / {v} 是给人看的评分 → 一律走 score8.disp_text（3.0–16.0 一位小数）。"""
    from . import score8
    return {"k": c["k"], "d": c["d"], "a": c["a"], "kda": f"{c['kda']:.1f}", "share": round(c["share"] * 100),
            "kp": round(c["kp"] * 100), "cs": f"{c['cs']:.1f}", "dead": round(c["dead"]), "tot": score8.disp_text(c["total"]),
            "lcs": abs(round(c["lane_cs"] or 0)), "obj": round((c["obj"] or 0) * 100),
            "heal": f"{c['heal'] / 1000:.1f}k" if c["heal"] >= 1000 else str(round(c["heal"])), "gk": c["ganks"],
            "tshare": round(c["tshare"] * 100), "cc": round(c["cc"]), "min": round(c["mins"]), "place": c["place"],
            "dmgk": f"{c['damage'] / 1000:.1f}k", "v": score8.disp_text(0)}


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
    pool, zh, en = T[i]
    vals = _values(c)
    if pool.startswith(("best_", "worst_")):
        from . import score8
        vals["v"] = score8.disp_text(c["dims"].get(pool.split("_", 1)[1], 0))
    return (zh if lang == "zh" else en).format(**vals)


class Provider:
    name = "base"

    def generate(self, game_ctx: dict, player_ctx: dict, tone: str = "roast") -> str:
        raise NotImplementedError


class TemplateProvider(Provider):
    name = "template"

    def pick(self, game_ctx: dict, player_ctx: dict) -> int:
        used = game_ctx.setdefault("used", set())
        rng = random.Random(f"{game_ctx.get('game_id')}|{player_ctx.get('key')}")
        cands = []
        for pool, w in pools_for(player_ctx, game_ctx):
            for i in POOLS[pool]:
                if i not in used:
                    cands.append((i, w))
        if not cands:                                  # 这个人能用的都被别人用了：从没用过的任意模板里拿（斗魂 16+ 人）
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
    实现时：把 game_ctx / player_ctx（都是游戏内数据）和 tone 组织成提示词，返回一句 ≤ 40 字的中文（或一句英文）；
    超长 / 为空 / 出错都返回 ""。"""
    name = "ai"

    def generate(self, game_ctx: dict, player_ctx: dict, tone: str = "roast") -> str:
        return ""


PROVIDERS = {"template": TemplateProvider, "ai": AIProvider}
_provider_name = "template"


def set_provider(name: str) -> None:
    """设置里的 `commentary_provider`；认不出的名字按 template。"""
    global _provider_name
    _provider_name = name if name in PROVIDERS else "template"


def generate(game_ctx: dict, player_ctx: dict, tone: str = "roast") -> str:
    """一句话评价。选中的 provider 给不出来（空 / 超长 / 抛异常）→ 模板。"""
    tone = tone if tone in TONES else "roast"
    lang = game_ctx.get("lang") or "zh"
    if _provider_name != "template":
        try:
            s = str(PROVIDERS[_provider_name]().generate(game_ctx, player_ctx, tone) or "").strip()
        except Exception:
            log.info("评价 provider %s 出错，改用模板", _provider_name, exc_info=True)
            s = ""
        if s and (lang != "zh" or len(s) <= MAX_ZH) and "\n" not in s:
            game_ctx["by"] = _provider_name
            return s
    return TemplateProvider().generate(game_ctx, player_ctx, tone)


TEAM_MAX = {"zh": 45, "en": 110}            # 整卡底部那一句的上限（ui-spec §2.6：按清洗后的可见字符计）
SENT_END = "。！？.!?"
_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.I)
_MENTION_RE = re.compile(r"@everyone|@here|<[@#][!&]?\d+>|<a?:\w+:\d+>")
_EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D\U000E0020-\U000E007F]")


def clean_line(s, lang: str = "zh", limit: int | None = None) -> str:
    """整卡 / Discord 里画的一句话的清洗（ui-spec §2.6，顺序固定）：① 换行 → 空格、连续空白合一；② 删除 emoji、URL、
    @ 提及、自定义表情；③ 超过上限 → 在上限内最后一个句末标点处截，没有 → 硬截到上限 − 1 加 …。
    Markdown 转义不在这里做（图里画原文；进 Discord 文字时由 postgame.md_escape 转义）。"""
    lang = "zh" if str(lang).startswith("zh") else "en"
    s = " ".join(str(s or "").split())
    s = _EMOJI_RE.sub("", _MENTION_RE.sub("", _URL_RE.sub("", s)))
    s = " ".join(s.split())
    limit = TEAM_MAX[lang] if limit is None else limit
    if len(s) <= limit:
        return s
    head = s[:limit]
    k = max(head.rfind(c) for c in SENT_END)
    if k > 0:
        return head[:k + 1]
    log.warning("一句话评价超过 %d 字且没有句末标点，已截断", limit)
    return s[:limit - 1].rstrip() + "…"


def team_line(rep, lang: str = "zh") -> str:
    """整卡底部的那一句（一局一句，≤ TEAM_MAX）。模板 provider：从我们这一队的个人评价里挑一句最值得说的，前面带上名字——
    输了先损垫底的，赢了先夸 MVP；带名字后超长就换另一个人，都超长 → 只留那句话。只说自家人。没有评分 / 重开 → ""。"""
    from . import postgame as P
    lang = "zh" if str(lang).startswith("zh") else "en"
    if not P.rated(rep) or (rep.score8 or {}).get("remake"):
        return ""
    squad = [p for p in P.squad(rep) if not getattr(p, "afk", False)]
    if not squad:
        return ""
    lines = (rep.comments or {}).get(lang) or {}
    mvp = next((p for p in squad if p.mvp), squad[0])
    low = squad[-1]
    order = [mvp, low] if rep.win else [low, mvp]
    if len(squad) == 1:
        order = [squad[0]]
    sep = "：" if lang == "zh" else ": "
    for p in order:
        ln = str(lines.get(p.key) or "").strip()
        if not ln:
            continue
        nm = str(p.name or "").split("#")[0].strip()
        nm = nm if len(nm) <= 12 else nm[:11] + "…"
        s = clean_line(nm + sep + ln, lang, 10 ** 6)
        if len(s) <= TEAM_MAX[lang]:
            return s
    ln = next((str(lines.get(p.key) or "").strip() for p in order if lines.get(p.key)), "")
    return clean_line(ln, lang)


def assign(rep, tone: str = "roast") -> dict:
    """给全场每个人生成中英各一句，写到 `rep.comments = {"zh": {key: 句}, "en": {key: 句}}` 和 `p.comment`（中文）。
    另有 `"by"` = 实际出句的 provider。
    我们这一队先挑（MVP、垫底优先），保证最贴切的模板留给自己人。"""
    from . import postgame as P
    mine = P.squad(rep)
    rest = [p for p in rep.players if p not in mine]
    order = sorted(mine, key=lambda p: (not p.mvp, -float(p.total or 0))) + rest
    ctxs = [(p, player_context(p, rep)) for p in order]
    out = {}
    by = "template"
    for lang in ("zh", "en"):
        g = game_context(rep, lang)
        out[lang] = {p.key: generate(g, c, tone) for p, c in ctxs}
        by = g.get("by") or by
    out["by"] = by                     # 实际出句的 provider（只进读屏替代文字的前缀与日志；可见文字里不署名）
    rep.comments = out
    for p in rep.players:
        p.comment = out["zh"].get(p.key, "")
    out["team"] = {lang: team_line(rep, lang) for lang in ("zh", "en")}      # 整卡底部那一句（语音播报也可以读它）
    return out
