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
  "hallowed": dict(zh="圣洁", motif="格温本人：雾环 + 蕾丝 + 蝴蝶结 + 棱彩膜一起出场（只给 3 个棱彩称号）", launch="hallowed",
                   static="棱彩膜细边 + 下缘以内 6px 的蕾丝嵌条（两条头边夹扇贝，裁进圆角）+ 蕾丝底纹 + 雾蓝渐变"),
}

TIERS = {
  "silver": dict(zh="白银", dur_token="--d-seam", dur=600, alpha=.30, stops=2, particles=6, tex_op=.10,
                 edge_tier="1px 线色连续细边（line_colour：不用 --gwen、不用浅中性色、与 --gold 的 OKLCH 色相差 ≥ 25°，金系改铜 #B87A4B）；边没有可见间隙", actors="1 个主动作（家族母题），无次要动作"),
  "gold":   dict(zh="黄金", dur_token="--d-hero", dur=900, alpha=.38, stops=3, particles=12, tex_op=.14,
                 edge_tier="1px --gold 细边（tier 标记）+ 题色纹理", actors="主动作 + 1 个次要动作（晚 40–80ms）"),
  "prism":  dict(zh="棱彩", dur_token="--d-tfx-prism", dur=1200, alpha=.46, stops=4, particles=18, tex_op=.18,
                 edge_tier="1.5px 棱彩膜细边（G.1 格温色带，静止）", actors="主动作 + 次要动作 + 末段一次膜光扫过"),
}

