#!/usr/bin/env bash
# review §6 补测（gaps）：一条命令复跑。产品代码不改；临时文件在 /tmp/gaps，结果 json / 日志拷到 $OUT。
#   bash stress/gaps/run_all.sh                 # 全部（冷启动 40 轮约 15 分钟，其余约 3 分钟）
#   ONLY="update rollback" bash stress/gaps/run_all.sh
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
OUT="${OUT:-/home/user/stress-out/raw/gaps}"
ONLY="${ONLY:-src update rollback mut cold}"
export STRESS_SRC_233="${STRESS_SRC_233:-/home/user/seamstress-233}"
export STRESS_SRC_240="${STRESS_SRC_240:-/tmp/gaps/src240}"
mkdir -p "$OUT" /tmp/gaps
has() { case " $ONLY " in *" $1 "*) return 0;; esac; return 1; }
cd "$REPO"
if has src; then   # 「main + PR 119」：main 的代码、版本号改成 2.4.0（只在 /tmp 拷贝里改）
  rm -rf "$STRESS_SRC_240"; mkdir -p "$STRESS_SRC_240"
  git archive HEAD | tar -x -C "$STRESS_SRC_240"
  sed -i 's/^APP_VERSION = ".*"/APP_VERSION = "2.4.0"/' "$STRESS_SRC_240/seamstress/version.py"
fi
if has update; then
  python3 -I "$HERE/update_e2e.py" --out "$OUT/update_e2e_233.json" > "$OUT/update_e2e_233.out" 2>&1; echo "update(2.3.3→2.4.0) rc=$?"
  STRESS_SRC="$STRESS_SRC_240" NEW_VER=2.4.1 GAPS_WORK=/tmp/gaps/update240 python3 -I "$HERE/update_e2e.py" --no-mac-script --no-firstboot \
    --out "$OUT/update_e2e_240.json" > "$OUT/update_e2e_240.out" 2>&1; echo "update(2.4.0→2.4.1 对照) rc=$?"
fi
if has rollback; then
  python3 -I "$HERE/rollback.py" --out "$OUT/rollback.json" > "$OUT/rollback.out" 2>&1; echo "rollback rc=$?"
fi
if has mut; then
  bash "$HERE/mutcheck_gaps.sh" > "$OUT/mutcheck_gaps.out" 2>&1; echo "mutcheck rc=$?"; cp /tmp/gaps/mut/*.log "$OUT/" 2>/dev/null
fi
if has cold; then
  python3 "$HERE/coldstart.py" --rounds "${ROUNDS:-40}" --out "$OUT/coldstart.json" > "$OUT/coldstart.out" 2>&1; echo "cold rc=$?"
fi
tail -n 3 "$OUT"/*.out
