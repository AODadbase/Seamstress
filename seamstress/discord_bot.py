"""Discord 机器人战报（2.0.3 WS3；R210 round 2 按 ui-spec v6 重排）。

主消息（Components V2，`IS_COMPONENTS_V2`）一屏看完：一个 Container（色条 = 胜负）里
  整卡一张图 card.png（页眉 → 排名：名次 / 名字 / 本局称号 / 评分 / 这名玩家的短评 | 领先曲线）→ 下拉框"查看某人" →
  一行按钮 [全场排名] [押注] [成就 · n]。没有文字标题、没有页脚、没有 emoji。
报告反馈 1218（2026-12-19，方案乙）：整卡每人带两列维度条 + 右栏本队雷达叠图（GIF 轮换置顶），图里不出现第一人称；
图下一行署名小字「由 某某 的 Seamstress 发出」；删掉 [八维对比] 按钮和维度对比图。
R210 round 3（ui-spec v6.2）：整卡下面第二张图 = 每人走势 trends.png（峡谷且有时间线；竖版设置下改成按钮 [每人走势]）。
其余内容在下拉框 / 按钮后面（只给点击者看的 ephemeral 消息）：某人的雷达卡 + 维度明细图（每个大维度下的小项：名称 · 原始值 ·
小项分；峡谷两页）+ 称号条件、全场排名文字、押注与单挑、成就。整卡画不出来（关了图 / 出错）→ 文字版 + 曲线分图。
评分一律是显示量纲（3.0–16.0，一位小数；换算只在 score8.disp），任何文字都不解释评分口径。

软件不直接连 Discord：把 `bundle()` 打好的包交给 George 自己部署的中转（relay/src/index.js 的 /discord/post），
由中转用机器人 token 发消息、存数据（TTL）、处理交互（校验 Ed25519 签名）、按 `match_id` + 频道去重。中转有四代：
  discord_v 4 = 全部；3（R210 round 2）= 下拉回执还是"雷达卡 + 逐维文字 + 展开小维度"，没有 [每人走势] 按钮（走势图照发）；2（R210 初版）= 没有下拉框 / 维度对比 / 押注按钮 → 换成一行"玩家名"按钮；
  1（2.0.3）= 再没有图片和"全场 / 成就"按钮 → 文字版 + 玩家按钮。
各代主消息在 `bundle()` 里各自按 Discord 上限排好（`alt`），`post()` 按 /ping 的 discord_v 选一条；
**每一条发出去之前都过 `enforce()`**（≤ 40 组件、≤ 4000 字）。发不出去时 PostGame 退回 Webhook（postgame.webhook_v2）。

R210 final：**主消息先发，每人的图后补**。每人的雷达卡 + 维度明细图占了打包时间的大头（峡谷 5 人约 4 秒），而主消息
（整卡 + 走势）不到 1 秒就画好。中转的 /ping 带 `discord_late` → `post_info(players=…)` 先发不带每人图片的包（这时点下拉看到的是
文字版回执），`upload_players()` 在后台线程池里画好再交给 `/discord/players`（回执换成带图的）。旧中转没有这个路由 →
和以前一样画好了一起发（也用线程池）。任何一步画不出来都只少那一张图：主消息、称号、SS币不受影响。

2.2 flow：中转地址一律 `config.relay_url(g)`（默认官方中转；战报走 `config.discord_relay(g)`：官方机器人只在官方中转）。discord_mode 多了 "official" = 官方机器人：设置里只存一把
Link key（OAuth 换来的，对应一个服务器），发包时带 `Authorization: Link <key>`，由官方中转用官方机器人发。自带机器人（"bot"）
只要 token + 频道：Application ID / Public Key 由中转用 token 查（/discord/setup、/discord/post），留着兼容，不再必填。
`setup()` / `official_poll()` / `official_channels()` 是设置页"一步连接"用的中转接口。
"""
from __future__ import annotations

import base64
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from . import config as config_mod
from . import postgame as P

log = logging.getLogger(__name__)

F_V2 = 1 << 15
MAX_COMPONENTS = 40          # Discord：一条消息所有组件（含嵌套）合计上限
MAX_TEXT = 4000              # Discord：一条消息所有 Text Display 合计字数上限
TEXT_BUDGET = 3900           # 留 100 余量
TTL_DAYS = 14
SNOWFLAKE_RE = re.compile(r"^\d{15,21}$")
HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")
TOKEN_RE = re.compile(r"^[\w.-]{20,200}$")
LINK_RE = re.compile(r"^[0-9a-f]{32}$")       # 2.2 flow：官方机器人的 Link key
STATE_RE = re.compile(r"^[0-9a-f]{32}$")      # 2.2 flow：OAuth 的 state
VERIFIER_RE = re.compile(r"^[0-9a-f]{64}$")   # 2.2 fix B1：轮询用的 verifier（state = sha256(verifier) 前 32 hex）
# 邀请链接：只要 bot 权限范围；权限 = 查看频道 1024 + 发送消息 2048 + 嵌入链接 16384 + 附加文件 32768 = 52224
INVITE_PERMS = 1024 + 2048 + 16384 + 32768

BTEXT = {
    "zh": {"expand": "展开小维度", "collapse": "收起", "expired": "这条战报的数据已过期。", "no_image": "本局没有生成这张图。",
           "pick4": "查看某人：雷达 · {n} 个维度和各自的小项评分 · 称号", "trends": "每人走势",
           "lines": "走势图显示谁（可多选）", "lines_picked": "走势 · 已选 {n} 条：", "lines_none": "没有选中任何线。",
           "lines_fail": "这张图暂时画不出来，稍后再选一次。",
           "pick": "查看某人：雷达 · 八维 · 称号条件", "pick_n": {8: "查看某人：雷达 · 八维 · 称号条件", 7: "查看某人：雷达 · 七维 · 称号条件",
                                                    6: "查看某人：雷达 · 六维 · 称号条件"},
           # 报告反馈 1218：「全场 N 人」→「全场排名」、「押注 · 单挑」→「押注」；删掉「八 / 七维对比」按钮（维度条进了整卡）
           # 五语文案登记在 report-feedback-1218/impl/IMPL.md（Discord 侧现在只有 zh / en）
           "board": "全场排名", "extra": "押注", "ach_n": "成就 · {n}",
           "no_ach": "本局没有新成就。", "unrated": "本局未评分。", "team": "队内 {n}", "field": "全场 #{r}/{n}", "gank": "支援到",
           "dead_est": "存活时间按死亡次数估算（客户端未提供）。", "radar": "雷达", "radar_title": "雷达", "matrix_title": "维度对比"},
    "en": {"expand": "Show breakdown", "collapse": "Show less", "expired": "This report has expired.", "no_image": "No image for this game.",
           "pick4": "Pick a player: radar · {n} dimensions with sub-scores · title", "trends": "Trends",
           "lines": "Lines to show (multi-select)", "lines_picked": "Trends · {n} selected: ", "lines_none": "No lines selected.",
           "lines_fail": "Couldn't draw this chart just now. Pick again in a moment.",
           "pick": "Pick a player: radar · ratings · title", "pick_n": {},
           "board": "Full ranking", "extra": "Bets", "ach_n": "Achievements · {n}",
           "no_ach": "No new achievements this game.", "unrated": "This game was not rated.", "team": "team {n}", "field": "game #{r}/{n}",
           "gank": "Helped", "dead_est": "Time alive is estimated from deaths (not reported by the client).", "radar": "Radar",
           "radar_title": "Radar", "matrix_title": "Ratings compared"},
}


def auth_header(g: dict) -> str:
    """2.2 flow：发给中转的 Authorization。official → `Link <key>`；其他 → `Bot <token>`；没填好 → ""。"""
    if str(g.get("discord_mode") or "") == "official":
        key = str(g.get("discord_link_key") or "").strip().lower()
        return "Link " + key if LINK_RE.match(key) else ""
    token = str(g.get("discord_bot_token") or "").strip()
    return "Bot " + token if TOKEN_RE.match(token) else ""


def channel_id(g: dict) -> str:
    """2.2 fix（QA-1 #1）：官方机器人用 discord_official_channel_id，自带机器人用 discord_channel_id（两套分开存）。"""
    return config_mod.discord_channel(g)