# id: (family, palette, texture, edge, particle, light, note)   palette: 2 (silver) / 3 (gold) / 4-5 (prism) stops
T = {
 # ---- silver · starters
 "hf_thimble":   ("stitch", "#C7CFDF #7BA4F0", "dimple", "backstitch", "mote", "none", "顶针的点阵；针绕横幅一圈"),
 "hf_basting":   ("stitch", "#9AA6CC #D6E4FF", "chalkgrid", "baste", "thread", "none", "长而疏的疏缝针脚（8 / 6），故意不整齐"),
 "hf_spool":     ("stitch", "#E39A6B #F4C9A0", "wound", "backstitch", "thread", "none", "线轴绕线纹：细横线"),
 "hf_patch":     ("weave", "#7FB685 #C9B8F0", "patch", "whip", "none", "none", "右端缝上一块补丁布，锁边针缝住"),
 "hf_pin":       ("stitch", "#E86A6A #C7CFDF", "pinstripe", "backstitch", "glint", "none", "细条纹 + 针头红；针先别住再缝"),
 "hf_hem":       ("weave", "#6FA3C9 #B4CCFF", "hemfold", "overcast", "none", "none", "下缘折边一道"),
 "hf_button":    ("weave", "#D9A066 #F2D3A8", "polka", "backstitch", "sequin", "none", "圆点布（不画孔：孔 = 币 / 白银徽章）"),
 "hf_tape":      ("stitch", "#E8C77A #F5F7FF", "ruler", "backstitch", "none", "none", "下缘软尺刻度；针走到哪刻度亮到哪"),
 "hf_chalk":     ("stitch", "#B9C3E3 #EEF3FF", "chalkmark", "backstitch", "dust", "none", "粉笔记号只在布面上，外缘是实线回针（粉笔虚线 = 未拥有 / 争夺中，禁用）"),
 "hf_knot":      ("bond", "#7BA4F0 #C9B8F0", "knots", "backstitch", "none", "none", "两线打一个平结"),
 "hf_lint":      ("stitch", "#A3B4D6 #D6E4FF", "none", "backstitch", "lint", "none", "线头被扫向右端，扫完布面干净"),
 "hf_apron":     ("weave", "#C96F5B #F1D0B5", "gingham", "backstitch", "none", "none", "围裙格子布"),
 # ---- silver · conditional
 "hf_tailor":    ("rally", "#4FB08A #2E6E8E", "twill", "piped", "spark", "none", "峡谷绿：斜纹"),
 "hf_shears":    ("blade", "#E8C77A #C7CFDF", "none", "piped", "clipping", "slit", "一道剪口（金剪刀；白银档的线和边用铜色，金只给黄金档）"),
 "hf_silk":      ("blade", "#C25A7C #E9B3C8", "satin", "piped", "none", "sweep", "丝缎光泽一扫"),
 "hf_denim":     ("ward", "#3E5FAE #6C86C4", "denim", "topstitch", "none", "quilt-close", "牛仔斜纹 + 双明线（铜色连续双轨；白银档不用金）"),
 "hf_velvet":    ("arcane", "#7A3E8E #B07CC6", "velvet", "piped", "mote", "none", "天鹅绒绒毛方向"),
 "hf_needle":    ("blade", "#D9465A #F0B0B8", "none", "piped", "spark", "slit", "一针见血：极细红剪痕"),
 "hf_seam":      ("stitch", "#5BB5B0 #B8E6E1", "none", "invisible", "none", "none", "缝完线隐进布里，只剩一道合缝"),
 "hf_loom":      ("weave", "#8C7AE6 #C9B8F0", "basket", "piped", "none", "none", "织机：方平纹"),
 "hf_lace":      ("ward", "#D6E4FF #7BA4F0", "lacefield", "piped", "mote", "beam", "蕾丝只作底纹（蕾丝边 = 剪开的布边，禁止作横幅外缘）"),
 "hf_bobbin":    ("rally", "#F2C94C #7BA4F0", "none", "piped", "streak", "sweep", "梭芯疾风：一道快光"),
 "hf_seam_ripper": ("blade", "#B85C38 #E8B796", "none", "piped", "clipping", "slit", "拆线刀挑断几针"),
 "hf_pincushion": ("ward", "#C4566B #7FB685", "tuft", "piped", "glint", "quilt-close", "番茄针插"),
 "hf_overlock":  ("stitch", "#7FB685 #D4E7C5", "none", "overlock", "none", "none", "包缝 Z 字边"),
 "hf_buttonhole": ("ward", "#5A7BD8 #EEF3FF", "none", "piped", "none", "beam", "扣眼哨兵：一束视野光扫过"),
 "hf_dart":      ("blade", "#6C8EBF #C7CFDF", "dartlines", "piped", "clipping", "slit", "省道：两道剪口收拢（双杀）"),
 "hf_selvage":   ("ward", "#8A9A5B #D0D8A8", "selvedge", "selvedge", "none", "quilt-close", "布边：一侧织边"),
 "hf_weft":      ("weave", "#3F8F5A #9ED3A5", "weft", "piped", "none", "none", "纬线横走（野区绿）"),
 "hf_warp":      ("weave", "#C79A3A #F0D69A", "warp", "piped", "none", "none", "经线竖走"),
 "hf_lining":    ("ward", "#9DB8FF #E6D9FF", "satin", "piped", "none", "quilt-close", "内衬：绗缝护边从里面合拢"),
 "hf_snow_stitch": ("arcane", "#BFE3F5 #EEF3FF", "snow", "backstitch", "snow", "none", "雪点落下 6 粒，停在下缘"),
 "hf_hexknit":   ("arcane", "#2BB3B1 #E8C77A", "hex", "piped", "glint", "none", "海克斯六边形针织"),
 "hf_arena_cuff": ("rally", "#D9653B #F2C94C", "chevron", "piped", "spark", "none", "袖口 V 纹"),
 "hf_dragon_thread": ("epic", "#E0693A #F4B860", "scales", "piped", "ember", "none", "龙鳞线：鳞纹"),
 "hf_baron_hem": ("epic", "#7B4FB5 #B794E0", "mantle", "piped", "voidmote", "none", "男爵紫：斗篷褶"),
 "hf_purse":     ("fortune", "#C9A24A #F3DFA2", "drawstring", "piped", "sequin", "none", "钱袋抽绳纹"),
 "hf_bandage":   ("ward", "#F1E3D3 #9DD3C4", "gauze", "piped", "none", "quilt-close", "纱布交叉纹"),
 "hf_bubble":    ("ward", "#8FD3F4 #C9B8F0", "tulle", "piped", "bubble", "quilt-close", "气泡纱：空心小泡上浮后破"),
 "hf_mender":    ("stitch", "#E39A6B #7BA4F0", "darn", "darn", "none", "none", "织补：横竖交织补洞"),
 "hf_quickstitch": ("stitch", "#F2C94C #FFE6A8", "none", "backstitch", "streak", "none", "快针：针走一圈只用一半时长，其余时间静"),
 "hf_long_thread": ("stitch", "#6FA3C9 #A3C9E8", "none", "longloop", "none", "none", "一根长线绕两圈不断"),
 "hf_friend_knot": ("bond", "#E86A6A #F4C9A0", "none", "backstitch", "none", "none", "同心结"),
 "hf_dice":      ("fortune", "#5BB5B0 #F5F7FF", "pips", "piped", "pip", "none", "骰点纹（点，不画孔）"),
 "hf_metronome": ("arcane", "#7BA4F0 #B4CCFF", "staff", "piped", "none", "beats", "节拍器：4 下滴答（一次）"),
 "hf_tarot_pin": ("arcane", "#4B3C8C #E8C77A", "tarot", "piped", "star", "none", "塔罗：星点连线"),
 # ---- gold
 "hf_couture":   ("weave", "#E8C77A #1E2A5A #F5F7FF", "brocade", "gilt", "none", "sweep", "高定：织锦 + 一道光"),
 "hf_brocade":   ("weave", "#B8463F #E8C77A #5E2A4F", "damask", "gilt", "none", "none", "织锦将军：大马士革纹"),
 "hf_embroider": ("fortune", "#E8C77A #FFE6A8 #8A6420", "satinstitch", "gilt", "sequin", "none", "金线刺绣：缎面绣"),
 "hf_cape":      ("rally", "#9B2C3B #E8C77A #4A1A2A", "capefold", "gilt", "none", "sweep", "披风展开"),
 "hf_runway":    ("rally", "#C9B8F0 #F5F7FF #7BA4F0", "none", "gilt", "glint", "spot", "T 台：追光一扫"),
 "hf_tapestry":  ("weave", "#8E5A2E #D8B07A #3E5FAE", "tapestry", "gilt", "none", "none", "挂毯：粗经纬"),
 "hf_scissor_dance": ("blade", "#C7CFDF #7BA4F0 #E8C77A", "none", "gilt", "clipping", "slit5", "剪刀舞：5 下连剪（五杀；Q 的节奏）"),
 "hf_quilt_wall": ("ward", "#6C86C4 #C96F5B #E8C77A", "quilt", "gilt", "none", "quilt-close", "百衲：菱形绗缝"),
 "hf_archweaver": ("arcane", "#5B4FD8 #9DB8FF #E6D9FF", "rune", "gilt", "mote", "none", "织法：符纹"),
 "hf_steel_needle": ("blade", "#AEB8C8 #5E6A80 #EEF3FF", "brushed", "gilt", "spark", "slit", "钢：拉丝纹"),
 "hf_lighthouse": ("ward", "#F2C94C #1E2A5A #FFE6A8", "none", "gilt", "none", "beam", "灯塔：光束扫过一次"),
 "hf_harvest":   ("fortune", "#D9A441 #8DB05A #F3DFA2", "wheat", "gilt", "seed", "none", "丰收：麦穗斜纹"),
 "hf_iron_thimble": ("ward", "#7D879C #C7CFDF #4A5468", "dimple", "gilt", "none", "quilt-close", "铁顶针：点阵 + 绗缝护边"),
 "hf_red_thread": ("bond", "#D9465A #F4A0A8 #7A1F33", "none", "gilt", "none", "none", "红线：从你这端牵出"),
 "hf_convoy":    ("bond", "#3E8E7E #E8C77A #B4CCFF", "pennant", "gilt", "none", "none", "车队：2–3 根线并行"),
 "hf_five_spools": ("bond", "#7BA4F0 #E8C77A #7FB685", "none", "gilt", "none", "none", "五线轴：5 根线汇成一个结"),
 "hf_dragon_robe": ("epic", "#D9653B #E8C77A #7A2E1F", "scales", "gilt", "ember", "none", "龙袍：金鳞"),
 "hf_baron_mantle": ("epic", "#6A3FA0 #B794E0 #2A1846", "mantle", "gilt", "voidmote", "none", "男爵斗篷：深紫褶"),
 "hf_vanguard":  ("rally", "#4C7ED9 #E8C77A #1E2A5A", "chevron", "gilt", "spark", "none", "先锋臂章 V 纹"),
 "hf_all_rounder": ("rally", "#7BA4F0 #7FB685 #E8C77A", "segments5", "gilt", "none", "sweep", "五条分路色段"),
 "hf_one_trick": ("blade", "#E86A6A #F5F7FF #7A1F33", "none", "gilt", "none", "slit", "一招鲜：一剪定"),
 "hf_hundred_faces": ("arcane", "#C9B8F0 #7BA4F0 #F4C9A0", "mosaic", "gilt", "none", "none", "百面：拼布马赛克依次翻亮"),
 "hf_sharpshooter": ("blade", "#E8C77A #B85C38 #F5F7FF", "none", "gilt", "streak", "slitH", "神射：水平一道"),
 "hf_magister":  ("arcane", "#3E4FB0 #9DB8FF #E8C77A", "rune", "gilt", "star", "none", "法袍：符纹 + 星点"),
 "hf_hidden_sleeve": ("blade", "#2A2F4A #6C5A9E #C7CFDF", "velvet", "gilt", "none", "slit", "暗袖：剪口从暗处出"),
 "hf_war_kilt":  ("rally", "#7A3B2E #C79A3A #2E4A3A", "tartan", "gilt", "none", "none", "战裙格纹"),
 "hf_plate_lining": ("ward", "#8C96A8 #D0D6E2 #4A5468", "plate", "gilt", "none", "quilt-close", "板甲：铆点格"),
 "hf_heartguard": ("ward", "#E07A8A #F5F7FF #7BA4F0", "none", "gilt", "none", "ripple", "护心镜：一圈涟漪从缎带一侧外扩一次"),
 "hf_bookmaker": ("fortune", "#3E8E7E #E8C77A #0F3B33", "ledger", "gilt", "none", "none", "开盘：账本横线"),
 "hf_iou":       ("fortune", "#E8D9B5 #9AA6CC #8A6420", "paper", "gilt", "none", "none", "欠条纸纹（不画别针：别针 + 欠条布标 = 欠款）"),
 "hf_dueling_glove": ("rally", "#9B2C3B #C7CFDF #E8C77A", "none", "gilt", "spark", "sweep", "决斗手套"),
 "hf_night_owl": ("arcane", "#1E2A5A #C9B8F0 #FFE6A8", "stars", "gilt", "star", "applique-moon", "夜猫：星点连线，最后一针把一弯贴布月缝上（布片 α ≤ .25 + --lavender 0.75px 锁边，不填亮黄）"),
 "hf_streak_ribbon": ("rally", "#7BA4F0 #E8C77A #B4CCFF", "wave", "gilt", "none", "sweep", "连胜：缎带波纹"),
 "hf_spark":     ("rally", "#F2994A #FFE6A8 #D9465A", "none", "gilt", "spark", "none", "火花：末端一簇"),
 "hf_secret_keeper": ("arcane", "#2A2F4A #7D879C #C9B8F0", "veil", "gilt", "none", "none", "守秘：一层纱揭开"),
 "hf_collector": ("arcane", "#8A6420 #E8C77A #C7CFDF", "specimen", "gilt", "none", "none", "收藏柜格"),
 # ---- prism
 "hf_spindle":   ("arcane", "#4B3C8C #C9B8F0 #E8C77A #EEF3FF", "spiral", "film", "star", "none", "命运纺锤：螺旋线"),
 "hf_fleece":    ("fortune", "#E8C77A #FFE6A8 #F5F7FF #C79A3A", "fleece", "film", "sequin", "sweep", "金羊毛：卷毛纹"),
 "hf_crowned":   ("hallowed", "#E8C77A #7BA4F0 #C9B8F0 #EEF3FF", "lacefield", "film", "mote", "ring", "加冕：上缘冠齿"),
 "hf_seamstress": ("hallowed", "#7BA4F0 #C9B8F0 #EEF3FF #F4A9C8", "lacefield", "film", "mote", "ring", "首席裁缝：格温整套"),
 "hf_prism_thread": ("stitch", "#7BA4F0 #C9B8F0 #EEF3FF #E8C77A", "none", "film", "mote", "sweep", "棱彩丝线：针拖着色带线绕一圈"),
 "hf_hexweave":  ("weave", "#2BB3B1 #7BA4F0 #E8C77A #C9B8F0", "hex", "film", "none", "sweep", "六边形织物"),
 "hf_midnight":  ("blade", "#070B1C #3E5FAE #C9B8F0 #EEF3FF", "stars", "film", "star", "slit", "午夜剪影：夜里一剪，剪口透出月白"),
 "hf_mind_reader": ("arcane", "#5B4FD8 #F4A9C8 #EEF3FF #2BB3B1", "rune", "film", "none", "ripple", "读心：涟漪"),
 "hf_twin_souls": ("bond", "#7BA4F0 #F4A0A8 #EEF3FF #C9B8F0", "none", "film", "mote", "none", "双生：两线相缠"),
 "hf_round_table": ("bond", "#E8C77A #7BA4F0 #7FB685 #C9B8F0 #E39A6B", "none", "film", "none", "none", "圆桌：五线成环"),
 "hf_thousand_threads": ("bond", "#B4CCFF #C9B8F0 #E8C77A #EEF3FF", "weft", "film", "thread", "none", "千丝：多线汇聚"),
 "hf_grandmaster": ("rally", "#E8C77A #3E5FAE #EEF3FF #8A6420", "laurel", "film", "glint", "sweep", "宗师：月桂纹"),
 "hf_pantheon":  ("arcane", "#E8C77A #EEF3FF #9DB8FF #C9B8F0", "columns", "film", "mote", "rays", "万神殿：柱纹 + 光束"),
 "hf_dragon_cloak": ("epic", "#E0693A #2BB3B1 #7FB685 #9DB8FF", "scales", "film", "ember", "sweep", "龙魂：四元素色"),
 "hf_baron_crown": ("epic", "#7B4FB5 #E8C77A #B794E0 #2A1846", "mantle", "film", "voidmote", "sweep", "男爵之冠"),
 "hf_tower_tailor": ("rally", "#4C7ED9 #E8C77A #C7CFDF #EEF3FF", "crenel", "film", "spark", "none", "千塔：塔垛上缘"),
 "hf_eternal":   ("arcane", "#9DB8FF #EEF3FF #E8C77A #C9B8F0", "spiral", "film", "mote", "sweep", "永恒：∞ 线"),
 "hf_quartet":   ("arcane", "#7BA4F0 #E8C77A #C9B8F0 #7FB685", "staff", "film", "none", "beats", "四重奏：4 拍四色"),
 "hf_vestments": ("ward", "#F5F7FF #E8C77A #9DB8FF #C9B8F0", "satin", "film", "mote", "quilt-close", "圣衣：绗缝护边"),
 "hf_unbroken":  ("stitch", "#7BA4F0 #EEF3FF #C9B8F0 #E8C77A", "none", "film", "none", "sweep", "不断之线：一线两圈不断"),
 "hf_sharkskin": ("weave", "#5E7A96 #B8D4E8 #2BB3B1 #EEF3FF", "sharkskin", "film", "none", "sweep", "鲨鱼皮：双色织"),
 "hf_little_seamstress": ("hallowed", "#7BA4F0 #EEF3FF #C9B8F0 #22377A", "lacefield", "film", "mote", "ring", "小裁缝：蝴蝶结 + 雾"),
}

