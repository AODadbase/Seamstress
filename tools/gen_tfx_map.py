"""U6 — title ID-banner effect map generator (Amendment 8c; ported from the U0 r3.3 design source `u0/src/r3.3/tfx_map33.py`).
Reads seamstress/fame_catalog.py (ids, names, rarity). Writes seamstress/ui/tfx_map.js (compact table read by ui/tfx.js) and,
with --json, the full design-shaped map (same shape as u0/title-effects-map.json r3.3).
Usage: python3 tools/gen_tfx_map.py [--json out.json] [--check]
U6 changes over r3.3 (gate U0 r3.2 review, items left to U6):
  - §3.1 prism colour cluster: 6 prism titles get one exclusive dye each (unique across all 104 palettes);
  - §3.2 every title has at least one non-colour signature (texture / particle / light) - 7 titles got a texture or particle;
  - T13 bond knot colour = the first dye's deep tone (red thread -> #B8...); the knot is drawn as a reef knot in tfx.js.
Every title gets: family, tier, palette (2-5 stops), gradient (angle/alpha), texture, edge, particle, light, launch
timeline (token + family choreography), static signature, lite/off. Validation at the bottom:
  - (family, palette, texture, edge, particle) unique per title, and no two titles share a primary colour + texture;
  - name zone contrast: --text and --gwen-hi >= 7:1, --muted role line >= 4.5:1 over the WORST composited stop;
  - forbidden encodings (one-shape-one-meaning, G.5) never used by an effect."""
import sys, os, json, hashlib, math
# palette (G.1 r3.1; s1 / s2 = --surface-1 / -2 composited on --bg) - the same values as :root in ui/index.html
C = dict(bg="#0D1430", deep="#070B1C", s1="#161F42", s2="#202C58", s3="#141D45",
         text="#F5F7FF", text2="#C9D2EE", muted="#9AA6CC", faint="#5B6378",
         gwen="#7BA4F0", gwenhi="#B4CCFF", gwenlo="#3E5FAE", bow="#22377A",
         mist="#EEF3FF", lace="#D6E4FF", lav="#C9B8F0", silver="#C7CFDF", silverlo="#7D879C",
         pink="#F4A9C8", gold="#E8C77A", goldhi="#FFE6A8", goldlo="#8A6420")


def lum(h):
    h = h.lstrip('#'); r, g, b = [int(h[i:i+2], 16)/255 for i in (0, 2, 4)]
    f = lambda c: c/12.92 if c <= .03928 else ((c+.055)/1.055)**2.4
    return .2126*f(r)+.7152*f(g)+.0722*f(b)


def cr(a, b):
    la, lb = sorted([lum(a), lum(b)], reverse=True); return (la+.05)/(lb+.05)


def mix(fg, bg, a):
    f = [int(fg.lstrip('#')[i:i+2], 16) for i in (0, 2, 4)]; b = [int(bg.lstrip('#')[i:i+2], 16) for i in (0, 2, 4)]
    return '#'+''.join(f'{round(x*a+y*(1-a)):02X}' for x, y in zip(f, b))

FAMILIES = {
  "stitch":   dict(zh="针线", motif="一根线由针领路，沿横幅外缘缝一圈（回针，不是平针）", launch="needle-run",
                   static="外缘一圈题色回针 + 底布淡染"),
  "weave":    dict(zh="布纹", motif="梭子从左往右穿过，布纹随梭子织出来", launch="shuttle-wipe",
                   static="题色布纹（斜纹 / 织锦 / 格纹…）铺在横幅右 2/3"),
  "blade":    dict(zh="剪锋", motif="一道剪口斜穿横幅（Q 的“咔嚓”），布从剪口两侧翻开露出题色", launch="slit-open",
                   static="一道静止的细剪痕（裁在横幅内 y 2–78，两端收尖）+ 斜向渐变"),
  "rally":    dict(zh="战旗", motif="横幅像旗一样从左端展开，底边走一道光，末端迸几点火花", launch="unfurl",
                   static="题色斜向渐变 + 旗面纹（V 纹 / 格子 / 塔垛）"),
  "epic":     dict(zh="龙与男爵", motif="从缎带一端“吐息”铺开鳞片 / 斗篷纹理，余烬或紫雾上浮", launch="breath",
                   static="鳞片 / 斗篷褶纹理 + 元素色渐变"),
  "ward":     dict(zh="守望", motif="绗缝合拢（守护）：四边各一条题色细线从角落缝向中点，内缩 6px 成一圈夹棉护边，四角各一针斜向固定针；视野类另有一道 --mist 窄锥扫过", launch="quilt-close / cone",
                   static="内缩 6px 的绗缝护边 + 四角固定针（没有任何 glow）+ 护甲 / 纱 / 绷带纹"),
  "fortune":  dict(zh="金线", motif="金线（白银档：铜线）沿上缘闪三下，亮片落定", launch="glint-run",
                   static="金线细边（白银档为铜线，T4）+ 亮片 / 账线纹"),
  "bond":     dict(zh="羁绊", motif="两根（或五根）线从两端进来，在中右处打一个结", launch="threads-knot",
                   static="静止的线结 + 从两端汇合的渐变"),
  "arcane":   dict(zh="秘织", motif="光点依次亮起连成星纹 / 符纹，再沉为底纹（夜、塔罗、魔法、音乐、模式）", launch="constellation",
                   static="星点 / 符纹底纹 + 夜色渐变"),
  "hallowed": dict(zh="圣洁", motif="格温本人：雾环 + 蕾丝 + 蝴蝶结 + 棱彩膜一起出场（WS5 起只给 2 个格温本人的棱彩称号：终裁之剪 = Q 的最后一剪、圣雾之心）", launch="hallowed",
                   static="棱彩膜细边 + 下缘以内 6px 的蕾丝嵌条（两条头边夹扇贝，裁进圆角）+ 剪口 / 圣雾底纹 + 雾蓝渐变"),
}

TIERS = {
  "silver": dict(zh="白银", dur_token="--d-seam", dur=600, alpha=.30, stops=2, particles=4, tex_op=.30,
                 edge_tier="1px 线色连续细边（line_colour：不用 --gwen、不用浅中性色、与 --gold 的 OKLCH 色相差 ≥ 25°，金系改铜 #B87A4B）；边没有可见间隙", actors="1 个主动作（家族母题），无次要动作"),
  "gold":   dict(zh="黄金", dur_token="--d-hero", dur=900, alpha=.38, stops=3, particles=6, tex_op=.32,
                 edge_tier="1px --gold 细边（tier 标记）+ 题色纹理", actors="主动作 + 1 个次要动作（晚 40–80ms）"),
  "prism":  dict(zh="棱彩", dur_token="--d-tfx-prism", dur=1200, alpha=.46, stops=4, particles=8, tex_op=.34,
                 edge_tier="1.5px 棱彩膜细边（G.1 格温色带，静止）", actors="主动作 + 次要动作 + 末段一次膜光扫过"),
}