def new_verifier() -> tuple[str, str]:
    """2.2 fix B1：(verifier, state)。verifier 只留在本机轮询用；授权链接里只有 state。"""
    import hashlib
    import secrets
    v = secrets.token_hex(32)
    return v, hashlib.sha256(v.encode()).hexdigest()[:32]


def configured(g: dict) -> bool:
    """机器人模式需要：token（official：Link key）、频道 id、中转地址（config.discord_relay：official → 官方中转）。"""
    return (str(g.get("discord_mode") or "") in ("bot", "official") and bool(auth_header(g))
            and bool(SNOWFLAKE_RE.match(channel_id(g)))
            and config_mod.discord_relay(g).startswith("https://"))


def invite_url(app_id: str, perms: int = INVITE_PERMS) -> str:
    """邀请链接。R212：语音播报另外要"连接 + 说话"（perms = voice.INVITE_PERMS）。"""
    app_id = str(app_id or "").strip()
    if not SNOWFLAKE_RE.match(app_id):
        return ""
    return f"https://discord.com/oauth2/authorize?client_id={app_id}&scope=bot&permissions={int(perms)}"


def endpoint_url(relay: str) -> str:
    relay = str(relay or "").strip().rstrip("/")
    return relay + "/discord/interactions" if relay.startswith("https://") else ""


# ---------------------------------------------------------------- 文字
def _text(c: str) -> dict:
    return {"type": 10, "content": c}


def _btn(label: str, cid: str) -> dict:
    return {"type": 2, "style": 2, "label": label, "custom_id": cid}


def _gal(name: str, alt: str = "") -> dict:
    item = {"media": {"url": f"{{IMG}}/{name}.png"}}
    if alt:
        item["description"] = alt[:1000]
    return {"type": 12, "items": [item]}


def _plain_name(name, n: int = 16) -> str:
    s = str(name or "").split("#")[0].strip() or "?"
    return s if len(s) <= n else s[:n - 1] + "…"


def _btn_rows(rows: list) -> list:
    """旧中转（没有下拉框）：一行最多 5 个"玩家名"按钮（= 详情）；最多两行。"""
    out = []
    for i in range(0, min(len(rows), 10), 5):
        out.append({"type": 1, "components": [_btn(_plain_name(r["name"], 20), f"ss|{{K}}|{i + j}|d") for j, r in enumerate(rows[i:i + 5])]})
    return out


def members_rows(rep: P.Report, lang: str) -> list:
    """下拉框 / 雷达卡 / 详情对应的玩家行（charts 的行），顺序 = 全软件唯一的 `list_order`：
    峡谷 / 大乱斗 = 我们这一队按队内名次（1–5）；斗魂 = 全场 N 人（队伍名次 → 队内名次；队数 / 每队人数按数据）。"""
    from . import charts
    arena = rep.mode == "CHERRY"
    rows = charts.rank_rows_from_report(rep, "all" if arena else "squad", lang)
    return charts.list_order(rows, arena)


def _select(rows: list, lang: str, n_axes: int = 8, arena: bool = False, level: int = 4) -> dict:
    """下拉框：label `1 · 名字`，description `称号 · 英雄 · 分路 · 13.6`（按 list_order；≤ 25 项）。"""
    from . import charts, score8
    bt = BTEXT[lang]
    opts = []
    pick = list(range(len(rows)))
    if len(pick) > 25:                                    # Discord 上限 25 项：只列前 25，我方队必在内（value 仍是原序号）
        mine = [i for i in pick if rows[i]["mine"] and i >= 25]
        pick = sorted([i for i in pick[:25] if not rows[i]["mine"]][:25 - len(mine) - sum(1 for i in pick[:25] if rows[i]["mine"])]
                      + [i for i in pick[:25] if rows[i]["mine"]] + mine)[:25]
    for i in pick:
        r = rows[i]
        bits = [r["title"], r["champion"], charts.ROLE_SHORT[lang].get(r["role"], ""), score8.disp_text(r["total"]) if r["scored"] else "–"]
        rk = str(r["rank"]) if r["scored"] and r["rank"] else "–"
        if arena:                                         # 斗魂：队伍名次-队内名次
            rk = f"{r['place'] or '–'}-{rk}"
        opts.append({"label": f"{rk} · {_plain_name(r['name'], 80)}"[:100], "value": str(i),
                     "description": " · ".join(b for b in bits if b)[:100]})
    return {"type": 1, "components": [{"type": 3, "custom_id": "ss|{K}|0|s",
                                       "placeholder": (bt["pick4"].format(n=n_axes) if level >= 4 else bt["pick_n"].get(n_axes) or bt["pick"])[:150], "options": opts}]}


def trend_select(options: list, lang: str) -> dict:
    """走势下拉（ui-spec v6.3 §2.2）：多选，`min_values 0 / max_values = 选项数`（12），默认选中 = 主消息图里画的线。
    custom_id `ss|{K}|0|l`（中转按钥匙找本局；规格写的 `trends:<match_id>` 在这里没有用处）。"""
    opts = [{"label": str(o["label"])[:100], "value": str(o["value"])[:100], "description": str(o.get("description") or "")[:100],
             "default": bool(o.get("default"))} for o in options[:25]]
    return {"type": 1, "components": [{"type": 3, "custom_id": "ss|{K}|0|l", "min_values": 0, "max_values": len(opts),
                                       "placeholder": BTEXT[P._lang(lang)]["lines"][:150], "options": opts}]}


def ach_count(rep: P.Report) -> int:
    return P.ach_count(rep)


def n_axes(rep: P.Report) -> int:
    m = rep.score8 or {}
    return len([k for k in (m.get("axes") or P.SIX) if k not in set(m.get("na") or ())])


def message(rep: P.Report, lang: str = "zh", show_enemy: bool = True, hof_found: int | None = None,
            coins: bool = True, fame: bool = True, images: tuple = (), level: int = 4, extra: bool = False,
            alt: str = "", comments: bool = True, ach: bool = True, card: str = "card", trends_alt: str = "",
            layout: str = "wide", trend_options: list | None = None, sign: str = "") -> dict:
    """Components V2 主消息（ui-spec §2.2）。level = 中转代数（5 / 4 / 3 / 2 / 1）。level 5 且有 trend_options → 走势图下面一行多选下拉
    （选完由中转回一条仅你可见的消息，按所选的线重画；主消息永远是默认视图）。
    Container（色条 = 胜负）→ 整卡一张图（`card`；替代文字 = alt）→ 每人走势（`trends`，有才出；layout = "tall" 时不出图，
    改成按钮行第一个 [每人走势]）→ 署名小字 sign（「-# 由 某某 的 Seamstress 发出」，写在文字里、不画进图；空 = 不出）→ 下拉框 →
    一行按钮 [全场排名] [押注] [成就 · n]（2026-12-19 删掉 [八维对比]：维度条和雷达已在整卡里；中转的 `m` 路由留给旧客户端）。
    整卡画不出来（images 里没有 `card`）→ 文字版（标题行 + 一人一行，行末 `· 「短评」`）+ 曲线分图（有的话）。重开 = 一行。
    card = 整卡在中转里的图片名（首发 `card`；短评晚到、编辑替换后 `cardcm`——换了地址 Discord 才会换图）。
    custom_id：`ss|{K}|0|s` 下拉框（值 = 玩家序号）、`ss|{K}|<序号>|d` 详情、`ss|{K}|0|t|m|x|a|v`（v = 每人走势）；`{K}` 由中转换成本局随机钥匙，
    图片地址 `{IMG}/<名>.png` 由中转换成真实地址。show_enemy / hof_found / coins / fame 只为兼容旧调用。"""
    lang = P._lang(lang)
    tx, bt = P.DTEXT[lang], BTEXT[lang]
    images = tuple(images) if level >= 2 else ()
    remake = bool((rep.score8 or {}).get("remake"))
    ok = P.rated(rep) and not remake
    comps: list = []
    if remake:
        comps.append(_text(P.result_title(rep, lang, bold=True) + "\n" + tx["remake_line"]))
    else:
        if "card" in images:
            comps.append(_gal(card, alt))
        else:
            comps.append(_text(P.text_fallback(rep, lang, comments)))
            if "curve" in images:
                comps.append(_gal("curve"))
        tall = layout == "tall"
        if "trends" in images and level >= 3 and not tall:
            comps.append(_gal("trends", trends_alt))
            if level >= 5 and trend_options:
                comps.append(trend_select(trend_options, lang))
        if sign and level >= 2:
            comps.append(_text(sign))
        if rep.sample:
            comps.append(_text("-# " + tx["sample"]))
        rows = members_rows(rep, lang) if ok else []
        if rows:
            if level >= 3:
                comps.append(_select(rows, lang, n_axes(rep), rep.mode == "CHERRY", level))
            else:
                comps.extend(_btn_rows(rows))
        if level >= 2 and ok:
            row = []
            if "trends" in images and level >= 4 and tall:
                row.append(_btn(bt["trends"], "ss|{K}|0|v"))
            if rep.mode != "CHERRY":                       # 斗魂：整卡已经是全场每个人
                row.append(_btn(bt["board"], "ss|{K}|0|t"))
            if level >= 3 and extra:
                row.append(_btn(bt["extra"], "ss|{K}|0|x"))
            n = ach_count(rep)
            if n and ach:                                  # 成就永远最后；0 个 / 设置关 → 不出
                row.append(_btn(bt["ach_n"].format(n=n), "ss|{K}|0|a"))
            if row:
                comps.append({"type": 1, "components": row})
    return enforce({"flags": F_V2, "components": [{"type": 17, "accent_color": P.accent(rep), "components": comps}],
                    "allowed_mentions": {"parse": []}})


