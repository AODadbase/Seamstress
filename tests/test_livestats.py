"""对局中实时承伤 / 治疗估算。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from seamstress.livestats import LiveStats  # noqa: E402


def test_damage_and_heal():
    s = LiveStats()
    s.feed(1000, 1000, 2, 0.0)
    s.feed(700, 1000, 2, 0.2)          # 挨打 300
    s.feed(900, 1000, 2, 0.4)          # 回 200（自然回血只有 0.4）
    j = s.to_json()
    assert j["taken"] == 300 and 195 <= j["healed"] <= 200


def test_natural_regen_not_counted():
    s = LiveStats()
    s.feed(500, 1000, 5, 0.0)
    for i in range(1, 11):
        s.feed(500 + 5 * 0.2 * i, 1000, 5, 0.2 * i)
    assert s.to_json()["healed"] == 0


def test_level_up_and_items_not_heal():
    s = LiveStats()
    s.feed(800, 1000, 0, 0.0)
    s.feed(900, 1100, 0, 0.2)          # 升级：最大生命 +100，当前也 +100
    assert s.to_json()["healed"] == 0 and s.to_json()["taken"] == 0


def test_death_and_respawn():
    s = LiveStats()
    s.feed(300, 1000, 0, 0.0)
    s.feed(0, 1000, 0, 0.2)            # 被打死：最后 300
    s.feed(0, 1000, 0, 5.0)
    s.feed(1000, 1000, 0, 30.0)        # 复活满血，不算治疗
    j = s.to_json()
    assert j["taken"] == 300 and j["healed"] == 0 and not j["dead"]


def test_players_kda_and_kp():
    s = LiveStats()
    ps = [{"riotIdGameName": "Me", "team": "ORDER", "championName": "Lux",
           "scores": {"kills": 3, "deaths": 1, "assists": 5, "creepScore": 40}},
          {"riotIdGameName": "A", "team": "ORDER", "scores": {"kills": 7}},
          {"riotIdGameName": "E", "team": "CHAOS", "scores": {"kills": 9}}]
    s.feed_players(ps, "Me#CN1", 600)
    s.feed(1000, 1000, 0, 0.0)
    s.feed(0, 1000, 0, 0.2)
    j = s.to_json()
    assert (j["k"], j["d"], j["a"], j["cs"], j["kp"], j["champion"]) == (3, 1, 5, 40, 80, "Lux")
    assert j["taken_pm"] == 100
