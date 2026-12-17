#!/usr/bin/env bash
# 更新云端机器人到仓库里最新的代码并重启：sudo /opt/seamstress/cloudbot/update.sh
# 可选：SEAMSTRESS_BRANCH=分支名（默认 = 现在用的分支）
set -euo pipefail
DIR=/opt/seamstress
SVC=seamstress-cloudbot
[ "$(id -u)" -eq 0 ] || { echo "要用 sudo 运行" >&2; exit 1; }
cd "$DIR"
git config --global --add safe.directory "$DIR" || true
BRANCH="${SEAMSTRESS_BRANCH:-$(git rev-parse --abbrev-ref HEAD)}"
[ "$BRANCH" != "HEAD" ] || BRANCH=main
git fetch --depth 1 origin "$BRANCH"
git reset --hard FETCH_HEAD
"$DIR/.venv/bin/pip" install -r "$DIR/cloudbot/requirements.txt"
chown -R seamstress:seamstress "$DIR"
systemctl restart "$SVC"
sleep 3
systemctl --no-pager --lines=20 status "$SVC" || true
echo "已更新到 $(git log -1 --format='%h %s')"