def enforce(msg: dict) -> dict:
    """发出去之前的硬性保证（每条机器人消息都过这里，包括给旧中转降级后的）：组件 ≤ MAX_COMPONENTS、文字 ≤ TEXT_BUDGET。
    超了：先删页脚小字，再从后往前删整段（按钮 / 图不删到只剩标题为止），最后截断最长的一段文字。"""
    box = (msg.get("components") or [{}])[0]
    comps = box.get("components")
    if not isinstance(comps, list):
        return msg

    def over() -> bool:
        return count_components(msg) > MAX_COMPONENTS or text_total(msg) > TEXT_BUDGET

    if over() and len(comps) > 1 and comps[-1].get("type") == 10 and comps[-1].get("content", "").startswith("-# "):
        comps.pop()
    while count_components(msg) > MAX_COMPONENTS and len(comps) > 1:
        comps.pop()
    while text_total(msg) > TEXT_BUDGET:
        texts = [c for c in comps if c.get("type") == 10]
        if not texts:
            break
        b = max(texts, key=lambda x: len(x["content"]))
        cut = text_total(msg) - TEXT_BUDGET
        if len(b["content"]) <= 21:
            comps.remove(b)
            continue
        b["content"] = b["content"][: max(20, len(b["content"]) - cut - 1)] + "…"
    return msg


def line_count(msg: dict) -> int:
    """主消息里文字的行数（验收用：5 人局 ≤ 20 行）。"""
    def walk(o):
        if isinstance(o, list):
            return sum(walk(x) for x in o)
        if isinstance(o, dict):
            return (o.get("content", "").count("\n") + 1 if o.get("type") == 10 else 0) + walk(o.get("components") or [])
        return 0
    return walk(msg.get("components") or [])


def count_components(obj) -> int:
    if isinstance(obj, list):
        return sum(count_components(x) for x in obj)
    if isinstance(obj, dict):
        n = 1 if "type" in obj and isinstance(obj.get("type"), int) and "media" not in obj else 0
        return n + count_components(obj.get("components") or []) + (count_components(obj["accessory"]) if "accessory" in obj else 0)
    return 0


def text_total(msg: dict) -> int:
    def walk(o):
        if isinstance(o, list):
            return sum(walk(x) for x in o)
        if isinstance(o, dict):
            return (len(o.get("content", "")) if o.get("type") == 10 else 0) + walk(o.get("components") or [])
        return 0
    return walk(msg.get("components") or [])


# ---------------------------------------------------------------- 详情（下拉框 / 按钮里看到的）
def detail(r: dict, p, rep: P.Report, lang: str, team: list, comment: str = "") -> tuple[str, str]:
    """(收起时, 展开后)。收起 = `**称号** · 条件` + `> 短评`（有才出，不加标签）+ 逐维一行 `输出 14.8 · 队内 1 · 全场 #1/10`
    （按雷达轴顺序；本局不计的维写 `地图 –`）；展开 = 每一维下面再列小维度的原值。r = 这个人的行，team = 同队的行。
    不写评分口径（基线、权重、区间含义都不出现）。"""
    from . import charts, score8
    lang = P._lang(lang)
    bt = BTEXT[lang]
    m = rep.score8 or {}
    na = set(m.get("na") or ())
    axes = [k for k in (m.get("axes") or P.SIX) if k not in na]          # 本局适用的轴（8 / 7 / 6），顺序 = 雷达顺序
    head = []
    if r["title"]:
        head.append(f"**{r['title']}**" + (f" · {r['how']}"[:120] if r["how"] else ""))
    if comment:
        head.append("> " + P.md_escape(comment)[:200])
    if not r["scored"]:
        s = "\n".join(head + [bt["unrated"]])
        return s, s
    n_all = len(rep.players)
    short, full = list(head), list(head)
    if p is not None and getattr(p, "brk", None):
        from . import playstyle
        bl = playstyle.breakdown_text(p.brk, lang)            # 评分 v4：打法 · 强项 +x · 短板 −y
        if bl:
            short.append("-# " + bl)
            full.append("-# " + bl)
    for k in axes:
        lab = charts.AXIS_SHORT[lang].get(k, k)
        v = None if k in na else charts._dim(r, k)
        if v is None:
            short.append(f"{lab} –")
            full.append(f"{lab} –")
            continue
        better = sum(1 for t in team if t["scored"] and (charts._dim(t, k) or 0) > v)
        fr = int((r["ranks"] or {}).get(k, 0) or 0)
        line = f"{lab} **{score8.disp_text(v)}** · {bt['team'].format(n=better + 1)}" + (f" · {bt['field'].format(r=fr, n=n_all)}" if fr else "")
        short.append(line)
        full.append(line)
        for mid, raw, _n in (p.subs or {}).get(k, []) if p is not None else []:
            if mid in score8.PUBLIC_HIDE:
                continue
            name, text = score8.sub_text(mid, raw, lang, {"k": p.kills, "d": p.deaths, "a": p.assists})
            full.append(f"-# {name} {text}")
        if k == "support" and p is not None and getattr(p, "gank_lanes", None):
            lanes = " · ".join(f"{score8.zone_name(z, lang)} {n}" for z, n in sorted(p.gank_lanes.items(), key=lambda kv: -kv[1]))
            full.append(f"-# {bt['gank']}{'：' if lang == 'zh' else ': '}{lanes}")
    if p is not None and P.dead_estimated(p):
        full.append("-# " + bt["dead_est"])
    return "\n".join(short)[:3900], "\n".join(full)[:3900]


def ach_text(rep: P.Report, lang: str) -> str:
    """"成就"按钮（默认版）：隐藏称号 → 本局解锁 → 组排称号（postgame.ach_text，和 Webhook 同一个函数）；没有 → 一句"没有新成就"。"""
    lang = P._lang(lang)
    return P.ach_text(rep, lang, 1500) or BTEXT[lang]["no_ach"]


def ach_views(rep: P.Report, lang: str) -> dict:
    """"成就"按钮的每人版：{ach_vid（puuid 哈希；没有 puuid → Riot ID 小写）: 自己的成就在最前的文字}（postgame.ach_views）。最多 10 份、每份 ≤ 1500 字。"""
    return dict(list(P.ach_views(rep, P._lang(lang), 1500).items())[:10])


def extra_text(rep: P.Report, lang: str, coins: bool = True, fame: bool = True) -> str:
    """"押注 · 单挑"按钮：名人堂点名 + 单挑结果 + SS币押注结算（discord_full 的对应段落）；都没有 → ""。不带 emoji。"""
    lang = P._lang(lang)
    tx = P.DTEXT[lang]
    hook = P.discord_full(rep, lang, False, None, coins=coins, fame=fame)
    es = hook["embeds"]
    rows = []
    first = (es[0].get("description") or "").split("\n")[0] if es else ""
    if first.startswith(tx["fame"]):
        rows.append(first)
    for e in es[2:]:
        if e.get("title") in (tx["hl"], tx["board"], tx["enemy"]):
            continue
        body = (f"**{e['title']}**\n" if e.get("title") else "") + e.get("description", "")
        if body.strip():
            rows.append(body)
    return P.no_emoji(f"**{BTEXT[lang]['extra']}**\n" + "\n\n".join(rows)).replace("　", " ") if rows else ""


