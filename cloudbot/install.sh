#!/usr/bin/env bash
# Seamstress 云端机器人：一条命令装好（Ubuntu 22.04 / 24.04、Debian 12，ARM 或 x86；Google Cloud e2-micro / Oracle A1 都行）。
#   推荐固定到一个 tag / commit（下载的脚本和拉下来的代码是同一份）：
#   curl -fsSL https://raw.githubusercontent.com/AODadbase/seamstress/<tag或commit>/cloudbot/install.sh | sudo SEAMSTRESS_REF=<tag或commit> bash
# 可选环境变量：SEAMSTRESS_REPO（默认 GitHub 上的仓库）、SEAMSTRESS_REF（分支 / tag / 完整 commit，默认 main；
# 旧名 SEAMSTRESS_BRANCH 也认）、RECONFIGURE=1（重新输入密钥）。
# 做的事：装系统依赖（git、Python、ffmpeg、libopus、espeak-ng）→ 拉代码到 /opt/seamstress → Python 虚拟环境 + 依赖 →
# 交互式写 /etc/seamstress-cloudbot.env（权限 600）→ systemd 服务 seamstress-cloudbot（开机自启）。重复运行是安全的（= 更新）。
#
# 安全（CLOUDBOT-REVIEW-1 S1）：
# - 代码目录 /opt/seamstress（含 .git、.venv、这些脚本）**归 root**，服务用户 seamstress 只读；服务用户唯一能写的是
#   /var/lib/seamstress-cloudbot（systemd StateDirectory，它的 HOME）和私有 /tmp。所以机器人进程就算被攻破，也改不了
#   root 之后会执行的任何东西（git 配置 / hooks、.venv/bin/pip、update.sh …）。不设 git safe.directory。
# - systemd：ProtectSystem=strict、ProtectHome、NoNewPrivileges、PrivateTmp、PrivateDevices、不给任何 capability 等（见下面）。
# - 整个脚本包在 main() 里，最后一行才调用：curl | bash 下载到一半断了不会执行半截。
set -euo pipefail

