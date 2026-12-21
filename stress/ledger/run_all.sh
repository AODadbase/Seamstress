#!/usr/bin/env bash
# SS 币账目层压力测试：一条命令全跑（在仓库根目录）：
#     bash stress/ledger/run_all.sh            # 输出与日志 → $OUT（默认 /home/user/stress-out/ledger-runs）
# 不改产品代码；coins.json 写在 /dev/shm；nice 10 单进程跑（省 CPU）。
# 退出码：任何「未登记」类别的失败 → 1。已登记的问题（F-1 … F-4，见报告）照常打印但不算失败，
#         这样以后有人修了它们或者引入了新问题，这条命令能直接看出来。
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
S="$REPO/stress/ledger/ledger_stress.py"
OUT=${OUT:-/home/user/stress-out/ledger-runs}
mkdir -p "$OUT"
cd "$REPO"
KNOWN="conservation[F-1],conservation[F-2],unsaved_after_error"
rc=0
py() { nice -n 10 python3 "$S" "$@"; }

step() {  # step <名字> <期望：pass|known|red> <参数…>
  local name="$1" want="$2"; shift 2
  local t0; t0=$(date +%s.%N)
  py "$@" --json "$OUT/$name.json" > "$OUT/$name.log" 2>&1
  local r=$?
  local el; el=$(python3 -c "print(round($(date +%s.%N)-$t0,1))")
  printf '%-22s 退出码 %s  %6ss  %s\n' "$name" "$r" "$el" "$(grep -E '^失败 [0-9]+ 次' "$OUT/$name.log" | head -1)"
  grep -E '^结果' "$OUT/$name.log" | sed 's/^/    /'
  if [ "$want" != "red" ] && [ $r -ne 0 ]; then rc=1; fi
}

echo "== 单点探针"
py --probes > "$OUT/probes.json" 2>&1 && echo "probes → $OUT/probes.json"

echo "== 随机序列（party 调用顺序、不含崩溃动作；3 个种子 × 10,000 步）"
step seed1_10k known --seed 1 --steps 10000 --no-crash --known "$KNOWN" --shrink-budget 90
step seed2_10k known --seed 2 --steps 10000 --no-crash --known "$KNOWN" --shrink-budget 90
step seed3_10k known --seed 3 --steps 10000 --no-crash --known "$KNOWN" --shrink-budget 90
echo "== 穷档经济（多借币 / 欠款 / 计息）+ 有夏令时的时区"
step seed4_poor_10k known --seed 4 --steps 10000 --no-crash --poor --known "$KNOWN" --shrink-budget 90
TZ=America/New_York step seed5_nyc_10k known --seed 5 --steps 10000 --no-crash --known "$KNOWN" --shrink-budget 90
TZ=America/New_York step seed8_nyc_poor_10k known --seed 8 --steps 10000 --no-crash --poor --known "$KNOWN" --shrink-budget 90
echo "== 长跑：100,000 步"
step seed100_100k known --seed 100 --steps 100000 --no-crash --known "$KNOWN" --shrink-budget 300
echo "== 含「结算到收尾之间崩溃」动作（演示 F-1）"
step seed6_crash_10k known --seed 6 --steps 10000 --known "$KNOWN" --shrink-budget 90
echo "== --chaos：不守 party 调用顺序（演示 F-3，期望红）"
step seed7_chaos_10k red --seed 7 --steps 10000 --no-crash --chaos --known "$KNOWN" --shrink-budget 90

echo "== 并发：Coins 4 线程 × 3000 次；押注小窗真线程 4 个 stage / undo / borrow"
t0=$(date +%s.%N)
py --concurrent --seed 1 > "$OUT/concurrent.log" 2>&1; r=$?
echo "concurrent             退出码 $r  $(python3 -c "print(round($(date +%s.%N)-$t0,1))")s"; sed 's/^/    /' "$OUT/concurrent.log"
[ $r -ne 0 ] && rc=1

echo "== 变异检查（/tmp 拷贝里改坏，期望全部变红）"
bash "$REPO/stress/ledger/mutate.sh" > "$OUT/mutate.log" 2>&1
grep -E '^\[|判定' "$OUT/mutate.log"
grep -q '没检出' "$OUT/mutate.log" && rc=1

echo "== 总结：退出码 $rc（0 = 除已登记问题外全部通过）"
exit $rc