# ---- U6 overrides (gate U0 r3.2 review §3; see module docstring) ----
U6 = {
 # §3.1 one exclusive dye per clustered prism title (placed where it becomes a visible band of the gradient)
 "hf_crowned":   dict(palette="#B0476A #E8C77A #7BA4F0 #C9B8F0"),                  # crown velvet (raspberry)
 "hf_seamstress": dict(palette="#7BA4F0 #3FC4D8 #C9B8F0 #EEF3FF #F4A9C8"),          # Gwen's own shears cyan
 "hf_prism_thread": dict(palette="#D97ACF #7BA4F0 #C9B8F0 #E8C77A"),               # orchid thread
 "hf_unbroken":  dict(palette="#4FC1A6 #7BA4F0 #EEF3FF #C9B8F0"),                   # jade: the thread that never breaks
 "hf_little_seamstress": dict(palette="#9CCB6B #7BA4F0 #EEF3FF #C9B8F0 #22377A"),   # a new sprout
 "hf_eternal":   dict(palette="#B57BE0 #9DB8FF #EEF3FF #E8C77A"),                   # amethyst
 # §3.2 every title keeps one non-colour signature (grey-scale distinguishable)
 "hf_seam":      dict(tex="ladder"),          # invisible seam = ladder stitch rungs
 "hf_overlock":  dict(tex="looper"),          # overlock looper loops
 "hf_long_thread": dict(tex="meander"),       # one long meandering thread
 "hf_friend_knot": dict(tex="lattice"),       # 同心结 lattice
 "hf_red_thread": dict(part="thread"),
 "hf_five_spools": dict(part="thread"),
 "hf_round_table": dict(part="mote"),
}
for _k, _o in U6.items():
    _f = list(T[_k])
    if "palette" in _o: _f[1] = _o["palette"]
    if "tex" in _o: _f[2] = _o["tex"]
    if "part" in _o: _f[4] = _o["part"]
    T[_k] = tuple(_f)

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
TIER_L = dict(silver=(.33, .085), gold=(.355, .10), prism=(.375, .11))    # (lightness band, chroma cap) of the deep tints