def board_text(rep: P.Report, lang: str) -> str:
    """「全场排名」按钮后面仅自己可见的文字：标题 + 图例（粗体 = 发送者所在一方）+ 一人一行。"""
    lang = P._lang(lang)
    return f"**{BTEXT[lang]['board']}**\n" + P.board_text(rep, lang)


def members(rep: P.Report) -> list:
    """我们这一队（`postgame.squad`：总分名次；斗魂 = 我的小队）。"""
    return P.squad(rep)


def radar_png(row: dict, team: list, axes: list, lang: str) -> bytes | None:
    try:
        from . import charts
        data = charts.render_radar_card(dict(row, me=False), [dict(r, me=False) for r in team], axes, lang)    # Discord：不画「我」
        return data if data and len(data) <= P.IMG_MAX else None
    except Exception as e:
        log.info("单人雷达卡生成失败：%s", e)
        return None


def game_pngs(rep: P.Report, lang: str, g: dict | None = None, pack: dict | None = None) -> dict:
    """整局图：{"card": 整卡, "trends": 每人走势}；整卡画不出来 → {"curve": 曲线分图}（配文字版）。画不出来的不放。
    2026-12-19 起不再有维度对比图 matrix（中转的 `m` 路由和 IMAGES_MAX 照旧，给旧客户端）。"""
    pack = pack or P.card_bundle(rep, P._lang(lang), g or {})
    return {k: pack[k] for k in ("card", "curve", "trends") if pack.get(k)}


def subdims_pngs(row: dict, dims: list, lang: str) -> list:
    try:
        from . import charts
        pages = charts.render_subdims(dict(row, me=False), dims, lang) or []
        return pages if all(pg and len(pg) <= P.IMG_MAX for pg in pages) else []
    except Exception as e:
        log.info("维度明细图生成失败：%s", e)
        return []


def reply(i: int, r: dict, dims: list, lang: str, radar: bool, pages: int, alts: list | None = None) -> list:
    """下拉框选中第 i 个人之后的"仅你可见"消息（ui-spec v6.2 §2.4），中转原样发（只把 `{IMG}` 换成图片地址）：
    雷达卡 → 维度明细图（每页一个单项 Gallery）→ `**称号** · 条件`。明细图画不出来 → 每个维度一行标题 `**输出** 7.8`
    + 一个剧透 Container（点开 = 小项，每项一行 `每分钟伤害 812 · 8.4`）。未计分的人 → 一句话。短评不在这里（在整卡上）。"""
    from . import charts
    lang = P._lang(lang)
    out: list = []
    if radar:
        out.append(_gal(str(i)))
    if not r["scored"]:
        return out + [_text(BTEXT[lang]["unrated"])]
    alts = list(alts or [])
    for n in range(pages):
        out.append(_gal(f"{i}p{n + 1}", alts[n] if n < len(alts) else ""))
    if not pages:
        for head, body in charts.subdims_text(dims, lang):
            out.append(_text(head))
            if body:
                out.append({"type": 17, "spoiler": True, "components": [_text(body[:900])]})
    if r["title"]:
        out.append(_text(f"**{r['title']}**" + (f" · {r['how']}"[:120] if r["how"] else "")))
    return out or [_text(_plain_name(r["name"], 32))]


PLAYER_WORKERS = 4       # 每人的图在线程池里画（Pillow 的缩放 / 压缩不占 GIL：4 条线程约快一倍）


def _player_items(rep: P.Report, lang: str) -> list:
    """[(行, PlayerLine | None, 同队的行)]，下拉框 / `players` 的顺序。"""
    rows = members_rows(rep, lang)
    by_key = {p.key: p for p in rep.players}
    return [(r, by_key.get(r.get("key")), [t for t in rows if t["group"] == r["group"]] if rep.mode == "CHERRY" else rows) for r in rows]


def _dims(rep: P.Report, p, r: dict, lang: str) -> list:
    if not r["scored"]:
        return []
    try:
        return P.player_dims(rep, p, lang)
    except Exception:
        log.info("维度明细数据生成失败", exc_info=True)
        return []


def _reply(i: int, r: dict, dims: list, lang: str, radar: bool, pages: int) -> list | None:
    """这个人的整条回执；排不出来 → None（中转退回文字详情）。"""
    try:
        from . import charts
        return reply(i, r, dims, lang, radar, pages, charts.subdims_alt(r, dims, lang) if pages else None)
    except Exception:
        log.info("下拉回执生成失败", exc_info=True)
        return None


def player_pack(rep: P.Report, g: dict) -> list:
    """每人的雷达卡 + 维度明细图 + 带图的回执：[{"png": base64 | "", "pages": [base64], "reply": [...] | None}]，和
    `bundle()["players"]` 同序。在线程池里画；某个人画不出来 → 他那一项是空的（回执保持文字版），不影响别人。
    没评分 / 重开 / 设置里关了图 → []。"""
    from . import charts
    lang = P._lang(g.get("language") or "zh")
    if not (P.rated(rep) and not (rep.score8 or {}).get("remake")) or not g.get("discord_radar", True):
        return []
    items = _player_items(rep, lang)
    axes = charts.head_from_report(rep, lang)["axes"]

    def one(job):
        i, (r, p, team) = job
        out = {"png": "", "pages": [], "reply": None}
        if not r["scored"]:
            return out
        try:
            dims = _dims(rep, p, r, lang)
            png = radar_png(r, team, axes, lang)
            pages = subdims_pngs(r, dims, lang) if dims else []
            out["png"] = base64.b64encode(png).decode() if png else ""
            # v6.2：维度明细图（峡谷两页，其余一页）+ 选中这个人时的整条回执（中转原样发）
            out["pages"] = [base64.b64encode(pg).decode() for pg in pages]
            if png or pages:
                out["reply"] = _reply(i, r, dims, lang, bool(png), len(pages))
        except Exception:
            log.info("每人图片生成失败", exc_info=True)
        return out

    jobs = list(enumerate(items))
    if len(jobs) <= 1:
        return [one(j) for j in jobs]
    with ThreadPoolExecutor(max_workers=min(PLAYER_WORKERS, len(jobs)), thread_name_prefix="report-img") as ex:
        return list(ex.map(one, jobs))


def merge_players(data: dict, pack: list) -> dict:
    """把 `player_pack()` 并进 bundle（旧中转：和主消息一起发）。"""
    for pl, extra in zip(data.get("players") or [], pack or []):
        pl["png"], pl["pages"] = extra.get("png") or "", list(extra.get("pages") or [])
        if extra.get("reply"):
            pl["reply"] = extra["reply"]
    return data


def _trend_pack(rep: P.Report, tr: dict, lang: str) -> dict:
    """v6.3：走势图层包 + 下拉的文字（中转按所选的线合成，不需要软件在线）。"""
    from . import charts
    bt = BTEXT[lang]
    view = tr["layers"]["view"]
    alts = {}
    every = charts.rank_rows_from_report(rep, "all", lang)
    curve = P.curve_of(rep)
    for ln in view["lines"]:
        a = charts.trends_alt(every, curve, lang, [ln["slot"]], me_mark=False)
        alts[ln["slot"]] = a[len(charts.TEXT[lang]["trends_alt"]):].rstrip("。")
    return {"pack": charts.trend_pack(tr["layers"]),
            "options": [dict(o, alt=alts.get(o["value"], "")[:200],
                             short=_plain_name(next(ln for ln in view["lines"] if ln["slot"] == o["value"])["name"], 24)
                             + ((f"（{charts.TEXT[lang]['me']}）" if lang == "zh" else f" ({charts.TEXT[lang]['me']})")
                                if next(ln for ln in view["lines"] if ln["slot"] == o["value"])["me"] else ""))
                        for o in tr["options"]],
            "labels": {"placeholder": bt["lines"], "picked": bt["lines_picked"], "none": bt["lines_none"], "fail": bt["lines_fail"],
                       "alt": charts.TEXT[lang]["trends_alt"], "sep": "；" if lang == "zh" else "; "}}


