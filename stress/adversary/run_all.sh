#!/bin/bash
# 对抗测试全部复跑：bash stress/adversary/run_all.sh [输出目录]；种子 ADV_SEED（默认 20261221），并发轮数 ADV_REPS（默认 30）
cd "$(dirname "$0")/../.."
OUT="${1:-/home/user/stress-out/adversary-logs}"
mkdir -p "$OUT"
for f in test_adv_bets_mini test_adv_overlay_exit test_adv_pure test_adv_pages; do
  timeout 1500 python -m pytest -q -p no:cacheprovider "stress/adversary/$f.py" -rA > "$OUT/$f.log" 2>&1
  echo "$f: $(tail -1 "$OUT/$f.log")"
done
timeout 120 python stress/adversary/dbg_s4.py > "$OUT/dbg_s4.log" 2>&1; echo "dbg_s4: exit $?"