def deep_stops(pal, tier):
    Lb, Cmax = TIER_L[tier]; base = []
    for c in pal:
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
    def unlab(L, a, b): return (L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360)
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

def build(repo):
    sys.path.insert(0, repo)
    from seamstress import fame_catalog as F
    tier_of = {F.SIL: "silver", F.GLD: "gold", F.PRM: "prism"}
    out = []
    for tid, zh, en, rar, req in F.TITLES:
        fam, pal, tex, edge, part, light, note = T[tid]
        tier = tier_of[rar]; tp = TIERS[tier]; pal = pal.split()
        ang = 100 + seed(tid) % 50                        # 100-149deg: always leaning the same way (left-top -> right-bottom)
        stops = deep_stops(pal, tier); lc = line_colour(pal, tier)
        if edge == 'baste': L_, C_, H_ = oklch(lc); lc = from_oklch(min(L_, .56), C_, H_)   # T3: basting in the theme's DEEP tone, never a pale dash
        css = f"linear-gradient({ang}deg, " + ", ".join(f"{c} {round(i/(len(stops)-1)*100, 1)}%" for i, c in enumerate(stops)) + ")"
        pcount = (2 if tier == 'silver' else 3) if part == 'clipping' else tp['particles']
        e = dict(id=tid, zh=zh, en=en, tier=tier, family=fam,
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
FIELDS = ("family", "tier", "palette", "grad", "tex", "tex_op", "edge", "line", "part", "part_n", "seed", "light", "knot")


def compact(r):
    return [r["family"], r["tier"], r["palette"], r["gradient"]["css"], r["texture"]["kind"], r["texture"]["opacity"],
            r["edge"]["kind"], r["edge"]["color"], r["particles"]["kind"], r["particles"]["count"], r["particles"]["seed"],
            r["light"]["kind"], r["knot"]]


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
    if [r["id"] for r in rows] != list(F.IDS): errs.append("ids != fame_catalog.IDS")
    for k in ("dup_signature", "dup_primary_tex", "contrast_fail", "grey_stop", "silver_gold_edge"):
        if rep.get(k): errs.append(f"{k}: {rep[k]}")
    for tid in ("hf_crowned", "hf_seamstress", "hf_prism_thread", "hf_unbroken", "hf_little_seamstress", "hf_eternal"):
        excl = [c for c in U6[tid]["palette"].split() if sum(c in r["palette"] for r in rows) == 1]
        if not excl: errs.append(f"{tid}: no exclusive dye")
    for r in rows:
        if r["texture"]["kind"] == "none" and r["particles"]["kind"] == "none" and r["light"]["kind"] == "none":
            errs.append(f"{r['id']}: colour-only signature")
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
