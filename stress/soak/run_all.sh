#!/usr/bin/env bash
# Seamstress 2.4.0 发版前压力测试（四层）：一条命令复跑。不改产品代码，所有数据写在临时目录 / $OUT。
#   bash stress/soak/run_all.sh                 # 全部（约 2–2.5 小时，4 核、有别的负载时）
#   ONLY="faults exits" bash stress/soak/run_all.sh
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
OUT="${OUT:-/home/user/stress-out}"
BASE233="${BASE233:-/home/user/seamstress-233}"
ONLY="${ONLY:-soak faults exits perf extra}"
mkdir -p "$OUT/logs"
cd "$REPO"
has() { case " $ONLY " in *" $1 "*) return 0;; esac; return 1; }
if has soak; then
  python -u stress/soak/soak.py --games 200 --seed 240 --out "$OUT/soak_l1.json" 2>&1 | grep -v ALSA | tee "$OUT/logs/soak_l1.log"
fi
if has faults; then
  python -u stress/soak/faults.py --out "$OUT/faults.json" 2>&1 | tee "$OUT/logs/faults.log"
fi
if has exits; then
  python -u stress/soak/exits.py --runs 20 --seed 33 --out "$OUT/exits.json" 2>&1 | tee "$OUT/logs/exits.log"
fi
if has perf; then
  python -u stress/soak/perf.py --startup 30 --rounds 6 --n 5 --out "$OUT/perf.json" 2>&1 | tee "$OUT/logs/perf.log"
fi
if has extra; then
  # RSS 基线（2.3.3 同一套浸泡 60 局）、带 tracemalloc 的 main 浸泡 60 局、内存探针、LCU 阶段抖动两版对比
  SEAMSTRESS_ROOT="$BASE233" python -u stress/soak/soak.py --games 60 --seed 240 --out "$OUT/soak_l1_233_rss.json" 2>&1 | grep -v ALSA > "$OUT/logs/soak_233_rss.log"
  python -u stress/soak/soak.py --games 60 --seed 241 --trace --out "$OUT/soak_l1_trace.json" 2>&1 | grep -v ALSA > "$OUT/logs/soak_trace.log"
  for R in "$REPO" "$BASE233"; do
    SEAMSTRESS_ROOT="$R" python -I stress/soak/leak_probe.py --n 45 --same-hof 2>/dev/null | grep RESULT > "$OUT/logs/leak_$(basename "$R").json"
    SEAMSTRESS_ROOT="$R" python -I stress/soak/blip_compare.py 2>/dev/null | grep RESULT > "$OUT/logs/blip_$(basename "$R").json"
  done
fi
echo "done -> $OUT"
