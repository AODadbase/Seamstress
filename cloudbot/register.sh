#!/usr/bin/env bash
# 注册 / 更新斜杠命令（/绑定 /link /解绑 /unlink）：sudo /opt/seamstress/cloudbot/register.sh [--guild 服务器id]
# CLOUDBOT-REVIEW-1 S1：以 root 运行（要读 600 的 env 文件），所以先确认代码目录（含 .venv）全部归 root、没人能写。
set -euo pipefail

main() {
  local DIR=/opt/seamstress
  [ "$(id -u)" -eq 0 ] || { echo "要用 sudo 运行" >&2; exit 1; }
  # 不归 root，或者属组 / 其他人可写（REVIEW-2 R4）→ 不可信。符号链接本身的权限永远是 777（chmod 改不了，也不起作用），
  # 只看它的属主（.venv/bin/python 这类链接归 root 就行）。
  if [ -n "$(find "$DIR" -xdev \( ! -user root -o \( ! -type l -perm /0022 \) \) -print -quit 2>/dev/null)" ]; then
    echo "出错：${DIR} 里有不属于 root 的文件。先重新运行一次 install.sh（见 cloudbot/README.zh-CN.md）。" >&2
    exit 1
  fi
  cd "$DIR"
  exec "$DIR/.venv/bin/python" -E -m cloudbot.register_commands --env-file /etc/seamstress-cloudbot.env "$@"
}

main "$@"
