"""Discord 机器人战报（2.0.3 WS3；R210 round 2 按 ui-spec v6 重排）。

主消息（Components V2，`IS_COMPONENTS_V2`）一屏看完：一个 Container（色条 = 胜负）里
  整卡一张图 card.png（页眉 → 排名：名次 / 名字 / 本局称号 / 评分 / 这名玩家的短评 | 领先曲线）→ 下拉框"查看某人" →
  一行按钮 [全场 N 人] [八维对比] [押注 · 单挑] [成就 · n]。没有文字标题、没有页脚、没有 emoji。
其余内容在下拉框 / 按钮后面（只给点击者看的 ephemeral 消息）：某人的雷达卡 + 逐维一行（"展开小维度 / 收起"）、
全场文字列表、维度对比图 + 各维最高、押注与单挑、成就。整卡画不出来（关了图 / 出错）→ 文字版 + 曲线分图。
评分一律是显示量纲（3.0–16.0，一位小数；换算只在 score8.disp），任何文字都不解释评分口径。

软件不直接连 Discord：把 `bundle()` 打好的包交给 George 自己部署的中转（relay/src/index.js 的 /discord/post），
由中转用机器人 token 发消息、存数据（TTL）、处理交互（校验 Ed25519 签名）、按 `match_id` + 频道去重。中转有三代：
  discord_v 3 = 全部；2（R210 初版）= 没有下拉框 / 维度对比 / 押注按钮 → 换成一行"玩家名"按钮；
  1（2.0.3）= 再没有图片和"全场 / 成就"按钮 → 文字版 + 玩家按钮。
三种主消息在 `bundle()` 里各自按 Discord 上限排好（`alt`），`post()` 按 /ping 的 discord_v 选一条；
**每一条发出去之前都过 `enforce()`**（≤ 40 组件、≤ 4000 字）。发不出去时 PostGame 退回 Webhook（postgame.webhook_v2）。
"""
from __future__ import annotations

import base64
import logging
import re

import requests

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
# 邀请链接：只要 bot 权限范围；权限 = 查看频道 1024 + 发送消息 2048 + 嵌入链接 16384 + 附加文件 32768 = 52224
INVITE_PERMS = 1024 + 2048 + 16384 + 32768

BTEXT = {
    "zh": {"expand": "展开小维度", "collapse": "收起", "expired": "这条战报的数据已过期。", "no_image": "本局没有生成这张图。",
           "pick": "查看某人：雷达 · 八维 · 称号条件", "pick_n": {8: "查看某人：雷达 · 八维 · 称号条件", 7: "查看某人：雷达 · 七维 · 称号条件",
                                                    6: "查看某人：雷达 · 六维 · 称号条件"},
           "board_n": "全场 {n} 人", "matrix": {8: "八维对比", 7: "七维对比", 6: "六维对比"}, "extra": "押注 · 单挑", "ach_n": "成就 · {n}",
           "no_ach": "本局没有新成就。", "unrated": "本局未评分。", "team": "队内 {n}", "field": "全场 #{r}/{n}", "gank": "支援到",
           "dead_est": "存活时间按死亡次数估算（客户端未提供）。", "radar": "雷达", "radar_title": "雷达", "matrix_title": "维度对比"},
    "en": {"expand": "Show breakdown", "collapse": "Show less", "expired": "This report has expired.", "no_image": "No image for this game.",
           "pick": "Pick a player: radar · ratings · title", "pick_n": {},
           "board_n": "All {n}", "matrix": {8: "Ratings", 7: "Ratings", 6: "Ratings"}, "extra": "Bets · duels", "ach_n": "Achievements · {n}",
           "no_ach": "No new achievements this game.", "unrated": "This game was not rated.", "team": "team {n}", "field": "game #{r}/{n}",
           "gank": "Helped", "dead_est": "Time alive is estimated from deaths (not reported by the client).", "radar": "Radar",
           "radar_title": "Radar", "matrix_title": "Ratings compared"},
}


def configured(g: dict) -> bool:
    """机器人模式需要：token、频道 id、中转地址。"""
    return (str(g.get("discord_mode") or "") == "bot" and bool(TOKEN_RE.match(str(g.get("discord_bot_token") or "").strip()))
            and bool(SNOWFLAKE_RE.match(str(g.get("discord_channel_id") or "").strip()))
            and str(g.get("party_relay") or "").strip().startswith("https://"))


def invite_url(app_id: str) -> str:
    app_id = str(app_id or "").strip()
    if not SNOWFLAKE_RE.match(app_id):
        return ""
    return f"https://discord.com/oauth2/authorize?client_id={app_id}&scope=bot&permissions={INVITE_PERMS}"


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


def _select(rows: list, lang: str, n_axes: int = 8, arena: bool = False) -> dict:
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
                                       "placeholder": (bt["pick_n"].get(n_axes) or bt["pick"])[:150], "options": opts}]}


