"""Discord 机器人战报（2.0.3 WS3）。

主消息用 Discord 的 Components V2（`IS_COMPONENTS_V2`）：一个容器里依次是总览、全场第一、每位我方玩家一段
（名字 / 英雄 / 播报称号 / 数据 / 六维评分），每段下面紧跟一行两个按钮："六维图"（只给点击者看这名玩家自己的高清雷达图）
和"详情"（只给点击者看子指标拆解，里面再有"展开全部 / 收起"）。没有剧透块、没有说明小字。

软件不直接连 Discord：把 `bundle()` 打好的包（主消息 + 每人的详情文字 + 每人的雷达图 PNG）交给 George 自己部署的
中转（relay/src/index.js 的 /discord/post），由中转用机器人 token 发消息、存数据（TTL）、处理按钮交互（校验 Ed25519 签名）。
发不出去时 PostGame 退回 Webhook（postgame.discord_payload）。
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
    "zh": {"radar": "六维图", "detail": "详情", "expand": "展开全部", "collapse": "收起", "radar_title": "六维图",
           "expired": "这条战报的数据已过期。", "no_image": "本局未生成六维图。", "title": "播报称号", "why": "条件",
           "six": "六维", "score": "评分", "rank": "名次", "mvp": "本场 MVP", "best": "全场第一", "sub": "子指标",
           "hint": "评分 0–100：每项子指标按本局全场最好归一后加权。", "more": "点击「展开全部」查看各项子指标。"},
    "en": {"radar": "Six stats", "detail": "Details", "expand": "Show all", "collapse": "Show less", "radar_title": "Six stats",
           "expired": "This report has expired.", "no_image": "No radar image for this game.", "title": "Title", "why": "Earned for",
           "six": "Ratings", "score": "rating", "rank": "rank", "mvp": "MVP", "best": "Best in game", "sub": "Breakdown",
           "hint": "Ratings 0–100: each sub-metric is scaled to the best in this game, then weighted.",
           "more": "Select “Show all” for each stat's breakdown."},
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


def _player_block(p, rep: P.Report, lang: str, tx: dict, top: float, tot: float) -> str:
    tail = f"{tx['me'] if p.me else ''}{' 👑' if p.mvp else ''}"
    lines = [f"### {p.name}{tail}",
             f"{p.champion}　·　{P.btitle_text(p, lang, bold=True)}",
             f"`{p.kills}/{p.deaths}/{p.assists}`　⚔️ `{P._k(p.damage)}` {P._bar(p.damage, top, 6)} `{round(p.damage / tot * 100)}%`"
             f"　🛡️ `{P._k(p.taken)}`　💚 `{P._k(p.heal)}`"]
    if p.ranks:
        lines.append(f"-# {tx['six']}　{P._six_line(p, rep.mode, lang)}")
    from . import titles as T
    li = 2 if lang == "zh" else 3
    for hid in p.hidden:
        ht = T.HIDDEN_BY_ID.get(hid)
        if ht:
            lines.append(f"> {ht[1]} **{ht[li]}**　{P.RARITY_TAG[lang][T.rarity(hid)]}"
                         + (f"　{tx['new']}" if hid in p.new_hidden else ""))
    return "\n".join(lines)


def message(rep: P.Report, lang: str = "zh", show_enemy: bool = True, hof_found: int | None = None,
            coins: bool = True, fame: bool = True) -> dict:
    """Components V2 主消息。按钮 custom_id = `ss|{K}|<玩家序号>|r|d`，`{K}` 由中转换成本局随机钥匙。
    文字取自 webhook 版（postgame.discord_payload）同一套字段，保证两种方式内容一致。"""
    lang = P._lang(lang)
    tx, bt = P.DTEXT[lang], BTEXT[lang]
    hook = P.discord_payload(rep, lang, show_enemy, hof_found, coins=coins, fame=fame)
    es = hook["embeds"]
    head = es[0]
    mine = members(rep)
    top = max((p.damage for p in mine), default=0)
    tot = sum(p.damage for p in mine) or 1
    blocks: list = []            # [(组件, 可删级别)]：级别越大越先删（超出字数时）
    title = f"-# {head['author']['name']}\n## {head['title']}\n{head.get('description', '')}"
    blocks.append((_text(title), 0))
    best = [f"**{f['name']}**　" + f["value"].replace("\n", " · ") for f in head.get("fields") or []]
    if best:
        blocks.append((_text("\n".join(best)), 3))
    blocks.append((_sep(), 0))
    for i, p in enumerate(mine):
        blocks.append((_text(_player_block(p, rep, lang, tx, top, tot)), 0))
        blocks.append(({"type": 1, "components": [_btn(bt["radar"], f"ss|{{K}}|{i}|r"),
                                                  _btn(bt["detail"], f"ss|{{K}}|{i}|d")]}, 0))
    rest = [e for e in es[2:]]
    if rest:
        blocks.append((_sep(), 0))
    for e in rest:
        body = (f"**{e['title']}**\n" if e.get("title") else "") + e.get("description", "")
        lvl = 4 if e.get("title") == tx["enemy"] else 2 if e.get("title") == tx["hl"] else 1
        if body.strip():
            blocks.append((_text(body), lvl))
    foot = (es[-1].get("footer") or {}).get("text", "")
    if foot:
        blocks.append((_text("-# " + foot), 5))
    _fit(blocks)
    color = head.get("color", 0x3BA55D)
    return {"flags": F_V2, "components": [{"type": 17, "accent_color": color, "components": [b for b, _l in blocks]}],
            "allowed_mentions": {"parse": []}}


def _text_len(blocks) -> int:
    return sum(len(b["content"]) for b, _l in blocks if b.get("type") == 10)


def _fit(blocks: list) -> None:
    """超过 TEXT_BUDGET：先删页脚，再删对面阵容、高光、全场第一、币 / 单挑；最后截断最长的一段。"""
    for lvl in (5, 4, 2, 3, 1):
        if _text_len(blocks) <= TEXT_BUDGET:
            return
        blocks[:] = [(b, l) for b, l in blocks if l != lvl]
    while _text_len(blocks) > TEXT_BUDGET:
        b = max((b for b, _l in blocks if b.get("type") == 10), key=lambda x: len(x["content"]))
        over = _text_len(blocks) - TEXT_BUDGET
        b["content"] = b["content"][: max(20, len(b["content"]) - over - 1)] + "…"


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
    from . import broadcast, sixdim
    lang = P._lang(lang)
    bt = BTEXT[lang]
    nv = P.no_vision(rep.mode)
    head = [f"### {p.name} · {p.champion}"]
    if p.btitle:
        head.append(f"{broadcast.icon(p.btitle)} **{broadcast.text(p.btitle, lang)}**")
        head.append(f"-# {bt['why']}：{broadcast.how(p.btitle, lang)}" if lang == "zh" else f"-# {bt['why']}: {broadcast.how(p.btitle, lang)}")
    rows = []
    for k in P.SIX:
        v, r = int((p.six or {}).get(k, 0)), (p.ranks or {}).get(k, 0)
        rows.append(f"{P.SIX_ICON[k]} **{P.six_label(k, rep.mode, lang)}** `{v:>3}` {P._bar(v, 100, 10)} {P._medal(r) if r else ''}")
    short = "\n".join(head + [""] + rows + ["", f"-# {bt['more']}"])
    full = list(head) + [""]
    for k in P.SIX:
        v, r = int((p.six or {}).get(k, 0)), (p.ranks or {}).get(k, 0)
        full.append(f"{P.SIX_ICON[k]} **{P.six_label(k, rep.mode, lang)}** `{v}` {P._medal(r) if r else ''}")
        for mid, raw, n in (p.subs or {}).get(k, []):
            full.append(f"-# 　{sixdim.label(mid, lang)} `{sixdim.fmt(mid, raw)}` · {int(round(n * 100))}")
    full += ["", f"-# {bt['hint']}"]
    if nv and P.dead_estimated(p):
        full.append("-# " + ("存活时间按死亡次数估算（客户端未提供）。" if lang == "zh" else "Time alive is estimated from deaths (not reported by the client)."))
    return short[:3900], "\n".join(full)[:3900]


def members(rep: P.Report) -> list:
    """按钮对应的玩家：我方全队（与 webhook 版的我方阵容同序，按伤害降序）。"""
    return sorted(rep.mine, key=lambda p: -p.damage)


def radar_png(rep: P.Report, p, lang: str) -> bytes | None:
    try:
        from . import radar
        return radar.render(rep, [p], lang, out_scale=3)
    except Exception as e:
        log.info("单人六维图生成失败：%s", e)
        return None


def bundle(rep: P.Report, g: dict, hof_found: int | None = None, with_images: bool = True) -> dict:
    lang = P._lang(g.get("language") or "zh")
    msg = message(rep, lang, g.get("discord_enemy", True), hof_found, coins=bool(g.get("discord_coins", True)),
                  fame=bool(g.get("fame_announce", True)))
    players = []
    for p in members(rep):
        short, full = detail(p, rep, lang)
        png = radar_png(rep, p, lang) if with_images and g.get("discord_radar", True) else None
        players.append({"name": p.name, "short": short, "full": full,
                        "png": base64.b64encode(png).decode() if png else ""})
    bt = BTEXT[lang]
    return {"v": 1, "channel_id": str(g.get("discord_channel_id") or "").strip(),
            "app_id": str(g.get("discord_app_id") or "").strip(), "public_key": str(g.get("discord_public_key") or "").strip().lower(),
            "ttl_days": TTL_DAYS, "message": msg, "players": players,
            "labels": {k: bt[k] for k in ("radar_title", "expand", "collapse", "expired", "no_image")}}


ERRORS = ("bad_token", "bad_channel", "public_key_mismatch", "app_id_mismatch", "discord_not_enabled", "discord",
          "too_large", "bad_payload", "store_failed", "discord_unreachable", "no_relay", "network", "bad_settings")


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
