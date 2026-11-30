"""后台播放：拿地址、下载、会员歌标记失败。"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from seamstress import config as config_mod, stream


class R:
    def __init__(self, body=None, data=b""):
        self.body, self.data = body, data

    def json(self): return self.body
    def raise_for_status(self): pass
    def iter_content(self, n): yield self.data
    def __enter__(self): return self
    def __exit__(self, *a): pass


class S:
    headers = {}

    def get(self, url, params=None, **kw):
        if url == stream.API:
            sid = params["ids"].strip("[]")
            if sid == "9":
                return R({"data": [{"id": 9, "url": "http://x/9.mp3", "code": 200, "freeTrialInfo": {"start": 0, "end": 30}}]})
            if sid == "8":
                return R({"data": [{"id": 8, "url": None, "code": 404}]})
            return R({"data": [{"id": int(sid), "url": "http://x/a.mp3", "code": 200, "freeTrialInfo": None}]})
        return R(data=b"\xff" * 200_000)


def test_stream(tmp_path, monkeypatch):
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    st = stream.Streamer(session=S())
    for sid in ("1", "8", "9"):
        st.request(sid)
    end = time.time() + 5
    while time.time() < end and st.loading:
        time.sleep(0.02)
    assert st.status("1") == "ready" and os.path.getsize(st.get("1")) == 200_000
    assert st.status("8") == "failed" and st.failed["8"] == "unavailable"
    assert st.status("9") == "failed" and st.failed["9"] == "vip"