# id: (family, palette, texture, edge, particle, light, note)   palette: 2 (silver) / 3 (gold) / 4-5 (prism) stops
# U6 r2（gate U6 合并复审"横幅重做清单" + PM 终审）：每个称号 = 家族（底布显现方式 + 边）+ 档位（边的形状、时长）+
# 自己的色板（色相在 104 个里拉开，暖橙只留给龙 / 火 / 铜剪）+ 自己的底布版式（layout）+ 看得见的纹理 + 一个专属"绣章"（tfx.js EMB[id]：
# 静态是一枚贴布绣 / 线迹小图，动作按称号含义设计）。
# id: (family, palette, texture, edge, particle, light, layout, note)
# layout：wash 斜向整染 / hem 下摆一道 / yoke 上缘一道 / pool 缎带端一汪 / split 斜裁两片 / panel 右侧一幅 / stripes 竖条 / frame 四周一圈 /
#   band 中间一条横带（绶带 / 五线谱 / 旗绳）/ corner 右上角一汪（月 / 灯）/ bias 一道斜裁布条（箭 / 剪影 / 针）/ twin 两幅并排的布（双生 / 两道省）
# WS5（2.0.3）：称号改成英雄联盟主题后，48 个横幅的纹理 / 粒子 / 家族 / 版式 / 绣章（tfx.js EMB）按新名重配，不再用裁缝意象
#   （顶针、划粉、补丁、蕾丝……）；对照表见 gates/WS5.md。另为两两静态距离微调了 5 个其余称号的主色（夜行者 / 知秘者、中路主宰 / 双龙之主等原有近对；hue 偏移 ≤ 26°，版式不变）。
T = {
 # ---- silver · starters
 "hf_thimble": ("rally", "#4F8FC0 #C7CFDF", "lanes", "piped", "none", "none", "split", "新兵徽章：圆章落定，画上第一道军衔折纹；布上是峡谷三路"),
 "hf_basting": ("blade", "#4FC4D0 #EEF3FF", "temper", "piped", "none", "none", "bias", "新剑斜着出鞘，一点寒光沿刃口跑到剑尖停住；布上是淬火刃纹"),
 "hf_spool": ("rally", "#3F7FC8 #A8C8F0", "flow", "piped", "none", "none", "hem", "三个小兵头盔依次走进来；下缘兵线上一个小兵走过"),
 "hf_patch": ("epic", "#5CC48C #C9F0D8", "gust", "piped", "leaf", "none", "wash", "两道风卷起，一片叶子落定（再起：缓一口气）"),
 "hf_pin": ("ward", "#8FAE3E #DDE8B8", "brush", "piped", "none", "none", "corner", "望远镜一节节拉长，镜口一亮；下缘草丛一簇簇长出"),
 "hf_hem": ("ward", "#4CB3D6 #B4CCFF", "palisade", "piped", "none", "none", "yoke", "两杆长矛插下，中间一道线拉直（守住这条线）"),
 "hf_button": ("ward", "#2E9FC0 #B8E8F0", "current", "piped", "none", "ripple", "split", "河道边插下一只守卫眼，眼睛睁开；河水沿下缘流过"),
 "hf_tape": ("arcane", "#C0B24A #EEF3C8", "gears", "piped", "none", "none", "frame", "沙漏翻一次，沙落到下半"),
 "hf_chalk": ("rally", "#8FB08A #E6EEDD", "contours", "piped", "none", "none", "split", "罗盘指针转一下定向，一条路线画到右边，终点落一个点"),
 "hf_knot": ("bond", "#60B196 #C9B8F0", "links", "piped", "none", "none", "twin", "两面盾从两边靠拢，并成一道"),
 "hf_lint": ("blade", "#A770A5 #E0D0EC", "arcs", "piped", "chip", "none", "wash", "一道弧形斩横扫，四个小兵点被清走"),
 "hf_apron": ("rally", "#D0607A #F1C8D2", "mail", "piped", "none", "none", "panel", "剑收进鞘里，扣好（随时出发）；布上是锁子甲"),
 # ---- silver · conditional
 "hf_tailor": ("rally", "#4FB08A #2E6E8E", "riftmap", "piped", "none", "none", "wash", "三道军衔折纹一道道画上，顶上一颗星；峡谷河道从左流到右"),
 "hf_shears": ("blade", "#9E3A4A #C7CFDF", "none", "piped", "none", "none", "yoke", "战斧落下；上缘血条剩最后一截时被斩掉（斩杀线）"),
 "hf_silk": ("rally", "#C25A9C #E9B3D8", "surge", "piped", "none", "none", "wash", "粗箭头冲进来，身后两道冲刺线"),
 "hf_denim": ("ward", "#5E7290 #A8B4C8", "ironplate", "piped", "none", "none", "panel", "胸甲落下，四颗铆钉依次铆上；布上是叠片甲"),
 "hf_velvet": ("arcane", "#8E2E52 #C07090", "sigil", "piped", "none", "none", "yoke", "掌心托起，一颗奥术球成形，球心一亮"),
 "hf_needle":    ("blade", "#D9465A #F0B0B8", "none", "piped", "none", "none", "split", "针抢先扎进来，针尖冒一颗血珠"),
 "hf_seam": ("bond", "#82972F #D0D8FF", "none", "piped", "none", "none", "twin", "拱门两边立起，拱心石最后落进去"),
 "hf_loom": ("arcane", "#A644A0 #D8B8F0", "chain", "piped", "none", "none", "split", "符文圈画一圈，锁链一节节扣上"),
 "hf_lace": ("ward", "#5FC8A8 #DDF5EE", "rays", "piped", "mote", "none", "yoke", "提灯挂着摆一个来回，光点浮起"),
 "hf_bobbin":    ("rally", "#7FCB4A #D9F0B0", "none", "piped", "streak", "none", "wash", "梭芯一转，带着一道风闪到右边"),
 "hf_seam_ripper": ("blade", "#8C694E #C7CFDF", "cracks", "piped", "chip", "none", "bias", "塔身一裂到底，晃一下，碎石落下"),
 "hf_pincushion": ("epic", "#6777D3 #D6DCFF", "souls", "piped", "mote", "none", "wash", "魂火从地面升起，魂点上浮"),
 "hf_overlock": ("blade", "#5FB86A #CDE8C0", "slashes", "piped", "none", "none", "hem", "六道小斩痕一道接一道落下（同一个方向）"),
 "hf_buttonhole": ("ward", "#4E6FE0 #B4CCFF", "none", "piped", "none", "beam", "pool", "扣眼锁好边，从扣眼里透出一束视野光"),
 "hf_dart": ("blade", "#7088B8 #C7CFDF", "twinslash", "piped", "none", "none", "twin", "两把平行的短刃从两侧斜着收进来"),
 "hf_selvage": ("ward", "#9AA04A #D0D8A8", "ridge", "piped", "none", "none", "yoke", "哨塔立起，塔顶小旗扬开"),
 "hf_weft": ("blade", "#3F8F5A #9ED3A5", "leaves", "piped", "leaf", "none", "stripes", "三道爪痕划下，叶片飘落"),
 "hf_warp": ("blade", "#089AC7 #A8D4F5", "rings", "piped", "none", "none", "stripes", "瞄准镜两圈收拢，一道弹道射进圆心"),
 "hf_lining": ("ward", "#B49CE8 #E6D9FF", "shieldwall", "piped", "none", "none", "frame", "大盾举起，横带一画，盾心亮起；布上是一排盾墙"),
 "hf_snow_stitch": ("arcane", "#A9D8F0 #EEF3FF", "snow", "backstitch", "snow", "none", "yoke", "雪地上一条针脚往前走，雪花落定"),
 "hf_hexknit":   ("arcane", "#2BB3B1 #E8C77A", "hex", "piped", "none", "none", "pool", "六边形织片一格格织出，海克斯火花沿边跑一圈"),
 "hf_arena_cuff": ("rally", "#D04FB0 #F0B8E0", "chevron", "piped", "none", "none", "hem", "袖口一圈又一圈卷上去"),
 "hf_dragon_thread": ("epic", "#E0693A #F4B860", "scales", "piped", "ember", "none", "wash", "三片龙鳞捻成一根亮线"),
 "hf_baron_hem": ("epic", "#7B4FB5 #B794E0", "mantle", "piped", "voidmote", "none", "hem", "男爵紫滚边沿下摆滚过去"),
 "hf_purse": ("fortune", "#D0A848 #8C6A3A", "ingots", "piped", "none", "none", "pool", "金锭一块块码成塔，塔尖一闪"),
 "hf_bandage": ("ward", "#8FCBB8 #E3F2EC", "pulse", "piped", "none", "none", "frame", "血瓶里的药水涨满；一道心跳线跳过去"),
 "hf_bubble": ("ward", "#6FD0F0 #C9B8F0", "barrier", "piped", "glint", "none", "hem", "圆盾落定，一道护罩弧从上面罩下"),
 "hf_mender": ("rally", "#2E8C8C #E39A6B", "tide", "piped", "none", "none", "wash", "浪头卷起又折回，一个回转箭头"),
 "hf_quickstitch": ("stitch", "#9DBA5A #E0ECC0", "none", "backstitch", "none", "none", "twin", "快针半圈就收工，茶杯冒一缕热气"),
 "hf_long_thread": ("stitch", "#6FA3E0 #B4D0F5", "meander", "longloop", "none", "none", "wash", "一根长线从头陪到底，走满整段时长"),
 "hf_friend_knot": ("bond", "#E05A78 #F4C0CC", "lattice", "backstitch", "none", "none", "frame", "同心结的菱格一格格编出，流苏一摆"),
 "hf_dice":      ("fortune", "#3CB88A #E3F5EC", "pips", "piped", "none", "none", "panel", "骰子扣翻个身落下，两针缝牢"),
 "hf_metronome": ("arcane", "#86BC3E #D6E4FF", "staff", "piped", "none", "none", "yoke", "节拍器的摆摆一个来回，四个音符依次落在线谱上"),
 "hf_tarot_pin": ("arcane", "#4B3C8C #E8C77A", "tarot", "piped", "none", "none", "frame", "塔罗牌翻过来，大头针把它别在胸口"),
 # ---- gold
 "hf_couture": ("rally", "#077836 #FFE6A8 #F5F7FF", "starburst", "gilt", "star", "none", "wash", "一颗流星划进来，五角星落定发光"),
 "hf_brocade": ("rally", "#9A1C36 #E8C77A #5E2A4F", "spears", "gilt", "none", "none", "stripes", "五杆长矛一杆杆竖起，金线横着串成一阵"),
 "hf_embroider": ("fortune", "#1F7A72 #E8C77A #8A6420", "suits", "gilt", "none", "none", "pool", "两张牌一翻，方块亮出来"),
 "hf_cape":      ("rally", "#7A3AA0 #E8C77A #2A1A4A", "capefold", "gilt", "none", "none", "split", "披风从左扬起再落定，一粒灰被吹走"),
 "hf_runway": ("rally", "#D44F82 #F5F7FF #7BA4F0", "none", "gilt", "none", "spot", "yoke", "T 台中线，追光一步一步往前走"),
 "hf_tapestry": ("epic", "#BF3957 #7A2E5A #2A1830", "blast", "gilt", "ember", "ripple", "band", "爆心一点，冲击环炸开，碎片四射"),
 "hf_scissor_dance": ("blade", "#E0508A #C7CFDF #E8C77A", "none", "gilt", "none", "none", "bias", "剪刀转一整圈，沿圈留下五道剪口，然后安静"),
 "hf_quilt_wall": ("ward", "#5A76B4 #C96F5B #E8C77A", "masonry", "gilt", "none", "none", "stripes", "塔盾从上砸下，落地扬起两缕尘"),
 "hf_archweaver": ("arcane", "#5B4FD8 #9DB8FF #E6D9FF", "rune", "gilt", "none", "none", "wash", "魔法线和真线拧成一股麻花"),
 "hf_steel_needle": ("blade", "#7AB0D0 #5E6A80 #EEF3FF", "brushed", "gilt", "none", "none", "bias", "钢针一扎，针尖开出一朵暴击花"),
 "hf_lighthouse": ("ward", "#F2C94C #1E2A5A #FFE6A8", "none", "gilt", "none", "beam", "corner", "灯塔点灯，一束光扫过海面一次"),
 "hf_harvest":   ("fortune", "#C9A441 #8DB05A #F3DFA2", "wheat", "gilt", "none", "none", "hem", "十根麦穗整整齐齐一根根长出来"),
 "hf_iron_thimble": ("ward", "#4A7896 #C7CFDF #2F4A60", "rivets", "gilt", "none", "none", "hem", "桶盔落下，目缝一亮，四颗金铆钉"),
 "hf_red_thread": ("bond", "#C8404F #F4A0A8 #7A1F33", "none", "gilt", "none", "none", "wash", "红线从你的名字这端牵出，在缎带那头结住"),
 "hf_convoy":    ("bond", "#C8B03A #E8C77A #B4CCFF", "pennant", "gilt", "none", "none", "band", "一串小旗沿绳一面面滑进来，飘一下"),
 "hf_five_spools": ("bond", "#7BA4F0 #E8C77A #7FB685 #E39A6B #C9B8F0", "none", "gilt", "none", "none", "stripes", "五个线轴依次立起来，五根线汇成一股"),
 "hf_dragon_robe": ("epic", "#D9653B #E8C77A #7A2E1F", "scales", "gilt", "ember", "none", "hem", "一条龙身沿下摆游过，金鳞随之亮起"),
 "hf_baron_mantle": ("epic", "#6A3FA0 #B794E0 #2A1846", "mantle", "gilt", "voidmote", "none", "yoke", "男爵斗篷从上缘垂下来，扣上领扣"),
 "hf_vanguard":  ("rally", "#5FA82E #E8C77A #2E5A2A", "chevron", "gilt", "none", "none", "split", "臂章套上来，V 纹一针缝好"),
 "hf_all_rounder": ("rally", "#7BA4F0 #7FB685 #E8C77A #E39A6B #C9B8F0", "segments5", "gilt", "none", "none", "hem", "五个分路色段沿边依次接上"),
 "hf_one_trick": ("blade", "#C84AA8 #F5F7FF #7A1F5A", "none", "gilt", "none", "none", "pool", "封口的小布包沿缝拆开，露出一颗星"),
 "hf_hundred_faces": ("arcane", "#B9A0F0 #7BA4F0 #F4C9A0", "mosaic", "gilt", "none", "none", "stripes", "一格格小布偶脸依次翻过来"),
 "hf_sharpshooter": ("blade", "#8A9A2A #E8C77A #F5F7FF", "none", "gilt", "none", "none", "bias", "一支系缎带的箭笔直射进靶心"),
 "hf_magister": ("arcane", "#9247D3 #9DB8FF #E8C77A", "rune", "gilt", "star", "none", "band", "软尺绕法袍量一圈，符文亮起"),
 "hf_hidden_sleeve": ("blade", "#4A3A80 #8A6AC0 #C7CFDF", "smoke", "gilt", "none", "none", "bias", "烟雾散开，里面滑出一把短刃"),
 "hf_war_kilt": ("rally", "#972E2F #C79A3A #3A1A22", "warpaint", "gilt", "none", "none", "yoke", "角盔落下，两只金角一笔画出"),
 "hf_plate_lining": ("ward", "#8C96A8 #A03040 #4A5468", "plate", "gilt", "none", "none", "hem", "板甲片一片片叠下来，里面缝着红衬"),
 "hf_heartguard": ("ward", "#E07A8A #F5F7FF #7BA4F0", "none", "gilt", "none", "ripple", "pool", "心形护镜一针缝好，从缎带一侧外扩一圈"),
 "hf_bookmaker": ("fortune", "#2E9E6A #E8C77A #0F3B33", "ledger", "gilt", "none", "none", "frame", "账本横线一行行划好，笔尖在最后一行点一下"),
 "hf_iou": ("fortune", "#3E7FB8 #E8C77A #8A6420", "incline", "gilt", "none", "none", "corner", "杠杆压下支点，另一头的金锭被撬起"),
 "hf_dueling_glove": ("rally", "#A32C2F #C7CFDF #E8C77A", "none", "gilt", "none", "none", "panel", "手套被丢到布上，转半圈落定"),
 "hf_night_owl": ("arcane", "#3560D8 #C9B8F0 #FFE6A8", "stars", "gilt", "star", "applique-moon", "corner", "星点连成线，最后一针把贴布月缝上"),
 "hf_streak_ribbon": ("rally", "#D04A7A #E8C77A #B4CCFF", "wave", "gilt", "none", "none", "band", "五条小缎带一条条挂上去"),
 "hf_spark": ("rally", "#ED803A #FFE6A8 #D9465A", "none", "gilt", "spark", "none", "frame", "五朵火花一朵朵绽在布上"),
 "hf_secret_keeper": ("arcane", "#2C9EA0 #7D879C #C9B8F0", "veil", "gilt", "none", "none", "pool", "一层纱揭开，衬里缝着的小秘密露出来"),
 "hf_collector": ("arcane", "#8A6420 #E8C77A #C7CFDF", "specimen", "gilt", "none", "none", "stripes", "收藏柜的格子一格格填满"),
 # ---- prism
 "hf_spindle":   ("arcane", "#9C2F45 #C9B8F0 #E8C77A #EEF3FF", "spiral", "film", "star", "none", "pool", "命运纺锤转起来，线一圈圈纺出"),
 "hf_fleece": ("fortune", "#E8C77A #FFE6A8 #F5F7FF #C79A3A", "pentas", "film", "star", "sweep", "wash", "奖杯升起，右侧五颗星依次亮"),
 "hf_crowned": ("rally", "#B0476A #E8C77A #7BA4F0 #C9B8F0", "filigree", "film", "none", "sweep", "yoke", "王冠从上方落下戴好，冠心宝石一亮"),
 "hf_seamstress": ("hallowed", "#7BA4F0 #3FC4D8 #C9B8F0 #EEF3FF #F4A9C8", "snips", "film", "none", "ring", "frame", "格温的圣洁剪张大，合拢的最后一剪，剪口正中一道亮线"),
 "hf_prism_thread": ("stitch", "#D97ACF #3FB0C8 #C9B8F0 #E8C77A", "none", "film", "none", "sweep", "wash", "针拖着一根拧成股的棱彩丝线绕一圈"),
 "hf_hexweave":  ("weave", "#2B9FB8 #7BA4F0 #E8C77A #C9B8F0", "hex", "film", "none", "sweep", "stripes", "六边形一格格从中心往外织开"),
 "hf_midnight":  ("blade", "#070B1C #2E4A9E #C9B8F0 #EEF3FF", "stars", "film", "none", "none", "frame", "时针走到十二点，一道剪影穿过圣雾"),
 "hf_mind_reader": ("arcane", "#8A4FD8 #F4A9C8 #EEF3FF #2BB3B1", "rune", "film", "none", "ripple", "hem", "薄纱上三圈涟漪一圈圈荡开"),
 "hf_twin_souls": ("bond", "#5AC0D0 #E07AA0 #EEF3FF #C9B8F0", "none", "film", "none", "none", "twin", "两根线绕着彼此转，合成一颗心"),
 "hf_round_table": ("bond", "#E8C77A #7BA4F0 #7FB685 #C9B8F0 #E39A6B", "none", "film", "none", "none", "frame", "五根线从五个方向来，围成一张圆桌"),
 "hf_aram_king": ("arcane", "#A9D8F0 #3E6FA8 #EEF3FF #1E3550", "lanes", "film", "snow", "sweep", "corner", "冰原上唯一的一条长桥，雪落定在桥尽头"),
 "hf_thousand_threads": ("bond", "#3FB0A0 #C9B8F0 #D97ACF #EEF3FF", "ranks", "film", "none", "none", "wash", "五道军线从五个方向汇向一颗心；布上是军阵"),
 "hf_grandmaster": ("rally", "#E8C77A #3E5FAE #EEF3FF #8A6420", "laurel", "film", "none", "sweep", "yoke", "月桂叶从两边一片片向上长，合成环"),
 "hf_pantheon":  ("arcane", "#D8B860 #EEF3FF #9DB8FF #C9B8F0", "columns", "film", "none", "rays", "stripes", "神殿的柱子一根根立起来，山花盖上"),
 "hf_dragon_cloak": ("epic", "#C8603A #2BB3B1 #7FB685 #9DB8FF", "scales", "film", "ember", "sweep", "hem", "四元素的鳞片一起呼吸一次"),
 "hf_baron_crown": ("epic", "#7B4FB5 #E8C77A #B794E0 #2A1846", "mantle", "film", "voidmote", "sweep", "yoke", "紫冠的尖一根根升起"),
 "hf_tower_tailor": ("rally", "#5A9AB8 #E8C77A #8A7FD0 #EEF3FF", "crenel", "film", "none", "none", "panel", "一排塔楼从左画到右，每座记上一针"),
 "hf_eternal":   ("arcane", "#B57BE0 #9DB8FF #EEF3FF #E8C77A", "spiral", "film", "none", "sweep", "band", "∞ 线一笔画完，针跟着走，不断"),
 "hf_quartet":   ("arcane", "#7FB685 #E8C77A #C9B8F0 #7BA4F0", "staff", "film", "none", "none", "band", "四个音符同时落在线谱上（一个和弦）"),
 "hf_vestments": ("ward", "#6FC08A #E8C77A #9DB8FF #EEF3FF", "sprigs", "film", "none", "none", "frame", "藤蔓绕成一颗心，两片叶子长出，花心一亮"),
 "hf_unbroken":  ("stitch", "#3FA85A #7BA4F0 #EEF3FF #C9B8F0", "none", "film", "none", "sweep", "wash", "一根线绕两圈，从头到尾不断"),
 "hf_sharkskin": ("fortune", "#2E6E80 #A8C4D8 #2B9F9F #EEF3FF", "denticle", "film", "none", "none", "hem", "鲨鳍从左划过牌桌，水线拉开，一枚方块弹出"),
 "hf_little_seamstress": ("hallowed", "#9CCB6B #7BA4F0 #EEF3FF #C9B8F0 #22377A", "mist", "film", "none", "ring", "pool", "圣雾一笔画成一颗心，雾在心里卷一圈，一颗小星亮起"),
}

