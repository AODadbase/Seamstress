"""Discord 机器人战报（2.0.3 WS3；R210 rework 重排）。

主消息（Components V2，`IS_COMPONENTS_V2`）默认只有核心，一屏看完：
  标题（胜负 · 队列 · 时长）→ 评分排名图（名次 / 名字 / 本局称号 / 总分）→ 一人一行"名次 · Riot ID · 一句话评价"
  → 领先曲线图 → 下拉框"查看某位玩家的详情" → 一行按钮 [全场 N 人] [八维对比] [押注 · 单挑] [成就 · n] → 页脚。
其余内容全部在按钮 / 下拉框后面（只给点击者看的 ephemeral 消息）：玩家详情（八维 + 小维度，"展开全部 / 收起"、"八维图"）、
全场排名、八维对比表（matrix.png）、押注与单挑、成就与组队 / 隐藏称号。没有排名图时（关了图 / 画不出来）文字行补上称号和总分。

软件不直接连 Discord：把 `bundle()` 打好的包交给 George 自己部署的中转（relay/src/index.js 的 /discord/post），
由中转用机器人 token 发消息、存数据（TTL）、处理交互（校验 Ed25519 签名）。中转有三代：
  discord_v 3（R210 rework）= 全部；2（R210 初版）= 没有下拉框 / 八维对比 / 押注按钮 → 换成一行"玩家名"按钮；
  1（2.0.3）= 再没有图片和"全场 / 成就"按钮 → 只有核心文字 + 玩家按钮。
三种主消息在 `bundle()` 里各自按 Discord 上限排好（`alt`），`post()` 按 /ping 的 discord_v 选一条；
**每一条发出去之前都过 `enforce()`**（≤ 40 组件、≤ 4000 字）。发不出去时 PostGame 退回 Webhook（postgame.discord_payload）。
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
    "zh": {"radar": "八维图", "detail": "详情", "expand": "展开全部", "collapse": "收起", "radar_title": "八维图",
           "expired": "这条战报的数据已过期。", "no_image": "本局未生成八维图。", "title": "播报称号", "why": "条件",
           "six": "八维", "score": "评分", "rank": "名次", "mvp": "本场 MVP", "best": "各维度最高", "sub": "小维度",
           "hint": "评分 0–100：每个小维度对比同分路基线（50 分 = 平均，90 分 = 前 10%），再按权重合成；总分按分路加权。",
           "more": "点击「展开全部」查看各个小维度。", "board": "全场排名", "ach": "成就", "board_title": "全场评分排名",
           "ach_title": "本局成就与组队称号", "no_ach": "本局没有新成就。", "total": "总分", "gank": "支援到",
           "src_tl": "数据：对局详情 + 时间线", "src_match": "数据：对局详情（没有时间线，分段 / 团战 / 支援小维度未计入）",
           "src_eog": "数据：结算界面（没有对局详情，部分小维度未计入）",
           "pick": "查看某位玩家的详情…", "board_n": "全场 {n} 人", "matrix": "八维对比", "extra": "押注 · 单挑", "ach_n": "成就 · {n}",
           "matrix_title": "八维对比（我方）", "extra_title": "押注与单挑", "hidden": "隐藏称号", "unrated": "本局未评分。",
           "profile": {"aram": "大乱斗口径：全场 10 人互相比较，不计对线 / 视野 / 野区 / 目标。",
                       "arena": "斗魂口径：小队名次 + 输出占比 + 存活 + 治疗护盾，全场互相比较。",
                       "generic": "本模式没有分路基线：全场互相比较。"}},
    "en": {"radar": "Eight stats", "detail": "Details", "expand": "Show all", "collapse": "Show less", "radar_title": "Eight stats",
           "expired": "This report has expired.", "no_image": "No radar image for this game.", "title": "Title", "why": "Earned for",
           "six": "Ratings", "score": "rating", "rank": "rank", "mvp": "MVP", "best": "Best per stat", "sub": "Breakdown",
           "hint": "Ratings 0–100: each sub-metric vs. the role baseline (50 = average, 90 = top 10%), weighted; total is role-weighted.",
           "more": "Select “Show all” for each stat's breakdown.", "board": "Lobby ranking", "ach": "Achievements",
           "board_title": "Lobby rating ranking", "ach_title": "Achievements & party titles", "no_ach": "No new achievements this game.",
           "total": "Total", "gank": "Helped",
           "src_tl": "Data: match details + timeline", "src_match": "Data: match details (no timeline: phase / teamfight / gank metrics skipped)",
           "src_eog": "Data: end-of-game screen (no match details: some metrics skipped)",
           "pick": "Player details…", "board_n": "All {n} players", "matrix": "Compare ratings", "extra": "Bets · duels", "ach_n": "Achievements · {n}",
           "matrix_title": "Ratings compared (your team)", "extra_title": "Bets & duels", "hidden": "Hidden title", "unrated": "This game was not rated.",
           "profile": {"aram": "ARAM profile: all 10 players compared with each other; no lane / vision / jungle / objective metrics.",
                       "arena": "Arena profile: placement + damage share + survival + heal/shield, compared across the lobby.",
                       "generic": "No role baselines for this mode: players are compared with each other."}},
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


def _sep() -> dict:
    return {"type": 14, "divider": True, "spacing": 1}


def _btn(label: str, cid: str) -> dict:
    return {"type": 2, "style": 2, "label": label, "custom_id": cid}


def _btn_rows(mine: list) -> list:
    """旧中转（没有下拉框）：一行最多 5 个"玩家名"按钮（= 详情）。"""
    rows = []
    for i in range(0, min(len(mine), 10), 5):
        rows.append({"type": 1, "components": [_btn(str(p.name)[:20] or "?", f"ss|{{K}}|{i + j}|d") for j, p in enumerate(mine[i:i + 5])]})
    return rows


def _select(mine: list, rep: P.Report, lang: str) -> dict:
    opts = []
    for i, p in enumerate(mine[:25]):
        bits = [p.champion, P.btitle_text(p, lang).split(" ", 1)[-1], "" if p.afk or not P.rated(rep) else f"{p.total:.0f}"]
        opts.append({"label": (str(p.name) or "?")[:100], "value": str(i), "description": " · ".join(b for b in bits if b)[:100]})
    return {"type": 1, "components": [{"type": 3, "custom_id": "ss|{K}|0|s", "placeholder": BTEXT[lang]["pick"], "options": opts}]}


def ach_count(rep: P.Report) -> int:
    return len(rep.party_titles or ()) + sum(len(p.unlocked) + len(p.hidden) for p in rep.mine)


def message(rep: P.Report, lang: str = "zh", show_enemy: bool = True, hof_found: int | None = None,
            coins: bool = True, fame: bool = True, images: tuple = (), level: int = 3, extra: bool = False) -> dict:
    """Components V2 主消息（只有核心，见模块说明）。level = 中转代数（3 / 2 / 1）。custom_id：`ss|{K}|0|s` 下拉框
    （值 = 玩家序号）、`ss|{K}|<序号>|d` 详情、`ss|{K}|0|t|m|x|a` 全场 / 八维对比 / 押注 · 单挑 / 成就；`{K}` 由中转换成
    本局随机钥匙，图片地址 `{IMG}/<名>.png` 由中转换成真实地址。show_enemy / coins / fame 决定按钮后面的内容，不影响主消息。"""
    lang = P._lang(lang)
    tx, bt = P.DTEXT[lang], BTEXT[lang]
    images = tuple(images) if level >= 2 else ()
    remake = bool((rep.score8 or {}).get("remake"))
    ok = P.rated(rep) and not remake
    mine = members(rep)
    # 有排名图时图里已经有"胜利 · 队列 · 时长"的大标题 → 文字只留一行小字（通知预览 / 读屏用），不重复
    if "rank" in images and not remake:
        comps: list = [_text(f"-# {tx['brand']}　{P.result_title(rep, lang)}")]
    else:
        comps = [_text(f"-# {tx['brand']}\n## {P.result_title(rep, lang)}")]
    gal = lambda n: {"type": 12, "items": [{"media": {"url": f"{{IMG}}/{n}.png"}}]}    # noqa: E731
    if remake:
        comps.append(_text(tx["remake_line"]))
    else:
        if "rank" in images:
            comps.append(gal("rank"))
        lines = P.core_lines(rep, lang, full="rank" not in images)
        if rep.sample:
            lines.append("-# " + tx["sample"])
        comps.append(_text("\n".join(lines)))
        if "curve" in images:
            comps.append(gal("curve"))
        if mine and ok:
            comps.append(_sep())
            if level >= 3:
                comps.append(_select(mine, rep, lang))
            else:
                comps.extend(_btn_rows(mine))
        if level >= 2 and ok:
            row = [_btn(bt["board_n"].format(n=len(rep.players)), "ss|{K}|0|t")]
            if level >= 3 and "matrix" in images:
                row.append(_btn(bt["matrix"], "ss|{K}|0|m"))
            if level >= 3 and extra:
                row.append(_btn(bt["extra"], "ss|{K}|0|x"))
            n = ach_count(rep)
            if n:
                row.append(_btn(bt["ach_n"].format(n=n), "ss|{K}|0|a"))
            comps.append({"type": 1, "components": row})
    foot = tx["hof"].format(n=hof_found) if hof_found is not None else P.TEXT[lang]["footer"]
    if ok and (rep.comments or {}).get("by") == "ai":
        foot += "　·　" + tx["ai_note"]
    comps.append(_text("-# " + foot))
    place = next((int(p.place or 0) for p in rep.players if p.me), 0) if rep.mode == "CHERRY" else 0
    good = (place and place <= max(1, len({(p.sub or p.team) for p in rep.players}) // 2)) or (not place and rep.win)
    color = 0x4F545C if remake else (0x3BA55D if good else 0xED4245)
    return enforce({"flags": F_V2, "components": [{"type": 17, "accent_color": color, "components": comps}],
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


# ---------------------------------------------------------------- 详情（按钮里看到的）
def detail(p, rep: P.Report, lang: str) -> tuple[str, str]:
    """(收起时, 展开后)：收起 = 称号 + 条件 + 六维评分 / 名次；展开 = 再加每一维的子指标原值与得分。"""
    from . import broadcast, charts, score8
    lang = P._lang(lang)
    bt = BTEXT[lang]
    head = [f"### {P.md_escape(p.name)} · {p.champion}"]
    cm = P.comment_of(p, rep, lang)
    if cm:
        head.append(f"> {cm}")
    if p.btitle:
        head.append(f"{broadcast.icon(p.btitle)} **{broadcast.text(p.btitle, lang)}**")
        head.append(f"-# {bt['why']}：{broadcast.how(p.btitle, lang)}" if lang == "zh" else f"-# {bt['why']}: {broadcast.how(p.btitle, lang)}")
    head.append(f"{bt['total']} **{p.total:.0f}** · {P._medal(p.trank) if p.trank else ''}"
                + (f" · {charts.ROLE_SHORT[lang].get(p.role, '')}" if p.role else ""))
    na = set((rep.score8 or {}).get("na") or ())
    rows = []
    for k in P.SIX:
        if k in na:
            continue
        v, r = int((p.six or {}).get(k, 0)), (p.ranks or {}).get(k, 0)
        rows.append(f"{P.SIX_ICON[k]} **{P.six_label(k, rep.mode, lang)}** `{v:>3}` {P._bar(v, 100, 10)} {P._medal(r) if r else ''}")
    short = "\n".join(head + [""] + rows + ["", f"-# {bt['more']}"])
    full = list(head) + [""]
    for k in P.SIX:
        if k in na:
            continue
        v, r = int((p.six or {}).get(k, 0)), (p.ranks or {}).get(k, 0)
        full.append(f"{P.SIX_ICON[k]} **{P.six_label(k, rep.mode, lang)}** `{v}` {P._medal(r) if r else ''}")
        for mid, raw, n in (p.subs or {}).get(k, []):
            full.append(f"-# 　{score8.label(mid, lang)} `{score8.fmt(mid, raw)}` · {int(round(n * 100))}")
        if k == "support" and getattr(p, "gank_lanes", None):
            lanes = " · ".join(f"{z} {n}" for z, n in sorted(p.gank_lanes.items(), key=lambda kv: -kv[1]))
            full.append(f"-# 　{bt['gank']}：{lanes}" if lang == "zh" else f"-# 　{bt['gank']}: {lanes}")
    src = (rep.score8 or {}).get("src") or {}
    prof = (rep.score8 or {}).get("profile") or "sr"
    if prof == "sr":
        full += ["", f"-# {bt['hint']}", "-# " + bt["src_tl" if src.get("timeline") else "src_match" if src.get("match") else "src_eog"]]
    else:
        full += ["", "-# " + bt["profile"].get(prof, bt["profile"]["generic"])]
    if P.dead_estimated(p):
        full.append("-# " + ("存活时间按死亡次数估算（客户端未提供）。" if lang == "zh" else "Time alive is estimated from deaths (not reported by the client)."))
    return short[:3900], "\n".join(full)[:3900]


def ach_text(rep: P.Report, lang: str) -> str:
    """"成就"按钮：组队称号 + 本局成就（discord_full 的高光段）+ 每个人的隐藏称号；没有 → 一句"没有新成就"。"""
    from . import titles as T
    lang = P._lang(lang)
    tx = P.DTEXT[lang]
    hook = P.discord_full(rep, lang, False, None, coins=False, fame=False)
    hl = next((e for e in hook["embeds"] if e.get("title") == tx["hl"]), None)
    rows = [hl["description"]] if hl else []
    li = 2 if lang == "zh" else 3
    hid = []
    for p in members(rep):
        for h in p.hidden:
            ht = T.HIDDEN_BY_ID.get(h)
            if ht:
                hid.append(f"{ht[1]} **{ht[li]}**　{P.RARITY_TAG[lang][T.rarity(h)]} — **{P.md_escape(p.name)}**"
                           + (f"　{tx['new']}" if h in p.new_hidden else ""))
    if hid:
        rows.append(f"**{BTEXT[lang]['hidden']}**\n" + "\n".join(hid))
    return f"### {BTEXT[lang]['ach_title']}\n" + ("\n\n".join(rows) if rows else BTEXT[lang]["no_ach"])


def extra_text(rep: P.Report, lang: str, coins: bool = True, fame: bool = True) -> str:
    """"押注 · 单挑"按钮：名人堂点名 + 单挑结果 + SS币押注结算（discord_full 的对应段落）；都没有 → ""。"""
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
    return (f"### {BTEXT[lang]['extra_title']}\n" + "\n\n".join(rows)) if rows else ""


def board_text(rep: P.Report, lang: str) -> str:
    lang = P._lang(lang)
    return f"### {BTEXT[lang]['board_title']}\n" + P.board_text(rep, lang)


def members(rep: P.Report) -> list:
    """按钮 / 下拉框对应的玩家 = `postgame.squad`（全软件唯一的显示顺序：总分名次；斗魂 = 我的小队）。"""
    return P.squad(rep)


def radar_png(rep: P.Report, p, lang: str) -> bytes | None:
    try:
        from . import radar
        return radar.render(rep, [p], lang, out_scale=3)
    except Exception as e:
        log.info("单人八维图生成失败：%s", e)
        return None


def game_pngs(rep: P.Report, lang: str) -> dict:
    """整局图：{"rank": 评分排名图（斗魂 = 按小队）, "curve": 领先曲线, "matrix": 八维对比表}；画不出来的不放。"""
    from . import charts
    if not P.rated(rep):
        return {}
    lang = P._lang(lang)
    out = {}

    def rank():
        head = charts.head_from_report(rep, lang)
        if rep.mode == "CHERRY":
            return charts.render_arena(charts.rank_rows_from_report(rep, "all", lang), lang, head)
        return charts.render_rank(charts.rank_rows_from_report(rep, "mine", lang), lang, len(rep.players), "mine", head)

    def matrix():
        head = charts.head_from_report(rep, lang)
        return charts.render_matrix(charts.rank_rows_from_report(rep, "squad", lang), head["axes"], lang)

    for name, make in (("rank", rank),
                       ("curve", lambda: charts.render_curve(P.curve_of(rep), lang, (rep.score8 or {}).get("lane_end"))),
                       ("matrix", matrix)):
        try:
            data = make()
        except Exception as e:
            log.info("%s 图生成失败：%s", name, e)
            data = None
        if data and len(data) <= 1024 * 1024:
            out[name] = data
    return out


def bundle(rep: P.Report, g: dict, hof_found: int | None = None, with_images: bool = True) -> dict:
    lang = P._lang(g.get("language") or "zh")
    on = with_images and g.get("discord_radar", True)
    imgs = game_pngs(rep, lang) if on else {}
    coins, fame = bool(g.get("discord_coins", True)), bool(g.get("fame_announce", True))
    extra = extra_text(rep, lang, coins, fame) if P.rated(rep) else ""
    kw = dict(show_enemy=g.get("discord_enemy", True), hof_found=hof_found, coins=coins, fame=fame, images=tuple(imgs), extra=bool(extra))
    msg = message(rep, lang, level=3, **kw)
    players = []
    for p in members(rep) if P.rated(rep) else []:
        short, full = detail(p, rep, lang)
        png = radar_png(rep, p, lang) if on else None
        players.append({"name": p.name, "short": short, "full": full, "comment": P.comment_of(p, rep, lang),
                        "png": base64.b64encode(png).decode() if png else ""})
    bt = BTEXT[lang]
    return {"v": 3, "channel_id": str(g.get("discord_channel_id") or "").strip(),
            "app_id": str(g.get("discord_app_id") or "").strip(), "public_key": str(g.get("discord_public_key") or "").strip().lower(),
            "ttl_days": TTL_DAYS, "message": msg, "players": players,
            # 整局图（主消息的媒体画廊 + "八维对比"按钮）、按钮后面的文字
            "images": {k: base64.b64encode(v).decode() for k, v in imgs.items()},
            "board": board_text(rep, lang)[:3900], "ach": ach_text(rep, lang)[:3900], "extra": extra[:3900],
            "has_ach": bool(ach_count(rep)),
            "labels": {k: bt[k] for k in ("radar_title", "radar", "expand", "collapse", "expired", "no_image", "matrix_title")},
            # 给旧中转准备好的主消息（已各自排进 Discord 上限）；post() 选用，不发给中转
            "alt": {"2": message(rep, lang, level=2, **kw), "1": message(rep, lang, level=1, **kw)}}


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


V_DROP = {1: ("images", "board", "ach", "has_ach", "extra"), 2: ("extra",)}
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
    relay = str(g.get("party_relay") or "").strip().rstrip("/")
    token = str(g.get("discord_bot_token") or "").strip()
    if not relay.startswith("https://"):
        return False, "no_relay"
    if not TOKEN_RE.match(token) or not SNOWFLAKE_RE.match(data.get("channel_id", "")):
        return False, "bad_settings"
    pk = data.get("public_key") or ""
    if pk and not HEX64_RE.match(pk):
        return False, "public_key_mismatch"
    data = _for_relay(relay, data, session)
    try:
        r = (session or requests).post(relay + "/discord/post", json=data, timeout=timeout,
                                       headers={"Authorization": "Bot " + token})
    except requests.RequestException as e:
        return False, f"network: {e.__class__.__name__}"
    try:
        j = r.json()
    except ValueError:
        j = {}
    if r.status_code == 200 and j.get("ok"):
        return True, ""
    if r.status_code == 404 and not j:
        return False, "discord_not_enabled"          # 旧中转：没有 /discord/ 路由（需要重新部署）
    err = str(j.get("error") or f"HTTP {r.status_code}")
    if err == "discord" and j.get("status"):
        err = f"discord {j['status']}"
    return False, err
