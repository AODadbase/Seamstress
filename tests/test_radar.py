from unittest import mock

from seamstress import postgame as P, radar


def _rep():
    rep = P.sample_report()
    P.assign_titles(rep)
    return rep


def test_render_png():
    if not radar._font_path():
        return
    png = radar.render(_rep(), "zh")
    assert png and png[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(png) < 8 * 1024 * 1024


def test_with_radar_sets_attachment_and_falls_back():
    rep = _rep()
    pl, png = P.with_radar(rep, P.discord_payload(rep, "zh"), "zh")
    if png:
        assert pl["embeds"][1]["image"]["url"] == "attachment://radar.png"
    with mock.patch.object(P.radar if hasattr(P, "radar") else radar, "render", side_effect=RuntimeError("x")):
        pl2, png2 = P.with_radar(rep, P.discord_payload(rep, "zh"), "zh")
    assert png2 is None and "image" not in pl2["embeds"][1]


def test_post_multipart_then_text_fallback():
    url = "https://discord.com/api/webhooks/1/abc"
    calls = []

    def fake_post(u, **kw):
        calls.append(kw)
        return mock.Mock(status_code=413 if "files" in kw else 204)
    pl = {"embeds": [{}, {"image": {"url": "attachment://radar.png"}}]}
    with mock.patch.object(P.requests, "post", side_effect=fake_post):
        ok, _ = P.post_discord(url, pl, png=b"\x89PNG")
    assert ok and "files" in calls[0] and "json" in calls[1] and "image" not in calls[1]["json"]["embeds"][1]