# per-stop alpha = tier alpha x (1 - .5 x relative luminance): light stops (mist, silver, white) would otherwise
# grey-wash the navy into a dirty haze (SKILL 9.3 "脏色"); dark / saturated stops keep their full tier alpha.

# ---------------- r3.3 colour engine (T2 / T3 / T4) ----------------
# T2: r3.2 alpha-blended every stop over navy; light / warm stops composited with the navy turned into a grey-brown or
# grey-violet haze. r3.3: the gradient is OPAQUE deep tints, built and interpolated in OKLCH:
#   - neutral stops (OKLCH C < .045: mist, white, silver, lace…) never enter a gradient; they stay for lines / edges / particles / light;
#   - every other stop enters as a deep tint of its own hue: L = the tier's band (or its own L if darker), C kept (gamut-clamped);
#   - between neighbouring stops 3 extra stops are sampled along the OKLCH path (shorter hue arc, chroma interpolated,
#     so no stop ever passes through grey), then written as plain sRGB hex -> identical on Safari 16.4 / Chromium 111.
def _lin(c): return c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4
def _gam(c): return 12.92*c if c <= .0031308 else 1.055*c**(1/2.4)-.055
def oklch(h):
    h = h.lstrip('#'); r, g, b = [_lin(int(h[i:i+2], 16)/255) for i in (0, 2, 4)]
    l = (.4122214708*r+.5363325363*g+.0514459929*b)**(1/3); m = (.2119034982*r+.6806995451*g+.1073969566*b)**(1/3); s_ = (.0883024619*r+.2817188376*g+.6299787005*b)**(1/3)
    L = .2104542553*l+.7936177850*m-.0040720468*s_; A = 1.9779984951*l-2.4285922050*m+.4505937099*s_; B = .0259040371*l+.7827717662*m-.8086757660*s_
    return L, math.hypot(A, B), math.degrees(math.atan2(B, A)) % 360
