#!/usr/bin/env bash
# Seamstress 云端机器人：一条命令装好（Ubuntu 22.04 / 24.04，ARM 或 x86）。
#   curl -fsSL https://raw.githubusercontent.com/AODadbase/seamstress/main/cloudbot/install.sh | sudo bash
# 可选环境变量：SEAMSTRESS_REPO（默认 GitHub 上的仓库）、SEAMSTRESS_BRANCH（默认 main）、RECONFIGURE=1（重新输入密钥）。
# 做的事：装系统依赖（git、Python、ffmpeg、libopus、espeak-ng）→ 拉代码到 /opt/seamstress → Python 虚拟环境 + 依赖 →
# 交互式写 /etc/seamstress-cloudbot.env（权限 600）→ systemd 服务 seamstress-cloudbot（开机自启）。重复运行是安全的（= 更新）。
set -euo pipefail

REPO="${SEAMSTRESS_REPO:-https://github.com/AODadbase/seamstress.git}"
BRANCH="${SEAMSTRESS_BRANCH:-main}"
DIR=/opt/seamstress
ENV_FILE=/etc/seamstress-cloudbot.env
SVC=seamstress-cloudbot
USER_NAME=seamstress

say() { printf '\n\033[1;35m==> %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31m出错：%s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "要用 root 运行：curl … | sudo bash"
command -v apt-get >/dev/null || die "这个脚本只支持 Ubuntu / Debian（apt）"

say "1/6 安装系统依赖（git、Python、ffmpeg、libopus、espeak-ng）"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y git ca-certificates curl python3 python3-venv python3-pip ffmpeg libopus0 espeak-ng
PY=python3
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
  # Ubuntu 22.04 自带 3.10；Seamstress 要 3.11+（universe 里有）
  apt-get install -y python3.11 python3.11-venv
  PY=python3.11
fi

say "2/6 准备运行用户 ${USER_NAME}"
id -u "$USER_NAME" >/dev/null 2>&1 || useradd --system --home-dir "$DIR" --shell /usr/sbin/nologin "$USER_NAME"

say "3/6 拉代码到 ${DIR}（${BRANCH}）"
if [ -d "$DIR/.git" ]; then
  git -C "$DIR" remote set-url origin "$REPO"
  git -C "$DIR" fetch --depth 1 origin "$BRANCH"
  git -C "$DIR" reset --hard FETCH_HEAD
else
  rm -rf "$DIR"
  git clone --depth 1 --branch "$BRANCH" "$REPO" "$DIR"
fi
git config --global --add safe.directory "$DIR" || true

say "4/6 Python 虚拟环境和依赖"
[ -x "$DIR/.venv/bin/python" ] || "$PY" -m venv "$DIR/.venv"
"$DIR/.venv/bin/pip" install --upgrade pip >/dev/null
"$DIR/.venv/bin/pip" install -r "$DIR/cloudbot/requirements.txt"
chown -R "$USER_NAME:$USER_NAME" "$DIR"

say "5/6 密钥（写进 ${ENV_FILE}，只有 root 能读）"
ask() {   # ask 变量名 提示 [secret]
  local v=""
  if [ "${3:-}" = "secret" ]; then read -r -s -p "$2: " v < /dev/tty; echo >&2; else read -r -p "$2: " v < /dev/tty; fi
  printf '%s' "$v"
}
if [ ! -f "$ENV_FILE" ] || [ "${RECONFIGURE:-0}" = "1" ]; then
  [ -r /dev/tty ] || die "没有终端可以输入密钥：先手动写 ${ENV_FILE}（见 cloudbot/README.zh-CN.md），再重新运行"
  echo "（输入时不会显示密钥；直接回车 = 用括号里的默认值）"
  DT=$(ask DISCORD_TOKEN "官方 Seamstress 机器人的 Token（开发者后台 › Bot › Reset Token）" secret)
  RU=$(ask RELAY_URL "官方中转地址（https://….workers.dev）")
  CS=$(ask CLOUD_SECRET "CLOUD_SECRET（和中转里 wrangler secret put CLOUD_SECRET 填的一样；直接回车 = 自动生成一串）" secret)
  [ -n "$CS" ] || { CS=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'); GEN_CS=1; }
  RK=$(ask RIOT_API_KEY "Riot API 密钥（RGAPI-…）" secret)
  DR=$(ask DEFAULT_REGION "默认服务器（na1 / euw1 / kr …）[na1]"); DR=${DR:-na1}
  LG=$(ask LANGUAGE "战报语言（zh / en）[zh]"); LG=${LG:-zh}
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
  chmod 600 "$ENV_FILE"; chown root:root "$ENV_FILE"
  if [ "${GEN_CS:-0}" = "1" ]; then
    echo; echo "已生成 CLOUD_SECRET。在电脑上的 relay 目录里运行下面这条，把它也设到中转里："
    echo "    npx wrangler secret put CLOUD_SECRET"
    echo "  提示输入时粘贴：${CS}"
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
WorkingDirectory=${DIR}
EnvironmentFile=${ENV_FILE}
Environment=PYTHONUNBUFFERED=1
ExecStart=${DIR}/.venv/bin/python -m cloudbot.main
Restart=always
RestartSec=10
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=full
ProtectHome=yes

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now ${SVC}
sleep 3
systemctl --no-pager --lines=0 status ${SVC} || true

cat <<DONE

装好了。常用命令：
  看日志（实时）：   sudo journalctl -u ${SVC} -f
  看最近 200 行：    sudo journalctl -u ${SVC} -n 200 --no-pager
  重启：             sudo systemctl restart ${SVC}
  改密钥：           sudo nano ${ENV_FILE}   然后重启
  更新到最新代码：   sudo ${DIR}/cloudbot/update.sh
  注册斜杠命令：     sudo ${DIR}/cloudbot/register.sh
DONE
