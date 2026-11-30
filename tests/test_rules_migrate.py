from seamstress import config as config_mod


def test_old_default_rules_are_upgraded(tmp_path, monkeypatch):
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    toml = tmp_path / "config.toml"
    toml.write_text("[general]\nmin_play_seconds = 60\nevent_max_delay = 10\nphase_cut_max_wait = 15\n", encoding="utf-8")
    cfg = config_mod.load(str(toml))
    assert cfg.general["min_play_seconds"] == 20      # 旧默认值 → 新默认值
    assert cfg.general["event_max_delay"] == 8
    assert cfg.general["phase_cut_max_wait"] == 15    # 用户自己改过的保留
    assert cfg.general["music_fade"] is False
    cfg.general["min_play_seconds"] = 60
    config_mod.save_settings(cfg, {"min_play_seconds": 60})
    assert config_mod.load(str(toml)).general["min_play_seconds"] == 60   # 迁移只做一次