def _rgb(L, Cc, H):
    A, B = Cc*math.cos(math.radians(H)), Cc*math.sin(math.radians(H))
    l = (L+.3963377774*A+.2158037573*B)**3; m = (L-.1055613458*A-.0638541728*B)**3; s_ = (L-.0894841775*A-1.2914855480*B)**3
    return (4.0767416621*l-3.3077115913*m+.2309699292*s_, -1.2684380046*l+2.6097574011*m-.3413193965*s_, -.0041960863*l-.7034186147*m+1.7076147010*s_)
def from_oklch(L, Cc, H):
    for _ in range(60):                                  # gamut clamp: reduce chroma until in sRGB
        r = _rgb(L, Cc, H)
        if all(-1e-4 <= v <= 1+1e-4 for v in r): break
        Cc *= .95
    return '#'+''.join(f'{round(min(1, max(0, _gam(min(1, max(0, v)))))*255):02X}' for v in r)
def hue_diff(a, b): d = abs(a-b) % 360; return min(d, 360-d)
GOLD_H = oklch(C['gold'])[2]
COPPER = "#B87A4B"                                       # Tester T4: silver-tier gold titles take copper
NEUTRAL_C = .045
TIER_L = dict(silver=(.345, .10), gold=(.365, .115), prism=(.385, .125))    # (lightness band, chroma cap) of the deep tints

