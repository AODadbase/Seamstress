"""D.3 Amendment 7：`game.players` 顺序的检查（P0 条件 7：真实 game_detail 与夹具用同一个检查）。"""


def order_problems(game: dict) -> list[str]:
    """返回违反 ①②③ 的地方（空列表 = 合格）。

    ① teams：我方（含 me 的那一队 / 小队）在前，其余按 team 升序；
    ② 队内按 dmg 降序（相同时保持 eog 顺序——稳定排序，这里只能查"不升"）；
    ③ 斗魂竞技场（CHERRY）：按小队分组，每队 ≤ 2 人（2v2v…），我的小队在前。"""
    out = []
    teams = game.get("teams") or []
    if not teams:
        return ["no teams"]
    has_me = [i for i, t in enumerate(teams) if any(p.get("me") for p in t["players"])]
    if has_me and has_me != [0]:
        out.append(f"me not in teams[0]: {has_me}")
    rest = [t["team"] for t in teams[1:]]
    if rest != sorted(rest):
        out.append(f"other teams not ascending: {rest}")
    if len({t["team"] for t in teams}) != len(teams):
        out.append("duplicate team ids")
    for t in teams:
        d = [p["dmg"] for p in t["players"]]
        if d != sorted(d, reverse=True):
            out.append(f"team {t['team']} not by dmg desc")
    if game.get("mode") == "CHERRY" and any(len(t["players"]) > 2 for t in teams):
        out.append("arena teams not split into duos")
    return out


def flat(game: dict) -> list:
    return [p for t in game.get("teams") or [] for p in t["players"]]
