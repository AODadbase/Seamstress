"""发版闸门：同一个版本号只发布一次（tools/release_gate.py + build.yml 的 release 作业）。"""
import importlib.util
import io
import os
import re
import urllib.error

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("release_gate", os.path.join(ROOT, "tools", "release_gate.py"))
G = importlib.util.module_from_spec(spec)
spec.loader.exec_module(G)


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _opener(status=200, body=b'{"tag_name": "v2.2.6"}', exc=None):
    seen = []

    def op(req, timeout=None):
        seen.append(req)
        if exc:
            raise exc
        if status != 200:
            raise urllib.error.HTTPError(req.full_url, status, "x", {}, io.BytesIO(b""))
        return _Resp(body)
    op.seen = seen
    return op


def test_decide():
    assert G.decide(exists=False, force=False) is True          # 新版本：发布
    assert G.decide(exists=True, force=False) is False          # 已发布：跳过，不覆盖
    assert G.decide(exists=True, force=True) is True            # 手动强制重发
    assert G.decide(exists=False, force=True) is True


def test_exists_200_and_404():
    op = _opener()
    assert G.release_exists("o/r", "v2.2.6", "tok", opener=op) is True
    assert op.seen[0].full_url == "https://api.github.com/repos/o/r/releases/tags/v2.2.6"
    assert op.seen[0].get_header("Authorization") == "Bearer tok"
    assert G.release_exists("o/r", "v9.9.9", opener=_opener(status=404)) is False


@pytest.mark.parametrize("op", [_opener(status=403), _opener(status=500), _opener(exc=urllib.error.URLError("down")),
                                _opener(body=b"not json"), _opener(body=b'{"tag_name": "v1.0.0"}')])
def test_any_other_error_fails_instead_of_publishing(op):
    with pytest.raises(G.GateError):
        G.release_exists("o/r", "v2.2.6", opener=op)


def _run(tmp_path, monkeypatch, exists, force="false"):
    out = tmp_path / "out.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    rc = G.main(["--repo", "o/r", "--version", "2.2.6", "--force", force], exists_fn=lambda *a: exists)
    return rc, out.read_text(encoding="utf-8") if out.exists() else ""


def test_main_writes_publish_flag(tmp_path, monkeypatch):
    assert _run(tmp_path, monkeypatch, True) == (0, "publish=false\n")
    assert _run(tmp_path / "..", monkeypatch, False)[1].endswith("publish=true\n")


def test_main_force(tmp_path, monkeypatch):
    assert _run(tmp_path, monkeypatch, True, force="true") == (0, "publish=true\n")
    assert _run(tmp_path / "..", monkeypatch, True, force="")[1].endswith("publish=false\n")   # push 事件里 inputs 为空


def test_main_query_error_fails_and_writes_nothing(tmp_path, monkeypatch):
    def boom(*a):
        raise G.GateError("HTTP 500")
    out = tmp_path / "out.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    assert G.main(["--repo", "o/r", "--version", "2.2.6"], exists_fn=boom) == 1
    assert not out.exists()


def test_build_yml_release_steps_are_gated():
    """release 作业里，闸门之后的每一步（下载产物、写说明、发布）都只在 publish == 'true' 时跑；强制重发只来自手动运行。"""
    with open(os.path.join(ROOT, ".github", "workflows", "build.yml"), encoding="utf-8") as f:
        y = f.read()
    rel = y[y.index("\n  release:"):]
    gate = rel.index("python3 tools/release_gate.py")
    assert "github.event_name == 'workflow_dispatch' && inputs.force_release" in rel
    steps = re.split(r"\n      - ", rel[gate:])[1:]
    assert len(steps) == 4, steps          # 下载产物、写说明、生成 latest.json（2.3.1）、发布
    for st in steps:
        assert "if: steps.gate.outputs.publish == 'true'" in st, st
    assert "force_release:" in y and "default: false" in y[y.index("force_release:"):y.index("force_release:") + 200]