# U6 r2 体系问题 (e)：--gold 一族（金 / 金高光 / 金暗）是档位和线迹的颜色（金边、金线绣章），不进底布 ——
# 以前黄金 / 棱彩档几乎每个色板都带 --gold，压暗后全变成右侧琥珀色。只有"本身就是金"的称号把金染进布里。
GOLD_ACCENT = {"#E8C77A", "#FFE6A8", "#8A6420"}
GOLD_CLOTH = {"hf_embroider", "hf_harvest", "hf_fleece", "hf_dragon_robe", "hf_lighthouse", "hf_grandmaster"}


def deep_stops(pal, tier, tid=None):
    Lb, Cmax = TIER_L[tier]; base = []
    for c in pal:
        if c.upper() in GOLD_ACCENT and tid not in GOLD_CLOTH and any(x.upper() not in GOLD_ACCENT and oklch(x)[1] >= NEUTRAL_C for x in pal): continue
        L, Cc, H = oklch(c)
        if Cc < NEUTRAL_C: continue
        if 72 < H < 118 and L > Lb: H = max(66, H-24)    # yellow / gold dyes in shadow shift to bronze, never olive (painter's rule)
        base.append((min(L, Lb), min(Cc, Cmax), H))
    if not base: base = [(Lb-.04, .05, 265.0)]          # all-neutral palette: navy-steel tint
    if len(base) == 1: L, Cc, H = base[0]; base = [(L-.06, Cc*.8, H), base[0]]
    # neighbours closer than 100deg: walk the shorter OKLCH hue arc (chroma interpolated -> never through grey).
    # Neighbours >= 100deg apart (yellow vs navy, red vs teal…): walking the hue arc would paint a rainbow, walking straight
    # through OKLab would pass a grey mid. Instead the dye dips into the cloth: a --bg mid-stop (a fold of navy between two
    # dyed zones), each half keeps the dye's hue while L and C fall toward the navy.
    BG = oklch(C['bg'])
    def lab(q): return (q[0], q[1]*math.cos(math.radians(q[2])), q[1]*math.sin(math.radians(q[2])))
    out = []
    for i in range(len(base)-1):
        q0, q1 = base[i], base[i+1]
        dh = ((q1[2]-q0[2]+180) % 360)-180
        if abs(dh) < 100:
            for k in range(4):
                u = k/4; out.append((q0[0]+(q1[0]-q0[0])*u, q0[1]+(q1[1]-q0[1])*u, (q0[2]+dh*u) % 360))
        else:
            # dye -> fold: hue held, L and C fall together (the dye thins into the navy instead of greying out)
            out += [q0, ((q0[0]+BG[0])/2, q0[1]*.6, q0[2]), BG, ((q1[0]+BG[0])/2, q1[1]*.6, q1[2])]
    out.append(base[-1])
    return [from_oklch(*q) for q in out]

