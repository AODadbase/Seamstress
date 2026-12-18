#!/usr/bin/env bash
# 更新云端机器人、重新注册斜杠命令并重启：sudo /opt/seamstress/cloudbot/update.sh
# 可选：SEAMSTRESS_REF=分支 / tag / commit（完整 40 位或至少 7 位的短 SHA；默认 = 上次用的，记在 /etc/seamstress-cloudbot.ref；
#       旧名 SEAMSTRESS_BRANCH 也认）。
# 自动更新（2026-12-18）：
#   sudo /opt/seamstress/cloudbot/update.sh --enable-auto    每天自动检查 main，有新提交就更新 + 重新注册命令 + 重启（systemd timer）
#   sudo /opt/seamstress/cloudbot/update.sh --disable-auto   关掉
#   sudo /opt/seamstress/cloudbot/update.sh --auto           （timer 调用）远端没变就什么都不做
# CLOUDBOT-REVIEW-1 S1：以 root 运行，但只执行 root 拥有的东西——代码目录里只要有一个文件不归 root（或者谁都能写），就拒绝，
# 让你重新跑 install.sh（它会把那份不可信的目录挪走、重新拉）。不设 git safe.directory；git 关掉 fsmonitor / hooks。
# 整个脚本包在 main() 里：bash 先读完整个函数再执行，git 在执行中途换掉这个文件也不影响。
set -euo pipefail

main() {
  local DIR=/opt/seamstress SVC=seamstress-cloudbot REF_FILE=/etc/seamstress-cloudbot.ref MODE="${1:-}"
  local UNIT=/etc/systemd/system/seamstress-cloudbot-update
  [ "$(id -u)" -eq 0 ] || { echo "要用 sudo 运行" >&2; exit 1; }
  case "$MODE" in
    ""|--auto) ;;
    --enable-auto)
      cat > "${UNIT}.service" <<EOF
[Unit]
Description=Seamstress 云端机器人自动更新（跟 main）
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
Environment=SEAMSTRESS_REF=main
ExecStart=${DIR}/cloudbot/update.sh --auto
EOF
      cat > "${UNIT}.timer" <<EOF
[Unit]
Description=每天检查一次 Seamstress 云端机器人更新

[Timer]
OnCalendar=*-*-* 20:00:00 UTC
RandomizedDelaySec=1h
Persistent=true

[Install]
WantedBy=timers.target
EOF
      printf 'main\n' > "$REF_FILE"
      systemctl daemon-reload
      systemctl enable --now seamstress-cloudbot-update.timer
      echo "已开启自动更新：每天北京时间早上 4–5 点检查 main，有新版本就更新、重新注册命令、重启。"
      echo "看下次检查时间：systemctl list-timers seamstress-cloudbot-update.timer   看记录：journalctl -u seamstress-cloudbot-update -n 30"
      return 0;;
    --disable-auto)
      systemctl disable --now seamstress-cloudbot-update.timer 2>/dev/null || true
      rm -f "${UNIT}.service" "${UNIT}.timer"
      systemctl daemon-reload
      echo "已关闭自动更新。"
      return 0;;
    *) echo "用法：update.sh [--enable-auto | --disable-auto | --auto]" >&2; exit 1;;
  esac
  # 不归 root，或者属组 / 其他人可写（REVIEW-2 R4）→ 不可信。符号链接本身的权限永远是 777（chmod 改不了，也不起作用），
  # 只看它的属主（.venv/bin/python 这类链接归 root 就行）。
  if [ -n "$(find "$DIR" -xdev \( ! -user root -o \( ! -type l -perm /0022 \) \) -print -quit 2>/dev/null)" ]; then
    echo "出错：${DIR} 里有不属于 root 的文件（老版本 install.sh 装的）。重新运行一次 install.sh（见 cloudbot/README.zh-CN.md），它会重新拉一份干净的代码。" >&2
    exit 1
  fi
  local REF="${SEAMSTRESS_REF:-${SEAMSTRESS_BRANCH:-$(cat "$REF_FILE" 2>/dev/null || echo main)}}"
  case "$REF" in -*|*[!A-Za-z0-9._/-]*) echo "SEAMSTRESS_REF 不合法：$REF" >&2; exit 1;; esac
  local GIT=(git -c core.fsmonitor=false -c core.hooksPath=/dev/null -C "$DIR")
  local OLD; OLD="$("${GIT[@]}" rev-parse HEAD 2>/dev/null || echo none)"
  if [[ "$REF" =~ ^[0-9a-f]{7,39}$ ]]; then
    # 短 SHA：GitHub 不让按短 SHA fetch。先拉 main 最近的提交，在里面找到完整 SHA
    "${GIT[@]}" fetch -q --depth 300 origin main
    local FULL; FULL="$("${GIT[@]}" rev-parse -q --verify "${REF}^{commit}" 2>/dev/null || true)"
    [ -n "$FULL" ] || { echo "在 main 最近 300 个提交里找不到 ${REF}：请用完整 40 位 commit 或 tag" >&2; exit 1; }
    REF="$FULL"
  fi
  "${GIT[@]}" fetch -q --depth 1 origin "$REF"
  local NEW; NEW="$("${GIT[@]}" rev-parse FETCH_HEAD)"
  if [ "$MODE" = "--auto" ] && [ "$NEW" = "$OLD" ]; then
    echo "已经是最新（${REF} = ${NEW:0:7}），不用更新"
    return 0
  fi
  "${GIT[@]}" checkout -q --force --detach FETCH_HEAD
  "${GIT[@]}" clean -qfdx -e .venv
  printf '%s\n' "$REF" > "$REF_FILE"
  "$DIR/.venv/bin/pip" install -q -r "$DIR/cloudbot/requirements.txt"
  "$DIR/.venv/bin/python" -m compileall -q "$DIR/cloudbot" "$DIR/seamstress" >/dev/null || true
  chown -R root:root "$DIR"
  chmod -R u+rwX,go+rX,go-w "$DIR"
  # 新版本可能加了斜杠命令：顺手重新注册（失败不影响重启；注册是覆盖式的，重复跑没关系）
  "$DIR/cloudbot/register.sh" || echo "（重新注册斜杠命令失败，可以稍后手动跑 sudo ${DIR}/cloudbot/register.sh）" >&2
  systemctl restart "$SVC"
  sleep 3
  systemctl --no-pager --lines=20 status "$SVC" || true
  echo "已更新到 $("${GIT[@]}" log -1 --format='%h %s')（${REF}）"
}

main "$@"