def bundle(rep: P.Report, g: dict, hof_found: int | None = None, with_images: bool = True, dedup: bool = False,
           player_images: bool = True) -> dict:
    """交给中转的整包。dedup = True（自动发的真实对局）→ 带 `match_id`：同一局、同一个频道只发第一条
    （开黑时几个人都开着软件，"我"= 先发出去的那个人）；手动重发 / 测试不带。
    player_images = False（主消息先发 / 编辑短评时）：不画每人的雷达卡 / 明细图，回执是文字版——之后用 `player_pack()` 补
    （`post_info(players=…)` / `upload_players()`），或者中转里已经有了（编辑不换它们）。"""
    lang = P._lang(g.get("language") or "zh")
    P.roast_privacy(rep, g)                      # 主线 3 ④b：短评开关关掉的人，成就段不显示惨剧成就
    gg = dict(g, discord_radar=bool(with_images and g.get("discord_radar", True)))
    ok = P.rated(rep) and not (rep.score8 or {}).get("remake")
    pack = P.card_bundle(rep, lang, gg)
    imgs = game_pngs(rep, lang, gg, pack)
    coins, fame = bool(g.get("discord_coins", True)), bool(g.get("fame_announce", True))
    extra = extra_text(rep, lang, coins, fame) if ok else ""
    ach_on = P.ach_setting(g, True) != "off"
    kw = dict(images=tuple(imgs), extra=bool(extra), alt=pack["alt"], comments=pack["comments"], ach=ach_on,
              trends_alt=pack.get("trends_alt") or "", layout=pack.get("layout") or "wide", sign=P.sent_line(rep, lang))
    tr = pack.get("trend") if imgs.get("trends") else None
    trend = None
    if tr:
        try:
            trend = _trend_pack(rep, tr, lang)
        except Exception:                                  # 图层包打不出来：战报照发，只是走势图下面没有选线下拉
            log.warning("走势图层包生成失败，这条战报不带选线下拉", exc_info=True)
    msg = message(rep, lang, level=5, trend_options=tr["options"] if trend else None, **kw)
    players = []
    if ok:
        say = pack["comments"]
        for r, p, _team in _player_items(rep, lang):
            team = _team
            cm = P.comment_of(p, rep, lang) if p is not None and say and r["mine"] else ""
            short, full = detail(r, p, rep, lang, team, cm)
            dims = _dims(rep, p, r, lang)
            players.append({"name": _plain_name(r["name"], 32), "short": short, "full": full, "comment": cm, "png": "", "pages": [],
                            "reply": _reply(len(players), r, dims, lang, False, 0) or []})
    bt = BTEXT[lang]
    own = str(g.get("discord_mode") or "") != "official"      # 2.2 flow：官方机器人不带自己应用的 id / 公钥（中转会拿来核对）
    out = {"v": 5, "channel_id": channel_id(g),
           "app_id": str(g.get("discord_app_id") or "").strip() if own else "",
           "public_key": str(g.get("discord_public_key") or "").strip().lower() if own else "",
           "ttl_days": TTL_DAYS, "message": msg, "players": players,
           # 整局图（主消息的整卡 + 每人走势）、按钮后面的文字
           "images": {k: base64.b64encode(v).decode() for k, v in imgs.items()},
           # 2.2.x：整卡的 GIF 动图（胜 / 负字标扫光）。只交给认得它的中转（/ping 的 discord_gif）：_for_relay() 换进 images["card"]
           "motion": base64.b64encode(pack["motion"]).decode() if imgs.get("card") and pack.get("motion") else "",
           "board": board_text(rep, lang)[:3900] if ok and rep.mode != "CHERRY" else "",
           "ach": ach_text(rep, lang)[:3900] if ach_on else "", "extra": extra[:3900],
           # 2026-12-18：每人版"成就"回执 {ach_vid: 文字}（键 = p:pid(puuid)，没有 puuid 才用 Riot ID 小写）——中转按点按钮的人的 /绑定 挑；没绑定 / 别人 → 上面的默认版
           "ach_by": ach_views(rep, lang) if ach_on else {},
           "mtext": "", "has_ach": bool(ach_count(rep)) and ach_on,         # 2026-12-19：不再有各维最高两行（旧中转的 m 路由收空串）
           # 每人一句短评在 players[].comment（整卡上画的同一句；给语音 / 2.1.2 用）；comments = 这一批的状态
           "comments": {"status": pack["status"], "lang": lang}, "card": dict(pack["info"]),
           "labels": {k: bt[k] for k in ("radar_title", "radar", "expand", "collapse", "expired", "no_image", "matrix_title")},
           # 给旧中转准备好的主消息（已各自排进 Discord 上限）；post() 选用，不发给中转
           "alt": {"4": message(rep, lang, level=4, **kw), "3": message(rep, lang, level=3, **kw),
                   "2": message(rep, lang, level=2, **kw), "1": message(rep, lang, level=1, **kw)}}
    if trend:
        out["trend"] = trend
    if dedup and rep.game_id and not rep.sample:
        out["match_id"] = str(rep.game_id)
        # 云端机器人 S4：带上所选频道所在的服务器，中转记 dg:<服务器>:<局>（Link 模式中转按 key 自己知道；自带机器人中转会核对频道）。
        # 同一服务器里云端机器人随后发同一局时让路。Webhook 拿不到服务器：不带（云端照发）。
        gid = config_mod.discord_guild(g)
        if gid and str(g.get("discord_mode") or "") in ("bot", "official"):
            out["guild_id"] = gid
        # George 2026-12-19（方案甲）：海克斯大乱斗这类 Riot 不给对局详情的模式，云端机器人自己念不出来 → 官方机器人模式顺带一小包
        # 结构化结果（只有 puuid 和编号，没有文字），中转存 15 分钟给云端取一次。见 voice_relay.py
        if str(g.get("discord_mode") or "") == "official":
            from . import voice_relay
            why: list = []
            vr = voice_relay.pack(rep, why)
            if not vr:
                # 2026-12-28：以前静默。只写原因码（不写名字 / puuid / 对局号）
                log.info("语音素材：这一局没交给云端（%s）", why[0] if why else "?")
            if vr:
                out["voice_report"] = vr
                # 2026-12-20 快速播报：第 2 版（加击杀 / 死亡 / 助攻和八维分数，云端能走 AI 版）另放一个字段——旧中转只认
                # voice_report（第 1 版照存，海克斯大乱斗照念），新中转两份都存，按云端要的版本给
                vr2 = voice_relay.pack2(rep, vr)
                if vr2:
                    out["voice_report_v2"] = vr2
    vt = voice_target(g)
    if vt:                                       # George 2026-12-19：官方机器人「我所在的语音频道」（中转查不到就发 channel_id）
        out.update(voice_first=True, voice_user_id=vt)
    if player_images and gg["discord_radar"]:
        merge_players(out, player_pack(rep, gg))
    return out


def learn_voice_user(g: dict, save=None, session=None, ipc=None) -> str:
    """「我所在的语音频道」要知道你的 Discord 用户 ID：还没有 → 用官方应用 id 向本机 Discord 桌面版问一次（本地 IPC，≤ 2 秒，
    不授权、不改任何东西），问到就写进 g 并 save({"voice_user_id": …})。→ 用户 ID 或 ""（没开 / 网页版 / 问不到：这局照发原频道）。"""
    if str((g or {}).get("discord_mode") or "") != "official" or not g.get("discord_official_voice_first"):
        return ""
    have = voice_target(g)
    if have:
        return have
    app = relay_caps(config_mod.discord_relay(g), session).get("official_app_id") or ""
    if not app:
        return ""
    if ipc is None:
        from .voice import ipc_user as ipc
    u = ipc(app) or {}
    uid = str(u.get("id") or "")
    if not SNOWFLAKE_RE.match(uid):
        return ""
    g["voice_user_id"] = uid
    if save is not None:
        try:
            save({"voice_user_id": uid})
        except Exception:
            log.debug("保存 Discord 用户 ID 失败", exc_info=True)
    return uid


def voice_target(g: dict) -> str:
    """官方机器人选了「我所在的语音频道」且知道你的 Discord 用户 ID → 用户 ID（中转据此查你此刻在哪个语音频道）；否则 ""。"""
    if str((g or {}).get("discord_mode") or "") != "official" or not (g or {}).get("discord_official_voice_first"):
        return ""
    uid = str(g.get("voice_user_id") or "").strip()
    return uid if SNOWFLAKE_RE.match(uid) else ""


