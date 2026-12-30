"""round9 PR-2：配乐屏外观设置键 ui_look（LANDING-PLAN §2 / §7 PR-2）。
"" = 经典（现状）/ "silk" 丝绸 / "poster" 海报。PR-2 只登记键：默认 ""、不迁移（新装和老用户都是 ""，迁移在 PR-10）、
旧值和未知值读成 ""；不进预设；app.py 建窗口时地址带 &look=（首帧不闪）。浏览器里的部分在 tests/ui/test_look_switch.py。"""
import os

import pytest

from seamstress import config as config_mod
from seamstress import presets

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_TOML = os.path.join(ROOT, "config.toml")


@pytest.fixture
def settings(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(config_mod, "settings_path", lambda: str(path))
    return path


def test_ui_look_registered_like_other_settings():
    assert config_mod.UI_LOOKS == ("", "silk", "poster")
    assert config_mod.DEFAULT_GENERAL["ui_look"] == ""
    assert "ui_look" in config_mod.NEW_GENERAL_KEYS_UI_LOOK and "ui_look" in config_mod.SETTINGS_GENERAL_KEYS
    assert "ui_look" in presets.EXCLUDE and "ui_look" not in presets.GENERAL      # 这台电脑的显示偏好，不进预设


@pytest.mark.parametrize("raw,want", [("", ""), ("silk", "silk"), ("poster", "poster"), ("SILK", "silk"), (" poster ", "poster"),
                                      ("classic", ""), ("bogus", ""), (None, ""), (1, ""), ("ink", "")])
def test_clean_unknown_and_old_values_read_as_classic(raw, want):
    assert config_mod._clean_general("ui_look", raw) == want


def test_ui_look_roundtrip(settings):
    settings.write_text("{}", encoding="utf-8")            # 老用户（settings.json 已经在）
    cfg = config_mod.load(CONFIG_TOML)
    for v, want in (("silk", "silk"), ("poster", "poster"), ("", ""), ("bogus", ""), ("Poster", "poster")):
        config_mod.save_settings(cfg, general={"ui_look": v})
        assert config_mod.load_settings()["general"]["ui_look"] == want
        assert config_mod.load(CONFIG_TOML).general["ui_look"] == want


def test_hand_edited_unknown_value_reads_as_classic(settings):
    settings.write_text('{"general": {"rules_v": 2, "ui_look": "velvet"}}', encoding="utf-8")
    assert config_mod.load(CONFIG_TOML).general["ui_look"] == ""


@pytest.mark.parametrize("fresh", [True, False])
def test_no_migration_yet(settings, fresh):
    """PR-2 不迁移：新装、老用户都留 ""（经典），什么都不写；新装默认 silk 和老用户迁移在 PR-10。"""
    if not fresh:
        settings.write_text('{"general": {"rules_v": 2, "language": "en"}}', encoding="utf-8")
    cfg = config_mod.load(CONFIG_TOML)
    assert cfg.general["ui_look"] == ""
    saved = config_mod.load_settings()["general"] if settings.exists() else {}
    assert "ui_look" not in saved


def test_window_url_carries_look():
    from seamstress import app as app_mod

    class C:
        general = {}
    for v, q in ((None, ""), ("", ""), ("silk", "silk"), ("poster", "poster"), ("bogus", ""), ("SILK", "silk")):
        C.general = {} if v is None else {"ui_look": v}
        assert app_mod.window_look(C) == "&look=" + q
    C.general = {"ui_theme": "ink", "ui_look": "poster"}
    url_t, _ = app_mod.window_theme(C)
    assert url_t + app_mod.window_look(C) == "?theme=ink&look=poster"
    # 建窗口的地址确实接上了 &look=（和 ?theme= 同一处）
    src = open(os.path.join(ROOT, "seamstress", "app.py"), encoding="utf-8").read()
    assert "url_t += window_look(self.cfg)" in src and "url + url_t" in src


def test_head_script_reads_look_before_first_frame():
    """<head> 里紧跟主题脚本的第二个脚本读 ?look= / localStorage，只认 silk / poster（经典 = 不写属性）。"""
    src = open(os.path.join(ROOT, "seamstress", "ui", "index.html"), encoding="utf-8").read()
    head = src[:src.index("<style>")]
    scripts = [line for line in head.splitlines() if line.startswith("<script>")]
    assert len(scripts) == 2 and "get('theme')" in scripts[0] and "get('look')" in scripts[1]
    assert "localStorage.getItem('ui_look')" in scripts[1] and "v === 'silk' || v === 'poster'" in scripts[1]
