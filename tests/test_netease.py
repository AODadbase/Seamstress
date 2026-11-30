import base64, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from seamstress import netease, config


def test_parse_links():
    assert netease.parse_link("https://music.163.com/song?id=506196018&userid=1") == ("song", "506196018")
    assert netease.parse_link("https://music.163.com/#/playlist?id=3063886556") == ("playlist", "3063886556")
    assert netease.parse_link("分享歌单：https://music.163.com/playlist?app_version=9.0&id=2472410487&userid=5 (来自@网易云音乐)") == ("playlist", "2472410487")
    assert netease.parse_link("https://y.music.163.com/m/song?id=29401226") == ("song", "29401226")
    assert netease.parse_link("song:123") == ("song", "123")
    assert netease.parse_link("hello") is None


def test_orpheus_url():
    u = netease.orpheus_url("playlist", "3063886556")
    assert u.startswith("orpheus://")
    assert json.loads(base64.b64decode(u[len("orpheus://"):])) == {"type": "playlist", "id": "3063886556", "cmd": "play"}


def test_presets_applied():
    cfg = config.load(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.toml"))
    assert cfg.moments["baron"].netease_id == "506196018"
    assert cfg.moments["champ_select"].netease_type == "playlist"
    assert all(m.netease_id for m in cfg.moments.values())
