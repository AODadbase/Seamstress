"""发版清单 latest.json（build.yml 的 release 作业用，和安装包同一步上传到 Release）。

官方中转的 /update/latest 先读 github.com/…/releases/latest/download/latest.json（走下载通道，不占 GitHub API 额度；
Cloudflare 出口不带 token 问 API 经常被限流，2026-12-19 线上实测一直 503）。内容：
    {"version": "2.3.1",
     "assets": {"win": {"name": "Seamstress-Setup.exe", "size": 36732477, "sha256": "…"},
                "mac": {"name": "Seamstress.dmg", "size": 44437863, "sha256": "…"}}}
只收两个安装包；哈希从构建产物本身算。任何一个缺失、版本号格式不对 → 退出码 1（发版失败，不发残缺的清单）。

用法：python tools/release_manifest.py --version 2.3.1 --win out/Seamstress-Windows/Seamstress-Setup.exe \
        --mac out/Seamstress-Mac/Seamstress.dmg --out latest.json
"""
import argparse
import hashlib
import json
import os
import re
import sys

ASSETS = {"win": "Seamstress-Setup.exe", "mac": "Seamstress.dmg"}
VER_RE = re.compile(r"^\d{1,4}\.\d{1,4}\.\d{1,4}$")


class ManifestError(RuntimeError):
    pass


def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build(version: str, files: dict) -> dict:
    """files = {"win": 路径, "mac": 路径} → 清单 dict。"""
    if not VER_RE.fullmatch(version or ""):
        raise ManifestError(f"bad version {version!r}")
    assets = {}
    for plat, name in ASSETS.items():
        path = files.get(plat) or ""
        if os.path.basename(path) != name:
            raise ManifestError(f"{plat}: expected {name}, got {path!r}")
        if not os.path.isfile(path) or not os.path.getsize(path):
            raise ManifestError(f"{plat}: missing or empty {path}")
        assets[plat] = {"name": name, "size": os.path.getsize(path), "sha256": sha256_of(path)}
    return {"version": version, "assets": assets}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--win", required=True)
    ap.add_argument("--mac", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        m = build(a.version, {"win": a.win, "mac": a.mac})
    except ManifestError as e:
        print(f"::error::latest.json: {e}")
        return 1
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(m, f, indent=1)
    print(f"latest.json: {m['version']} " + ", ".join(f"{k}={v['sha256'][:12]}…" for k, v in m["assets"].items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
