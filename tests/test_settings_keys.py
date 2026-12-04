"""A.4 末 + v5：2.0.2 新设置键的默认值，且都在 SETTINGS_GENERAL_KEYS（设置页 / _settings_json 能读写）。"""
from seamstress import config

WANT = {"bets_enabled": True, "discord_coins": True, "loan_confirm": True, "share_balance": True,
        "discord_radar": True, "fame_announce": True, "onboard_v": 0, "nav_page": "music",
        "motion_level": "full", "debrief_auto": True}


def test_new_keys_defaults_and_whitelisted():
    for k, v in WANT.items():
        assert config.DEFAULT_GENERAL[k] == v and type(config.DEFAULT_GENERAL[k]) is type(v), k
        assert k in config.SETTINGS_GENERAL_KEYS, k
    assert set(config.NEW_GENERAL_KEYS_2_0_2) == set(WANT)
    assert "discord_dedup" not in config.DEFAULT_GENERAL          # v4：随 E.12 推迟到 2.0.3
    assert len(set(config.SETTINGS_GENERAL_KEYS)) == len(config.SETTINGS_GENERAL_KEYS)


def test_new_keys_apply_from_settings_json():
    import types
    cfg = types.SimpleNamespace(general=dict(config.DEFAULT_GENERAL), moments={})
    config.apply_settings(cfg, {"general": {"share_balance": False, "motion_level": "off", "debrief_auto": False,
                                            "nav_page": "party", "not_a_key": 1}})
    assert cfg.general["share_balance"] is False and cfg.general["motion_level"] == "off"
    assert cfg.general["debrief_auto"] is False and cfg.general["nav_page"] == "party"
    assert "not_a_key" not in cfg.general