main() {
  local REPO="${SEAMSTRESS_REPO:-https://github.com/AODadbase/seamstress.git}"
  local REF="${SEAMSTRESS_REF:-${SEAMSTRESS_BRANCH:-main}}"
  local DIR=/opt/seamstress
  local ENV_FILE=/etc/seamstress-cloudbot.env
  local REF_FILE=/etc/seamstress-cloudbot.ref
  local SVC=seamstress-cloudbot
  local USER_NAME=seamstress
  local STATE=/var/lib/seamstress-cloudbot

  say() { printf '\n\033[1;35m==> %s\033[0m\n' "$*"; }
  die() { printf '\n\033[1;31m出错：%s\033[0m\n' "$*" >&2; exit 1; }

  [ "$(id -u)" -eq 0 ] || die "要用 root 运行：curl … | sudo bash"
  command -v apt-get >/dev/null || die "这个脚本只支持 Ubuntu / Debian（apt）"
  case "$REF" in -*|*[!A-Za-z0-9._/-]*) die "SEAMSTRESS_REF 不合法：$REF";; esac

  # 小内存机器（Google Cloud e2-micro 1 GB、Oracle E2.1.Micro 1 GB）：pip 装依赖和机器人运行时可能被 OOM 杀掉 →
  # 内存不到 2 GB 且现有 swap 不到 1 GB 时，建一个 2 GB 的 /swapfile 并写进 /etc/fstab（开机自动挂上）。重复运行不重复建。
  local MEM_KB SWAP_KB
  MEM_KB=$(awk '/^MemTotal:/{print $2}' /proc/meminfo)
  SWAP_KB=$(awk 'NR>1{s+=$3} END{print s+0}' /proc/swaps)
  if [ "${MEM_KB:-0}" -lt 2000000 ] && [ "${SWAP_KB:-0}" -lt 1000000 ]; then
    say "0/6 内存只有 $((MEM_KB / 1024)) MB：加一个 2 GB 的交换文件 /swapfile"
    if [ ! -f /swapfile ]; then
      fallocate -l 2G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none
      chmod 600 /swapfile
      mkswap /swapfile >/dev/null
    fi
    swapon /swapfile 2>/dev/null || true
    grep -qE '^/swapfile[[:space:]]' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
    swapon --show || true
  fi

  say "1/6 安装系统依赖（git、Python、ffmpeg、libopus、espeak-ng）"
  export DEBIAN_FRONTEND=noninteractive
  # 新开的云主机（Google Cloud / Oracle）开机后几分钟内 unattended-upgrades 会占着 apt 的锁 → 等它放开（最多 15 分钟），
  # apt-get 自己也带 DPkg::Lock::Timeout 再等。中途失败重跑整条安装命令是安全的。
  local APT=(apt-get -o DPkg::Lock::Timeout=900)
  wait_apt() {
    local i=0 locks=(/var/lib/dpkg/lock-frontend /var/lib/dpkg/lock /var/lib/apt/lists/lock /var/cache/apt/archives/lock)
    command -v fuser >/dev/null || return 0
    while fuser "${locks[@]}" >/dev/null 2>&1; do
      [ "$i" -eq 0 ] && echo "  系统正在自动更新（apt 被占用），等它结束……（通常 1–5 分钟）"
      i=$((i + 1)); [ "$i" -ge 180 ] && die "等了 15 分钟 apt 还被占用：过一会儿重新运行这条安装命令"
      sleep 5
    done
  }
  wait_apt
  "${APT[@]}" update -y
  wait_apt
  "${APT[@]}" install -y git ca-certificates curl python3 python3-venv python3-pip ffmpeg libopus0 espeak-ng
  local PY=python3
  if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
    # Ubuntu 22.04 自带 3.10；Seamstress 要 3.11+（universe 里有）
    wait_apt
    "${APT[@]}" install -y python3.11 python3.11-venv
    PY=python3.11
  fi

  say "2/6 准备运行用户 ${USER_NAME}（只读代码，只能写 ${STATE}）"
  if id -u "$USER_NAME" >/dev/null 2>&1; then
    usermod --home "$STATE" "$USER_NAME" 2>/dev/null || true
  else
    useradd --system --no-create-home --home-dir "$STATE" --shell /usr/sbin/nologin "$USER_NAME"
  fi

  say "3/6 拉代码到 ${DIR}（${REF}）"
  # 以前的版本把代码目录交给了服务用户：那份代码（.git/config、hooks、.venv）不能再信任 → 挪走，重新拉一份全新的
  # 不归 root，或者属组 / 其他人可写（REVIEW-2 R4）→ 不可信。符号链接本身的权限永远是 777（chmod 改不了，也不起作用），
  # 只看它的属主（.venv/bin/python 这类链接归 root 就行）。
  if [ -e "$DIR" ] && [ -n "$(find "$DIR" -xdev \( ! -user root -o \( ! -type l -perm /0022 \) \) -print -quit 2>/dev/null)" ]; then
    local OLD="${DIR}.untrusted.$(date +%s)"
    echo "  ${DIR} 里有不属于 root 的文件：挪到 ${OLD}（确认没用后可以删掉），重新拉代码"
    systemctl stop "$SVC" 2>/dev/null || true
    mv "$DIR" "$OLD"
    chown -R root:root "$OLD"; chmod -R go-rwx "$OLD"
  fi
  # REVIEW-2 N3：老版本（db44a06）的 install.sh / update.sh 往 root 的 git 配置里加过 safe.directory=/opt/seamstress。
  # 只删这一条（值正好是 /opt/seamstress），管理员自己加的其他 safe.directory 不动；没有就什么都不做。
  if [ -f /root/.gitconfig ]; then
    git config --file /root/.gitconfig --unset-all safe.directory '^/opt/seamstress/?$' 2>/dev/null || true
  fi
  local GIT=(git -c core.fsmonitor=false -c core.hooksPath=/dev/null)
  # 私有仓库先 clone 到本机某个目录、SEAMSTRESS_REPO 指向它时：那份是你（管理员）自己的，允许 root 从它拉（只对这一条命令）
  local SRC=()
  case "$REPO" in /*) SRC=(-c "safe.directory=$REPO" -c "safe.directory=$REPO/.git");; esac
  if [ ! -d "$DIR/.git" ]; then
    rm -rf "$DIR"
    mkdir -p "$DIR"
    "${GIT[@]}" -C "$DIR" init -q
    "${GIT[@]}" -C "$DIR" remote add origin "$REPO"
  else
    "${GIT[@]}" -C "$DIR" remote set-url origin "$REPO"
  fi
  "${GIT[@]}" "${SRC[@]}" -C "$DIR" fetch --depth 1 origin "$REF"
  "${GIT[@]}" -C "$DIR" checkout -q --force --detach FETCH_HEAD
  "${GIT[@]}" -C "$DIR" clean -qfdx -e .venv
  printf '%s\n' "$REF" > "$REF_FILE"; chmod 644 "$REF_FILE"

  say "4/6 Python 虚拟环境和依赖"
  [ -x "$DIR/.venv/bin/python" ] || "$PY" -m venv "$DIR/.venv"
  "$DIR/.venv/bin/pip" install --upgrade pip >/dev/null
  "$DIR/.venv/bin/pip" install -r "$DIR/cloudbot/requirements.txt"
  "$DIR/.venv/bin/python" -m compileall -q "$DIR/cloudbot" "$DIR/seamstress" >/dev/null || true
  # 代码和 .venv 归 root，其他人只读（服务用户运行时不写代码目录）
  chown -R root:root "$DIR"
  chmod -R u+rwX,go+rX,go-w "$DIR"
  install -d -o "$USER_NAME" -g "$USER_NAME" -m 700 "$STATE"

  say "5/6 密钥（写进 ${ENV_FILE}，只有 root 能读）"
  ask() {   # ask 提示 [secret]
    local v=""
    if [ "${2:-}" = "secret" ]; then read -r -s -p "$1: " v < /dev/tty; echo >&2; else read -r -p "$1: " v < /dev/tty; fi
    printf '%s' "$v"
  }
  if [ ! -f "$ENV_FILE" ] || [ "${RECONFIGURE:-0}" = "1" ]; then
    [ -r /dev/tty ] || die "没有终端可以输入密钥：先手动写 ${ENV_FILE}（见 cloudbot/README.zh-CN.md），再重新运行"
    echo "（输入时不会显示密钥；直接回车 = 用括号里的默认值）"
    local DT RU CS RK DR LG GEN_CS=0
    DT=$(ask "官方 Seamstress 机器人的 Token（开发者后台 › Bot › Reset Token）" secret)
    RU=$(ask "官方中转地址（https://….workers.dev）")
    CS=$(ask "CLOUD_SECRET（和中转里 wrangler secret put CLOUD_SECRET 填的一样；直接回车 = 自动生成一串）" secret)
    [ -n "$CS" ] || { CS=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'); GEN_CS=1; }
    RK=$(ask "Riot API 密钥（RGAPI-…；建议和中转用的不是同一把）" secret)
    DR=$(ask "默认服务器（na1 / euw1 / kr …）[na1]"); DR=${DR:-na1}
    LG=$(ask "战报语言（zh / en）[zh]"); LG=${LG:-zh}
    (
      umask 077
      cat > "$ENV_FILE" <<CONF
# Seamstress 云端机器人（install.sh 生成；改完 sudo systemctl restart ${SVC}）
DISCORD_TOKEN=${DT}
RELAY_URL=${RU%/}
CLOUD_SECRET=${CS}
RIOT_API_KEY=${RK}
DEFAULT_REGION=${DR}
LANGUAGE=${LG}
VOICE=1
CONF
    )
    chmod 600 "$ENV_FILE"; chown root:root "$ENV_FILE"
    if [ "$GEN_CS" = "1" ]; then
      echo; echo "已生成 CLOUD_SECRET。在电脑上的 relay 目录里运行下面这条，把它也设到中转里："
      echo "    npx wrangler secret put CLOUD_SECRET"
      echo "  提示输入时粘贴：${CS}"
      echo "  （设好以后执行 clear 清屏；以后要再看：sudo grep CLOUD_SECRET ${ENV_FILE}）"
    fi
  else
    echo "已有 ${ENV_FILE}，不改（要重新输入：curl … | sudo RECONFIGURE=1 bash）"
  fi

  say "6/6 systemd 服务 ${SVC}（开机自启）"
  cat > /etc/systemd/system/${SVC}.service <<UNIT
[Unit]
Description=Seamstress cloud bot (automatic League match reports in Discord)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${USER_NAME}
Group=${USER_NAME}
WorkingDirectory=${DIR}
EnvironmentFile=${ENV_FILE}
Environment=PYTHONUNBUFFERED=1
Environment=PYTHONDONTWRITEBYTECODE=1
Environment=HOME=${STATE}
ExecStart=${DIR}/.venv/bin/python -m cloudbot.main
Restart=always
RestartSec=10
# 只能写自己的数据目录（${STATE}）和私有 /tmp；代码目录、系统、/home 都只读 / 看不到
StateDirectory=seamstress-cloudbot
StateDirectoryMode=0700
ProtectSystem=strict
ReadWritePaths=${STATE}
ProtectHome=yes
PrivateTmp=yes
NoNewPrivileges=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
ProtectHostname=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
CapabilityBoundingSet=
AmbientCapabilities=
SystemCallArchitectures=native
UMask=0077
# 不加 MemoryDenyWriteExecute：PyNaCl / cffi、ctypes 回调要可写可执行的内存，加了语音会坏

[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload
  systemctl enable "${SVC}"
  systemctl restart "${SVC}"
  sleep 3
  systemctl --no-pager --lines=0 status "${SVC}" || true

  cat <<DONE

装好了（代码版本：$("${GIT[@]}" -C "$DIR" log -1 --format='%h %s' 2>/dev/null || echo "$REF")）。常用命令：
  看日志（实时）：   sudo journalctl -u ${SVC} -f
  看最近 200 行：    sudo journalctl -u ${SVC} -n 200 --no-pager
  重启：             sudo systemctl restart ${SVC}
  改密钥：           sudo nano ${ENV_FILE}   然后重启
  更新代码：         sudo ${DIR}/cloudbot/update.sh            （默认跟着 ${REF}；换版本：sudo SEAMSTRESS_REF=<tag或commit> ${DIR}/cloudbot/update.sh）
  注册斜杠命令：     sudo ${DIR}/cloudbot/register.sh
DONE
}

main "$@"
