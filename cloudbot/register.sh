#!/usr/bin/env bash
# 注册 / 更新斜杠命令（/绑定 /link /解绑 /unlink）：sudo /opt/seamstress/cloudbot/register.sh [--guild 服务器id]
set -euo pipefail
DIR=/opt/seamstress
cd "$DIR"
exec "$DIR/.venv/bin/python" -m cloudbot.register_commands --env-file /etc/seamstress-cloudbot.env "$@"
