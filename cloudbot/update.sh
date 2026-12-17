#!/usr/bin/env bash
# 更新云端机器人并重启：sudo /opt/seamstress/cloudbot/update.sh
# 可选：SEAMSTRESS_REF=分支 / tag / 完整 commit（默认 = 安装时用的，记在 /etc/seamstress-cloudbot.ref；旧名 SEAMSTRESS_BRANCH 也认）。
# CLOUDBOT-REVIEW-1 S1：以 root 运行，但只执行 root 拥有的东西——代码目录里只要有一个文件不归 root（或者谁都能写），就拒绝，
# 让你重新跑 install.sh（它会把那份不可信的目录挪走、重新拉）。不设 git safe.directory；git 关掉 fsmonitor / hooks。
# 整个脚本包在 main() 里：bash 先读完整个函数再执行，git 在执行中途换掉这个文件也不影响。
set -euo pipefail

main() {
  local DIR=/opt/seamstress SVC=seamstress-cloudbot REF_FILE=/etc/seamstress-cloudbot.ref
  [ "$(id -u)" -eq 0 ] || { echo "要用 sudo 运行" >&2; exit 1; }
  # 不归 root，或者属组 / 其他人可写（REVIEW-2 R4）→ 不可信。符号链接本身的权限永远是 777（chmod 改不了，也不起作用），
  # 只看它的属主（.venv/bin/python 这类链接归 root 就行）。
  if [ -n "$(find "$DIR" -xdev \( ! -user root -o \( ! -type l -perm /0022 \) \) -print -quit 2>/dev/null)" ]; then
    echo "出错：${DIR} 里有不属于 root 的文件（老版本 install.sh 装的）。重新运行一次 install.sh（见 cloudbot/README.zh-CN.md），它会重新拉一份干净的代码。" >&2
    exit 1
  fi
  local REF="${SEAMSTRESS_REF:-${SEAMSTRESS_BRANCH:-$(cat "$REF_FILE" 2>/dev/null || echo main)}}"
  case "$REF" in -*|*[!A-Za-z0-9._/-]*) echo "SEAMSTRESS_REF 不合法：$REF" >&2; exit 1;; esac
  local GIT=(git -c core.fsmonitor=false -c core.hooksPath=/dev/null -C "$DIR")
  "${GIT[@]}" fetch --depth 1 origin "$REF"
  "${GIT[@]}" checkout -q --force --detach FETCH_HEAD
  "${GIT[@]}" clean -qfdx -e .venv
  printf '%s\n' "$REF" > "$REF_FILE"
  "$DIR/.venv/bin/pip" install -r "$DIR/cloudbot/requirements.txt"
  "$DIR/.venv/bin/python" -m compileall -q "$DIR/cloudbot" "$DIR/seamstress" >/dev/null || true
  chown -R root:root "$DIR"
  chmod -R u+rwX,go+rX,go-w "$DIR"
  systemctl restart "$SVC"
  sleep 3
  systemctl --no-pager --lines=20 status "$SVC" || true
  echo "已更新到 $("${GIT[@]}" log -1 --format='%h %s')（${REF}）"
}

main "$@"