# 2.2 flow 新增的错误码（官方机器人 / 一步连接）。设置页的人话：dc_err_<码>（五种语言，tests/test_ui_raw_keys.py 查 zh / en）。
ERRORS_2_2 = ("bad_link", "channel_not_linked", "official_not_enabled", "official_no_voice", "bad_state", "old_relay", "forbidden",
              "expired", "rate_limited", "link_blocked", "bad_verifier")
ERRORS = ("bad_token", "bad_channel", "public_key_mismatch", "app_id_mismatch", "discord_not_enabled", "discord",
          "too_large", "bad_payload", "store_failed", "discord_unreachable", "no_relay", "network", "bad_settings") + ERRORS_2_2


def relay_caps(relay: str, session=None) -> dict:
    """中转 /ping：{"v": discord_v（R210 round 4 = 5，round 3 = 4，rework = 3，初版 = 2；2.0.3 部署的中转没有这个字段 → 1；
    没开 Discord → 0；连不上 → None）, "late": 有没有 /discord/players（每人的图可以在主消息之后补）}。"""
    try:
        j = (session or requests).get(relay + "/ping", timeout=5).json()
    except Exception:
        return {"v": None, "late": False}
    if not isinstance(j, dict) or not j.get("discord"):
        return {"v": 0, "late": False}
    v = int(j.get("discord_v") or 1)
    return {"v": v, "late": bool(j.get("discord_late")) and v >= 5, "voice": bool(j.get("discord_voice")),
            "voice_v": int(j.get("discord_voice") or 0) if str(j.get("discord_voice") or 0).isdigit() else 0,   # 2 = 能 peek
            "official": j.get("official") is True, "setup": int(j.get("setup_v") or 0),       # 2.2 flow
            "gif": bool(j.get("discord_gif")) and v >= 5,                                     # 2.2.x：整卡动图
            # 2026-12-19：官方应用 id（向本机 Discord 问"你是谁"用；没有 → ""）
            "official_app_id": str(j.get("official_app_id") or "") if SNOWFLAKE_RE.match(str(j.get("official_app_id") or "")) else ""}


def voice_claim(relay: str, token: str, channel_id: str, match_id: str, timeout: float = 4.0, session=None,
                guild_id: str = "") -> bool | None:
    """R212 fix：赛后语音播报前向中转认领"这个语音频道 + 这一局"（`/discord/voice`）。True = 我们先到，播；
    False = 这一局别人已经在这个频道播了，安静跳过；None = 认领不了（旧中转 / 出错 / 中转说这个机器人看不到这个频道）→ 调用方照常播。
    guild_id（R212 fix S6）：语音频道所在的服务器；中转核对它和频道一致，认领按 服务器 + 频道 + 对局 记。"""
    relay = str(relay or "").strip().rstrip("/")
    if not relay.startswith("https://") or not SNOWFLAKE_RE.match(str(channel_id or "")) or not str(match_id or ""):
        return None
    try:
        body = {"channel_id": str(channel_id), "match_id": str(match_id)}
        if SNOWFLAKE_RE.match(str(guild_id or "")):
            body["guild_id"] = str(guild_id)
        r = (session or requests).post(relay + "/discord/voice", json=body,
                                       timeout=timeout, headers={"Authorization": "Bot " + str(token or "")})
        j = r.json()
    except Exception as e:
        log.info("语音播报：向中转认领语音频道失败（%s），照常播", e.__class__.__name__)
        return None
    if r.status_code == 200 and isinstance(j, dict) and j.get("ok") and isinstance(j.get("speak"), bool):
        return j["speak"]
    return None


def voice_peek(relay: str, token: str, channel_id: str, match_id: str, timeout: float = 4.0, session=None,
               guild_id: str = "") -> bool | None:
    """2026-12-27：只查「这个语音频道 + 这一局」有没有人认领过语音，不认领（中转 /ping discord_voice >= 2）。
    True = 有人念过 / 在念；False = 没有；None = 查不了（旧中转会把 peek 当认领，所以先看 /ping；出错）。"""
    relay = str(relay or "").strip().rstrip("/")
    if not relay.startswith("https://") or not SNOWFLAKE_RE.match(str(channel_id or "")) or not str(match_id or ""):
        return None
    if relay_caps(relay, session).get("voice_v", 0) < 2:
        return None
    try:
        body = {"channel_id": str(channel_id), "match_id": str(match_id), "peek": True}
        if SNOWFLAKE_RE.match(str(guild_id or "")):
            body["guild_id"] = str(guild_id)
        r = (session or requests).post(relay + "/discord/voice", json=body,
                                       timeout=timeout, headers={"Authorization": "Bot " + str(token or "")})
        j = r.json()
    except Exception as e:
        log.info("语音播报：向中转查语音认领失败（%s）", e.__class__.__name__)
        return None
    if r.status_code == 200 and isinstance(j, dict) and j.get("ok") and isinstance(j.get("claimed"), bool):
        return j["claimed"]
    return None


def relay_v(relay: str, session=None) -> int | None:
    return relay_caps(relay, session)["v"]


V_DROP = {1: ("images", "board", "ach", "ach_by", "has_ach", "extra", "mtext", "match_id", "trend", "voice_report", "voice_report_v2"),
          2: ("extra", "mtext", "match_id", "trend", "ach_by", "voice_report", "voice_report_v2"),
          3: ("trend", "ach_by", "voice_report", "voice_report_v2"), 4: ("trend", "ach_by", "voice_report", "voice_report_v2")}
V_OPS = {1: "rdfc", 2: "rdfcta", 3: "rdfctamxs", 4: "rdfctamxsv"}  # 各代中转认识的按钮
V_IMG_DROP = {2: ("matrix", "trends"), 3: (), 4: ()}     # 各代中转不存 / 主消息里不引用的整局图


def downgrade(data: dict, v: int = 1) -> dict:
    """给旧中转（v = 1：2.0.3；v = 2：R210 初版；v = 3：R210 round 2——下拉回执用旧的"雷达卡 + 逐维文字"，不带明细图）：换成 bundle() 里为那一代排好的主消息（`alt`）。没有 `alt` 的包
    （别处拼的）→ 就地去掉那一代不认识的组件（媒体画廊、下拉框、不认识的按钮）。**两条路最后都过 enforce()**，
    所以降级后的消息一定在 Discord 上限内（D1：以前把成就段塞回主消息、没有重新排版，会超过 4000 字被拒）。"""
    v = min(4, max(1, int(v)))
    out = {k: val for k, val in data.items() if k not in ("alt", "motion")}     # 旧中转不认整卡动图
    if isinstance(out.get("players"), list) and v < 4:       # 旧中转不认识每人的明细图 / 整条回执：不发（省流量）
        out["players"] = [{k: val for k, val in pl.items() if k not in ("pages", "reply")} if isinstance(pl, dict) else pl
                          for pl in out["players"]]
    alt = (data.get("alt") or {}).get(str(v))
    if alt:
        msg = alt
    else:
        msg = dict(data.get("message") or {})
        box = dict((msg.get("components") or [{}])[0])
        comps = []
        for c in box.get("components") or []:
            if c.get("type") == 12 and v < 2:
                continue
            if c.get("type") == 1:
                inner = [b for b in c.get("components") or []
                         if (b.get("type") == 2 or (b.get("type") == 3 and v >= 3)) and str(b.get("custom_id", ""))[-1:] in V_OPS[v]]
                if not inner:
                    continue
                c = dict(c, components=inner)
            comps.append(c)
        box["components"] = comps
        msg["components"] = [box]
    out["message"] = enforce(msg)
    for k in V_DROP[v]:
        out.pop(k, None)
    if v in V_IMG_DROP and isinstance(out.get("images"), dict):
        out["images"] = {k: b for k, b in out["images"].items() if k not in V_IMG_DROP[v]}
    out["v"] = v
    return out


def _for_relay(relay: str, data: dict, session=None, caps: dict | None = None) -> dict:
    """按中转代数选主消息；任何情况下发出去的包都不带 `alt`，主消息都过 enforce()。caps = 已经问过的 /ping（不再问一遍）。"""
    have = int(data.get("v", 1) or 1)
    if have >= 2 and caps is None:
        caps = relay_caps(relay, session)
    v = caps["v"] if have >= 2 else None
    motion = data.get("motion") or ""
    data = {k: val for k, val in data.items() if k != "motion"}
    if v is not None and 0 < v < have:
        return downgrade(data, v)
    out = {k: val for k, val in data.items() if k != "alt"}
    if motion and (caps or {}).get("gif") and isinstance(out.get("images"), dict) and out["images"].get("card"):
        out["images"] = dict(out["images"], card=motion)
        out["message"] = gif_card(out.get("message"), "card")
    if isinstance(out.get("message"), dict):
        out["message"] = enforce(out["message"])
    return out


