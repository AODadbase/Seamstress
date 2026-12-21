#!/usr/bin/env bash
# 变异检查：在 /tmp 拷贝里改坏 2.3.3 的 updater / 存档代码，确认 update_e2e.py / rollback.py 会变红。不碰仓库和 seamstress-233。
#   bash stress/gaps/mutcheck_gaps.sh            # 输出 /tmp/gaps/mut/*.log，末尾汇总
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
BASE="${STRESS_SRC_233:-/home/user/seamstress-233}"
M=/tmp/gaps/mut
rm -rf "$M"; mkdir -p "$M"
mk() {  # mk 名字 文件 python替换表达式(old ||| new)
  local name=$1 file=$2 old=$3 new=$4
  mkdir -p "$M/$name"
  (cd "$BASE" && git archive HEAD seamstress tests packaging .github) | tar -x -C "$M/$name"
  python3 - "$M/$name/$file" "$old" "$new" <<'EOF'
import sys
p, old, new = sys.argv[1:]
s = open(p, encoding="utf-8").read()
assert s.count(old) >= 1, ("pattern not found", old)
open(p, "w", encoding="utf-8").write(s.replace(old, new, 1))
EOF
}
mk u_keep_partial seamstress/updater.py '                if os.path.exists(dest):                 # 断在半路：不留半截文件
                    os.remove(dest)' '                pass'
mk u_no_hash seamstress/updater.py '        if h.hexdigest() != sha256:' '        if False:'
mk u_strver seamstress/updater.py '    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)' '    return tuple(re.findall(r"\d+", v or "")[:3]) or ("0",)'
mk u_verysilent seamstress/updater.py 'WIN_ARGS = ["/SILENT",' 'WIN_ARGS = ["/VERYSILENT",'
mk u_fallback_on_hash seamstress/updater.py '            except HashMismatch:
                raise' '            except HashMismatch:
                if not fallback: raise
                alt = fallback(); self._download(alt["asset"], dest, int(alt.get("size") or 0), alt["sha256"])'
mk u_no_size_check seamstress/updater.py '        if not got or (total and got != total):' '        if not got:'
mk r_drop_equipped seamstress/coins.py '        d = _fill(d, _empty(d.get("day") or now_day))' '        d = _fill(d, _empty(d.get("day") or now_day)); d["fame"]["equipped"] = ""'
declare -A RC
for n in u_keep_partial u_no_hash u_strver u_verysilent u_fallback_on_hash u_no_size_check; do
  STRESS_SRC="$M/$n" GAPS_WORK="$M/$n-work" timeout 600 python3 -I "$HERE/update_e2e.py" --no-mac-script --no-firstboot > "$M/$n.log" 2>&1
  RC[$n]=$?
done
STRESS_SRC_233="$M/r_drop_equipped" GAPS_WORK="$M/r-work" timeout 900 python3 -I "$HERE/rollback.py" --profiles new --variants kiwi > "$M/r_drop_equipped.log" 2>&1
RC[r_drop_equipped]=$?
bad=0
for n in "${!RC[@]}"; do
  if [ "${RC[$n]}" = 0 ]; then echo "$n → 没变红 ✘"; bad=1; else echo "$n → 变红 ✔  $(grep -m1 'FAIL' "$M/$n.log" | cut -c1-160)"; fi
done
exit $bad