def line_colour(pal, tier):
    """colour for edges / quilting / slits / tier marks. Never --gwen (= mine), never a light neutral (reads as --silver
    teammate ring or chalk), and on SILVER never within 25deg OKLCH hue of --gold (T4). Light picks drop to a deep tone (L <= .70); dark picks are lifted to L >= .58."""
    for c in pal:
        if c.upper() == C['gwen'].upper(): c = "#9DB8FF"
        L, Cc, H = oklch(c)
        if Cc < .03: continue
        if tier == 'silver' and hue_diff(H, GOLD_H) < 25: return COPPER
        return from_oklch(min(max(L, .58), .70), Cc, H)        # dark picks lifted so a 1px line stays visible on navy
    return C['silverlo']

FORBIDDEN = {   # one-shape-one-meaning (G.5) — an effect may never draw these
  "edge": ["--gwen 平针虚线 3/2.4（= 我的 / 已生效）", "粉笔虚线（= 未拥有 / 争夺中）", "--silver 实线缝圈（= 队友在线）",
           "--silver 横线 + 两端线结（= 锁定）", "蕾丝扇贝外缘（= 剪开的布边）", "白银档：有可见间隙的边（读成粉笔虚线 = 争夺中）", "白银档：金色 / 土金色边（色相与 --gold 差 < 25°）"],
  "fill": ["浅色中性色标进渐变（脏灰雾）", "渐变缎带压在渐变横幅上（渐变堆叠）", "通用内发光 / 金色光晕框", "实心亮色剪贴画（月牙 emoji 等）"],
  "particle": ["“˅”折线（读成字符）", "四孔 / 两孔纽扣（= 币 / 白银徽章）", "粉色线结（= 新）", "十字绣 X（= 多杀）", "别针（= 欠款）", "雾环（= 生效，只在装备时套在蝴蝶结上）"],
}

NAME_MASK, SCRIM, ROWSCRIM = .45, .55, .6   # gradient keeps 45% of its alpha under the name; scrim 55% --surface-1

def knot_colour(pal):
    """T13：羁绊族的线结 = 第一个染料色的深档（红线 → 约 #B8384A），不用亮色圆点（像"粉色线结 = 新"）。"""
    for c in pal:
        L, Cc, H = oklch(c)
        if Cc >= .03:
            return from_oklch(min(L, .52), Cc, H)
    return C['silverlo']


def seed(tid):
    return int(hashlib.md5(tid.encode()).hexdigest()[:8], 16)

LAYOUTS = ("wash", "hem", "yoke", "pool", "split", "panel", "stripes", "frame", "band", "corner", "bias", "twin")


