#!/usr/bin/env bash
# gaps2 第 1 项：押注小窗借币不变量（账目层）。在仓库根目录：bash stress/gaps2/run_ledger_borrow.sh
# 输出 → $OUT（默认 /home/user/stress-out/gaps2-runs/ledger）；变异体在 /tmp/gaps2-mut/（拷贝，原仓库不动）。
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
S="$REPO/stress/gaps2/ledger_borrow.py"
OUT=${OUT:-/home/user/stress-out/gaps2-runs/ledger}
MUT=/tmp/gaps2-mut
mkdir -p "$OUT"
rm -rf "$MUT"; mkdir -p "$MUT"
KNOWN="conservation[F-1],conservation[F-2],unsaved_after_error"
SEEDS="11 12 13"
POOR_SEED=14

mk() {  # mk <名字> <python 改法>
  local d="$MUT/$1"; mkdir -p "$d/tests"
  cp -r "$REPO/seamstress" "$d/"; cp "$REPO/tests/mini_fakes.py" "$d/tests/"
  python3 - "$d" "$2" <<'EOF'
import sys, pathlib
root = pathlib.Path(sys.argv[1]); exec(sys.argv[2])
EOF
  (cd "$d" && diff -ru "$REPO/seamstress" seamstress | grep '^[-+][^-+]')
}

one() {  # one <标签> <ROOT 或空> <seed> [--poor]
  local tag="$1" root="$2" seed="$3"; shift 3
  local t0; t0=$(date +%s.%N)
  if [ -n "$root" ]; then SS_ROOT="$root" nice -n 10 python3 "$S" --seed "$seed" --steps 10000 --known "$KNOWN" --json "$OUT/$tag-s$seed.json" "$@" > "$OUT/$tag-s$seed.log" 2>&1
  else nice -n 10 python3 "$S" --seed "$seed" --steps 10000 --known "$KNOWN" --json "$OUT/$tag-s$seed.json" "$@" > "$OUT/$tag-s$seed.log" 2>&1; fi
  local r=$?
  printf '%-14s seed %-3s 退出码 %s %6.1fs  %s | %s\n' "$tag" "$seed" "$r" "$(python3 -c "print($(date +%s.%N)-$t0)")" \
    "$(grep -E '^失败 ' "$OUT/$tag-s$seed.log")" "$(grep -E '^其中' "$OUT/$tag-s$seed.log")"
}

echo "== main（未改）"
for s in $SEEDS; do one main "" $s; done; one main "" $POOR_SEED --poor

echo "== 变异 lc_borrowflag：删掉 borrow() 里「撤回期其余注改按借款发」（QA 中-2 的修复）"
mk lc_borrowflag '
f = root / "seamstress/bets_mini.py"; s = f.read_text(encoding="utf-8")
old = "                for p in self._pending.values():\n                    p[\"borrow\"] = True\n"
assert s.count(old) == 1; f.write_text(s.replace(old, ""), encoding="utf-8")'
for s in $SEEDS; do one lc_borrowflag "$MUT/lc_borrowflag" $s; done; one lc_borrowflag "$MUT/lc_borrowflag" $POOR_SEED --poor

echo "== 假想修复 b1_fix（只在 /tmp 拷贝里，演示判据）：后端对同一次借币确认幂等——stage 发出确认时记一个令牌，borrow 用掉它，第二次提交 → closed"
mk b1_fix '
f = root / "seamstress/bets_mini.py"; s = f.read_text(encoding="utf-8")
o1 = "                return {\"borrow\": {\"market\": market, \"add\": add, \"need\": need,"
assert s.count(o1) == 1
s = s.replace(o1, "                with self.lock:\n                    self._bconf = (market, add, gen)\n" + o1)
o2 = "                if self._gone_why():\n                    raise CoinError(\"closed\")\n                self.party.bet_place(market, add, True)"
assert s.count(o2) == 1
s = s.replace(o2, "                if self._gone_why():\n                    raise CoinError(\"closed\")\n                if getattr(self, \"_bconf\", None) != (market, add, self._gen):\n                    raise CoinError(\"closed\")\n                self._bconf = None\n                self.party.bet_place(market, add, True)")
f.write_text(s, encoding="utf-8")'
for s in $SEEDS; do one b1_fix "$MUT/b1_fix" $s; done; one b1_fix "$MUT/b1_fix" $POOR_SEED --poor

echo "== 最短复现：main 上的 borrow_once（B1）；变异体上的 borrow_others"
nice -n 10 python3 "$S" --seed 11 --steps 10000 --shrink borrow_once --shrink-budget 150 > "$OUT/shrink-main-borrow_once.log" 2>&1
sed -n '/^最短复现/,$p' "$OUT/shrink-main-borrow_once.log" | head -40
SS_ROOT="$MUT/lc_borrowflag" nice -n 10 python3 "$S" --seed 11 --steps 10000 --shrink borrow_others --shrink-budget 150 > "$OUT/shrink-mut-borrow_others.log" 2>&1
sed -n '/^最短复现/,$p' "$OUT/shrink-mut-borrow_others.log" | head -40
