#!/usr/bin/env bash
# 变异检查：把产品代码拷到 /tmp 下，在**拷贝**里改坏一处关键逻辑，用同一个压测脚本跑，期望变红（退出码 ≠ 0）。
# 原仓库一行不动。用法：bash stress/ledger/mutate.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
SCRIPT="$REPO/stress/ledger/ledger_stress.py"
BASE=/tmp/ledger-mut
rm -rf "$BASE"; mkdir -p "$BASE"
STEPS=${STEPS:-3000}

mk() {   # mk <名字>：拷一份只含 seamstress/ 与 tests/mini_fakes.py 的树
  local d="$BASE/$1"
  mkdir -p "$d/tests"
  cp -r "$REPO/seamstress" "$d/"
  cp "$REPO/tests/mini_fakes.py" "$d/tests/"
  echo "$d"
}

run() {  # run <名字> <说明> <python 替换脚本>
  local name="$1" desc="$2" py="$3"
  local d; d=$(mk "$name")
  python3 - "$d" <<EOF
import sys, pathlib
root = pathlib.Path(sys.argv[1])
$py
EOF
  [ $? -eq 0 ] || { echo "[$name] 变异没打上"; return; }
  (cd "$d" && diff -u "$REPO/seamstress" "$d/seamstress" -r | grep '^[-+][^-+]' | head -4)
  local t0=$(date +%s.%N)
  SS_ROOT="$d" nice -n 10 python3 "$SCRIPT" --seed 1 --steps "$STEPS" --no-crash --no-shrink --json "$BASE/$name.json" > "$BASE/$name.log" 2>&1
  local rc=$?
  local el=$(python3 -c "print(round($(date +%s.%N)-$t0,1))")
  echo "[$name] $desc → 退出码 $rc（${el}s）；$(grep -E '^失败 ' "$BASE/$name.log")"
  python3 - "$BASE/m0.json" "$BASE/$name.json" <<'PY'
import json, sys
a, b = (json.load(open(x)) for x in sys.argv[1:3])
more = {k: (a["by_inv"].get(k, 0), v) for k, v in b["by_inv"].items() if v > a["by_inv"].get(k, 0)}
first = min((v["step"], k, v["msg"][:200]) for k, v in b["first"].items() if k in more) if more else None
print(f"    对照组之外新增 / 变多的失败（对照, 变异）：{more}")
print(f"    最早的新增失败：{first}")
print("    判定：", "变红（检出）" if more else "没检出")
PY
}

sub() {  # 生成 python：在 f 里把 old 换成 new，必须恰好命中一次
  printf 'f = root / "%s"\ns = f.read_text(encoding="utf-8")\nold = %s\nnew = %s\nassert s.count(old) == 1, ("命中次数", s.count(old))\nf.write_text(s.replace(old, new), encoding="utf-8")\n' "$1" "$2" "$3"
}

echo "== 变异 0：不改（对照，ROOT 指向拷贝）"
d0=$(mk m0_control)
SS_ROOT="$d0" nice -n 10 python3 "$SCRIPT" --seed 1 --steps "$STEPS" --no-crash --no-shrink --json "$BASE/m0.json" > "$BASE/m0.log" 2>&1
echo "[m0_control] 退出码 $?；$(grep -E '^失败 ' "$BASE/m0.log")（对照组的失败是未改代码本身的问题 F-2 / F-4，变异只看新增）"

echo "== 变异 1（不变量：同一局不重复结算）：_settle 结算后不清空 escrow"
run m1_double_settle "结算后 escrow 不清空" "$(sub seamstress/coins.py '"        d[\"escrow\"] = _empty_escrow()\n        out.update(back=back"' '"        out.update(back=back"')"

echo "== 变异 2（不变量：作废后本金全数退回）：整局作废时每个盘口少退 1 枚"
run m2_void_short "作废每盘少退 1 枚" "$(sub seamstress/coins.py '"            dl = 0 if void else max(-s, int(deltas.get(m, 0) or 0))"' '"            dl = -1 if void else max(-s, int(deltas.get(m, 0) or 0))"')"

echo "== 变异 3（不变量：币不凭空多出）：同局赢回时不收 1 枚借款手续费"
run m3_no_loan_fee "LOAN_FEE 逻辑去掉" "$(sub seamstress/coins.py '"        pay = min(back, L + LOAN_FEE)"' '"        pay = min(back, L)"')"

echo "== 变异 4（不变量：利息封顶 50%）：封顶改成 60%"
run m4_interest_cap "利息封顶 0.5→0.6" "$(sub seamstress/coins.py '"LOAN_INTEREST_CAP = 0.5 "' '"LOAN_INTEREST_CAP = 0.6 "')"

echo "== 变异 5（押注小窗：收起时撤回期里的注作废）：_void_pending 不清空撤回期"
run m5_mini_void "收起后撤回期不清空" "$(sub seamstress/bets_mini.py '"            self._pending = {}\n            if lost and why == \"lock\":"' '"            if lost and why == \"lock\":"')"

echo "== 变异 6（不变量：余额永不为负）：_move 去掉负余额防御 + 买称号不查余额"
run m6_negative "去掉余额检查" "$(sub seamstress/coins.py '"            if self.data[\"balance\"] < price:\n                raise CoinError(\"insufficient\", need=price - self.data[\"balance\"])\n            self._move(-price"' '"            self._move(-price"')
$(sub seamstress/coins.py '"        if nb < 0:                         # 防御：余额永不为负\n            raise CoinError(\"insufficient\", need=-nb)\n"' '""')"

echo "日志在 $BASE/*.log"