def gif_card(msg, name: str):
    """主消息里整卡的地址 `{IMG}/<name>.png` → `.gif`（中转按字节给 content-type；换了后缀 Discord 才按动图播）。"""
    if not isinstance(msg, dict):
        return msg
    s = json.dumps(msg, ensure_ascii=False).replace(f'"{{IMG}}/{name}.png"', f'"{{IMG}}/{name}.gif"')
    return json.loads(s)


def post(g: dict, data: dict, timeout: float = 20, session=None) -> tuple[bool, str]:
    """把 bundle 交给中转。返回 (成功, 错误码)；错误码见 ERRORS（设置页翻译）。"""
    ok, err, _info = post_info(g, data, timeout, session)
    return ok, err


def edit(g: dict, rep: P.Report, msg: dict, timeout: float = 20, session=None) -> tuple[bool, str]:
    """短评在首发之后才到（ui-spec §2.6）：重新画带短评的整卡，请中转把原消息里的图换掉（`/discord/edit`：存新图 `cardcm`、
    删旧图、PATCH 原消息——完整组件树、custom_id 不变、`allowed_mentions: {"parse": []}`），并更新下拉框后面的每人文字。
    msg = 首发时记下的 {"id", "key"}。旧中转没有这个路由 → (False, "discord_not_enabled")，战报保持无短评的样子。"""
    relay = config_mod.discord_relay(g)
    auth = auth_header(g)
    if not relay.startswith("https://") or not auth:
        return False, "bad_settings"
    data = bundle(rep, g, player_images=False)
    card = (data.get("images") or {}).get("card")
    if not card or not (data.get("card") or {}).get("comment_rows"):
        return False, "no_image"
    lang = P._lang(g.get("language") or "zh")
    layout = "tall" if str(g.get("discord_card_layout") or "wide") == "tall" else "wide"
    kw = dict(images=tuple(data["images"]), extra=bool(data.get("extra")), alt=_alt_of(data), comments=True, ach=P.ach_setting(g, True) != "off",
              trends_alt=_alt_of(data, 1), layout=layout, sign=P.sent_line(rep, lang))
    level = int(msg.get("v") or 3)                 # 和首发时同一代主消息（按钮 / 下拉文案不变）；没记下 → 按第 3 代
    sent_to = str(msg.get("channel") or "")
    body = {"key": str(msg.get("key") or ""), "channel_id": sent_to if SNOWFLAKE_RE.match(sent_to) else data["channel_id"],
            "message_id": str(msg.get("id") or ""),
            "message": message(rep, lang, level=max(3, min(5, level)), card="cardcm",
                               trend_options=[{k: o[k] for k in ("value", "label", "description", "default")}
                                              for o in (data.get("trend") or {}).get("options") or []] or None, **kw), "card": card,
            "players": [{"short": pl["short"], "full": pl["full"]} for pl in data["players"]]}
    if data.get("motion") and relay_caps(relay, session).get("gif"):     # 2.2.x：换进去的整卡也是动图
        body["card"] = data["motion"]
        body["message"] = gif_card(body["message"], "cardcm")
    try:
        r = (session or requests).post(relay + "/discord/edit", json=body, timeout=timeout, headers={"Authorization": auth})
    except requests.RequestException as e:
        return False, f"network: {e.__class__.__name__}"
    try:
        j = r.json()
    except ValueError:
        j = {}
    if r.status_code == 200 and j.get("ok"):
        return True, ""
    if r.status_code == 404 and not j:
        return False, "discord_not_enabled"
    return False, str(j.get("error") or f"HTTP {r.status_code}")


def _alt_of(data: dict, n: int = 0) -> str:
    """bundle() 的主消息里第 n 张图的替代文字（0 = 整卡，1 = 每人走势）。"""
    gals = [c for c in ((data.get("message") or {}).get("components") or [{}])[0].get("components") or [] if c.get("type") == 12]
    return str((gals[n].get("items") or [{}])[0].get("description") or "") if n < len(gals) else ""


def post_info(g: dict, data: dict, timeout: float = 20, session=None, players=None) -> tuple[bool, str, dict]:
    """同 post()，多返回中转的回执 {"key", "message_id", "v", "late"}（短评晚到时编辑这条消息用）。
    players = 不带参数的函数，返回 `player_pack()`（data 是 `bundle(player_images=False)`）：中转能后补（/ping 带 discord_late）→
    先发主消息，回执 late = True，调用方接着 `upload_players()`；不能 → 当场画好并进这个包，和以前一样一起发。"""
    relay = config_mod.discord_relay(g)
    auth = auth_header(g)
    if not relay.startswith("https://"):
        return False, "no_relay", {}
    if not auth or not SNOWFLAKE_RE.match(data.get("channel_id", "")):
        return False, "bad_settings", {}
    pk = data.get("public_key") or ""
    if pk and not HEX64_RE.match(pk):
        return False, "public_key_mismatch", {}
    caps = relay_caps(relay, session) if int(data.get("v", 1) or 1) >= 2 else None
    late = bool(players is not None and caps and caps["late"])
    if players is not None and not late and (caps is None or caps["v"] != 0):
        try:
            merge_players(data, players())
        except Exception:
            log.warning("每人图片生成失败，这条战报的下拉回执是文字版", exc_info=True)
    data = _for_relay(relay, data, session, caps)
    try:
        r = (session or requests).post(relay + "/discord/post", json=data, timeout=timeout,
                                       headers={"Authorization": auth})
    except requests.RequestException as e:
        return False, f"network: {e.__class__.__name__}", {}
    try:
        j = r.json()
    except ValueError:
        j = {}
    if not isinstance(j, dict):
        j = {}
    if r.status_code == 200 and j.get("ok"):
        if j.get("endpoint_set") is False:              # 2.2 fix S4：中转没能把交互端点改成自己（按钮可能点不了）
            log.warning("战报发出去了，但没能把机器人的交互端点指到这个中转：按钮可能用不了（设置 › 战报 › 重新连接一次）")
        # dup：这一局别人已经发到这个频道了（没有再发）
        info = dict({k: str(j.get(k) or "") for k in ("key", "message_id")}, v=int(data.get("v") or 1), late=late and not j.get("dup"))
        # 实际发到的频道（「我所在的语音频道」时中转可能改发到语音频道）：之后的编辑 / 补图要用同一个频道
        info["channel_id"] = str(j["channel_id"]) if SNOWFLAKE_RE.match(str(j.get("channel_id") or "")) else data["channel_id"]
        if j.get("voice_channel"):
            info["voice_channel"] = True
        if j.get("dup") and j.get("reason"):            # 云端机器人 S4：guild_posted = 同一服务器里软件已经发过这一局
            info["reason"] = str(j["reason"])
        if "voice_report" in data:                     # 2026-12-28：中转有没有收下语音素材（以前客户端看不到）
            log.info("语音素材：%s", "中转已收下" if j.get("voice_report") else "中转没收下（旧中转，或这个频道 / 这一局已经有人交过）")
        return True, "duplicate" if j.get("dup") else "", info
    if r.status_code == 404 and not j:
        return False, "discord_not_enabled", {}      # 旧中转：没有 /discord/ 路由（需要重新部署）
    err = str(j.get("error") or f"HTTP {r.status_code}")
    if err == "discord" and j.get("status"):
        err = f"discord {j['status']}"
    if err == "rate_limited":                         # R2-S1：限流按 key（每分钟）还是按频道（每小时）；界面据此说话
        return False, err, {"scope": str(j.get("scope") or ""), "retry_after": int(j.get("retry_after") or 0)}
    return False, err, {}


