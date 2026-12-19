"""英雄目录（B.14.0）与英雄专属覆盖表（B.14.4）。

- 英雄列表运行时获取，不写死：LCU `/lol-game-data/assets/v1/champion-summary.json`（`id > 0`），
  只取 `id / alias / name（客户端语言）/ roles`，缓存到 `app_dir/champions.json`；LCU 不可用时用缓存；
  从没连上过客户端 → 空目录（英雄成就为空，页面写"连上客户端后生成英雄成就"）。
- 不含任何图片 / Riot 美术；技能名只是文字描述。
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time

log = logging.getLogger(__name__)

SUMMARY_PATH = "/lol-game-data/assets/v1/champion-summary.json"
TAGS = ("fighter", "tank", "mage", "assassin", "marksman", "support")
DEFAULT_TAG = "fighter"            # roles 为空 → 按 fighter（B.14.3）
FLASH = 4                          # 召唤师技能 id：闪现
SLOTS = ("Q", "W", "E", "R")

# B.13 存储预算：按英雄只累加这 15 个计数（players[me].champ_c[cid]）
CHAMP_COUNTERS = ("games", "wins", "kills", "dmg", "mvps", "deathless", "quadras", "pentas",
                  "s1", "s2", "s3", "s4", "flash", "feat", "secret")

# B.14.1 通用 21 个的基础 id（‡ = 2.0.1 已发布、沿用真实基础 id）；实例 id = "<基础 id>@<cid>"
GENERIC_IDS = ("champ_games_10", "champ_games", "champ_games_100", "champ_games_200", "champ_games_500",
               "champ_wins_10", "champ_wins", "champ_wins_50", "champ_wins_100",
               "champ_kills_100", "champ_kills", "champ_dmg", "champ_dmg_5m",
               "champ_mvps_5", "champ_mvps", "champ_mvps_50", "champ_deathless_5",
               "champ_quadras_1", "champ_quadras_5", "champ_pentas_1", "champ_pentas")
SPECIAL_IDS = ("cs_sig", "cs_feat", "cs_secret")     # B.14.2 专属 ×2 + B.14.3 彩蛋 ×1
PER_CHAMP = len(GENERIC_IDS) + len(SPECIAL_IDS)      # 24
SIG_DEFAULT = {"slot": "R", "need": 300, "zh": "{champ}·终极之道", "en": "{champ}: Way of the Ultimate"}

# B.14.4 覆盖表：alias → 招牌技能（技能格 门槛，可加闪现次数第二条件）+ 名字；secret = 彩蛋改写（不写用主标签默认）。
# secret 的 rule 是给 P4b 判定函数用的短名，这里只放数据。
OVERRIDES: dict[str, dict] = {
    "Gwen": {"slot": "Q", "need": 5000, "zh": "千针万剪", "en": "A Thousand Snips",
             "secret": {"rule": "penta"}},      # 只改条件（五杀，E.10"小裁缝"的条件）；名字沿用主标签默认
    "Kaisa": {"slot": "W", "need": 1000, "zh": "虚空索敌", "en": "Void Seeker"},
    "Yone": {"slot": "Q", "need": 5000, "flash": 300, "zh": "踏前斩·闪", "en": "Q-Flash Devotee"},
    "Yasuo": {"slot": "Q", "need": 5000, "zh": "斩钢闪", "en": "Steel Tempest",
              "secret": {"zh": "0/10 强势期", "en": "0-10 Power Spike", "rule": "deaths_10_win"}},
    "Ezreal": {"slot": "Q", "need": 5000, "zh": "秘术射击", "en": "Mystic Shot"},
    "Lux": {"slot": "R", "need": 500, "zh": "终极闪光", "en": "Final Spark"},
    "Thresh": {"slot": "Q", "need": 1500, "zh": "死亡判决", "en": "Death Sentence"},
    "Blitzcrank": {"slot": "Q", "need": 1500, "zh": "机械飞爪", "en": "Rocket Grab"},
    "LeeSin": {"slot": "Q", "need": 3000, "zh": "天音波", "en": "Sonic Wave",
               "secret": {"zh": "盲眼", "en": "Truly Blind", "rule": "blind_20min_vision5_win"}},
    "Ahri": {"slot": "R", "need": 1500, "zh": "灵魄突袭", "en": "Spirit Rush"},
    "Jinx": {"slot": "W", "need": 2000, "zh": "震荡电磁波", "en": "Zap!",
             "secret": {"zh": "火力狂欢", "en": "Chaos Spree", "rule": "multi_3"}},
    "Caitlyn": {"slot": "W", "need": 2000, "zh": "约德尔诱捕器", "en": "Yordle Snap Trap"},
    "Teemo": {"slot": "R", "need": 3000, "zh": "种蘑菇", "en": "Noxious Trap",
              "secret": {"zh": "蘑菇农场", "en": "Mushroom Farm", "rule": "r_40"}},
    "Zed": {"slot": "W", "need": 2000, "zh": "影分身", "en": "Living Shadow"},
    "Katarina": {"slot": "E", "need": 3000, "zh": "瞬步", "en": "Shunpo"},
    "Morgana": {"slot": "Q", "need": 2000, "zh": "暗之禁锢", "en": "Dark Binding"},
    "Nautilus": {"slot": "Q", "need": 1500, "zh": "疏通航道", "en": "Dredge Line"},
    "Pyke": {"slot": "Q", "need": 2000, "zh": "骨叉", "en": "Bone Skewer",
             "secret": {"zh": "深海屠夫", "en": "Deep-Sea Butcher", "rule": "utility_kills_12"}},
    "Leona": {"slot": "E", "need": 1500, "zh": "天顶之刃", "en": "Zenith Blade"},
    "Garen": {"slot": "E", "need": 1500, "zh": "审判", "en": "Judgment",
              "secret": {"zh": "德玛西亚旋风", "en": "Demacian Whirlwind", "rule": "e_60_win"}},
    "Darius": {"slot": "R", "need": 500, "zh": "断头台", "en": "Noxian Guillotine",
               "secret": {"zh": "血怒", "en": "Hemorrhage", "rule": "r_10_win"}},
    "Riven": {"slot": "Q", "need": 6000, "zh": "折翼之舞", "en": "Broken Wings"},
    "Vayne": {"slot": "Q", "need": 5000, "zh": "闪避突袭", "en": "Tumble"},
    "Lucian": {"slot": "E", "need": 3000, "zh": "冷酷追击", "en": "Relentless Pursuit"},
    "Annie": {"slot": "R", "need": 400, "zh": "提伯斯", "en": "Tibbers"},
    "Malphite": {"slot": "R", "need": 400, "zh": "势不可挡", "en": "Unstoppable Force"},
    "Amumu": {"slot": "Q", "need": 1500, "zh": "绷带牵引", "en": "Bandage Toss",
              "secret": {"zh": "悲伤木乃伊", "en": "Sad Mummy", "rule": "loss_deaths_8"}},
    "Nidalee": {"slot": "Q", "need": 3000, "zh": "标枪投掷", "en": "Javelin Toss"},
    "Xerath": {"slot": "R", "need": 1500, "zh": "奥术仪式", "en": "Rite of the Arcane"},
    "Jhin": {"slot": "R", "need": 500, "zh": "完美谢幕", "en": "Curtain Call",
             "secret": {"zh": "第四幕", "en": "The Fourth Act", "rule": "kda_444"}},
    "Draven": {"slot": "Q", "need": 5000, "zh": "旋转飞斧", "en": "Spinning Axe",
               "secret": {"zh": "万众瞩目", "en": "Center Stage", "rule": "gold_20k"}},
    "MasterYi": {"slot": "Q", "need": 3000, "zh": "阿尔法突袭", "en": "Alpha Strike"},
    "Sona": {"slot": "R", "need": 500, "zh": "狂舞终乐章", "en": "Crescendo",
             "secret": {"zh": "峡谷 DJ", "en": "Rift DJ", "rule": "music_90pct"}},
}


def per_champ_ids(cid: int) -> list[str]:
    """一个英雄的 24 个实例 id（21 通用 + 2 专属 + 1 彩蛋）。"""
    return [f"{b}@{int(cid)}" for b in GENERIC_IDS + SPECIAL_IDS]


def flash_slot(obj) -> int:
    """闪现在哪一格：1 / 2；没带或键缺失 → 0。obj = eog 玩家对象或选人会话里的一行（spell1Id / spell2Id）。"""
    if not isinstance(obj, dict):
        return 0
    for i in (1, 2):
        v = obj.get(f"spell{i}Id")
        if isinstance(v, (int, float)) and not isinstance(v, bool) and int(v) == FLASH:
            return i
    return 0


VARIANT_MIN_ID = 10000            # 正式英雄 id 都在这以下；客户端表里 6 万多的是同一英雄的模式变体（如怀旧服 Jade_Alistar = 60012）
_VARIANTS: dict = {}               # 变体 id → 正式英雄 id（目录加载时更新；对局里出现变体 id 时按正式英雄记）


def canonical(cid) -> int:
    """英雄 id 规范化：模式变体（怀旧服等）→ 对应的正式英雄；别的原样。"""
    try:
        c = int(cid or 0)
    except (TypeError, ValueError):
        return 0
    return _VARIANTS.get(c, c)


def split_variants(rows: list) -> tuple:
    """(正式英雄, {变体 id: 正式 id})。变体 = id ≥ VARIANT_MIN_ID，且能对上一个正式英雄（同名，或别名去掉前缀后相同）；
    对不上的变体也不进目录（不会成为单独的英雄成就）。"""
    base = [c for c in rows if c["id"] < VARIANT_MIN_ID]
    by_name = {c["name"]: c["id"] for c in base}
    by_alias = {c["alias"].lower(): c["id"] for c in base if c["alias"]}
    var = {}
    for c in rows:
        if c["id"] < VARIANT_MIN_ID:
            continue
        b = by_name.get(c["name"]) or by_alias.get(c["alias"].split("_", 1)[-1].lower())
        if b:
            var[c["id"]] = b
    return base, var


def _clean(rows) -> list[dict]:
    out, seen = [], set()
    for c in rows or []:
        if not isinstance(c, dict):
            continue
        try:
            cid = int(c.get("id", -1))
        except (TypeError, ValueError):
            continue
        if cid <= 0 or cid in seen:
            continue
        seen.add(cid)
        roles = [str(r).lower() for r in (c.get("roles") or []) if str(r).lower() in TAGS]
        alias = str(c.get("alias") or "")
        out.append({"id": cid, "alias": alias, "name": str(c.get("name") or alias), "roles": roles})
    out.sort(key=lambda c: c["id"])
    return out


class Catalog:
    """英雄目录（只读视图）。"""

    def __init__(self, rows=(), source: str = "none", t: int = 0, variants=None):
        self.rows, var = split_variants(_clean(rows))
        for k, v in (variants or {}).items():       # 缓存里存的变体表（目录里已经没有变体行了）
            try:
                if int(v) in {c["id"] for c in self.rows}:
                    var.setdefault(int(k), int(v))
            except (TypeError, ValueError):
                continue
        self.variants = var
        _VARIANTS.update(var)
        self.source = source          # lcu | cache | none
        self.t = t
        self.by_id = {c["id"]: c for c in self.rows}
        self.by_alias = {c["alias"]: c for c in self.rows if c["alias"]}
        self.by_name = {c["name"]: c for c in self.rows}

    def __len__(self) -> int:
        return len(self.rows)

    def ids(self) -> list[int]:
        return [c["id"] for c in self.rows]

    def name(self, cid: int) -> str:
        c = self.by_id.get(int(cid or 0))
        return (c["name"] or c["alias"]) if c else f"#{cid}"

    def tags(self, cid: int) -> list[str]:
        c = self.by_id.get(int(cid or 0))
        return list(c["roles"]) if c else []

    def primary(self, cid: int) -> str:
        """主标签 roles[0]；为空按 fighter。"""
        t = self.tags(cid)
        return t[0] if t else DEFAULT_TAG

    def cid_of(self, name_or_alias: str) -> int:
        c = self.by_name.get(name_or_alias) or self.by_alias.get(name_or_alias)
        return c["id"] if c else 0

    def signature(self, cid: int) -> dict:
        """招牌技能定义（B.14.2 默认 R 300 次；覆盖表可改技能格、门槛、名字，或加闪现次数）。"""
        c = self.by_id.get(int(cid or 0))
        o = OVERRIDES.get(c["alias"]) if c else None
        sig = dict(SIG_DEFAULT)
        if o:
            sig.update({k: o[k] for k in ("slot", "need", "zh", "en", "flash") if k in o})
        return sig

    def all_instance_ids(self) -> list[str]:
        return [i for cid in self.ids() for i in per_champ_ids(cid)]


def load(lcu=None, path: str | None = None, now: float | None = None) -> Catalog:
    """先问 LCU（成功就写缓存）；LCU 不可用用缓存；都没有 → 空目录。"""
    if lcu is not None:
        try:
            rows = lcu.get(SUMMARY_PATH)
            cat = Catalog(rows, "lcu", int(time.time() if now is None else now))
            if len(cat):
                if path:
                    save_cache(path, cat)
                return cat
        except Exception as e:
            log.debug("读取英雄目录失败：%s", e)
    if path:
        cat = load_cache(path)
        if cat is not None:
            return cat
    return Catalog((), "none")


_lock = threading.Lock()


def save_cache(path: str, cat: Catalog) -> None:
    tmp = path + ".tmp"
    with _lock:
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"v": 1, "t": cat.t, "champs": cat.rows, "variants": {str(k): v for k, v in cat.variants.items()}},
                          f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, path)
        except OSError:
            log.warning("保存英雄目录缓存失败", exc_info=True)


def load_cache(path: str) -> Catalog | None:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        rows = d.get("champs") if isinstance(d, dict) else None
        if not rows:
            return None
        var = d.get("variants") if isinstance(d.get("variants"), dict) else None
        return Catalog(rows, "cache", int(d.get("t") or 0), var)
    except Exception:
        return None


def migrate_ach_ids(ach: dict, champ_cids: dict) -> tuple[dict, int]:
    """2.0.1 的 `<基础 id>@<英雄名>` → `<基础 id>@<cid>`（B.14.0 / B.14.1，v6 m1）。

    champ_cids：{英雄名: cid}（来自 st["champ"][name]["cid"]）。找不到 cid 的保留原样；值（got / first）不变。
    已是 @数字 的不动。迁移后撞键时保留 `t` 更小（更早解锁）的那条；`t` 相同时保留原来就是 @cid 的那条
    （gate P1 条件 3：结果与输入顺序无关）。返回 (新字典, 迁移条数)。"""
    best: dict = {}            # 新键 -> (t, 0=原本就是 @cid / 1=迁移来的, 原键, 值)
    moved = 0

    def _t(v) -> float:
        try:
            return float((v or {}).get("t", 0) or 0)
        except (TypeError, ValueError, AttributeError):
            return 0.0

    for key, val in (ach or {}).items():
        nk, origin = key, 0
        base, sep, who = key.partition("@")
        if sep and who and not who.isdigit():
            cid = int((champ_cids or {}).get(who) or 0)
            if cid > 0:
                nk, origin = f"{base}@{cid}", 1
                moved += 1
        cand = (_t(val), origin, key, val)
        old = best.get(nk)
        if old is None or cand[:3] < old[:3]:
            best[nk] = cand
    return {k: v[3] for k, v in best.items()}, moved


# ---------------------------------------------------------------- items.json（P4c：ach_hidden 的"鞋"判断）
ITEMS_PATH = "/lol-game-data/assets/v1/items.json"


def _clean_items(rows) -> list:
    out = []
    for r in rows or []:
        if isinstance(r, dict) and isinstance(r.get("id"), int) and not isinstance(r.get("id"), bool):
            cats = [str(c) for c in (r.get("categories") or []) if isinstance(c, str)]
            out.append({"id": int(r["id"]), "categories": cats})
    return out


def load_items(lcu=None, path: str | None = None) -> list | None:
    """同 load()：先问 LCU（成功写缓存 app_dir/items.json，只存 id / categories），不可用用缓存，都没有 → None。"""
    if lcu is not None:
        try:
            rows = _clean_items(lcu.get(ITEMS_PATH))
            if rows:
                if path:
                    tmp = path + ".tmp"
                    with _lock:
                        try:
                            with open(tmp, "w", encoding="utf-8") as f:
                                json.dump({"v": 1, "items": rows}, f, separators=(",", ":"))
                            os.replace(tmp, path)
                        except OSError:
                            log.warning("保存物品缓存失败", exc_info=True)
                return rows
        except Exception as e:
            log.debug("读取物品目录失败：%s", e)
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                rows = _clean_items((json.load(f) or {}).get("items"))
            return rows or None
        except Exception:
            return None
    return None