def ach_count(rep: P.Report) -> int:
    return P.ach_count(rep)


def n_axes(rep: P.Report) -> int:
    m = rep.score8 or {}
    return len([k for k in (m.get("axes") or P.SIX) if k not in set(m.get("na") or ())])


def message(rep: P.Report, lang: str = "zh", show_enemy: bool = True, hof_found: int | None = None,
            coins: bool = True, fame: bool = True, images: tuple = (), level: int = 3, extra: bool = False,
            alt: str = "", comments: bool = True, ach: bool = True, card: str = "card") -> dict:
    """Components V2 主消息（ui-spec §2.2）。level = 中转代数（3 / 2 / 1）。
    Container（色条 = 胜负）→ 整卡一张图（`card`；替代文字 = alt）→ 下拉框 → 一行按钮 [全场 N 人] [八维对比] [押注 · 单挑] [成就 · n]。
    整卡画不出来（images 里没有 `card`）→ 文字版（标题行 + 一人一行，行末 `· 「短评」`）+ 曲线分图（有的话）。重开 = 一行。
    card = 整卡在中转里的图片名（首发 `card`；短评晚到、编辑替换后 `cardcm`——换了地址 Discord 才会换图）。
    custom_id：`ss|{K}|0|s` 下拉框（值 = 玩家序号）、`ss|{K}|<序号>|d` 详情、`ss|{K}|0|t|m|x|a`；`{K}` 由中转换成本局随机钥匙，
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
        if rep.sample:
            comps.append(_text("-# " + tx["sample"]))
        rows = members_rows(rep, lang) if ok else []
        if rows:
            if level >= 3:
                comps.append(_select(rows, lang, n_axes(rep), rep.mode == "CHERRY"))
            else:
                comps.extend(_btn_rows(rows))
        if level >= 2 and ok:
            row = []
            if rep.mode != "CHERRY":                       # 斗魂：整卡已经是全场每个人
                row.append(_btn(bt["board_n"].format(n=len(rep.players)), "ss|{K}|0|t"))
            if level >= 3 and "matrix" in images:
                row.append(_btn(bt["matrix"].get(n_axes(rep), bt["matrix"][8]), "ss|{K}|0|m"))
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
            full.append(f"-# {score8.label(mid, lang)} {score8.fmt(mid, raw)}")
        if k == "support" and p is not None and getattr(p, "gank_lanes", None):
            lanes = " · ".join(f"{z} {n}" for z, n in sorted(p.gank_lanes.items(), key=lambda kv: -kv[1]))
            full.append(f"-# {bt['gank']}{'：' if lang == 'zh' else ': '}{lanes}")
    if p is not None and P.dead_estimated(p):
        full.append("-# " + bt["dead_est"])
    return "\n".join(short)[:3900], "\n".join(full)[:3900]


def ach_text(rep: P.Report, lang: str) -> str:
    """"成就"按钮：组队称号 + 本局成就 + 隐藏称号（postgame.ach_text）；没有 → 一句"没有新成就"。"""
    lang = P._lang(lang)
    return P.ach_text(rep, lang, 1500) or BTEXT[lang]["no_ach"]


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
    return P.board_text(rep, P._lang(lang))


def members(rep: P.Report) -> list:
    """我们这一队（`postgame.squad`：总分名次；斗魂 = 我的小队）。"""
    return P.squad(rep)


def radar_png(row: dict, team: list, axes: list, lang: str) -> bytes | None:
    try:
        from . import charts
        data = charts.render_radar_card(row, team, axes, lang)
        return data if data and len(data) <= P.IMG_MAX else None
    except Exception as e:
        log.info("单人雷达卡生成失败：%s", e)
        return None


def game_pngs(rep: P.Report, lang: str, g: dict | None = None, pack: dict | None = None) -> dict:
    """整局图：{"card": 整卡, "matrix": 维度对比}；整卡画不出来 → {"curve": 曲线分图}（配文字版）。画不出来的不放。"""
    pack = pack or P.card_bundle(rep, P._lang(lang), g or {})
    return {k: pack[k] for k in ("card", "curve", "matrix") if pack.get(k)}


def bundle(rep: P.Report, g: dict, hof_found: int | None = None, with_images: bool = True, dedup: bool = False) -> dict:
    """交给中转的整包。dedup = True（自动发的真实对局）→ 带 `match_id`：同一局、同一个频道只发第一条
    （开黑时几个人都开着软件，"我"= 先发出去的那个人）；手动重发 / 测试不带。"""
    from . import charts
    lang = P._lang(g.get("language") or "zh")
    gg = dict(g, discord_radar=bool(with_images and g.get("discord_radar", True)))
    ok = P.rated(rep) and not (rep.score8 or {}).get("remake")
    pack = P.card_bundle(rep, lang, gg)
    imgs = game_pngs(rep, lang, gg, pack)
    coins, fame = bool(g.get("discord_coins", True)), bool(g.get("fame_announce", True))
    extra = extra_text(rep, lang, coins, fame) if ok else ""
    ach_on = P.ach_setting(g, True) != "off"
    kw = dict(images=tuple(imgs), extra=bool(extra), alt=pack["alt"], comments=pack["comments"], ach=ach_on)
    msg = message(rep, lang, level=3, **kw)
    players = []
    if ok:
        rows = members_rows(rep, lang)
        axes = charts.head_from_report(rep, lang)["axes"]
        by_key = {p.key: p for p in rep.players}
        say = pack["comments"]
        for r in rows:
            p = by_key.get(r.get("key"))
            team = [t for t in rows if t["group"] == r["group"]] if rep.mode == "CHERRY" else rows
            cm = P.comment_of(p, rep, lang) if p is not None and say and r["mine"] else ""
            short, full = detail(r, p, rep, lang, team, cm)
            png = radar_png(r, team, axes, lang) if gg["discord_radar"] and r["scored"] else None
            players.append({"name": _plain_name(r["name"], 32), "short": short, "full": full, "comment": cm,
                            "png": base64.b64encode(png).decode() if png else ""})
    bt = BTEXT[lang]
    best = pack["best"]
    out = {"v": 3, "channel_id": str(g.get("discord_channel_id") or "").strip(),
           "app_id": str(g.get("discord_app_id") or "").strip(), "public_key": str(g.get("discord_public_key") or "").strip().lower(),
           "ttl_days": TTL_DAYS, "message": msg, "players": players,
           # 整局图（主消息的整卡 + "八维对比"按钮）、按钮后面的文字
           "images": {k: base64.b64encode(v).decode() for k, v in imgs.items()},
           "board": board_text(rep, lang)[:3900] if ok and rep.mode != "CHERRY" else "",
           "ach": ach_text(rep, lang)[:3900] if ach_on else "", "extra": extra[:3900],
           "mtext": "\n".join("-# " + x for x in best if x)[:900], "has_ach": bool(ach_count(rep)) and ach_on,
           # 每人一句短评在 players[].comment（整卡上画的同一句；给语音 / 2.1.2 用）；comments = 这一批的状态
           "comments": {"status": pack["status"], "lang": lang}, "card": dict(pack["info"]),
           "labels": {k: bt[k] for k in ("radar_title", "radar", "expand", "collapse", "expired", "no_image", "matrix_title")},
           # 给旧中转准备好的主消息（已各自排进 Discord 上限）；post() 选用，不发给中转
           "alt": {"2": message(rep, lang, level=2, **kw), "1": message(rep, lang, level=1, **kw)}}
    if dedup and rep.game_id and not rep.sample:
        out["match_id"] = str(rep.game_id)
    return out


ERRORS = ("bad_token", "bad_channel", "public_key_mismatch", "app_id_mismatch", "discord_not_enabled", "discord",
          "too_large", "bad_payload", "store_failed", "discord_unreachable", "no_relay", "network", "bad_settings")


def relay_v(relay: str, session=None) -> int | None:
    """中转 /ping 的 discord_v（R210 rework = 3，R210 初版 = 2；2.0.3 部署的中转没有这个字段 → 1）；连不上 → None。"""
    try:
        j = (session or requests).get(relay + "/ping", timeout=5).json()
    except Exception:
        return None
    if not isinstance(j, dict) or not j.get("discord"):
        return 0
    return int(j.get("discord_v") or 1)


V_DROP = {1: ("images", "board", "ach", "has_ach", "extra", "mtext", "match_id"), 2: ("extra", "mtext", "match_id")}
V_OPS = {1: "rdfc", 2: "rdfcta"}                 # 各代中转认识的按钮


def downgrade(data: dict, v: int = 1) -> dict:
    """给旧中转（v = 1：2.0.3；v = 2：R210 初版）：换成 bundle() 里为那一代排好的主消息（`alt`）。没有 `alt` 的包
    （别处拼的）→ 就地去掉那一代不认识的组件（媒体画廊、下拉框、不认识的按钮）。**两条路最后都过 enforce()**，
    所以降级后的消息一定在 Discord 上限内（D1：以前把成就段塞回主消息、没有重新排版，会超过 4000 字被拒）。"""
    v = 2 if v >= 2 else 1
    out = {k: val for k, val in data.items() if k != "alt"}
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
                         if b.get("type") == 2 and str(b.get("custom_id", ""))[-1:] in V_OPS[v]]
                if not inner:
                    continue
                c = dict(c, components=inner)
            comps.append(c)
        box["components"] = comps
        msg["components"] = [box]
    out["message"] = enforce(msg)
    for k in V_DROP[v]:
        out.pop(k, None)
    if v == 2 and isinstance(out.get("images"), dict):
        out["images"] = {k: b for k, b in out["images"].items() if k != "matrix"}
    out["v"] = v
    return out


def _for_relay(relay: str, data: dict, session=None) -> dict:
    """按中转代数选主消息；任何情况下发出去的包都不带 `alt`，主消息都过 enforce()。"""
    have = int(data.get("v", 1) or 1)
    v = relay_v(relay, session) if have >= 2 else None
    if v is not None and 0 < v < have:
        return downgrade(data, v)
    out = {k: val for k, val in data.items() if k != "alt"}
    if isinstance(out.get("message"), dict):
        out["message"] = enforce(out["message"])
    return out


def post(g: dict, data: dict, timeout: float = 20, session=None) -> tuple[bool, str]:
    """把 bundle 交给中转。返回 (成功, 错误码)；错误码见 ERRORS（设置页翻译）。"""
    ok, err, _info = post_info(g, data, timeout, session)
    return ok, err


def edit(g: dict, rep: P.Report, msg: dict, timeout: float = 20, session=None) -> tuple[bool, str]:
    """短评在首发之后才到（ui-spec §2.6）：重新画带短评的整卡，请中转把原消息里的图换掉（`/discord/edit`：存新图 `cardcm`、
    删旧图、PATCH 原消息——完整组件树、custom_id 不变、`allowed_mentions: {"parse": []}`），并更新下拉框后面的每人文字。
    msg = 首发时记下的 {"id", "key"}。旧中转没有这个路由 → (False, "discord_not_enabled")，战报保持无短评的样子。"""
    relay = str(g.get("party_relay") or "").strip().rstrip("/")
    token = str(g.get("discord_bot_token") or "").strip()
    if not relay.startswith("https://") or not TOKEN_RE.match(token):
        return False, "bad_settings"
    data = bundle(rep, g)
    card = (data.get("images") or {}).get("card")
    if not card or not (data.get("card") or {}).get("comment_rows"):
        return False, "no_image"
    lang = P._lang(g.get("language") or "zh")
    kw = dict(images=tuple(data["images"]), extra=bool(data.get("extra")), alt=_alt_of(data), comments=True, ach=P.ach_setting(g, True) != "off")
    body = {"key": str(msg.get("key") or ""), "channel_id": data["channel_id"], "message_id": str(msg.get("id") or ""),
            "message": message(rep, lang, level=3, card="cardcm", **kw), "card": card,
            "players": [{"short": pl["short"], "full": pl["full"]} for pl in data["players"]]}
    try:
        r = (session or requests).post(relay + "/discord/edit", json=body, timeout=timeout, headers={"Authorization": "Bot " + token})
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


def _alt_of(data: dict) -> str:
    """bundle() 的主消息里整卡的替代文字。"""
    for c in ((data.get("message") or {}).get("components") or [{}])[0].get("components") or []:
        if c.get("type") == 12:
            return str((c.get("items") or [{}])[0].get("description") or "")
    return ""


def post_info(g: dict, data: dict, timeout: float = 20, session=None) -> tuple[bool, str, dict]:
    """同 post()，多返回中转的回执 {"key", "message_id"}（短评晚到时编辑这条消息用）。"""
    relay = str(g.get("party_relay") or "").strip().rstrip("/")
    token = str(g.get("discord_bot_token") or "").strip()
    if not relay.startswith("https://"):
        return False, "no_relay", {}
    if not TOKEN_RE.match(token) or not SNOWFLAKE_RE.match(data.get("channel_id", "")):
        return False, "bad_settings", {}
    pk = data.get("public_key") or ""
    if pk and not HEX64_RE.match(pk):
        return False, "public_key_mismatch", {}
    data = _for_relay(relay, data, session)
    try:
        r = (session or requests).post(relay + "/discord/post", json=data, timeout=timeout,
                                       headers={"Authorization": "Bot " + token})
    except requests.RequestException as e:
        return False, f"network: {e.__class__.__name__}", {}
    try:
        j = r.json()
    except ValueError:
        j = {}
    if not isinstance(j, dict):
        j = {}
    if r.status_code == 200 and j.get("ok"):
        # dup：这一局别人已经发到这个频道了（没有再发）
        return True, "duplicate" if j.get("dup") else "", {k: str(j.get(k) or "") for k in ("key", "message_id")}
    if r.status_code == 404 and not j:
        return False, "discord_not_enabled", {}      # 旧中转：没有 /discord/ 路由（需要重新部署）
    err = str(j.get("error") or f"HTTP {r.status_code}")
    if err == "discord" and j.get("status"):
        err = f"discord {j['status']}"
    return False, err, {}