def upload_players(g: dict, rep: P.Report, info: dict, timeout: float = 30, session=None) -> tuple[bool, str]:
    """主消息发出去之后：画每人的雷达卡 + 维度明细图，交给中转的 `/discord/players`（按首发回执里的钥匙 + 消息 id）。
    没有可补的图 → (True, "")。失败只记日志：下拉回执保持文字版。"""
    relay = config_mod.discord_relay(g)
    auth = auth_header(g)
    if not relay.startswith("https://") or not auth or not info.get("key") or not info.get("message_id"):
        return False, "bad_settings"
    t0 = time.perf_counter()
    pack = player_pack(rep, g)
    if not any(pl.get("png") or pl.get("pages") for pl in pack):
        return True, ""
    sent_to = str(info.get("channel_id") or "")
    body = {"key": str(info["key"]), "channel_id": sent_to if SNOWFLAKE_RE.match(sent_to) else channel_id(g),
            "message_id": str(info["message_id"]),
            "players": [{"png": pl["png"], "pages": pl["pages"], "reply": pl["reply"] or []} for pl in pack]}
    try:
        r = (session or requests).post(relay + "/discord/players", json=body, timeout=timeout, headers={"Authorization": auth})
    except requests.RequestException as e:
        return False, f"network: {e.__class__.__name__}"
    try:
        j = r.json()
    except ValueError:
        j = {}
    if r.status_code == 200 and isinstance(j, dict) and j.get("ok"):
        log.info("每人的雷达卡 / 维度明细图已补进战报（%.1f 秒）", time.perf_counter() - t0)
        return True, ""
    return False, str((j if isinstance(j, dict) else {}).get("error") or f"HTTP {r.status_code}")


def upload_players_later(g: dict, rep, info: dict, session=None) -> threading.Thread:
    """后台线程里做 `upload_players()`（不挡住战报、面板、结算）。rep 可以是一局，也可以是返回一局的函数（在线程里才算：
    例如 `commentary.for_discord` 要拷贝短评，放到后台做）。"""
    def run():
        try:
            r = rep() if callable(rep) else rep
            ok, err = upload_players(g, r, info, session=session)
            if not ok:
                log.info("每人图片补发失败（%s）：下拉回执保持文字版", err)
        except Exception:
            log.warning("每人图片补发出错", exc_info=True)
    th = threading.Thread(target=run, name="report-players", daemon=True)
    th.start()
    return th


# ---------------------------------------------------------------- 2.2 flow：一步连接（设置页）
def _relay_call(method: str, url: str, timeout: float, session=None, **kw) -> dict:
    """调中转的设置接口，原样返回它的 JSON（dict）。连不上 → {"ok": False, "error": "network"}；
    旧中转没有这个路由（404 且不是 JSON）→ {"ok": False, "error": "old_relay"}（要重新部署）。"""
    try:
        r = (session or requests).request(method, url, timeout=timeout, **kw)
    except requests.RequestException as e:
        return {"ok": False, "error": "network", "detail": e.__class__.__name__}
    try:
        j = r.json()
    except ValueError:
        j = None
    if not isinstance(j, dict):
        return {"ok": False, "error": "old_relay" if r.status_code in (404, 405) else f"HTTP {r.status_code}"}
    if r.status_code != 200 and "error" in j:
        j = dict(j, ok=False)
    return j


def setup(relay: str, token: str, timeout: float = 30, session=None) -> dict:
    """自带机器人"一步连接"：中转用 token 查应用、设交互端点、列服务器和文字频道（/discord/setup）。原样返回中转的回执：
    {ok, app_id, bot_name, endpoint_set, [endpoint_error], guilds: [{id, name, channels: [{id, name}]}]}；出错 {ok: False, error}。"""
    relay = str(relay or "").strip().rstrip("/")
    token = str(token or "").strip()
    if token.lower().startswith("bot "):
        token = token[4:].strip()
    if not relay.startswith("https://"):
        return {"ok": False, "error": "no_relay"}
    if not TOKEN_RE.match(token):
        return {"ok": False, "error": "bad_token"}
    return _relay_call("POST", relay + "/discord/setup", timeout, session, headers={"Authorization": "Bot " + token})


def official_poll(relay: str, verifier: str, timeout: float = 10, session=None) -> dict:
    """官方机器人 OAuth 完成了没有：{pending: True} | {ok, key, guild_id, guild_name, channels, system_channel_id}（中转只给一次）。
    2.2 fix B1：带 verifier（不是 state）——中转算 sha256 对上 state 才给 key。"""
    relay = str(relay or "").strip().rstrip("/")
    if not relay.startswith("https://"):
        return {"ok": False, "error": "no_relay"}
    if not VERIFIER_RE.match(str(verifier or "")):
        return {"ok": False, "error": "bad_verifier"}
    return _relay_call("GET", f"{relay}/discord/official/poll?verifier={verifier}", timeout, session)


def official_unlink(relay: str, key: str, timeout: float = 10, session=None) -> dict:
    """2.2 fix：请中转吊销这把 Link key（"换服务器"）。→ {ok} | {ok: False, error}。"""
    relay = str(relay or "").strip().rstrip("/")
    key = str(key or "").strip().lower()
    if not relay.startswith("https://"):
        return {"ok": False, "error": "no_relay"}
    if not LINK_RE.match(key):
        return {"ok": False, "error": "bad_link"}
    return _relay_call("POST", relay + "/discord/official/unlink", timeout, session, json={"key": key})


def official_channels(relay: str, key: str, timeout: float = 10, session=None) -> dict:
    """已连接的服务器的文字频道：{ok, guild_id, guild_name, channels: [{id, name}]}。"""
    relay = str(relay or "").strip().rstrip("/")
    key = str(key or "").strip().lower()
    if not relay.startswith("https://"):
        return {"ok": False, "error": "no_relay"}
    if not LINK_RE.match(key):
        return {"ok": False, "error": "bad_link"}
    return _relay_call("POST", relay + "/discord/official/channels", timeout, session, json={"key": key})


# 2026-12-19：/ping 连不上 ≠ 官方机器人没开。国内连 workers.dev 时通时不通，第一次 TLS 握手常常失败、再试就好。
# 每次连接超时 3 秒（正常握手不到 1 秒，跨境 300ms RTT 也够）、读取超时 4 秒；最多 3 次，中间等 0.5 / 1.5 秒；
# 整体不超过 12 秒（后面几次的超时按剩余时间收紧），用户等得起，又足够挨过一两次抖动。
OFFICIAL_PING_TRIES = 3
OFFICIAL_PING_BACKOFF = (0.5, 1.5)
OFFICIAL_PING_DEADLINE = 12.0
OFFICIAL_PING_TIMEOUT = (3.0, 4.0)       # (连接, 读取)


def relay_official_status(relay: str, session=None, sleep=time.sleep, clock=time.monotonic) -> str:
    """问中转的 /ping：→ "ok"（official = true）| "off"（中转明确回了、但没配官方机器人）| "unreachable"（连不上 / 超时 /
    回的不是中转的 JSON，比如被运营商或代理拦成了网页）。只有中转亲口说没开才算 "off"。"""
    url = str(relay or "").rstrip("/") + "/ping"
    t0, tries = clock(), 0
    for i in range(OFFICIAL_PING_TRIES):
        left = OFFICIAL_PING_DEADLINE - (clock() - t0)
        if left <= 0.5:
            break
        # 一次请求最坏是 连接 + 读取 两段超时都用满：两段加起来不超过剩余时间
        c = min(OFFICIAL_PING_TIMEOUT[0], left / 2)
        tmo = (c, min(OFFICIAL_PING_TIMEOUT[1], left - c))
        tries += 1
        try:
            j = (session or requests).get(url, timeout=tmo).json()
        except Exception:            # 连不上 / 超时 / 不是 JSON / 地址解析不了 … 都算连不上
            j = None
        if isinstance(j, dict) and j.get("app") == "seamstress-relay":
            return "ok" if j.get("official") is True else "off"
        if i + 1 < OFFICIAL_PING_TRIES:
            wait = OFFICIAL_PING_BACKOFF[min(i, len(OFFICIAL_PING_BACKOFF) - 1)]
            if OFFICIAL_PING_DEADLINE - (clock() - t0) - wait <= 0.5:
                break
            sleep(wait)
    log.info("连不上 Seamstress 中转（/ping，试了 %d 次）", tries)
    return "unreachable"


def relay_official(relay: str, session=None, **kw) -> bool:
    """中转的 /ping 带 official = true（配了官方机器人）。分不清"没开"和"连不上"时用 relay_official_status。"""
    return relay_official_status(relay, session, **kw) == "ok"
