#!/usr/bin/env bash
# 存档升级与损坏层：一条命令全跑。产品代码不改；临时文件全在 $STRESS_TMP（默认 /tmp/stress-saves）。
#   bash stress/saves/run_all.sh                 # 默认：每种文件 10000 份变异，2 个进程
#   N=2000 W=2 bash stress/saves/run_all.sh      # 快速版
# 每一步的完整输出在 $STRESS_TMP/logs/。退出码：0 = 全部不变量成立；非 0 = 有失败（见各步日志 / 末尾汇总）。
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
export STRESS_SRC="${STRESS_SRC:-/home/user/seamstress}"
export STRESS_SRC_233="${STRESS_SRC_233:-/home/user/seamstress-233}"
export STRESS_TMP="${STRESS_TMP:-/tmp/stress-saves}"
export PYTHONHASHSEED="${PYTHONHASHSEED:-0}"   # gen_233 写出的存档字节可复现（2.3.3 里有 set 迭代顺序）
N="${N:-10000}"; W="${W:-2}"; SEED="${SEED:-240}"
PY="${PYTHON:-python3}"
mkdir -p "$STRESS_TMP/logs"
L="$STRESS_TMP/logs"
declare -A RC
step() {   # step 名字 命令...
  local name=$1; shift
  local t0=$(date +%s)
  echo "=== $name ($(date +%T))"
  nice -n 10 "$@" > "$L/$name.log" 2>&1
  RC[$name]=$?
  echo "    rc=${RC[$name]}  $(( $(date +%s) - t0 ))s  → $L/$name.log"
  tail -n 3 "$L/$name.log" | sed 's/^/    | /'
}
step gen_233   env STRESS_SRC="$STRESS_SRC_233" "$PY" -I "$HERE/gen_233.py"
step upgrade   "$PY" -I "$HERE/upgrade_240.py"
step failwrite "$PY" -I "$HERE/failwrite_240.py"
step fuzz      "$PY" -I "$HERE/fuzz_240.py" --n "$N" --workers "$W" --seed "$SEED"
step replay    "$PY" -I "$HERE/replay_233.py" "$STRESS_TMP/fuzz/repro"
step mutcheck  "$PY" -I "$HERE/mutcheck.py"
echo "=== 汇总"
for k in gen_233 upgrade failwrite fuzz replay mutcheck; do echo "  $k rc=${RC[$k]}"; done
grep -h "^\[" "$L"/*.log
# fuzz 的退出码总是 0（结果看日志里的「违反不变量」）；upgrade / failwrite 非 0 = 有失败；mutcheck 非 0 = 变异没抓到
[ "${RC[gen_233]}" = 0 ] && [ "${RC[upgrade]}" = 0 ] && [ "${RC[mutcheck]}" = 0 ]
