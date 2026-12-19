"""tools/release_manifest.py：发版时生成 latest.json（中转 /update/latest 优先读它），以及 build.yml 只多这一步。"""
import hashlib
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import release_manifest as rm  # noqa: E402


@pytest.fixture
def files(tmp_path):
    w = tmp_path / "w" / "Seamstress-Setup.exe"
    m = tmp_path / "m" / "Seamstress.dmg"
    w.parent.mkdir()
    m.parent.mkdir()
    w.write_bytes(b"windows-installer")
    m.write_bytes(b"mac-dmg-bytes")
    return {"win": str(w), "mac": str(m)}


def test_manifest_has_both_installers_with_sha256(files):
    d = rm.build("2.3.1", files)
    assert d == {"version": "2.3.1", "assets": {
        "win": {"name": "Seamstress-Setup.exe", "size": 17, "sha256": hashlib.sha256(b"windows-installer").hexdigest()},
        "mac": {"name": "Seamstress.dmg", "size": 13, "sha256": hashlib.sha256(b"mac-dmg-bytes").hexdigest()}}}


@pytest.mark.parametrize("ver", ["v2.3.1", "2.3", "2.3.1-beta", "", "2.3.1\n"])
def test_bad_version_rejected(files, ver):
    with pytest.raises(rm.ManifestError):
        rm.build(ver, files)


def test_missing_or_empty_installer_rejected(files, tmp_path):
    os.remove(files["mac"])
    with pytest.raises(rm.ManifestError):
        rm.build("2.3.1", files)
    open(files["mac"], "wb").close()
    with pytest.raises(rm.ManifestError):
        rm.build("2.3.1", files)


def test_wrong_file_name_rejected(files, tmp_path):
    other = tmp_path / "Seamstress-Windows-portable.zip"
    other.write_bytes(b"x")
    with pytest.raises(rm.ManifestError):
        rm.build("2.3.1", {**files, "win": str(other)})


def test_cli_writes_json_and_fails_closed(files, tmp_path, capsys):
    out = tmp_path / "latest.json"
    assert rm.main(["--version", "2.3.1", "--win", files["win"], "--mac", files["mac"], "--out", str(out)]) == 0
    d = json.loads(out.read_text(encoding="utf-8"))
    assert d["version"] == "2.3.1" and set(d["assets"]) == {"win", "mac"}
    out2 = tmp_path / "bad.json"
    assert rm.main(["--version", "2.3", "--win", files["win"], "--mac", files["mac"], "--out", str(out2)]) == 1
    assert not out2.exists()


def test_manifest_shape_matches_relay_parser():
    """中转（relay/src/index.js 的 updateFromManifest）认的字段名和文件名与这里一致。"""
    js = open(os.path.join(ROOT, "relay", "src", "index.js"), encoding="utf-8").read()
    assert 'UPDATE_ASSETS = {win: "Seamstress-Setup.exe", mac: "Seamstress.dmg"}' in js
    assert rm.ASSETS == {"win": "Seamstress-Setup.exe", "mac": "Seamstress.dmg"}
    assert "releases/latest/download/latest.json" in js


def test_build_yml_generates_and_uploads_latest_json():
    y = open(os.path.join(ROOT, ".github", "workflows", "build.yml"), encoding="utf-8").read()
    rel = y[y.index("\n  release:"):]
    assert "python3 tools/release_manifest.py" in rel
    gen = rel.index("tools/release_manifest.py")
    up = rel.index("softprops/action-gh-release")
    assert gen < up                                                       # 先生成，再和安装包同一步上传
    files = rel[rel.index("files: |", up):]
    assert re.search(r"^\s+latest\.json\s*$", files, re.M)
    assert "out/Seamstress-Windows/Seamstress-Setup.exe" in files and "out/Seamstress-Mac/Seamstress.dmg" in files