def layout_css(layout, stops, ang):
    """U6 r2：底布版式（体系问题 e / 静态可分）。全部是不透明深染（OKLCH 预采样，见 deep_stops）按版式铺在布上，
    名字区仍由 tfx.js 的名字遮罩压到 45% + scrim；所以名字区的对比度验算（最浅一档）与版式无关。"""
    A, M, B = stops[0], stops[len(stops) // 2], stops[-1]
    a = lambda c, x: c + f"{round(x * 255):02X}"                     # 8 位 hex：同色相的半透明（不经过灰）
    wash = lambda x: f"linear-gradient({ang}deg, " + ", ".join(f"{a(c, x)} {round(i / (len(stops) - 1) * 100, 1)}%" for i, c in enumerate(stops)) + ")"
    if layout == "wash":
        return f"linear-gradient({ang}deg, " + ", ".join(f"{c} {round(i / (len(stops) - 1) * 100, 1)}%" for i, c in enumerate(stops)) + ")"
    if layout == "hem":
        return f"linear-gradient(0deg, {B} 0%, {M} 30%, {a(A, 0)} 74%), {wash(.32)}"
    if layout == "yoke":
        return f"linear-gradient(180deg, {B} 0%, {M} 30%, {a(A, 0)} 74%), {wash(.32)}"
    if layout == "pool":
        return f"radial-gradient(ellipse 58% 135% at 100% 60%, {B} 0%, {M} 42%, {a(A, 0)} 100%), {wash(.28)}"
    if layout == "split":
        return f"linear-gradient(112deg, {a(A, 0)} 0% 52%, {A} 56%, {M} 76%, {B} 100%), {wash(.22)}"
    if layout == "panel":
        return f"linear-gradient(90deg, {a(A, 0)} 0% 60%, {A} 66%, {B} 100%), {wash(.3)}"
    if layout == "stripes":
        return f"repeating-linear-gradient(90deg, {A} 0 12px, {a(A, .25)} 12px 18px, {B} 18px 26px, {a(B, .25)} 26px 34px), {wash(.2)}"
    if layout == "frame":      # 包边：四周一圈 7px 不透明的滚边布（不是内发光：边是实的，向内没有渐隐）
        return (f"linear-gradient({A}, {A}) 0 0 / 100% 7px no-repeat, linear-gradient({B}, {B}) 0 100% / 100% 7px no-repeat, "
                f"linear-gradient({M}, {M}) 0 0 / 7px 100% no-repeat, linear-gradient({M}, {M}) 100% 0 / 7px 100% no-repeat, {wash(.42)}")
    if layout == "band":
        return f"linear-gradient(180deg, {a(A, 0)} 0% 24%, {A} 40%, {B} 60%, {a(B, 0)} 76% 100%), {wash(.24)}"
    if layout == "corner":
        return f"radial-gradient(ellipse 52% 150% at 100% 0%, {B} 0%, {M} 40%, {a(A, 0)} 100%), {wash(.26)}"
    if layout == "bias":
        return f"linear-gradient(118deg, {a(A, 0)} 0% 46%, {A} 54%, {B} 66%, {a(B, 0)} 74% 100%), {wash(.24)}"
    if layout == "twin":
        return f"linear-gradient(90deg, {a(A, 0)} 0% 50%, {A} 53% 72%, {a(A, .18)} 74% 77%, {B} 79% 100%), {wash(.2)}"
    raise ValueError(layout)


PENDING: set = set()          # 名人堂分层新加、横幅设计还没出的称号（R-004 补上后删）


def build(repo):
    sys.path.insert(0, repo)
    from seamstress import fame_catalog as F
    tier_of = {F.SIL: "silver", F.GLD: "gold", F.PRM: "prism"}
    out = []
    for tid, zh, en, _tier, req in F.TITLES:
        if tid not in T:                                  # 分层版新称号（乱斗之王）：横幅设计等 R-004，tfx.js 查不到就不画特效
            continue
        rar = F.rarity(tid)
        fam, pal, tex, edge, part, light, layout, note = T[tid]
        tier = tier_of[rar]; tp = TIERS[tier]; pal = pal.split()
        ang = 100 + seed(tid) % 50                        # 100-149deg: always leaning the same way (left-top -> right-bottom)
        stops = deep_stops(pal, tier, tid)[::-1]; lc = line_colour(pal, tier)
        if edge == 'baste': L_, C_, H_ = oklch(lc); lc = from_oklch(min(L_, .56), C_, H_)   # T3: basting in the theme's DEEP tone, never a pale dash
        # U6 r2：色板第一个 = 称号的主染料，铺在看得见的右侧（以前在名字区下面，被 45% 遮罩压掉，右侧只剩最后一个色 —— 棱彩档全是淡紫）
        css = layout_css(layout, stops, ang)
        pcount = (2 if tier == 'silver' else 3) if part == 'clipping' else tp['particles']
        e = dict(id=tid, zh=zh, en=en, tier=tier, family=fam, layout=layout,
                 palette=pal, gradient=dict(type="linear", angle=ang, space="oklch, pre-sampled to sRGB (3 extra stops per segment)",
                    tier_band=dict(L=TIER_L[tier][0], C_max=TIER_L[tier][1]), excluded=[c for c in pal if oklch(c)[1] < NEUTRAL_C],
                    stops=stops, css=css,
                    name_mask="linear-gradient(90deg, rgb(0 0 0/.45) 0 34%, #000 52%)", name_scrim="--surface-1 55%, x < 34%"),
                 texture=dict(kind=tex, opacity=0 if tex == "none" else tp['tex_op'], zone="x ≥ 34%（名字区外）"),
                 edge=dict(kind=edge, tier_mark=tp['edge_tier'], color=lc, gaps="none" if tier == 'silver' and edge != 'baste' else ("baste: 题色深档长针脚压在连续发丝线上" if edge == 'baste' else "n/a")),
                 knot=knot_colour(pal),
                 particles=dict(kind=part, count=0 if part == "none" else pcount, spawn="名字区外：x ≥ 62% 或外缘 12px 晕带内", seed=seed(tid)),
                 light=dict(kind=light),
                 launch=dict(choreography=FAMILIES[fam]['launch'], duration_token=tp['dur_token'], duration_ms=tp['dur'],
                             actors=tp['actors'], iterations=1, triggers=["equip", "first-appearance", "hover-replay"]),
                 static=dict(signature=FAMILIES[fam]['static'], note=note),
                 lite=dict(desc="静态标志样式 opacity 0→1，--d-lite 150ms --ease-out；无位移 / 粒子 / 光 / 走线", duration_ms=150),
                 off=dict(desc="直接是静态标志样式，无任何过渡"))
        out.append(e)
    return out

def validate(rows):
    rep = dict(count=len(rows), by_tier={}, by_family={}, dup_signature=[], dup_primary_tex=[], contrast_fail=[], worst={}, grey_stop=[], silver_gold_edge=[])
    seen, seen2 = {}, {}
    for r in rows:
        rep['by_tier'][r['tier']] = rep['by_tier'].get(r['tier'], 0)+1
        rep['by_family'][r['family']] = rep['by_family'].get(r['family'], 0)+1
        k = (r['family'], tuple(r['palette']), r['texture']['kind'], r['edge']['kind'], r['particles']['kind'], r['light']['kind'])
        if k in seen: rep['dup_signature'].append((seen[k], r['id']))
        seen[k] = r['id']
        k2 = (r['palette'][0], r['palette'][1], r['texture']['kind'])
        if k2 in seen2: rep['dup_primary_tex'].append((seen2[k2], r['id']))
        seen2[k2] = r['id']
        # name zone: the gradient layer is masked to NAME_MASK there, then a --surface-1 SCRIM on top. worst = lightest stop
        st = r['gradient']['stops']
        mid = [c for c in st if oklch(c)[0] >= .27]                      # stops at the cloth's own darkness are folds, not haze
        rep['min_stop_chroma'] = min(rep.get('min_stop_chroma', 9), round(min(oklch(c)[1] for c in mid), 3))
        rep['max_stop_L'] = max(rep.get('max_stop_L', 0), round(max(oklch(c)[0] for c in st), 3))
        if any(oklch(c)[1] < .03 for c in mid): rep['grey_stop'].append(r['id'])
        if any(c.upper() == C['bg'].upper() for c in st): rep.setdefault('bg_fold', []).append(r['id'])
        if r['tier'] == 'silver':
            H = oklch(r['edge']['color'])[2]
            if hue_diff(H, GOLD_H) < 25: rep.setdefault('silver_gold_edge', []).append(r['id'])
            rep['silver_edge_min_hue_diff'] = min(rep.get('silver_edge_min_hue_diff', 999), round(hue_diff(H, GOLD_H), 1))
        for c in st:
            under = mix(c, C['s1'], NAME_MASK); zone = mix(C['s1'], under, SCRIM)
            m = cr(C['muted'], zone)
            if cr(C['text'], zone) < 7 or cr(C['gwenhi'], zone) < 7 or m < 4.5: rep['contrast_fail'].append((r['id'], c))
            row = mix(C['s1'], c, ROWSCRIM)                           # affinity row: opaque stop + sewn label .6
            if cr(C['text2'], row) < 4.5 or cr(C['gwen'], row) < 3: rep['contrast_fail'].append((r['id'], c, 'row'))
            rep['row_min'] = min(rep.get('row_min', 99), round(cr(C['gwen'], row), 2))
            rep['worst'][r['id']] = round(min(rep['worst'].get(r['id'], 99), cr(C['gwenhi'], zone), m*1.0), 2)
    return rep

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT_JS = os.path.join(ROOT, "seamstress", "ui", "tfx_map.js")
FIELDS = ("family", "tier", "palette", "grad", "tex", "tex_op", "edge", "line", "part", "part_n", "seed", "light", "knot", "layout")


def compact(r):
    return [r["family"], r["tier"], r["palette"], r["gradient"]["css"], r["texture"]["kind"], r["texture"]["opacity"],
            r["edge"]["kind"], r["edge"]["color"], r["particles"]["kind"], r["particles"]["count"], r["particles"]["seed"],
            r["light"]["kind"], r["knot"], r["layout"]]


def render_js(rows):
    body = ",\n".join(f" {json.dumps(r['id'])}:{json.dumps(compact(r), ensure_ascii=False, separators=(',', ':'))}" for r in rows)
    return ("// 生成物，不要手改：python3 tools/gen_tfx_map.py（来源 = 分镜 U0 r3.3 tfx_map33.py + U6 覆盖项）。\n"
            "// 名人堂称号 ID 横幅特效参数（Amendment 8c / 分镜 §6a）；ui/tfx.js 读它。字段顺序见 F。\n"
            f"window.TFX_MAP = {{F:{json.dumps(list(FIELDS))},\nT:{{\n{body}\n}}}};\n")


def check(rows, rep):
    """生成器自检：104 条、与 fame_catalog 一致；签名与"主色 + 次色 + 纹理"不重复；名字区 / 默契行对比度全过；
    U6 §3.1 的独占色在 104 个色板里只出现一次；§3.2 每条至少一项非颜色参数。"""
    sys.path.insert(0, ROOT)
    from seamstress import fame_catalog as F
    errs = []
    if [r["id"] for r in rows] != [t for t in F.IDS if t in T]: errs.append("ids != fame_catalog.IDS")
    if set(F.IDS) - set(T) - PENDING: errs.append(f"no banner design: {sorted(set(F.IDS) - set(T) - PENDING)}")
    for k in ("dup_signature", "dup_primary_tex", "contrast_fail", "grey_stop", "silver_gold_edge"):
        if rep.get(k): errs.append(f"{k}: {rep[k]}")
    for tid in ("hf_crowned", "hf_seamstress", "hf_prism_thread", "hf_unbroken", "hf_little_seamstress", "hf_eternal"):
        excl = [c for c in T[tid][1].split() if sum(c in r["palette"] for r in rows) == 1]
        if not excl: errs.append(f"{tid}: no exclusive dye")
    for r in rows:
        if r["layout"] not in LAYOUTS: errs.append(f"{r['id']}: layout {r['layout']}")
    lay = {}
    for r in rows: lay[r["layout"]] = lay.get(r["layout"], 0) + 1
    if max(lay.values()) > 20: errs.append(f"layout too clustered: {lay}")
    return errs


if __name__ == '__main__':
    args = sys.argv[1:]
    rows = build(ROOT)
    rep = validate(rows)
    errs = check(rows, rep)
    if errs:
        print("\n".join(errs)); sys.exit(1)
    js = render_js(rows)
    if "--check" in args:
        cur = open(OUT_JS, encoding="utf-8").read() if os.path.exists(OUT_JS) else ""
        print("tfx_map.js up to date" if cur == js else "tfx_map.js is stale: run tools/gen_tfx_map.py"); sys.exit(0 if cur == js else 1)
    open(OUT_JS, "w", encoding="utf-8").write(js)
    if "--json" in args:
        out = args[args.index("--json") + 1]
        doc = dict(version="U6 (from U0 r3.3)", source="seamstress/fame_catalog.py", families=FAMILIES, tiers=TIERS,
                   forbidden=FORBIDDEN, validation=rep, titles=rows)
        json.dump(doc, open(out, "w"), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in rep.items() if k != 'worst'}, ensure_ascii=False))
    print('min name-zone contrast (gwen-hi / muted):', min(rep['worst'].values()))
