"""发版闸门（build.yml 的 release 作业用）：同一个版本号只发布一次。

main 上每次构建成功都会跑 release 作业。以前它按 APP_VERSION 直接发布 / 更新 Release，
发布之后再合并的 PR 会把已发布版本的安装包覆盖掉（2.2.6 出过一次）。现在：
- v{版本} 的 Release 已经存在 → 跳过发布（资产和正文都不动）；
- 不存在 → 发布；
- 手动运行（workflow_dispatch）且勾了「强制重发」→ 发布（覆盖）。
查询失败（网络、权限、限流，除 404 以外的任何错误）→ 作业失败，宁可不发也不覆盖。

用法（在 Actions 里）：
    python tools/release_gate.py --repo OWNER/NAME --version 2.2.6 [--force true]
结果写到 $GITHUB_OUTPUT：publish=true|false；同时打印一行说明。
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"


class GateError(RuntimeError):
    pass


def release_exists(repo: str, tag: str, token: str = "", opener=urllib.request.urlopen) -> bool:
    """tag 对应的 Release 在不在。404 = 不在；其他错误一律抛 GateError。"""
    req = urllib.request.Request(f"{API}/repos/{repo}/releases/tags/{tag}",
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": "release-gate"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with opener(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        raise GateError(f"查询 {tag} 失败：HTTP {e.code}") from e
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise GateError(f"查询 {tag} 失败：{e}") from e
    if data.get("tag_name") != tag:
        raise GateError(f"查询 {tag} 返回了意外内容")
    return True


def decide(exists: bool, force: bool) -> bool:
    """要不要发布：版本是新的，或者手动强制重发。"""
    return bool(force) or not exists


def _truthy(s: str) -> bool:
    return str(s).strip().lower() in ("1", "true", "yes", "on")


def main(argv=None, exists_fn=release_exists) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--force", default="false")
    a = ap.parse_args(argv)
    tag = "v" + a.version.lstrip("v")
    force = _truthy(a.force)
    try:
        exists = exists_fn(a.repo, tag, os.environ.get("GITHUB_TOKEN", ""))
    except GateError as e:
        print(f"::error::{e}。为避免覆盖已发布版本，本次不发布。")
        return 1
    publish = decide(exists, force)
    why = ("强制重发" if force and exists else "新版本") if publish else "已经发布过，跳过；不改资产和正文"
    print(f"{tag}: exists={exists} force={force} → publish={publish}（{why}）")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"publish={'true' if publish else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
